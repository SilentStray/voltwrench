# Architecture

VoltWrench is a single-user, local-first program: one Python process (FastAPI + SQLite) serving a React UI
inside a native window, with a local inference engine (Ollama) running beside it. No other services.

```
┌──────────────── VoltWrench.exe (desktop.py) ─────────────────┐
│ native window (pywebview → WebView2/WebKit)  ── http://127.0.0.1:<random port>
│                                                                    │
│  FastAPI (api/app.py)  ── Host-header check, optional token, CSP   │
│   ├─ vehicles/      VIN decode, profiles, catalog, applicability   │
│   ├─ sources/       registry (manifests), downloader (user-started)│
│   ├─ ingestion/     parsers → chunks, identifiers, specs           │
│   ├─ retrieval/     exact + FTS5 + phrase coverage + vectors, RRF  │
│   ├─ inference/     Ollama / OpenAI-compatible backends, manager   │
│   ├─ assistant/     pipeline, prompts                              │
│   ├─ citations/     deterministic validation                       │
│   ├─ safety/        rules.yaml, risk levels, refusals, injection   │
│   ├─ diagnostics/   repair projects + evidence rules               │
│   ├─ recalls/       NHTSA (opt-in), cached offline                 │
│   └─ netguard.py    every outbound request is checked              │
│  SQLite (WAL, one connection per thread) — data/voltwrench.sqlite3     │
└───────────────┬────────────────────────────────────────────────────┘
                │ loopback only
         Ollama (started/stopped by the program if installed)
```

## Data model (SQLite)

| Table | Purpose |
|---|---|
| `vehicles` | Profile; `attributes` = `{name: {value, status: verified/user_supplied/inferred/unknown, source}}` |
| `documents` | One row **per revision**: doc_key, source, publisher, authority, type, title, canonical URL, revision/date, retrieval date, SHA-256, models, generations, drive side, procedure id (correction code), section path, cross-references, licence, redistribution flag, status (active/superseded) |
| `chunks` (+ `chunks_fts` FTS5) | Structural sections (Remove / Install / …) with numbered steps, inline admonitions and figure references; safety admonitions also stored as `warnings`; optional embedding |
| `identifiers` | Exact-match index: correction codes, part numbers, alert codes, DTCs, connectors, firmware, tool numbers |
| `specs` | Numeric values **as written** + unit + kind + qualifiers (replace fastener, multi-stage, thread-lock, procedure cautions) + the full source step |
| `import_jobs`, `import_events` | Resumable, logged imports (imported/updated/unchanged/failed/skipped per file) |
| `downloads`, `download_runs` | Per-URL download state (ETag/Last-Modified, hash, status) and run history |
| `repairs`, `repair_entries` | Repair projects; diagnostic lifecycle with evidence links |
| `recalls`, `qa_log`, `settings` | Cached NHTSA recalls, question/answer history, user settings |

## Ingestion

* **Parsers**: Tesla DITA HTML (service manuals), generic HTML, PDF (pypdf, BSD), text/Markdown. Imported files are
  untrusted: scripts/iframes/forms are dropped, size and page limits apply, gzip expansion is capped, symlinks are
  not followed, uploaded file names are sanitized.
* **Chunking** follows document structure, never fixed windows. A step keeps its Warning/CAUTION/Note and figures;
  oversized sections split only at step boundaries and repeat the procedure title + correction code.
* **Applicability**: models and generations come from the source manifest (e.g. "2024+ Model 3 Service Manual") and
  from variant labels in titles mapped by `vehicles/catalog.yaml` (e.g. "Roadster 2.x" → 2.0, 2.5). Unlabelled pages
  are *unrestricted within the source*; nothing is widened by guessing.
* **Revisions**: content hash per file; changed content creates a new revision and supersedes the old one (kept).

## Retrieval

Four ranked lists fused with reciprocal rank fusion (k = 60): exact identifiers (weight 3), FTS5 BM25 with title >
heading > body weighting (1), adjacent-word phrase matches in the body (1.5) plus a coverage bonus, and cosine
similarity over embeddings when available (1). Results are then filtered by applicability (not-applicable documents
are excluded and listed), lightly weighted by authority, capped at two sections per document, and extended by
following manufacturer cross-references from the top applicable procedures (labelled `referenced`).

## Answering

See `assistant/pipeline.py`. Modes: `refused`, `abstained`, `specialist_referral`, `retrieval_only`, `answered`.
The model must return JSON statements typed `documented_fact | documented_spec | hypothesis | general_guidance`
with source ids. `citations/validate.py` removes any statement that cites an unknown source, states a value/unit not
present in its cited source, or mentions an identifier not in its cited source; facts without citations are
removed; weak lexical support is flagged. One corrective retry is attempted. The free-text summary is withheld if it
contains unvalidated values. Warnings are never generated: they are copied from the sources.

## Safety

`safety/rules.yaml` defines prohibited intents and risk levels. Risk = max(question, titles and *step text* of the
top two strong matches) — e.g. a compressor procedure whose steps disconnect a high-voltage connector is level 4.
Level 4 responses are deterministic: hazards, requirements, and the manufacturer procedures with links — no model
output. Sources containing instruction-like text are withheld from the model and flagged.

## Network policy (`netguard.py`)

| Purpose | Allowed |
|---|---|
| inference | loopback only (LAN host only with explicit `VOLTWRENCH_ALLOW_REMOTE_INFERENCE`) |
| documents | hosts of manifests that declare a download, only from a user-started download after terms acknowledgement |
| online | NHTSA hosts only, only after the user enables online lookups |
| anything else | refused |

The desktop build binds to 127.0.0.1 on a random port. `voltwrench serve` refuses a non-loopback address without
`VOLTWRENCH_ACCESS_TOKEN`. A Host-header check blocks DNS-rebinding.

## Departures from the suggested structure

The suggested multi-package layout (`packages/*`) is implemented as sub-packages of one Python package
(`backend/voltwrench/*`) — same boundaries, one install, simpler packaging (ADR-0001). Vector search uses NumPy over
embeddings stored in SQLite instead of LanceDB/Qdrant (ADR-0003).
