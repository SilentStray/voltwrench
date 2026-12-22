# Changelog

## Unreleased
- Fastener-relation check: a value is rejected when the manual gives it for a different attachment
  ("caliper bracket to knuckle" vs "caliper to bracket"); answers show the manual row each value comes from.
- Values must name the part they belong to; decorated citations ("S1 - Step 3 ...") normalised to source ids.
- Context size is now applied to the model; sources are fitted to the context budget whole, never cut.
- Model-chosen context size per hardware tier (6 GB / 8 GB / 12-16 GB), measured; see docs/benchmarks.md.
- Documentation conflicts (same fastener description, same configuration, different values) are surfaced.
- Model 3 2024+ manual evaluated (15 questions) alongside the Roadster and red-team suites.

## 0.1.0 — unreleased
First working vertical slice: standalone Windows program, in-app manual downloader (user-initiated), structure-
preserving ingestion, hybrid retrieval with applicability and cross-references, local LLM with deterministic
validation, safety levels and refusals, diagnose flow, repair projects, specs lookup, NHTSA recalls (opt-in),
knowledge-base dashboard, evaluation harness, Roadster evaluation suite.
