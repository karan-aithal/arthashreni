"""Context and IPS setup over HTTP (ADR-0038): what is stored, what is refused, and that only an explicit
approval makes an IPS count."""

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
from arthashreni.ledger.assets import add_asset
from arthashreni.policy import store as pstore

pytestmark = pytest.mark.usefixtures("ledger_db")
PASSWORD = "correct horse battery"  # pragma: allowlist secret
BANDS = {"asset_class_bands": {"MF": {"low": "0", "high": "1"}}}


@pytest.fixture(scope="module")
def client(ledger_db: str) -> Any:
    with session_scope("demo") as db:
        add_asset(
            db, "demo", asset_class="MF", name="Setup Fund", currency="INR", country="IN", isin="ZZSETUPMF001"
        )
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


def test_figures_are_stored_as_exact_text_all_or_none(client: TestClient) -> None:
    bad = {"emergency_fund_inr": {"value": "1000"}, "loans_emi_inr": {"value": "-1"}}
    assert client.post("/policy/context", json=bad).status_code == 422
    for wrong in (
        {"nope": {"value": "1"}},
        {"income_stable": {"value": "yes"}},
        {"planned_expenses": {"value": [{"date": "soon"}]}},
        {"emergency_fund_inr": {"value": "NaN"}},
    ):
        assert client.post("/policy/context", json=wrong).status_code == 422, wrong
    assert client.get("/policy").json()["context"] == {}
    good = {
        "emergency_fund_inr": {"value": "1000.50"},
        "income_stable": {"value": True, "certainty": "ASSUMED"},
    }
    assert client.post("/policy/context", json=good).json() == {"saved": 2}
    assert client.get("/policy").json()["context"] == {
        "emergency_fund_inr": {"value": "1000.50", "certainty": "KNOWN"},
        "income_stable": {"value": True, "certainty": "ASSUMED"},
    }


def test_a_statement_only_proposes(client: TestClient) -> None:
    before = client.get("/policy").json()["context"]
    body = "Date,Description,Debit,Credit,Balance\n2026-06-01,Opening Balance,,,1000\n2026-06-02,RENT JUNE,100,,900\n"
    r = client.post("/policy/context/from-statement", params={"name": "s.csv"}, content=body.encode())
    assert r.status_code == 200, r.text
    assert r.json()["proposed"]["essential_expenses_inr"] == "100.00"
    assert client.get("/policy").json()["context"] == before
    client.post("/policy/context", json={"essential_expenses_inr": {"value": "100", "certainty": "ASSUMED"}})
    again = client.post(
        "/policy/context/from-statement", params={"name": "s.csv"}, content=body.encode()
    ).json()
    assert "essential_expenses_inr" in again["already_saved"]
    assert "essential_expenses_inr" not in again["proposed"]


def test_only_an_approval_with_a_note_makes_a_draft_count(client: TestClient) -> None:
    for wrong in (
        {**BANDS, "max_holdings": "0.5"},
        {"asset_class_bands": {"MUTUAL": {"low": "0", "high": "1"}}},
        {"asset_class_bands": {"MF": {"low": "0", "high": "0.5"}}},
        {**BANDS, "fund_bands": {"ZZNOSUCH0001": {"low": "0", "high": "1"}}},
    ):
        assert client.post("/policy/ips/draft", json=wrong).status_code == 422, wrong
    r = client.post(
        "/policy/ips/draft", json={**BANDS, "fund_bands": {"ZZSETUPMF001": {"low": "0", "high": "1"}}}
    )
    assert r.status_code == 201, r.text
    version = r.json()["version"]
    state = client.get("/policy").json()
    assert (state["latest"]["version"], state["latest"]["status"]) == (version, "DRAFT")
    assert state["funds"] == [{"key": "ZZSETUPMF001", "name": "Setup Fund"}]
    with session_scope("demo") as db:
        assert pstore.approved_ips(db) is None
    path = f"/policy/ips/{version}/approve"
    assert client.post(path, json={"note": "  "}).status_code == 409
    assert client.post(path, json={"note": "read it"}).json() == {"version": version}
    assert client.post(path, json={"note": "again"}).status_code == 409
    with session_scope("demo") as db:
        assert pstore.approved_ips(db) is not None


def test_saved_statements_only_suggest_figures(client: TestClient) -> None:
    def suggested() -> dict[str, Any]:
        return {x["field"]: x for x in client.get("/policy").json()["from_spending"]}

    def month(m: int, whole: bool, income: str, **totals: str) -> spending.Month:
        out = {c: Decimal(v) for c, v in totals.items()}
        first = date(2026, m, 1)
        return spending.Month(
            first, first, date(2026, m, 28), 9, whole, Decimal(income), out, {"salary": Decimal(income)}
        )

    client.post("/policy/context", json={"essential_expenses_inr": {"value": "25000"}})
    with session_scope("demo") as db:
        spending.save_months(db, "A", [month(8, False, "90000.00", rent="1.00")])
    assert suggested() == {}  # no complete month, no figure
    with session_scope("demo") as db:
        full = month(9, True, "50000.00", rent="15000.00", uncategorised="5000.00", investment="3000.00")
        spending.save_months(db, "A", [full, month(10, True, "52000.00", rent="16000.00")])
        before = pstore.load_context(db)
        approved = pstore.approved_ips(db)
    assert approved is not None
    income, spent = suggested()["take_home_income_inr"], suggested()["essential_expenses_inr"]
    assert (income["found"]["value"], income["months"], income["unplaced"]) == ("51000.00", 2, None)
    assert (spent["now"]["value"], spent["now"]["status"], spent["same"]) == ("25000", "ok", False)
    assert (spent["found"]["value"], spent["unplaced"]["value"]) == ("18000.00", "2500.00")
    months = approved[2].emergency_fund_min_months
    assert Decimal(spent["fund_now"]["value"]) == 25000 * months
    assert Decimal(spent["fund_then"]["value"]) == 18000 * months
    with session_scope("demo") as db:
        assert pstore.load_context(db) == before  # looking changes nothing
    client.post(
        "/policy/context", json={"essential_expenses_inr": {"value": "18000.00", "certainty": "ASSUMED"}}
    )
    spent = suggested()["essential_expenses_inr"]
    assert spent["same"] and spent["now"]["status"] == "estimated"


def test_every_write_needs_a_session_and_its_csrf_token(client: TestClient) -> None:
    for path in ("/policy/context", "/policy/ips/draft", "/policy/ips/1/approve"):
        assert TestClient(app).post(path, json={}).status_code == 401
        assert client.post(path, json={}, headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert TestClient(app).get("/policy").status_code == 401
