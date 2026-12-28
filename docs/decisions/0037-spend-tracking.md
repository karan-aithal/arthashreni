# ADR-0037: Spend tracking from bank statements

Status: Accepted, 2026-12-28 (requested and accepted by the investor). Changes no Part A invariant. Amends ADR-0028 (UI writes) and extends ADR-0034. Outside the phase plan.

## Context
ADR-0034 reads a bank statement once to propose three monthly figures. The investor asked for spend tracking: where the money went, month by month.

## Decision
- **Same reader.** Every row must follow from the balance before it, or the statement is refused. Code reads the numbers; no model is involved.
- **No statement row is stored.** Kept per bank account and month: money in, money out, a total per category, the first and last day, and the row count. Also kept: the category the investor sets for a payee, with the payee's name. All of it is in the local database, so it is part of the encrypted backup.
- **The browser holds the file.** It is sent for the preview and again for saving. The server deletes it after each read. The PDF password travels in a header, not in the address, because addresses are logged. It is not stored.
- **Categories:** the investor's label for a payee, then whole-word rules, else `uncategorised`, which is always shown. Every payment lands in exactly one category, so the categories add up to the money out (property test).
- **Spent leaves out `investment` and `own_transfer`**, shown on their own line. A credit card bill counts as spending on the day it is paid.
- **A month read again is a new version**; the newest counts. It is skipped when it covers fewer days or rows than the saved one, or when another account already holds an identical month (a mistyped account name would double everything).
- **Incomplete is visible.** A figure is `estimated` when the statement may not cover the month, or when an account seen earlier has no statement for that month. The average uses complete months only, and is `missing` without one.
- **UI writes added:** `POST /spending/preview`, `/spending/save` and `/spending/labels`, with session and CSRF token.
- **Spending never feeds a recommendation.** The personal context (B6) still changes only through `context set` or `context import-statement`.

## Limits
- Card statements have no running balance, so they cannot be read; a card bill is one payment, not its purchases.
- A new label changes saved months only when their statement is read again.
- A month split over two statements needs one statement covering all of it.
- Refunds count as money in and do not lower a category.
- "Complete" is judged from the rows: they must reach within three days of the month's edge. A quiet week there marks a whole month as estimated.
- The word lists are short and untested against most banks' narrations.

## Consequences
New page: Spending. New tables: `spend_months`, `spend_totals`, `spend_payees` (migration 0009). No CLI command yet.
