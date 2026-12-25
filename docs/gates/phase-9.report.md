# Phase 9 gate report — Approval workflow and full UI

Date: 2026-12-25. Work is on branch `phase-9-approval-ui`, uncommitted. The agent stops here and waits for `docs/gates/phase-9.approved`; the agent never creates it.

## 1. Summary
- **Monthly report page:** shows the draft month; "Store this month for decision" freezes it as a recommendation. A stored month shows per line the evidence (resolved from stored data, every value with status and as-of), the decision history, and a form: Approve / Reject / Modify (new amount) / Defer, each with a required reason.
- **New pages:** Decisions (history), Plan (budgets, SIPs, reserves, IPS, personal context), Research (IPOs, news, claims). Data Quality now lists scheduled job runs.
- **Rules (ADR-0032):** APPROVE and MODIFY are final per line; the money of final decisions can never exceed the opening budget; reserve movements book the amount actually decided.
- **Notification:** the monthly job sends "review ready" (no figures) when the month is not yet stored. It does not store the month.
- **Approval executes nothing.**

## 2. Gate checklist
| Criterion | Result | Evidence |
| --- | --- | --- |
| A full demo month runs from ingestion to recorded approval | pass | `tests/test_phase9_gate.py`: monthly job, draft, store, DEFER, MODIFY, APPROVE-all |
| Approval executes nothing | pass | same test snapshots `transactions`, lots, `sip_mandates`, `ipo_applications` before and after: unchanged; import contracts forbid any broker module; web test allows only four write paths |
| Audit trail complete | pass | same test: every decision row has reason and time; history and evidence endpoints list them; `decisions` stays append-only |
| Writes need session and CSRF | pass | gate test: 401 and 403 cases refused |

| Deliverable | State |
| --- | --- |
| Recommendation page with evidence drill-down | done |
| Approve / Reject / Modify / Defer with reason | done (API, CLI `--amount`, UI) |
| Decision history | done; "feedback" beyond the reason text is not built |
| Remaining dashboard modules | done: Decisions, Plan, Research, job history |
| Notifications | done for review-ready; desktop channel only (earlier setting) |
| Monthly review job end to end | done, tested in the gate test |

## 3. `make verify` result
Unabridged: `docs/gates/phase-9.verify.log`. All steps passed (exit 0).
```
tests: 820 passed, 1 skipped (total coverage 97%)
web: lint / typecheck / tests (66 passed) / build: ok
mutation survivors (limit 10%): analytics 1.1%, ledger 1.2%, policy 1.7%, risk 0.1%, reports 0.0%, research 0.6%, ai 1.3%
```

## 4. Changes
- `migrations/versions/0008_decisions.py`: `decisions.modified_amount_inr` with CHECK; unique index, one APPROVE or MODIFY per line.
- `policy/store.py` `record_decision`: validation, advisory lock, budget rule, reserve booking. `review.py`: modified moves count in history. `cli_policy.py`: `--amount`.
- `api/review.py`: store, decisions, history, evidence. New `api/plan.py`: plan, research, jobs. `notify.py`, `jobs.py`: review-ready notice.
- Web: `lib/write.ts`, `components/Decide.tsx`, views Decisions, Plan, Research, Report, DataQuality; three new routes; form styles; tests `decide.test.tsx`, `readonly.test.ts`, `contract.test.tsx`; fixtures regenerated.
- Docs: ADR-0032, ADR index, data model, architecture, README.

## 5. Run commands
```
make migrate                 # applies 0008 (not yet applied to your real DB)
uv run arthashreni serve     # restart the API; the running one predates this code
cd apps/web && npm run build && npm run start
```
Open Monthly Report, read the draft, store it, then decide each line.

## 6. Decisions (ADR-0032; reversible, none touches Part A)
1. Two UI writes added, amending ADR-0028.
2. Storing a month is a deliberate click, not done by the job.
3. APPROVE and MODIFY are final; REJECT and DEFER can be revisited.
4. Budget enforced across decisions inside the database call.

## 7. Known limitations
- Not tried in a browser against your real data; contract and jsdom tests only. Keyboard and contrast checks remain manual.
- The model explanation (Phase 8) is not shown in the UI.
- No decision feedback beyond the reason text; no undo, only a later REJECT or DEFER on non-final lines.
- Notifications are the local desktop channel only.
- Earlier limitations stand.

## 8. Proposed next phase (Phase 10)
Not started. Per Part H, it follows after you create `docs/gates/phase-9.approved`.

**Reminders (investor action):** run `make migrate`, restart the API and web server, review the UI by keyboard, and decide whether to approve the gate.
