# ADR-0045: Duplicate checks when a file is uploaded

Status: Accepted, 2026-12-29 (requested and accepted by the investor). Changes no Part A invariant. Amends ADR-0036, ADR-0037, ADR-0038 and ADR-0041.

## Context
The ledger recognised a repeated file, and a repeated row of the same kind of file under the same account. One trade in two kinds of file, or a file uploaded again under another account, looked new. In spend tracking, reading a saved statement again stored the same month again and did not say so.

## Decision
- **Ledger:** a new row is also compared by content with rows from other kinds of file and other accounts: asset, date, buy or sell, units, and cash within 1 rupee (stamp duty). Each ledger row accounts for one row of the file.
  - Same account: `DUPLICATE`, so it is left out.
  - Another account: `AMBIGUOUS`, so the file cannot be added from the page. Usually the wrong account was chosen.
  - The comparison runs again when a preview is added, because another file may have been added in between.
  - **Holdings of a statement** are compared by account, asset and day in every kind of file. The same units are a repeat. Different units, or the same ones under another account, are held back; before, changed units were dropped as a repeat.
  - **A split, bonus or merger** counts once per asset and day, also when a file lists it twice. A different ratio is held back.
- **Emergency fund and personal figures:** a figure equal to the saved one is reported as already saved. A savings statement that ends before the saved figure was entered comes with a warning, because it may be the older one.
- **Broker file section:** bank accounts, such as a deposit, are no longer offered as the account.
- **Spending:** a month that is already saved and unchanged is skipped, and the preview says so. A month that differs is marked as replacing the saved one. A replacement with less money in or out than the saved month is refused, because a fuller statement of the same account never has less.

## Limits
- Equal purchases on one day in two accounts are held back too. The command line can leave them out with `--accept-skipped`; adding them needs a manual entry.
- Two files that round the units differently are not matched.
