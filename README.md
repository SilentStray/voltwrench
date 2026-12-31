# VoltWrench

**A free, open-source, local-first repair research assistant for Tesla vehicles.**
Enter your car (VIN or details), describe what's not working, and get answers drawn *only* from the
manufacturer's service documentation — with citations, the manufacturer's warnings shown verbatim, and an
honest "the documentation doesn't cover this" when it doesn't.

> VoltWrench is an independent project. It is **not affiliated with, endorsed by, or sponsored by Tesla, Inc.**
> It contains **no manufacturer documentation**: each user downloads the public service manuals to their own
> computer, from inside the program, under the publisher's terms.

- 🖥️ **Standalone program** — one window; the web server and the AI run invisibly in the background.
- 🔒 **Private** — your cars, VINs, repair logs and questions never leave your computer. No account, no subscription, no telemetry.
- 🤖 **Local AI** — runs on your own CPU/GPU through [Ollama](https://ollama.com). No cloud AI, ever.
- 📚 **Evidence first** — hybrid search (exact codes + keywords + semantic) over structured procedures; every claim cites its source.
- 🛑 **Safety enforced in code** — high-voltage/pyrotechnic work gets the manufacturer procedure and a specialist referral, never improvised steps; requests to defeat safety systems are refused.
- 🔩 **Specs are never invented** — torque values, voltages, part numbers and codes in an answer must appear verbatim in the cited source, or they're removed.

## Status (v0.1.0 — first working vertical slice)

| Works today (implemented and tested) | Not yet |
|---|---|
| Car profiles with VIN check digit/decoding; every attribute marked verified / you-entered / inferred / unknown | Wiring diagram explorer & circuit graph |
| In-app download of the public service manuals (Roadster, Model S/X/3/Y all generations, Cybertruck), resumable, rate-limited | Parts catalog / supersession research |
| Structure-preserving import (steps + warnings + figures stay together), revisions kept, HTML/PDF/text import of your own files | Electrical Reference, collision repair, DIY guides, owner's manuals |
| Hybrid retrieval with vehicle-applicability filtering and manufacturer cross-reference following | Photo / screenshot analysis |
| Local LLM answers validated against sources (citations, values, identifiers) | macOS / Linux packages (code is portable; untested) |
| Risk levels 1–4; refusals; specialist referral for HV | Signed installers |
| Diagnose flow, repair projects with evidence rules, printable records, recalls (NHTSA, opt-in), spec lookup | |

See [COVERAGE.md](COVERAGE.md) for what has actually been tested against which manuals, and [ROADMAP.md](ROADMAP.md).

## Install (Windows)

1. Install **Ollama** from <https://ollama.com/download> (free, open source). Optional — manuals, search and specifications work without it.
2. Download `VoltWrench-<version>-windows-x64.zip` from the Releases page, unzip anywhere, and run **VoltWrench.exe**.
   Data is stored in a `data` folder next to the program (portable), or in `%LOCALAPPDATA%\VoltWrench` if that folder isn't writable.
3. On first start, the **Downloads & local AI** page shows your hardware tier, suggests models that fit it (one-click download), and lets you download the manuals you need.

### Which AI model?

The app detects your GPU and suggests models on its **Downloads & local AI** page. Measured on this project's
52-question evaluation ([details](docs/benchmarks.md)):

| Estimated minimum GPU | Suggested model | Result | Typical answer |
|---|---|---|---|
| ~12-16 GB (estimated) | `qwen3:14b` | 52/52 | 15-20 s |
| ~8 GB (estimated) | `qwen3:8b` (8k context) or `qwen3:4b` | 49-51/52 | 7-10 s |
| ~6 GB (estimated) | `qwen3:4b` (8k context) | 51/52 | ~7 s |
| none / CPU | `qwen3:4b` | works, slower | - |

Without any model, search, specifications and the manuals still work.

### From source (any OS)

```bash
# backend
cd backend
uv venv --python 3.12 .venv && uv pip install --python .venv/Scripts/python.exe -e ".[dev,desktop]"   # Linux/macOS: .venv/bin/python
# frontend
cd ../frontend && npm ci && npm run build
# run the desktop program
cd ../backend && .venv/Scripts/python.exe -m voltwrench.desktop
# or run as a local web app on http://127.0.0.1:8765
.venv/Scripts/python.exe -m voltwrench.cli serve
```

Build the standalone Windows program: `scripts/build_windows.ps1` → `dist/VoltWrench/VoltWrench.exe`.

## How answers are produced

```
Car profile → safety gate (refuse defeat requests) → hybrid retrieval (exact IDs + FTS5 + phrase coverage + vectors)
→ applicability filter (model / generation / drive side; follows "refer to procedure" links) → structured spec lookup
→ risk level (question + matched procedure steps) → [level 4: manufacturer procedure + referral, no AI text]
→ local LLM (JSON, cites S1..Sn) → validation: unknown citations, values or IDs not in the cited source are removed
(one corrective retry) → answer + verbatim warnings + sources + recalls + "not established" list
```

Details: [ARCHITECTURE.md](ARCHITECTURE.md) · decisions: [docs/adr](docs/adr) · tests: [TEST_PLAN.md](TEST_PLAN.md).

## Legal

- Code: Apache-2.0 ([LICENSE](LICENSE), [NOTICE](NOTICE)).
- **No manufacturer content is in this repository or in any release** (manuals, illustrations, extracts, indexes, or models). CI and the build script refuse to package such files.
- The in-app downloader fetches publicly accessible pages only when the user clicks *Download* after reading the publisher's terms, at about one page per second; it stops on any login, CAPTCHA, rate-limit or access-denied response and never tries to get around them. Authorization for automated downloading and local processing is **not established** (see [docs/acquisition-authorization.md](docs/acquisition-authorization.md)); whether downloading is appropriate where you live is your decision.
- Repairs are your responsibility. Follow the manufacturer's procedures and warnings. High-voltage, airbag, braking, steering and structural work requires appropriate training and equipment.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Security issues: [SECURITY.md](SECURITY.md).
