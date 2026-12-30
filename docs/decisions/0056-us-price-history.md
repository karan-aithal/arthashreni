# ADR-0056: US price history and splits

Status: Accepted, 2026-12-31. The investor asked for a command that loads a year of US prices. Changes no Part A invariant. Extends ADR-0023 and ADR-0026.

## Context
The daily job asks Tiingo for the last 10 days, so falls from the peak, volatility and correlations of US holdings had almost no history. Two holdings were split within the year (DXJ 3 for 1 on 2026-10-09, SNDK 8 for 1 on 2026-11-20). Prices are stored as traded, so older closes would have shown these splits as falls of 67% and 88%.

## Decision
- **`market backfill-us [--from DATE]`** asks for one year by default, one request per ticker, with the consent, quota and checks of the daily job. Days already stored are skipped.
- **Stored closes stay as traded.** `price_series`, which feeds only statistics, divides the closes before a split by its factor. Holding values do not use it.
- **Only a split dated by the price source is used.** A split read from an INDmoney Holdings Report carries the date of that report, not of the split.
- **Jump check in a history load:** each day is judged against the day before it, even when that day is held for review. Otherwise one real move would hold every later day. The daily job is unchanged: it still compares with the last accepted price.

## Limits
- A wrong price inside the history holds two days: the wrong one, and the return to normal.
- Tiingo allows 50 requests an hour. With about 32 tickers, this command and the daily job must not run within the same hour.
- One refused ticker stops the whole load, as in the daily job. Nothing is stored then.
- Prices of Indian shares carry no split factor, so their splits are not adjusted.
- Dividends are not included: these are price falls, not total returns.
