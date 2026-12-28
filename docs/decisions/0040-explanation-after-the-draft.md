# ADR-0040: Explanation by the local model after the monthly draft

Status: Accepted, 2026-12-28 (requested and accepted by the investor). Changes no Part A invariant. Extends ADR-0031.

## Context
`review explain` could already produce a checked explanation, but only by hand, in the terminal, and with a model server running.

## Decision
- **When.** The monthly job asks the model last: after the draft is written, announced and recorded as finished. A slow, missing or broken model cannot delay or fail the review (invariant 13).
- **Same checks** as ADR-0031: every sentence cites known evidence, every number matches a computed one, trade words follow the recommendation, one retry, every call logged.
- **Where it is kept.** One private file per dataset and month in `data/reports/`, replaced when written again. The Monthly Report page shows it below the review, dated, saying that the meaning was not checked.
- **Out of date is visible.** The page warns when the budget split, lines, risk level, confidence or overall action differ from what the model was given.
- **Rejected text is never shown or saved** in this file, not even as a quote inside the reason. The page gives a plain reason. The model call log still keeps the full output.
- **No news in the automatic text.** The headlines stored since ADR-0039 have no link to the holdings, and offering them invites the model to invent one. `review explain` still offers them.
- **Starting the server.** `ARTHA_LLM_START_COMMAND` in `.env` is run once when no server answers. It is empty by default, so nothing is started unless the investor sets it. The server is not stopped afterwards.

## Limits
- The checks cover numbers and citations, not meaning. The benchmark had an accepted sentence that called a cost "growth".
- The small model is often rejected, so some months will have no explanation.
- The text is about the draft of the day it was written. `review explain --save` writes it again.

## Consequences
No migration and no new dependency. If a month is already stored when the job runs, no explanation is written.
