"""SBI Card's monthly PDF (ADR-0043). It has no running balance, so the rows are proved by the summary:
credits and debits must add up to its totals, and lead from the previous balance to the total due."""

import re
from datetime import date
from decimal import Decimal

from arthashreni.ingestion.bank import ZERO, Row, Statement, StatementError, _day, _number

PAYMENT = "PAYMENT RECEIVED"
_AMOUNT = r"\d[\d,]*\.\d{2}"
_DATE = r"\d{2} [A-Za-z]{3} \d{2}"
_PERIOD = re.compile(rf"Statement Period: ({_DATE}) to ({_DATE})")
_ROW = re.compile(rf"(?:({_DATE}) )?(\S.*?) ({_AMOUNT}) ([CD])")
_NUMBERS = re.compile(rf"{_AMOUNT}(?: {_AMOUNT})*")


def _period(lines: list[str]) -> tuple[date, date] | None:
    if not any("SBI Card" in line for line in lines):
        return None
    m = next((m for line in lines if (m := _PERIOD.search(line))), None)
    return (_day(m[1]), _day(m[2])) if m else None


def is_card(lines: list[str]) -> bool:
    return _period(lines) is not None


def parse_card(lines: list[str]) -> Statement:
    period = _period(lines)
    if period is None or period[0] > period[1]:
        raise StatementError("this is not an SBI Card statement")
    found: list[tuple[date, str, Decimal]] = []
    numbers: list[list[Decimal]] = []
    for line in (raw.strip() for raw in lines):
        if m := _ROW.fullmatch(line):
            if m[1] is None and not found:
                raise StatementError(f"no date for {m[2]!r}")
            day = _day(m[1]) if m[1] else found[-1][0]  # the tax on a fee follows it without a date
            found.append((day, " ".join(m[2].split()), _number(m[3]) * (1 if m[4] == "C" else -1)))
        elif _NUMBERS.fullmatch(line):
            numbers.append([_number(n) for n in line.split()])
    credits = sum((a for _, _, a in found if a > 0), ZERO)
    debits = -sum((a for _, _, a in found if a < 0), ZERO)
    summary = next((n for n in numbers if len(n) == 3), None)  # credits, purchases, fees
    if summary is None or not found:
        raise StatementError("the card statement has no transactions or no account summary")
    if (credits, debits) != (summary[0], summary[1] + summary[2]):
        raise StatementError(
            f"the rows add up to {credits} in and {debits} out, the account summary says {summary[0]} and "
            f"{summary[1] + summary[2]}"
        )
    # the previous balance and the total due, which is printed in whole rupees
    balances = next((n for n in numbers if len(n) == 2 and abs(n[0] - credits + debits - n[1]) < 1), None)
    if balances is None:
        raise StatementError("the previous balance and the rows do not lead to the total due")
    owed, rows = balances[0], []
    for day, text, amount in found:
        owed -= amount
        rows.append(Row(day, text, amount, -owed))
    rows.sort(key=lambda r: r.day)  # payments are printed before purchases
    return Statement(tuple(rows), (), period)
