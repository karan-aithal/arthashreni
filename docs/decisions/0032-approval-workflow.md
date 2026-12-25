# ADR-0032: Approval workflow in the web UI (Phase 9)

Status: Accepted, 2026-12-25 (agent default, reversible). Changes no Part A invariant. Amends ADR-0028.

## Context
Phase 9 asks for a recommendation page with evidence drill-down, Approve / Reject / Modify / Defer with a recorded reason, decision history, the remaining dashboard modules and a monthly review job that runs end to end. Approval only records a decision (A3.2).

## Decision
- **Two new writes from the UI**, both through `lib/write.ts` (session cookie plus CSRF token): `POST /review/store` stores the month on screen as a recommendation, and `POST /review/decisions` records a decision. Both amend ADR-0028. The web test allows only these paths (plus login and the AMFI button), so any further write needs another amendment. Neither writes a ledger row, a SIP mandate or an IPO application; the Phase 9 gate test snapshots those tables before and after a full month.
- **Storing is explicit.** The monthly job notifies that a review is ready but does not store it. The investor presses "Store this month for decision" after reading the draft, so a stored month is always one the investor chose to freeze.
- **Decisions per line.** A decision names one line, or none to cover every line that has no final decision (one row each). Reason is required (1 to 2000 characters). Decisions are append-only.
- **APPROVE and MODIFY are final.** A partial unique index allows one of them per line. REJECT and DEFER can be followed by a later decision.
- **MODIFY carries an amount** (`decisions.modified_amount_inr`, migration 0008, a CHECK allows it only on MODIFY). Only lines that move money can be modified.
- **Budget rule.** Under an advisory lock per recommendation, the money in final decisions of budget lines, with MODIFY counted at its modified amount, may not exceed the opening budget. Rejected and deferred lines free their money. Reserve transfers and uses are booked with the amount actually decided.
- **Evidence drill-down** (`GET /review/evidence`) resolves each cited id from stored data only: prices as known when the recommendation was stored, the IPS version, and the risk level with its signals. Every value stays a `Measured`.
- **Read-only additions:** `GET /decisions`, `GET /plan` (budgets, SIPs, reserves, IPS, personal context), `GET /research` (IPOs, news, claims) and `GET /jobs` (scheduled job history).

## Consequences
Run `make migrate` to add migration 0008. The CLI `review decide` keeps working and gains `--amount`. Approval stays a record: carrying out a decision is manual at the broker.
