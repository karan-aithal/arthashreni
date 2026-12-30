"""Import workflow (C4): parse -> fingerprint -> duplicate check -> preview batch -> approve -> commit.

Preview stores the raw row and its normalised candidate in append-only `transaction_imports_raw`.
Nothing reaches the ledger until `commit_batch`, which also rebuilds lots and reconciles against
statement holdings. A failure anywhere in commit rolls the whole transaction back.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from casparser.types import CASData, NSDLCASData
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from arthashreni.core.config import Dataset
from arthashreni.db.as_of import valuation_fx_typed
from arthashreni.ingestion import cas, console, csv_template, detect, indmoney, indmoney_gaps, post_office
from arthashreni.ingestion.common import (
    CORPORATE_ACTION,
    STATEMENT_HOLDING,
    TRANSACTION,
    ImportRowError,
    ParsedFile,
    ParsedRow,
)
from arthashreni.ingestion.sources.runner import store_statement_price
from arthashreni.ingestion.tables import MAX_FILE_BYTES
from arthashreni.ledger.assets import Asset, UnknownAsset, add_asset, resolve_asset
from arthashreni.ledger.fingerprint import with_occurrence
from arthashreni.ledger.lots import build_lots
from arthashreni.ledger.models import NewCorporateAction, NewStatementHolding, NewTxn
from arthashreni.ledger.reconciliation import OpenDifference, open_differences, reconcile_all
from arthashreni.ledger.repository import (
    account_ids,
    add_account,
    insert_corporate_action,
    insert_statement_holding,
    insert_transaction,
    load_actions,
    load_effective,
    rebuild_lots,
)
from arthashreni.ledger.types import ActionType, CorporateAction, LedgerError, TxnRow, TxnType

INDMONEY_LABEL = "INDmoney US stocks"
MAX_RATE_AGE_DAYS = 5  # a long weekend; an older rate would be a guess


class DbResolver:
    """Resolves asset references and account labels against the database, with caching."""

    def __init__(self, db: Session, dataset: Dataset) -> None:
        self._db, self._dataset = db, dataset
        self._assets: dict[str, Asset] = {}
        self._accounts = account_ids(db)

    def asset(self, ref: str) -> Asset:
        if ref not in self._assets:
            self._assets[ref] = resolve_asset(self._db, self._dataset, ref)
        return self._assets[ref]

    def account(self, label: str) -> int:
        if label not in self._accounts:
            raise ImportRowError(f"unknown account {label!r} (create it with `arthashreni account add`)")
        return self._accounts[label]

    def usd_inr(self, day: date) -> tuple[Decimal, str]:
        m, rate_type = valuation_fx_typed(self._db, day)
        if m.value is None or m.as_of is None or (day - m.as_of.date()).days > MAX_RATE_AGE_DAYS:
            raise ImportRowError(
                f"no USD/INR rate stored for {day}. Uploading fetches it: see the source on the Data "
                "Quality page, then upload again"
            )
        return m.value, rate_type


@dataclass
class PreviewResult:
    outcome: str  # PREVIEW | ALREADY_IMPORTED | NEEDS_INPUT
    message: str = ""
    batch_id: int | None = None
    counts: dict[str, int] = field(default_factory=dict)
    blocking: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class CommitResult:
    inserted: dict[str, int]
    skipped: int
    reconciliation: dict[str, int]
    open_differences: list[OpenDifference]


def file_sha256(path: Path) -> str:
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ImportRowError(f"{path.name} is larger than {MAX_FILE_BYTES // 1024 // 1024} MB")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _register_rd(db: Session, dataset: Dataset, ref: str) -> None:
    """The file names its deposit, so its account and asset are set up from it the first time."""
    try:
        resolve_asset(db, dataset, f"TICKER:{ref}")
    except UnknownAsset:
        add_asset(db, dataset, asset_class="RD", name=f"Post office recurring deposit {ref[-4:]}",
                  currency="INR", country="IN", ticker=ref)  # fmt: skip
    if ref not in account_ids(db):
        add_account(db, platform="OTHER", account_kind="BANK", label=ref, folio_or_ref_masked=f"X{ref[-4:]}")


def _indmoney_account(db: Session, chosen: str | None) -> str | None:
    """These reports come only from INDmoney, so no other account can be chosen for them by mistake. The
    account is set up the first time. None: there are several, and the investor must name one."""
    mine = [
        str(r[0])
        for r in db.execute(text("SELECT label FROM accounts WHERE platform = 'INDMONEY' ORDER BY label"))
    ]
    if not mine:
        add_account(db, platform="INDMONEY", account_kind="BROKER", label=INDMONEY_LABEL, currency="USD")
        return INDMONEY_LABEL
    if chosen in mine:
        return chosen
    return mine[0] if len(mine) == 1 else None


def _register_cas(db: Session, dataset: Dataset, data: CASData | NSDLCASData) -> None:
    """The statement names its folios, demat accounts and funds, so they are set up from it the first time.
    A demat holding is not: the statement does not say whether it is a share, an ETF or a fund."""
    known = account_ids(db)

    def account(label: str, platform: str, kind: str) -> None:
        if label not in known:
            masked = label.split("-", 1)[1]
            known[label] = add_account(
                db, platform=platform, account_kind=kind, label=label, folio_or_ref_masked=masked
            )

    if isinstance(data, NSDLCASData):
        for acc in data.accounts:
            if acc.client_id:
                account(cas.demat_label(acc.dp_id, acc.client_id), "OTHER", "DEMAT")
        return
    for folio in data.folios:
        account(
            cas.folio_label(folio.folio), "CAMS" if str(data.file_type) == "CAMS" else "KFINTECH", "MF_FOLIO"
        )
        for s in folio.schemes:
            refs = [r for r in (s.isin, s.amfi and f"AMFI:{s.amfi}") if r]
            if not refs or any(_registered(db, dataset, r) for r in refs):
                continue
            name = " ".join(s.scheme.split())
            add_asset(db, dataset, asset_class="MF", name=name, currency="INR", country="IN", isin=s.isin,
                      amfi_code=s.amfi, fund_house=folio.amc,
                      mf_plan="DIRECT" if "direct" in name.lower() else None)  # fmt: skip


def _registered(db: Session, dataset: Dataset, ref: str) -> bool:
    try:
        resolve_asset(db, dataset, ref)
    except UnknownAsset:
        return False
    return True


def _parse(
    path: Path,
    kind: str,
    resolver: DbResolver,
    account: str | None,
    as_of: date | None,
) -> ParsedFile:
    if kind == detect.TRANSACTIONS:
        return csv_template.parse_transactions(path, resolver)
    if kind == detect.CORPORATE_ACTIONS:
        return csv_template.parse_corporate_actions(path, resolver)
    if kind == detect.HOLDINGS:
        return csv_template.parse_holdings(path, resolver)
    assert account is not None
    if kind == detect.ZERODHA_TRADEBOOK:
        return console.parse_tradebook(path, resolver, account)
    if kind == detect.ZERODHA_HOLDINGS:
        assert as_of is not None
        return console.parse_holdings(path, resolver, account, as_of)
    if kind == detect.INDMONEY_TRADES:
        return indmoney.parse_trades(path, resolver, account)
    if kind == detect.INDMONEY_HOLDINGS:
        return indmoney.parse_holdings(path, resolver, account)
    if kind == detect.INDMONEY_DIVIDENDS:
        return indmoney.parse_dividends(path, resolver, account)
    if kind == detect.INDMONEY_DEPOSITS:
        return indmoney.parse_deposits(path, resolver, account)
    return indmoney.parse_statement(path, resolver, account)


def preview_file(
    db: Session,
    dataset: Dataset,
    path: Path,
    *,
    account: str | None = None,
    as_of: date | None = None,
    password: str | None = None,
) -> PreviewResult:
    sha = file_sha256(path)
    prior = db.execute(
        text("SELECT id, status FROM import_batches WHERE file_sha256 = :s AND status <> 'REJECTED'"),
        {"s": sha},
    ).first()
    if prior:
        return PreviewResult(
            "ALREADY_IMPORTED", f"same file already imported as batch {prior[0]} ({prior[1]}); nothing to do",
            batch_id=int(prior[0]),
        )  # fmt: skip

    kind = detect.detect_format(path)
    if kind is None:
        return PreviewResult("NEEDS_INPUT", f"{path.name}: unrecognised file format")
    if kind in detect.INDMONEY_REPORTS:
        account = _indmoney_account(db, account)
        if account is None:
            return PreviewResult("NEEDS_INPUT", f"{path.name}: choose which INDmoney account with --account")
    if kind in detect.NEEDS_ACCOUNT and not account:
        return PreviewResult(
            "NEEDS_INPUT", f"{path.name}: choose the account with --account (file does not name one)"
        )
    if kind == detect.ZERODHA_HOLDINGS and as_of is None:
        return PreviewResult("NEEDS_INPUT", f"{path.name}: holdings need --as-of DATE")
    if kind == detect.CAS_PDF and not password:
        return PreviewResult(
            "NEEDS_INPUT", f"{path.name}: a CAS PDF needs its password (entered per import, never stored)"
        )

    if kind == detect.PO_RD and (rd := post_office.read_rd(path)):
        _register_rd(db, dataset, rd.ref)
        parsed = post_office.parse_rd(rd, DbResolver(db, dataset), path.name)
    elif kind == detect.CAS_PDF:
        assert password is not None
        data = cas.read_cas(path, password)
        _register_cas(db, dataset, data)
        parsed = cas.parse_cas(data, DbResolver(db, dataset), path.name)
    elif kind == detect.INDMONEY_TAX:
        assert account is not None
        parsed = indmoney_gaps.parse_tax_report(db, path, DbResolver(db, dataset), account)
    else:
        if kind in detect.INDMONEY_REPORTS:
            names = indmoney.names(path, kind)
            indmoney_gaps.register(db, dataset, names)
        parsed = _parse(path, kind, DbResolver(db, dataset), account, as_of)
        if kind == detect.INDMONEY_HOLDINGS and account is not None:
            indmoney_gaps.add_splits(db, parsed, account_ids(db)[account], path.name)
        if kind == detect.INDMONEY_TRADES:
            indmoney_gaps.flag_worked_out(db, parsed)
        if kind == detect.INDMONEY_DIVIDENDS:
            indmoney_gaps.note_unbought(db, parsed)
    _fingerprint_and_flag_duplicates(db, parsed)
    _flag_content(db, parsed.source_kind, parsed.rows)
    _flag_confirmed_by_hand(db, parsed)
    blocking = list(parsed.blocking)
    blocking += _blocking_rows(parsed) + _simulate(db, parsed)

    counts: dict[str, int] = {}
    for r in parsed.rows:
        counts[r.status] = counts.get(r.status, 0) + 1
    summary = {"counts": counts, "blocking": blocking, "warnings": parsed.warnings}

    batch_id = int(
        db.execute(
            text(
                """INSERT INTO import_batches (source_kind, file_name, file_sha256, status,
                       statement_period_start, statement_period_end, summary)
                   VALUES (:k, :n, :s, 'PREVIEW', :ps, :pe, CAST(:sm AS jsonb)) RETURNING id"""
            ),
            {"k": parsed.source_kind, "n": path.name, "s": sha, "ps": parsed.period_start,
             "pe": parsed.period_end, "sm": json.dumps(summary)},
        ).scalar_one()
    )  # fmt: skip
    insert_raw = text(
        """INSERT INTO transaction_imports_raw (batch_id, row_no, item_kind, raw, candidate, fingerprint,
               parse_status, reject_reason)
           VALUES (:b, :n, :k, CAST(:raw AS jsonb), CAST(:cand AS jsonb), :fp, :st, :why)"""
    )
    raw_rows = [
            {
                "b": batch_id, "n": r.row_no, "k": r.item_kind, "raw": json.dumps(r.raw, default=str),
                "cand": r.candidate.model_dump_json() if r.candidate else None,
                "fp": r.fingerprint, "st": r.status, "why": r.reason,
            }
            for r in parsed.rows
    ]  # fmt: skip
    if raw_rows:
        db.execute(insert_raw, raw_rows)
    rows = [
        {"row_no": r.row_no, "kind": r.item_kind, "status": r.status, "reason": r.reason or ""}
        for r in parsed.rows
    ]
    return PreviewResult("PREVIEW", batch_id=batch_id, counts=counts, blocking=blocking,
                         warnings=parsed.warnings, rows=rows)  # fmt: skip


def _fingerprint_and_flag_duplicates(db: Session, parsed: ParsedFile) -> None:
    keyed = [r for r in parsed.rows if r.key is not None and r.status == "NEW"]
    fps = with_occurrence([(r.item_kind, *r.key) for r in keyed if r.key is not None])
    for r, fp in zip(keyed, fps, strict=True):
        r.fingerprint = fp
    if not fps:
        return
    known = {
        str(x[0])
        for x in db.execute(
            text(
                """SELECT fingerprint FROM transactions WHERE fingerprint = ANY(:f)
                   UNION SELECT fingerprint FROM corporate_actions WHERE fingerprint = ANY(:f)
                   UNION SELECT fingerprint FROM statement_holdings WHERE fingerprint = ANY(:f)"""
            ),
            {"f": fps},
        )
    }
    for r in keyed:
        if r.fingerprint in known:
            r.status, r.reason = "DUPLICATE", "already in the ledger"


# A statement and a hand-confirmed SIP (ADR-0035) never share a fingerprint, so they are compared by content.
SAME_CASH_INR = Decimal(1)  # a tradebook leaves out stamp duty; a CAS includes it
NEAR_DAYS = 10
NEAR_CASH = Decimal("0.01")


SIDE = {TxnType.SIP: "BUY", TxnType.BUY: "BUY", TxnType.REDEMPTION: "SELL", TxnType.SELL: "SELL"}


def _imported_elsewhere(
    db: Session, source_kind: str, txns: Sequence[NewTxn]
) -> dict[int, tuple[int, str, bool]]:
    """Position in `txns` -> (ledger row, its account, same account?) for a transaction that another kind of
    file, or a file read under another account, already brought in. Such rows never share a fingerprint, so
    they are compared by content. Each ledger row accounts for one new row."""
    if not txns:
        return {}
    known = db.execute(
        text(
            """SELECT t.id, t.asset_id, t.account_id, a.label, b.source_kind, t.effective_type, t.trade_date,
                      t.quantity, t.net_cash_inr
               FROM transactions_effective t
               JOIN import_batches b ON b.id = t.import_batch_id
               JOIN accounts a ON a.id = t.account_id
               WHERE t.trade_date = ANY(:d) ORDER BY t.id"""
        ),
        {"d": sorted({t.trade_date for t in txns})},
    ).all()
    found: dict[int, tuple[int, str, bool]] = {}
    for k in known:
        kind = TxnType(k.effective_type)
        for i, t in enumerate(txns):
            if (
                i not in found
                and (k.source_kind, k.account_id) != (source_kind, t.account_id)
                and (k.asset_id, k.trade_date, k.quantity) == (t.asset_id, t.trade_date, t.quantity)
                and SIDE.get(kind, kind) == SIDE.get(t.type, t.type)
                and abs(k.net_cash_inr - t.net_cash_inr) <= SAME_CASH_INR
            ):
                found[i] = (k.id, k.label, k.account_id == t.account_id)
                break
    return found


def _flag_imported_elsewhere(db: Session, source_kind: str, rows: Sequence[ParsedRow]) -> None:
    """In the same account it is a DUPLICATE. In another one it is AMBIGUOUS: most likely the wrong account
    was chosen, but two accounts can hold equal purchases, so the investor decides."""
    new = [(r, r.candidate) for r in rows if r.status == "NEW" and isinstance(r.candidate, NewTxn)]
    for i, (txn_id, label, same) in _imported_elsewhere(db, source_kind, [c for _, c in new]).items():
        row = new[i][0]
        if same:
            row.status, row.reason = (
                "DUPLICATE",
                f"already in the ledger from another file (transaction {txn_id})",
            )
        else:
            row.status = "AMBIGUOUS"
            row.reason = (
                f"already in the ledger under account {label} (transaction {txn_id}); if that is the right "
                "account, discard this preview"
            )


def _flag_known_holdings(db: Session, rows: Sequence[ParsedRow]) -> None:
    """A holding already read from any statement of that day. Its fingerprint leaves out the units, so a
    changed statement must not pass as a repeat: other units are AMBIGUOUS, and so are equal ones in another
    account."""
    for r in rows:
        h = r.candidate
        if r.status not in ("NEW", "DUPLICATE") or not isinstance(h, NewStatementHolding):
            continue
        known = db.execute(
            text(
                """SELECT s.account_id, s.units, a.label FROM statement_holdings s
                   JOIN accounts a ON a.id = s.account_id
                   WHERE s.asset_id = :a AND s.as_of = :d ORDER BY s.id"""
            ),
            {"a": h.asset_id, "d": h.as_of},
        ).all()
        same = [k for k in known if k.account_id == h.account_id]
        if any(k.units == h.units for k in same):
            r.status, r.reason = "DUPLICATE", f"this holding on {h.as_of} is already saved"
        elif same:
            r.status = "AMBIGUOUS"
            r.reason = f"a statement of {h.as_of} is already saved with {same[-1].units.normalize():f} units"
        elif other := next((k for k in known if k.units == h.units and h.units), None):
            r.status = "AMBIGUOUS"
            r.reason = (
                f"the same holding on {h.as_of} is already saved under account {other.label}; if that is the "
                "right account, discard this preview"
            )


def _flag_known_actions(db: Session, rows: Sequence[ParsedRow]) -> None:
    """A split, bonus or merger happens once per asset and day, whatever the file. 1:2 is the same as 2:4."""
    known = {(k.asset_id, k.action_type, k.ex_date): (k.ratio_from, k.ratio_to) for k in load_actions(db)}
    for r in rows:
        a = r.candidate
        if r.status != "NEW" or not isinstance(a, NewCorporateAction):
            continue
        key = (a.asset_id, a.action_type, a.ex_date)
        if key not in known:
            known[key] = (a.ratio_from, a.ratio_to)
            continue
        old_from, old_to = known[key]
        r.status = "DUPLICATE" if old_from * a.ratio_to == old_to * a.ratio_from else "AMBIGUOUS"
        r.reason = f"already recorded for {a.ex_date} as {old_from.normalize():f}:{old_to.normalize():f}"


TYPED_BY_HAND = ("CSV_TEMPLATE", "MANUAL")


def _flag_changed_day(db: Session, source_kind: str, rows: Sequence[ParsedRow]) -> None:
    """A row that differs from what an earlier file of the same source gave for the same stock and day, once
    that day was over when the file was read (ADR-0054). An unchanged row is a DUPLICATE already, so this one
    is a changed version of it, such as a dividend whose tax was revised: adding it would count it twice."""
    new = [(r, r.candidate) for r in rows if r.status == "NEW" and isinstance(r.candidate, NewTxn)]
    if source_kind in TYPED_BY_HAND or not new:
        return
    known = {
        (k.account_id, k.asset_id, k.effective_type, k.trade_date): k.id
        for k in db.execute(
            text(
                """SELECT t.id, t.account_id, t.asset_id, t.effective_type, t.trade_date
                   FROM transactions_effective t JOIN import_batches b ON b.id = t.import_batch_id
                   WHERE b.source_kind = :k AND t.trade_date = ANY(:d)
                     AND CAST(b.received_at AS date) > t.trade_date + 1 ORDER BY t.id"""
            ),
            {"k": source_kind, "d": sorted({c.trade_date for _, c in new})},
        )
    }
    for r, c in new:
        if txn := known.get((c.account_id, c.asset_id, c.type.value, c.trade_date)):
            r.status = "AMBIGUOUS"
            r.reason = (
                f"an earlier file already gave this {c.type.value} for {c.trade_date} with other figures "
                f"(transaction {txn}); adding it could count it twice"
            )


def _flag_content(db: Session, source_kind: str, rows: Sequence[ParsedRow]) -> None:
    """Rows that say the same as something already saved, whichever file or account brought it in."""
    _flag_imported_elsewhere(db, source_kind, rows)
    _flag_changed_day(db, source_kind, rows)
    _flag_known_holdings(db, rows)
    _flag_known_actions(db, rows)


def _flag_confirmed_by_hand(db: Session, parsed: ParsedFile) -> None:
    """The same purchase already entered by hand is a DUPLICATE; one that only resembles it is AMBIGUOUS, so
    the investor decides. Each hand entry accounts for one statement row."""
    new = [
        (r, r.candidate)
        for r in parsed.rows
        if r.status == "NEW"
        and isinstance(r.candidate, NewTxn)
        and r.candidate.type in (TxnType.SIP, TxnType.BUY)
    ]
    if not new:
        return
    by_hand = db.execute(
        text(
            """SELECT id, asset_id, account_id, trade_date, quantity, net_cash_inr FROM transactions_effective
               WHERE verification_status = 'MANUAL_CONFIRMED' AND effective_type IN ('SIP', 'BUY')
               ORDER BY id"""
        )
    ).all()
    left = []
    for h in by_hand:
        for r, c in new:
            if (
                r.status == "NEW"
                and (c.asset_id, c.account_id, c.trade_date, c.quantity) == (h[1], h[2], h[3], h[4])
                and abs(c.net_cash_inr - h[5]) <= SAME_CASH_INR
            ):
                r.status, r.reason = "DUPLICATE", f"already confirmed by hand (transaction {h[0]})"
                break
        else:
            left.append(h)
    for h in left:
        for r, c in new:
            if (
                r.status == "NEW"
                and c.asset_id == h[1]
                and abs((c.trade_date - h[3]).days) <= NEAR_DAYS
                and abs(c.net_cash_inr - h[5]) <= abs(h[5]) * NEAR_CASH
            ):
                r.status = "AMBIGUOUS"
                r.reason = (
                    f"looks like transaction {h[0]}, confirmed by hand for {h[3]} with {h[4].normalize():f} "
                    f"units; if it is the same purchase, void {h[0]}, reject this batch and import again"
                )
                break


def _blocking_rows(parsed: ParsedFile) -> list[str]:
    return [
        f"row {r.row_no}: {r.reason}"
        for r in parsed.rows
        if r.status == "REJECTED" and (r.reason or "").startswith("UNITS_MISMATCH")
    ]


def _simulate(db: Session, parsed: ParsedFile) -> list[str]:
    """Would the new rows make the ledger impossible (e.g. a sale larger than the holding)?"""
    new = [r for r in parsed.rows if r.status == "NEW"]
    new_txns = [r for r in new if isinstance(r.candidate, NewTxn)]
    new_actions = [r for r in new if isinstance(r.candidate, NewCorporateAction)]
    if not new_txns and not new_actions:
        return []
    existing = load_effective(db)
    start = max((t.id for t in existing), default=0)
    txns = list(existing)
    for n, r in enumerate(new_txns, start=1):
        c = r.candidate
        assert isinstance(c, NewTxn)
        txns.append(
            TxnRow(start + n, c.asset_id, c.account_id, c.type, c.trade_date, c.quantity, c.price, c.currency,
                   c.fx_rate, c.fx_rate_type, c.fees, c.taxes, c.stamp_duty, c.net_cash_inr, c.net_cash_orig)
        )  # fmt: skip
    actions = list(load_actions(db))
    base = max((a.id for a in actions), default=0)
    for n, r in enumerate(new_actions, start=1):
        c = r.candidate
        assert isinstance(c, NewCorporateAction)
        actions.append(CorporateAction(base + n, c.asset_id, ActionType(c.action_type), c.ex_date,
                                       c.ratio_from, c.ratio_to, c.successor_asset_id))  # fmt: skip
    try:
        build_lots(txns, actions)
    except LedgerError as exc:
        return [f"ledger check: {exc}"]
    return []


def commit_batch(db: Session, batch_id: int, *, accept_skipped: bool = False) -> CommitResult:
    batch = db.execute(
        text("SELECT status, summary, source_kind FROM import_batches WHERE id = :id FOR UPDATE"),
        {"id": batch_id},
    ).first()
    if batch is None:
        raise LedgerError(f"batch {batch_id} does not exist")
    if batch[0] != "PREVIEW":
        raise LedgerError(f"batch {batch_id} is {batch[0]}, not PREVIEW")
    blocking = batch[1].get("blocking", [])
    if blocking:
        raise LedgerError("batch has blocking problems: " + "; ".join(blocking))
    # the preview compared the file with the hand entries of its time; a later one could be counted twice
    if db.execute(
        text(
            """SELECT 1 FROM transactions t JOIN import_batches b ON b.id = :id
               WHERE t.verification_status = 'MANUAL_CONFIRMED' AND t.recorded_at > b.received_at LIMIT 1"""
        ),
        {"id": batch_id},
    ).first():
        raise LedgerError(
            f"a SIP was confirmed by hand after this preview: reject batch {batch_id} and import it again"
        )

    rows = db.execute(
        text(
            """SELECT id, item_kind, candidate, fingerprint, parse_status FROM transaction_imports_raw
               WHERE batch_id = :b ORDER BY row_no"""
        ),
        {"b": batch_id},
    ).all()
    skipped = [r for r in rows if r[4] in ("REJECTED", "AMBIGUOUS")]
    if skipped and not accept_skipped:
        raise LedgerError(
            f"{len(skipped)} rows are rejected or ambiguous and would be left out; fix the source, "
            "or commit with --accept-skipped to leave them out on purpose"
        )

    # another preview with the same rows may have been added since this one was made
    models: dict[str, type[BaseModel]] = {
        TRANSACTION: NewTxn, CORPORATE_ACTION: NewCorporateAction, STATEMENT_HOLDING: NewStatementHolding,
    }  # fmt: skip
    again = [
        ParsedRow(0, r[1], {}, candidate=models[r[1]].model_validate(r[2])) for r in rows if r[4] == "NEW"
    ]
    _flag_content(db, batch[2], again)
    if known := sum(r.status != "NEW" for r in again):
        raise LedgerError(
            f"{known} rows were added from another file after this preview: "
            f"reject batch {batch_id} and import it again"
        )

    inserted = {TRANSACTION: 0, CORPORATE_ACTION: 0, STATEMENT_HOLDING: 0}
    for raw_id, kind, candidate, fp, status in rows:
        if status != "NEW":
            continue
        if kind == TRANSACTION:
            new_id = insert_transaction(
                db, NewTxn.model_validate(candidate), fp=fp, import_batch_id=batch_id, raw_record_id=raw_id
            )
        elif kind == CORPORATE_ACTION:
            new_id = insert_corporate_action(
                db, NewCorporateAction.model_validate(candidate), fp=fp, import_batch_id=batch_id
            )
        else:
            holding = NewStatementHolding.model_validate(candidate)
            new_id = insert_statement_holding(db, holding, fp=fp, import_batch_id=batch_id)
            if holding.price is not None:
                store_statement_price(db, holding.asset_id, holding.as_of, holding.price, batch_id)
        inserted[kind] += 1 if new_id is not None else 0

    rebuild_lots(db)  # raises on an impossible ledger; the caller's transaction rolls back
    recon = reconcile_all(db)
    outcome = {"inserted": inserted, "skipped": len(skipped), "reconciliation": recon}
    db.execute(
        text(
            """UPDATE import_batches SET status = 'COMMITTED', approved_at = now(),
                   summary = summary || CAST(:s AS jsonb) WHERE id = :id"""
        ),
        {"id": batch_id, "s": json.dumps({"committed": outcome})},
    )
    return CommitResult(inserted, len(skipped), recon, open_differences(db))


def reject_batch(db: Session, batch_id: int) -> None:
    done = db.execute(
        text("UPDATE import_batches SET status = 'REJECTED' WHERE id = :id AND status = 'PREVIEW'"),
        {"id": batch_id},
    )
    if done.rowcount != 1:  # type: ignore[attr-defined]
        raise LedgerError(f"batch {batch_id} is not a PREVIEW batch")


def batch_rows(db: Session, batch_id: int) -> list[dict[str, Any]]:
    return [
        {"row_no": r[0], "kind": r[1], "status": r[2], "reason": r[3] or ""}
        for r in db.execute(
            text(
                """SELECT row_no, item_kind, parse_status, reject_reason FROM transaction_imports_raw
                   WHERE batch_id = :b ORDER BY row_no"""
            ),
            {"b": batch_id},
        )
    ]
