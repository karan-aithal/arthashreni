"""Risk, monthly review and the investor's decisions. Two writes exist (ADR-0032): storing the month's
recommendation and recording a decision. Neither places, changes or cancels a trade, SIP or mandate."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from arthashreni.api.auth import RequireSession
from arthashreni.api.serialize import jsonable
from arthashreni.assistant import load_explanation
from arthashreni.core.config import get_settings
from arthashreni.db.as_of import price_as_of
from arthashreni.db.session import session_scope
from arthashreni.dq.measured import Measured, QualityStatus, day_stamp
from arthashreni.policy import store as pstore
from arthashreni.policy.recommendation import Recommendation
from arthashreni.review import Blocker, blockers, monthly_review, run_risk

router = APIRouter(tags=["risk and review"])


class StoreRequest(BaseModel):
    period: date
    as_of: date


class DecisionRequest(BaseModel):
    recommendation_id: int
    line_id: int | None = None  # None: every line that has no final decision yet
    decision: Literal["APPROVE", "REJECT", "MODIFY", "DEFER"]
    reason: str = Field(min_length=1, max_length=2000)
    modified_amount_inr: Decimal | None = Field(default=None, ge=0, max_digits=20, decimal_places=2)


@router.get("/risk")
def risk(_: RequireSession, as_of: date | None = None) -> dict[str, Any]:
    """Signals, the four-level rating, stress scenarios (not predictions) and the alerts that would be new."""
    dataset = get_settings().dataset
    with session_scope() as db:
        run = run_risk(db, dataset, as_of or date.today())
    out: dict[str, Any] = jsonable(run)
    out["dataset"] = dataset.upper()
    return out


def _fact(value: Decimal | None, at: datetime, source: str) -> Measured[Decimal] | None:
    """An amount that was written down (a recommendation or a decision), so it is `ok` as recorded."""
    return None if value is None else Measured(value, QualityStatus.OK, at, (source,))


def decision_history(db: Session, recommendation_id: int | None = None) -> list[dict[str, Any]]:
    """Every decision ever recorded, newest first (the audit view: nothing is overwritten)."""
    rows = db.execute(
        text(
            """WITH l AS (
                   SELECT id, recommendation_id, action, amount_inr, detail,
                          row_number() OVER (PARTITION BY recommendation_id ORDER BY id) - 1 AS n
                   FROM recommendation_lines)
               SELECT d.id, d.recommendation_id, d.line_id, r.period, l.detail->>'subject', l.action,
                      l.amount_inr, r.payload->'lines'->(l.n::int)->>'data_freshness', d.decision, d.reason,
                      d.modified_amount_inr, d.decided_at
               FROM decisions d JOIN recommendations r ON r.id = d.recommendation_id
               LEFT JOIN l ON l.id = d.line_id
               WHERE CAST(:r AS bigint) IS NULL OR d.recommendation_id = :r
               ORDER BY d.id DESC LIMIT 500"""
        ),
        {"r": recommendation_id},
    ).all()
    out = []
    for r in rows:
        amount = _fact(r[6], r[11], f"recommendation_line:{r[2]}")
        if amount is not None and r[7]:  # the line's data quality travels with its amount (invariant 7)
            amount = Measured(amount.value, QualityStatus(r[7]), amount.as_of, amount.source_ids)
        out.append(
            {
                "id": r[0], "recommendation_id": r[1], "line_id": r[2], "period": r[3], "subject": r[4],
                "action": r[5], "recommended_inr": amount, "decision": r[8], "reason": r[9],
                "modified_inr": _fact(r[10], r[11], f"decision:{r[0]}"), "decided_at": r[11],
            }
        )  # fmt: skip
    return out


def _view(
    db: Session, rec: Recommendation, rec_id: int | None, blocking: tuple[Blocker, ...] = ()
) -> dict[str, Any]:
    line_ids: list[int] = []
    decisions: list[dict[str, Any]] = []
    if rec_id is not None:
        line_ids = [
            int(r[0])
            for r in db.execute(
                text("SELECT id FROM recommendation_lines WHERE recommendation_id = :r ORDER BY id"),
                {"r": rec_id},
            )
        ]
        decisions = decision_history(db, rec_id)
    return {
        "dataset": get_settings().dataset.upper(),
        "stored": rec_id is not None,
        "id": rec_id,
        "line_ids": line_ids,
        "decisions": jsonable(decisions),
        "blockers": jsonable(blocking),
        "explanation": load_explanation(get_settings().dataset, rec),
        "recommendation": rec.model_dump(mode="json"),
    }


@router.get("/review")
def review(_: RequireSession, period: date | None = None, as_of: date | None = None) -> dict[str, Any]:
    """The stored recommendation for the month if one exists, otherwise the one the engines would produce now.
    `human_approval_required` is always true."""
    dataset = get_settings().dataset
    today = as_of or date.today()
    month = (period or today).replace(day=1)
    with session_scope() as db:
        stored = pstore.load_recommendation(db, month)
        if stored is not None:
            return _view(db, stored[1], stored[0])
        try:
            fresh = monthly_review(db, dataset, month, today)
        except pstore.PolicyError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return _view(db, fresh.recommendation, None, blockers(db, fresh))


@router.post("/review/store", status_code=201)
def store(_: RequireSession, body: StoreRequest) -> dict[str, int]:
    """Freeze the month's envelope and recommendation so it can be decided (`review run --commit`)."""
    if body.as_of > date.today():
        raise HTTPException(status_code=422, detail="the review date cannot be in the future")
    with session_scope() as db:
        try:
            m = monthly_review(
                db, get_settings().dataset, body.period.replace(day=1), body.as_of, persist_risk=True
            )
            return {"id": pstore.allocate_period(db, m.recommendation, m.ips_row_id)}
        except pstore.PolicyError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/review/decisions", status_code=201)
def decide(_: RequireSession, body: DecisionRequest) -> dict[str, int]:
    """Record the investor's decision. It executes nothing."""
    try:
        with session_scope() as db:
            decision_id = pstore.record_decision(
                db, body.recommendation_id, body.line_id, body.decision, body.reason, date.today(),
                modified_amount=body.modified_amount_inr,
            )  # fmt: skip
    except pstore.PolicyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DBAPIError as exc:  # a database rule (balance, one final decision) refused it
        raise HTTPException(status_code=409, detail="the database refused this decision") from exc
    return {"id": decision_id}


@router.get("/decisions")
def decisions(_: RequireSession) -> dict[str, Any]:
    with session_scope() as db:
        items = decision_history(db)
    return {"dataset": get_settings().dataset.upper(), "items": jsonable(items)}


def _price_evidence(db: Session, asset_id: int, day: date, known_at: datetime) -> dict[str, Any]:
    name = db.scalar(text("SELECT name FROM ref.assets WHERE id = :a"), {"a": asset_id})
    price = price_as_of(db, asset_id, day, known_at=known_at)
    return {"title": f"Price of {name}", "notes": [], "facts": [{"label": "close", "value": price}]}


def _ips_evidence(db: Session, version: int) -> dict[str, Any]:
    row = db.execute(
        text("SELECT status, approved_at, approved_note, body FROM ips_versions WHERE version = :v"),
        {"v": version},
    ).one()
    facts = [
        {
            "label": f"{group.removesuffix('_bands').replace('_', ' ')} {name} {edge}",
            "value": _fact(Decimal(str(value)), row.approved_at, f"ips:v{version}"),
        }
        for group in ("asset_class_bands", "country_bands", "currency_bands", "fund_bands")
        for name, band in row.body.get(group, {}).items()
        for edge, value in band.items()
    ]
    note = f"{row.status.lower()}: {row.approved_note or ''}"
    return {
        "title": f"Investment Policy Statement v{version}",
        "notes": [note, "bands are fractions of the portfolio"],
        "facts": facts,
    }


def _risk_evidence(db: Session, day: date, known_at: datetime) -> dict[str, Any]:
    params = {"d": day, "k": known_at}
    level = db.execute(
        text(
            "SELECT level, drivers FROM risk_levels WHERE as_of = :d AND recorded_at <= :k "
            "ORDER BY id DESC LIMIT 1"
        ),
        params,
    ).one_or_none()
    rows = db.execute(
        text(
            """SELECT DISTINCT ON (s.signal_id, s.asset_id)
                      s.id, s.signal_id, a.name, s.value, s.status, s.level
               FROM risk_signals s LEFT JOIN ref.assets a ON a.id = s.asset_id
               WHERE s.as_of = :d AND s.recorded_at <= :k ORDER BY s.signal_id, s.asset_id, s.id DESC"""
        ),
        params,
    ).all()
    facts = [
        {
            "label": " ".join(x for x in (r.signal_id, r.name, r.level) if x),
            "value": Measured(r.value, QualityStatus(r.status), day_stamp(day), (f"risk_signal:{r.id}",)),
        }
        for r in rows
    ]
    notes = (
        ["no stored risk run for this date"]
        if level is None
        else [f"level {level.level}", *(str(d) for d in level.drivers)]
    )
    return {"title": f"Risk run of {day.isoformat()}", "notes": notes, "facts": facts}


@router.get("/review/evidence")
def evidence(_: RequireSession, recommendation_id: int) -> dict[str, Any]:
    """What each evidence id of a stored recommendation points at, as known when it was stored (E4)."""
    with session_scope() as db:
        row = db.execute(
            text("SELECT payload, created_at FROM recommendations WHERE id = :i"), {"i": recommendation_id}
        ).one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="no such stored recommendation")
        rec = Recommendation.model_validate(row.payload)
        items: dict[str, Any] = {}
        for eid in sorted({e for line in rec.lines for e in line.evidence_ids}):
            kind, _sep, rest = eid.partition(":")
            if kind == "price":
                asset_id, day = rest.split(":")
                items[eid] = _price_evidence(db, int(asset_id), date.fromisoformat(day), row.created_at)
            elif kind == "ips":
                items[eid] = _ips_evidence(db, int(rest.removeprefix("v")))
            elif kind == "risk_level":
                items[eid] = _risk_evidence(db, rec.review_date, row.created_at)
            else:
                items[eid] = {"title": eid, "notes": ["this evidence id cannot be resolved"], "facts": []}
    return {"dataset": get_settings().dataset.upper(), "items": jsonable(items)}
