"""INDmoney US-stock reports.

`parse_trades` and `parse_holdings` read the real Trades and Holdings Reports (XLSX, layout of December 2026,
ADR-0050). The Trades Report gives no rupee rate, so the stored reference rate of the trade day is used and
named as such.

`parse_dividends` and `parse_deposits` read the Dividends and the Deposit and Withdrawal (LRS) Reports
(ADR-0053).

`parse_statement` reads this project's own sample layout, kept for entries typed by hand. Its columns are in
`SAMPLE_HEADER`.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel

from arthashreni.ingestion import detect
from arthashreni.ingestion.build import build_txn
from arthashreni.ingestion.common import (
    STATEMENT_HOLDING,
    TRANSACTION,
    ImportRowError,
    NeedsReview,
    ParsedFile,
    ParsedRow,
    Resolver,
    make_row,
    need_decimal,
    parse_date,
    parse_decimal,
)
from arthashreni.ingestion.tables import read_labels, read_table
from arthashreni.ledger.models import NewStatementHolding, NewTxn
from arthashreni.ledger.types import CASH_SIGN, ZERO, TxnType, q8

REQUIRED = {"trade_date", "txn_type", "usd_inr_rate", "amount_usd"}
SAMPLE_HEADER = (
    "trade_date,symbol,exchange,txn_type,quantity,price_usd,fees_usd,tax_usd,amount_usd,"
    "usd_inr_rate,reference_id"
)  # fmt: skip
_MIC = {"NASDAQ": "XNAS", "NYSE": "XNYS", "XNAS": "XNAS", "XNYS": "XNYS"}


def parse_statement(path: Path, resolver: Resolver, account: str) -> ParsedFile:
    out = ParsedFile("INDMONEY")
    out.warnings.append("This is the ASSUMED sample layout, not an INDmoney export: check every row.")
    for i, raw in enumerate(read_table(path, REQUIRED), start=1):

        def build(r: dict[str, str] = raw) -> tuple[tuple[object, ...], BaseModel]:
            type_name = r["txn_type"].strip().upper()
            try:
                txn_type = TxnType(type_name)
            except ValueError as exc:
                raise ImportRowError(f"unknown txn_type {type_name!r}") from exc
            symbol = r.get("symbol", "").strip()
            asset_ref = None
            if symbol:
                exchange = r.get("exchange", "").strip().upper()
                if exchange not in _MIC:
                    raise ImportRowError(f"unknown exchange {exchange!r} (use NASDAQ/NYSE or the MIC)")
                asset_ref = f"TICKER:{_MIC[exchange]}:{symbol}"
            amount = parse_decimal(r.get("amount_usd"))
            sign = CASH_SIGN.get(txn_type)
            net_cash = None
            if amount is not None and amount != 0:
                net_cash = amount if sign is None else abs(amount) * sign
            return build_txn(
                resolver,
                source_kind="INDMONEY",
                source_document=path.name,
                account=account,
                asset_ref=asset_ref,
                type_name=type_name,
                trade_date=parse_date(r["trade_date"]),
                quantity=parse_decimal(r.get("quantity")),
                price=parse_decimal(r.get("price_usd")),
                currency="USD",
                fx_rate=need_decimal(r["usd_inr_rate"], "usd_inr_rate"),
                fx_rate_type="BROKER_ACTUAL",
                fees=parse_decimal(r.get("fees_usd")),
                taxes=parse_decimal(r.get("tax_usd")),
                net_cash_orig=net_cash,
                external_id=r.get("reference_id", ""),
            )

        out.rows.append(make_row(i, TRANSACTION, dict(raw), build))
    return out


# ---- the real reports ------------------------------------------------------------------------------------

TRADES_REQUIRED = {"trade_date", "ticker", "side", "quantity", "price", "amount", "commission", "status"}
HOLDINGS_REQUIRED = {"symbol", "quantity", "cost_price", "invested_value", "market_price", "market_value"}
_SIDES = {"BUY": TxnType.BUY, "SELL": TxnType.SELL}
CENT = Decimal("0.01")


def _totals_problems(path: Path, rows: list[dict[str, str]]) -> list[str]:
    """The report prints its own totals. A file that does not add up to them is incomplete or changed."""
    printed = read_labels(path, TRADES_REQUIRED)
    problems = []

    def check(label: str, found: Decimal) -> None:
        stated = need_decimal(printed.get(label), label)
        if abs(stated - found) > CENT:
            problems.append(f"the report states {label} {stated}, its rows give {found}")

    def total(column: str, side: str | None = None) -> Decimal:
        return sum(
            (
                need_decimal(r[column], column)
                for r in rows
                if side is None or r["side"].strip().upper() == side
            ),
            ZERO,
        )

    check("total_trades", Decimal(len(rows)))
    check("total_buy_amount", total("amount", "BUY"))
    check("total_sell_amount", total("amount", "SELL"))
    check("total_commission", total("commission"))
    return problems


def parse_trades(path: Path, resolver: Resolver, account: str) -> ParsedFile:
    out = ParsedFile("INDMONEY")
    # the disclaimer below the table fills only the first column
    rows = [r for r in read_table(path, TRADES_REQUIRED) if r["ticker"] or r["side"]]
    out.blocking += _totals_problems(path, rows)
    out.warnings.append(
        "The report has no rupee rate: cost in rupees uses the stored reference rate of each trade day, "
        "not the rate your bank charged. Splits and dividends are not in this report."
    )
    for i, raw in enumerate(rows, start=1):

        def build(r: dict[str, str] = raw) -> tuple[tuple[object, ...], BaseModel]:
            if r["status"].strip().upper() != "FILLED":
                raise NeedsReview(f"order status {r['status']!r}: only FILLED orders are read")
            side = _SIDES.get(r["side"].strip().upper())
            if side is None:
                raise ImportRowError(f"unknown side {r['side']!r}")
            quantity, price = need_decimal(r["quantity"], "quantity"), need_decimal(r["price"], "price")
            amount = need_decimal(r["amount"], "amount")
            if abs(quantity * price - amount) > CENT:
                raise ImportRowError(f"quantity x price = {quantity * price:.4f}, the report says {amount}")
            day = parse_date(r["trade_date"])
            asset_ref = f"TICKER:{r['ticker'].strip().upper()}"
            resolver.asset(asset_ref)  # an unknown stock is reported before a missing rate
            rate, rate_type = resolver.usd_inr(day)
            return build_txn(
                resolver,
                source_kind="INDMONEY",
                source_document=path.name,
                account=account,
                asset_ref=asset_ref,
                type_name=side,
                trade_date=day,
                quantity=q8(quantity),  # the ledger keeps 8 decimals, the report gives 9
                price=price,
                currency="USD",
                fx_rate=rate,
                fx_rate_type=rate_type,
                fees=need_decimal(r["commission"], "commission"),
            )

        out.rows.append(make_row(i, TRANSACTION, dict(raw), build))
    return _period(out)


def parse_holdings(path: Path, resolver: Resolver, account: str) -> ParsedFile:
    """Units to reconcile the ledger with, and the market price of each stock (ADR-0051). The average cost is
    not imported: the ledger works out its own."""
    out = ParsedFile("INDMONEY")
    as_of: date = parse_date(read_labels(path, HOLDINGS_REQUIRED).get("as_of_date", ""))
    out.period_end = as_of
    rows = [r for r in read_table(path, HOLDINGS_REQUIRED) if r["quantity"]]
    if any(r["market_price"] for r in rows):
        out.warnings.append(
            f"Adding this report also saves its market prices for {as_of}. They value these stocks until a "
            "newer price is known, and are marked estimated: the report gives no time of day."
        )
    for i, raw in enumerate(rows, start=1):

        def build(r: dict[str, str] = raw) -> tuple[tuple[object, ...], BaseModel]:
            units, price = need_decimal(r["quantity"], "quantity"), parse_decimal(r["market_price"])
            if price is not None:
                value = need_decimal(r["market_value"], "market value")
                if abs(units * price - value) > CENT:
                    raise ImportRowError(f"quantity x price = {units * price:.4f}, the report says {value}")
            holding = NewStatementHolding(
                account_id=resolver.account(account),
                asset_id=resolver.asset(f"TICKER:{r['symbol'].strip().upper()}").id,
                as_of=as_of,
                units=q8(units),
                source_document=path.name,
                price=price,
            )
            return ("INDMONEY_HOLDINGS", account, holding.asset_id, as_of), holding

        out.rows.append(make_row(i, STATEMENT_HOLDING, dict(raw), build))
    return out


# ---- dividends and deposits (ADR-0053) -------------------------------------------------------------------

DIVIDENDS_REQUIRED = {"symbol", "name", "date_of_credit", "gross_dividend", "tax_withheld", "net_dividend"}
DEPOSITS_REQUIRED = {
    "transaction_date", "money_movement", "inr_amount", "gst_charged", "tcs_charged_indicative",
    "bank_fixed_fee", "exchange_rate", "usd_amount",
}  # fmt: skip


def _period(out: ParsedFile) -> ParsedFile:
    days = [r.candidate.trade_date for r in out.rows if isinstance(r.candidate, NewTxn)]
    if days:
        out.period_start, out.period_end = min(days), max(days)
    return out


def parse_dividends(path: Path, resolver: Resolver, account: str) -> ParsedFile:
    """Each dividend as it reached the INDmoney balance: net cash, with the US tax withheld beside it."""
    out = ParsedFile("INDMONEY")
    out.warnings.append(
        "The report has no rupee rate: rupee values use the stored reference rate of the day of credit."
    )
    rows = [r for r in read_table(path, DIVIDENDS_REQUIRED) if r["date_of_credit"]]
    for i, raw in enumerate(rows, start=1):

        def build(r: dict[str, str] = raw) -> tuple[tuple[object, ...], BaseModel]:
            gross, tax = need_decimal(r["gross_dividend"], "gross"), need_decimal(r["tax_withheld"], "tax")
            net = need_decimal(r["net_dividend"], "net")
            if abs(gross - tax - net) > CENT:  # each figure is rounded to a cent on its own
                raise ImportRowError(f"gross {gross} less tax {tax} is not the net {net}")
            day = parse_date(r["date_of_credit"])
            asset_ref = f"TICKER:{r['symbol'].strip().upper()}"
            resolver.asset(asset_ref)
            rate, rate_type = resolver.usd_inr(day)
            return build_txn(
                resolver, source_kind="INDMONEY", source_document=path.name, account=account,
                asset_ref=asset_ref, type_name=TxnType.DIVIDEND, trade_date=day, currency="USD",
                fx_rate=rate, fx_rate_type=rate_type, taxes=tax, net_cash_orig=net,
            )  # fmt: skip

        out.rows.append(make_row(i, TRANSACTION, dict(raw), build))
    return _period(out)


def parse_deposits(path: Path, resolver: Resolver, account: str) -> ParsedFile:
    """Rupees sent to INDmoney. Three rows each: the deposit as it left the bank, the GST, and the dollars
    bought with the rest at the rate INDmoney charged."""
    out = ParsedFile("INDMONEY")
    rows = [r for r in read_table(path, DEPOSITS_REQUIRED) if r["money_movement"]]
    printed = read_labels(path, DEPOSITS_REQUIRED)
    for label, column in (
        ("total_funds_converted_inr", "inr_amount"),
        ("total_gst_paid_inr", "gst_charged"),
        ("total_funds_usd", "usd_amount"),
    ):
        found = sum((parse_decimal(r[column]) or ZERO for r in rows), ZERO)
        # with a withdrawal the totals may be sums or differences; such a row waits for the investor anyway
        if all(r["money_movement"].strip().upper() == "DEPOSIT" for r in rows):
            stated = need_decimal(printed.get(label), label)
            if abs(stated - found) > CENT:
                out.blocking.append(f"the report states {label} {stated}, its rows give {found}")

    for raw in rows:

        def add(
            kind: TxnType, currency: str, orig: Decimal, inr: Decimal, rate: Decimal | None = None,
            r: dict[str, str] = raw,
        ) -> None:  # fmt: skip
            def build() -> tuple[tuple[object, ...], BaseModel]:
                return build_txn(
                    resolver, source_kind="INDMONEY", source_document=path.name, account=account,
                    asset_ref=None, type_name=kind, trade_date=parse_date(r["transaction_date"]),
                    currency=currency, fx_rate=rate, fx_rate_type="BROKER_ACTUAL" if rate else None,
                    net_cash_orig=orig, net_cash_inr=inr,
                )  # fmt: skip

            out.rows.append(make_row(len(out.rows) + 1, TRANSACTION, dict(r), build))

        try:
            inr, gst, rate, usd = _deposit(raw)
        except (ImportRowError, NeedsReview) as exc:
            status = "AMBIGUOUS" if isinstance(exc, NeedsReview) else "REJECTED"
            row = ParsedRow(len(out.rows) + 1, TRANSACTION, dict(raw), status=status, reason=str(exc))
            out.rows.append(row)
            continue
        add(TxnType.DEPOSIT, "INR", inr, inr)
        if gst:
            add(TxnType.TAX, "INR", -gst, -gst)
        add(TxnType.FX_CONVERSION, "USD", usd, inr - gst, rate)
    return _period(out)


def _deposit(r: dict[str, str]) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """(rupees sent, GST, rate, dollars) of one deposit whose figures agree."""
    if r["money_movement"].strip().upper() != "DEPOSIT":
        raise NeedsReview(f"{r['money_movement']!r}: only deposits are read so far")
    if parse_decimal(r["tcs_charged_indicative"]) or parse_decimal(r["bank_fixed_fee"]):
        raise NeedsReview("TCS or a bank fee was charged: how the report counts it is not known yet")
    inr, gst = need_decimal(r["inr_amount"], "INR amount"), parse_decimal(r["gst_charged"]) or ZERO
    rate, usd = need_decimal(r["exchange_rate"], "exchange rate"), need_decimal(r["usd_amount"], "USD amount")
    if min(inr, rate, usd) <= 0 or not ZERO <= gst < inr:
        raise ImportRowError("a deposit needs positive amounts, and GST below the amount sent")
    if abs((inr - gst) / rate - usd) > CENT:
        raise ImportRowError(f"{inr} less GST {gst} at {rate} is ${(inr - gst) / rate:.2f}, not ${usd}")
    return inr, gst, rate, usd


def names(path: Path, kind: str) -> dict[str, str]:
    """Ticker -> name of every stock in a report. The Trades Report has no names, the deposits no stocks."""
    if kind == detect.INDMONEY_DEPOSITS:
        return {}
    if kind == detect.INDMONEY_TRADES:
        return {
            t: t
            for r in read_table(path, TRADES_REQUIRED)
            if r["side"] and (t := r["ticker"].strip().upper())
        }
    dividends = kind == detect.INDMONEY_DIVIDENDS
    return {
        r["symbol"].strip().upper(): " ".join(r["name"].split())
        for r in read_table(path, DIVIDENDS_REQUIRED if dividends else HOLDINGS_REQUIRED)
        if r["date_of_credit" if dividends else "quantity"]
    }


# ---- the tax report --------------------------------------------------------------------------------------

TAX_SHEET = "Schedule FA"
TAX_REQUIRED = {
    "name_of_the_entity", "date_of_acquiring_interest", "initial_value_of_investment", "closing_balance",
    "total_gross_proceeds_from_sale_or_redemption_of_investment_during_the_period",
}  # fmt: skip


@dataclass(frozen=True)
class TaxLot:
    name: str
    day: date
    cost_inr: Decimal
    year_end: Decimal  # INR
    sold: bool


def read_tax_lots(path: Path) -> list[TaxLot]:
    """The purchases Schedule FA lists: every foreign share held during the calendar year."""
    out = []
    for r in read_table(path, TAX_REQUIRED, sheet=TAX_SHEET):
        if not r["date_of_acquiring_interest"]:
            continue  # the disclaimer
        sold = need_decimal(
            r["total_gross_proceeds_from_sale_or_redemption_of_investment_during_the_period"], "sale proceeds"
        )
        out.append(
            TaxLot(
                r["name_of_the_entity"],
                parse_date(r["date_of_acquiring_interest"]),
                need_decimal(r["initial_value_of_investment"], "initial value"),
                need_decimal(r["closing_balance"], "closing balance"),
                sold != 0,
            )
        )
    return sorted(out, key=lambda x: x.day)


def first_day(path: Path, kind: str | None) -> date | None:
    """The earliest day a report needs a USD/INR rate for. None: it needs none."""
    if kind == detect.INDMONEY_TAX:
        return min((x.day for x in read_tax_lots(path)), default=None)
    if kind == detect.INDMONEY_TRADES:
        days = [r["trade_date"] for r in read_table(path, TRADES_REQUIRED) if r["ticker"]]
    elif kind == detect.INDMONEY_DIVIDENDS:
        days = [d for r in read_table(path, DIVIDENDS_REQUIRED) if (d := r["date_of_credit"])]
    else:
        return None
    return min(map(parse_date, days), default=None)
