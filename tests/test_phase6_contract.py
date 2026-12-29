"""Phase 6 contract: the JSON the UI renders is exactly what the API returns for the DEMO month.

`apps/web/fixtures/*.json` are the API responses the web tests render. This test regenerates them from the
live API and fails on any difference, so a page tested against a fixture is tested against the real contract.
Regenerate with `UPDATE_UI_FIXTURES=1 pytest tests/test_phase6_contract.py`."""

import json
import os
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from arthashreni import jobs, research_store, spending
from arthashreni.api.app import app
from arthashreni.api.auth import hash_password
from arthashreni.core.config import PROJECT_ROOT, get_settings
from arthashreni.db.session import session_scope
from arthashreni.demo import seed_demo, seed_demo_policy
from arthashreni.demo_market import DEMO_TODAY, load_demo_market

pytestmark = pytest.mark.usefixtures("ledger_db")
FIXTURES = PROJECT_ROOT / "apps" / "web" / "fixtures"
PASSWORD = "correct horse battery"  # pragma: allowlist secret
AS_OF = DEMO_TODAY.isoformat()
ENDPOINTS = {
    "portfolio": f"/portfolio?as_of={AS_OF}",
    "risk": f"/risk?as_of={AS_OF}",
    "review": f"/review?as_of={AS_OF}",
    "transactions": "/transactions",
    "imports": "/imports",
    "import-detail": "/imports/2",
    "sources-health": "/sources/health",
    "quarantine": "/quarantine",
    "plan": "/plan",
    "research": "/research",
    "spending": "/spending",
}


def _add_research() -> None:
    """One headline, one IPO fact and one claim, so the Research page has something to show."""
    with session_scope("demo") as db:
        news = db.execute(
            text(
                "INSERT INTO news_events (dedupe_key, title, summary, url, published_at, sources) VALUES "
                "('demo-1', 'DEMO headline: rupee little changed', '', 'https://example.org/n', "
                "'2026-11-19T10:00:00+00:00', ARRAY['demo_feed']) RETURNING id"
            )
        ).scalar_one()
        research_store.record_ipo_fact(db, "DEMO-IPO-MAIN", "min_lot_value", "14800", "demo RHP p.1")
        research_store.add_claim(db, "rupee", "DEMO claim: little changed", "NEWS", news)


def _add_spending() -> None:
    """Two invented months, the older one cut short."""
    with session_scope("demo") as db:
        for m, whole in ((10, False), (11, True)):
            totals = {"rent": Decimal("15000.00"), "food": Decimal(m * 100), "investment": Decimal("3000.50")}
            month = spending.Month(
                date(2026, m, 1),
                date(2026, m, 2),
                date(2026, m, 28),
                9,
                whole,
                Decimal("50000.00"),
                totals,
                {"salary": Decimal("48000.00")} if whole else {},
                (
                    spending.Paid(date(2026, m, 6), "ZERODHA", Decimal("2000.00")),
                    spending.Paid(date(2026, m, 6), "INDMONEY", Decimal("1000.50")),
                ),
            )
            spending.save_months(db, "Demo Bank", [month])


class _FixtureDay(date):
    """The day the UI fixtures describe: source freshness ("N days behind") is relative to today."""

    @classmethod
    def today(cls) -> "_FixtureDay":
        return cls(2026, 11, 21)


@pytest.fixture(scope="module")
def client(ledger_db: str, tmp_path_factory: pytest.TempPathFactory) -> Any:
    mp = pytest.MonkeyPatch()
    mp.setenv("ARTHA_RAW_DIR", str(tmp_path_factory.mktemp("raw")))
    mp.setenv("ARTHA_DATA_DIR", str(tmp_path_factory.mktemp("data")))
    mp.setenv("ARTHA_NOTIFY", "off")
    get_settings.cache_clear()
    mp.setattr("arthashreni.api.sources.date", _FixtureDay)
    mp.setattr("arthashreni.api.plan.date", _FixtureDay)
    mp.setattr("arthashreni.api.spending.date", _FixtureDay)
    seed_demo()
    load_demo_market()
    seed_demo_policy()
    engine = create_engine(get_settings().db_owner_url.get_secret_value())
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO ref.local_user (id, username, password_hash) VALUES (1, 'demo', :h)"),
            {"h": hash_password(PASSWORD)},
        )
    _add_research()
    _add_spending()
    c = TestClient(app)
    assert c.post("/auth/login", json={"username": "demo", "password": PASSWORD}).status_code == 200
    yield c
    engine.dispose()
    mp.undo()
    get_settings.cache_clear()


WALL_CLOCK = re.compile(
    r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+[+-]\d\d:\d\d"
)  # microseconds: "now", not a data date
MASKED = "2026-11-21T00:00:00+00:00"


def _mask(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _mask(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_mask(v) for v in obj]
    if isinstance(obj, str) and WALL_CLOCK.fullmatch(obj):
        return MASKED
    return obj


def _stable(obj: Any) -> Any:
    """Round-trip through JSON (what a browser receives) with run-time clock stamps masked."""
    return _mask(json.loads(json.dumps(obj, sort_keys=True)))


def _check(client: TestClient, name: str, url: str) -> None:
    r = client.get(url)
    assert r.status_code == 200, r.text
    body = _stable(r.json())
    path = FIXTURES / f"{name}.json"
    if os.environ.get("UPDATE_UI_FIXTURES"):
        FIXTURES.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(body, indent=2, sort_keys=True) + "\n")
    assert path.is_file(), f"missing fixture {path.name}; run with UPDATE_UI_FIXTURES=1"
    assert body == json.loads(path.read_text()), f"{name}: API output changed; regenerate the UI fixtures"


@pytest.mark.parametrize("name", ENDPOINTS)
def test_ui_fixture_matches_the_api(client: TestClient, name: str) -> None:
    _check(client, name, ENDPOINTS[name])


def test_ui_fixtures_of_a_stored_and_decided_month(client: TestClient) -> None:
    """Runs after the fixtures above: storing the month changes what they would return."""
    assert jobs.run_monthly("demo", datetime(2026, 11, 2, 12, tzinfo=jobs.IST)) == "OK"
    client.headers["X-CSRF-Token"] = client.get("/auth/me").json()["csrf_token"]
    period = DEMO_TODAY.replace(day=1).isoformat()
    stored = client.post("/review/store", json={"period": period, "as_of": AS_OF})
    assert stored.status_code == 201, stored.text
    rec_id = stored.json()["id"]
    line = client.get(ENDPOINTS["review"]).json()["line_ids"][0]
    for body in (
        {"line_id": line, "decision": "DEFER", "reason": "check the price first"},
        {"line_id": line, "decision": "MODIFY", "reason": "a bit less", "modified_amount_inr": "100.00"},
    ):
        assert client.post("/review/decisions", json={"recommendation_id": rec_id, **body}).status_code == 201
    del client.headers["X-CSRF-Token"]
    _check(client, "review-stored", ENDPOINTS["review"])
    _check(client, "evidence", f"/review/evidence?recommendation_id={rec_id}")
    _check(client, "decisions", "/decisions")
    _check(client, "jobs", "/jobs")


def test_the_ui_endpoints_are_read_only(client: TestClient) -> None:
    for path in ("/portfolio", "/risk", "/review", "/transactions", "/imports"):
        assert client.post(path).status_code in (403, 405)  # no CSRF token, and no POST handler anyway


def test_nav_history_fetch_needs_csrf_and_consent(client: TestClient) -> None:
    """ADR-0028: the one write. No consent is recorded here, so nothing leaves the machine."""
    path = "/sources/amfi-history/backfill"
    assert client.post(path).status_code == 403
    assert client.post(path, headers={"X-CSRF-Token": "wrong"}).status_code == 403
    token = client.get("/auth/me").json()["csrf_token"]
    r = client.post(path, headers={"X-CSRF-Token": token})
    assert r.status_code == 200, r.text
    assert [run["status"] for run in r.json()] == ["SKIPPED"]
    assert TestClient(app).post(path).status_code == 401
