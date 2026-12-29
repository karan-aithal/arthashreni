"""Source health, the quarantine queue and the AMFI history fetch.

Fetching now and resolving quarantined items are in api/manage.py (ADR-0041).
"""

import threading
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from arthashreni.api.auth import RequireSession
from arthashreni.core.config import get_settings
from arthashreni.db.session import session_scope
from arthashreni.dq.health import source_health
from arthashreni.dq.store import list_quarantine
from arthashreni.ingestion.sources.ingest import backfill_fx, backfill_nav
from arthashreni.ingestion.sources.runner import RunResult

router = APIRouter(tags=["data quality"])
# ponytail: per-process lock; a CLI backfill running at the same time is not guarded
_backfill_lock = threading.Lock()


class RunOut(BaseModel):
    status: str
    stored: int
    quarantined: int
    detail: str


class SourceOut(BaseModel):
    id: str
    name: str
    state: str
    enabled: bool
    consented: bool
    freshness: str | None
    freshness_note: str | None
    latest_valid_at: date | None
    last_success_at: datetime | None
    last_failure_at: datetime | None
    calls_today: int
    daily_quota: int | None
    pending_quarantine: int


class HealthOut(BaseModel):
    dataset: str
    sources: list[SourceOut]
    pending_quarantine: int
    ledger_differences: int
    blocks_monthly_review: bool


@router.get("/sources/health")
def sources_health(_: RequireSession) -> HealthOut:
    s = get_settings()
    with session_scope() as db:
        rep = source_health(db, date.today(), s.consented())
    return HealthOut(
        dataset=s.dataset.upper(),
        sources=[
            SourceOut(**{**h.__dict__, "freshness": h.freshness.value if h.freshness else None})
            for h in rep.sources
        ],
        pending_quarantine=rep.pending_quarantine,
        ledger_differences=rep.ledger_differences,
        blocks_monthly_review=rep.blocks_monthly_review,
    )


@router.get("/quarantine")
def quarantine_queue(_: RequireSession, pending_only: bool = True) -> list[dict[str, Any]]:
    with session_scope() as db:
        return list_quarantine(db, pending_only=pending_only)


@router.post("/sources/amfi-history/backfill")
def amfi_history_backfill(_: RequireSession) -> list[RunOut]:
    """Fetch public NAV history for the held funds. Consent and data-quality checks apply as in the CLI."""
    return _backfill(lambda: backfill_nav(get_settings().dataset, date.today()))


@router.post("/sources/usd-inr/backfill")
def usd_inr_backfill(_: RequireSession, since: date) -> list[RunOut]:
    """Fetch past USD/INR reference rates for older US trades (ADR-0050). Only the dates are sent."""
    today = date.today()
    if not date(2000, 1, 1) <= since <= today:
        raise HTTPException(422, "choose a start date between 2000 and today")
    return _backfill(lambda: backfill_fx(get_settings().dataset, today, since))


def _backfill(fetch: Callable[[], list[RunResult]]) -> list[RunOut]:
    if not _backfill_lock.acquire(blocking=False):
        raise HTTPException(409, "a history fetch is already running")
    try:
        results = fetch()
    finally:
        _backfill_lock.release()
    return [
        RunOut(status=r.status, stored=r.stored, quarantined=r.quarantined, detail=r.detail) for r in results
    ]
