# Changelog

## 0.2.1 — 2027-01-01
- **Guided diagnostic checklists (PR #19):** Added 5 deterministic, non-invasive-first EV diagnostic decision trees (*12V No-Wake*, *Brake Noise*, *HVAC Climate*, *Charging Fault*, *Suspension Noise*) in **Diagnose a problem**, with automatic Level-4 HV/refrigerant specialist escalation, matched local manual procedures, and one-click logging to a Repair Project.

## 0.2.0 — 2027-01-01
- **⚡ Electrical & wiring domain (PR #16):** Deterministic connector (`X…`), ground (`G…`), and fuse (`F…`) index across applicable manuals, co-occurring connector graph, HV/L4 specialist flags, verbatim warnings, and filterable voltage/current/resistance spec lookup.
- **🧩 Parts & special tools domain (PR #17):** Deterministic part number and special service tool lookup with observed base-part revision families (`XXXXXXX-YY-A/B/C`) and direct jump to referencing procedures.
- **🚨 Alerts & bulletins domain (PR #17):** Service Mode alert codes, DTCs, and imported service bulletins with HV/L4 flags and verbatim warnings.

## 0.1.4 — 2027-01-01
- **Self-update restart fix:** Replaced the single-attempt `.cmd` swapper with a retry-loop PowerShell updater that waits for both the PyInstaller child and parent bootloader to release `VoltWrench.exe`, closes the pywebview window cleanly, updates the Windows Installed Apps version if registered, and relaunches `VoltWrench.exe` in the user's desktop session.
- **Windows Installed Apps & Start Menu integration:** Added per-user installation (`--install` / `--uninstall` and **Settings → Windows installation**) installing to `%LOCALAPPDATA%\VoltWrench`, creating a Start Menu shortcut, and registering `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\VoltWrench` (no admin required; uninstall preserves `data/`).

## 0.1.3 — 2027-01-01
- Moved the GitHub Releases **Updates** section from Downloads & local AI (`Setup.tsx`) to **Settings** (`Settings.tsx`).

## 0.1.2 — 2026-12-31
- **Self-update from GitHub Releases:** Added user-initiated update check (`GET /api/updates/check`) and one-click Windows self-updater (`POST /api/updates/install`) in the **Downloads & local AI** page. Downloads are strictly restricted to GitHub release hosts via `netguard`, verified against the release's `.sha256` checksum before swapping `VoltWrench.exe`, and preserve the local `data/` folder.

## 0.1.1 — 2026-12-31
- **Download resume fix:** Resuming an incomplete manual download now skips already-downloaded pages on disk and carries forward progress instead of starting over from 0; conditional (`If-None-Match`) refresh still runs when re-checking a completed manual.
- **Multi-vehicle retrieval fix:** Pre-filter FTS5 and phrase queries by the selected vehicle's model and generation so large multi-manual knowledge bases (11,000+ procedures across all 10 manuals) do not crowd out the selected car.
- **Full vehicle coverage (Issue #10):** Added evaluation suites for Model Y 2025+, Model Y 2020–2024, Model 3 2017–2023, Model S 2012–2020, Model S 2021+, Model X 2015–2020, Model X 2021+, and Cybertruck (0 release-blocking failures across all 10 manuals), plus multi-vehicle VIN/manifest unit tests.
- **New icon:** Added electric-wrench desktop icon (`packaging/icon.ico`) and web favicon (`frontend/public/favicon.ico`).

## 0.1.0 — 2026-12-31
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
