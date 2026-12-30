# ADR-0055: The newest FBIL rate from RBI's home page

Status: Accepted, 2026-12-31. The investor asked for the rates to be fetched automatically. Changes no Part A invariant. Extends ADR-0016.

## Context
The FBIL reference rate comes through the Frankfurter mirror and was a week old on 2026-12-30. FBIL's own public data ended on the same day as the mirror, so fetching it from FBIL directly gains nothing. RBI's home page printed the rate of 2026-12-30, with its date and FBIL named as the source.

## Decision
- **New source `rbi_fbil`**, in the daily job. It stores the rate as `FBIL_REF` with provider `rbi`, on the date the page prints. It needs its own consent. No personal data is sent.
- **`fbil_ref` stays**, for the history and for days on which the machine was off.
- **Strict reading.** The USD row, a date and "Source : FBIL" must all be present. Otherwise the run is quarantined and announced once. The date is never assumed to be today.
- Only the rate block is stored as the raw payload; the whole page is stored when its layout changed.

## Limits
- The page shows one day. A missed day is empty until the mirror has it, about a week later.
- It is a web page, not a data feed, so a redesign stops this source. The mirror and `market import-fx` remain.
- Both sources carry the same FBIL series. A difference between them on one day is kept, but not flagged as a conflict.
