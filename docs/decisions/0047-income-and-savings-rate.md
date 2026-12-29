# ADR-0047: Monthly income and savings rate

Status: Accepted, 2026-12-29 (requested and approved by the investor). Changes no Part A invariant. Extends ADR-0037.

## Context
Spend tracking kept one figure for money in per month. It mixes salary with transfers between the investor's own accounts and refunds, so no savings rate could be worked out from it.

## Decision
- **Money in is stored per kind and month:** salary, interest, other income, refund, own transfer. No statement row is stored, as before.
- **Sorting:** the investor's label for a payer, then whole-word rules, then an "own transfer" label already set for the same name as a payee. Anything else is **not sorted**, always shown, and never counted as income.
- **Income** is salary, interest and other income. **Saved** is income less spent, so investments count as saved. **Savings rate** is saved divided by income.
- **A rate is shown only for a month with a complete statement of every account and some known income.** Otherwise it is `missing` with the reason. Unsorted money in makes income and the rate `estimated`, because it may hide income.
- **The overall rate** is all savings divided by all income of those months, not an average of monthly rates.
- **Older months** hold no kinds, so all their money in is unsorted until their statement is read again.
- As in ADR-0037, these figures never feed a recommendation.

## Limits
- Refunds and money friends give back do not lower spending, so the rate is somewhat too low when there are many.
- Salary paid into an account without a statement here is seen only as an own transfer.
- The word rules know a few banks' narrations. A payer named only by a code must be labelled by the investor.

## Consequences
Migration 0012 adds `spend_income` and `spend_payers`.
