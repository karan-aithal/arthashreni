"""Expected SIP instalments (ADR-0035): due days, matching to the ledger, and the units check. No database."""

from datetime import date
from decimal import Decimal

import pytest

from arthashreni.ledger.types import TxnRow, TxnType
from arthashreni.policy.envelope import Mandate
from arthashreni.policy.sip import due_date, instalments, units_problem

D = Decimal
NOV = date(2026, 11, 1)


def mandate(id: int = 1, day: int = 6, amount: str = "2000", start: date = date(2025, 1, 1),
            end: date | None = None, status: str = "ACTIVE", account: int = 1) -> Mandate:  # fmt: skip
    return Mandate(id, 7, account, D(amount), day, "ZERODHA_COIN", start, end, status)


def buy(id: int, on: date, paid: str = "2000", type: TxnType = TxnType.SIP, asset: int = 7,
        account: int = 1) -> TxnRow:  # fmt: skip
    return TxnRow(
        id, asset, account, type, on, D(10), D(200), "INR", None, None, D(0), D(0), D(0), -D(paid), -D(paid)
    )


def matched(mandates: list[Mandate], txns: list[TxnRow], period: date = NOV) -> dict[int, int | None]:
    return {i.mandate.id: i.transaction_id for i in instalments(mandates, txns, [period])}


def test_due_day_respects_month_length_and_the_mandate_dates() -> None:
    assert due_date(mandate(day=31), date(2027, 2, 1)) == date(2027, 2, 28)
    assert due_date(mandate(day=6), NOV) == date(2026, 11, 6)
    assert due_date(mandate(start=date(2026, 11, 6)), NOV) == date(2026, 11, 6)
    assert due_date(mandate(start=date(2026, 11, 7)), NOV) is None  # began after this month's day
    assert due_date(mandate(end=date(2026, 11, 6)), NOV) == date(2026, 11, 6)
    assert due_date(mandate(end=date(2026, 11, 5)), NOV) is None
    assert due_date(mandate(status="PAUSED"), NOV) is None


@pytest.mark.parametrize(
    ("on", "hit"),
    [
        (date(2026, 11, 5), False),
        (date(2026, 11, 6), True),
        (date(2026, 11, 16), True),
        (date(2026, 11, 17), False),
    ],
)
def test_a_purchase_counts_from_the_due_day_to_ten_days_after(on: date, hit: bool) -> None:
    assert matched([mandate()], [buy(50, on)]) == {1: 50 if hit else None}


def test_a_plain_buy_must_be_close_to_the_mandate_but_a_sip_row_need_not_be() -> None:
    on = date(2026, 11, 6)
    assert matched([mandate()], [buy(50, on, "1980", TxnType.BUY)]) == {1: 50}
    assert matched([mandate()], [buy(50, on, "2020", TxnType.BUY)]) == {1: 50}
    assert matched([mandate()], [buy(50, on, "1979.99", TxnType.BUY)]) == {1: None}
    assert matched([mandate()], [buy(50, on, "2500", TxnType.SIP)]) == {1: 50}
    assert matched([mandate()], [buy(50, on, "2000", TxnType.SWITCH_IN)]) == {1: None}


def test_another_asset_or_account_does_not_match() -> None:
    on = date(2026, 11, 6)
    assert matched([mandate()], [buy(50, on, asset=8), buy(51, on, account=2)]) == {1: None}


def test_one_purchase_settles_one_instalment_and_the_closest_wins() -> None:
    a, b = mandate(1, day=1), mandate(2, day=5)
    assert matched([a, b], [buy(50, date(2026, 11, 5))]) == {1: None, 2: 50}  # nearer in days
    big = mandate(3, day=5, amount="3000")
    assert matched([b, big], [buy(60, date(2026, 11, 5), "3000"), buy(61, date(2026, 11, 6))]) == {
        2: 61,
        3: 60,
    }
    assert matched([b], [buy(70, date(2026, 11, 5)), buy(71, date(2026, 11, 5))]) == {2: 70}


def test_other_rows_do_not_stop_the_search() -> None:
    on = date(2026, 11, 6)
    txns = [buy(1, on, type=TxnType.SELL), buy(2, on, asset=8), buy(3, on)]
    assert matched([mandate(1, account=2), mandate(2)], txns) == {1: None, 2: 3}


def test_states_and_order_across_months() -> None:
    out = instalments([mandate()], [buy(50, date(2026, 10, 6))], [NOV, date(2026, 10, 1)])
    assert [(i.due, i.state(date(2026, 11, 5))) for i in out] == [
        (date(2026, 10, 6), "RECORDED"),
        (date(2026, 11, 6), "UPCOMING"),
    ]
    assert out[1].state(date(2026, 11, 6)) == "WAITING"


def test_units_must_explain_the_amount() -> None:
    assert units_problem(D("38.910"), D("51.3981"), D("2000"), D("0.10")) is None
    # exactly at the limit: NAV 100 allows 100 x 0.0005 + 0.01 = 0.06
    assert units_problem(D("10"), D("100"), D("1000.06"), D(0)) is None
    assert units_problem(D("10"), D("100"), D("999.94"), D(0)) is None
    wrong = units_problem(D("10"), D("100"), D("1000.07"), D(0))
    assert wrong == (
        "units 10 x NAV 100 = 1000.00, but amount less stamp duty is 1000.07; "
        "check the figures against the platform's confirmation"
    )
    assert units_problem(D("10"), D("100"), D("1001"), D("1")) is None  # stamp duty buys no units


@pytest.mark.parametrize(
    "bad", [("0", "1", "1", "0"), ("1", "0", "1", "0"), ("1", "1", "0", "0"), ("1", "1", "1", "-1")]
)
def test_non_positive_figures_are_refused(bad: tuple[str, ...]) -> None:
    out = units_problem(*(D(x) for x in bad))
    assert out == "units, NAV and amount must be positive and stamp duty not negative"
