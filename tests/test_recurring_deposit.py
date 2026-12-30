"""Recurring deposits (ADR-0042): the post office file, the value shown, and what a deposit must not disturb."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from arthashreni.api.app import app
from arthashreni.api.auth import hash_password
from arthashreni.core.config import get_settings
from arthashreni.db.session import session_scope
from arthashreni.dq.measured import QualityStatus
from arthashreni.ingestion.detect import detect_format
from arthashreni.ingestion.inbox import scan_inbox
from arthashreni.ingestion.post_office import RdHistory, parse_rd
from arthashreni.ledger.assets import Asset
from arthashreni.policy import store as pstore
from arthashreni.portfolio import build_report
from arthashreni.review import blockers, monthly_review

pytestmark = pytest.mark.usefixtures("ledger_db")
PASSWORD = "correct horse battery"  # pragma: allowlist secret
FILE = Path(__file__).parent / "fixtures" / "post_office_rd.xls"
MINI = FILE.with_name("post_office_mini.xls")
DAY = date(2026, 11, 2)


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


class Known:
    def asset(self, ref: str) -> Asset:
        return Asset(1, "RD", "Deposit", "INR", None, None, "RD-4321", None)

    def account(self, label: str) -> int:
        return 1


def test_only_plain_instalments_are_read() -> None:
    rows = [
        ["15-10-2026", "000000004321 / IN0000000001", "Cr.", "2,000.00"],
        ["16-10-2026", "Int. Credit", "Cr.", "35.00"],
        ["17-10-2026", "Closure", "Dr.", "2,000.00"],
        ["18-10-2026", "Cr.", "2,000.00"],
        ["19-10-2026", "Deposit", "Cr.", "lots"],
    ]
    out = parse_rd(RdHistory("RD-4321", rows), Known(), "rd.xls")
    assert [r.status for r in out.rows] == ["NEW", *["REJECTED"] * 4]
    reasons = " | ".join(r.reason or "" for r in out.rows[1:])
    for part in ("interest is not supported", "money out", "expected a date", "not a number"):
        assert part in reasons
    assert out.rows[0].raw == {"cells": ["15-10-2026", "X4321 / INX0001", "Cr.", "2,000.00"]}
    assert (out.period_start, out.period_end) == (date(2026, 10, 15), date(2026, 10, 19))
    assert parse_rd(RdHistory("RD-4321", []), Known(), "rd.xls").blocking


def test_other_xls_files_are_not_taken_for_a_deposit(tmp_path: Path) -> None:
    broken = tmp_path / "broken.xls"
    broken.write_bytes(b"not a workbook")
    assert [detect_format(p) for p in (FILE, MINI, broken)] == ["PO_RD", None, None]


def test_uploaded_deposit_shows_at_the_money_paid_in(client: TestClient) -> None:
    def upload() -> Any:
        return client.post("/imports/preview", params={"name": "rd.xls"}, content=FILE.read_bytes())

    assert (
        client.post("/imports/preview", params={"name": "m.xls"}, content=MINI.read_bytes()).status_code
        == 422
    )
    r = upload()
    assert r.status_code == 201, r.text
    batch = r.json()["batch_id"]
    d = client.get(f"/imports/{batch}").json()
    assert (d["new"], d["can_commit"]) == (3, True) and "Interest" in d["warnings"][0]
    assert client.get("/accounts").json() == []  # takes no broker file
    # a discarded preview leaves the account and asset, which are used again
    assert client.post(f"/imports/{batch}/reject").status_code == 200
    batch = upload().json()["batch_id"]
    assert client.post(f"/imports/{batch}/commit").json() == {
        "inserted": 3,
        "open_differences": 0,
        "differing": [],
    }

    with session_scope("demo") as db:
        stored = db.execute(
            text("SELECT string_agg(raw::text, ' ') FROM transaction_imports_raw")
        ).scalar_one()
        assert "000000004321" not in stored
        [h] = build_report(db, "demo", DAY).holdings
        assert (h.value_inr.value, h.cost_inr.value) == (Decimal(6000), Decimal(6000))
        assert h.value_inr.status is QualityStatus.ESTIMATED
        assert any("interest is not included" in n for n in h.value_inr.notes)
        # an earlier day counts only the instalments paid by then
        assert build_report(db, "demo", date(2026, 9, 20)).totals.value_inr.value == Decimal(4000)


def test_the_monthly_review_leaves_the_deposit_alone(client: TestClient) -> None:
    with session_scope("demo") as db:
        pstore.set_budget(db, Decimal(10000), date(2026, 1, 1))
        m = monthly_review(db, "demo", date(2026, 11, 1), DAY)
        assert m.no_fees == () and not any("price" in b.what for b in blockers(db, m))
        assert not [s for s in m.risk.signals if s.kind == "holding_drawdown"]
        assert not m.report.stats and not m.report.correlations
        assert all(s.total_inr.value == 0 for s in m.risk.scenarios)


def test_a_history_dropped_in_the_inbox_is_previewed(client: TestClient, tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    # same rows, other bytes: a trailing byte keeps the workbook readable
    (inbox / "rd.xls").write_bytes(FILE.read_bytes() + b"\0" * 512)
    [item] = scan_inbox("demo", inbox, tmp_path / "done")
    assert item.outcome == "PREVIEW", item
    d = client.get(f"/imports/{item.batch_id}").json()
    assert {r["status"] for r in d["rows"]} == {"DUPLICATE"} and d["can_commit"] is False
