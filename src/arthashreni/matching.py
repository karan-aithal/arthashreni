"""Payments for investments against the ledger (ADR-0048): money that left a bank and never became units, and
units that no bank statement paid for. Worked out each time from both sides; nothing is stored or changed."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from arthashreni.dq.measured import Measured, QualityStatus, day_stamp
from arthashreni.ledger.repository import load_effective
from arthashreni.ledger.types import TxnRow, TxnType
from arthashreni.policy.sip import BUY_TOLERANCE, WINDOW_DAYS
from arthashreni.spending import ZERO, Paid, Stored

PLATFORM_OF = {"ZERODHA_COIN": "ZERODHA", "ZERODHA_KITE": "ZERODHA", "INDMONEY": "INDMONEY"}
# Money sent to these goes to a balance first, so one of their purchases need not have a payment of its own.
WALLETS = ("ZERODHA_KITE", "INDMONEY")


@dataclass(frozen=True)
class Purchase:
    id: int
    day: date
    platform: str  # of the ledger account, such as ZERODHA_COIN
    asset: str
    amount: Decimal


@dataclass(frozen=True)
class Line:
    state: str  # IN_LEDGER, WAITING, NOT_IN_LEDGER, or NO_PAYMENT for a purchase without a payment
    day: date  # of the payment, or of the purchase when there is no payment
    account: str | None  # the bank account that paid
    platform: str | None
    amount: Measured[Decimal]
    asset: str | None = None
    bought_on: date | None = None


@dataclass(frozen=True)
class Matching:
    lines: tuple[Line, ...]  # what needs a look first, then newest first
    problems: int
    unread: tuple[date, ...]  # months saved before single payments were kept
    unchecked: int  # purchases of the platforms whose days the saved statements do not cover


def _complete(s: Stored) -> bool:
    """Are the single payments of this month known? Not for months saved before ADR-0048."""
    return sum((p.amount for p in s.data.investments), ZERO) == s.data.totals.get("investment", ZERO)


def _amount(value: Decimal, day: date, source: str) -> Measured[Decimal]:
    return Measured(value, QualityStatus.OK, day_stamp(day), (source,))


def match(stored: Sequence[Stored], purchases: Sequence[Purchase], today: date) -> Matching:
    """Each payment settles at most one purchase of its platform, made up to WINDOW_DAYS later for about the
    same amount. The closest pairs match first.
    ponytail: one payment for several purchases stays unmatched; add sums when a statement shows one."""
    paid: list[tuple[Stored, Paid]] = [(s, p) for s in stored for p in s.data.investments]
    pairs = sorted(
        (p.platform is None, (b.day - p.day).days, abs(b.amount - p.amount), n, k)
        for n, (_, p) in enumerate(paid)
        for k, b in enumerate(purchases)
        if p.platform in (None, PLATFORM_OF[b.platform])
        and 0 <= (b.day - p.day).days <= WINDOW_DAYS
        and abs(b.amount - p.amount) <= p.amount * BUY_TOLERANCE
    )
    settled: dict[int, int] = {}
    used: set[int] = set()
    for *_, n, k in pairs:
        if n not in settled and k not in used:
            settled[n] = k
            used.add(k)

    lines = []
    for n, (s, p) in enumerate(paid):
        amount = _amount(p.amount, p.day, f"statement_month:{s.id}")
        if n in settled:
            b = purchases[settled[n]]
            lines.append(Line("IN_LEDGER", p.day, s.account, p.platform, amount, b.asset, b.day))
        else:
            state = "WAITING" if (today - p.day).days <= WINDOW_DAYS else "NOT_IN_LEDGER"
            lines.append(Line(state, p.day, s.account, p.platform, amount))

    unchecked = 0
    for k, b in enumerate(purchases):
        if k in used or b.platform in WALLETS:
            continue
        if _covered(stored, b):
            lines.append(
                Line("NO_PAYMENT", b.day, None, PLATFORM_OF[b.platform],
                     _amount(b.amount, b.day, f"transaction:{b.id}"), b.asset, b.day)
            )  # fmt: skip
        else:
            unchecked += 1
    wrong = ("NOT_IN_LEDGER", "NO_PAYMENT")
    lines.sort(key=lambda x: (x.state not in wrong, x.state != "WAITING", -x.day.toordinal()))
    unread = sorted({s.data.month for s in stored if not _complete(s)})
    return Matching(tuple(lines), sum(x.state in wrong for x in lines), tuple(unread), unchecked)


def _covered(stored: Sequence[Stored], b: Purchase) -> bool:
    """Would a payment for this purchase be in the saved months? Every account that has ever paid the platform
    must have a whole month, with its single payments, for each day the payment may have been made."""
    payers = {s.account for s in stored for p in s.data.investments if p.platform == PLATFORM_OF[b.platform]}
    months = {d.replace(day=1) for d in (b.day, b.day - timedelta(days=WINDOW_DAYS))}
    known = {(s.account, s.data.month) for s in stored if s.data.whole and _complete(s)}
    return bool(payers) and all((a, m) in known for a in payers for m in months)


def purchases(
    txns: Sequence[TxnRow], platforms: Mapping[int, str], assets: Mapping[int, str]
) -> list[Purchase]:
    """Purchases, and money sent to a platform's balance, in accounts of the known platforms."""
    return [
        Purchase(
            t.id,
            t.trade_date,
            platforms[t.account_id],
            assets.get(t.asset_id or 0, "Platform balance"),
            abs(t.net_cash_inr),
        )
        for t in txns
        if t.effective_type in (TxnType.BUY, TxnType.SIP, TxnType.DEPOSIT)
        and platforms[t.account_id] in PLATFORM_OF
    ]


def load(db: Session, stored: Sequence[Stored], today: date) -> Matching:
    platforms = {int(r.id): str(r.platform) for r in db.execute(text("SELECT id, platform FROM accounts"))}
    assets = {int(r.id): str(r.name) for r in db.execute(text("SELECT id, name FROM ref.assets"))}
    return match(stored, purchases(load_effective(db), platforms, assets), today)
