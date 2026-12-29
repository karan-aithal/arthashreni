"""Routine changes over HTTP (ADR-0041): what is stored, what is refused, and that a savings statement only
proposes a figure."""

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from arthashreni.api import manage
from arthashreni.api.app import app
from arthashreni.api.auth import hash_password
from arthashreni.core.config import get_settings
from arthashreni.db.session import session_scope
from arthashreni.ingestion import bank
from arthashreni.ingestion.sources.runner import RunResult
from arthashreni.ledger.assets import add_asset
from arthashreni.ledger.repository import add_account
from arthashreni.policy import store as pstore

pytestmark = pytest.mark.usefixtures("ledger_db")
PASSWORD = "correct horse battery"  # pragma: allowlist secret


@pytest.fixture(scope="module")
def client(ledger_db: str) -> Any:
    with session_scope("demo") as db:
        add_asset(
            db,
            "demo",
            asset_class="MF",
            name="Manage Fund",
            currency="INR",
            country="IN",
            isin="ZZMANAGE0001",
        )
        add_account(db, platform="ZERODHA_COIN", account_kind="MF_FOLIO", label="Manage Coin", currency="INR")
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


def test_budget_is_kept_with_its_history(client: TestClient) -> None:
    for wrong in ("0", "-5", "NaN", "10.005"):
        body = {"amount": wrong, "effective_from": "2026-01-01"}
        assert client.post("/budget", json=body).status_code == 422, wrong
    for amount, start in (("10000", "2026-01-01"), ("12000", "2026-06-01")):
        assert client.post("/budget", json={"amount": amount, "effective_from": start}).status_code == 201
    with session_scope("demo") as db:
        found = [pstore.budget_for(db, date(2026, m, 1)) for m in (5, 6)]
    assert [b and b[1] for b in found] == [Decimal(10000), Decimal(12000)]


def test_a_sip_is_added_once_confirmed_and_ended(client: TestClient) -> None:
    o = client.get("/manage").json()
    today = date.today()
    due = today - timedelta(days=1)
    sip = {
        "asset_id": next(a["id"] for a in o["assets"] if a["name"] == "Manage Fund"),
        "account_id": next(a["id"] for a in o["accounts"] if a["name"] == "Manage Coin"),
        "amount": "1000",
        "day": due.day,
        "start": f"{due:%Y-%m-%d}",
    }
    assert client.post("/sips", json={**sip, "asset_id": 999999}).status_code == 422
    assert client.post("/sips", json={**sip, "end": "2020-01-01"}).status_code == 422
    sid = client.post("/sips", json=sip).json()["id"]
    assert client.post("/sips", json=sip).status_code == 409  # a second click must not commit it twice
    assert [w["id"] for w in client.get("/manage").json()["waiting"]] == [sid]

    paid = {"on": f"{due}", "units": "10", "nav": "99.995", "stamp_duty": "0.05"}
    assert client.post(f"/sips/{sid}/confirm", json={**paid, "units": "11"}).status_code == 409
    assert client.post(f"/sips/{sid}/confirm", json=paid).status_code == 201
    assert client.post(f"/sips/{sid}/confirm", json=paid).status_code == 409
    assert client.get("/manage").json()["waiting"] == []

    assert client.post(f"/sips/{sid}/end", json={"on": "2020-01-01"}).status_code == 422
    assert client.post(f"/sips/{sid}/end", json={"on": f"{today}"}).status_code == 200
    assert client.post(f"/sips/{sid}/end", json={"on": f"{today}"}).status_code == 409
    assert client.get("/manage").json()["sips"] == []


def test_a_reserve_takes_money_in_only(client: TestClient) -> None:
    new = {"name": " Rainy day ", "kind": "CASH_RESERVE", "target": "60000"}
    rid = client.post("/reserves", json=new).json()["id"]
    assert client.post("/reserves", json={**new, "kind": "IPO_SINKING_FUND"}).status_code == 409
    entry = {"kind": "TRANSFER_IN", "amount": "7000", "on": "2026-06-01"}
    assert client.post(f"/reserves/{rid}/entries", json=entry).status_code == 201
    assert client.post(f"/reserves/{rid}/entries", json={**entry, "kind": "USE"}).status_code == 422
    assert client.post("/reserves/999999/entries", json=entry).status_code == 404
    with session_scope("demo") as db:
        [r] = [r for r in pstore.reserve_balances(db) if r.id == rid]
    assert (r.name, r.available_inr, r.target_inr) == ("Rainy day", Decimal(7000), Decimal(60000))


def _csv(last: date) -> bytes:
    """Random deposits, and 10,000 leaving for the recurring deposit each month."""
    a, b = last - timedelta(days=62), last - timedelta(days=31)
    rows = [
        (a, "Opening Balance", "", "", "500"),
        (a, "DEPOSIT", "", "23000", "23500"),
        (a, "TO RD", "10000", "", "13500"),
        (b, "DEPOSIT", "", "27000", "40500"),
        (b, "TO RD", "10000", "", "30500"),
        (last, "CASH", "1500", "", "29000"),
    ]
    return (
        "Date,Particulars,Debit,Credit,Balance\n" + "\n".join(",".join(map(str, r)) for r in rows)
    ).encode()


def test_a_savings_statement_only_proposes_its_closing_balance(client: TestClient) -> None:
    before = client.get("/policy").json()["context"]
    path, name = "/emergency-fund/from-statement", {"name": "po.csv"}
    r = client.post(path, params=name, content=_csv(date.today())).json()
    assert (r["proposed"], r["certainty"], r["fixed"]) == ("29000.00", "KNOWN", ["10000.00"])
    assert r["balance"]["status"] == "ok"
    first = r["months"][0]
    assert [first[k]["value"] for k in ("money_in", "fixed_out", "other_out", "balance")] == [
        "23000.00", "10000.00", "0", "13500.00",
    ]  # fmt: skip
    old = client.post(path, params=name, content=_csv(date.today() - timedelta(days=90))).json()
    assert (old["certainty"], old["balance"]["status"]) == ("ASSUMED", "stale")
    assert client.get("/policy").json()["context"] == before

    # the same balance again, then an older statement than the figure in use
    save = {"emergency_fund_inr": {"value": r["proposed"], "certainty": "KNOWN"}}
    assert client.post("/policy/context", json=save).status_code == 200
    again = client.post(path, params=name, content=_csv(date.today())).json()
    assert (again["already_saved"], again["saved_later"]) == (True, None)
    client.post("/policy/context", json={"emergency_fund_inr": {"value": "31000", "certainty": "KNOWN"}})
    late = client.post(path, params=name, content=_csv(date.today() - timedelta(days=90))).json()
    assert (late["already_saved"], late["saved_later"]) == (False, date.today().isoformat())


def test_a_post_office_mini_statement_gives_the_balance_and_the_rd_instalments(client: TestClient) -> None:
    path = "/emergency-fund/from-statement"
    sample = (Path(__file__).parent / "fixtures" / "post_office_mini.xls").read_bytes()  # invented figures
    r = client.post(path, params={"name": "OpMiniStatement.xls"}, content=sample)
    assert r.status_code == 200, r.text
    assert (r.json()["proposed"], r.json()["fixed"]) == ("9500.00", ["4000.00"])
    assert [m["balance"]["value"] for m in r.json()["months"]] == ["6000.00", "9500.00"]
    bad = client.post(path, params={"name": "x.xls"}, content=b"not a workbook")
    assert bad.status_code == 422 and "not a readable" in bad.text


def test_a_post_office_file_that_does_not_fit_is_refused() -> None:
    top = ["Effective Available Balance:", "INR 100.00Cr."]
    for rows, why in (
        ([["01-02-2026", "X", "Cr.", "5.00"]], "no available balance"),  # the RD's transaction history
        ([top], "no transaction rows"),
        ([top, ["01-02-2026", "X", "5.00"]], "unreadable transaction"),
        ([top, ["01-02-2026", "X", "Cr.", "500.00"], ["01-01-2026", "Y", "Cr.", "5.00"]], "do not fit"),
        ([top, ["01-01-2026", "X", "Cr.", "5.00"], ["01-02-2026", "Y", "Cr.", "5.00"]], "order"),
        ([["Effective Available Balance:", "?"]], "unreadable balance"),
    ):
        with pytest.raises(bank.StatementError, match=why):
            bank._post_office_rows(rows)


def test_the_months_of_a_savings_statement_add_up() -> None:
    s = bank.savings(bank.parse([f"0{d}/0{m}/2026 X {a} {b}" for d, m, a, b in (
        (1, 1, "1.00", "100.00"), (2, 1, "50.00", "150.00"), (3, 1, "20.00", "130.00"), (4, 1, "20.00", "110.00"),
        (1, 2, "20.00", "90.00"), (2, 2, "5.00", "95.00"),
    )]))  # fmt: skip
    assert s.fixed == ()  # twice in one month: not a monthly instalment
    for earlier, later in zip(s.months, s.months[1:], strict=False):
        assert earlier.balance + later.money_in - later.fixed_out - later.other_out == later.balance


def test_differences_and_quarantine_need_a_reason(client: TestClient) -> None:
    for path, body in (
        ("/reconciliations/999999/accept", {}),
        ("/quarantine/999999/resolve", {"resolution": "ACCEPTED"}),
    ):
        assert client.post(path, json={**body, "reason": "  "}).status_code == 422
        assert client.post(path, json={**body, "reason": "checked"}).status_code == 409
    with session_scope("demo") as db:
        qid = db.execute(
            text(
                "INSERT INTO dq_quarantine (table_name, row_ref, check_name, detail) "
                "VALUES ('raw_payloads', '1', 'schema', '{}') RETURNING id"
            )
        ).scalar_one()
    done = {"resolution": "REJECTED", "reason": "wrong file"}
    assert client.post(f"/quarantine/{qid}/resolve", json=done).status_code == 200
    assert client.post(f"/quarantine/{qid}/resolve", json=done).status_code == 409


def test_fetch_now_reports_each_source(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(manage, "run_daily", lambda ds, day: [RunResult("amfi_nav", "OK", stored=5)])
    [r] = client.post("/sources/ingest").json()
    assert (r["status"], r["stored"], r["detail"]) == ("OK", 5, "amfi_nav: ")
    with manage._ingest_lock:
        assert client.post("/sources/ingest").status_code == 409


def test_every_write_needs_a_session_and_its_csrf_token(client: TestClient) -> None:
    paths = [r.path for r in manage.router.routes if "POST" in getattr(r, "methods", ())]
    assert len(paths) == 10
    for path in paths:
        url = path.replace("{mandate_id}", "1").replace("{reserve_id}", "1")
        url = url.replace("{reconciliation_id}", "1").replace("{item_id}", "1")
        assert TestClient(app).post(url, json={}).status_code == 401, url
        assert client.post(url, json={}, headers={"X-CSRF-Token": "wrong"}).status_code == 403, url
    assert TestClient(app).get("/manage").status_code == 401
