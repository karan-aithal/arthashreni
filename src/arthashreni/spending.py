"""Spend tracking (ADR-0037, cards ADR-0043): where the money of a statement went, per month and category.

The statement reader (ADR-0034) proves every row against the running balance. Only monthly totals and the
payee labels the investor sets are stored; the rows are not."""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from functools import partial

from sqlalchemy import text
from sqlalchemy.orm import Session

from arthashreni.dq.measured import Measured, QualityStatus, day_stamp, m_sum, missing, with_status
from arthashreni.ingestion.bank import Row, Statement, payee
from arthashreni.ingestion.card import PAYMENT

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
    "card_payment": ("credit card", "cred", "cheq"),
    "insurance": ("insurance", "lic"),
    "rent": ("rent",),
    "utilities": ("electricity", "water", "gas", "broadband", "airtel", "jio", "recharge", "bescom"),
    "groceries": ("grocery", "groceries", "supermarket", "blinkit", "zepto", "bigbasket", "dmart"),
    "food": ("swiggy", "credpayswiggy", "zomato", "restaurant", "cafe", "dominos", "bakery"),
    "transport": (
        "uber",
        "ola",
        "rapido",
        "irctc",
        "metro",
        "fuel",
        "petrol",
        "petroleum",
        "filling station",
        "fastag",
    ),
    "health": ("hospital", "clinic", "pharmacy", "medical", "medicals", "pharmeasy"),
    "education": ("school", "college", "tuition", "udemy"),
    "entertainment": ("netflix", "spotify", "hotstar", "bookmyshow", "pvr"),
    "shopping": ("amazon", "flipkart", "myntra", "ajio", "meesho"),
    "cash": ("atm", "atw", "nwd", "cash withdrawal"),
    "bank_charges": ("charges", "chrg"),
}
NOT_SPENT = ("investment", "own_transfer")  # money that left the account but is still the investor's
CARD = "SBI Card"  # the card whose months were saved before accounts had a kind (ADR-0043)
RECEIVED = "card_payment_received"  # on a card: bills paid to it, which a bank statement shows as money out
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
        return sum((v for c, v in self.totals.items() if c != RECEIVED), ZERO)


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


def _totals(rows: Sequence[Row], labels: Mapping[str, str]) -> dict[str, Decimal]:
    totals: dict[str, Decimal] = {}
    for r in rows:
        if r.amount < 0:
            c = categorise(r, labels)
            totals[c] = totals.get(c, ZERO) - r.amount
    return totals


def _card_months(rows: Sequence[Row], period: tuple[date, date], labels: Mapping[str, str]) -> list[Month]:
    """A card's period runs over two months, so each month is saved in parts, one per statement. A part covers
    the printed days; a purchase posted late, from before the period, belongs to the part it is billed in."""
    months, (start, end) = [], period
    while start <= end:
        last = min(_month_end(start), end)
        first_part, last_part = start == period[0], last == end
        mine = [r for r in rows if (first_part or r.day >= start) and (last_part or r.day <= last)]
        paid = [r for r in mine if r.amount > 0 and r.description.startswith(PAYMENT)]
        totals = _totals(mine, labels)
        if paid:
            totals[RECEIVED] = sum((r.amount for r in paid), ZERO)
        refunds = sum((r.amount for r in mine if r.amount > 0 and r not in paid), ZERO)
        whole = start.day == 1 and last == _month_end(start)
        if mine:
            months.append(Month(start.replace(day=1), start, last, len(mine), whole, refunds, totals))
        start = last + timedelta(days=1)
    return months


def monthly(statement: Statement, labels: Mapping[str, str]) -> list[Month]:
    """Oldest first. Months between the first and the last are whole. The two edges count as whole when rows
    reach within three days of the month's edge.
    ponytail: a quiet week at the edge marks a whole month as partial; the printed period would tell."""
    if statement.card_period:
        return _card_months(statement.rows, statement.card_period, labels)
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
        totals = _totals(rows, labels)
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
class Account:
    key: str  # what its months are saved under; never changes
    name: str
    card: bool


def load_accounts(db: Session) -> list[Account]:
    """Banks and cards by name, with those that only have saved months."""
    rows = db.execute(
        text("SELECT DISTINCT ON (key) key, name, kind FROM spend_accounts ORDER BY key, id DESC")
    ).all()
    known = {r.key: Account(r.key, r.name, r.kind == "CARD") for r in rows}
    for r in db.execute(text("SELECT DISTINCT account FROM spend_months")):
        known.setdefault(r.account, Account(r.account, r.account, r.account == CARD))
    return sorted(known.values(), key=lambda a: a.name.lower())


def save_account(db: Session, name: str, card: bool, key: str | None = None) -> str:
    """Add a bank or card, or give the one with `key` a new name. Returns its key."""
    name = " ".join(name.split())
    if not 1 <= len(name) <= 60:
        raise SpendError("give the account a name of 1 to 60 characters")
    accounts = {a.key: a for a in load_accounts(db)}
    if any(a.name.lower() == name.lower() and a.key != key for a in accounts.values()):
        raise SpendError(f"{name} is already in the list")
    if key is None:
        n, key = 1, name
        while key in accounts:  # the key of an account that has another name now
            n += 1
            key = f"{name[:55]} #{n}"
    elif key not in accounts:
        raise SpendError("no such account")
    else:
        card = accounts[key].card
    db.execute(
        text("INSERT INTO spend_accounts (key, name, kind) VALUES (:k, :n, :t)"),
        {"k": key, "n": name, "t": "CARD" if card else "BANK"},
    )
    return key


@dataclass(frozen=True)
class Stored:
    id: int
    account: str
    data: Month


def load_parts(db: Session) -> list[Stored]:
    """The newest version of every account's month; a card's month is in parts that share no day."""
    rows = db.execute(
        text(
            """SELECT m.*,
                 ARRAY(SELECT category FROM spend_totals WHERE month_id = m.id ORDER BY category) names,
                 ARRAY(SELECT amount_inr FROM spend_totals WHERE month_id = m.id ORDER BY category) amounts
               FROM spend_months m ORDER BY m.account, m.month, m.id DESC"""
        )
    ).all()
    versions = [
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
    kept: list[Stored] = []
    for new in versions:  # newest first within an account's month
        if not any(_same_month(new, k) and _overlap(new.data, k.data) for k in kept):
            kept.append(new)
    return kept


def _same_month(a: Stored, b: Stored) -> bool:
    return (a.account, a.data.month) == (b.account, b.data.month)


def _overlap(a: Month, b: Month) -> bool:
    return a.first_day <= b.last_day and b.first_day <= a.last_day


def load_months(db: Session) -> list[Stored]:
    return join_parts(load_parts(db))


def join_parts(parts: Sequence[Stored]) -> list[Stored]:
    """A card's parts of a month, side by side in `parts`, put together: whole when no day is missing."""
    out: list[Stored] = []
    for s in parts:
        if not (out and _same_month(out[-1], s)):
            out.append(s)
            continue
        a, b = out[-1].data, s.data
        totals = {c: a.totals.get(c, ZERO) + b.totals.get(c, ZERO) for c in (*a.totals, *b.totals)}
        first, last = min(a.first_day, b.first_day), max(a.last_day, b.last_day)
        joined = min(a.last_day, b.last_day) + timedelta(days=1) == max(a.first_day, b.first_day)
        whole = joined and first.day == 1 and last == _month_end(first)
        out[-1] = replace(
            out[-1], data=Month(a.month, first, last, a.rows + b.rows, whole, a.money_in + b.money_in, totals)
        )
    return out


def refusal(stored: Sequence[Stored], account: str, new: Month, card: bool = False) -> str | None:
    """Why saving `new` would lose or double-count money, or None when it is safe."""
    for s in stored:
        old = s.data
        if old.month != new.month:
            continue
        if s.account == account:
            if old == new:
                return "already saved, and nothing has changed"
            if card:  # either the other part of the month, or the very same statement again
                same = (old.first_day, old.last_day, old.rows, old.money_in, old.money_out) == (
                    new.first_day, new.last_day, new.rows, new.money_in, new.money_out,
                )  # fmt: skip
                if _overlap(old, new) and not same:
                    return f"another statement of this card is saved for {old.first_day} to {old.last_day}"
                continue
            if new.first_day > old.first_day or new.last_day < old.last_day or new.rows < old.rows:
                return f"the saved month covers more ({old.first_day} to {old.last_day}, {old.rows} rows)"
            if new.money_in < old.money_in or new.money_out < old.money_out:  # more rows never add up to less
                return "the saved month has more money in or out: is this the right account?"
        elif (old.first_day, old.last_day, old.rows, old.money_in, old.money_out) == (
            new.first_day,
            new.last_day,
            new.rows,
            new.money_in,
            new.money_out,
        ):
            return f"the same month is already saved for account {s.account}"
    return None


def replaces(stored: Sequence[Stored], account: str, new: Month) -> bool:
    """Would saving `new` take the place of a saved month, or of the same part of a card's month?"""
    return any(s.account == account and s.data.month == new.month and _overlap(s.data, new) for s in stored)


def save_months(db: Session, account: str, months: Sequence[Month]) -> tuple[list[date], list[date]]:
    """(saved, skipped) months. A month replaces its earlier version only when it covers at least as much."""
    if not 1 <= len(account) <= 60:
        raise SpendError("give the bank account a name of 1 to 60 characters")
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext('spend_months'))")
    )  # one check-then-insert at a time
    stored = load_parts(db)
    card = any(a.card for a in load_accounts(db) if a.key == account)
    saved, skipped = [], []
    for m in months:
        if refusal(stored, account, m, card):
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
    return sum((v for c, v in m.totals.items() if c not in (*NOT_SPENT, RECEIVED)), ZERO)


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


def _less(m: Measured[Decimal], amount: Decimal) -> Measured[Decimal]:
    return m if m.value is None or not amount else replace(m, value=m.value - amount)


@dataclass(frozen=True)
class MonthFigures:
    month: date
    accounts: tuple[str, ...]
    without: tuple[str, ...]  # accounts that have no statement for this month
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


def named(stored: Sequence[Stored], accounts: Sequence[Account]) -> list[Stored]:
    """The same months under the names shown to the investor."""
    names = {a.key: a.name for a in accounts}
    return [replace(s, account=names.get(s.account, s.account)) for s in stored]


def overview(
    stored: Sequence[Stored], limit: int = 12, cards: frozenset[str] = frozenset({CARD})
) -> Overview:
    """All accounts together. A month lacking an account's statement is `estimated`: its total is too low."""
    everyone = {s.account for s in stored}
    shown = sorted({s.data.month for s in stored}, reverse=True)[:limit]
    used: dict[str, Decimal] = {}
    for s in stored:
        if s.data.month in shown:
            for c, v in s.data.totals.items():
                if c != RECEIVED:
                    used[c] = used.get(c, ZERO) + v
    categories = tuple(sorted(used, key=lambda c: (-used[c], c)))
    months = []
    for month in shown:
        parts = [s for s in stored if s.data.month == month]
        have = {s.account for s in parts}
        without = tuple(sorted(everyone - have))

        # a bill paid from a bank to a card whose statement is here: its purchases are counted instead
        paid = sum((_category_total("card_payment", s.data) for s in parts if s.account not in cards), ZERO)
        received = sum((_category_total(RECEIVED, s.data) for s in parts), ZERO)
        twice = min(paid, received)
        figures = {c: _total(parts, without, partial(_category_total, c)) for c in categories}
        if twice:
            figures["card_payment"] = _less(figures["card_payment"], twice)

        months.append(
            MonthFigures(
                month,
                tuple(sorted(have)),
                without,
                _total(parts, without, lambda m: m.money_in),
                _less(_total(parts, without, spent), twice),
                _total(parts, without, not_spent),
                figures,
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
