# ADR 0009: LLM Never Writes Values; Deterministic Specification Rendering

- **Status:** Accepted (2026-12-26, PR #1 remediation for VW-001 & VW-005)
- **Supersedes / Extends:** [ADR 0005](0005-validation-over-trust.md)

## Context
During independent review of PR #1 (findings VW-001 and VW-005), string-based post-hoc grounding of LLM-written numeric values was found insufficient:
1. A model could write a real torque value from a neighboring fastener in the same procedure, passing numeric-presence checks while attaching the value to the wrong part.
2. Model-written quotes could be fabricated or misaligned with the actual specification row.
3. Unaudited fields (`summary`, `next_steps`, `missing_information`) could still leak unverified values or codes.

## Decision
1. **Values are never written by the LLM.** `citations/validate.py` rejects any model-written text field (`summary`, `statements`, `next_steps`, `missing_information`) that contains numbers with units or vehicle/part identifiers (unless echoed from the user's question).
2. **Positive row-level binding (`assistant/binding.py`).** Ingestion (`PARSER_VERSION = 6`) stores structured specification records (`spec_key`, `clause`, `fastener`, `component`, `destination`, `positions`, `stage`, `stage_count`, `value_group`). `resolve()` deterministically binds records to the user's question and produces a `Resolution` (`verified | ambiguous | conflict | unbound | not_applicable_question`) without requiring an LLM.
3. **Reference by key only.** The LLM may attach documented values to a `documented_fact` statement only by citing the record's `spec_key`. Validation verifies the key exists, belongs to a cited source, and positively binds to the statement's part description.
4. **Deterministic rendering, no model quotes.** The UI (`AnswerView.tsx`) renders values directly from stored specification records, labels AI-authored prose explicitly ("AI summary", "AI wording", "AI suggestion"), and never displays model-generated quotes as evidence.

## Consequences
- Eliminates numeric hallucination and cross-fastener value transfer in model prose.
- Deterministic specification lookup works even with `--no-llm` or when no local model is running.
- Models that ignore the no-numbers rule trigger validation removal and a single bounded corrective retry (VW-003).
