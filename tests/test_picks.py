"""US purchases against an index fund, chip stocks and deposit costs (ADR-0057). Every figure is invented."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from arthashreni.analytics.picks import MAX_GAP, compare_to_index, deposit_costs, group_share
from arthashreni.analytics.valuation import AssetInfo, Position, value_position
from arthashreni.dq.measured import Measured, QualityStatus, day_stamp
from arthashreni.ledger.lots import build_lots
from arthashreni.ledger.types import TxnType
from tests.helpers import D, tx

OK, EST, STALE, MISSING, QUAR = (
    QualityStatus.OK,
    QualityStatus.ESTIMATED,
    QualityStatus.STALE,
    QualityStatus.MISSING,
    QualityStatus.QUARANTINED,
)
D1, D2, LAST, DAY = date(2026, 5, 4), date(2026, 6, 1), date(2026, 12, 29), date(2026, 12, 31)


def m(v: str, day: date, status: QualityStatus = OK, src: str = "p") -> Measured[Decimal]:
    return Measured(D(v), status, day_stamp(day), (src,))


INDEX = [(D1, m("100", D1, src="i")), (D2, m("200", D2, src="i")), (LAST, m("250", LAST, src="i"))]
NOW = m("250", LAST, src="i")


def buy(id: int, on: date, qty: str, price: str, asset: int = 1):  # type: ignore[no-untyped-def]
    cash = str(-D(qty) * D(price))
    return tx(id, TxnType.BUY, on, qty, price, asset=asset, fx="90", cash=cash)


def test_the_same_money_on_the_same_days_goes_into_the_index() -> None:
    lots = build_lots([buy(1, D1, "2", "10"), buy(2, D2, "1", "40", asset=2)], [], DAY).lots
    c = compare_to_index(lots, {1: m("15", LAST), 2: m("20", LAST)}, INDEX, NOW, DAY)
    assert (c.index, c.purchases, c.left_out, c.since) == ("VTI", 2, 0, D1)
    assert c.cost == Measured(D(60), OK, day_stamp(DAY), ("ledger",))
    # picks 2 x 15 + 1 x 20 = 50; index 20/100 x 250 + 40/200 x 250 = 100
    assert c.value == Measured(D(50), OK, day_stamp(LAST), ("ledger", "p"))
    assert c.index_value == Measured(D(100), OK, day_stamp(LAST), ("ledger", "i"))
    assert c.picks_return.value is not None and round(c.picks_return.value, 6) == D("-0.166667")
    assert c.index_return.value is not None and round(c.index_return.value, 6) == D("0.666667")
    assert c.difference.value is not None and round(c.difference.value, 6) == D("-0.833333")
    assert c.difference.as_of == day_stamp(LAST)


def test_sold_units_leave_with_their_share_of_the_cost() -> None:
    sold = tx(2, TxnType.SELL, D2, "3", "12", fx="90", cash="36")
    gone = [buy(3, D1, "1", "10", asset=2), tx(4, TxnType.SELL, D2, "1", "9", asset=2, fx="90", cash="9")]
    lots = build_lots([buy(1, D1, "4", "10"), sold, *gone], [], DAY).lots
    c = compare_to_index(lots, {1: m("15", LAST), 2: m("9", LAST)}, INDEX, NOW, DAY)
    assert (c.purchases, c.cost.value, c.value.value, c.index_value.value) == (1, D(10), D(15), D(25))


def test_a_purchase_that_cannot_be_compared_leaves_both_sides() -> None:
    early = date(2025, 1, 6)
    txns = [
        buy(1, D1, "2", "10"),
        buy(2, early, "9", "10"),
        buy(3, D1, "9", "10", 2),
        buy(4, D1, "9", "10", 3),
    ]
    prices = {1: m("15", LAST), 2: m("15", LAST, QUAR)}  # asset 3 has no price at all
    c = compare_to_index(build_lots(txns, [], DAY).lots, prices, INDEX, NOW, DAY)
    assert (c.purchases, c.left_out, c.since) == (1, 3, D1)
    assert (c.cost.value, c.value.value, c.index_value.value) == (D(20), D(30), D(50))
    note = "3 of 4 purchases have no price to compare and are left out"
    for x in (c.cost, c.value, c.index_value, c.picks_return, c.index_return, c.difference):
        assert x.status is EST and x.notes == (note,)


def test_the_last_close_before_the_purchase_is_used_if_it_is_recent_and_usable() -> None:
    lots = build_lots([buy(1, D1 + MAX_GAP, "1", "10")], [], DAY).lots
    held = (D1 + MAX_GAP, m("1", D1 + MAX_GAP, QUAR))
    before = (date(2026, 5, 1), m("50", date(2026, 5, 1)))
    c = compare_to_index(lots, {1: m("10", LAST)}, [before, INDEX[0], held], NOW, DAY)
    assert (c.purchases, c.index_value.value) == (1, D(25))
    newer = (date(2026, 5, 6), m("50", date(2026, 5, 6)))
    c = compare_to_index(lots, {1: m("10", LAST)}, [before, INDEX[0], newer, held], NOW, DAY)
    assert c.index_value.value == D(50)
    late = build_lots([buy(1, date(2026, 5, 10), "1", "10")], [], DAY).lots
    assert compare_to_index(late, {1: m("10", LAST)}, INDEX, NOW, DAY).left_out == 1


def test_a_stale_price_marks_the_result() -> None:
    lots = build_lots([buy(1, D1, "1", "10")], [], DAY).lots
    c = compare_to_index(lots, {1: m("15", LAST, STALE)}, INDEX, NOW, DAY)
    assert (c.value.status, c.index_value.status, c.difference.status) == (STALE, OK, STALE)


def test_nothing_to_compare_is_missing_not_zero() -> None:
    c = compare_to_index([], {}, [], NOW, DAY)
    assert (c.index, c.purchases, c.left_out, c.since) == ("VTI", 0, 0, None)
    for x in (c.cost, c.value, c.index_value, c.picks_return, c.index_return, c.difference):
        assert x == Measured(None, MISSING, day_stamp(DAY), (), ("no purchase can be compared with VTI",))


def held(id: int, cost: str, price: Measured[Decimal]):  # type: ignore[no-untyped-def]
    a = AssetInfo(id, f"Co {id}", "EQUITY_US", "USD", "US")
    return value_position(Position(1, a, D(2), D(cost) * 90, D(cost)), price, m("90", LAST), "FBIL_REF", DAY)


def test_group_share_and_the_return_of_each_side() -> None:
    rows = [("AMD", held(2, "40", m("15", LAST))), ("NVDA", held(1, "40", m("15", LAST))),
            (None, held(3, "50", m("30", LAST)))]  # fmt: skip
    g = group_share(rows, frozenset({"AMD", "NVDA"}), DAY)
    assert g.names == ("Co 1", "Co 2")
    assert g.share == Measured(D("0.5"), OK, day_stamp(LAST), ("ledger", "p"))
    assert (g.group_return.value, g.rest_return.value) == (D("-0.25"), D("0.2"))
    none = group_share(rows, frozenset(), DAY)
    assert (none.names, none.share.value, none.group_return.value) == ((), D(0), None)
    assert none.group_return == Measured(None, MISSING, day_stamp(DAY), (), ("no such holding",))
    assert none.share.as_of == day_stamp(LAST)
    empty = group_share([], frozenset({"AMD"}), DAY)
    assert empty.share == Measured(None, MISSING, day_stamp(DAY), (), ("no US holdings",))


def test_a_holding_without_a_price_makes_the_share_missing() -> None:
    rows = [("AMD", held(1, "40", m("15", LAST))), ("KO", held(2, "40", m("15", LAST, QUAR)))]
    g = group_share(rows, frozenset({"AMD"}), DAY)
    assert (g.share.value, g.group_return.value, g.rest_return.value) == (None, D("-0.25"), None)


def sent(id: int, on: date, inr: str, gst: str, usd: str, account: int = 7):  # type: ignore[no-untyped-def]
    out = tx(
        id + 2, TxnType.FX_CONVERSION, on, asset=None, account=account, fx="90", cash=str(D(inr) - D(gst))
    )
    return [
        tx(id, TxnType.DEPOSIT, on, asset=None, account=account, cash=inr),
        tx(id + 1, TxnType.TAX, on, asset=None, account=account, cash=f"-{gst}"),
        type(out)(**{**out.__dict__, "net_cash_orig": D(usd)}),
    ]


def test_deposit_costs() -> None:
    other = [
        tx(20, TxnType.DEPOSIT, D1, asset=None, account=1, cash="9999"),  # a rupee account
        tx(21, TxnType.TAX, D1, asset=5, account=7, cash="-7"),  # tax on a holding
        *sent(30, date(2027, 1, 1), "500", "45", "5"),  # after the day asked for
    ]
    txns = [*sent(1, D1, "1045", "45", "10"), *sent(4, D2, "2045", "45", "20"), *other]
    c = deposit_costs(txns, {D1: m("95", D1), D2: m("98", D2)}, DAY)
    assert (c.deposits, c.unrated) == (2, 0)
    assert c.sent_inr == Measured(D(3090), OK, day_stamp(DAY), ("ledger",))
    assert c.tax_inr == Measured(D(90), OK, day_stamp(DAY), ("ledger",))
    assert c.tax_share.value is not None and round(c.tax_share.value, 6) == D("0.029126")
    # 3000 paid for 30 dollars worth 950 + 1960 = 2910
    assert c.margin_inr == Measured(D(90), OK, day_stamp(D2), ("ledger", "p"))
    assert c.margin_share.value == D("0.03")


def test_a_conversion_without_a_reference_rate_is_left_out_and_said() -> None:
    txns = [*sent(1, D1, "1045", "45", "10"), *sent(4, D2, "2045", "45", "20")]
    c = deposit_costs(txns, {D1: m("95", D1), D2: m("98", D2, QUAR)}, DAY)
    assert (c.deposits, c.unrated, c.margin_inr.value, c.margin_share.value) == (2, 1, D(50), D("0.05"))
    assert c.margin_inr.status is EST
    assert c.margin_inr.notes == ("1 of 2 conversions have no reference rate and are left out",)
    none = deposit_costs(txns, {}, DAY)
    assert (none.unrated, none.sent_inr.value, none.tax_inr.value) == (2, D(3090), D(90))
    gone = Measured(None, MISSING, day_stamp(DAY), (), ("no conversion with a reference rate",))
    assert none.margin_inr == none.margin_share == gone
    nothing = deposit_costs([], {}, DAY)
    assert (nothing.deposits, nothing.unrated, nothing.tax_share.value) == (0, 0, None)


@pytest.mark.usefixtures("ledger_db")
def test_build_picks_reads_the_ledger_prices_and_rates(tmp_path: Path) -> None:
    from arthashreni.db.session import session_scope
    from arthashreni.ingestion.sources.contract import Window
    from arthashreni.ingestion.sources.manual import ManualPrices
    from arthashreni.ingestion.sources.registry import sync_registry
    from arthashreni.ingestion.sources.runner import run_adapter
    from arthashreni.ledger.assets import add_asset
    from arthashreni.ledger.models import NewTxn
    from arthashreni.ledger.repository import add_account, insert_transaction
    from arthashreni.portfolio import build_picks, build_report

    csv = tmp_path / "prices.csv"
    csv.write_text(
        "asset_ref,valid_at,close,currency,price_type\n"
        "TICKER:XNYS:VTI,2026-11-02,100,USD,CLOSE\nTICKER:XNYS:VTI,2026-11-03,110,USD,CLOSE\n"
        "TICKER:XNAS:AMD,2026-11-03,30,USD,CLOSE\n"
    )
    day = date(2026, 11, 3)
    with session_scope("demo") as db:
        sync_registry(db)
        acc = add_account(db, platform="INDMONEY", account_kind="BROKER", label="US-ACC")
        ids = {
            t: add_asset(db, "demo", asset_class=k, name=t, currency="USD", country="US", ticker=t, exchange_mic=x)
            for t, k, x in (("VTI", "ETF_US", "XNYS"), ("AMD", "EQUITY_US", "XNAS"))
        }  # fmt: skip
        insert_transaction(
            db,
            NewTxn(
                account_id=acc, asset_id=ids["AMD"], type=TxnType.BUY, trade_date=date(2026, 11, 2), quantity=D(1),
                price=D(20), currency="USD", fx_rate=D(90), fx_rate_type="BROKER_ACTUAL", net_cash_orig=D(-20),
                net_cash_inr=D(-1800), source_document="invented",
            ),
            fp="picks-1",
        )  # fmt: skip
    res = run_adapter("demo", ManualPrices(csv), Window(date(2026, 11, 1), day), offline=True)
    assert res.status == "OK"
    with session_scope("demo") as db:
        p = build_picks(db, "demo", build_report(db, "demo", day))
    assert (p.comparison.purchases, p.comparison.left_out) == (1, 0)
    assert (p.comparison.picks_return.value, p.comparison.index_return.value) == (D("0.5"), D("0.1"))
    assert (p.chips.names, p.chips.share.value) == (("AMD",), D(1))
    assert p.deposits.deposits == 0
