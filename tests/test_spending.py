"""Spend tracking (ADR-0037). Every statement here is invented."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from arthashreni import spending
from arthashreni.api.app import app
from arthashreni.api.auth import hash_password
from arthashreni.core.config import get_settings
from arthashreni.db.session import session_scope
from arthashreni.dq.measured import QualityStatus
from arthashreni.ingestion import bank

D = Decimal
PASSWORD = "correct horse battery"  # pragma: allowlist secret
HEAD = "Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance"


def csv(*rows: tuple[str, str, str], opening: str | None = "10000.00") -> bytes:
    """(date, narration, signed amount) rows with a running balance."""
    lines, balance = [HEAD], D(opening or "10000.00")
    if opening:
        lines.append(f"01/10/2026,Opening Balance {opening},,,")
    for day, what, amount in rows:
        a = D(amount)
        balance += a
        lines.append(f"{day},{what},{-a if a < 0 else ''},{a if a > 0 else ''},{balance}")
    return "\n".join(lines).encode()


OCT = (
    ("01/10/2026", "NEFT CR-HDFC0000001-DEMO CORP", "50000.00"),
    ("03/10/2026", "UPI-DEMO LANDLORD-x@bank", "-15000.00"),
    ("09/10/2026", "UPI-SWIGGY-x@bank", "-500.25"),
    ("30/10/2026", "ACH D- INDIAN CLEARING CORP-1", "-3000.00"),
)
NOV = (
    ("02/11/2026", "UPI-DEMO LANDLORD-x@bank", "-15000.00"),
    ("29/11/2026", "UPI-SWIGGY-x@bank", "-499.75"),
)


def statement(*rows: tuple[str, str, str], tmp: Any, opening: str | None = "10000.00") -> bank.Statement:
    path = tmp / "s.csv"
    path.write_bytes(csv(*rows, opening=opening))
    return bank.parse(bank.read_lines(path))


def test_months_split_by_category_and_a_label_wins(tmp_path: Any) -> None:
    s = statement(*OCT, *NOV, tmp=tmp_path)
    october, november = spending.monthly(s, {})
    assert october.totals == {
        "uncategorised": D("15000.00"),
        "food": D("500.25"),
        "investment": D("3000.00"),
    }
    assert (october.money_in, october.money_out, october.whole) == (D("50000.00"), D("18500.25"), True)
    assert spending.spent(october) == D("15500.25") and spending.not_spent(october) == D("3000.00")
    assert november.whole and november.last_day == date(2026, 11, 29)
    labelled = spending.monthly(s, {"DEMOLANDLORD": "rent", "SWIGGY": "own_transfer"})[1]
    assert labelled.totals == {"rent": D("15000.00"), "own_transfer": D("499.75")}
    top = spending.payees(s, {})[0]
    assert (top.name, top.category, top.payments, top.total) == (
        "DEMOLANDLORD",
        "uncategorised",
        2,
        D("30000.00"),
    )


def test_edge_months_that_may_be_cut_short_are_marked(tmp_path: Any) -> None:
    assert not spending.monthly(statement(*OCT, opening=None, tmp=tmp_path), {})[0].whole
    late = spending.monthly(statement(*OCT[1:], *NOV[:1], tmp=tmp_path), {})
    assert [m.whole for m in late] == [True, False]
    assert not spending.monthly(statement(*OCT[2:], tmp=tmp_path), {})[0].whole


def test_one_payee_paid_in_two_ways_is_mixed() -> None:
    day = date(2026, 10, 1)
    rows = (
        bank.Row(day, "UPI-DEMO SHOP-rent", D("-1.00"), D("9.00")),
        bank.Row(day, "UPI-DEMO SHOP-gift", D("-1.00"), D("8.00")),
        bank.Row(day, "123", D("-1.00"), D("7.00")),  # no name to label
    )
    assert [(p.name, p.category) for p in spending.payees(bank.Statement(rows, ()), {})] == [
        ("DEMOSHOP", "mixed")
    ]


@pytest.mark.property
@given(
    st.lists(
        st.tuples(
            st.dates(date(2026, 1, 1), date(2026, 6, 30)),
            st.sampled_from(["UPI-SWIGGY-a", "UPI-X Y-b", "ATM 1", "EMI LOAN", "123", "SIP"]),
            st.integers(-10_000_000, 10_000_000).filter(bool),
        ),
        min_size=1,
        max_size=40,
    ),
    st.dictionaries(st.sampled_from(["SWIGGY", "XY"]), st.sampled_from(spending.CATEGORIES)),
)
def test_no_rupee_is_lost_or_counted_twice(raw: list[tuple[date, str, int]], labels: dict[str, str]) -> None:
    rows = tuple(bank.Row(d, w, D(a) / 100, D(0)) for d, w, a in sorted(raw))
    months = spending.monthly(bank.Statement(rows, ()), labels)
    out = sum((-r.amount for r in rows if r.amount < 0), D(0))
    assert sum((m.money_out for m in months), D(0)) == out
    assert sum((spending.spent(m) + spending.not_spent(m) for m in months), D(0)) == out
    assert sum((m.money_in for m in months), D(0)) == sum((r.amount for r in rows if r.amount > 0), D(0))
    assert all(
        sum((p.amount for p in m.investments), D(0)) == m.totals.get("investment", D(0)) for m in months
    )
    assert all(m.unsorted >= 0 and m.unsorted + sum(m.income.values(), D(0)) == m.money_in for m in months)
    assert sum(m.rows for m in months) == len(rows)


def month(n: int, out: str, whole: bool = True) -> spending.Month:
    return spending.Month(
        date(2026, n, 1), date(2026, n, 1), date(2026, n, 28), 5, whole, D("9.00"), {"rent": D(out)}
    )


def test_the_overview_adds_accounts_and_averages_only_complete_months() -> None:
    stored = [
        spending.Stored(1, "A", month(1, "100.00")),
        spending.Stored(2, "A", month(2, "200.00")),
        spending.Stored(3, "A", month(3, "400.00")),
        spending.Stored(4, "B", month(2, "50.00")),
        spending.Stored(5, "A", month(4, "1.00", whole=False)),
        spending.Stored(6, "B", month(4, "1.00")),
    ]
    o = spending.overview(stored)
    assert [m.month.month for m in o.months] == [4, 3, 2, 1]
    april, march, february, january = o.months
    assert february.spent.value == D("250.00") and february.spent.status is QualityStatus.OK
    assert march.without == ("B",) and march.spent.status is QualityStatus.ESTIMATED
    assert "no statement for B" in march.spent.notes
    assert april.spent.status is QualityStatus.ESTIMATED and spending.PARTIAL in april.spent.notes
    assert january.without == ("B",)  # B's spending may have existed before its first statement here
    assert (o.average_spent.value, o.average_months) == (D("250.00"), 1)
    assert [m.month.month for m in spending.overview(stored, limit=1).months] == [4]
    empty = spending.overview([])
    assert empty.months == () and empty.average_spent.status is QualityStatus.MISSING


def test_money_in_is_sorted_by_label_then_word() -> None:
    def kind(description: str, **payers: str) -> str:
        row = bank.Row(date(2026, 10, 1), description, D("1.00"), D("9.00"))
        return spending.kind_in(row, {"ME": "own_transfer", "SHOP": "food"}, payers)

    assert kind("CMS/ DEMO SALARY FOR OCT 26/DEMO LIMITED") == "salary"
    assert kind("123:Int.Pd:30-06-2026 to 29-09-2026") == kind("INTEREST CREDIT") == "interest"
    assert kind("NEFT CR-HDFC0000001-ME-X") == "own_transfer"  # the label of money out holds here too
    assert kind("REV-IMPS-1-ME-X") == "refund"  # a transfer that came back is not a new one
    assert kind("UPI-SHOP-a@bank") == kind("UPI-FRIEND-a@bank") == "uncategorised"
    assert kind("UPI-FRIEND-a@bank", FRIEND="refund") == "refund"
    assert kind("REV-ME-X", ME="other_income") == "other_income"


def test_the_savings_rate_needs_complete_months_and_known_income() -> None:
    def m(
        n: int, income: dict[str, Decimal], money_in: str = "1000.00", whole: bool = True
    ) -> spending.Month:
        return spending.Month(
            date(2026, n, 1), date(2026, n, 1), date(2026, n, 28), 5, whole, D(money_in),
            {"rent": D("300.00"), "investment": D("500.00")}, income,
        )  # fmt: skip

    months = [
        m(1, {"salary": D("990.00"), "interest": D("10.00")}),
        m(2, {"salary": D("500.00"), "own_transfer": D("400.00"), "refund": D("50.00")}),  # 50 unsorted
        m(3, {"salary": D("1000.00")}, whole=False),
        m(4, {}),  # saved before money in was sorted
    ]
    o = spending.overview([spending.Stored(i, "A", x) for i, x in enumerate(months)])
    april, march, february, january = o.months
    assert (january.income.value, january.saved.value) == (D("1000.00"), D("700.00"))  # investments are saved
    assert (january.savings_rate.value, january.savings_rate.status) == (D("0.7000"), QualityStatus.OK)
    assert (february.income.value, february.unsorted.value) == (D("500.00"), D("50.00"))
    assert (february.savings_rate.value, february.savings_rate.status) == (
        D("0.4000"),
        QualityStatus.ESTIMATED,
    )
    assert february.savings_rate.notes == ("50.00 INR of money in is not sorted",)
    assert march.savings_rate.value is None and "complete statement" in march.savings_rate.notes[0]
    assert (
        april.savings_rate.value is None and "read the bank statements again" in april.savings_rate.notes[0]
    )
    assert (o.average_income.value, o.savings_rate.value, o.income_months) == (D("750.00"), D("0.6000"), 2)
    assert o.average_months == 3 and o.savings_rate.status is QualityStatus.ESTIMATED
    overspent = spending.overview([spending.Stored(1, "A", m(1, {"interest": D("100.00")}))])
    assert overspent.savings_rate.value == D("-2.0000")


# ---- database and HTTP -----------------------------------------------------------------------------------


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


def send(c: TestClient, action: str, body: bytes, account: str = "Bank", name: str = "s.csv") -> Any:
    return c.post(f"/spending/{action}", params={"name": name, "account": account}, content=body)


def test_preview_label_save_and_read_again(client: TestClient) -> None:
    both = csv(*OCT, *NOV)
    p = send(client, "preview", both).json()
    assert p["rows"] == 6 and [m["skipped"] for m in p["months"]] == [None, None]
    assert p["months"][0]["uncategorised"]["value"] == "15000.00"
    assert client.get("/spending").json()["months"] == []  # a preview stores nothing
    assert client.post("/spending/labels", json={"labels": {"DEMOLANDLORD": "rent"}}).json() == {"saved": 1}
    assert send(client, "preview", both).json()["months"][0]["uncategorised"]["value"] == "0.00"
    assert send(client, "save", both).json() == {"saved": 2, "skipped": 0}
    o = client.get("/spending").json()
    assert o["accounts"] == [{"key": "Bank", "name": "Bank", "card": False}]
    assert o["categories"] == ["rent", "investment", "food"]
    assert [m["month"] for m in o["months"]] == ["2026-11-01", "2026-10-01"]
    assert o["months"][1]["categories"]["rent"]["value"] == "15000.00"
    assert o["average_spent"]["value"] == "15500.00" and o["average_months"] == 2

    # a statement that covers less never replaces the month; the same one read again does, once
    assert send(client, "save", csv(*OCT[:3])).json() == {"saved": 0, "skipped": 1}
    client.post("/spending/labels", json={"labels": {"SWIGGY": "other"}})
    assert send(client, "save", both).json() == {"saved": 2, "skipped": 0}
    again = client.get("/spending").json()
    assert again["months"][1]["categories"]["other"]["value"] == "500.25"
    assert again["average_spent"]["value"] == "15500.00"
    # a payer's label makes money in count as income, and the months can then be saved again
    read = send(client, "preview", both).json()
    assert [m["income"]["status"] for m in read["months"] if m["unsorted"]["value"] == "50000.00"] == [
        "estimated"
    ]
    [payer] = read["payers"]
    assert (payer["payee"], payer["category"], payer["total"]["value"]) == (
        "DEMOCORP",
        "uncategorised",
        "50000.00",
    )
    assert again["months"][1]["savings_rate"]["value"] is None
    assert client.post("/spending/labels", json={"payers": {"DEMOCORP": "salary"}}).json() == {"saved": 1}
    assert send(client, "save", both).json() == {"saved": 1, "skipped": 1}
    october = client.get("/spending").json()["months"][1]
    assert (october["income"]["value"], october["saved"]["value"]) == ("50000.00", "34499.75")
    assert (october["savings_rate"]["value"], october["savings_rate"]["status"]) == ("0.6900", "ok")
    unchanged = send(client, "preview", both).json()["months"]
    assert [m["skipped"] for m in unchanged] == ["already saved, and nothing has changed"] * 2
    # another bank's fuller statement, sent under this account, adds up to less
    other = csv(("01/10/2026", "A", "1.00"), *[(f"{d:02}/10/2026", "B", "-1.00") for d in range(2, 32)])
    assert "right account" in send(client, "preview", other).json()["months"][0]["skipped"]
    assert send(client, "save", other).json() == {"saved": 0, "skipped": 1}
    # the same statement under another account name would count everything twice
    assert send(client, "save", both, account="Typo").json() == {"saved": 0, "skipped": 2}
    skipped = send(client, "preview", both, account="Typo").json()["months"][0]["skipped"]
    assert skipped == "the same month is already saved for account Bank"


def test_no_statement_row_is_stored_and_months_cannot_be_changed(client: TestClient) -> None:
    send(client, "save", csv(*OCT, *NOV))
    with session_scope("demo") as db:
        columns = db.execute(
            text(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = 'demo' AND table_name IN ('spend_months', 'spend_totals', 'spend_income', 'spend_investments')"
            )
        ).all()
        assert not {c.column_name for c in columns} & {"description", "narration", "payee", "password"}
        assert db.execute(text("SELECT count(*) FROM raw_payloads")).scalar_one() == 0
    for table in (
        "spend_months",
        "spend_totals",
        "spend_payees",
        "spend_income",
        "spend_payers",
        "spend_investments",
    ):
        with pytest.raises(DBAPIError), session_scope("demo") as db:
            db.execute(text(f"DELETE FROM {table}"))  # noqa: S608


def test_bad_input_is_refused(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    assert send(client, "preview", b"x", name="s.txt").status_code == 422
    assert "could not read" in send(client, "preview", b"a,b\n1,2\n").json()["detail"]
    assert "could not read" in send(client, "preview", b"zip", name="s.xlsx").json()["detail"]
    assert "too few rows" in send(client, "preview", csv(OCT[0], opening=None)).json()["detail"]
    assert send(client, "save", csv(*OCT), account=" ").status_code == 422
    for payers in ({"A": "rent"}, {"": "salary"}):
        assert client.post("/spending/labels", json={"payers": payers}).status_code == 422
    for labels in ({"A": "nonsense"}, {"": "rent"}):
        assert client.post("/spending/labels", json={"labels": labels}).status_code == 422
    seen: list[str | None] = []

    def locked(_: Any, password: str | None = None) -> list[str]:
        seen.append(password)
        raise bank.StatementError("cannot open the PDF: Incorrect password error.")

    monkeypatch.setattr(bank, "read_lines", locked)
    r = client.post(
        "/spending/preview",
        params={"name": "s.pdf", "account": "Bank"},
        content=b"%PDF",
        headers={"X-Statement-Password": "p%C3%A9%20s"},  # pragma: allowlist secret
    )
    assert seen == ["pé s"] and "password" in r.json()["detail"] and "pé s" not in r.text


def test_every_write_needs_a_session_and_its_csrf_token(client: TestClient) -> None:
    for path in ("preview?name=s.csv&account=A", "save?name=s.csv&account=A", "labels", "accounts"):
        assert TestClient(app).post(f"/spending/{path}", content=b"x").status_code == 401
        wrong = client.post(f"/spending/{path}", content=b"x", headers={"X-CSRF-Token": "wrong"})
        assert wrong.status_code == 403
    assert TestClient(app).get("/spending").status_code == 401
