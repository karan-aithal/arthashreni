# ADR-0031: Local LLM layer (Phase 8)

Status: Accepted, 2026-12-21 (model server chosen by the investor; the rest are agent defaults, reversible). Changes no Part A invariant.

## Model server: LM Studio or llama.cpp, not Ollama
The investor asked for llama.cpp / LM Studio. This replaces "Ollama" in the profile table (A2) and F5 of CLAUDE.md. The intent is unchanged: a local model, no cloud AI. Both serve the same OpenAI-style chat API, so `ai/client.py` covers both with `httpx` and no new dependency. Only `http` on a loopback address is accepted (A3.10), and proxy settings from the environment are ignored.

## Model
`qwen/qwen3.5-4b`, Q4_K_M (2.7 GB), already on this machine; Apache-2.0 according to the model publisher's repository listing and several third parties (V18). Run on CPU (`lms load ... --gpu off`). It "thinks" by default and then returns an empty answer within the token cap, so the client sends `reasoning_effort: "none"` (LM Studio) and `enable_thinking: false` (llama-server), and strips any `<think>` block.

## What is checked (`ai/verify.py`)
Every sentence cites a known evidence id. Placeholders must be known. Any literal number must equal a computed value at the precision written, with the same sign and percent-ness; number words, scale words (lakh, crore, "k") and other numeric characters are rejected. A rejection is regenerated once, then the template is used (F5). The model never gets the last word on numbers.

## Limits
The checks cover numbers and citations, **not meaning**. In a smoke test the model called the market risk level the investor's "risk profile"; labelling each fact fixed that case, but a cited sentence can still be wrong. Model text must therefore stay next to the template report, never replace it, and can never change a recommendation: import contracts stop every computing package from importing `ai`.

## Consequences
`ai` joins the no-float, coverage and mutation gates.

## Additions (rest of Phase 8)
- `assistant.py` is the only bridge: it runs after the decision, and import contracts stop computing and ingesting packages from importing it or `ai`.
- **Trade words.** Injected text can make a model say "sell everything" with no number and a valid citation. A sentence with a sell or buy word is rejected unless the recommendation itself has a `reduce` or `accumulate` line; "cancel", "panic" and "guaranteed" are always rejected. This is a word list, not an understanding of meaning.
- **Retrieval** covers stored news only. Vectors are `real[]` and cosine similarity is computed in SQL, so there is no extension and no vector store. A news item enters the prompt with its date and URL; numbers in it are not quotable.
- **Retry.** At temperature 0 the same prompt gives the same answer, so the one regeneration carries the rejection reasons.
- **Prompt version 2.** Version 1 showed an example id that is not in any payload; the model copied it and all 12 answers were rejected.
- Benchmark on the target machine: `docs/benchmarks/phase-8-llm.md`.
