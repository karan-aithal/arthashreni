"""Bank statement (PDF, CSV or XLSX) to the monthly figures of the personal context (ADR-0034).

Code reads the rows. Each running balance must follow from the one before, which both proves the amounts and
tells debit from credit; a statement that does not add up is rejected. No model is involved, and no row is
stored: only the figures the investor confirms."""

import csv
import json
import re
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from statistics import median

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
    "ignore": (),  # payments to leave out, to undo a wrong guess of the analyzer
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
    card_period: tuple[date, date] | None = None  # a credit card's statement: the printed first and last day


@dataclass(frozen=True)
class Figures:
    months: int
    first: date
    last: date
    by_month: dict[str, dict[str, Decimal]]
    proposed: dict[str, Decimal]
    unmatched: list[tuple[str, Decimal]]  # debits no rule placed, largest first
    detected: tuple["Recurring", ...] = ()  # categories the analyzer guessed from repetition


@dataclass(frozen=True)
class Recurring:
    category: str
    payee: str
    months: int
    typical: Decimal  # median monthly total
    varies: bool = False


@dataclass(frozen=True)
class _Raw:
    day: date
    description: str
    amounts: tuple[Decimal, ...]
    balance: Decimal


# header words of a bank's CSV or XLSX export, as substrings of the lower-cased cell
_COLUMNS = {
    "date": ("date",),
    "text": ("narration", "description", "particulars", "remarks", "details"),
    "balance": ("balance",),
    "amount": ("withdrawal", "deposit", "debit", "credit", "amount"),
}


def _cell_amount(cell: object) -> str | None:
    """A cell as a two-decimal amount, None when empty. "Dr" after it makes it negative."""
    text = re.sub(r"[,\s\u20b9]|INR|Rs\.?", "", str("" if cell is None else cell), flags=re.IGNORECASE)
    if text in ("", "-"):
        return None
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)(Cr|Dr)?\.?", text, re.IGNORECASE)
    if not m:
        raise StatementError(f"unreadable amount {str(cell)!r}")
    value = Decimal(m[1]).quantize(Decimal("0.01"))
    return f"{-value if (m[2] or '').lower() == 'dr' else value}"


def _cell_date(cell: object) -> str | None:
    if isinstance(cell, date):
        return f"{cell:%d/%m/%Y}"
    text = str("" if cell is None else cell).strip()
    if iso := re.match(r"(\d{4})-(\d{2})-(\d{2})", text):
        return f"{iso[3]}/{iso[2]}/{iso[1]}"
    m = re.match(_DATE, text)
    return m[0] if m else None


def _summary(labels: list[object], below: list[list[object]]) -> tuple[str, str] | None:
    """SBI ends its table with the balances before the first and after the last row, labels above values."""
    at: dict[str, int] = {}
    for i, label in enumerate(labels):
        for word in ("brought forward", "closing balance"):
            if str(label or "").strip().lower().startswith(word):
                at[word] = i
    if len(at) < 2:
        return None
    values = [_cell_amount(below[0][i]) if below and i < len(below[0]) else None for i in at.values()]
    if None in values:
        raise StatementError("the summary below the transactions has no opening or closing balance")
    first, last = (f"{word} {value}" for word, value in zip(at, values, strict=True))
    return first, last


def _table_lines(rows: list[list[object]]) -> list[str]:
    """Rows of an export, written as the text lines the PDF reader gives, so one parser checks both."""
    for start, header in enumerate(rows):  # noqa: B007 - used after the break
        names = [str(c or "").strip().lower() for c in header]
        found = {
            key: [i for i, n in enumerate(names) if any(w in n for w in words)]
            for key, words in _COLUMNS.items()
        }
        if all(found.values()):
            break
    else:
        raise StatementError("no header row with date, description, amount and balance columns")
    day_at, text_at, balance_at = found["date"][0], found["text"][0], found["balance"][-1]
    amounts_at = [i for i in found["amount"] if i not in (day_at, text_at, balance_at)]
    lines: list[str] = []
    for n, row in enumerate(rows[start + 1 :], start + 1):
        if summary := _summary(row, rows[n + 1 : n + 2]):
            return [summary[0], *lines, summary[1]]
        cells = [*row, *[None] * (len(names) - len(row))]
        day = _cell_date(cells[day_at])
        try:
            balance = _cell_amount(cells[balance_at])
            amounts = [a for i in amounts_at if (a := _cell_amount(cells[i])) is not None and Decimal(a)]
        except StatementError:
            if day is None:  # neither a date nor amounts: another table below the transactions (ICICI)
                continue
            raise
        if day is None:
            # an empty date cell is a total or footer; a date we cannot read on a row with money is a
            # transaction we would silently lose, so the whole import is refused instead
            if str(cells[day_at] or "").strip() and (balance is not None or amounts):
                raise StatementError(f"unreadable date {str(cells[day_at])!r}")
            continue
        # SBI wraps a narration at a fixed width, also inside a word
        text = " ".join(str(cells[text_at] or "-").replace("\n ", "").split())
        if balance is None:
            lines.append(f"{day} {text}")  # an opening balance line, or one the balance check will catch
        else:
            lines.append(" ".join([day, text, *amounts, balance]))
    return lines


def read_lines(path: Path, password: str | None = None) -> list[str]:
    """Text lines of a statement. The password is used for this call only."""
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open(newline="", encoding="utf-8-sig", errors="replace") as f:
            return _table_lines([list(row) for row in csv.reader(f)])
    if suffix == ".xlsx":
        import openpyxl

        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            return _table_lines([list(row) for row in book.worksheets[0].iter_rows(values_only=True)])
        finally:
            book.close()
    if suffix != ".pdf":
        raise StatementError(f"{suffix or 'this file'} is not supported: give a PDF, CSV or XLSX")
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


def load_payees(path: Path) -> dict[str, str]:
    """Payee to category, as the investor confirmed them."""
    return dict(tomllib.loads(path.read_text()).get("payees", {})) if path.is_file() else {}


def save_payees(path: Path, payees: dict[str, str]) -> None:
    lines = [f"{json.dumps(name)} = {json.dumps(category)}" for name, category in sorted(payees.items())]
    path.write_text("# Written by import-statement from your answers. Personal: stays local.\n[payees]\n"
                    + "".join(f"{line}\n" for line in lines))  # fmt: skip


def with_payees(rules: dict[str, tuple[str, ...]], payees: dict[str, str]) -> dict[str, tuple[str, ...]]:
    return {
        category: (*words, *(n for n, c in payees.items() if c == category))
        for category, words in rules.items()
    }


@dataclass(frozen=True)
class Question:
    payee: str
    money_in: bool
    total: Decimal
    example: str  # one narration
    guess: str | None  # from repetition


def questions(statement: Statement, rules: dict[str, tuple[str, ...]]) -> list[Question]:
    """Payees no rule or confirmed answer places, largest total first."""
    guessed = {(f.category == "salary", f.payee): f.category for f in analyse(statement, rules)}
    groups: dict[tuple[bool, str], list[Row]] = {}
    for row in statement.rows:
        if _category(row, rules) is None:
            groups.setdefault((row.amount > 0, payee(row.description)), []).append(row)
    asked = []
    for (money_in, name), rows in groups.items():
        if name:  # an empty name, saved as a word, would match every row
            total = sum((abs(r.amount) for r in rows), ZERO)
            guess = guessed.get((money_in, name))
            asked.append(Question(name, money_in, total, rows[0].description, guess))
    return sorted(asked, key=lambda q: -q.total)


_SLASHED = re.compile(
    r"\bUPI/(?:[DC]R/)?(?:\d+/)?([^/]*[A-Z][^/]*)/|\bMMT/IMPS/.*?([^/]*[A-Z][^/]*)/[^/]+$", re.IGNORECASE
)


def payee(description: str) -> str:
    """The other party of a narration such as UPI-NAME-..., NEFT CR-IFSC-NAME-... or ACH D- NAME-...
    Spaces go, because a line wrap can put one inside a name. SBI and ICICI write UPI/DR/123/NAME/... or
    UPI/NAME/..., and MMT/IMPS/123/remark/NAME/BANK, with a code of its own on every payment."""
    if m := _SLASHED.search(description):
        return (m[1] or m[2]).replace(" ", "").upper()
    parts = [p.replace(" ", "").upper() for p in description.split("-")]
    for part in parts[1:]:
        if re.search("[A-Z]", part) and not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", part):
            return part
    return re.sub(r"\d", "", parts[0])


_EMPLOYER = re.compile(r"^\s*(?:NEFT|RTGS)\b", re.IGNORECASE)
_MANDATE = re.compile(r"^\s*(?:ACH|NACH|ECS)\b|\b(?:EMI|LOAN)\b", re.IGNORECASE)


def _steady(totals: list[Decimal], spread: str) -> bool:
    middle = median(totals)
    return all(abs(t - middle) <= middle * Decimal(spread) for t in totals)


def analyse(statement: Statement, rules: dict[str, tuple[str, ...]]) -> tuple[Recurring, ...]:
    """Guess salary, EMI and essential payees from what repeats, among rows no word rule placed. A payee
    counts only when seen in at least three months and half of all months.
    ponytail: fixed thresholds; rent paid to family looks like any steady transfer, and many small grocery
    payments are not seen at all. The investor corrects with words in config/bank_rules.toml."""
    months = len({f"{r.day:%Y-%m}" for r in statement.rows})
    needed = max(3, (months + 1) // 2)
    groups: dict[tuple[bool, str], list[Row]] = {}
    for row in statement.rows:
        if _category(row, rules) is None:
            groups.setdefault((row.amount > 0, payee(row.description)), []).append(row)
    # money going both ways is the investor's own account or a friend, never pay or a bill
    two_way = {payee(r.description) for r in statement.rows if r.amount > 0}
    two_way &= {payee(r.description) for r in statement.rows if r.amount < 0}
    found: list[Recurring] = []
    for (money_in, name), rows in groups.items():
        if name in two_way:
            continue
        by_month: dict[str, Decimal] = {}
        for row in rows:
            key = f"{row.day:%Y-%m}"
            by_month[key] = by_month.get(key, ZERO) + abs(row.amount)
        totals = list(by_month.values())
        seen = len(by_month)
        if seen < needed:
            continue
        steady = _steady(totals, "0.2")
        if money_in:  # pay with a bonus or claims swings, so a company transfer counts even then
            category = "salary" if steady or any(_EMPLOYER.search(r.description) for r in rows) else None
        elif len(rows) > 2 * seen:  # paid too often to be a bill
            category = None
        elif (
            len(rows) == seen
            and _steady(totals, "0.01")
            and any(_MANDATE.search(r.description) for r in rows)
        ):
            category = "emi"
        else:
            category = "essential" if _steady(totals, "0.25") else None
        if category:
            found.append(Recurring(category, name, seen, median(totals), money_in and not steady))
    pay = [f for f in found if f.category == "salary"]
    main = max(pay, key=lambda f: f.typical, default=None)  # one employer: other steady credits are not pay
    return tuple(sorted((f for f in found if f.category != "salary" or f is main), key=lambda f: -f.typical))


def _category(row: Row, rules: dict[str, tuple[str, ...]]) -> str | None:
    wanted = ("ignore", "salary") if row.amount > 0 else ("ignore", "emi", "investment", "essential")
    who = payee(row.description)
    for name in wanted:  # a whole payee name, as printed by the preview, wins over a word
        if any(w.replace(" ", "").upper() == who for w in rules[name]):
            return name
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
    detected = analyse(statement, rules)
    guessed = {(f.category == "salary", f.payee): f.category for f in detected}
    for row in statement.rows:
        month = by_month.setdefault(f"{row.day:%Y-%m}", {})
        name = _category(row, rules) or guessed.get((row.amount > 0, payee(row.description)))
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
        detected,
    )


@dataclass(frozen=True)
class SavingsMonth:
    month: str
    last: date
    money_in: Decimal
    fixed_out: Decimal  # the monthly debits listed in Savings.fixed, such as an RD instalment
    other_out: Decimal
    balance: Decimal


@dataclass(frozen=True)
class Savings:
    balance: Decimal
    last: date
    fixed: tuple[Decimal, ...]
    months: tuple[SavingsMonth, ...]


def savings(statement: Statement) -> Savings:
    """What a savings account holds at the end of its statement, and what moved it (ADR-0041). The balance is
    the bank's own, so money already moved to a recurring deposit is out of it. `fixed` only explains the
    debits: an amount that leaves exactly once a month in at least two months."""
    if not statement.rows:
        raise StatementError("no rows to read a balance from")
    by_month: dict[str, list[Row]] = {}
    for row in statement.rows:
        by_month.setdefault(f"{row.day:%Y-%m}", []).append(row)
    debits = {m: [-r.amount for r in rows if r.amount < 0] for m, rows in by_month.items()}
    fixed = {
        a
        for amounts in debits.values()
        for a in amounts
        if sum(a in other for other in debits.values()) >= 2
        and all(other.count(a) <= 1 for other in debits.values())
    }
    months = tuple(
        SavingsMonth(
            m,
            rows[-1].day,
            sum((r.amount for r in rows if r.amount > 0), ZERO),
            sum((a for a in debits[m] if a in fixed), ZERO),
            sum((a for a in debits[m] if a not in fixed), ZERO),
            rows[-1].balance,
        )
        for m, rows in sorted(by_month.items())
    )
    end = statement.rows[-1]
    return Savings(end.balance, end.day, tuple(sorted(fixed, reverse=True)), months)


_PO_BALANCE = re.compile(rf"INR\s*({_AMOUNT})\s*(Cr|Dr)\.?", re.IGNORECASE)


def _post_office_rows(rows: list[list[str]]) -> Statement:
    """The post office's mini statement: one balance at the top, then transactions, newest first, without a
    balance of their own. Their balances are worked back from the one at the top, so unlike a bank statement
    nothing in the file proves the amounts."""
    balance: Decimal | None = None
    found: list[tuple[date, str, Decimal]] = []
    for cells in rows:
        if cells[0].lower().startswith("effective available balance"):
            if not (m := _PO_BALANCE.fullmatch(cells[-1])):
                raise StatementError(f"unreadable balance {cells[-1]!r}")
            balance = _number(m[1]) * (-1 if m[2].lower() == "dr" else 1)
        elif re.fullmatch(_DATE, cells[0]):
            side = cells[-2].lower().rstrip(".") if len(cells) >= 3 else ""
            if side not in ("cr", "dr") or not re.fullmatch(_AMOUNT, cells[-1]):
                raise StatementError(f"unreadable transaction on {cells[0]}")
            amount = _number(cells[-1])
            text = " ".join(" ".join(cells[1:-2]).split())
            found.append((_day(cells[0]), text, amount if side == "cr" else -amount))
    if balance is None:
        raise StatementError("it shows no available balance: download the savings account's mini statement")
    if not found:
        raise StatementError("no transaction rows found")
    days = [f[0] for f in found]
    if days != sorted(days, reverse=True):
        raise StatementError("the transactions are not in the expected order, newest first")
    out: list[Row] = []
    for day, text, amount in found:
        out.append(Row(day, text, amount, balance))
        balance -= amount
    if min(r.balance for r in out) < 0:
        raise StatementError("the transactions do not fit the balance shown: a row may be missing")
    return Statement(tuple(reversed(out)), ())


def xls_cells(content: bytes) -> list[list[str]]:
    """The filled cells of each non-empty row on the first sheet of an .xls file."""
    import os

    import xlrd

    try:
        with open(os.devnull, "w") as quiet:
            sheet = xlrd.open_workbook(file_contents=content, logfile=quiet).sheet_by_index(0)
            cells = [[str(v).strip() for v in sheet.row_values(i)] for i in range(sheet.nrows)]
    except Exception as e:  # xlrd raises many kinds of error on a damaged file
        raise StatementError("this is not a readable .xls file") from e
    return [kept for row in cells if (kept := [c for c in row if c])]


def read_post_office(content: bytes) -> Statement:
    """The .xls the post office's internet banking gives for a savings account's mini statement."""
    return _post_office_rows(xls_cells(content))
