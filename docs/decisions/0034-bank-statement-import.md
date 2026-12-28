# ADR-0034: Personal context from a bank statement PDF

Status: Accepted, 2026-12-26 (requested by the investor). Changes no Part A invariant. Outside the phase plan.

## Context
The personal context (B6) is typed by hand. The investor asked for it to come from bank statement PDFs, using a local model to extract the data.

## Decision
- **Code reads the numbers, not a model.** A5 says the model never produces a number, and a misread digit from a small model leaves no trace. The model is used only to suggest a category (below).
- **The running balance is the check.** Each row's balance must follow from the one before by one of the row's amounts. This also tells debit from credit, so column positions are not needed. A closing balance, when printed, must match the last row. Anything else is rejected whole. Newest-first statements are reversed. Without an opening balance the first row only sets the balance and is not counted.
- **Categories are keyword rules** (salary, emi, investment, essential), matched as whole words, extended in `config/bank_rules.toml`.
- **Repeating payments are placed without words** (added 2026-12-26, requested by the investor). Among rows no word rule placed, a payee seen in at least three months and half of all months is: salary (the largest credit that is within 20% of its median, or comes by NEFT or RTGS, then marked as varying), EMI (once a month, same amount within 1%, by mandate or naming EMI or loan), or essential (at most twice a month, within 25%). A payee that is both paid and received from (own account, friend) is never guessed. These are guesses: the preview lists each one, and the `ignore` words remove a wrong one.
- **The investor labels what is left, once** (added 2026-12-26, requested by the investor). The largest unplaced payees are asked about; the local model (loopback only, ADR-0031) suggests a category from the narration with digits removed, never an amount, and its call is logged. The suggestion is only the default. Answers go to `config/bank_payees.toml` (git-ignored) and are not asked again. Without a model the questions still work.
- **CSV and XLSX exports** are written as the same text lines a PDF gives, so one parser and one balance check cover all three.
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
- The repetition thresholds are untuned. A steady transfer to family or to oneself looks like a bill, and frequent small grocery payments are not counted.

## Consequences
New command: `arthashreni context import-statement <file.pdf|.csv|.xlsx>`.
