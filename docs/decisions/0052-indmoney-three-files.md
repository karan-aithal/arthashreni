# ADR-0052: US stocks from three INDmoney files alone

Status: Accepted by the investor, 2026-12-30. Changes no Part A invariant. Amends ADR-0050. Migration 0014.

## Context
ADR-0050 also needed a list of stocks, a list of splits and a separate fetch of old rates. The investor has only what INDmoney exports: the Trades Report, the Holdings Report and the US stocks tax report. Its Trades Report starts in May 2026, although the first purchase was in July 2024.

## Decision
- The US section of the Transactions page takes these three files and refuses any other. The order is trades, holdings, tax; a file that comes too early says so and cannot be added.
- **Stocks** are registered from the reports. The Trades Report gives a ticker; the Holdings Report then gives the name, once: the app cannot rename any other asset. A name with the word "ETF" or "Fund" is an ETF, any other a stock. The exchange is not in the files and stays empty. The country is that of the listing, US.
- **Splits.** When the Holdings Report has a whole multiple (or fraction) of the purchased units, to the last decimal, while the invested amount is unchanged, that is a split. It is added as a row of the preview for approval. Its date is not in the files, so the latest possible day is used: the next purchase, or the date of the report. More than one possible answer means none is used.
- **Earlier purchases.** Schedule FA of the tax report lists each one with its day, its rupee value and its value at the end of the year. The units and dollar cost missing per stock come from the Holdings Report. A stock is filled in only when the listed purchases explain its missing cost within 2%. The units are then divided by year-end value.
- **What is not explained is not filled in.** It is named in the preview, stays an open difference and blocks the monthly review until the investor resolves or accepts it.
- **Rates** from the first purchase on are fetched during the upload from the consented source `fbil_ref`. Only dates are sent.
- A Trades Report of the earlier years, uploaded later, is held back for the stocks and period filled in this way, so nothing counts twice. The form and the preview of the tax report therefore advise adding the earlier Trades Reports instead, where they can be had (2026-12-30).

## Limits
- For a filled-in stock the total units and dollar cost are INDmoney's own. How the units divide between its purchases is an estimate, which would matter for the gain when only a part is sold. Units are as they are today, after any split.
- The day of a split is the latest possible one, so the value between the real day and that day is not right.
- A stock of which some was sold is neither filled in nor checked for a split.
- Foreign companies listed in the US count as US in the allocation by country.
- Dividends in the tax report are not imported.
