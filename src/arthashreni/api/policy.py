"""Personal context and IPS from the web UI (ADR-0038): the CLI's `context set`, `context import-statement`,
`ips draft` and `ips approve`, over HTTP. Nothing is chosen for the investor, and a draft is approved only by
the investor's own request with a note."""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from arthashreni import spending
from arthashreni.api.auth import RequireSession
from arthashreni.api.serialize import jsonable
from arthashreni.api.spending import BankStatement
from arthashreni.core.classify import ASSET_CLASSES
from arthashreni.core.config import PROJECT_ROOT, get_settings
from arthashreni.db.session import session_scope
from arthashreni.dq.measured import Measured, QualityStatus, day_stamp, m_mul
from arthashreni.ingestion import bank
from arthashreni.policy import store as pstore
from arthashreni.policy.context import FIELDS, Certainty, Context
from arthashreni.policy.ips import IPS

router = APIRouter(tags=["policy setup"])

_LISTS = {"planned_expenses", "goals", "planned_withdrawals"}


def _value(name: str, value: Any) -> Any:
    """A context value as it is stored: amounts as exact decimal text, so no float reaches the engines."""
    if name == "income_stable":
        if not isinstance(value, bool):
            raise ValueError("income_stable is true or false")
        return value
    if name in _LISTS:
        if not isinstance(value, list):
            raise ValueError(f"{name} is a list")
        if name == "planned_expenses":
            for item in value:
                date.fromisoformat(str(item["date"]))
        return value
    amount = Decimal(str(value))
    if isinstance(value, bool) or not amount.is_finite() or amount < 0:
        raise ValueError(f"{name} is an amount of zero or more")
    return str(amount)


CERTAINTY = {Certainty.KNOWN: QualityStatus.OK, Certainty.ASSUMED: QualityStatus.ESTIMATED}


def _from_spending(db: Session, context: Context) -> list[dict[str, Any]]:
    """What the saved statements say about two figures of the plan (ADR-0049). It changes nothing: a figure
    counts only when the investor saves it with `/policy/context`."""
    cards = frozenset(a.key for a in spending.load_accounts(db) if a.card)
    o = spending.overview(spending.load_months(db), cards=cards)
    approved = pstore.approved_ips(db)

    def now(name: str) -> Measured[Decimal] | None:
        c = context.get(name)
        if c is None or c.value is None or c.certainty not in CERTAINTY:
            return None
        saved = pstore.saved_amount(db, name)
        assert saved is not None  # the context has it
        return Measured(saved[0], CERTAINTY[c.certainty], day_stamp(saved[1]), (f"context:{name}",))

    def fund(expenses: Measured[Decimal] | None) -> Measured[Decimal] | None:
        if approved is None or expenses is None:
            return None
        _, version, ips = approved
        ok = QualityStatus.OK
        return m_mul(
            expenses, Measured(ips.emergency_fund_min_months, ok, expenses.as_of, (f"ips:v{version}",))
        )

    out = []
    for name, found, months in (
        ("take_home_income_inr", o.average_income, o.income_months),
        ("essential_expenses_inr", o.average_spent, o.average_months),
    ):
        if found.value is None:
            continue
        saved, expenses = now(name), name == "essential_expenses_inr"
        out.append(
            {
                "field": name,
                "now": saved,
                "found": found,
                "months": months,
                "same": saved is not None and saved.value == found.value,
                "unplaced": spending.average_unplaced(o) if expenses else None,
                "fund_now": fund(saved) if expenses else None,
                "fund_then": fund(found) if expenses else None,
            }
        )
    return out


@router.get("/policy")
def state(_: RequireSession) -> dict[str, Any]:
    dataset = get_settings().dataset
    with session_scope() as db:
        context = pstore.load_context(db)
        funds = db.execute(
            text(
                "SELECT name, isin, amfi_code FROM ref.assets WHERE asset_class = 'MF' AND is_demo = :d "
                "AND (isin IS NOT NULL OR amfi_code IS NOT NULL) ORDER BY name"
            ),
            {"d": dataset == "demo"},
        ).all()
        latest = db.execute(
            text("SELECT version, status, body FROM ips_versions ORDER BY version DESC LIMIT 1")
        ).one_or_none()
        measured = jsonable(_from_spending(db, context))
    return {
        "dataset": dataset.upper(),
        "asset_classes": list(ASSET_CLASSES),
        "funds": [{"key": f.isin or f"AMFI:{f.amfi_code}", "name": f.name} for f in funds],
        "context": {
            name: {
                "value": c.value if isinstance(c.value, bool | list) else str(c.value),
                "certainty": c.certainty.value,
            }
            for name, c in context.items()
            if name in FIELDS
        },
        "from_spending": measured,
        "latest": None
        if latest is None
        else {"version": latest.version, "status": latest.status, "body": latest.body},
    }


class Entry(BaseModel):
    value: Any
    certainty: Literal["KNOWN", "ASSUMED"] = "KNOWN"


@router.post("/policy/context")
def save_context(_: RequireSession, entries: dict[str, Entry]) -> dict[str, int]:
    """All the given fields, or none."""
    try:
        if unknown := sorted(set(entries) - set(FIELDS)):
            raise ValueError(f"unknown field(s): {', '.join(unknown)}")
        values = {name: _value(name, e.value) for name, e in entries.items()}
    except (ValueError, InvalidOperation, KeyError, TypeError) as exc:
        raise HTTPException(422, str(exc) or "not a number") from exc
    with session_scope() as db:
        for name, value in values.items():
            pstore.set_context(db, name, value, Certainty(entries[name].certainty))
    return {"saved": len(values)}


@router.post("/policy/context/from-statement")
def from_statement(_: RequireSession, statement: BankStatement) -> dict[str, Any]:
    """Figures a bank statement suggests (ADR-0034). Nothing is stored: the investor checks and saves them."""
    try:
        rules = bank.load_rules(PROJECT_ROOT / "config" / "bank_rules.toml")
        payees = bank.load_payees(PROJECT_ROOT / "config" / "bank_payees.toml")
        figures = bank.summarise(statement, bank.with_payees(rules, payees))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    with session_scope() as db:
        saved = {k: pstore.saved_amount(db, k) for k in figures.proposed}
    same = {k for k, v in figures.proposed.items() if (now := saved[k]) and now[0] == v}
    return {
        "months": figures.months,
        "proposed": {k: str(v) for k, v in figures.proposed.items() if k not in same},
        "already_saved": sorted(same),
    }


@router.post("/policy/ips/draft", status_code=201)
def draft(_: RequireSession, body: dict[str, Any]) -> dict[str, int]:
    """Validate and store a DRAFT. A draft is never used for allocation."""
    if unknown := sorted(set(body) - set(IPS.model_fields)):  # a mistyped rule must not be dropped silently
        raise HTTPException(422, f"unknown rule(s): {', '.join(unknown)}")
    try:
        ips = IPS.model_validate(body)
    except ValidationError as exc:
        problems = [f"{'.'.join(map(str, e['loc'])) or 'IPS'}: {e['msg']}" for e in exc.errors()]
        raise HTTPException(422, "; ".join(problems)) from exc
    if bad_classes := sorted(set(ips.asset_class_bands) - set(ASSET_CLASSES)):
        raise HTTPException(422, f"unknown asset class: {', '.join(bad_classes)}")
    with session_scope() as db:
        if bad := pstore.unknown_fund_bands(db, get_settings().dataset, ips):
            raise HTTPException(422, f"not a registered mutual fund: {', '.join(bad)}")
        return {"version": pstore.create_ips_draft(db, ips)}


class Approval(BaseModel):
    note: str


@router.post("/policy/ips/{version}/approve")
def approve(_: RequireSession, version: int, body: Approval) -> dict[str, int]:
    """The investor's approval. It supersedes the previously approved version."""
    try:
        with session_scope() as db:
            pstore.approve_ips(db, version, body.note)
    except pstore.PolicyError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"version": version}
