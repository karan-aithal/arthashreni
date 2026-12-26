# ADR-0034: Personal context from a bank statement PDF

Status: Accepted, 2026-12-26 (requested by the investor). Changes no Part A invariant. Outside the phase plan.

## Context
The personal context (B6) is typed by hand. The investor asked for it to come from bank statement PDFs, using a local model to extract the data.

## Decision
- **Code reads the numbers, not a model.** A5 says the model never produces a number, and a misread digit from a small model leaves no trace. No model is used at all for now; suggesting a category for an unplaced description could be added later.
- **The running balance is the check.** Each row's balance must follow from the one before by one of the row's amounts. This also tells debit from credit, so column positions are not needed. A closing balance, when printed, must match the last row. Anything else is rejected whole. Newest-first statements are reversed. Without an opening balance the first row only sets the balance and is not counted.
- **Categories are keyword rules** (salary, emi, investment, essential), matched as whole words, extended in `config/bank_rules.toml`.
- **Three figures are proposed:** take-home income, essential expenses (EMIs included, so the emergency fund must cover them) and loan EMIs, each a monthly average over the months that have rows. A figure with no matching row is not proposed; zero is never invented.
- **Nothing is recorded without a yes**, and figures are recorded as ASSUMED. The emergency fund balance, income stability and planned expenses cannot be read from a statement and stay manual.
- **No statement data is kept:** no raw copy, no rows, no password. This departs from D3 (store raw payloads) because a bank statement holds far more personal data than the three figures taken from it.
- **Given by path, not through the inbox**, so the watcher never copies it.
- **PDF text** comes from `pypdfium2`, already installed with `casparser` (Apache-2.0 / BSD-3-Clause).

## Limits
- Text is read in the PDF's own order. A bank whose PDF stores columns separately will fail the balance check; its layout then needs its own reader.
- Scanned pages have no text and are refused.
- Part months count as whole months, so give whole months.
- Tested on invented statements only, not on any bank's real layout.
- Fixed keyword lists miss unfamiliar descriptions; the preview lists the largest ones.

## Consequences
New command: `arthashreni context import-statement <file.pdf>`.
