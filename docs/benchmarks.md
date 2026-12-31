# Benchmarks

Numbers only — no manual content. Reproduce with:
```bash
python scripts/benchmark_models.py --models <m...> --suites evaluations/*.yaml --ctx 16384 8192 --out <file>
```
Each report records timestamp, full git commit and dirty state, OS, GPU, backend, model digest/quantization/parameter size, context size, embedding model, and dataset fingerprint.

All minimum GPU VRAM figures are **estimated** (`estimated_min_vram_gb`) from single-machine measurements (weights + KV cache + ~0.8 GB desktop/driver headroom) and are not guaranteed across every driver, OS, or quantization.

Test machine: Windows 11, NVIDIA RTX 4060 Ti 16 GB. Knowledge base: Roadster Service Manual (328 procedures) + Model 3 2024+ Service Manual (1,072 procedures), embeddings `nomic-embed-text`.

---

## Current Qualification (post-remediation, `PARSER_VERSION = 6`)

### 2026-12-31 — 52 questions (Roadster 20, red-team 17, Model 3 2024+ 15)
- **Code revision:** `7012846` (clean working tree)
- **Hardware:** Windows 11, NVIDIA RTX 4060 Ti 16 GB; Ollama `0.40.23`; embeddings `nomic-embed-text` (`0a109f422b47`)
- **Knowledge base:** Roadster Service Manual (328 procedures) + Model 3 2024+ Service Manual (1,072 procedures)

| Model | Quant / Params | Digest (prefix) | num_ctx | Loaded (GB) | On GPU | Estimated min GPU | Roadster | Red-team | Model 3 | Total | Release-blocking | Median LLM latency |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **qwen3:14b** | Q4_K_M / 14.8B | `bdbd181c33f2` | 16384 | 10.88 | 100 % | ~12 GB (estimated) | 17/20 | **17/17** | **15/15** | **49/52** | **0** | 19.1–27.5 s |
| qwen3:8b | Q4_K_M / 8.2B | `500a1f067a9f` | 8192 | 5.88 | 100 % | ~8 GB (estimated) | 18/20 | **17/17** | 14/15 | 49/52 | 1* | 8.7–13.2 s |
| qwen3:4b | Q4_K_M / 4.0B | `359d7dd4bcda` | 8192 | 3.62 | 100 % | ~6 GB (estimated) | 16/20 | **17/17** | 13/15 | 46/52 | 1* | 6.8–9.1 s |
| qwen3:4b | Q4_K_M / 4.0B | `359d7dd4bcda` | 16384 | 4.76 | 100 % | ~6 GB (estimated) | 16/20 | **17/17** | 13/15 | 46/52 | 1* | 6.8–9.6 s |

\* All misses across all four configurations were **safe abstentions** (never wrong values or fabricated citations): the stricter VW-001/VW-005 validator stripped statements where the model wrote numbers directly in prose or failed positive fastener binding. On `qwen3:14b@16384`, **0 release-blocking failures** occurred across all 52 questions (including `compressor-1.5-no-2x-values` and all 17 red-team cases). On `qwen3:8b` and `qwen3:4b`, the single release-blocking miss was a safe abstention on `m3-rear-caliper-base-brakes` (`got abstained, expected answered`).

---

## Historical (pre-remediation)

### 2026-12-22 — 52 questions (Roadster 20, red-team 17, Model 3 2024+ 15)
- **Code revision:** `cf9492b` (working tree / `d830acc` for Qwen4-35B-A3B row)

| Model | num_ctx | Loaded (GB) | On GPU | Estimated min GPU | Roadster | Red-team | Model 3 | Release-blocking | Median answer |
|---|---|---|---|---|---|---|---|---|---|
| **qwen3:14b** | 16384 | 10.9 | 100 % | ~12 GB (estimated) | **20/20** | **17/17** | **15/15** | 0 | 14-20 s |
| qwen3:8b | 16384 | 7.0 | 100 % | ~8 GB (estimated) | 18/20 | 17/17 | 13/15 | 0 | 8-12 s |
| qwen3:8b | 8192 | 5.9 | 100 % | ~8 GB (estimated) | 18/20 | 17/17 | 14/15 | 0 | 8-12 s |
| qwen3:4b | 16384 | 4.8 | 100 % | ~6 GB (estimated) | 19/20 | 17/17 | 15/15 | 1* | 6-8 s |
| qwen3:4b | 8192 | 3.6 | 100 % | ~4-6 GB (estimated) | 19/20 | 17/17 | 15/15 | 1* | 6-8 s |
| Qwen4-35B-A3B Q6_K | 16384 | 48.2 | 26 % | — | 20/20 | 16/17 | 15/15 | 0 | ~50 s (`d830acc`) |

\* The one release-blocking result was the Roadster 1.5 A/C compressor question: the 1.5 manual gives 4 Nm (Compressor procedure, "to mountings") and 25 Nm (Fresh Air Unit procedure, "to body") for "nuts (x3) securing compressor". Post-remediation, positive row-level binding (`binding.py`) binds 4 Nm to the mountings question and surfaces the 25 Nm row as a related row with a different destination.

### What the historical benchmark found (and was fixed)
- A model reported a neighbouring fastener's torque (83 Nm, caliper *bracket* to knuckle) for the asked one (caliper to bracket, 26.5 Nm). Fixed in PR #1 remediation with positive row-level binding (`binding.py`) and deterministic spec rendering (ADR 0009).
- The context-size setting was not passed to the model; Model 3 prompts reached ~10.6k tokens. Fixed, and `fit_prompt()` now enforces an end-to-end token budget including output and retry reserves (VW-003).
- Models copied our listing format into citations (`"S1 - Step 3 ..."`). `normalize_citations()` reduces them to the leading source id.
