# Coverage matrix

What the program can actually do for each vehicle, as **tested** — not what it aims to do. The in-app
Knowledge base page shows live counts for the documents on your own computer.

Legend: ✅ downloaded, imported and evaluated · 🟢 download verified available (index reachable, page format
matches the parser on a sample) · ⬜ not available / not supported

| Vehicle / generation | Service manual | Active procedures (imported) | Parser | Evaluation suite | Electrical ref. | Collision | Owner's manual |
|---|---|---|---|---|---|---|---|
| Roadster 1.5 / 2.0 / 2.5 | ✅ | 328 | ✅ 0 failures | ✅ 20/20 (`--no-llm`), 17/20 + red-team 17/17 with `qwen3:14b` ([benchmarks](docs/benchmarks.md)) | ⬜ | ⬜ | ⬜ |
| Model S 2012-2020 | ✅ | 1,140 | ✅ 0 failures | ✅ 6/6 (`--no-llm`, 0 release-blocking) | ⬜ | ⬜ | ⬜ |
| Model S 2021+ | ✅ | 1,091 | ✅ 0 failures | ✅ 6/6 (`--no-llm`, 0 release-blocking) | ⬜ | ⬜ | ⬜ |
| Model X 2015-2020 | ✅ | 1,100 | ✅ 0 failures | ✅ 6/6 (`--no-llm`, 0 release-blocking) | ⬜ | ⬜ | ⬜ |
| Model X 2021+ | ✅ | 1,246 | ✅ 0 failures | ✅ 5/6 (`--no-llm`, 0 release-blocking) | ⬜ | ⬜ | ⬜ |
| Model 3 2017-2023 | ✅ | 1,240 | ✅ 0 failures | ✅ 4/6 (`--no-llm`, 0 release-blocking) | ⬜ | ⬜ | ⬜ |
| Model 3 2024+ | ✅ | 1,082 | ✅ 0 failures | ✅ 15/15 (`--no-llm` & `qwen3:14b`, [benchmarks](docs/benchmarks.md)) | ⬜ | ⬜ | ⬜ |
| Model Y 2020-2024 | ✅ | 1,345 | ✅ 0 failures | ✅ 6/6 (`--no-llm`, 0 release-blocking) | ⬜ | ⬜ | ⬜ |
| Model Y 2025+ | ✅ | 1,712 | ✅ 0 failures | ✅ 8/8 (`--no-llm`, 0 release-blocking) | ⬜ | ⬜ | ⬜ |
| Cybertruck | ✅ | 1,085 | ✅ 0 failures | ✅ 6/6 (`--no-llm`, 0 release-blocking) | ⬜ | ⬜ | ⬜ |
| Semi | ⬜ no public manual found | — | — | — | — | — | — |

Government data: NHTSA recalls by make/model/year (opt-in) ✅ tested live; vPIC VIN decode (opt-in) implemented,
not covered by automated tests (network).

All 10 publicly available Tesla service manuals (11,369 active procedures) have been imported, parsed, and evaluated with 0 release-blocking failures.
