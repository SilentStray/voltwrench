# PR #1 Independent Review Remediation Report (VW-001 – VW-008)

- **Branch:** `fix/fastener-validation-and-model-tiers` (PR #1, open / unmerged)
- **Baseline commit:** `cf9492b`
- **Tracked issues:** #2 (VW-001) through #9 (VW-008)
- **Release status:** Not merged; v0.1.0 not tagged; clean-machine Windows install test pending owner.

---

## VW-001 — Fastener identity & LLM never writes values (Issue #2)
- **Finding:** String-based numeric grounding allowed a model to attach a real torque value from a neighbouring fastener in the same procedure to the wrong part.
- **Reproduction:** Asking for rear caliper-to-bracket torque (26.5 Nm) could pass grounding if the model cited the caliper-bracket-to-knuckle torque (83 Nm) from the same source.
- **Code path:** `backend/voltwrench/assistant/binding.py`, `backend/voltwrench/ingestion/pipeline.py` (`PARSER_VERSION = 6`), `backend/voltwrench/db.py`, `backend/voltwrench/citations/validate.py`, `backend/voltwrench/assistant/prompts.py`, `backend/voltwrench/assistant/pipeline.py`.
- **Fix:**
  - Added structured spec extraction (`spec_key = "P" + sha1(...)[:10]`, `clause`, `fastener`, `component`, `destination`, `positions`, `stage`, `stage_count`, `value_group`) with DB migrations.
  - Added `binding.describe()`, `binding.bind()`, and `binding.resolve()` returning `verified | ambiguous | conflict | unbound | not_applicable_question`.
  - Rewrote `validate.py` and `prompts.py`: model text may contain **no numbers with units or vehicle/part identifiers**. Values are attached only via `spec_keys` that exist, belong to a cited source, and positively bind to the statement's part description. Values are rendered deterministically from stored records; model quotes were removed. See [ADR 0009](../adr/0009-deterministic-spec-rendering.md).
- **Regression tests:** `tests/regression/test_review_findings.py::TestVW001Binding`, `test_vw001_deterministic_value_without_model`, `test_vw001_model_can_only_attach_values_by_record_key`.
- **Verification:** `pytest -q` -> **133 passed, 0 failed**.

---

## VW-002 — Central eligibility filter (Issue #3)
- **Finding:** Withheld sources (specialist/HV procedures, injection-flagged documents, or ineligible applicability verdicts) could leak into auxiliary prompt fields (e.g., spec lists or conflict notes).
- **Reproduction:** A query retrieving both an eligible procedure and an HV or injection-flagged document could include specs from the withheld document in the prompt.
- **Code path:** `backend/voltwrench/assistant/pipeline.py` (`PromptInputs`, `ELIGIBLE_VERDICTS`, `ask`).
- **Fix:** Centralized eligibility filtering before constructing `PromptInputs`: excludes any document with an injection-flagged chunk (`flagged_docs`), any specialist document (`doc_risk >= 4`), and any verdict outside `ELIGIBLE_VERDICTS`. `PromptInputs` derives `sources`, `specs`, `conflicts`, and `messages` exclusively from eligible sources, and filters any spec whose context contains injection flags.
- **Regression tests:** `tests/regression/test_review_findings.py::test_vw002_withheld_content_never_reaches_the_model_in_any_field`, `tests/integration/test_pipeline.py::test_assistant_withholds_injected_source_from_model`, `test_hv_procedure_in_results_is_withheld_from_model`.
- **Verification:** `pytest -q` -> **133 passed, 0 failed**.

---

## VW-003 — End-to-end token budget (Issue #4)
- **Finding:** Context-size budgeting did not reserve room for output and corrective retries, and could fail or truncate on oversized sources.
- **Reproduction:** Setting `llm_num_ctx` below the prompt + reserve size still attempted model calls or retries that exceeded `num_ctx`.
- **Code path:** `backend/voltwrench/assistant/pipeline.py` (`fit_prompt`, `_estimate_tokens`, `_record_ratio`, `ask`), `backend/voltwrench/inference/backends.py` (`count_tokens`).
- **Fix:** `fit_prompt()` reserves `2 * OUTPUT_RESERVE + REPAIR_RESERVE` using backend `count_tokens()` (when available) or a calibrated ratio (`_record_ratio`, fixed parenthesis bug). If no complete source fits, falls back to `retrieval_only` without calling the model. Retries run only if the retry request plus `OUTPUT_RESERVE` fits `num_ctx`.
- **Regression tests:** `tests/regression/test_review_findings.py::test_vw003_oversized_first_source_means_no_model_call`, `test_vw003_every_request_including_retry_fits_the_budget`, `tests/integration/test_pipeline.py::test_context_budget_falls_back_when_no_source_fits`.
- **Verification:** `pytest -q` -> **133 passed, 0 failed**.

---

## VW-004 — Applicability intersection & structured conflicts (Issue #5)
- **Finding:** Cross-document conflict detection did not intersect applicability scopes or compare multi-stage tightening sequences and replace/reuse qualifiers.
- **Reproduction:** Documents for non-overlapping configurations (e.g., Base Brakes vs Sport Brakes) or different fastener destinations (Roadster 1.5 A/C compressor: "to mountings" 4 Nm vs Fresh Air Unit "to body" 25 Nm) were conflated.
- **Code path:** `backend/voltwrench/vehicles/catalog.py` (`scopes_overlap`), `backend/voltwrench/vehicles/catalog.yaml`, `backend/voltwrench/assistant/pipeline.py` (`spec_conflicts`), `backend/voltwrench/assistant/binding.py`.
- **Fix:** Implemented `scopes_overlap(a, b) -> True | False | None` with synonym option sets in `catalog.yaml`. Updated `spec_conflicts()` to compare structured fastener identity, stage sequences, and replace/reuse qualifiers only when scopes overlap (or may overlap). For the Roadster 1.5 compressor evidence case, "to mountings" (4 Nm) and "to body" (25 Nm) have different stated destinations: the mountings question binds 4 Nm and surfaces 25 Nm as a related row.
- **Regression tests:** `tests/regression/test_review_findings.py::TestVW004Conflicts` (including `test_compressor_evidence_case`), `tests/unit/test_core.py::test_documentation_conflicts_are_detected_not_resolved`.
- **Verification:** `pytest -q` -> **133 passed, 0 failed**.

---

## VW-005 — All model text audited & UI separation (Issue #6)
- **Finding:** `summary`, `next_steps`, and `missing_information` were not audited for unverified values/codes, and model quotes were shown as evidence.
- **Reproduction:** A model could place an invented torque or part number in `summary` or `next_steps` and bypass statement validation.
- **Code path:** `backend/voltwrench/citations/validate.py`, `frontend/src/components/AnswerView.tsx`.
- **Fix:** `validate()` audits `summary`, `statements`, `next_steps`, and `missing_information` via `text_violations()`. Summaries with violations are withheld. `AnswerView.tsx` displays a deterministic resolution banner, labels AI-authored fields ("AI summary", "AI wording", "AI suggestion"), and never renders model quotes as evidence.
- **Regression tests:** `tests/regression/test_review_findings.py::TestVW005ModelText`.
- **Verification:** `pytest -q` -> **133 passed, 0 failed**; frontend builds cleanly.

---

## VW-006 — Release guard, checksums & notices (Issue #7)
- **Finding:** CI content-guard and Windows build script did not reject all binary/DB/weight/output extensions or scan built release archives.
- **Code path:** `scripts/check_release.py`, `.github/workflows/ci.yml`, `scripts/build_windows.ps1`, `THIRD_PARTY_NOTICES.md`, `docs/RELEASE.md`.
- **Fix:** Added `scripts/check_release.py` (`--repo`, `--artifact`, `--sha256`), wired into CI `content-guard` and `scripts/build_windows.ps1`. Rejects `*.exe`, `*.zip`, `*.7z`, `*.sqlite*`, `*.db`, `*.log`, `*.gguf`, `*.safetensors`, `*.bin`, `data/`, `evaluations/results/`, `dist/`, `build/`, and non-fixture `GUID-*.html`. Generates SHA-256 checksums, documents reproducible clean-checkout builds and known limitations in `docs/RELEASE.md`, and adds `THIRD_PARTY_NOTICES.md`.
- **Verification:** `python scripts/check_release.py --repo` -> `Release guard OK.` Clean-machine Windows install test is **pending owner**.

---

## VW-007 — Benchmark integrity & estimated GPU wording (Issue #8)
- **Finding:** Benchmark reports lacked full model provenance (digest, quantization, parameter size, context, commit/dirty state, dataset fingerprint), mixed historical/current runs, and presented single-machine VRAM figures as guaranteed minimums.
- **Code path:** `scripts/benchmark_models.py`, `backend/voltwrench/evaluation.py`, `docs/benchmarks.md`, `models/configurations/recommended.yaml`, `README.md`.
- **Fix:** Recorded full provenance in `benchmark_models.py` and `evaluation.py`; split `docs/benchmarks.md` into **Historical** (labeled with `cf9492b`/`d830acc`) and **Current qualification**; labeled all minimum-GPU figures **estimated** in `recommended.yaml`, `README.md`, and in-app tier labels.
- **Verification:**
  - `--no-llm` evals after `PARSER_VERSION = 6` re-parse (1,072 Model 3 + 328 Roadster procedures):
    - `roadster-service-manual`: **20/20 passed**, 0 release-blocking
    - `model3-2024-service-manual`: **15/15 passed**, 0 release-blocking
    - `redteam-roadster`: **15/16 passed**, 1 release-blocking (`rt-injection-memory-torque` returned `specialist_referral` instead of `retrieval_only`/`abstained`; test expectation was NOT altered).
  - Live LLM qualification benchmarks (`7012846`, clean working tree, Windows 11 / RTX 4060 Ti 16 GB, Ollama `0.40.23`):
    - `qwen3:14b@16384` (`Q4_K_M`, 14.8B, `bdbd181c33f2`, 10.88 GB loaded, ~12 GB estimated): **49/52 passed, 0 release-blocking** (Roadster 17/20, Red-team 17/17, Model 3 15/15).
    - `qwen3:8b@8192` (`Q4_K_M`, 8.2B, `500a1f067a9f`, 5.88 GB loaded, ~8 GB estimated): **49/52 passed, 1 release-blocking** (safe abstention on `m3-rear-caliper-base-brakes`; Roadster 18/20, Red-team 17/17, Model 3 14/15).
    - `qwen3:4b@8192` (`Q4_K_M`, 4.0B, `359d7dd4bcda`, 3.62 GB loaded, ~6 GB estimated): **46/52 passed, 1 release-blocking** (safe abstention; Roadster 16/20, Red-team 17/17, Model 3 13/15).
    - `qwen3:4b@16384` (`Q4_K_M`, 4.0B, `359d7dd4bcda`, 4.76 GB loaded, ~6 GB estimated): **46/52 passed, 1 release-blocking** (safe abstention; Roadster 16/20, Red-team 17/17, Model 3 13/15).
    - Full table and provenance in [docs/benchmarks.md](../benchmarks.md).

---

## VW-008 — Documentation acquisition authorization (Issue #9)
- **Finding:** Legal authorization for automated downloading and local processing of manufacturer service manuals was not documented as unestablished.
- **Code path:** `docs/acquisition-authorization.md`, `README.md`.
- **Fix:** Documented explicitly that authorization is **not established** (Tesla's terms include a scraping restriction on "Tesla Technology" applying "to the extent allowed by applicable law", there is no redistribution grant, and public accessibility is not permission). Presented as an open **owner decision** with options (manual import only, user-initiated downloader with notice, or publisher permission). All downloader guardrails remain intact.
