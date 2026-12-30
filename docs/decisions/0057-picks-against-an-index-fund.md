# ADR-0057: US purchases against an index fund

Status: Accepted, 2026-12-31. The investor asked for a "My picks vs index" section on the Portfolio page. Changes no Part A invariant. Extends ADR-0024.

## Context
The S&P 500 benchmark of ADR-0024 needs an index series that no free source gives us, so US holdings had no comparison at all. The daily US prices do include VTI, a fund of the whole US market, because the investor holds it.

## Decision
- **Comparison:** each open purchase is set against the same dollars put in VTI at its close that day, or the last close up to 5 days before. Sold units leave with their share of the cost.
- **Left out, not guessed:** a purchase without a VTI close or without a price of the holding leaves both sides. The count is shown and the result is `estimated`.
- **As-of:** a result carries the date of the latest prices it uses. The older closes it rests on are settled and only pass on their quality.
- **Chip stocks:** a list of tickers in `analytics/picks.py`, kept by hand, because no free source of sectors is connected. It does not touch the theme or sector limits of the IPS.
- **Deposit costs:** GST from the ledger, and the rupees paid above the FBIL reference rate of each conversion day.
- **Information only.** The decision engine, the risk level and the monthly review do not read any of it.

## Limits
- Prices only: dividends of the holdings and of VTI are not counted.
- The cost includes trading fees; the same amount goes into VTI, without a fee of its own.
- Only shares still held are compared, so shares sold at a gain or a loss do not show.
- Purchases from before the stored VTI history are left out until `market backfill-us --from DATE` loads it.
- VTI prices are fetched only while VTI is held.
- Chip stocks inside funds are not counted.
