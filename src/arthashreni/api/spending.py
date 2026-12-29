"""Spend tracking over HTTP (ADR-0037). The browser sends the statement for the preview and again to save it;
nothing of it stays on the server in between, and the password is used for that one read."""

import tempfile
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import unquote
from zipfile import BadZipFile

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel

from arthashreni import spending
from arthashreni.api.auth import RequireSession
from arthashreni.api.imports import upload_body
from arthashreni.api.serialize import jsonable
from arthashreni.core.config import get_settings
from arthashreni.db.session import session_scope
from arthashreni.dq.measured import Measured, QualityStatus, day_stamp
from arthashreni.ingestion import bank, card

router = APIRouter(tags=["spending"])


def read_statement(
    body: Annotated[bytes, Depends(upload_body)],
    name: Annotated[str, Query(min_length=1, max_length=200)],
    # a header, because addresses end up in the access log
    x_statement_password: Annotated[str | None, Header()] = None,
) -> bank.Statement:
    suffix = Path(name).suffix.lower()
    if suffix not in {".pdf", ".csv", ".xlsx"}:
        raise HTTPException(422, "upload a .pdf, .csv or .xlsx statement")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"statement{suffix}"
        path.write_bytes(body)
        try:
            lines = bank.read_lines(path, unquote(x_statement_password) if x_statement_password else None)
            statement = card.parse_card(lines) if card.is_card(lines) else bank.parse(lines)
        except (ValueError, KeyError, BadZipFile) as exc:
            if "password" in str(exc).lower():
                raise HTTPException(422, "the PDF needs its password, or the password is wrong") from exc
            raise HTTPException(422, f"could not read the statement: {exc}") from exc
    if not statement.rows:
        raise HTTPException(422, "could not read the statement: too few rows to check a balance")
    return statement


StatementBody = Annotated[bank.Statement, Depends(read_statement)]


def _account(statement: bank.Statement, typed: str) -> str:
    """A card statement names its own account, so it can never mix with a bank's months."""
    name = spending.CARD if statement.card_period else typed.strip()
    if not statement.card_period and name == spending.CARD:
        raise HTTPException(
            422, f"{name} is the name for card statements: give the bank account another name"
        )
    return name


@router.get("/spending")
def overview(_: RequireSession) -> dict[str, Any]:
    with session_scope() as db:
        stored = spending.load_months(db)
    out: dict[str, Any] = jsonable(spending.overview(stored))
    return {
        "dataset": get_settings().dataset.upper(),
        "accounts": sorted({s.account for s in stored}),
        "choices": spending.CATEGORIES,
        **out,
    }


@router.post("/spending/preview")
def preview(_: RequireSession, statement: StatementBody, account: str) -> dict[str, Any]:
    """What saving would record. Nothing is stored."""
    account = _account(statement, account)
    with session_scope() as db:
        labels, stored = spending.load_labels(db), spending.load_parts(db)
    last = day_stamp(statement.rows[-1].day)
    months = [
        {
            "month": m.month,
            "first_day": m.first_day,
            "last_day": m.last_day,
            "rows": m.rows,
            "skipped": spending.refusal(stored, account, m),
            "money_in": spending.figure(m.money_in, m, "statement"),
            "spent": spending.figure(spending.spent(m), m, "statement"),
            "not_spent": spending.figure(spending.not_spent(m), m, "statement"),
            "uncategorised": spending.figure(m.totals.get(spending.UNPLACED, spending.ZERO), m, "statement"),
        }
        for m in spending.monthly(statement, labels)
    ]
    people = [
        {
            "payee": p.name,
            "category": p.category,
            "payments": p.payments,
            "total": Measured(p.total, QualityStatus.OK, last, ("statement",)),
        }
        for p in spending.payees(statement, labels)
    ]
    out: dict[str, Any] = jsonable(
        {
            "account": account,
            "rows": len(statement.rows),
            "notes": statement.notes,
            "months": months,
            "payees": people,
        }
    )
    return out


class SavedOut(BaseModel):
    saved: int
    skipped: int


@router.post("/spending/save")
def save(_: RequireSession, statement: StatementBody, account: str) -> SavedOut:
    """Store the monthly totals. The rows are not stored."""
    try:
        with session_scope() as db:
            months = spending.monthly(statement, spending.load_labels(db))
            saved, skipped = spending.save_months(db, _account(statement, account), months)
    except spending.SpendError as exc:
        raise HTTPException(422, str(exc)) from exc
    return SavedOut(saved=len(saved), skipped=len(skipped))


class LabelsIn(BaseModel):
    labels: dict[str, str]


@router.post("/spending/labels")
def labels(_: RequireSession, body: LabelsIn) -> dict[str, int]:
    """Remember the category of each payee, for this statement and later ones."""
    try:
        with session_scope() as db:
            spending.save_labels(db, body.labels)
    except spending.SpendError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"saved": len(body.labels)}
