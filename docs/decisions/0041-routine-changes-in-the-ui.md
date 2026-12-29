# ADR-0041: Routine changes and the emergency fund in the web UI

Status: Accepted, 2026-12-29 (requested and accepted by the investor). Changes no Part A invariant. Amends ADR-0028, which kept these in the CLI.

## Context
Budget, SIPs, reserves, ledger differences, quarantined items and a fetch on request needed a terminal. The investor asked to do all of it in the browser. The investor's emergency fund sits in a savings account that also pays a fixed instalment into a recurring deposit each month, while deposits vary.

## Decision
- **Same code as the CLI**, over HTTP with session and CSRF token. Plan page: budget, SIP add, confirm and end, reserve add and money in. Data quality page: accept a ledger difference, resolve a quarantined item, fetch now.
- **Records only.** Ending a SIP or recording a transfer changes nothing at a platform or bank, and the page says so (invariant 2). Recording an instalment asks for a confirmation first.
- **A reason stays required** to accept a difference or resolve an item.
- **Emergency fund = the closing balance of the savings statement.** A bank statement goes through the reader from ADR-0034, so every balance must add up. The post office's mini statement (.xls) is read too, with the added `xlrd` package (BSD): it shows one balance and no running one, so the amounts cannot be proved, only checked for a balance below zero. Money already moved to a recurring deposit has left the balance, so nothing is subtracted from it. Debits of the same amount once a month are shown in their own column, as an explanation only.
- **Reading proposes, saving is a second click.** A statement whose last row is more than 31 days old is saved as an estimate. The file and its rows are not kept.
- **Same SIP twice is refused**, because it would be deducted from the budget twice.
- The list of what holds back new money links to the page that fixes each item.

## Limits
- The whole savings balance counts as emergency money. Money kept there for something else must be left out by typing the figure instead.
- The figure is as of the statement. Later deposits and instalments change it only when a newer statement is read.
- The mini statement carries no date of its own, so the balance is dated by its last transaction. It lists only the latest transactions. The recurring deposit's transaction history has no balance and is refused.
- The recurring deposit itself is not a holding yet.
- Platform fees (`config/costs.toml`), IPO entries, new accounts and assets, ledger corrections and backups stay in files and the CLI.
