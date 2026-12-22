# ADR-0005: Deterministic answer validation instead of trusting the model

Status: accepted

**Decision.** The model returns typed JSON statements with source ids. Code removes statements that cite unknown
sources or contain values/identifiers not literally present in the cited source. Warnings are copied, never
generated. Level-4 topics bypass the model entirely.
**Why.** Prompting alone cannot guarantee that a torque value is real. String-level grounding is strict (it rejects
paraphrased numbers such as converted units), which is the intended trade-off for critical specifications.
**Limit.** Lexical support of non-numeric claims is a heuristic (flagged, not removed).
