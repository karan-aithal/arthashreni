"""Statement upload from the web UI (ADR-0036): the CLI's preview, commit and reject, over HTTP.

Uploading only previews. Rows reach the ledger when the investor commits the batch (C4), and a batch with
blocking, ambiguous or rejected rows cannot be committed from here. Nothing is sent to a broker."""

import json
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import unquote
from zipfile import BadZipFile

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import text

from arthashreni.api.auth import RequireSession
from arthashreni.api.serialize import jsonable
from arthashreni.core.config import get_settings
from arthashreni.db.session import session_scope
from arthashreni.dq.measured import Measured, QualityStatus, day_stamp
from arthashreni.ingestion import detect, indmoney
from arthashreni.ingestion.pipeline import commit_batch, preview_file, reject_batch
from arthashreni.ingestion.sources.ingest import backfill_fx
from arthashreni.ingestion.tables import MAX_FILE_BYTES
from arthashreni.ledger.types import LedgerError

router = APIRouter(tags=["imports"])


async def upload_body(request: Request, _: RequireSession) -> bytes:
    """The raw request body, read only after the session check and never beyond the size limit."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_FILE_BYTES:
            raise HTTPException(413, f"the file is larger than {MAX_FILE_BYTES // 1024 // 1024} MB")
    if not body:
        raise HTTPException(422, "the file is empty")
    return bytes(body)


class UploadOut(BaseModel):
    batch_id: int
    message: str


@router.get("/accounts")
def accounts(_: RequireSession) -> list[str]:
    """Accounts a broker file can belong to: not a deposit, and not a folio, which its CAS names."""
    with session_scope() as db:
        rows = db.execute(
            text("SELECT label FROM accounts WHERE account_kind NOT IN ('BANK', 'MF_FOLIO') ORDER BY label")
        )
        return [r.label for r in rows]


RATE_MARGIN = timedelta(days=5)  # as old as a rate may be (ADR-0050)


def _fetch_old_rates(path: Path, kind: str | None) -> None:
    """Fetch the USD/INR rates a US report needs, from its first day on (ADR-0052). Only dates are sent,
    and only to the consented source. Without a rate the preview says which day lacks one."""
    first, today = indmoney.first_day(path, kind), date.today()
    if first is None or first > today:
        return
    with session_scope() as db:
        known = db.execute(
            text(
                "SELECT 1 FROM fx_rates WHERE rate_type = 'FBIL_REF' AND valid_at BETWEEN :a AND :b LIMIT 1"
            ),
            {"a": first - RATE_MARGIN, "b": first},
        ).scalar()
    if known is None:
        backfill_fx(get_settings().dataset, today, first - RATE_MARGIN)


@router.post("/imports/preview", status_code=201)
def preview(
    body: Annotated[bytes, Depends(upload_body)],
    name: Annotated[str, Query(min_length=1, max_length=200)],
    account: str | None = None,
    only: Literal["indmoney"] | None = None,
    # a header, because addresses end up in the access log; used for this one read and never stored
    x_statement_password: Annotated[str | None, Header()] = None,
) -> UploadOut:
    """Parse an uploaded statement into a preview batch. The ledger is not touched."""
    file_name = Path(name.replace("\\", "/")).name  # the browser's name is a label, never a path
    if Path(file_name).suffix.lower() not in {".csv", ".xlsx", ".xls", ".pdf"}:
        raise HTTPException(422, "upload a .csv, .xlsx, .xls or CAS .pdf file")
    password = unquote(x_statement_password) if x_statement_password else None
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / file_name
        path.write_bytes(body)
        try:
            kind = detect.detect_format(path)
            if only == "indmoney" and kind not in detect.INDMONEY_REPORTS:
                raise HTTPException(
                    422,
                    "this is not an INDmoney Trades, Holdings, Dividend, Deposit and Withdrawal or US stocks "
                    "tax report",
                )
            _fetch_old_rates(path, kind)
            with session_scope() as db:
                res = preview_file(
                    db, get_settings().dataset, path, account=account or None, password=password
                )
        except (ValueError, KeyError, BadZipFile) as exc:
            raise HTTPException(422, f"could not read {file_name}: {exc}") from exc
    if res.batch_id is None:
        raise HTTPException(422, res.message)
    return UploadOut(batch_id=res.batch_id, message=res.message)


def _stated(candidate: dict[str, Any], key: str, on: str, row_id: int) -> Measured[Decimal] | None:
    value = candidate.get(key)
    if value is None:
        return None
    day = day_stamp(date.fromisoformat(on))
    return Measured(Decimal(str(value)), QualityStatus.OK, day, (f"import_row:{row_id}",))


@router.get("/imports/{batch_id}")
def detail(_: RequireSession, batch_id: int) -> dict[str, Any]:
    """One batch, row by row, as the file states it."""
    with session_scope() as db:
        batch = db.execute(
            text("SELECT file_name, source_kind, status, summary FROM import_batches WHERE id = :b"),
            {"b": batch_id},
        ).one_or_none()
        if batch is None:
            raise HTTPException(404, "no such import")
        rows = db.execute(
            text(
                """SELECT r.id, r.row_no, r.item_kind, r.parse_status, r.reject_reason, r.candidate, r.raw,
                          a.name AS asset
                   FROM transaction_imports_raw r
                   LEFT JOIN ref.assets a ON a.id = CAST(r.candidate->>'asset_id' AS bigint)
                   WHERE r.batch_id = :b ORDER BY r.row_no"""
            ),
            {"b": batch_id},
        ).all()
    items = []
    for r in rows:
        c = r.candidate or {}
        on = c.get("trade_date") or c.get("as_of") or c.get("ex_date")
        items.append(
            {
                "row_no": r.row_no,
                "status": r.parse_status,
                "reason": r.reject_reason,
                "date": on,
                "type": c.get("type") or c.get("action_type") or r.item_kind,
                "asset": r.asset,
                "quantity": _stated(c, "units" if "units" in c else "quantity", on, r.id) if on else None,
                "price": _stated(c, "price", on, r.id) if on else None,
                "net_cash_inr": _stated(c, "net_cash_inr", on, r.id) if on else None,
                # an unreadable row has no parsed fields, so show what the file says
                "raw": None if r.candidate else json.dumps(r.raw, ensure_ascii=False)[:300],
            }
        )
    left_out = [r for r in rows if r.parse_status in ("AMBIGUOUS", "REJECTED")]
    new = sum(r.parse_status == "NEW" for r in rows)
    blocking = batch.summary.get("blocking", [])
    return {
        "dataset": get_settings().dataset.upper(),
        "id": batch_id,
        "file_name": batch.file_name,
        "source_kind": batch.source_kind,
        "status": batch.status,
        "new": new,
        "can_commit": batch.status == "PREVIEW" and new > 0 and not blocking and not left_out,
        "blocking": blocking,
        "warnings": batch.summary.get("warnings", []),
        "rows": jsonable(items),
    }


class CommitOut(BaseModel):
    inserted: int
    open_differences: int
    differing: list[str]  # the holdings, by name


@router.post("/imports/{batch_id}/commit")
def commit(_: RequireSession, batch_id: int) -> CommitOut:
    """The investor's approval of one preview. All rows are written, or none."""
    try:
        with session_scope() as db:
            res = commit_batch(db, batch_id)
            names = db.execute(
                text("SELECT name FROM ref.assets WHERE id = ANY(:i) ORDER BY name"),
                {"i": [d.asset_id for d in res.open_differences]},
            ).scalars()
            differing = [str(n) for n in names]
    except LedgerError as exc:
        raise HTTPException(409, str(exc)) from exc
    return CommitOut(
        inserted=sum(res.inserted.values()),
        open_differences=len(res.open_differences),
        differing=differing,
    )


@router.post("/imports/{batch_id}/reject", status_code=200)
def reject(_: RequireSession, batch_id: int) -> dict[str, str]:
    """Discard a preview. The same file can be uploaded again later."""
    try:
        with session_scope() as db:
            reject_batch(db, batch_id)
    except LedgerError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"status": "REJECTED"}
