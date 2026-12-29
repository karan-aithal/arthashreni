"""The post office's transaction history of a recurring deposit, .xls (ADR-0042).

Each instalment is a purchase of as many units as rupees, at 1 rupee. Interest and payouts are not understood
yet: such a row is rejected, never guessed. The account number is kept as its last four digits only."""

import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from arthashreni.ingestion.bank import xls_cells
from arthashreni.ingestion.build import build_txn
from arthashreni.ingestion.common import (
    TRANSACTION,
    ImportRowError,
    ParsedFile,
    Resolver,
    make_row,
    need_decimal,
    parse_date,
)
from arthashreni.ledger.types import ONE

SOURCE_KIND = "PO_RD"
_TITLE = re.compile(r"transactions list\s*-\s*RD.*?(\d{4})", re.IGNORECASE | re.DOTALL)
_DAY = re.compile(r"\d{2}-\d{2}-\d{4}")
_INTEREST = re.compile(r"\bint(erest)?\b", re.IGNORECASE)


@dataclass(frozen=True)
class RdHistory:
    ref: str  # RD-<last four digits>: the account label and the asset's ticker
    rows: list[list[str]]


def read_rd(path: Path) -> RdHistory | None:
    """None when the file is not an RD history. Raises StatementError when it is not a readable .xls."""
    cells = xls_cells(path.read_bytes())
    title = next((m for row in cells if (m := _TITLE.fullmatch(row[0]))), None)
    # ponytail: two RDs with the same last four digits would merge; add more digits if that ever happens
    return RdHistory(f"RD-{title[1]}", [r for r in cells if _DAY.fullmatch(r[0])]) if title else None


def parse_rd(rd: RdHistory, resolver: Resolver, file_name: str) -> ParsedFile:
    out = ParsedFile(SOURCE_KIND)
    if not rd.rows:
        out.blocking.append("no instalments found in this file")
    out.warnings.append("Interest is not in this file, so the deposit is shown at the money paid in.")
    for i, cells in enumerate(rd.rows, start=1):
        masked = [re.sub(r"\d{5,}", lambda m: "X" + m[0][-4:], c) for c in cells]

        def build(c: list[str] = cells) -> tuple[tuple[object, ...], BaseModel]:
            if len(c) != 4:
                raise ImportRowError("expected a date, remarks, Cr. or Dr. and an amount")
            if c[2].lower().rstrip(".") != "cr":
                raise ImportRowError("money out of the deposit is not supported yet")
            if _INTEREST.search(c[1]):
                raise ImportRowError("interest is not supported yet")
            return build_txn(
                resolver,
                source_kind=SOURCE_KIND,
                source_document=file_name,
                account=rd.ref,
                asset_ref=f"TICKER:{rd.ref}",
                type_name="BUY",
                trade_date=parse_date(c[0]),
                quantity=need_decimal(c[3], "amount"),
                price=ONE,
            )

        out.rows.append(make_row(i, TRANSACTION, {"cells": masked}, build))
    days = [parse_date(r[0]) for r in rd.rows]
    out.period_start, out.period_end = min(days, default=None), max(days, default=None)
    return out
