# Roadmap

Status markers: ✅ done and tested · 🟡 partial · ⬜ not started. A feature is ✅ only when its acceptance criteria pass.

## Phase 0 — Research & architecture ✅
✅ Environment discovery · ✅ source availability & terms review (2026-12-22) · ✅ existing-project review ·
✅ ADRs 0001–0008 · ✅ model evaluation design (`voltwrench eval`) · ✅ coverage strategy (manifests + catalog)

## Phase 1 — Functional foundation ✅ (v0.1.0)
✅ Vehicle garage with attribute provenance · ✅ manual import (HTML/PDF/text) with attestation · ✅ provenance DB +
revisions · ✅ hybrid search · ✅ local LLM (Ollama / OpenAI-compatible) · ✅ citation & value validation ·
✅ usable UI (diagnose flow, manuals, specs, repairs, KB, setup) · ✅ offline operation after download ·
✅ one real end-to-end workflow (Roadster brake/seat-belt/HV questions)

## Phase 2 — Vehicle coverage 🟡
✅ Manifests + downloader for Roadster, Model S (2012-2020, 2021+), Model X (2015-2020, 2021+), Model 3 (2017-2023,
2024+), Model Y (2020-2024, 2025+), Cybertruck · 🟡 only Roadster fully downloaded and evaluated (see COVERAGE.md) ·
⬜ evaluation suites for the other manuals · ⬜ manufacturing-revision / production-date filtering inside a
generation · ⬜ regional manuals (non en-US) · ⬜ Semi (no public documentation found)

## Phase 3 — Diagnostic intelligence 🟡
✅ exact code lookup with honest "not found" · ✅ repair projects with measurements and evidence rules ·
✅ NHTSA recalls (opt-in, cached) · 🟡 recall matching is keyword-based · ⬜ interactive diagnostic trees ·
⬜ Service Mode alert catalogue · ⬜ bulletins

## Phase 4 — Electrical & parts ⬜
⬜ Electrical Reference ingestion (JS application, different format) · ⬜ connector/circuit graph with diagram
references · ⬜ parts identification & supersessions (no permitted source yet)

## Phase 5 — Workshop ✅/🟡
✅ printable repair record · 🟡 cost tracking (field only) · ⬜ photos / screenshot analysis · ⬜ illustrations
download option (figures are referenced but not downloaded)

## Phase 6 — Release 🟡
✅ Windows standalone build script · ⬜ signed installer · ⬜ macOS/Linux packages · ✅ CI · ✅ published benchmarks
for several models (docs/benchmarks.md) · ✅ contribution & security docs

## Known limitations (v0.1.0)
* Ranking: some everyday phrasings still retrieve a neighbouring procedure first (e.g. "drive unit oil filter" →
  electric oil pump, which escalates to level 4 because its steps remove the drive unit). Errs on the safe side;
  the glossary (`retrieval/glossary.yaml`) is the place to fix such cases.
* Configuration labels are matched as text against the profile's trim/options; users must enter options such as
  "Sport Brakes" for configuration-specific procedures to be marked applicable (otherwise "uncertain").
* Generation must be chosen by the user; model year only *suggests* it.
* Pages without a variant label are treated as applying to every generation covered by that manual.
* RHD/LHD: only labels in titles are used; an unlabelled page that has an RHD sibling is not flagged.
* Lexical "support" of non-numeric claims is heuristic.
* Large local models on mid-range GPUs are slow (~50 s per answer with a 35B MoE on 16 GB VRAM); qwen3:14b
  answered all 52 evaluation questions in 15-20 s on the same card.
* Documentation conflicts are detected only for torque values with near-identical fastener wording.
