"""Spend tracking (ADR-0037): where the money of a bank statement went, per month and category.

The statement reader (ADR-0034) proves every row against the running balance. Only monthly totals and the
payee labels the investor sets are stored; the rows are not."""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from functools import partial

from sqlalchemy import text
from sqlalchemy.orm import Session

from arthashreni.dq.measured import Measured, QualityStatus, day_stamp, m_sum, missing, with_status
from arthashreni.ingestion.bank import Row, Statement, payee

ZERO = Decimal("0.00")
UNPLACED = "uncategorised"

# Whole words, matched without case; the first category with a match wins. A payee label wins over these.
WORDS: dict[str, tuple[str, ...]] = {
    "investment": (
        "sip",
        "zerodha",
        "mutual fund",
        "indmoney",
        "groww",
        "ppf",
        "nps",
        "indian clearing corp",
        "iccl",
    ),
    "emi": ("emi", "loan"),
    "card_payment": ("credit card", "cred"),
    "insurance": ("insurance", "lic"),
    "rent": ("rent",),
    "utilities": ("electricity", "water", "gas", "broadband", "airtel", "jio", "recharge", "bescom"),
    "groceries": ("grocery", "groceries", "supermarket", "blinkit", "zepto", "bigbasket", "dmart"),
    "food": ("swiggy", "zomato", "restaurant", "cafe", "dominos"),
    "transport": ("uber", "ola", "rapido", "irctc", "metro", "fuel", "petrol", "petroleum", "fastag"),
    "health": ("hospital", "clinic", "pharmacy", "medical", "medicals", "pharmeasy"),
    "education": ("school", "college", "tuition", "udemy"),
    "entertainment": ("netflix", "spotify", "hotstar", "bookmyshow", "pvr"),
    "shopping": ("amazon", "flipkart", "myntra", "ajio", "meesho"),
    "cash": ("atm", "atw", "nwd", "cash withdrawal"),
    "bank_charges": ("charges", "chrg"),
}
NOT_SPENT = ("investment", "own_transfer")  # money that left the account but is still the investor's
CATEGORIES = (*WORDS, "own_transfer", "other", UNPLACED)
_PATTERNS = {
    c: re.compile(r"\b(?:" + "|".join(map(re.escape, words)) + r")\b", re.IGNORECASE)
    for c, words in WORDS.items()
}


class SpendError(ValueError):
    pass


@dataclass(frozen=True)
class Month:
    month: date  # its first day
    first_day: date
    last_day: date
    rows: int
    whole: bool  # False: the statement may not cover the full month
    money_in: Decimal
    totals: dict[str, Decimal]  # money out per category, only categories that have any

    @property
    def money_out(self) -> Decimal:
        return sum(self.totals.values(), ZERO)


@dataclass(frozen=True)
class Payee:
    name: str
    category: str  # "mixed" when its payments fall in several
    payments: int
    total: Decimal


def categorise(row: Row, labels: Mapping[str, str]) -> str:
    """The category of a payment: the investor's label, then a word rule, else uncategorised."""
    if label := labels.get(payee(row.description)):
        return label
    return next((c for c, p in _PATTERNS.items() if p.search(row.description)), UNPLACED)


def _month_end(day: date) -> date:
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def monthly(statement: Statement, labels: Mapping[str, str]) -> list[Month]:
    """Oldest first. Months between the first and the last are whole. The two edges count as whole when rows
    reach within three days of the month's edge.
    ponytail: a quiet week at the edge marks a whole month as partial; the printed period would tell."""
    groups: dict[date, list[Row]] = {}
    for row in statement.rows:
        groups.setdefault(row.day.replace(day=1), []).append(row)
    months = []
    for start, rows in sorted(groups.items()):
        first, last = min(r.day for r in rows), max(r.day for r in rows)
        whole = True
        if start == min(groups):  # a note means the first row was not counted
            whole = first.day <= 3 and not statement.notes
        if start == max(groups):
            whole = whole and (_month_end(start) - last).days < 3
        totals: dict[str, Decimal] = {}
        for r in rows:
            if r.amount < 0:
                c = categorise(r, labels)
                totals[c] = totals.get(c, ZERO) - r.amount
        money_in = sum((r.amount for r in rows if r.amount > 0), ZERO)
        months.append(Month(start, first, last, len(rows), whole, money_in, totals))
    return months


def payees(statement: Statement, labels: Mapping[str, str]) -> list[Payee]:
    """Who was paid, largest total first. A narration without a name cannot be labelled, so it is left out."""
    groups: dict[str, list[Row]] = {}
    for r in statement.rows:
        if r.amount < 0 and (name := payee(r.description)):
            groups.setdefault(name, []).append(r)
    out = []
    for name, rows in groups.items():
        found = {categorise(r, labels) for r in rows}
        category = found.pop() if len(found) == 1 else "mixed"
        out.append(Payee(name, category, len(rows), sum((-r.amount for r in rows), ZERO)))
    return sorted(out, key=lambda p: (-p.total, p.name))


# ---- storage ---------------------------------------------------------------------------------------------


def load_labels(db: Session) -> dict[str, str]:
    rows = db.execute(
        text("SELECT DISTINCT ON (payee) payee, category FROM spend_payees ORDER BY payee, id DESC")
    )
    return {r.payee: r.category for r in rows}


def save_labels(db: Session, labels: Mapping[str, str]) -> None:
    for name, category in labels.items():
        if category not in CATEGORIES:
            raise SpendError(f"unknown category {category!r}")
        if not 1 <= len(name) <= 200:
            raise SpendError("a payee name must have 1 to 200 characters")
        db.execute(
            text("INSERT INTO spend_payees (payee, category) VALUES (:p, :c)"), {"p": name, "c": category}
        )


@dataclass(frozen=True)
class Stored:
    id: int
    account: str
    data: Month


def load_months(db: Session) -> list[Stored]:
    """The newest version of every account's month."""
    rows = db.execute(
        text(
            """SELECT DISTINCT ON (m.account, m.month) m.*,
                 ARRAY(SELECT category FROM spend_totals WHERE month_id = m.id ORDER BY category) names,
                 ARRAY(SELECT amount_inr FROM spend_totals WHERE month_id = m.id ORDER BY category) amounts
               FROM spend_months m ORDER BY m.account, m.month, m.id DESC"""
        )
    ).all()
    return [
        Stored(
            r.id,
            r.account,
            Month(
                r.month,
                r.first_day,
                r.last_day,
                r.row_count,
                r.whole,
                r.money_in_inr,
                dict(zip(r.names, r.amounts, strict=True)),
            ),
        )
        for r in rows
    ]


def refusal(stored: Sequence[Stored], account: str, new: Month) -> str | None:
    """Why saving `new` would lose or double-count money, or None when it is safe."""
    for s in stored:
        old = s.data
        if old.month != new.month:
            continue
        if s.account == account:
            if new.first_day > old.first_day or new.last_day < old.last_day or new.rows < old.rows:
                return f"the saved month covers more ({old.first_day} to {old.last_day}, {old.rows} rows)"
        elif (old.first_day, old.last_day, old.rows, old.money_in, old.money_out) == (
            new.first_day,
            new.last_day,
            new.rows,
            new.money_in,
            new.money_out,
        ):
            return f"the same month is already saved for account {s.account}"
    return None


def save_months(db: Session, account: str, months: Sequence[Month]) -> tuple[list[date], list[date]]:
    """(saved, skipped) months. A month replaces its earlier version only when it covers at least as much."""
    if not 1 <= len(account) <= 60:
        raise SpendError("give the bank account a name of 1 to 60 characters")
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext('spend_months'))")
    )  # one check-then-insert at a time
    stored = load_months(db)
    saved, skipped = [], []
    for m in months:
        if refusal(stored, account, m):
            skipped.append(m.month)
            continue
        month_id = db.execute(
            text(
                "INSERT INTO spend_months (account, month, first_day, last_day, row_count, whole, "
                "money_in_inr, money_out_inr) VALUES (:a, :m, :f, :l, :n, :w, :i, :o) RETURNING id"
            ),
            {
                "a": account,
                "m": m.month,
                "f": m.first_day,
                "l": m.last_day,
                "n": m.rows,
                "w": m.whole,
                "i": m.money_in,
                "o": m.money_out,
            },
        ).scalar_one()
        for category, amount in m.totals.items():
            db.execute(
                text("INSERT INTO spend_totals (month_id, category, amount_inr) VALUES (:i, :c, :a)"),
                {"i": month_id, "c": category, "a": amount},
            )
        saved.append(m.month)
    return saved, skipped


# ---- figures ---------------------------------------------------------------------------------------------

PARTIAL = "the statement may not cover the whole month"


def figure(value: Decimal, m: Month, source: str) -> Measured[Decimal]:
    status = QualityStatus.OK if m.whole else QualityStatus.ESTIMATED
    return Measured(value, status, day_stamp(m.last_day), (source,), () if m.whole else (PARTIAL,))


def spent(m: Month) -> Decimal:
    return sum((v for c, v in m.totals.items() if c not in NOT_SPENT), ZERO)


def not_spent(m: Month) -> Decimal:
    return m.money_out - spent(m)


def _category_total(category: str, m: Month) -> Decimal:
    return m.totals.get(category, ZERO)


def _total(
    parts: Sequence[Stored], without: Sequence[str], of: Callable[[Month], Decimal]
) -> Measured[Decimal]:
    m = m_sum(figure(of(s.data), s.data, f"statement_month:{s.id}") for s in parts)
    if without:
        m = with_status(m, QualityStatus.ESTIMATED, f"no statement for {', '.join(without)}")
    return m


@dataclass(frozen=True)
class MonthFigures:
    month: date
    accounts: tuple[str, ...]
    without: tuple[str, ...]  # accounts seen before this month that have no statement for it
    money_in: Measured[Decimal]
    spent: Measured[Decimal]
    not_spent: Measured[Decimal]
    categories: dict[str, Measured[Decimal]]


@dataclass(frozen=True)
class Overview:
    categories: tuple[str, ...]  # those with money in any shown month, largest total first
    months: tuple[MonthFigures, ...]  # newest first
    average_spent: Measured[Decimal]
    average_months: int


def overview(stored: Sequence[Stored], limit: int = 12) -> Overview:
    """All accounts together. A month lacking an account's statement is `estimated`: its total is too low."""
    since: dict[str, date] = {}
    for s in stored:
        since[s.account] = min(since.get(s.account, s.data.month), s.data.month)
    shown = sorted({s.data.month for s in stored}, reverse=True)[:limit]
    used: dict[str, Decimal] = {}
    for s in stored:
        if s.data.month in shown:
            for c, v in s.data.totals.items():
                used[c] = used.get(c, ZERO) + v
    categories = tuple(sorted(used, key=lambda c: (-used[c], c)))
    months = []
    for month in shown:
        parts = [s for s in stored if s.data.month == month]
        have = {s.account for s in parts}
        without = tuple(sorted(a for a, first in since.items() if first <= month and a not in have))

        months.append(
            MonthFigures(
                month,
                tuple(sorted(have)),
                without,
                _total(parts, without, lambda m: m.money_in),
                _total(parts, without, spent),
                _total(parts, without, not_spent),
                {c: _total(parts, without, partial(_category_total, c)) for c in categories},
            )
        )
    whole = [m.spent for m in months if m.spent.status is QualityStatus.OK]
    average: Measured[Decimal] = missing(
        months[0].spent.as_of if months else None, "no month with complete statements yet"
    )
    if whole:
        t = m_sum(whole)
        assert t.value is not None
        average = Measured((t.value / len(whole)).quantize(ZERO), t.status, t.as_of, t.source_ids, t.notes)
    return Overview(categories, tuple(months), average, len(whole))
