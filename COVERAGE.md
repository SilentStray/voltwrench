# Coverage matrix

What the program can actually do for each vehicle, as **tested** — not what it aims to do. The in-app
Knowledge base page shows live counts for the documents on your own computer.

Legend: ✅ downloaded, imported and evaluated · 🟢 download verified available (index reachable, page format
matches the parser on a sample) · ⬜ not available / not supported

| Vehicle / generation | Service manual | Pages (index, 2026-12-22) | Parser | Evaluation suite | Electrical ref. | Collision | Owner's manual |
|---|---|---|---|---|---|---|---|
| Roadster 1.5 / 2.0 / 2.5 | ✅ | 328 | ✅ 328/328 imported, 0 failures | ✅ 20/20 + red-team 17/17 with qwen3:14b ([benchmarks](docs/benchmarks.md)) | ⬜ | ⬜ | ⬜ |
| Model S 2012-2020 | 🟢 | 1,138 | 🟢 same DITA format | ⬜ | ⬜ | ⬜ | ⬜ |
| Model S 2021+ | 🟢 | 1,090 | 🟢 | ⬜ | ⬜ | ⬜ | ⬜ |
| Model X 2015-2020 | 🟢 | 1,098 | 🟢 | ⬜ | ⬜ | ⬜ | ⬜ |
| Model X 2021+ | 🟢 | not counted | 🟢 | ⬜ | ⬜ | ⬜ | ⬜ |
| Model 3 2017-2023 | 🟢 | 1,239 | 🟢 | ⬜ | ⬜ | ⬜ | ⬜ |
| Model 3 2024+ | ✅ | 1,074 | ✅ 1,072 imported, 0 failures (3 navigation pages skipped) | ✅ 15/15 with qwen3:14b ([benchmarks](docs/benchmarks.md)) | ⬜ | ⬜ | ⬜ |
| Model Y 2020-2024 | 🟢 | 1,344 | 🟢 | ⬜ | ⬜ | ⬜ | ⬜ |
| Model Y 2025+ | 🟢 | 1,704 | 🟢 | ⬜ | ⬜ | ⬜ | ⬜ |
| Cybertruck | 🟢 | 1,086 | 🟢 | ⬜ | ⬜ | ⬜ | ⬜ |
| Semi | ⬜ no public manual found | — | — | — | — | — | — |

Government data: NHTSA recalls by make/model/year (opt-in) ✅ tested live; vPIC VIN decode (opt-in) implemented,
not covered by automated tests (network).

**Do not claim universal coverage.** Generations marked 🟢 will work through the same pipeline, but their answers have
not been evaluated yet. Contributions of evaluation suites are the most valuable next step.
