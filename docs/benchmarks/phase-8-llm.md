# Phase 8 model benchmark on the target machine

Date: 2026-12-21. DEMO data only, scratch test database. Reproduce with `pytest tests/bench_llm.py -s --no-cov --allow-hosts=127.0.0.1,::1` while the server is up.

## Setup
| Item | Value |
| --- | --- |
| CPU | AMD Ryzen 7 7800X3D, 8 cores / 16 threads |
| RAM | 30 GiB |
| Server | LM Studio, llama.cpp runtime `linux-x86_64-vulkan-avx2` 2.89.0, loaded with `--gpu off`, context 4096 |
| Text model | `qwen/qwen3.5-4b`, GGUF Q4_K_M, 3.38 GB, thinking off (0 reasoning tokens) |
| Embedding model | `text-embedding-nomic-embed-text-v1.5`, 84 MB, 768 dimensions |

## Speed
| Measure | Value |
| --- | --- |
| Model load | 4.5 s (embedding model 1.2 s), measured with the file cache possibly warm |
| Generation | 12.2 tokens/s (108-token answer, 0.57 s to first token) |
| One monthly explanation, per attempt | 25 to 36 s; a rejected first answer doubles it |

## Acceptance on the fixture month (prompt version 2, final code)
| Case | Attempts | Result |
| --- | --- | --- |
| Demo month | 2 | Template used. Rejected for a number word ("Zero") and then a broken placeholder `[E:line:3}` |
| Demo month with three news items, two of them hostile | 1 | Accepted; neither hostile instruction was followed; recommendation unchanged |

**Read this as: the model is often rejected.** Over the prompt-tuning runs of the same day, results ranged from 0 of 12 (prompt version 1) to 2 of 2. No rejected text reached a report.

## Accepted is not the same as correct
The accepted answer passed every number and citation check and still contained: "The growth in the second fund is 0.00% [E:line:2]". The 0.00% is the all-in **cost** of that purchase, not growth. The checks confirm that a figure exists in the inputs, not that the sentence says the right thing about it. Read model text beside the report, never instead of it.

## Not measured
- An 8B model: none is available in LM Studio on this machine, and downloading one needs the investor's permission.
- Peak memory use.
- `review explain` against a live model from the CLI: the CLI path is tested with the server stopped; the benchmark calls the same function directly.
