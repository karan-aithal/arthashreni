# ADR-0049: Plan figures suggested from saved statements

Status: Accepted, 2026-12-29 (requested and accepted by the investor). Changes no Part A invariant. Extends ADR-0037 and ADR-0038.

## Context
The plan holds a monthly income and essential expenses (B6). They were typed by hand or read from one bank statement. The Spending page now knows both over all accounts, but the two were not connected.

## Decision
- **The Plan page shows both figures side by side:** what the plan uses, and the average of the complete months on the Spending page.
- **Nothing changes by itself.** Each figure has its own button with a confirmation. New statements never change the plan. So spending still never feeds a recommendation without the investor's act.
- **A figure taken over is stored as ASSUMED**, as any figure read from a statement.
- **Essential expenses are compared with all spending**, and the page says that this is an upper limit. The app does not decide what is essential, because most payments have no category. The part without a category is shown.
- **The effect is shown first:** the IPS minimum emergency fund with the present figure and with the new one.
- **No complete month, no suggestion.**

## Limits
- An average over few months moves with every one-off payment.
- Another amount, such as essentials only, is typed in the form as before.

## Consequences
`GET /policy` also returns `from_spending`. No migration.
