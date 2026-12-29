# ADR-0043: SBI Card statements in spend tracking

Status: Accepted, 2026-12-29 (requested and accepted by the investor). Changes no Part A invariant. Amends ADR-0037, which could not read card statements.

## Context
Most daily spending goes through a credit card, so the bank shows one bill and not what it paid for. A card statement has no running balance, and its period runs from the 20th to the 19th.

## Decision
- **Proof by the account summary.** The rows must add up exactly to the printed credits, purchases and fees, and lead from the previous balance to the total due (printed in whole rupees). Otherwise the file is refused. Instalment rows are not understood yet, so a statement with one is refused.
- **Same upload** on the Spending page. The file names itself: it is always saved as `SBI Card`, and a bank statement cannot take that name.
- **A month is saved in parts,** one per statement, by the printed period. Parts that share no day are added together, and the month is complete when no day is missing. Reading a statement again replaces its own part.
- **Nothing is counted twice.** The payments the card received are taken off the card bills paid from the banks in the same month, never below zero. Purchases are counted instead. What is left under card payment went to a card with no statement here.
- **Payees of SBI and ICICI** are read from between the slashes, without the code each payment carries, so a label holds for the next payment too. Words SBI breaks over two lines are joined again.
- As before, only monthly totals and payee labels are stored, never a row.

## Limits
- One SBI card. A second one, or another bank's card, needs its own name and reader.
- A bill paid on the last day of a month and received on the first of the next is not matched.
- The bank statement must place the bill under card payment (words `cred`, `cheq`, `credit card`, or a label).
- The first and last month stay estimated until the neighbouring statement is read.
