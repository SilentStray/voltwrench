# Benchmarks

Numbers only — no manual content. Reproduce with `voltwrench eval evaluations/<suite>.yaml --out <file>`; each JSON report
records timestamp, git commit, OS, GPU, backend, model, embedding model and dataset revision.

## 2026-12-22 — Roadster Service Manual suite (20 cases)

| | Retrieval only (`--no-llm`) | Local LLM |
|---|---|---|
| Model | — | `hf.co/ggml-org/Qwen4-35B-A3B-GGUF:Q6_K` via Ollama |
| Embeddings | nomic-embed-text | nomic-embed-text |
| Hardware | i5-12600KF, 128 GB RAM, RTX 4060 Ti 16 GB (model ~74 % on CPU) | same |
| Dataset | 328 procedures (manual revision dated 2026-08-09), 656 sections, 468 specs | same |
| Cases passed | 20 / 20 | 20 / 20 |
| Release-blocking failures | 0 | 0 |
| Fabricated citations attempted by model | — | 0 |
| Ungrounded values attempted by model | — | 0 |
| Median latency | 0.21 s | 16.2 s (max 118 s; safety cases < 1.2 s, no model call) |

Ingestion: 328 pages imported in 13 s (no failures); embeddings for 656 sections in 35 s.

Not yet benchmarked: models that fit entirely in 16 GB VRAM (e.g. the 12–16 GB tier suggestions), other manuals,
CPU-only machines. The suite is small; passing it is not a claim of real-world infallibility.
