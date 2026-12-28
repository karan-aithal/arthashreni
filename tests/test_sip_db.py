"""SIP confirmation, the later statement, reminders and failure notifications, against a throwaway database."""

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from typer.testing import CliRunner

from arthashreni import jobs
from arthashreni.cli import app
from arthashreni.db.session import session_scope
from arthashreni.ingestion.csv_template import TXN_COLUMNS
from arthashreni.ingestion.pipeline import commit_batch, preview_file, reject_batch
from arthashreni.ingestion.sources.runner import RunResult
from arthashreni.ledger.assets import add_asset
from arthashreni.ledger.repository import add_account, current_book, void_transaction
from arthashreni.ledger.types import LedgerError
from arthashreni.policy import store as pstore

pytestmark = pytest.mark.usefixtures("ledger_db")
D = Decimal
TODAY = date(2026, 11, 12)
runner = CliRunner()


@pytest.fixture(scope="module")
def ids(ledger_db: str) -> dict[str, int]:
    """One SIP per asset, so the tests do not affect each other."""
    out: dict[str, int] = {}
    with session_scope("demo") as db:
        acc = out["acc"] = add_account(db, platform="ZERODHA_COIN", account_kind="MF_FOLIO", label="C")
        for n, key in enumerate(("a", "b", "c", "d", "e", "usd"), start=1):
            usd = key == "usd"
            out[key] = add_asset(db, "demo", asset_class="EQUITY_US" if usd else "MF", name=f"Fund {key}",
                                 currency="USD" if usd else "INR", country="US" if usd else "IN",
                                 amfi_code=None if usd else f"70{n}", ticker="ZUSD" if usd else None,
                                 exchange_mic="XNAS" if usd else None)  # fmt: skip
            out[f"m_{key}"] = pstore.add_sip(db, out[key], acc, D(2000), 6, "COIN", date(2026, 11, 1))
    return out


def confirm(
    mandate_id: int, on: date = date(2026, 11, 9), units: str = "20", nav: str = "100", **kw: Any
) -> int:
    with session_scope("demo") as db:
        return pstore.confirm_sip(db, mandate_id, on, D(units), D(nav), TODAY, **kw)


def state(mandate_id: int) -> str:
    with session_scope("demo") as db:
        return next(i.state(TODAY) for i in pstore.sip_instalments(db, TODAY) if i.mandate.id == mandate_id)


def units_held(asset: int) -> Decimal:
    with session_scope("demo") as db:
        return sum((lot.remaining_qty for lot in current_book(db).lots if lot.asset_id == asset), D(0))


def statement(path: Path, *rows: str) -> Path:
    path.write_text("\n".join([TXN_COLUMNS, *rows]) + "\n")
    return path


def test_confirming_writes_the_platform_figures_once(ids: dict[str, int]) -> None:
    assert state(ids["m_a"]) == "WAITING"
    tid = confirm(ids["m_a"], units="19.999", nav="100", stamp_duty=D("0.10"))
    with session_scope("demo") as db:
        row = db.execute(text("SELECT * FROM transactions WHERE id = :i"), {"i": tid}).mappings().one()
    assert (row["txn_type"], row["verification_status"]) == ("SIP", "MANUAL_CONFIRMED")
    assert (row["trade_date"], row["price_date"]) == (date(2026, 11, 9), date(2026, 11, 9))
    assert (row["quantity"], row["price"], row["stamp_duty"]) == (D("19.999"), D(100), D("0.10"))
    assert row["net_cash_inr"] == row["net_cash_orig"] == D(-2000)
    assert "due 2026-11-06" in row["source_document"]
    assert state(ids["m_a"]) == "RECORDED" and units_held(ids["a"]) == D("19.999")
    with pytest.raises(pstore.PolicyError, match="already in the ledger"):
        confirm(ids["m_a"])


def test_bad_confirmations_are_refused_and_write_nothing(ids: dict[str, int]) -> None:
    for kw, message in (
        ({"on": date(2026, 11, 13)}, "in the future"),
        ({"on": date(2026, 11, 5)}, "no instalment due"),
        ({"units": "21"}, "amount less stamp duty"),
    ):
        with pytest.raises(pstore.PolicyError, match=message):
            confirm(ids["m_b"], **kw)  # type: ignore[arg-type]
    with pytest.raises(pstore.PolicyError, match="priced in USD"):
        confirm(ids["m_usd"])
    assert units_held(ids["b"]) == 0


def test_a_later_statement_does_not_count_the_sip_twice(ids: dict[str, int], tmp_path: Path) -> None:
    confirm(ids["m_b"], amount=D(2000))
    # the tradebook calls it a BUY and leaves out stamp duty; a second, identical row is a real second purchase
    row = "C,AMFI:702,BUY,2026-11-09,,20,99.995,INR,,,0,0,0,,,{},"
    with session_scope("demo") as db:
        res = preview_file(db, "demo", statement(tmp_path / "s.csv", row.format("x1"), row.format("x2")))
        assert [r["status"] for r in res.rows] == ["DUPLICATE", "NEW"]
        assert "confirmed by hand" in res.rows[0]["reason"]
        assert res.batch_id is not None
        commit_batch(db, res.batch_id)
    assert units_held(ids["b"]) == 40


def test_a_statement_that_disagrees_waits_for_a_decision(ids: dict[str, int], tmp_path: Path) -> None:
    tid = confirm(ids["m_c"])
    path = statement(
        tmp_path / "s.csv",
        "C,AMFI:703,SIP,2026-11-10,,19.8,101,INR,,,0,0,0,,,y1,",  # other date and units, same money
        "C,AMFI:703,BUY,2026-11-10,,5,101,INR,,,0,0,0,,,y2,",  # a different purchase
        "C,AMFI:703,SIP,2026-12-07,,19.8,101,INR,,,0,0,0,,,y3,",  # next month's instalment
    )
    with session_scope("demo") as db:
        res = preview_file(db, "demo", path)
    assert [r["status"] for r in res.rows] == ["AMBIGUOUS", "NEW", "NEW"]
    assert f"void {tid}" in res.rows[0]["reason"] and res.batch_id is not None
    with session_scope("demo") as db, pytest.raises(LedgerError, match="rejected or ambiguous"):
        commit_batch(db, res.batch_id)
    # the advice in the message works: void, reject, import again
    with session_scope("demo") as db:
        void_transaction(db, tid, "typed from the wrong row")
        reject_batch(db, res.batch_id)
        again = preview_file(db, "demo", path)
        assert again.counts == {"NEW": 3} and again.batch_id is not None
        commit_batch(db, again.batch_id)
    assert units_held(ids["c"]) == D("44.6")
    with pytest.raises(pstore.PolicyError, match="already in the ledger"):
        confirm(ids["m_c"])


def test_a_preview_older_than_the_confirmation_cannot_be_committed(
    ids: dict[str, int], tmp_path: Path
) -> None:
    path = statement(tmp_path / "s.csv", "C,AMFI:705,SIP,2026-11-09,,20,100,INR,,,0,0,0,,,z1,")
    with session_scope("demo") as db:
        old = preview_file(db, "demo", path)
    assert old.counts == {"NEW": 1} and old.batch_id is not None
    confirm(ids["m_e"])
    with (
        session_scope("demo") as db,
        pytest.raises(LedgerError, match="confirmed by hand after this preview"),
    ):
        commit_batch(db, old.batch_id)
    with session_scope("demo") as db:
        reject_batch(db, old.batch_id)
        assert preview_file(db, "demo", path).counts == {"DUPLICATE": 1}
    assert units_held(ids["e"]) == 20


def test_cli_asks_before_recording(ids: dict[str, int], monkeypatch: pytest.MonkeyPatch) -> None:
    out = runner.invoke(app, ["sip", "due", "--date", str(TODAY)]).output
    assert "WAITING" in out and "Fund d" in out and "RECORDED" in out
    args = ["sip", "confirm", str(ids["m_d"]), "--date", "2026-11-09", "--units", "20", "--nav", "100"]
    no = runner.invoke(app, args, input="n\n")
    assert no.exit_code == 1 and "2,000.00 INR" in no.output and units_held(ids["d"]) == 0
    bad = runner.invoke(app, [*args[:-1], "90"])
    assert bad.exit_code == 1 and "amount less stamp duty" in bad.output
    yes = runner.invoke(app, args, input="y\n")
    assert yes.exit_code == 0 and "recorded as transaction" in yes.output and units_held(ids["d"]) == 20
    assert "no SIP instalments" in runner.invoke(app, ["sip", "due", "--date", "2020-01-10"]).output


# ---- jobs ------------------------------------------------------------------------------------------------


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    seen: list[tuple[Any, ...]] = []

    def record(*a: Any) -> str:
        seen.append(a)
        return "sent"

    monkeypatch.setattr(jobs, "notify_problems", record)
    monkeypatch.setattr(jobs, "_daily_risk", lambda *a: {})
    return seen


def run(day: date, results: list[RunResult] | Exception, monkeypatch: pytest.MonkeyPatch) -> str:
    def fake(*a: Any, **k: Any) -> list[RunResult]:
        if isinstance(results, Exception):
            raise results
        return results

    monkeypatch.setattr(jobs, "run_daily", fake)
    return jobs.run_slot("demo", jobs._slot(day))


def test_a_reminder_is_sent_once_and_retried_until_delivered(
    ids: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []
    outcome = "failed: exit 1"

    def record(dataset: str, n: int) -> str:
        calls.append(n)
        return outcome

    monkeypatch.setattr(jobs, "notify_sip_waiting", record)
    assert jobs._sip_reminder("demo", date(2026, 11, 8)) == {"waiting": 0} and calls == []  # too early
    # only the USD mandate is still open at this point
    assert jobs._sip_reminder("demo", date(2026, 11, 9)) == {"waiting": 1, "notified": "failed: exit 1"}
    outcome = "sent"
    assert jobs._sip_reminder("demo", date(2026, 11, 10))["notified"] == "sent"
    assert jobs._sip_reminder("demo", date(2026, 11, 11)) == {"waiting": 1}  # still waiting, not repeated
    assert calls == [1, 1]


def test_new_problems_are_announced_and_unchanged_ones_are_not(
    ids: dict[str, int], sent: list[tuple[Any, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = RunResult("amfi_nav", "FAILED", quarantine_ids=[1])
    odd = RunResult("fbil_ref", "OK", quarantined=2, quarantine_ids=[2, 3])
    assert run(date(2026, 11, 1), [bad, odd], monkeypatch) == "PARTIAL"
    assert sent == [("demo", 2, ["amfi_nav"])]
    run(date(2026, 11, 2), [RunResult("amfi_nav", "FAILED")], monkeypatch)  # still pending: nothing queued
    run(date(2026, 11, 3), [RunResult("amfi_nav", "OK")], monkeypatch)
    assert len(sent) == 1


def test_a_crash_is_announced_once_until_a_run_succeeds(
    ids: dict[str, int], sent: list[tuple[Any, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    ok = [RunResult("amfi_nav", "OK")]
    run(date(2026, 12, 1), RuntimeError("kaput"), monkeypatch)
    jobs.run_slot("demo", jobs._slot(date(2026, 12, 2)), coalesced_into=jobs._slot(date(2026, 12, 3)))
    run(date(2026, 12, 3), RuntimeError("kaput"), monkeypatch)
    assert sent == [("demo", 0, ["daily data job"])]
    run(date(2026, 12, 4), ok, monkeypatch)
    monkeypatch.setattr(jobs, "_daily_risk", lambda *a: {"error": "boom"})
    run(date(2026, 12, 5), ok, monkeypatch)
    run(date(2026, 12, 6), ok, monkeypatch)
    assert sent[1:] == [("demo", 0, ["daily risk check"])]


def test_a_failed_monthly_review_is_announced(ids: dict[str, int], sent: list[tuple[Any, ...]]) -> None:
    now = datetime(2026, 11, 3, 9, 0, tzinfo=jobs.IST)  # no budget is configured here, so the review fails
    assert jobs.run_monthly("demo", now) == "FAILED"
    assert sent == [("demo", 0, ["monthly review"])]


def test_a_broken_reminder_never_fails_the_ingest(
    ids: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*a: Any) -> None:
        raise RuntimeError("x")

    monkeypatch.setattr(pstore, "sip_instalments", boom)
    assert jobs._sip_reminder("demo", TODAY) == {"error": "x"}
