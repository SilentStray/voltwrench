"""SQLite storage: schema, connection helper, migrations.

One local file holds vehicles, documents (with provenance), chunks, FTS5 index,
exact-identifier index, structured specifications, embeddings, repairs and recalls.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .config import get_settings

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS vehicles (
    id INTEGER PRIMARY KEY,
    label TEXT NOT NULL,
    vin TEXT,
    attributes TEXT NOT NULL DEFAULT '{}',   -- {name: {value, status, source, note}}
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS import_jobs (
    id INTEGER PRIMARY KEY,
    source_id TEXT NOT NULL,
    path TEXT NOT NULL,
    status TEXT NOT NULL,               -- running | completed | completed_with_errors | failed | interrupted
    total INTEGER DEFAULT 0,
    imported INTEGER DEFAULT 0,
    unchanged INTEGER DEFAULT 0,
    updated INTEGER DEFAULT 0,
    failed INTEGER DEFAULT 0,
    attestation TEXT,                   -- user's statement of authorization for manual import
    started_at TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS import_events (
    id INTEGER PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES import_jobs(id),
    path TEXT NOT NULL,
    outcome TEXT NOT NULL,              -- imported | unchanged | updated | failed | skipped
    detail TEXT,
    at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,                -- doc_key@hash12 (one row per revision)
    doc_key TEXT NOT NULL,              -- stable identity across revisions
    source_id TEXT NOT NULL,
    publisher TEXT,
    authority TEXT NOT NULL,            -- official | government | community | user
    doc_type TEXT NOT NULL,
    title TEXT NOT NULL,
    canonical_url TEXT,
    revision TEXT,
    publication_date TEXT,
    retrieval_date TEXT,
    content_hash TEXT NOT NULL,
    models TEXT NOT NULL DEFAULT '[]',
    generations TEXT NOT NULL DEFAULT '[]',   -- [] = not restricted within the source's models
    drive_side TEXT,                    -- LHD | RHD | NULL (not restricted)
    production_range TEXT,
    facility TEXT,
    region TEXT,
    procedure_id TEXT,                  -- e.g. correction code
    section_path TEXT NOT NULL DEFAULT '[]',
    local_path TEXT,
    related TEXT NOT NULL DEFAULT '[]',  -- cross references [{target, label, procedure_id}]
    license_note TEXT,
    redistribution_permitted INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active',   -- active | superseded
    superseded_by TEXT,
    job_id INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_documents_key ON documents(doc_key, status);
CREATE INDEX IF NOT EXISTS ix_documents_proc ON documents(procedure_id);

CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id),
    ordinal INTEGER NOT NULL,
    heading TEXT,
    anchor TEXT,
    kind TEXT NOT NULL,                 -- overview | procedure_section | text | table
    text TEXT NOT NULL,
    warnings TEXT NOT NULL DEFAULT '[]', -- safety admonitions attached to this chunk [{level, text}]
    embedding BLOB,
    embedding_model TEXT
);
CREATE INDEX IF NOT EXISTS ix_chunks_doc ON chunks(document_id);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    title, heading, body, chunk_id UNINDEXED, tokenize = 'porter unicode61'
);

CREATE TABLE IF NOT EXISTS identifiers (
    value TEXT NOT NULL,                -- normalized (upper case)
    kind TEXT NOT NULL,
    chunk_id INTEGER NOT NULL,
    document_id TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_identifiers_value ON identifiers(value);

CREATE TABLE IF NOT EXISTS specs (
    id INTEGER PRIMARY KEY,
    document_id TEXT NOT NULL,
    chunk_id INTEGER NOT NULL,
    kind TEXT NOT NULL,                 -- torque | voltage | current | resistance | pressure | capacity | temperature | length
    value_text TEXT NOT NULL,           -- exactly as written in the source
    value REAL,
    unit TEXT NOT NULL,
    qualifiers TEXT NOT NULL DEFAULT '[]', -- e.g. ["plus angle 90°", "replace fastener", "minimum"]
    context TEXT NOT NULL               -- the full source sentence/step the value came from
);
CREATE INDEX IF NOT EXISTS ix_specs_doc ON specs(document_id);

CREATE TABLE IF NOT EXISTS repairs (
    id INTEGER PRIMARY KEY,
    vehicle_id INTEGER REFERENCES vehicles(id),
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',     -- open | diagnosing | repairing | verifying | closed
    mileage TEXT,
    cost TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS repair_entries (
    id INTEGER PRIMARY KEY,
    repair_id INTEGER NOT NULL REFERENCES repairs(id),
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    value TEXT,
    unit TEXT,
    evidence TEXT NOT NULL DEFAULT '[]',     -- ids of entries / chunk citations supporting this entry
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS recalls (
    campaign TEXT NOT NULL,
    make TEXT NOT NULL,
    model TEXT NOT NULL,
    model_year INTEGER NOT NULL,
    component TEXT,
    summary TEXT,
    consequence TEXT,
    remedy TEXT,
    report_date TEXT,
    raw TEXT,
    fetched_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (campaign, model, model_year)
);

CREATE TABLE IF NOT EXISTS qa_log (
    id INTEGER PRIMARY KEY,
    vehicle_id INTEGER,
    repair_id INTEGER,
    question TEXT NOT NULL,
    response TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

_lock = threading.RLock()


def connect(path: Path | None = None) -> sqlite3.Connection:
    p = path or get_settings().db_path
    conn = sqlite3.connect(p, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    with _lock:
        conn.executescript(SCHEMA)
        conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),)
        )
        # Jobs left running by a crash are marked interrupted; they can be resumed.
        cols = {r[1] for r in conn.execute("PRAGMA table_info(documents)")}
        if "config_labels" not in cols:  # migration: configuration-specific procedures
            conn.execute("ALTER TABLE documents ADD COLUMN config_labels TEXT NOT NULL DEFAULT '[]'")
        if "parser_version" not in cols:  # migration: re-parse when parsing logic changes
            conn.execute("ALTER TABLE documents ADD COLUMN parser_version INTEGER NOT NULL DEFAULT 1")
        spec_cols = {r[1] for r in conn.execute("PRAGMA table_info(specs)")}
        for col, ddl in [("spec_key", "TEXT"), ("clause", "TEXT"), ("fastener", "TEXT"), ("component", "TEXT"),
                         ("destination", "TEXT"), ("positions", "TEXT NOT NULL DEFAULT '[]'"),
                         ("stage", "INTEGER NOT NULL DEFAULT 1"), ("stage_count", "INTEGER NOT NULL DEFAULT 1"),
                         ("value_group", "TEXT NOT NULL DEFAULT 'single'")]:
            if col not in spec_cols:  # migration: structured specification records (VW-001)
                conn.execute(f"ALTER TABLE specs ADD COLUMN {col} {ddl}")
        conn.execute("UPDATE import_jobs SET status='interrupted' WHERE status='running'")
        from .sources.downloader import SCHEMA as DL_SCHEMA
        conn.executescript(DL_SCHEMA)
        conn.execute("UPDATE download_runs SET status='stopped', message='interrupted (app closed)' WHERE status='running'")
        conn.commit()


_local = threading.local()
_all: list[sqlite3.Connection] = []
_initialized: set[str] = set()
_generation = 0  # bumped by reset_conn so threads drop stale connections


def get_conn() -> sqlite3.Connection:
    """One connection per thread (SQLite connections must not be shared across concurrent threads)."""
    c = getattr(_local, "conn", None)
    if c is not None and getattr(_local, "gen", -1) == _generation:
        return c
    c = connect()
    key = str(get_settings().db_path)
    with _lock:
        if key not in _initialized:
            init_db(c)
            _initialized.add(key)
        _all.append(c)
    _local.conn, _local.gen = c, _generation
    return c


def reset_conn() -> None:
    """Close every connection (used by tests and on shutdown)."""
    global _generation
    with _lock:
        _generation += 1
        for c in _all:
            try:
                c.close()
            except sqlite3.Error:
                pass
        _all.clear()
        _initialized.clear()
    _local.conn = None


@contextmanager
def tx(conn: sqlite3.Connection | None = None) -> Iterator[sqlite3.Connection]:
    c = conn or get_conn()
    with _lock:
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise


def jloads(s: str | None, default: Any = None) -> Any:
    if s is None:
        return default
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return default


def row_dict(row: sqlite3.Row | None, json_fields: tuple[str, ...] = ()) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    for f in json_fields:
        if f in d:
            d[f] = jloads(d[f], [])
    return d
