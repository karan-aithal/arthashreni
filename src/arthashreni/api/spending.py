"""Spend tracking over HTTP (ADR-0037). The browser sends the statement for the preview and again to save it;
nothing of it stays on the server in between, and the password is used for that one read."""

import tempfile
from datetime import date
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import unquote
from zipfile import BadZipFile

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel

from arthashreni import matching, spending
from arthashreni.api.auth import RequireSession
from arthashreni.api.imports import upload_body
from arthashreni.api.serialize import jsonable
from arthashreni.core.config import get_settings
from arthashreni.db.session import session_scope
from arthashreni.dq.measured import Measured, QualityStatus, day_stamp
from arthashreni.ingestion import bank, card

router = APIRouter(tags=["spending"])


def chosen_account(account: Annotated[str, Query(min_length=1, max_length=60)]) -> spending.Account:
    if not (account := account.strip()):
        raise HTTPException(422, "choose the bank account or card")
    with session_scope() as db:
        known = {a.key: a for a in spending.load_accounts(db)}
    return known.get(account) or spending.Account(account, account, account == spending.CARD)


Chosen = Annotated[spending.Account, Depends(chosen_account)]


def read_statement(body: bytes, name: str, password: str | None, from_card: bool = False) -> bank.Statement:
    suffix = Path(name).suffix.lower()
    if suffix not in {".pdf", ".csv", ".xlsx"}:
        raise HTTPException(422, "upload a .pdf, .csv or .xlsx statement")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"statement{suffix}"
        path.write_bytes(body)
        try:
            lines = bank.read_lines(path, unquote(password) if password else None)
            is_card = card.is_card(lines)
            if is_card != from_card:  # a card's purchases must never mix with a bank's rows
                raise HTTPException(
                    422,
                    "this is a credit card statement: use the section for credit cards"
                    if is_card
                    else "not a card statement the app can read: only SBI Card's monthly PDF works so far",
                )
            statement = card.parse_card(lines) if is_card else bank.parse(lines)
        except (ValueError, KeyError, BadZipFile) as exc:
            if "password" in str(exc).lower():
                raise HTTPException(422, "the PDF needs its password, or the password is wrong") from exc
            raise HTTPException(422, f"could not read the statement: {exc}") from exc
    if not statement.rows:
        raise HTTPException(422, "could not read the statement: too few rows to check a balance")
    return statement


Body = Annotated[bytes, Depends(upload_body)]
Name = Annotated[str, Query(min_length=1, max_length=200)]
Password = Annotated[str | None, Header()]  # a header, because addresses end up in the access log


def bank_statement(body: Body, name: Name, x_statement_password: Password = None) -> bank.Statement:
    return read_statement(body, name, x_statement_password)


def account_statement(
    chosen: Chosen, body: Body, name: Name, x_statement_password: Password = None
) -> bank.Statement:
    return read_statement(body, name, x_statement_password, chosen.card)


BankStatement = Annotated[bank.Statement, Depends(bank_statement)]
StatementBody = Annotated[bank.Statement, Depends(account_statement)]


@router.get("/spending")
def overview(_: RequireSession) -> dict[str, Any]:
    with session_scope() as db:
        accounts = spending.load_accounts(db)
        stored = spending.named(spending.load_months(db), accounts)
        investments = matching.load(db, stored, date.today())
    cards = frozenset(a.name for a in accounts if a.card)
    out: dict[str, Any] = jsonable(spending.overview(stored, cards=cards))
    return {
        "dataset": get_settings().dataset.upper(),
        "accounts": [{"key": a.key, "name": a.name, "card": a.card} for a in accounts],
        "choices": spending.CATEGORIES,
        "kinds": spending.KINDS,
        "investments": jsonable(investments),
        **out,
    }


class AccountIn(BaseModel):
    name: str
    card: bool = False
    key: str | None = None  # given: rename this account


@router.post("/spending/accounts", status_code=201)
def account(_: RequireSession, body: AccountIn) -> dict[str, str]:
    """Add a bank or card to the list, or rename one."""
    try:
        with session_scope() as db:
            return {"key": spending.save_account(db, body.name, body.card, body.key)}
    except spending.SpendError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/spending/preview")
def preview(_: RequireSession, statement: StatementBody, chosen: Chosen) -> dict[str, Any]:
    """What saving would record. Nothing is stored."""
    with session_scope() as db:
        labels, known = spending.load_labels(db), spending.load_payers(db)
        stored = spending.named(spending.load_parts(db), spending.load_accounts(db))
    last = day_stamp(statement.rows[-1].day)
    months = [
        {
            "month": m.month,
            "first_day": m.first_day,
            "last_day": m.last_day,
            "rows": m.rows,
            "skipped": spending.refusal(stored, chosen.name, m, chosen.card),
            "replaces": spending.replaces(stored, chosen.name, m),
            "money_in": spending.figure(m.money_in, m, "statement"),
            "spent": spending.figure(spending.spent(m), m, "statement"),
            "not_spent": spending.figure(spending.not_spent(m), m, "statement"),
            "income": spending.flag_unsorted(spending.figure(spending.earned(m), m, "statement"), m.unsorted),
            "unsorted": spending.figure(m.unsorted, m, "statement"),
            "uncategorised": spending.figure(m.totals.get(spending.UNPLACED, spending.ZERO), m, "statement"),
        }
        for m in spending.monthly(statement, labels, known)
    ]
    people, paid_by = (
        [
            {
                "payee": p.name,
                "category": p.category,
                "payments": p.payments,
                "total": Measured(p.total, QualityStatus.OK, last, ("statement",)),
            }
            for p in found
        ]
        for found in (spending.payees(statement, labels), spending.payers(statement, labels, known))
    )
    out: dict[str, Any] = jsonable(
        {
            "account": chosen.name,
            "rows": len(statement.rows),
            "notes": statement.notes,
            "months": months,
            "payees": people,
            "payers": paid_by,
        }
    )
    return out


class SavedOut(BaseModel):
    saved: int
    skipped: int


@router.post("/spending/save")
def save(_: RequireSession, statement: StatementBody, chosen: Chosen) -> SavedOut:
    """Store the monthly totals. The rows are not stored."""
    try:
        with session_scope() as db:
            months = spending.monthly(statement, spending.load_labels(db), spending.load_payers(db))
            saved, skipped = spending.save_months(db, chosen.key, months)
    except spending.SpendError as exc:
        raise HTTPException(422, str(exc)) from exc
    return SavedOut(saved=len(saved), skipped=len(skipped))


class LabelsIn(BaseModel):
    labels: dict[str, str] = {}
    payers: dict[str, str] = {}  # who paid the investor, and what kind of money it is


@router.post("/spending/labels")
def labels(_: RequireSession, body: LabelsIn) -> dict[str, int]:
    """Remember the category of each payee, for this statement and later ones."""
    try:
        with session_scope() as db:
            spending.save_labels(db, body.labels)
            spending.save_payers(db, body.payers)
    except spending.SpendError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"saved": len(body.labels) + len(body.payers)}
