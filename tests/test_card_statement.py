"""SBI Card statements in spend tracking (ADR-0043). Every statement here is invented."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from arthashreni import spending
from arthashreni.api.app import app
from arthashreni.api.auth import hash_password
from arthashreni.core.config import get_settings
from arthashreni.db.session import session_scope
from arthashreni.dq.measured import QualityStatus
from arthashreni.ingestion import bank
from arthashreni.ingestion.card import is_card, parse_card

D = Decimal
PASSWORD = "correct horse battery"  # pragma: allowlist secret
SEP = ["GSTIN of SBI Card : X", "for Statement Period: 20 Sep 26 to 19 Oct 26",
       "2,900.00", "40,000.00 50.00", "1,010.00 2,308.18 589.82", "1,012.00 2,900.00",
       "30 Sep 26 PAYMENT RECEIVED 000DP1 1,000.00 C",
       "19 Oct 26 ANNUAL FEE CHARGED (EXCL TAX 89.82) 500.00 D", "IGST DB @ 18.00% 89.82 D",
       "19 Sep 26 UPI-Demo Late 8.18 D", "25 Sep 26 UPI-SWIGGY 300.00 D",
       "02 Oct 26 UPI-Demo Rent 2,000.00 D", "03 Oct 26 UPI-SWIGGY 10.00 C",
       "0.00 0.00 0.00"]  # fmt: skip
OCT = ["GSTIN of SBI Card : X", "for Statement Period: 20 Oct 26 to 19 Nov 26",
       "2,900.00 400.00 0.00", "2,900.00 400.00",
       "30 Oct 26 PAYMENT RECEIVED 000DP2 2,900.00 C", "31 Oct 26 UPI-Zepto 300.00 D",
       "01 Nov 26 UPI-Zepto 100.00 D"]  # fmt: skip


def swap(lines: list[str], old: str, new: str) -> list[str]:
    assert sum(old in x for x in lines) == 1
    return [x.replace(old, new) for x in lines]


def test_rows_are_proved_by_the_account_summary() -> None:
    s = parse_card(SEP)
    assert is_card(SEP) and s.card_period == (date(2026, 9, 20), date(2026, 10, 19))
    assert [r.day for r in s.rows] == sorted(r.day for r in s.rows)
    tax = next(r for r in s.rows if r.description.startswith("IGST"))
    assert (tax.day, tax.amount) == (date(2026, 10, 19), D("-89.82"))  # the day of its fee
    assert sum(r.amount for r in s.rows) == D("-1888.00")


@pytest.mark.parametrize(
    ("lines", "why"),
    [
        (swap(SEP, "UPI-Demo Rent 2,000.00 D", "UPI-Demo Rent 2,001.00 D"), "add up"),
        ([x for x in SEP if "Demo Late" not in x], "add up"),
        (swap(SEP, "UPI-SWIGGY 300.00 D", "UPI-SWIGGY 300.00 M"), "add up"),  # an instalment: not understood
        (swap(SEP, "1,012.00 2,900.00", "1,012.00 2,950.00"), "total due"),
        (SEP[:3], "no transactions"),
        (["IGST DB @ 18.00% 89.82 D", *SEP], "no date"),
        (["for Statement Period: 20 Sep 26 to 19 Oct 26"], "not an SBI Card"),
    ],
)  # fmt: skip
def test_a_statement_that_does_not_agree_is_refused(lines: list[str], why: str) -> None:
    with pytest.raises(bank.StatementError, match=why):
        parse_card(lines)


def stored(account: str, *months: spending.Month) -> list[spending.Stored]:
    return [spending.Stored(i, account, m) for i, m in enumerate(months)]


def test_two_statements_make_a_whole_month_and_no_rupee_is_lost() -> None:
    a, b = (spending.monthly(parse_card(x), {}) for x in (SEP, OCT))
    assert [(m.first_day.day, m.last_day.day, m.whole) for m in a] == [(20, 30, False), (1, 19, False)]
    assert a[0].totals["uncategorised"] == D("8.18")  # posted late: billed in this statement
    assert sum(m.money_out for m in a) == D("2898.00") and a[1].money_in == D("10.00")
    [october] = spending.join_parts(stored(spending.CARD, b[0], a[1]))
    assert (october.data.whole, october.data.money_out) == (True, D("2889.82"))
    [gap] = spending.join_parts(
        stored(spending.CARD, b[0], spending.replace(a[1], last_day=date(2026, 10, 18)))
    )
    assert not gap.data.whole


def test_a_card_bill_is_not_counted_beside_its_purchases() -> None:
    october = date(2026, 10, 1)
    card = spending.Month(october, october, date(2026, 10, 31), 3, True, D(0),
                          {"food": D(700), "card_payment": D(50), spending.RECEIVED: D(900)})  # fmt: skip

    def month(bill: str) -> spending.MonthFigures:
        paid = spending.Month(october, october, date(2026, 10, 31), 2, True, D(0),
                              {"card_payment": D(bill), "rent": D(5000)})  # fmt: skip
        [m] = spending.overview([*stored("Bank", paid), *stored(spending.CARD, card)]).months
        assert sum((c.value or D(0) for c in m.categories.values()), D(0)) == m.spent.value
        assert spending.RECEIVED not in m.categories
        return m

    # 900 of 1500 went to this card; 600 to one without a statement; 50 was spent with the card itself
    assert (month("1500").spent.value, month("1500").categories["card_payment"].value) == (D(6350), D(650))
    # the bank shows less than the card received: another bank paid, nothing goes below zero
    assert month("400").spent.value == D(5750)


@pytest.fixture(scope="module")
def client(ledger_db: str) -> Any:
    engine = create_engine(get_settings().db_owner_url.get_secret_value())
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO ref.local_user (id, username, password_hash) VALUES (1, 'demo', :h)"),
            {"h": hash_password(PASSWORD)},
        )
    engine.dispose()
    c = TestClient(app)
    assert c.post("/auth/login", json={"username": "demo", "password": PASSWORD}).status_code == 200
    c.headers["X-CSRF-Token"] = c.get("/auth/me").json()["csrf_token"]
    return c


def test_upload_saves_the_parts_under_the_cards_own_name(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def send(action: str, lines: list[str], account: str = "My bank") -> Any:
        monkeypatch.setattr(bank, "read_lines", lambda *_: lines)
        params = {"name": "card.pdf", "account": account}
        return client.post(f"/spending/{action}", params=params, content=b"%PDF")

    p = send("preview", SEP).json()
    assert p["account"] == spending.CARD and [m["skipped"] for m in p["months"]] == [None, None]
    assert send("save", SEP).json() == {"saved": 2, "skipped": 0}
    assert send("save", OCT).json() == {"saved": 2, "skipped": 0}
    assert send("save", SEP).json() == {
        "saved": 2,
        "skipped": 0,
    }  # read again: a new version, not a second part
    with session_scope("demo") as db:
        months = {s.data.month.month: s for s in spending.load_months(db)}
    assert {s.account for s in months.values()} == {spending.CARD} and sorted(months) == [9, 10, 11]
    assert (months[10].data.money_out, months[10].data.whole) == (D("2889.82"), True)
    shown = client.get("/spending").json()["months"]
    assert [m["spent"]["status"] for m in shown] == ["estimated", "ok", "estimated"]
    assert shown[1]["spent"]["value"] == "2889.82" and QualityStatus.OK.value == "ok"
    lines = ["Opening Balance 1,000.00", "01/10/2026 UPI-SHOP-a@bank 400.00 600.00"]
    assert send("save", lines, spending.CARD).status_code == 422  # a bank cannot take the card's name
