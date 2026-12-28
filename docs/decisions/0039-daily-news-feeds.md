# ADR-0039: Daily headlines from official news feeds

Status: Accepted, 2026-12-28 (requested and accepted by the investor). Changes no Part A invariant. Amends ADR-0030 item 4 (no news fetcher).

## Context
News came only from files saved by hand, because no feed's terms had been read (V36). The terms of RBI, SEBI and the US Federal Reserve were read on 2026-12-28; the quotes are in [phase7-source-check.md](../data-sources/phase7-source-check.md).

## Decision
- **Three feeds, fetched once a day** in the existing evening job: `rss_rbi` (press releases), `rss_sebi` (press releases and circulars) and `rss_fed` (monetary policy). Each needs its own entry in `ARTHA_CONSENTED_SOURCES`. The request says nothing about the portfolio.
- **Headline, link and date only.** No article text is stored, and the feed file is not kept, only its hash. SEBI allows direct links without permission but asks for permission to reproduce material, and RBI's page objects to caching. This departs from D3 (store raw payloads), so a past fetch cannot be replayed.
- **SEBI items under `/enforcement/` are left out.** They are mostly orders and recovery notices about private persons, some with their tax number.
- **Dates.** RBI's times name no zone and are read as IST. SEBI's own date format is read as written. Any other date without a zone is still rejected.
- **A failing feed never blocks the monthly review.** It is recorded and announced once, but nothing goes to the review queue, because a queued item blocks the review and news feeds no number. A feed with no usable item counts as failed, so a format change is noticed.
- News still never changes a figure, a risk level or a recommendation.

## Accepted risk
- **RBI:** the "caching" sentence stands under a heading about links from other websites. We read it as not covering a private reader on one computer, and keep only headlines and links. RBI has not confirmed this. To stop, remove `rss_rbi` from the consent list.
- **SEBI:** we treat a stored headline as part of a link, not as reproduction.

## Limits
- News published and dropped from a feed between two fetches is missed. If the computer is off for days, older items may be gone.
- An enforcement action that matters to a held company is not shown, since that whole section is left out.
- Headlines are not matched to holdings.
- PIB, NSE and every other feed stay a manual import (`news import`).

## Consequences
No migration and no new dependency. The Data Quality page lists the three feeds with their state; one is `stale` after three days without a successful fetch.
