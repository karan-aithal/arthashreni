"""Expected SIP instalments (ADR-0035): worked out from the mandates and the ledger, never stored.

An expected instalment holds no units and no NAV: those are only known from the platform's confirmation or a
statement (C6). It is RECORDED once a purchase in the ledger matches it, otherwise it waits for the investor.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from arthashreni.ledger.types import TxnRow, TxnType
from arthashreni.policy.envelope import Mandate, active_in, month_end

# The NAV date may move forward over holidays and until the money is realised, never backward.
WINDOW_DAYS = 10
# A tradebook lists a SIP as a plain BUY, so only a purchase of about the mandate's amount counts (1% covers
# stamp duty). A row marked SIP counts whatever its amount.
BUY_TOLERANCE = Decimal("0.01")
UNITS_TOLERANCE = Decimal("0.0005")  # half of the third decimal of units, the same rule as CAS imports (C6)
PAISA = Decimal("0.01")


@dataclass(frozen=True)
class Instalment:
    mandate: Mandate
    due: date
    transaction_id: int | None = None

    def covers(self, day: date) -> bool:
        return self.due <= day <= self.due + timedelta(days=WINDOW_DAYS)

    def state(self, today: date) -> str:
        if self.transaction_id is not None:
            return "RECORDED"
        return "UPCOMING" if self.due > today else "WAITING"


def due_date(m: Mandate, period: date) -> date | None:
    """The instalment's nominal day in the month (day 31 means the last day), or None if none is due."""
    last = month_end(period)
    due = last.replace(day=min(m.day_of_month, last.day))
    ended = m.end_date is not None and due > m.end_date
    return due if active_in(m, period) and due >= m.start_date and not ended else None


def instalments(
    mandates: Iterable[Mandate], txns: Iterable[TxnRow], periods: Iterable[date]
) -> list[Instalment]:
    """Every instalment due in `periods` (first days of months), each matched to at most one purchase."""
    months = list(periods)
    out = [Instalment(m, due) for m in mandates for p in months if (due := due_date(m, p)) is not None]
    out.sort(key=lambda i: (i.due, i.mandate.id))
    pairs: list[tuple[Decimal, int, int, int]] = []
    for t in txns:
        if t.type not in (TxnType.SIP, TxnType.BUY):
            continue
        for n, i in enumerate(out):
            m = i.mandate
            if (t.asset_id, t.account_id) != (m.asset_id, m.account_id) or not i.covers(t.trade_date):
                continue
            gap = abs(-t.net_cash_inr - m.amount_inr)
            if t.type is TxnType.SIP or gap <= m.amount_inr * BUY_TOLERANCE:
                pairs.append((gap, (t.trade_date - i.due).days, n, t.id))
    used: set[int] = set()
    for _, _, n, txn_id in sorted(pairs):  # best match first; one purchase settles one instalment
        if out[n].transaction_id is None and txn_id not in used:
            used.add(txn_id)
            out[n] = Instalment(out[n].mandate, out[n].due, txn_id)
    return out


def units_problem(units: Decimal, nav: Decimal, amount: Decimal, stamp_duty: Decimal) -> str | None:
    """Units x NAV must equal the amount less stamp duty (C6). Returns what is wrong, or None."""
    if units <= 0 or nav <= 0 or amount <= 0 or stamp_duty < 0:
        return "units, NAV and amount must be positive and stamp duty not negative"
    value, net = units * nav, amount - stamp_duty
    if abs(value - net) > nav * UNITS_TOLERANCE + PAISA:
        return (
            f"units {units} x NAV {nav} = {value:.2f}, but amount less stamp duty is {net:.2f}; "
            "check the figures against the platform's confirmation"
        )
    return None
