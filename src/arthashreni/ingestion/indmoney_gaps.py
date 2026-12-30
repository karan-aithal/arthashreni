"""What INDmoney's reports say between the lines (ADR-0052).

The Holdings Report shows more units than the trades give in two cases: after a split, and for purchases made
before the Trades Report starts. Both are worked out here from the reports alone, checked against the cost
INDmoney prints, and shown in the preview for the investor to approve. What does not add up is left out and
named, never filled in.
"""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from arthashreni.core.config import Dataset
from arthashreni.ingestion.build import build_txn
from arthashreni.ingestion.common import (
    CORPORATE_ACTION,
    TRANSACTION,
    ImportRowError,
    ParsedFile,
    ParsedRow,
    Resolver,
    make_row,
    need_decimal,
)
from arthashreni.ingestion.indmoney import TaxLot, read_tax_lots
from arthashreni.ledger.assets import UnknownAsset, add_asset, resolve_asset
from arthashreni.ledger.models import NewCorporateAction, NewStatementHolding, NewTxn
from arthashreni.ledger.repository import current_book, load_effective
from arthashreni.ledger.types import ACQUIRING, DISPOSING, ZERO, ActionType, TxnType, q8

UNIT = Decimal("0.00000001")  # the ledger's last decimal: each lot may be off by one
MAX_SPLIT = 100
COST_TOLERANCE = Decimal("0.02")  # rupee amounts are rounded, and converted at another bank's rate
FUND = re.compile(r"\b(ETF|FUND)\b", re.IGNORECASE)


def register(db: Session, dataset: Dataset, names: dict[str, str]) -> None:
    """Set up the stocks a report names (ticker -> name). The Trades Report has no names, so there the ticker
    stands in until a Holdings Report brings the name and shows whether it is a fund."""
    for ticker, name in names.items():
        kind = "ETF_US" if FUND.search(name) else "EQUITY_US"
        try:
            known = resolve_asset(db, dataset, f"TICKER:{ticker}")
        except UnknownAsset:
            add_asset(db, dataset, asset_class=kind, name=name, currency="USD", country="US", ticker=ticker)
            continue
        if name != ticker:  # the database changes only a name that is still the ticker
            db.execute(
                text("SELECT ref.name_us_asset(:i, :n, :c)"),
                {"n": name, "c": kind, "i": known.id},
            )


@dataclass(frozen=True)
class _Open:
    lots: tuple[tuple[date, Decimal], ...]  # (bought on, units today), oldest first
    cost: Decimal  # USD, without commission, as INDmoney prints it


def _open(db: Session, account_id: int, asset_id: int, day: date) -> _Open | None:
    """The purchases of one stock. None once some were sold: the cost of the rest is then not comparable."""
    mine = [
        t
        for t in load_effective(db)
        if (t.account_id, t.asset_id) == (account_id, asset_id) and t.trade_date <= day
    ]
    if any(t.effective_type in DISPOSING for t in mine):
        return None
    lots = sorted(
        (x.acquired_on, x.remaining_qty)
        for x in current_book(db, day).lots
        if (x.account_id, x.asset_id) == (account_id, asset_id) and x.remaining_qty > 0
    )
    cost = sum(((t.quantity or ZERO) * (t.price or ZERO) for t in mine), ZERO)
    return _Open(tuple(lots), cost)


def find_split(o: _Open, units: Decimal, day: date) -> tuple[Decimal, Decimal, date] | None:
    """(from, to, latest possible date) of the one split that turns the purchases into exactly `units`, or
    None. Purchases after the split already count in new units, so every point in time is tried."""
    found = []
    for k in range(1, len(o.lots) + 1):
        if k < len(o.lots) and o.lots[k][0] == o.lots[k - 1][0]:
            continue  # a split does not fall between two purchases of one day
        before = sum((q for _, q in o.lots[:k]), ZERO)
        after = units - sum((q for _, q in o.lots[k:]), ZERO)
        if after <= 0:
            continue
        many, few = max(before, after), min(before, after)
        ratio = (many / few).to_integral_value()
        slack = UNIT * (len(o.lots) + 1) * ratio
        if 2 <= ratio <= MAX_SPLIT and abs(few * ratio - many) <= slack:
            one = Decimal(1)
            latest = o.lots[k][0] if k < len(o.lots) else day
            found.append((one, ratio, latest) if after > before else (ratio, one, latest))
    return found[0] if len(found) == 1 else None


def add_splits(db: Session, parsed: ParsedFile, account_id: int, source: str) -> None:
    """Append a split to a Holdings Report's rows where one explains the units at an unchanged cost."""
    if not any(t.account_id == account_id and t.type is TxnType.BUY for t in load_effective(db)):
        parsed.blocking.append("add the Trades Report first: this report is compared with its purchases")
        return
    for r in list(parsed.rows):
        h = r.candidate
        if not isinstance(h, NewStatementHolding) or r.status != "NEW":
            continue
        o = _open(db, account_id, h.asset_id, h.as_of)
        if o is None or not o.lots:
            continue
        cost = need_decimal(r.raw["invested_value"], "invested value")
        if abs(cost - o.cost) > UNIT + Decimal("0.01") * (len(o.lots) + 1):
            continue
        if (split := find_split(o, h.units, h.as_of)) is None:
            continue
        old, new, day = split
        action = NewCorporateAction(
            asset_id=h.asset_id, action_type=ActionType.SPLIT, ex_date=day, ratio_from=old, ratio_to=new,
            source_document=source,
        )  # fmt: skip
        parsed.rows.append(
            ParsedRow(
                len(parsed.rows) + 1, CORPORATE_ACTION, {"symbol": r.raw["symbol"]},
                key=("INDMONEY_SPLIT", h.asset_id, day, old, new), candidate=action,
                reason=f"{old}:{new} split worked out from the units at an unchanged cost; the reports give "
                f"no date, so the latest possible day is used",
            )
        )  # fmt: skip


def _plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


@dataclass(frozen=True)
class _Gap:
    asset_id: int
    ticker: str
    name: str
    units: Decimal
    cost: Decimal  # USD
    bought_on: frozenset[date]


def _gaps(db: Session, account_id: int) -> list[_Gap] | None:
    """Units of the latest Holdings Report that the ledger lacks. None: no such report is in the ledger."""
    rows = db.execute(
        text(
            """SELECT DISTINCT ON (h.asset_id) h.asset_id, h.as_of, h.units, a.ticker, a.name,
                      r.raw->>'invested_value' AS invested
               FROM statement_holdings h
               JOIN ref.assets a ON a.id = h.asset_id
               JOIN transaction_imports_raw r ON r.batch_id = h.import_batch_id
                    AND r.item_kind = 'STATEMENT_HOLDING'
                    AND CAST(r.candidate->>'asset_id' AS bigint) = h.asset_id
               WHERE h.account_id = :a AND h.as_of = (SELECT max(as_of) FROM statement_holdings
                                                      WHERE account_id = :a)
               ORDER BY h.asset_id, h.id DESC"""
        ),
        {"a": account_id},
    ).all()
    if not rows:
        return None
    out = []
    for r in rows:
        o = _open(db, account_id, r.asset_id, r.as_of)
        if o is None or r.invested is None:
            continue
        units = r.units - sum((q for _, q in o.lots), ZERO)
        if units > UNIT * (len(o.lots) + 1):
            cost = need_decimal(r.invested, "invested value") - o.cost
            out.append(_Gap(r.asset_id, r.ticker, r.name, units, cost, frozenset(d for d, _ in o.lots)))
    return out


def parse_tax_report(
    db: Session, path: Path, resolver: Resolver, account: str
) -> ParsedFile:  # the ledger decides what is missing, so this needs the database
    """Purchases made before the Trades Report starts. The tax report gives the day and the rupee value of
    each; the units and the dollar cost come from what the Holdings Report has beyond the ledger."""
    out = ParsedFile("INDMONEY_TAX")
    gaps = _gaps(db, resolver.account(account))
    if gaps is None:
        out.blocking.append("add the Trades Report and the Holdings Report first: they show what is missing")
        return out
    lots = read_tax_lots(path)
    names = {g.name: _plain(g.name) for g in gaps}
    for g in gaps:
        # INDmoney shortens the names: Nvidia here is NVIDIA Corporation in the tax report
        mine = [
            x
            for x in lots
            if _plain(x.name).startswith(names[g.name])
            and not any(len(o) > len(names[g.name]) and _plain(x.name).startswith(o) for o in names.values())
            and x.day not in g.bought_on
        ]
        try:
            _fill(out, g, mine, resolver, account, path.name)
        except ImportRowError as exc:
            out.rows.append(
                ParsedRow(
                    len(out.rows) + 1, TRANSACTION, {"stock": g.ticker}, status="REJECTED", reason=str(exc)
                )
            )
    if out.rows:
        out.warnings.append(
            "If you can get the Trades Reports of the earlier years, discard this preview and add those "
            "instead: once these estimates are in the ledger, the real purchases cannot be added here."
        )
        out.warnings.append(
            "These purchases are worked out: days and rupee values are from the tax report, total units and "
            "dollar cost of each stock from the Holdings Report. Only how the units divide between the "
            "purchases of one stock is an estimate, by their value at the end of the year."
        )
    if not gaps:
        out.warnings.append("Nothing is missing: the ledger already has every unit of the Holdings Report.")
    return out


def _fill(
    out: ParsedFile, g: _Gap, lots: list[TaxLot], resolver: Resolver, account: str, source: str
) -> None:
    if any(x.sold or x.year_end <= 0 for x in lots):
        out.warnings.append(f"{g.name}: left out, because some of it was sold.")
        return
    rates = [resolver.usd_inr(x.day) for x in lots]
    usd = [x.cost_inr / rate for x, (rate, _) in zip(lots, rates, strict=True)]
    total = sum(usd, ZERO)
    if not lots or abs(total - g.cost) > g.cost * COST_TOLERANCE:
        out.warnings.append(
            f"{g.name}: left out. ${g.cost:.2f} of purchases is missing from the ledger and this report "
            f"explains ${total:.2f}. It stays a difference to resolve."
        )
        return
    year_end = sum((x.year_end for x in lots), ZERO)
    units = [q8(g.units * x.year_end / year_end) for x in lots]
    units[-1] += g.units - sum(units, ZERO)
    for x, (rate, rate_type), dollars, quantity in zip(lots, rates, usd, units, strict=True):
        price = q8(g.cost * dollars / total / quantity)
        out.rows.append(
            make_row(
                len(out.rows) + 1,
                TRANSACTION,
                {"stock": x.name, "date": x.day.isoformat(), "cost_inr": str(x.cost_inr),
                 "year_end_inr": str(x.year_end)},
                lambda x=x, rate=rate, rate_type=rate_type, quantity=quantity, price=price: build_txn(  # type: ignore[misc]
                    resolver, source_kind="INDMONEY_TAX", source_document=source, account=account,
                    asset_ref=f"TICKER:{g.ticker}", type_name="BUY", trade_date=x.day, quantity=quantity,
                    price=price, currency="USD", fx_rate=rate, fx_rate_type=rate_type,
                ),
            )
        )  # fmt: skip


def flag_worked_out(db: Session, parsed: ParsedFile) -> None:
    """A Trades Report for the earlier years, uploaded later, would count those purchases twice."""
    last = {
        int(r.asset_id): r.day
        for r in db.execute(
            text(
                """SELECT t.asset_id, max(t.trade_date) AS day FROM transactions_effective t
                   JOIN import_batches b ON b.id = t.import_batch_id
                   WHERE b.source_kind = 'INDMONEY_TAX' GROUP BY t.asset_id"""
            )
        )
    }
    for r in parsed.rows:
        asset, day = getattr(r.candidate, "asset_id", None), getattr(r.candidate, "trade_date", None)
        if r.status == "NEW" and asset in last and day is not None and day <= last[asset]:
            r.status = "AMBIGUOUS"
            r.reason = "this period of the stock is already in the ledger, worked out from the tax report"


def note_unbought(db: Session, parsed: ParsedFile) -> None:
    """A dividend on a stock the ledger had not bought by then shows that earlier purchases are missing."""
    bought: dict[int, date] = {}
    for t in load_effective(db):
        if t.asset_id is not None and t.effective_type in ACQUIRING:
            bought[t.asset_id] = min(t.trade_date, bought.get(t.asset_id, t.trade_date))
    early = {
        r.raw["symbol"]
        for r in parsed.rows
        if isinstance(c := r.candidate, NewTxn)
        and c.asset_id is not None
        and c.trade_date <= bought.get(c.asset_id, c.trade_date)
    }
    if early:
        parsed.warnings.append(
            f"Paid before the first purchase in the ledger: {', '.join(sorted(early))}. "
            "Earlier purchases of these stocks are missing, so their return is too high until they are added."
        )
