# ADR-0053: INDmoney dividends and deposits

Status: Accepted, 2026-12-30 (requested and accepted by the investor). Changes no Part A invariant. Amends ADR-0052, whose upload section takes two more files. No migration.

## Context
Returns on US stocks lacked the dividends. Bank payments to INDmoney had nothing to match, because the money goes to a balance first (ADR-0048). INDmoney exports both: the Dividend Report and the Deposit and Withdrawal Report, one file per financial year.

## Decision
- **Dividends:** one DIVIDEND row each, with the net amount as cash and the US tax beside it. The report has no rupee rate, so the stored reference rate of the day of credit is used and named. A row whose gross less tax is more than a cent off its net is rejected.
- **A dividend before the first purchase in the ledger** is added, and the preview names the stock: earlier purchases are missing.
- **Deposits:** three rows each. DEPOSIT holds the full rupees that left the bank, TAX the GST, FX_CONVERSION the dollars at INDmoney's own rate (`BROKER_ACTUAL`). DEPOSIT and FX_CONVERSION are not investment results and do not enter XIRR; the GST does, as a cost.
- **Checks:** (rupees less GST) divided by the rate must give the dollars within a cent, and the rows must add up to the printed totals.
- **A deposit matches a bank payment** by its full amount, under the rules of ADR-0048.
- The name and account number at the top of the reports are not stored.

## Limits
- A withdrawal, TCS or a fixed bank fee has not been seen in a real file. Such a row waits for the investor and the file cannot be added.
- The cost of a purchase still uses the reference rate, not the rate of the deposit that paid for it.
- Dollars left in the INDmoney balance are not shown as a holding.
