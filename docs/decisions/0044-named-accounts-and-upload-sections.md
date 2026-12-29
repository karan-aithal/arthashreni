# ADR-0044: Named banks and cards, and separate upload sections

Status: Accepted, 2026-12-29 (requested and accepted by the investor). Changes no Part A invariant. Amends ADR-0036, ADR-0037 and ADR-0043.

## Context
One form read every bank and card statement, and the account was free text. A typing mistake made a new account, a card could only be called `SBI Card`, and a recurring deposit was uploaded through the form for broker files.

## Decision
- **Transactions page:** a section for investment statements and one for a post office recurring deposit. The deposit's file names its own account.
- **Spending page:** a section for bank statements and one for credit card statements. Each has a list of its own accounts, with "Add a new bank" or "Add a new card" at the end. An account can be renamed; its saved months stay with it.
- **Names are append-only** in `spend_accounts`. A name is used once, whatever its capitals. An account stays a bank or a card for good.
- **The section must fit the file.** A card statement is refused under a bank and a bank statement under a card.
- **A card's saved days are safe.** A different statement that shares days with a saved one of the same card is refused, because it probably belongs to another card.
- **The average counts a month only when every account has a statement for it.** Before, a month from before an account's first statement counted as complete, which made the average too low.

## Limits
- Only SBI Card's PDF can be read. A card of another bank can be added to the list, but its statement is refused until a reader is written from a sample file.
- An account cannot be removed. One that has no statement for a month keeps that month out of the average.
