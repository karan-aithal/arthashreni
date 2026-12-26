"""Phase 9 gate: a full DEMO month runs from ingestion to recorded approval; approval executes nothing; the audit
trail is complete."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from arthashreni import jobs
from arthashreni.api.app import app
from arthashreni.api.auth import hash_password
from arthashreni.core.config import get_settings
from arthashreni.db.session import session_scope
from arthashreni.demo import seed_demo, seed_demo_policy
from arthashreni.demo_market import DEMO_TODAY, load_demo_market
from arthashreni.policy.store import set_budget

pytestmark = pytest.mark.usefixtures("ledger_db")
PASSWORD = "correct horse battery"  # pragma: allowlist secret
PERIOD = DEMO_TODAY.replace(day=1)
AS_OF = DEMO_TODAY.isoformat()
# what a trade, SIP, mandate or IPO application would have to change
EXECUTION_TABLES = ["transactions", "lots", "sip_mandates", "ipo_applications"]


@pytest.fixture(scope="module")
def client(ledger_db: str, tmp_path_factory: pytest.TempPathFactory) -> Any:
    mp = pytest.MonkeyPatch()
    mp.setenv("ARTHA_RAW_DIR", str(tmp_path_factory.mktemp("raw")))
    mp.setenv("ARTHA_DATA_DIR", str(tmp_path_factory.mktemp("data")))
    mp.setenv("ARTHA_NOTIFY", "off")
    get_settings.cache_clear()
    seed_demo()  # ingestion: statements previewed and committed
    load_demo_market()  # ingestion: prices, NAVs, FX
    seed_demo_policy()
    engine = create_engine(get_settings().db_owner_url.get_secret_value())
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO ref.local_user (id, username, password_hash) VALUES (1, 'demo', :h)"),
            {"h": hash_password(PASSWORD)},
        )
    c = TestClient(app)
    login = c.post("/auth/login", json={"username": "demo", "password": PASSWORD})
    c.headers["X-CSRF-Token"] = login.json()["csrf_token"]
    yield c
    engine.dispose()
    mp.undo()
    get_settings.cache_clear()


def snapshot() -> dict[str, list[str]]:
    with session_scope("demo") as db:
        return {
            t: [str(r[0]) for r in db.execute(text(f"SELECT x::text FROM {t} x ORDER BY 1"))]  # noqa: S608 (fixed table names)
            for t in EXECUTION_TABLES
        }


def get(client: TestClient, url: str) -> Any:
    response = client.get(url)
    assert response.status_code == 200, response.text
    return response.json()


def test_a_demo_month_from_ingestion_to_recorded_approval(client: TestClient) -> None:
    before = snapshot()
    assert before["transactions"]  # the month starts from ingested data

    # the monthly job drafts the report and waits: it stores no allocation and decides nothing
    now = datetime(PERIOD.year, PERIOD.month, DEMO_TODAY.day, 12, tzinfo=jobs.IST)
    assert jobs.run_monthly("demo", now) == "OK"
    draft = get(client, f"/review?as_of={AS_OF}")
    assert (draft["stored"], draft["id"], draft["decisions"]) == (False, None, [])
    job = get(client, "/jobs")["items"][0]
    assert (job["job"], job["status"], job["note"]) == ("monthly", "OK", "waiting for your decision")

    # the investor stores the month, then decides
    stored = client.post("/review/store", json={"period": PERIOD.isoformat(), "as_of": AS_OF})
    assert stored.status_code == 201, stored.text
    rec_id = stored.json()["id"]
    view = get(client, f"/review?as_of={AS_OF}")
    assert view["stored"] and view["id"] == rec_id
    assert view["recommendation"] == draft["recommendation"]  # what was shown is what was stored
    assert len(view["line_ids"]) == len(view["recommendation"]["lines"])

    money = [
        (i, line) for i, line in zip(view["line_ids"], view["recommendation"]["lines"], strict=True)
        if float(line["amount_inr"]) > 0
    ]  # fmt: skip
    first_id, first = money[0]
    for body in (
        {"line_id": first_id, "decision": "DEFER", "reason": "check the price first"},
        {"line_id": first_id, "decision": "MODIFY", "reason": "a bit less", "modified_amount_inr": "100.00"},
        {"line_id": None, "decision": "APPROVE", "reason": "agreed, I will place these myself"},
    ):
        done = client.post("/review/decisions", json={"recommendation_id": rec_id, **body})
        assert done.status_code == 201, done.text

    # approval executes nothing
    assert snapshot() == before

    # the audit trail: every decision, in order, with what was recommended, the reason and when
    history = get(client, "/decisions")["items"]
    assert [h["decision"] for h in reversed(history)][:2] == ["DEFER", "MODIFY"]
    assert len(history) == len(view["line_ids"]) + 1  # a defer, a modify, then every other line approved
    modified = next(h for h in history if h["decision"] == "MODIFY")
    assert modified["modified_inr"]["value"] == "100.00"
    assert modified["recommended_inr"]["value"] == first["amount_inr"]
    assert modified["recommended_inr"]["status"] == first["data_freshness"]
    assert (modified["subject"], modified["reason"]) == (first["subject"], "a bit less")
    assert all(h["decided_at"] and h["period"] == PERIOD.isoformat() for h in history)
    assert get(client, f"/review?as_of={AS_OF}")["decisions"] == history

    # every evidence id of every line resolves to what was known when the month was stored
    evidence = get(client, f"/review/evidence?recommendation_id={rec_id}")["items"]
    cited = {e for line in view["recommendation"]["lines"] for e in line["evidence_ids"]}
    assert set(evidence) == cited
    by_kind = {e.split(":")[0]: item for e, item in evidence.items()}
    assert set(by_kind) == {"price", "ips", "risk_level"}
    assert by_kind["price"]["facts"][0]["value"]["value"] is not None
    assert by_kind["ips"]["facts"] and by_kind["ips"]["notes"][0].startswith("approved")
    assert by_kind["risk_level"]["facts"] and by_kind["risk_level"]["notes"][0].startswith("level ")


def test_refused_writes(client: TestClient) -> None:
    rec_id = get(client, f"/review?as_of={AS_OF}")["id"]
    again = client.post("/review/store", json={"period": PERIOD.isoformat(), "as_of": AS_OF})
    assert again.status_code == 409  # one allocation per month
    future = client.post("/review/store", json={"period": "2099-01-01", "as_of": "2099-01-02"})
    assert future.status_code == 422
    decided = {"recommendation_id": rec_id, "line_id": None, "decision": "APPROVE", "reason": "again"}
    assert client.post("/review/decisions", json=decided).status_code == 409
    for bad in (
        {"reason": ""},
        {"decision": "EXECUTE"},
        {"decision": "MODIFY", "modified_amount_inr": "-1"},
        {"decision": "MODIFY", "modified_amount_inr": "0.001"},
    ):
        assert client.post("/review/decisions", json={**decided, **bad}).status_code == 422
    assert client.get("/review/evidence?recommendation_id=999999").status_code == 404

    count = len(get(client, "/decisions")["items"])
    for url in ("/review/store", "/review/decisions"):
        no_token = client.post(url, json=decided, headers={"X-CSRF-Token": "wrong"})
        assert no_token.status_code == 403
        assert TestClient(app).post(url, json=decided).status_code == 401
    assert len(get(client, "/decisions")["items"]) == count


def test_the_remaining_dashboard_modules(client: TestClient) -> None:
    plan = get(client, "/plan")
    assert plan["budgets"][0]["amount"]["value"] == "10000.00"
    assert [s["status"] for s in plan["sips"]] == ["ACTIVE"]
    assert {r["kind"] for r in plan["reserves"]} == {"CASH_RESERVE", "IPO_SINKING_FUND"}
    assert plan["ips"]["version"] == 1 and plan["ips"]["facts"] and plan["ips"]["rules"]
    fields = {c["field"]: c for c in plan["context"]}
    assert fields["emergency_fund_inr"]["value"]["value"] == "400000"
    assert fields["income_stable"]["value"] is None and fields["income_stable"]["text"] == "true"

    research = get(client, "/research")
    assert {i["board"] for i in research["ipos"]} == {"MAINBOARD", "SME"}
    assert all(i["missing_facts"] for i in research["ipos"])
    assert (research["news"], research["claims"]) == ([], [])


def test_plan_lists_only_the_budget_that_applies_from_each_date(client: TestClient) -> None:
    effective = date.fromisoformat(get(client, "/plan")["budgets"][0]["effective_from"])
    with session_scope("demo") as db:
        set_budget(db, Decimal("11000"), effective)  # same date again: the newer row replaces the older
    budgets = get(client, "/plan")["budgets"]
    assert [b["effective_from"] for b in budgets].count(effective.isoformat()) == 1
    assert budgets[0]["amount"]["value"] == "11000.00"
