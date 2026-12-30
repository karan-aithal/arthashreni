"""Build adapters for the enabled, consented sources and run them (the daily ingest, G3)."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from functools import partial

import httpx
from pydantic import SecretStr
from sqlalchemy import text

from arthashreni import __version__
from arthashreni.core.config import Dataset, get_settings
from arthashreni.db.session import session_scope
from arthashreni.ingestion.sources.amfi import AmfiNav, AmfiNavHistory
from arthashreni.ingestion.sources.contract import Adapter, Window
from arthashreni.ingestion.sources.fx import Fbil, RbiFbil, SbiTt
from arthashreni.ingestion.sources.http import Http
from arthashreni.ingestion.sources.news import FEEDS, run_feed
from arthashreni.ingestion.sources.registry import SPECS, SourceSpec, sync_registry
from arthashreni.ingestion.sources.runner import RunResult, record_call, run_adapter
from arthashreni.ingestion.sources.sec import SecCompanyFacts
from arthashreni.ingestion.sources.tiingo import Tiingo

FUNDAMENTALS_EVERY_DAYS = 7  # companyfacts change only when a filing lands
US_HISTORY_DAYS = 365  # the window of the falls, volatility and correlations (portfolio.STATS_DAYS)
HISTORY_DAYS = 90  # AMFI's limit per history request
LOOKBACK_DAYS = {
    "amfi_nav": 0,
    "sbi_tt_archive": 14,
    "fbil_ref": 14,
    "rbi_fbil": 0,
    "tiingo_eod": 10,
    "sec_companyfacts": 1100,
    **dict.fromkeys(FEEDS, 0),
}
AUTOMATED = ("amfi_nav", "sbi_tt_archive", "fbil_ref", "rbi_fbil", "tiingo_eod", "sec_companyfacts", *FEEDS)


@dataclass(frozen=True)
class Plan:
    spec: SourceSpec
    adapter: Adapter | Http | None  # Http: a news feed, which yields headlines and no observations
    window: Window
    skip: str | None = None


def _log_call(dataset: Dataset, sid: str, ok: bool, status: int | None, detail: str) -> None:
    record_call(dataset, sid, ok, status, detail)


def _targets(dataset: Dataset) -> dict[str, list[str]]:
    with session_scope(dataset) as db:
        rows = db.execute(
            text("SELECT amfi_code, ticker, asset_class, cik FROM ref.assets WHERE is_demo = :d"),
            {"d": dataset == "demo"},
        ).all()
    return {
        "amfi": sorted({r[0] for r in rows if r[0]}),
        "us": sorted({r[1] for r in rows if r[1] and r[2] in ("EQUITY_US", "ETF_US")}),
        "cik": sorted({r[3] for r in rows if r[3]}),
    }


def plan(
    dataset: Dataset,
    today: date,
    *,
    only: set[str] | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
    force: bool = False,
    offline: bool = False,
) -> list[Plan]:
    settings = get_settings()
    targets = _targets(dataset)
    with session_scope(dataset) as db:
        sync_registry(db)
        reg = {
            r.id: r
            for r in db.execute(
                text("SELECT id, enabled, last_success_at FROM ref.data_source_registry")
            ).all()
        }
        used = {
            r[0]: r[1]
            for r in db.execute(
                text(
                    "SELECT source_id, count(*) FROM ref.source_calls "
                    "WHERE called_at >= date_trunc('day', now()) GROUP BY source_id"
                )
            ).all()
        }
    out: list[Plan] = []
    for sid in AUTOMATED:
        if only and sid not in only:
            continue
        spec = SPECS[sid]
        window = Window(today - timedelta(days=LOOKBACK_DAYS[sid]), today)

        def http(headers: dict[str, str] | None = None, sid: str = sid, spec: SourceSpec = spec) -> Http:
            return Http(
                sid,
                client=httpx.Client(transport=transport, follow_redirects=True) if transport else None,
                min_interval=spec.min_interval_seconds,
                headers={"User-Agent": f"arthashreni/{__version__}", **(headers or {})},
                sleep=sleep,
                on_call=partial(_log_call, dataset, sid),
            )

        skip: str | None = None
        adapter: Adapter | Http | None = None
        if not reg[sid].enabled:
            skip = "disabled in the registry"
        elif spec.daily_quota and used.get(sid, 0) >= spec.daily_quota:
            skip = f"daily quota of {spec.daily_quota} calls used"
        elif sid == "amfi_nav":
            skip, adapter = (
                (None, AmfiNav(http(), set(targets["amfi"]))) if targets["amfi"] else ("no MF assets", None)
            )
        elif sid == "sbi_tt_archive":
            adapter = SbiTt(http())
        elif sid == "fbil_ref":
            adapter = Fbil(http())
        elif sid == "rbi_fbil":
            adapter = RbiFbil(http())
        elif sid == "tiingo_eod":
            key = SecretStr("offline") if offline else settings.tiingo_api_key
            if not targets["us"]:
                skip = "no US assets"
            elif key is None:
                skip = "ARTHA_TIINGO_API_KEY is not set"
            else:
                adapter = Tiingo(http(), key.get_secret_value(), targets["us"])
        elif sid == "sec_companyfacts":
            ua = "offline" if offline else settings.sec_user_agent
            last = reg[sid].last_success_at
            if not targets["cik"]:
                skip = "no asset has a CIK"
            elif not ua:
                skip = "ARTHA_SEC_USER_AGENT is not set"
            elif last and not force and (today - last.date()).days < FUNDAMENTALS_EVERY_DAYS:
                skip = f"fetched {last.date()}; refreshed every {FUNDAMENTALS_EVERY_DAYS} days"
            else:
                adapter = SecCompanyFacts(http({"User-Agent": ua}), targets["cik"])
        elif sid in FEEDS:
            adapter = http()
        out.append(Plan(spec, adapter, window, skip))
    return out


def run_daily(
    dataset: Dataset,
    today: date,
    *,
    only: set[str] | None = None,
    transport: httpx.BaseTransport | None = None,
    offline: bool = False,
    sleep: Callable[[float], None] = time.sleep,
    force: bool = False,
    windows: dict[str, Window] | None = None,
) -> list[RunResult]:
    """Run every planned source. A failing source never stops the next one (invariant 13)."""
    results: list[RunResult] = []
    for p in plan(dataset, today, only=only, transport=transport, sleep=sleep, force=force, offline=offline):
        if p.adapter is None:
            results.append(RunResult(p.spec.id, "SKIPPED", detail=p.skip or ""))
            continue
        if isinstance(p.adapter, Http):
            results.append(run_feed(dataset, p.spec.id, p.adapter, today, offline=offline))
            continue
        window = (windows or {}).get(p.spec.id, p.window)
        results.append(run_adapter(dataset, p.adapter, window, offline=offline))
    return results


def backfill_fx(
    dataset: Dataset, today: date, since: date, *, transport: httpx.BaseTransport | None = None
) -> list[RunResult]:
    """Past USD/INR reference rates, which older US trades are converted with (ADR-0050)."""
    sid = Fbil.source_id
    return run_daily(
        dataset, today, only={sid}, transport=transport, force=True, windows={sid: Window(since, today)}
    )


def backfill_us(
    dataset: Dataset,
    today: date,
    *,
    since: date | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> RunResult:
    """A year of daily closes for the US holdings, one request per ticker (ADR-0056)."""
    p = plan(dataset, today, only={Tiingo.source_id}, transport=transport, sleep=sleep, force=True)[0]
    if not isinstance(p.adapter, Tiingo):
        return RunResult(p.spec.id, "SKIPPED", detail=p.skip or "")
    window = Window(since or today - timedelta(days=US_HISTORY_DAYS), today)
    return run_adapter(dataset, p.adapter, window, history=True)


def _history_start(dataset: Dataset) -> date | None:
    """The first day from which some fund in the ledger still lacks NAV history (None: no fund trades)."""
    with session_scope(dataset) as db:
        start: date | None = db.execute(
            text(
                """SELECT min(coalesce(h.newest, t.first - 7))
                   FROM (SELECT asset_id, min(trade_date) AS first FROM transactions_effective
                         GROUP BY asset_id) t
                   JOIN ref.assets a ON a.id = t.asset_id AND a.amfi_code IS NOT NULL
                   LEFT JOIN (SELECT asset_id, max(valid_at) AS newest FROM prices
                              WHERE source_id = 'amfi_nav_hist' GROUP BY asset_id) h
                     ON h.asset_id = t.asset_id"""
            )
        ).scalar()
    return start


def backfill_nav(
    dataset: Dataset,
    today: date,
    *,
    since: date | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> list[RunResult]:
    """Fetch NAV history for the held funds, one request per 90 days. Stops at the first failed window."""
    sid = AmfiNavHistory.source_id
    codes = set(_targets(dataset)["amfi"])
    with session_scope(dataset) as db:
        sync_registry(db)
    start = since or _history_start(dataset)
    if not codes or start is None:
        return [RunResult(sid, "SKIPPED", detail="no mutual fund trades in the ledger")]
    adapter = AmfiNavHistory(
        Http(
            sid,
            client=httpx.Client(transport=transport, follow_redirects=True),
            min_interval=SPECS[sid].min_interval_seconds,
            timeout=180.0,  # 90 days of every scheme is tens of MB
            headers={"User-Agent": f"arthashreni/{__version__}"},
            sleep=sleep,
            on_call=partial(_log_call, dataset, sid),
        ),
        codes,
    )
    results: list[RunResult] = []
    while start <= today:
        end = min(start + timedelta(days=HISTORY_DAYS - 1), today)
        results.append(run_adapter(dataset, adapter, Window(start, end)))
        if results[-1].status != "OK":
            break
        start = end + timedelta(days=1)
    return results
