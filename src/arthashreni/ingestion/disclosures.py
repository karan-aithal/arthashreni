"""Fund-house monthly portfolio workbooks to the `isin,name,pct_to_nav` holdings template (V35).

Read from real November 2026 files of Nippon India, PPFAS, Quant, DSP and UTI. All five have a header row
naming the instrument, ISIN and "% to NAV" columns. A scheme is one sheet, or (UTI) one block of a shared
sheet ending at "TOTAL : <scheme>". Cell text is data, never an instruction (invariant 11).
"""

import csv
import io
import re
import zipfile
from collections.abc import Iterator, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from arthashreni.ingestion.tables import MAX_FILE_BYTES
from arthashreni.research.holdings import HoldingsError, parse_holdings_csv

CASH_LINE = "Cash, derivatives and net current assets (lines without ISIN)"
_ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
_TOTAL = re.compile(r"^(sub[ -]?total|total|grand total)\b")
_TINY = {"*", "$", "#", "^"}  # footnote marks used for weights that round to 0.00%

Cells = Sequence[Any]


def _text(v: object) -> str:
    return " ".join(str(v).split()).casefold() if v is not None else ""


def _scheme_key(v: object) -> str:
    """'SCHEME: UTI Nifty 50 Index Fund.' and 'X Fund (An open-ended ...)' both reduce to the fund name."""
    s = _text(v).removeprefix("scheme:").strip()
    return s.split("(")[0].strip(" .")


def _workbooks(path: Path) -> Iterator[bytes]:
    if path.stat().st_size > MAX_FILE_BYTES:
        raise HoldingsError(f"{path.name} is larger than {MAX_FILE_BYTES // 1024 // 1024} MB")
    data = path.read_bytes()
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise HoldingsError(f"{path.name} is not an .xlsx workbook or a .zip of them")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if "[Content_Types].xml" in z.namelist():  # an .xlsx itself, whatever its extension says
            yield data
            return
        for info in z.infolist():
            if info.filename.lower().endswith(".xlsx") and info.file_size <= MAX_FILE_BYTES:
                yield z.read(info)


def _header(row: Cells) -> tuple[int, int, int] | None:
    """Column positions of (name, ISIN, % to NAV) if this is the header row."""
    name = isin = pct = None
    for i, c in enumerate(row):
        t = _text(c.value)
        if name is None and t.startswith("name of"):
            name = i
        elif isin is None and t.startswith("isin"):
            isin = i
        elif pct is None and t.startswith("%") and ("nav" in t or "net" in t):
            pct = i
    return None if name is None or isin is None or pct is None else (name, isin, pct)


def _percent(cell: Any) -> Decimal | None:
    v = cell.value
    if isinstance(v, str) and v.strip() in _TINY:
        return Decimal(0)
    if isinstance(v, bool) or not isinstance(v, int | float):
        return None
    pct = Decimal(str(v))
    # Nippon, PPFAS and DSP store fractions with a % format; Quant and UTI store the percentage itself.
    return pct * 100 if "%" in cell.number_format else pct


def _block(rows: Sequence[Cells], start: int, scheme: str) -> list[tuple[str, str, Decimal]] | None:
    """(isin, name, pct) lines of the scheme that starts at row `start`; None if no header follows."""
    cols = None
    out: list[tuple[str, str, Decimal]] = []
    for row in rows[start:]:
        if cols is None:
            cols = _header(row)
            continue
        name_i, isin_i, pct_i = cols
        labels = [_text(c.value) for c in row[: name_i + 1]]
        if any(x.startswith("grand total") or (_TOTAL.match(x) and scheme in x) for x in labels):
            return out
        if any(_TOTAL.match(x) for x in labels) or len(row) <= max(cols):
            continue
        pct = _percent(row[pct_i])
        name = " ".join(str(row[name_i].value or "").split())
        if pct is None or not name:
            continue
        isin = str(row[isin_i].value or "").strip().upper()
        out.append((isin if _ISIN.match(isin) else "", name, pct))
    if cols is not None:
        raise HoldingsError("the table has no total line: the file may be truncated")
    return None


def _find(path: Path, schemes: set[str]) -> dict[str, list[list[tuple[str, str, Decimal]]]]:
    """Every portfolio table of each scheme key, reading the file once however many are asked for."""
    found: dict[str, list[list[tuple[str, str, Decimal]]]] = {s: [] for s in schemes}
    for data in _workbooks(path):
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        try:
            for ws in wb.worksheets:
                rows = [tuple(r) for r in ws.iter_rows()]
                done: set[str] = set()
                for i, row in enumerate(rows):
                    for scheme in ({_scheme_key(c.value) for c in row} & schemes) - done:
                        block = _block(rows, i, scheme)
                        if block:
                            found[scheme].append(block)
                            done.add(scheme)
        finally:
            wb.close()
    return found


def disclosure_to_csv(path: Path, scheme: str) -> str:
    """The holdings template for one scheme; the file must contain it."""
    found = disclosure_csvs(path, [scheme])
    if scheme not in found:
        raise HoldingsError(f"0 portfolio tables for {_scheme_key(scheme)!r} in {path.name}, need exactly 1")
    return found[scheme]


def disclosure_csvs(path: Path, schemes: Sequence[str]) -> dict[str, str]:
    """The holdings template for each of `schemes` that the file contains; the others are absent.

    One bad table rejects the whole call, so a file is never half converted.
    """
    tables = _find(path, {_scheme_key(s) for s in schemes})
    out: dict[str, str] = {}
    for scheme in schemes:
        found = tables[_scheme_key(scheme)]
        if len(found) > 1:
            raise HoldingsError(
                f"{len(found)} portfolio tables for {scheme!r} in {path.name}, need exactly 1"
            )
        if found:
            out[scheme] = _to_csv(found[0])
    return out


def _to_csv(lines: list[tuple[str, str, Decimal]]) -> str:
    """Validated by the same rules as `holdings import`.

    Lines sharing an ISIN are summed. Lines without one are netted into a single cash line; if that net is
    negative (payables exceed cash) it is left out, and the 100% +/- 1 check still bounds what was dropped.
    """
    weights: dict[str, Decimal] = {}
    names: dict[str, str] = {}
    cash = Decimal(0)
    for isin, name, pct in lines:
        if not isin:
            cash += pct
            continue
        weights[isin] = weights.get(isin, Decimal(0)) + pct
        names.setdefault(isin, name)
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(("isin", "name", "pct_to_nav"))
    step = Decimal("0.000001")
    for isin, pct in weights.items():
        w.writerow((isin, names[isin], f"{pct.quantize(step):f}"))
    if cash > 0:
        w.writerow(("", CASH_LINE, f"{cash.quantize(step):f}"))
    parse_holdings_csv(out.getvalue())
    return out.getvalue()
