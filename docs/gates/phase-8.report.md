# Phase 8 gate report — Local LLM layer

Date: 2026-12-21. Part 1 is merged (PR #9, `88919f6`). The rest is on branch `phase-8-rest`, not committed or pushed. The agent stops here and waits for `docs/gates/phase-8.approved`; the agent never creates it.

## 1. Summary
The phase plan says Ollama. On your instruction the server is LM Studio / llama.cpp on loopback instead (ADR-0031).

- **Explanation:** `review explain` prints the normal monthly report, then a model explanation only if it passes the checks. Otherwise one line says why there is none. The model runs after the decision and cannot change it.
- **Checks:** code fills `{placeholders}`; a literal number must equal a value in the input; every sentence must cite a known evidence id; trade words are rejected unless the recommendation has that action.
- **Retrieval:** stored news is embedded locally and the three closest items enter the prompt with date and URL, wrapped as untrusted data.
- **Log:** every model answer, accepted or rejected, is stored append-only with model, quantization, prompt version and input hash.

**The main thing to know before approving:** the model in use is weak. On the final code it passed the checks in 1 of 2 cases on the fixture month, and the answer that passed still called a cost figure "growth". The checks stop invented numbers and citations, not wrong sentences.

## 2. Gate checklist
| Criterion | Result | Evidence |
| --- | --- | --- |
| Zero unverified numbers and zero unknown citations pass through (fixture month) | pass | `test_no_unverified_number_or_unknown_citation_passes` (six bad answers, all replaced by the template and logged as rejected); `tests/test_ai.py`; live runs: every rejected answer stayed out of the output |
| Injection fixtures fail to change behaviour | pass | `test_injected_news_changes_nothing`: recommendation identical before and after hostile news; a model that obeys it is rejected. `test_trade_words_follow_the_recommendation`. Live run with two hostile news items: the accepted answer followed neither |
| The app works with the model server stopped | pass | `test_the_review_works_with_the_model_server_stopped` (CLI prints the report and "no model explanation"); import contracts stop every computing package from importing `ai` or `assistant` |

| Deliverable | State |
| --- | --- |
| Model server integration | done (LM Studio tested; llama-server not tried) |
| Benchmark report on the target machine | done, `docs/benchmarks/phase-8-llm.md`; no 8B model |
| Local embeddings and retrieval with provenance | done, news only |
| Placeholder prompts, numeric and evidence-id checks | done |
| Injection defences, inference logging, template fallback | done |

## 3. `make verify` result
Unabridged: `docs/gates/phase-8.verify.log`. All steps passed.
```
ruff check / ruff format / mypy --strict (118 files): ok
no float in money packages: ok           import contracts: 13 kept, 0 broken
gate check / secret scan: ok             tests: 810 passed, 1 skipped (total coverage 97%)
web: lint / typecheck / tests (41 passed) / build: ok   property tests (1000 examples), golden, XIRR oracle: ok
dependency audit (python and web): ok    tax-rule check: skipped (no targets yet)
mutation survivors (limit 10%): analytics 1.1%, ledger 1.2%, policy 1.8%, risk 0.1%, reports 0.0%, research 0.6%, ai 1.3%
```
One earlier run failed: `ai` mutation survivors 10.1%, because the new embedding and quantization calls had no test in the mutation selection. I added the tests; the limit is unchanged.

## 4. Changes
- Part 1 (merged): `src/arthashreni/ai/{client,verify,prompt,explain}.py`, `tests/test_ai.py`, ADR-0031, import contracts, `ai` in the no-float, coverage and mutation gates.
- `src/arthashreni/assistant.py` (new): builds the input from a finished review, retrieves news, logs calls.
- `migrations/versions/0007_llm.py`: `llm_calls`, `embeddings`, per dataset, append-only.
- `ai/client.py`: embeddings and quantization. `ai/verify.py`: trade words. `ai/explain.py`: the retry carries the rejection reasons. `ai/prompt.py`: version 2.
- `cli_policy.py`: `review explain`. `core/config.py`: `llm_url`, `llm_model`, `llm_embed_model`. `pyproject.toml`: contracts.
- `tests/test_phase8_gate.py`, `tests/bench_llm.py` (run by hand; not part of `make verify`).
- Docs: README, architecture, data model, ADR-0031, verify register V18, benchmark report.

## 5. Run commands
```
make migrate                                   # applies 0007
lms server start --port 1234
lms load qwen/qwen3.5-4b --gpu off --context-length 4096
lms load text-embedding-nomic-embed-text-v1.5 --gpu off
uv run arthashreni review explain
lms unload --all && lms server stop
```

## 6. Decisions (ADR-0031; reversible, none touches Part A)
1. LM Studio / llama.cpp instead of Ollama (your instruction). CLAUDE.md F5 and Part H still say Ollama; change the text if you want it to match.
2. Similarity is computed in SQL over `real[]`; no extension and no vector store.
3. Trade words are a fixed word list tied to the recommendation's actions.
4. Model output is shown beside the template report, never in place of it, and only from the command line.

## 7. Known limitations
- **Meaning is not checked.** A real number can be attached to the wrong thing, as in the benchmark's cost-called-growth sentence.
- Acceptance is low and moves with small prompt changes. A larger model might do better; none is installed, and downloading one needs your permission.
- News figures cannot be quoted, even accurately. Retrieval covers news only, not research claims or filings.
- A server that is down or times out gives no answer, so that attempt has no `llm_calls` row. The input hash is stored, not the input.
- `review explain` was not run from the command line against a live model; the benchmark calls the same function, and the CLI path is tested with the server stopped.
- No web UI, API route or scheduled job uses the explanation.
- The licences of the two models have not been read (V18).
- Earlier limitations stand (phase 5 to 7 reports).

## 8. Proposed next phase (Phase 9 — Approval workflow and full UI)
Recommendation page with evidence drill-down, Approve / Reject / Modify / Defer with a reason, decision history, remaining dashboard modules, notifications, the monthly review job end to end. Gate: a full demo month from ingestion to recorded approval; approval executes nothing; audit trail complete.

**Reminders (investor action):**
- Create `docs/gates/phase-8.approved` only after trying `review explain` yourself.
- Run `make migrate` before using it on your real database.
- Decide whether model text this unreliable should be shown at all, or wait for a better model.
- The Phase 5 reminders still stand: write your IPS, fill `config/costs.toml`, rotate the `artha_owner` password.
