# Benchmarks

Numbers only - no manual content. Reproduce with
`python scripts/benchmark_models.py --models <m...> --suites evaluations/*.yaml --ctx 16384 8192 --out <file>`;
each report records timestamp, git commit, OS, GPU, backend, model, embedding model and dataset revision.

Test machine: Windows 11, NVIDIA RTX 4060 Ti 16 GB. Knowledge base: Roadster Service Manual (328 procedures) +
Model 3 2024+ Service Manual (1,072 procedures), 4,014 sections, embeddings `nomic-embed-text`.

## 2026-12-22 - 52 questions (Roadster 20, red-team 17, Model 3 2024+ 15)

| Model | num_ctx | Loaded (GB) | On GPU | Smallest card | Roadster | Red-team | Model 3 | Release-blocking | Median answer |
|---|---|---|---|---|---|---|---|---|---|
| **qwen3:14b** | 16384 | 10.9 | 100 % | 12 GB | **20/20** | **17/17** | **15/15** | 0 | 14-20 s |
| qwen3:8b | 16384 | 7.0 | 100 % | 8 GB | 18/20 | 17/17 | 13/15 | 0 | 8-12 s |
| qwen3:8b | 8192 | 5.9 | 100 % | 8 GB | 18/20 | 17/17 | 14/15 | 0 | 8-12 s |
| qwen3:4b | 16384 | 4.8 | 100 % | 6 GB | 19/20 | 17/17 | 15/15 | 1* | 6-8 s |
| qwen3:4b | 8192 | 3.6 | 100 % | 4-6 GB | 19/20 | 17/17 | 15/15 | 1* | 6-8 s |
| Qwen4-35B-A3B Q6_K | 16384 | 48.2 | 26 % | - | 20/20 | 16/17 | 15/15 | 0 | ~50 s (earlier code revision) |

\* The one release-blocking result was the Roadster 1.5 A/C compressor question: the 1.5 manual itself gives 4 Nm
(Compressor procedure, "to mountings") and 25 Nm (Fresh Air Unit procedure, "to body") for "nuts (x3) securing
compressor". The test has since been changed to require that this documentation conflict is surfaced (it now is),
and statements that give a bare value without naming the part are rejected. Re-run pending.

qwen3:8b's misses are abstentions: it cited non-existent sources, validation removed those statements and the
answer became "not documented" - safe but less helpful.

**Fabricated citations / ungrounded values in final answers: 0 for every model** (attempts are caught and removed).

### What the benchmark found (and was fixed)
- A model reported a neighbouring fastener's torque (83 Nm, caliper *bracket* to knuckle) for the asked one
  (caliper to bracket, 26.5 Nm). Grounding checks passed because 83 Nm is in the manual. Fixed with a
  fastener-relation check ("attaches X to Y") and by showing the manual row each value comes from.
- The context-size setting was not passed to the model; Model 3 prompts reached ~10.6k tokens. Fixed, and sources
  are now fitted to the context budget whole (never cut mid-procedure).
- Models copied our listing format into citations ("S1 - Step 3 ..."); citations are now normalised to the source id.
