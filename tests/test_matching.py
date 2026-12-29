"""Payments for investments against the ledger (ADR-0048). Every figure here is invented."""

from datetime import date, timedelta
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from arthashreni.ledger.types import TxnRow, TxnType
from arthashreni.matching import Line, Matching, Purchase, match, purchases
from arthashreni.spending import Month, Paid, Stored

D = Decimal
TODAY = date(2026, 12, 29)


def month(m: int, *paid: Paid, account: str = "SBI", whole: bool = True, total: str | None = None) -> Stored:
    invested = D(total) if total else sum((p.amount for p in paid), D(0))
    first = date(2026, m, 1)
    data = Month(first, first, date(2026, m, 28), 9, whole, D(0), {"investment": invested}, {}, paid)
    return Stored(m, account, data)


def paid(m: int, d: int, amount: str = "1000.00", platform: str | None = "ZERODHA") -> Paid:
    return Paid(date(2026, m, d), platform, D(amount))


def bought(id: int, m: int, d: int, amount: str = "999.95", platform: str = "ZERODHA_COIN") -> Purchase:
    return Purchase(id, date(2026, m, d), platform, f"Fund {id}", D(amount))


def states(r: Matching) -> list[str]:
    return [x.state for x in r.lines]


def test_three_sips_paid_on_the_last_day_match_the_next_month() -> None:
    stored = [month(10), month(11, *[paid(11, 30)] * 3), month(12)]
    r = match(stored, [bought(1, 12, 1), bought(2, 12, 1), bought(3, 12, 1)], TODAY)
    assert states(r) == ["IN_LEDGER"] * 3 and (r.problems, r.unread, r.unchecked) == (0, (), 0)
    assert {x.asset for x in r.lines} == {"Fund 1", "Fund 2", "Fund 3"}
    assert r.lines[0].bought_on == date(2026, 12, 1) and r.lines[0].amount.source_ids == (
        "statement_month:11",
    )


def test_a_payment_without_units_waits_ten_days_and_then_is_a_problem() -> None:
    stored = [month(12, paid(12, 18), paid(12, 19))]
    r = match(stored, [], TODAY)
    assert [(x.state, x.day.day) for x in r.lines] == [("NOT_IN_LEDGER", 18), ("WAITING", 19)]
    assert r.problems == 1


def test_only_the_same_platform_amount_and_window_match() -> None:
    def one(p: Paid, b: Purchase) -> str:
        return next(x.state for x in match([month(11, p)], [b], TODAY).lines if x.account)

    assert one(paid(11, 4), bought(1, 11, 14)) == "IN_LEDGER"
    assert one(paid(11, 4), bought(1, 11, 15)) == "NOT_IN_LEDGER"
    assert one(paid(11, 4), bought(1, 11, 3)) == "NOT_IN_LEDGER"
    assert one(paid(11, 4), bought(1, 11, 4, "990.00")) == "IN_LEDGER"
    assert one(paid(11, 4), bought(1, 11, 4, "989.99")) == "NOT_IN_LEDGER"
    assert one(paid(11, 4, platform="INDMONEY"), bought(1, 11, 5)) == "NOT_IN_LEDGER"
    assert one(paid(11, 4, platform="INDMONEY"), bought(1, 11, 5, platform="INDMONEY")) == "IN_LEDGER"
    assert one(paid(11, 4, platform=None), bought(1, 11, 5)) == "IN_LEDGER"


def test_a_named_platform_and_the_closest_day_win() -> None:
    r = match([month(11, paid(11, 2, platform=None), paid(11, 1), paid(11, 4))], [bought(1, 11, 5)], TODAY)
    assert [x.day.day for x in r.lines if x.state == "IN_LEDGER"] == [4]


def test_a_purchase_without_a_payment_counts_only_when_every_paying_account_is_covered() -> None:
    lone = bought(1, 11, 5)  # may have been paid from 26 October
    known = [month(9, paid(9, 1)), month(10), month(11)]
    r = match(known, [lone], TODAY)
    assert states(r) == ["NOT_IN_LEDGER", "NO_PAYMENT"] or states(r) == ["NO_PAYMENT", "NOT_IN_LEDGER"]
    line: Line = next(x for x in r.lines if x.state == "NO_PAYMENT")
    assert (line.asset, line.account, line.amount.source_ids) == ("Fund 1", None, ("transaction:1",))
    for stored in (
        [known[0], known[2]],  # October missing
        [known[0], month(10, whole=False), known[2]],
        [known[0], month(10, total="500.00"), known[2]],  # saved before single payments were kept
        [*known, month(8, paid(8, 1), account="HDFC")],  # another account that pays Zerodha, not covered
        [month(10), month(11)],  # no account is known to pay Zerodha
        [],
    ):
        r = match(stored, [lone], TODAY)
        assert "NO_PAYMENT" not in states(r) and r.unchecked == 1
    assert match([known[0], month(10, total="500.00")], [], TODAY).unread == (date(2026, 10, 1),)
    wallet = match(known, [bought(1, 11, 5, platform="ZERODHA_KITE")], TODAY)
    assert "NO_PAYMENT" not in states(wallet) and wallet.unchecked == 0


def test_only_purchases_and_deposits_of_known_platforms_are_compared() -> None:
    def row(id: int, type: TxnType, account: int, cash: str) -> TxnRow:
        return TxnRow(id, 7, account, type, date(2026, 11, 5), D(1), D(1), "INR", None, None, D(0), D(0), D(0), D(cash), D(cash))  # fmt: skip

    rows = [
        row(1, TxnType.BUY, 1, "-1000"),
        row(2, TxnType.SELL, 1, "1000"),
        row(3, TxnType.DEPOSIT, 2, "5000"),
        row(4, TxnType.SIP, 1, "-1000"),
        row(5, TxnType.BUY, 3, "-10000"),  # a post office deposit
    ]
    found = purchases(rows, {1: "ZERODHA_COIN", 2: "INDMONEY", 3: "OTHER"}, {7: "Demo Fund"})
    assert [(p.id, p.asset, p.amount) for p in found] == [
        (1, "Demo Fund", D(1000)), (3, "Demo Fund", D(5000)), (4, "Demo Fund", D(1000)),
    ]  # fmt: skip


days = st.dates(date(2026, 10, 1), date(2026, 12, 28))


@given(st.lists(days, max_size=8), st.lists(days, max_size=8))
def test_every_payment_is_shown_once_and_no_purchase_settles_two(out: list[date], units: list[date]) -> None:
    stored = [month(m, *[Paid(d, "ZERODHA", D(1000)) for d in out if d.month == m]) for m in (9, 10, 11, 12)]
    bought_ = [Purchase(n, d, "ZERODHA_COIN", str(n), D(1000)) for n, d in enumerate(units)]
    r = match(stored, bought_, TODAY)
    settled = [x for x in r.lines if x.state == "IN_LEDGER"]
    lone = [x for x in r.lines if x.state == "NO_PAYMENT"]
    assert sorted(x.day for x in r.lines if x.account) == sorted(out)
    assert len({x.asset for x in settled}) == len(settled)
    assert len(settled) + len(lone) + r.unchecked == len(units)
    assert all(x.bought_on and timedelta(0) <= x.bought_on - x.day <= timedelta(days=10) for x in settled)
