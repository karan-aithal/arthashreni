"""Context and IPS setup over HTTP (ADR-0038): what is stored, what is refused, and that only an explicit
approval makes an IPS count."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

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


def test_every_write_needs_a_session_and_its_csrf_token(client: TestClient) -> None:
    for path in ("/policy/context", "/policy/ips/draft", "/policy/ips/1/approve"):
        assert TestClient(app).post(path, json={}).status_code == 401
        assert client.post(path, json={}, headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert TestClient(app).get("/policy").status_code == 401
