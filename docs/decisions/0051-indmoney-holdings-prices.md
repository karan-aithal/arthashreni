# ADR-0051: US stock prices from the INDmoney Holdings Report

Status: Accepted by the investor, 2026-12-30. Changes no Part A invariant. Amends ADR-0050.

## Context
No source of US prices is set up, so imported US stocks had no current value. D1 names the price on the INDmoney statement as the fallback. The Holdings Report prints a market price for every stock.

## Decision
- Adding a Holdings Report to the ledger also saves its market prices, for the date the report prints, under the source `indmoney_stmt` with price type `STATEMENT`. The preview shows them and says so. Nothing is fetched.
- They are always `estimated`: the report does not say at what time of day a price was taken.
- Quantity x price must equal the market value the report prints, or the row is refused.
- They pass the same checks as fetched prices: an impossible value or an unexplained jump is quarantined, and a price that differs from a trade of the same day is flagged.
- They become `stale` by the normal rule when a newer trading day has passed without a new report.
- A price from before a split or bonus is never used after it, for any source: the value is `missing` with the reason until a newer price arrives.

## Limits
- The value is only as recent as the last uploaded report.
- Two reports of the same date: a holding that is already saved is skipped, and its price with it.
- If a price API is added later, its close and a statement price of the same day are both kept, and the one saved last is used.
