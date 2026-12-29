# ADR-0042: Recurring deposits in the portfolio

Status: Accepted, 2026-12-29 (requested and accepted by the investor). Changes no Part A invariant. Extends ADR-0036 and ADR-0041.

## Context
The investor pays a fixed instalment into a post office recurring deposit (RD) each month. It is locked, has no market price and was not shown anywhere. The interest rate and the maturity date are not known to the system.

## Decision
- **New asset class `RD`.** Each instalment is an ordinary BUY in the ledger: as many units as rupees, at 1 rupee.
- **Shown at the money paid in, marked `estimated`**, with the note that interest is not included. No rate is assumed. The value is therefore never too high while the deposit runs normally.
- **Upload on the Transactions page.** The post office's transaction history (.xls) is previewed and added like any other statement, and overlapping files add only the new instalments. The file names its own deposit, so the account and the asset are set up from it at the first preview. The inbox accepts it too.
- **Only plain instalments are read.** Interest, a payout or an unreadable row is rejected with a reason, and the file then cannot be added from the web page.
- **Account numbers are cut to their last four digits** before a row is stored.
- **The deposit is left alone.** It gets no new money, even with an IPS band, needs no fee schedule, and is left out of drawdown, volatility and correlation, for which it has no prices. It counts in the total, so it changes the share of everything else.
- **Instalments are not deducted from the monthly budget.** They leave the savings account on their own.

## Limits
- Until interest is modelled, the deposit's return reads 0% and pulls the portfolio return down. Both are marked `estimated`.
- An estimated holding lowers the coverage part of the computed confidence (E5).
- Instalments before the first date in the file are unknown to the system.
- Two deposits with the same last four digits would be taken for one.
- The closing payout and interest need a further change before the deposit matures.
