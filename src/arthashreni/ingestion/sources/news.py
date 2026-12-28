"""Daily headlines from official RSS feeds (D1, ADR-0039): title, link and date of each item, nothing else.

News never feeds a number or a recommendation, so a failing feed is recorded and announced once but queues
nothing for review: a queued item would block the monthly review.
"""

import hashlib
import logging
from dataclasses import dataclass
from datetime import date, tzinfo

from sqlalchemy import text

from arthashreni.core.config import Dataset
from arthashreni.db.session import session_scope
from arthashreni.dq import store
from arthashreni.ingestion.sources.contract import NotConsented, SourceUnavailable
from arthashreni.ingestion.sources.http import Http
from arthashreni.ingestion.sources.runner import RunResult, check_consent, mark_source
from arthashreni.research.news import IST
from arthashreni.research_store import ResearchError, import_news

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Feed:
    url: str
    zone: tzinfo | None = None  # for a feed whose dates name no zone
    skip_link: str | None = None  # items whose link contains this are not stored


FEEDS: dict[str, Feed] = {
    "rss_rbi": Feed("https://rbi.org.in/pressreleases_rss.xml", zone=IST),
    # Most items are orders and recovery notices naming private persons, some with their tax number.
    "rss_sebi": Feed("https://www.sebi.gov.in/sebirss.xml", skip_link="/enforcement/"),
    "rss_fed": Feed("https://www.federalreserve.gov/feeds/press_monetary.xml"),
}


def run_feed(
    dataset: Dataset, source_id: str, http: Http, today: date, *, offline: bool = False
) -> RunResult:
    feed = FEEDS[source_id]
    try:
        check_consent(source_id, offline=offline)
        body = http.get(feed.url)
    except NotConsented as exc:
        return RunResult(source_id, "SKIPPED", detail=str(exc))
    except SourceUnavailable as exc:
        return _failed(dataset, source_id, "FAILED", str(exc))
    try:
        with session_scope(dataset) as db:
            r = import_news(
                db, body, source_id, zone=feed.zone, skip_link=feed.skip_link, headlines_only=True
            )
            if not (r.new or r.merged or r.repeat or r.skipped):
                raise ResearchError(
                    f"no usable item ({r.rejected} rejected): the feed format may have changed"
                )
            store.insert_raw_payload(
                db,
                source_id=source_id,
                sha256=hashlib.sha256(body).hexdigest(),
                window_start=today,
                window_end=today,
                schema_ok=True,
                file_path=None,  # the feed itself is not kept (ADR-0039)
                http_status=200,
            )
            mark_source(db, source_id, True)
    except ResearchError as exc:
        return _failed(dataset, source_id, "SCHEMA_DRIFT", str(exc))
    return RunResult(
        source_id,
        "OK",
        stored=r.new,
        duplicates=r.merged + r.repeat,
        detail=f"{r.skipped} left out, {r.rejected} rejected" if r.skipped or r.rejected else "",
    )


def _failed(dataset: Dataset, source_id: str, status: str, message: str) -> RunResult:
    with session_scope(dataset) as db:
        already = db.execute(
            text(
                "SELECT last_failure_at IS NOT NULL AND (last_success_at IS NULL "
                "OR last_failure_at > last_success_at) FROM ref.data_source_registry WHERE id = :s"
            ),
            {"s": source_id},
        ).scalar_one()
        mark_source(db, source_id, False)
    log.error("news feed failed", extra={"data": {"source": source_id, "error": message[:200]}})
    return RunResult(source_id, status, detail=message, newly_failing=not already)
