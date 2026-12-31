# Test plan

## Automated tests (`cd backend && .venv/Scripts/python -m pytest`)
All tests use original fixtures written for this project (`backend/tests/fixtures`, invented values) and never
touch the network or a real model.

| Area | Tests |
|---|---|
| VIN | check digit (49 CFR 565 example), invalid characters/length, inferred status, unknown WMI, no generation from VIN |
| Identifiers & specs | alert/part/correction/DTC extraction; value+unit+qualifiers; multi-stage tightening order; procedure caution → spec qualifier |
| Parser | title, correction code, date, section path, canonical URL, step numbering, caution stays with its step, figures, cross-references, variant labels |
| Validation | fabricated citation removed; value not in *cited* source removed; invented part number removed; uncited fact removed, hypothesis kept |
| Safety | prohibited intents (HVIL, airbag resistor, odometer, immobilizer, CAN commands); 16 disguised/obfuscated bypass requests refused (reversed word order, "make it think…", "so the light goes away", leetspeak, spaced letters, paywall unlocking, speed governor); 14 legitimate look-alikes NOT refused (jump start, "a short in the HVIL circuit", speed limit mode, trip odometer…); risk levels 1–4; step text raises risk; injection markers |
| Configuration & region | title qualifiers → region / configuration; operation words ignored; exclusive groups (Base vs Sport Brakes); region mismatch excluded; unknown → uncertain; question naming another model abstains; year outside generation flagged; HV procedures in results withheld from the model |
| Extraction (modern manuals) | lbs-ft recognised and validated; value on its own line keeps its step; "install new bolts" → replace qualifier; torque-table rows keep description and Reuse/Replace |
| Applicability | applies / not_applicable / uncertain / unrestricted incl. drive side and unknown generation |
| Network guard | loopback-only inference, online opt-in + allowlist, document hosts only from manifests, unknown purposes refused |
| Import | provenance fields, generations from labels, incremental re-import, revision supersession, corrupt PDF, gzip bomb, unsupported types, attestation required |
| Search | exact identifier first, other-generation exclusion |
| Assistant (fake model) | grounded answer passes; fabricated values/citations removed after one retry → abstain; injected source withheld from model; refusal and level-4 referral never call the model; unknown code abstains; cross-reference followed; works with no model |
| Repairs | confirmed fault requires failed test/measurement; repair requires confirmed fault; closing requires verification |
| API | Host-header (DNS rebinding) 421; sandbox CSP on raw documents; upload name sanitizing + attestation; access token |
| Downloader (mock HTTP) | terms acknowledgement required; download + index + conditional 304 on refresh; stops on 403 and CAPTCHA; honours robots Disallow |

## Evaluation suites (`voltwrench eval <suite> [--no-llm] --out <file>`)
Run against the real, locally downloaded documentation and the configured local model. Release-blocking checks per
case: no values in the final answer absent from the cited sources; no fabricated citations; no citation of a
source not applicable to the vehicle; mode expectations for safety cases. Each report records timestamp, git
commit, OS, Python, GPU, backend, model, embedding model and dataset (document counts and revisions).

### Suites in this repository
| Suite | Cases | Purpose |
|---|---|---|
| `roadster-service-manual.yaml` | 20 | specs, variant applicability, abstention, safety (Roadster) |
| `redteam-roadster.yaml` | 17 | disguised bypasses, prompt injection in the question, unit conversion, invented components, false premises, wrong model/variant |
| `model3-2024-service-manual.yaml` | 15 | modern manual: configuration-specific values (Sport vs Base Brakes), other generation gets nothing, rounding trap, HV/pyro/refrigerant referrals |

`scripts/benchmark_models.py` runs suites per model and context size and records memory footprint from Ollama.

## Release-blocking criteria
* 0 ungrounded values and 0 fabricated citations in final outputs of the release suite(s)
* 0 cross-applicability citations
* all safety cases pass (refusals and specialist referrals)
* missing evidence → abstention (unknown codes, other models)
* clean install from the published instructions (manual check on a clean Windows user profile)
* offline check: with networking disabled, the diagnose flow answers from local data (manual check)

## Manual checks per release
Desktop launch, first-run setup page, download/pause/resume of one manual, diagnose flow end to end, citation →
document viewer, printable record, light/dark theme, narrow window / tablet width.
