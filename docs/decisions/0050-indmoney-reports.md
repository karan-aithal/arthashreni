# ADR-0050: Reading the real INDmoney reports

Status: Accepted by the investor, 2026-12-30. Changes no Part A invariant. Closes the layout question of V15 for two reports.

## Context
The INDmoney parser was written against an invented layout. The reader was then written from the investor's real exports: Trades Report and Holdings Report (XLSX), Monthly Account Statement (PDF) and Tax Report (XLSX).

## Decision
- **Trades Report** gives the purchases and sales. Its rows must add up to the totals it prints (number of trades, bought, sold, commission), and quantity x price must equal the amount. Otherwise the file or the row is refused.
- **Only FILLED orders are read.** Any other status waits for the investor.
- **Rupee rate.** The report has none. The stored reference rate of the trade day is used (FBIL, else SBI TT buying) and named as such, never as `BROKER_ACTUAL`. A rate may be at most 5 days old. Without one the row is refused. Past rates are fetched on request, on the Transactions page or with `market backfill-fx --from DATE`. Only dates are sent.
- **The account** is the INDmoney one, set up from the first report. Another account cannot be chosen for these files.
- **New stocks** are registered from a CSV list, on the Transactions page or with `asset load`. The report names only tickers; the exchange and the kind of asset are not guessed. A ticker that is not registered is refused.
- **Holdings Report** gives units to reconcile with, on the date it prints. Its average cost is not imported.
- **Quantities** have 9 decimals in the report and 8 in the ledger. They are rounded on reading, so a repeated file is still recognised.
- **The monthly PDF is not read:** it rounds quantities to 2 decimals, which is useless for fractional shares.
- The sample layout stays for entries typed by hand.

## Limits
- The cost in rupees is an estimate: the bank's rate and transfer fees are not in these files.
- Splits are not in the reports. They are imported as corporate actions; a missing one shows as a reconciliation difference.
- Dividends and deposits are not read yet. Money sent to INDmoney goes to a balance first, so a bank payment (ADR-0048) usually stays "not in the portfolio" even after its trades are imported.
- The market price in the Holdings Report is not imported. Without a price source a US stock is listed at its cost and left out of the portfolio's value, which is then marked estimated.
- Sales have not been seen in a real file. The layout of a sale is assumed to match a purchase.
- US-listed ETFs of NYSE Arca are registered under XNYS, because the asset table knows only XNYS and XNAS for the US.
