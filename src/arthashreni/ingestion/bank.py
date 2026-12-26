"""Bank statement PDF to the monthly figures of the personal context (ADR-0034).

Code reads the rows. Each running balance must follow from the one before, which both proves the amounts and
tells debit from credit; a statement that does not add up is rejected. No model is involved, and no row is
stored: only the figures the investor confirms."""

import re
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

ZERO = Decimal(0)
_AMOUNT = r"-?\d[\d,]*\.\d{2}"
_DATE = r"\d{1,2}[/ -](?:\d{1,2}|[A-Za-z]{3})[/ -]\d{2}(?:\d{2})?"
_ROW = re.compile(
    rf"^\s*(?:\d{{1,4}}\s+)?({_DATE})\s+(?:{_DATE}\s+)?(.*?)\s+((?:{_AMOUNT}\s+)*{_AMOUNT})\s*(Cr|Dr)?\.?\s*$",
    re.IGNORECASE,
)
_START = re.compile(rf"^\s*(?:\d{{1,4}}\s+)?{_DATE}(?:\s|$)")
_TAIL = re.compile(rf"\s{_AMOUNT}\s+(?:{_AMOUNT}\s+)*{_AMOUNT}\s*(?:Cr|Dr)?\.?\s*$", re.IGNORECASE)
_OPENING = re.compile(rf"(?:opening balance|brought forward|b/f)\D*?({_AMOUNT})", re.IGNORECASE)
_CLOSING = re.compile(rf"(?:closing balance|carried forward)\D*?({_AMOUNT})", re.IGNORECASE)

# whole words, matched without case; the investor adds their own in config/bank_rules.toml
DEFAULT_RULES: dict[str, tuple[str, ...]] = {
    "salary": ("salary", "sal cr", "payroll"),
    "emi": ("emi", "loan"),
    "investment": ("sip", "zerodha", "mutual fund", "indmoney", "ppf", "nps"),
    "essential": (
        "rent",
        "electricity",
        "water",
        "gas",
        "insurance",
        "school",
        "grocery",
        "broadband",
        "mobile",
    ),
}


class StatementError(ValueError):
    pass


@dataclass(frozen=True)
class Row:
    day: date
    description: str
    amount: Decimal  # money in is positive, money out negative
    balance: Decimal


@dataclass(frozen=True)
class Statement:
    rows: tuple[Row, ...]  # oldest first
    notes: tuple[str, ...]


@dataclass(frozen=True)
class Figures:
    months: int
    first: date
    last: date
    by_month: dict[str, dict[str, Decimal]]
    proposed: dict[str, Decimal]
    unmatched: list[tuple[str, Decimal]]  # debits no rule placed, largest first


@dataclass(frozen=True)
class _Raw:
    day: date
    description: str
    amounts: tuple[Decimal, ...]
    balance: Decimal


def read_lines(path: Path, password: str | None = None) -> list[str]:
    """Text lines of a PDF. The password is used for this call only."""
    import pypdfium2

    try:
        document = pypdfium2.PdfDocument(path, password=password)
    except pypdfium2.PdfiumError as e:
        raise StatementError(f"cannot open the PDF: {e}") from e
    try:
        return [line for page in document for line in page.get_textpage().get_text_range().splitlines()]
    finally:
        document.close()


def _number(s: str) -> Decimal:
    return Decimal(s.replace(",", ""))


def _day(s: str) -> date:
    text = re.sub(r"[ -]", "/", s.strip())
    for form in ("%d/%m/%Y", "%d/%m/%y", "%d/%b/%Y", "%d/%b/%y"):
        try:
            return datetime.strptime(text, form).date()
        except ValueError:
            continue
    raise StatementError(f"unreadable date {s!r}")


def _chain(raw: list[_Raw], opening: Decimal | None) -> tuple[list[Row], str | None]:
    """Rows with their direction, or the first one that does not follow from the balance before it."""
    rows: list[Row] = []
    previous = opening
    for r in raw:
        if previous is None:
            previous = r.balance
            continue
        change = r.balance - previous
        if change == 0 or abs(change) not in {abs(a) for a in r.amounts}:
            return rows, f"{r.day} {r.description!r} does not follow from the balance before it"
        rows.append(Row(r.day, r.description, change, r.balance))
        previous = r.balance
    return rows, None


def _join(lines: list[str]) -> Iterator[str]:
    """A long description pushes the amounts onto a later line: put such a row back on one line."""
    held: list[str] = []
    for line in lines:
        if _START.match(line):
            yield from held
            held = []
            if _TAIL.search(line) or _OPENING.search(line) or _CLOSING.search(line):
                yield line
            else:
                held = [line]
        elif held:
            held.append(line)
            if _TAIL.search(line):
                yield " ".join(part.strip() for part in held)
                held = []
            elif len(held) > 5:  # not a row after all
                yield from held
                held = []
        else:
            yield line
    yield from held


def parse(lines: list[str]) -> Statement:
    raw: list[_Raw] = []
    opening: Decimal | None = None
    closing: Decimal | None = None
    wrapped = False  # a description may continue on the next line, once
    for line in _join(lines):
        if m := _OPENING.search(line):
            opening = _number(m.group(1)) if opening is None else opening
            wrapped = False
        elif m := _CLOSING.search(line):
            closing = _number(m.group(1))
            wrapped = False
        elif m := _ROW.match(line):
            day, description, numbers, side = m.groups()
            values = [_number(x) for x in numbers.split()]
            if len(values) < 2:  # an amount and a balance at least
                continue
            balance = -values[-1] if (side or "").lower() == "dr" else values[-1]
            raw.append(_Raw(_day(day), description.strip(), tuple(v for v in values[:-1] if v), balance))
            wrapped = True
        elif wrapped and line.strip():
            last = raw[-1]
            raw[-1] = _Raw(last.day, f"{last.description} {line.strip()}", last.amounts, last.balance)
            wrapped = False
    if not raw:
        raise StatementError("no transaction rows found (scanned pages have no text to read)")
    if raw[0].day > raw[-1].day:
        raw.reverse()
    rows, problem = _chain(raw, opening)
    if problem:
        raise StatementError(problem)
    if closing is not None and raw[-1].balance != closing:
        raise StatementError(f"the last row ends at {raw[-1].balance}, the closing balance is {closing}")
    notes = () if opening is not None else ("no opening balance found: the first row is not counted",)
    return Statement(tuple(rows), notes)


def load_rules(path: Path) -> dict[str, tuple[str, ...]]:
    rules = dict(DEFAULT_RULES)
    if path.is_file():
        for category, words in tomllib.loads(path.read_text()).get("rules", {}).items():
            if category not in rules:
                raise StatementError(f"unknown category {category!r} in {path.name}")
            rules[category] = (*rules[category], *words)
    return rules


def _category(row: Row, rules: dict[str, tuple[str, ...]]) -> str | None:
    wanted = ("salary",) if row.amount > 0 else ("emi", "investment", "essential")
    for name in wanted:
        if any(re.search(rf"\b{re.escape(w)}\b", row.description, re.IGNORECASE) for w in rules[name]):
            return name
    return None


def summarise(statement: Statement, rules: dict[str, tuple[str, ...]]) -> Figures:
    """Monthly averages over the months that have rows. A figure with no matching row is not proposed.
    ponytail: a part month counts as a whole one; give whole months, or weigh by days if that matters."""
    if not statement.rows:
        raise StatementError("no rows to summarise")
    by_month: dict[str, dict[str, Decimal]] = {}
    unmatched: list[tuple[str, Decimal]] = []
    for row in statement.rows:
        month = by_month.setdefault(f"{row.day:%Y-%m}", {})
        name = _category(row, rules)
        if name is None:
            if row.amount < 0:
                unmatched.append((row.description, -row.amount))
            continue
        month[name] = month.get(name, ZERO) + abs(row.amount)
    months = len(by_month)

    def average(*names: str) -> Decimal:
        total = sum((m.get(n, ZERO) for m in by_month.values() for n in names), ZERO)
        return (total / months).quantize(Decimal("0.01"))

    figures = {
        "take_home_income_inr": average("salary"),
        "essential_expenses_inr": average("essential", "emi"),
        "loans_emi_inr": average("emi"),
    }
    return Figures(
        months,
        min(r.day for r in statement.rows),
        max(r.day for r in statement.rows),
        by_month,
        {k: v for k, v in figures.items() if v > 0},
        sorted(unmatched, key=lambda u: -u[1]),
    )
