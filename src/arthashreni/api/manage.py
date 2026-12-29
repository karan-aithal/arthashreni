"""Routine changes from the web UI (ADR-0041): the CLI's `budget set`, `sip add/end/confirm`,
`reserve add/entry`, `reconcile accept`, `quarantine accept/correct/reject` and `market ingest`, over HTTP and
with the same code. It also reads a savings account statement for the emergency fund. Nothing here places a
trade or moves money."""

import threading
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import text

from arthashreni.api.auth import RequireSession
from arthashreni.api.imports import upload_body
from arthashreni.api.serialize import jsonable
from arthashreni.api.sources import RunOut
from arthashreni.api.spending import read_statement
from arthashreni.core.config import get_settings
from arthashreni.db.session import session_scope
from arthashreni.dq.measured import Measured, QualityStatus, day_stamp
from arthashreni.dq.store import resolve_quarantine
from arthashreni.ingestion import bank
from arthashreni.ingestion.sources.ingest import run_daily
from arthashreni.ledger.reconciliation import accept_difference, open_differences
from arthashreni.ledger.types import LedgerError
from arthashreni.policy import store as pstore

router = APIRouter(tags=["routine changes"])
# ponytail: per-process lock; a scheduled fetch in the same minute is not guarded (rows are de-duplicated)
_ingest_lock = threading.Lock()

Rupees = Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=2)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
STATEMENT_FRESH_DAYS = 31  # an older balance is saved as an estimate


class Saved(BaseModel):
    id: int


@router.get("/manage")
def options(_: RequireSession) -> dict[str, Any]:
    """What the forms need: accounts, funds, running SIPs, waiting instalments, reserves, differences."""
    s, today = get_settings(), date.today()
    with session_scope() as db:
        names = {int(r[0]): str(r[1]) for r in db.execute(text("SELECT id, name FROM ref.assets"))}
        accounts = {
            int(r[0]): str(r[1]) for r in db.execute(text("SELECT id, label FROM accounts ORDER BY label"))
        }
        funds = db.execute(
            text("SELECT id, name FROM ref.assets WHERE is_demo = :d ORDER BY name"),
            {"d": s.dataset == "demo"},
        ).all()
        running = [m for m in pstore.load_mandates(db) if m.status != "ENDED"]
        waiting = [i for i in pstore.sip_instalments(db, today) if i.state(today) == "WAITING"]
        out = {
            "accounts": [{"id": i, "name": n} for i, n in accounts.items()],
            "assets": [{"id": int(f.id), "name": f.name} for f in funds],
            "sips": [
                {"id": m.id, "name": names[m.asset_id], "amount": str(m.amount_inr), "day": m.day_of_month}
                for m in running
            ],
            "waiting": [
                {"id": i.mandate.id, "name": names[i.mandate.asset_id], "due": i.due,
                 "amount": str(i.mandate.amount_inr)}
                for i in waiting
            ],
            "reserves": [{"id": r.id, "name": r.name} for r in pstore.reserve_balances(db)],
            "differences": [
                {"id": d.reconciliation_id, "account": accounts[d.account_id], "asset": names[d.asset_id],
                 "as_of": d.as_of, "ledger_units": str(d.ledger_units),
                 "statement_units": str(d.statement_units)}
                for d in open_differences(db)
            ],
        }  # fmt: skip
    result: dict[str, Any] = jsonable(out)
    return result


class BudgetIn(BaseModel):
    amount: Rupees
    effective_from: date


@router.post("/budget", status_code=201)
def set_budget(_: RequireSession, body: BudgetIn) -> Saved:
    """The combined monthly budget from a date. History is kept."""
    with session_scope() as db:
        return Saved(id=pstore.set_budget(db, body.amount, body.effective_from))


class SipIn(BaseModel):
    asset_id: int
    account_id: int
    amount: Rupees
    day: int = Field(ge=1, le=31)
    start: date
    end: date | None = None


@router.post("/sips", status_code=201)
def add_sip(_: RequireSession, body: SipIn) -> Saved:
    """Record a SIP that already runs at the platform, so its amount is deducted first."""
    if body.end is not None and body.end < body.start:
        raise HTTPException(422, "the end date is before the start date")
    with session_scope() as db:
        platform = db.execute(
            text("SELECT platform FROM accounts WHERE id = :i"), {"i": body.account_id}
        ).scalar()
        known = db.execute(
            text("SELECT 1 FROM ref.assets WHERE id = :i AND is_demo = :d"),
            {"i": body.asset_id, "d": get_settings().dataset == "demo"},
        ).scalar()
        if platform is None or known is None:
            raise HTTPException(422, "unknown account or asset")
        same = (body.asset_id, body.account_id, body.amount, body.day)
        for m in pstore.load_mandates(db):
            if m.status != "ENDED" and (m.asset_id, m.account_id, m.amount_inr, m.day_of_month) == same:
                raise HTTPException(409, "this SIP is already recorded: it would be deducted twice")
        return Saved(
            id=pstore.add_sip(
                db, body.asset_id, body.account_id, body.amount, body.day, platform, body.start, body.end
            )
        )


class EndIn(BaseModel):
    on: date


@router.post("/sips/{mandate_id}/end")
def end_sip(_: RequireSession, mandate_id: int, body: EndIn) -> Saved:
    """Record that a SIP was stopped at the platform. This does not stop it there."""
    with session_scope() as db:
        current = next((m for m in pstore.load_mandates(db) if m.id == mandate_id), None)
        if current is None or current.status == "ENDED":
            raise HTTPException(409, "this SIP is not running")
        if body.on < current.start_date:
            raise HTTPException(422, "the end date is before the SIP started")
        return Saved(id=pstore.change_sip(db, mandate_id, status="ENDED", end_date=body.on))


class ConfirmIn(BaseModel):
    on: date
    units: Decimal = Field(gt=0)
    nav: Decimal = Field(gt=0)
    amount: Rupees | None = None
    stamp_duty: Decimal = Field(default=Decimal(0), ge=0)


@router.post("/sips/{mandate_id}/confirm", status_code=201)
def confirm_sip(_: RequireSession, mandate_id: int, body: ConfirmIn) -> Saved:
    """Record an instalment the platform already executed, with the platform's own figures (ADR-0035)."""
    try:
        with session_scope() as db:
            return Saved(
                id=pstore.confirm_sip(
                    db, mandate_id, body.on, body.units, body.nav, date.today(),
                    amount=body.amount, stamp_duty=body.stamp_duty,
                )
            )  # fmt: skip
    except (pstore.PolicyError, LedgerError) as exc:
        raise HTTPException(409, str(exc)) from exc


class ReserveIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    kind: Literal["CASH_RESERVE", "IPO_SINKING_FUND"]
    target: Rupees | None = None


@router.post("/reserves", status_code=201)
def add_reserve(_: RequireSession, body: ReserveIn) -> Saved:
    with session_scope() as db:
        if any(r.name == body.name for r in pstore.reserve_balances(db)):
            raise HTTPException(409, "a reserve with this name already exists")
        return Saved(id=pstore.ensure_reserve(db, body.name, body.kind, body.target))


class EntryIn(BaseModel):
    kind: Literal["TRANSFER_IN", "DIVIDEND_IN", "SALE_PROCEEDS_IN"]
    amount: Rupees
    on: date
    note: str | None = Field(default=None, max_length=2000)


@router.post("/reserves/{reserve_id}/entries", status_code=201)
def reserve_entry(_: RequireSession, reserve_id: int, body: EntryIn) -> Saved:
    """Record money that came into a reserve. Spending from one needs an approved review line."""
    with session_scope() as db:
        if all(r.id != reserve_id for r in pstore.reserve_balances(db)):
            raise HTTPException(404, "no such reserve")
        return Saved(id=pstore.reserve_add(db, reserve_id, body.kind, body.amount, body.on, note=body.note))


def _savings_statement(
    body: Annotated[bytes, Depends(upload_body)],
    name: Annotated[str, Query(min_length=1, max_length=200)],
    x_statement_password: Annotated[str | None, Header()] = None,
) -> bank.Statement:
    if not name.lower().endswith(".xls"):
        return read_statement(body, name, x_statement_password)
    try:
        return bank.read_post_office(body)
    except bank.StatementError as exc:
        raise HTTPException(422, f"could not read the statement: {exc}") from exc


@router.post("/emergency-fund/from-statement")
def emergency_fund(
    _: RequireSession, statement: Annotated[bank.Statement, Depends(_savings_statement)]
) -> dict[str, Any]:
    """The savings balance a statement ends with, and what moved it. Nothing is stored: the investor
    checks the figure and saves it with `/policy/context`."""
    s = bank.savings(statement)
    if s.balance < 0:
        raise HTTPException(422, "the statement ends below zero: this is not a savings account")
    with session_scope() as db:
        saved = pstore.saved_amount(db, "emergency_fund_inr")
    fresh = 0 <= (date.today() - s.last).days <= STATEMENT_FRESH_DAYS

    def figure(value: Decimal, day: date) -> Measured[Decimal]:
        status = QualityStatus.OK if fresh or day != s.last else QualityStatus.STALE
        return Measured(value, status, day_stamp(day), ("statement",))

    out: dict[str, Any] = jsonable(
        {
            "proposed": str(s.balance),
            "certainty": "KNOWN" if fresh else "ASSUMED",
            "already_saved": saved is not None and saved[0] == s.balance,
            # a figure entered after the statement ends may come from a newer one
            "saved_later": saved[1] if saved and saved[0] != s.balance and saved[1] > s.last else None,
            "balance": figure(s.balance, s.last),
            "fixed": [str(a) for a in s.fixed],
            "months": [
                {
                    "month": m.month,
                    "money_in": figure(m.money_in, m.last),
                    "fixed_out": figure(m.fixed_out, m.last),
                    "other_out": figure(m.other_out, m.last),
                    "balance": figure(m.balance, m.last),
                }
                for m in s.months
            ],
        }
    )
    return out


class ReasonIn(BaseModel):
    reason: Reason


@router.post("/reconciliations/{reconciliation_id}/accept")
def accept(_: RequireSession, reconciliation_id: int, body: ReasonIn) -> Saved:
    try:
        with session_scope() as db:
            accept_difference(db, reconciliation_id, body.reason)
    except LedgerError as exc:
        raise HTTPException(409, str(exc)) from exc
    return Saved(id=reconciliation_id)


class ResolveIn(ReasonIn):
    resolution: Literal["ACCEPTED", "CORRECTED", "REJECTED"]
    value: Decimal | None = Field(default=None, gt=0)


@router.post("/quarantine/{item_id}/resolve")
def resolve(_: RequireSession, item_id: int, body: ResolveIn) -> Saved:
    try:
        with session_scope() as db:
            resolve_quarantine(db, item_id, body.resolution, body.reason, body.value)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return Saved(id=item_id)


@router.post("/sources/ingest")
def ingest(_: RequireSession) -> list[RunOut]:
    """Fetch now from the consented sources, with the quotas and quality checks of the scheduled run."""
    if not _ingest_lock.acquire(blocking=False):
        raise HTTPException(409, "a fetch is already running")
    try:
        results = run_daily(get_settings().dataset, date.today())
    finally:
        _ingest_lock.release()
    return [
        RunOut(
            status=r.status, stored=r.stored, quarantined=r.quarantined, detail=f"{r.source_id}: {r.detail}"
        )
        for r in results
    ]
