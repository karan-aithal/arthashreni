"""The checklist of what holds back new money names every cause at once."""

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import text

from arthashreni import jobs, notify, review
from arthashreni.core.config import PROJECT_ROOT, get_settings
from arthashreni.db.session import session_scope
from arthashreni.demo import seed_demo, seed_demo_policy
from arthashreni.demo_market import DEMO_TODAY, load_demo_market
from arthashreni.policy import store as pstore
from arthashreni.policy.context import Certainty
from arthashreni.policy.cost import check_cost, load_costs
from arthashreni.review import blockers, monthly_review

pytestmark = pytest.mark.usefixtures("ledger_db")
PERIOD = DEMO_TODAY.replace(day=1)


def _what() -> list[str]:
    with session_scope("demo") as db:
        found = blockers(db, monthly_review(db, "demo", PERIOD, DEMO_TODAY))
    assert all(b.fix.startswith(("arthashreni ", "add a [[schedule]]")) for b in found)
    return [b.what for b in found]


def test_every_cause_is_listed_then_cleared(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARTHA_RAW_DIR", str(tmp_path / "raw"))
    monkeypatch.setenv("ARTHA_DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    seed_demo()
    with session_scope("demo") as db:
        pstore.set_budget(db, Decimal("10000"), date(2026, 1, 1))
        pstore.set_context(db, "essential_expenses_inr", None, Certainty.UNKNOWN)
    found = _what()
    assert found[:3] == [
        "no approved Investment Policy Statement",
        "emergency fund not entered",
        "essential expenses not entered",
    ]
    assert found[-1].endswith("holding(s) without a current price")

    sent: list[tuple[str, ...]] = []
    monkeypatch.setattr(notify, "notify_review_ready", lambda ds, p, b=(): sent.append(tuple(b)) or "sent")
    assert jobs.run_monthly("demo", datetime(2026, 11, 2, 12, tzinfo=jobs.IST)) == "OK"
    assert sent and sent[0][:3] == tuple(found[:3])
    with session_scope("demo") as db:
        summary = db.execute(
            text("SELECT summary FROM ref.job_runs WHERE job_name = :n"), {"n": jobs.monthly_name("demo")}
        ).scalar_one()
    assert summary["blocking"] == list(sent[0])

    load_demo_market()
    seed_demo_policy()
    left = _what()
    assert not set(left) & set(found[:3])
    assert not [w for w in left if w.startswith("fees")]

    monkeypatch.setattr(review, "_costs_path", lambda ds: tmp_path / "none.toml")
    missing = [w for w in _what() if w.startswith("fees not entered for ")]
    assert "fees not entered for MF on ZERODHA_COIN" in missing
    assert len(missing) == len(set(missing))
    get_settings.cache_clear()


def test_the_shipped_fees_price_a_coin_purchase() -> None:
    fees = load_costs(PROJECT_ROOT / "config" / "costs.toml")[("ZERODHA_COIN", "MF")]
    check = check_cost(Decimal("10000"), fees, Decimal("0.01"))
    assert (check.verdict, check.cost_inr) == ("ok", Decimal("0.5"))  # Zerodha's own worked example


def test_the_shipped_fees_price_a_us_purchase() -> None:
    fees = load_costs(PROJECT_ROOT / "config" / "costs.toml")
    for kind in ("EQUITY_US", "ETF_US"):
        check = check_cost(Decimal("5000"), fees[("INDMONEY", kind)], Decimal("0.01"))
        # 14.75 brokerage with GST, 60 conversion, 45 GST on the conversion
        assert (check.verdict, check.cost_inr) == ("too_costly", Decimal("119.75"))
        assert "percentage costs alone exceed the limit" in check.note
