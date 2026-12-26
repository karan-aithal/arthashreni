"""Read-only views for the remaining dashboard modules (Phase 9): the plan the engines work from (budget,
SIPs, reserves, IPS, personal context), IPO research and news, and the scheduled job history."""

import json
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import APIRouter
from sqlalchemy import text
from sqlalchemy.orm import Session

from arthashreni import research_store
from arthashreni.api.auth import RequireSession
from arthashreni.api.serialize import jsonable
from arthashreni.core.config import get_settings
from arthashreni.db.session import session_scope
from arthashreni.dq.measured import Measured, QualityStatus, day_stamp
from arthashreni.policy import store as pstore
from arthashreni.research.ipo import REQUIRED_FACTS

router = APIRouter(tags=["plan and research"])

CONTEXT_STATUS = {
    "KNOWN": QualityStatus.OK,
    "ASSUMED": QualityStatus.ESTIMATED,
    "UNKNOWN": QualityStatus.MISSING,
}


def _entered(value: Decimal | None, at: date | datetime, source: str) -> Measured[Decimal]:
    """A figure the investor entered: `ok` as entered, `missing` when there is none."""
    stamp = at if isinstance(at, datetime) else day_stamp(at)
    status = QualityStatus.MISSING if value is None else QualityStatus.OK
    return Measured(value, status, stamp, (source,))


def _number(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _context(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(
        text(
            "SELECT DISTINCT ON (field) id, field, value, certainty, recorded_at FROM personal_context "
            "ORDER BY field, id DESC"
        )
    ).all()
    out = []
    for r in rows:
        number = _number(r.value)
        measured = (
            None
            if number is None
            else Measured(number, CONTEXT_STATUS[r.certainty], r.recorded_at, (f"context:{r.id}",))
        )
        out.append(
            {
                "field": r.field,
                "certainty": r.certainty,
                "value": measured,
                "text": "" if number is not None else json.dumps(r.value),
            }
        )
    return out


def _ips(db: Session) -> dict[str, Any] | None:
    row = db.execute(
        text("SELECT version, approved_at, approved_note, body FROM ips_versions WHERE status = 'APPROVED'")
    ).one_or_none()
    if row is None:
        return None
    source = f"ips:v{row.version}"
    facts: list[dict[str, Any]] = []
    rules: dict[str, str] = {}
    for key, value in row.body.items():
        if key.endswith("_bands"):
            for name, band in value.items():
                for edge, share in band.items():
                    label = f"{key.removesuffix('_bands').replace('_', ' ')} {name} {edge}"
                    facts.append({"label": label, "value": _entered(_number(share), row.approved_at, source)})
        elif (number := _number(value)) is not None:
            facts.append({"label": key.replace("_", " "), "value": _entered(number, row.approved_at, source)})
        elif isinstance(value, str):
            rules[key.replace("_", " ")] = value
    return {
        "version": row.version,
        "approved_at": row.approved_at,
        "note": row.approved_note,
        "rules": rules,
        "facts": facts,
    }


@router.get("/plan")
def plan(_: RequireSession) -> dict[str, Any]:
    today = date.today()
    with session_scope() as db:
        budgets = db.execute(
            text(
                # one per date: the newest row for a date replaces older ones (policy.store.budget_for)
                "SELECT DISTINCT ON (effective_from) id, monthly_budget_inr, effective_from "
                "FROM budget_settings ORDER BY effective_from DESC, id DESC"
            )
        ).all()
        names = {int(r.id): str(r.name) for r in db.execute(text("SELECT id, name FROM ref.assets"))}
        out = {
            "budgets": [
                {
                    "effective_from": b.effective_from,
                    "amount": _entered(b.monthly_budget_inr, b.effective_from, f"budget_settings:{b.id}"),
                }
                for b in budgets
            ],
            "sips": [
                {
                    "asset": names.get(m.asset_id, f"asset {m.asset_id}"),
                    "platform": m.platform,
                    "day_of_month": str(m.day_of_month),
                    "status": m.status,
                    "start_date": m.start_date,
                    "amount": _entered(m.amount_inr, m.start_date, f"sip_mandates:{m.id}"),
                }
                for m in pstore.load_mandates(db)
            ],
            "reserves": [
                {
                    "name": r.name,
                    "kind": r.kind,
                    "available": _entered(r.available_inr, today, f"reserve:{r.id}"),
                    "blocked": _entered(r.blocked_inr, today, f"reserve:{r.id}"),
                    "target": _entered(r.target_inr, today, f"reserve:{r.id}"),
                }
                for r in pstore.reserve_balances(db)
            ],
            "ips": _ips(db),
            "context": _context(db),
        }
    return {"dataset": get_settings().dataset.upper(), **jsonable(out)}


@router.get("/research")
def research(_: RequireSession) -> dict[str, Any]:
    """IPO checklists, stored news and claims. Text from feeds and filings is data, shown as data."""
    today = date.today()
    with session_scope() as db:
        ipos = []
        for r in db.execute(
            text(
                "SELECT id, ipo_ref, board, status, research_class, min_lot_value_inr "
                "FROM ipo_applications ORDER BY id"
            )
        ).all():
            facts = research_store.recorded_facts(db, r.ipo_ref)
            ipos.append(
                {
                    "ref": r.ipo_ref,
                    "board": r.board,
                    "status": r.status,
                    "research_class": r.research_class,
                    "min_lot": _entered(r.min_lot_value_inr, today, f"ipo:{r.id}"),
                    "facts": facts,
                    "missing_facts": [f for f in REQUIRED_FACTS if f not in facts],
                }
            )
        news = [
            {
                "id": n.id,
                "published_at": n.published_at,
                "title": n.title,
                "sources": list(n.sources),
                "url": n.url,
            }
            for n in research_store.list_news(db)
        ]
        claims = [
            dict(c._mapping)
            for c in db.execute(
                text(
                    "SELECT id, subject, claim, evidence_kind, evidence_id, recorded_at FROM research_claims "
                    "ORDER BY id DESC LIMIT 200"
                )
            )
        ]
    out = jsonable({"ipos": ipos, "news": news, "claims": claims})
    return {"dataset": get_settings().dataset.upper(), **out}


@router.get("/jobs")
def jobs(_: RequireSession) -> dict[str, Any]:
    dataset = get_settings().dataset
    with session_scope() as db:
        rows = db.execute(
            text(
                "SELECT id, job_name, scheduled_for, finished_at, status, summary FROM ref.job_runs "
                "WHERE job_name LIKE :p ORDER BY scheduled_for DESC, id DESC LIMIT 30"
            ),
            {"p": f"%:{dataset}"},
        ).all()
    items = [
        {
            "id": r.id,
            "job": r.job_name.split(":")[0],
            "scheduled_for": r.scheduled_for,
            "finished_at": r.finished_at,
            "status": r.status,
            "note": r.summary.get("error")
            or ("waiting for your decision" if r.summary.get("waiting_for_approval") else ""),
        }
        for r in rows
    ]
    return {"dataset": dataset.upper(), "items": jsonable(items)}
