"""Daily news feeds (ADR-0039): consent first, headlines only, personal notices left out, and a failing feed is
announced once without ever blocking the monthly review. All feed bodies are invented."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine, text

from arthashreni import jobs
from arthashreni.core.config import get_settings
from arthashreni.db.session import session_scope
from arthashreni.dq.health import source_health
from arthashreni.ingestion.sources.ingest import run_daily
from arthashreni.ingestion.sources.news import FEEDS
from arthashreni.ingestion.sources.runner import RunResult
from arthashreni.research.news import IST, parse_feed

DAY = date(2026, 12, 28)


def rss(*items: tuple[str, str, str]) -> bytes:
    body = "".join(
        f"<item><title>{t}</title><link>{u}</link><description>Body text.</description>"
        f"<pubDate>{d}</pubDate></item>"
        for t, u, d in items
    )
    return f'<?xml version="1.0"?><rss version="2.0"><channel>{body}</channel></rss>'.encode()


GOOD = {
    "rss_rbi": rss(("Policy statement", "https://rbi.example/1", "Mon, 28 Dec 2026 01:30:00")),
    "rss_sebi": rss(
        ("New circular", "https://sebi.example/legal/circulars/1.html", "24 Dec, 2026 +0530"),
        ("Order against A Person", "https://sebi.example/enforcement/orders/2.html", "24 Dec, 2026 +0530"),
    ),
    "rss_fed": rss(("FOMC statement", "https://fed.example/1", "Wed, 09 Dec 2026 19:00:00 GMT")),
}


@pytest.fixture
def consent(ledger_db: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ARTHA_CONSENTED_SOURCES", ",".join(FEEDS))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def run(bodies: dict[str, bytes | int], calls: list[str] | None = None) -> dict[str, RunResult]:
    by_url = {FEEDS[k].url: v for k, v in bodies.items()}

    def handler(req: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(str(req.url))
        b = by_url[str(req.url)]
        return httpx.Response(b) if isinstance(b, int) else httpx.Response(200, content=b)

    owner = create_engine(get_settings().db_owner_url.get_secret_value())
    with owner.begin() as conn:  # a fresh quota for every run
        conn.execute(text("DELETE FROM ref.source_calls WHERE source_id LIKE 'rss%'"))
    owner.dispose()
    out = run_daily(
        "demo", DAY, only=set(bodies), transport=httpx.MockTransport(handler), sleep=lambda _s: None
    )
    return {r.source_id: r for r in out}


def rows(sql: str) -> list[Any]:
    with session_scope("demo") as db:
        return list(db.execute(text(sql)).all())


def test_a_time_without_a_zone_needs_the_feeds_zone_and_the_sebi_date_is_read() -> None:
    assert parse_feed(GOOD["rss_rbi"]) == ([], 1)
    (item,), rejected = parse_feed(GOOD["rss_rbi"], IST)
    assert rejected == 0 and item.published_at == datetime(2026, 12, 27, 20, 0, tzinfo=UTC)
    items, _ = parse_feed(GOOD["rss_sebi"])
    assert items[0].published_at == datetime(2026, 12, 23, 18, 30, tzinfo=UTC)
    # a zone that is stated always wins over the feed's default
    (fed,), _ = parse_feed(GOOD["rss_fed"], IST)
    assert fed.published_at == datetime(2026, 12, 9, 19, 0, tzinfo=UTC)


def test_nothing_is_fetched_without_consent(ledger_db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARTHA_CONSENTED_SOURCES", "")
    get_settings.cache_clear()
    calls: list[str] = []
    got = run(dict(GOOD), calls)
    get_settings.cache_clear()
    assert calls == [] and {r.status for r in got.values()} == {"SKIPPED"}


def test_headlines_are_stored_once_without_text_or_personal_notices(consent: None) -> None:
    first = run(dict(GOOD))
    assert {k: (r.status, r.stored) for k, r in first.items()} == dict.fromkeys(FEEDS, ("OK", 1))
    assert first["rss_sebi"].detail == "1 left out, 0 rejected"
    again = run(dict(GOOD))
    assert {(r.status, r.stored, r.duplicates) for r in again.values()} == {("OK", 0, 1)}
    stored = rows(
        "SELECT title, summary FROM news_events WHERE sources && ARRAY['rss_rbi','rss_sebi','rss_fed']"
    )
    assert sorted(r.title for r in stored) == ["FOMC statement", "New circular", "Policy statement"]
    assert {r.summary for r in stored} == {""}
    assert {r.file_path for r in rows("SELECT file_path FROM raw_payloads WHERE source_id LIKE 'rss%'")} == {
        None
    }
    with session_scope("demo") as db:
        health = {s.id: s.state for s in source_health(db, DAY, set(FEEDS)).sources}
    assert {health[f] for f in FEEDS} == {"ok"}


@pytest.mark.parametrize(
    ("bad", "status"),
    [
        (503, "FAILED"),
        (b"<html/>", "SCHEMA_DRIFT"),
        (rss(("Date format changed", "https://rbi.example/9", "28.12.2026")), "SCHEMA_DRIFT"),
        (rss(), "SCHEMA_DRIFT"),
    ],
)
def test_a_failing_feed_is_new_once_and_never_blocks_the_review(
    consent: None, bad: bytes | int, status: str
) -> None:
    pending = "SELECT count(*) FROM dq_quarantine WHERE resolution = 'PENDING'"
    before = rows(pending)
    run({"rss_rbi": GOOD["rss_rbi"]})
    first = run({"rss_rbi": bad, "rss_fed": GOOD["rss_fed"]})
    assert first["rss_rbi"].status == status and first["rss_rbi"].newly_failing
    assert first["rss_fed"].status == "OK"  # the other feeds still run
    second = run({"rss_rbi": bad})["rss_rbi"]
    assert second.status == status and not second.newly_failing
    assert run({"rss_rbi": GOOD["rss_rbi"]})["rss_rbi"].status == "OK"
    assert run({"rss_rbi": bad})["rss_rbi"].newly_failing  # it worked in between, so this is news again
    assert rows(pending) == before


def test_the_daily_job_announces_only_the_first_failure(
    ledger_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    told: list[list[str]] = []
    monkeypatch.setattr(jobs, "notify_problems", lambda _d, _q, failed: told.append(list(failed)) or "sent")
    monkeypatch.setattr(jobs, "_daily_risk", lambda *_a: {})
    monkeypatch.setattr(jobs, "_sip_reminder", lambda *_a: {})
    for day, new in ((25, True), (26, False)):
        monkeypatch.setattr(
            jobs, "run_daily", lambda *_a, new=new, **_k: [RunResult("rss_rbi", "FAILED", newly_failing=new)]
        )
        jobs.run_slot("demo", jobs._slot(date(2026, 12, day)))
    assert told == [["rss_rbi"]]
