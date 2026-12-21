"""Fund-house workbook parser, on small synthetic workbooks shaped like the five real layouts."""

import io
import zipfile
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook
from typer.testing import CliRunner

from arthashreni.cli import app
from arthashreni.ingestion.disclosures import CASH_LINE, disclosure_to_csv
from arthashreni.ingestion.inbox import scan_inbox
from arthashreni.research.holdings import HoldingsError

HEAD = ["Name of the Instrument", "ISIN", "% to Net\n Assets"]
A, B = "INE000A01018", "INE000B01016"


def book(rows: list[list[Any]], *, fraction: bool = False) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    for row in rows:
        ws.append(row)
    if fraction:  # Nippon, PPFAS and DSP store 0.6 with a % format
        for cells in ws.iter_rows():
            if isinstance(cells[2].value, float):
                cells[2].number_format = "0.00%"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def save(tmp_path: Path, name: str, data: bytes) -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


def test_fraction_weights_cash_netting_and_tiny_marks(tmp_path: Path) -> None:
    rows = [
        ["Example Fund (An open ended scheme)"],
        HEAD,
        ["Alpha Ltd", A, 0.60],
        ["Beta, Ltd", B, "*"],
        ["Sub Total", None, 0.60],
        ["TREPS", None, 0.42],
        ["Net Receivables", None, -0.02],
        ["GRAND TOTAL", None, 1.0],
        ["After the table", "INE000C01014", 0.5],
    ]
    path = save(tmp_path, "old-name.xls", book(rows, fraction=True))  # an .xlsx behind an .xls name
    assert disclosure_to_csv(path, "example fund").splitlines() == [
        "isin,name,pct_to_nav",
        f"{A},Alpha Ltd,60.000000",
        f'{B},"Beta, Ltd",0.000000',
        f',"{CASH_LINE}",40.000000',
    ]


def test_one_block_of_a_shared_sheet_inside_a_zip(tmp_path: Path) -> None:
    rows = [
        ["SCHEME: Other Fund"],
        HEAD,
        ["Gamma Ltd", "INE000C01014", 100],
        ["TOTAL : Other Fund"],
        ["SCHEME: Example Fund."],
        HEAD,
        ["Alpha Ltd", A, 70],
        ["Alpha Ltd futures", A, 5],  # same ISIN: summed
        ["Beta Ltd", B, 25.05],
        ["TOTAL:", None, None],
        ["NET CURRENT ASSETS", None, -0.05],  # net negative: left out
        ["TOTAL : Example Fund"],
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("portfolio.xlsx", book(rows))
        z.writestr("readme.txt", "not a workbook")
    path = save(tmp_path, "house.zip", buf.getvalue())
    assert disclosure_to_csv(path, "Example Fund").splitlines()[1:] == [
        f"{A},Alpha Ltd,75.000000",
        f"{B},Beta Ltd,25.050000",
    ]


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([["Example Fund"], HEAD, ["Alpha Ltd", A, 100]], "truncated"),
        ([["Another Fund"], HEAD, ["Alpha Ltd", A, 100], ["GRAND TOTAL"]], "0 portfolio tables"),
        ([["Example Fund"], HEAD, ["Alpha Ltd", A, 50], ["GRAND TOTAL"]], "add up to"),
    ],
)
def test_the_whole_file_is_rejected(tmp_path: Path, rows: list[list[Any]], message: str) -> None:
    with pytest.raises(HoldingsError, match=message):
        disclosure_to_csv(save(tmp_path, "f.xlsx", book(rows)), "Example Fund")


def test_cli_convert(tmp_path: Path) -> None:
    good = save(tmp_path, "f.xlsx", book([["Example Fund"], HEAD, ["Alpha Ltd", A, 100], ["Grand Total"]]))
    out = tmp_path / "f.csv"
    r = CliRunner().invoke(app, ["holdings", "convert", str(good), "Example Fund", "-o", str(out)])
    assert r.exit_code == 0, r.output
    assert out.read_text().splitlines()[1] == f"{A},Alpha Ltd,100.000000"
    shown = CliRunner().invoke(app, ["holdings", "convert", str(good), "Example Fund"])
    assert shown.output == out.read_text()
    bad = save(tmp_path, "f.csv.bak", b"plain text")
    r = CliRunner().invoke(app, ["holdings", "convert", str(bad), "Example Fund"])
    assert r.exit_code == 1 and "not an .xlsx" in r.output


def test_inbox_previews_listed_schemes_without_touching_the_database(tmp_path: Path) -> None:
    inbox, processed = tmp_path / "inbox", tmp_path / "processed"
    inbox.mkdir()
    (tmp_path / "holdings_schemes.csv").write_text(
        "scheme,fund_ref\nExample Fund,INF000A01011\nSecond Fund,\n"
    )
    rows = [["Example Fund"], HEAD, ["Alpha Ltd", A, 100], ["TOTAL : Example Fund"]]
    rows += [["Second Fund"], HEAD, ["Beta Ltd", B, 100], ["TOTAL : Second Fund"]]
    save(inbox, "house.xlsx", book(rows))
    other = [["Unlisted Fund"], HEAD, ["Alpha Ltd", A, 100], ["GRAND TOTAL"]]
    with zipfile.ZipFile(inbox / "unlisted.zip", "w") as z:
        z.writestr("p.xlsx", book(other))
    save(inbox, "cut.xls", book([["Example Fund"], HEAD, ["Alpha Ltd", A, 100]]))

    items = {i.file: i for i in scan_inbox("demo", inbox, processed)}

    assert items["house.xlsx"].outcome == "PREVIEW"
    assert "holdings import INF000A01011 " in items["house.xlsx"].message
    assert "holdings import <fund ISIN or AMFI:code> " in items["house.xlsx"].message
    written = sorted(p.name for p in (tmp_path / "holdings").iterdir())
    assert written == ["house--example-fund.csv", "house--second-fund.csv"]
    assert items["unlisted.zip"].outcome == "NEEDS_INPUT"
    assert items["cut.xls"].outcome == "ERROR" and "truncated" in items["cut.xls"].message
    assert sorted(p.name for p in inbox.iterdir()) == ["cut.xls", "unlisted.zip"]
    assert len(list(processed.iterdir())) == 1
