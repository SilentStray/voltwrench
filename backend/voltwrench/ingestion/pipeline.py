"""Manual import pipeline: validate -> hash -> detect change -> parse -> store with provenance -> index.

Resumable by design: every file is identified by content hash, so re-running an interrupted job
skips what is already stored and continues with the rest. Revisions are retained: a changed file
creates a new document revision and marks the previous one superseded (never deleted).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from ..config import get_settings
from ..db import get_conn, tx
from ..sources.registry import Source, get_source
from ..vehicles.catalog import doc_labels, generations_for_label
from . import identifiers as ident
from .parsers import (ParseError, ParsedDocument, choose_parser, parse_generic_html, parse_pdf, parse_tesla_dita_html,
                      parse_text)
from .specs import extract_specs

log = logging.getLogger("voltwrench.ingestion")

ALLOWED_EXT = {".html", ".htm", ".pdf", ".txt", ".md"}
# Bump when parsing/chunking/extraction changes: stored documents with an older version are re-parsed in place.
PARSER_VERSION = 5
MAX_DECOMPRESSED = 64 * 1024 * 1024  # guard against compression bombs


def _logical_path(p: Path) -> Path:
    """'x.html.gz' -> 'x.html' (downloads are stored compressed)."""
    return p.with_suffix("") if p.suffix.lower() == ".gz" else p


def _read(p: Path) -> bytes:
    if p.suffix.lower() != ".gz":
        return p.read_bytes()
    import gzip
    with gzip.open(p, "rb") as f:
        data = f.read(MAX_DECOMPRESSED + 1)
    if len(data) > MAX_DECOMPRESSED:
        raise ParseError("Compressed file expands beyond the size limit")
    return data


class ImportRefused(Exception):
    pass


def _iter_files(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    files = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for fn in filenames:
            p = Path(dirpath) / fn
            if p.is_symlink():
                continue
            if _logical_path(p).suffix.lower() in ALLOWED_EXT:
                files.append(p)
    return sorted(files)


def _parse(src: Source, path: Path, raw: bytes, models: list[str]) -> ParsedDocument:
    labels: list[str] = []
    for m in models:
        labels += list(doc_labels(m).keys())
    kind = choose_parser(src.parser, path, raw)
    s = get_settings()
    if kind == "tesla_dita_html":
        return parse_tesla_dita_html(raw, path.name, src.canonical_base_url, labels)
    if kind == "generic_html":
        return parse_generic_html(raw, path.name, src.canonical_base_url, labels)
    if kind == "pdf":
        return parse_pdf(raw, path.name, s.max_pdf_pages)
    if kind == "text":
        return parse_text(raw, path.name)
    raise ParseError(f"Unsupported file type {path.suffix!r}")


def _store_document(c, src: Source, job_id: int, path: Path, raw: bytes, digest: str, doc: ParsedDocument,
                    models: list[str], publisher: str | None, doc_type: str | None) -> tuple[str, str]:
    doc_key = f"{src.id}:{doc.doc_key}"
    prev = c.execute("SELECT id, content_hash, parser_version FROM documents WHERE doc_key=? AND status='active'",
                     (doc_key,)).fetchone()
    reparsed = False
    kept_vecs: dict = {}
    if prev and prev["content_hash"] == digest:
        if prev["parser_version"] >= PARSER_VERSION:
            return "unchanged", prev["id"]
        # Same content, better parser: replace in place, keeping embeddings of sections whose text is unchanged.
        kept_vecs = {r["text"]: (r["embedding"], r["embedding_model"]) for r in c.execute(
            "SELECT text, embedding, embedding_model FROM chunks WHERE document_id=? AND embedding IS NOT NULL",
            (prev["id"],))}
        _delete_document(c, prev["id"])
        prev, reparsed = None, True
    doc_id = f"{doc_key}@{digest[:12]}"
    if c.execute("SELECT 1 FROM documents WHERE id=?", (doc_id,)).fetchone():
        # Same content seen before as an older revision: re-activate it.
        c.execute("UPDATE documents SET status='superseded', superseded_by=? WHERE doc_key=? AND status='active'",
                  (doc_id, doc_key))
        c.execute("UPDATE documents SET status='active', superseded_by=NULL WHERE id=?", (doc_id,))
        return "updated", doc_id

    gens: list[str] = []
    for lab in doc.variant_labels:
        for m in models:
            gens += [g for g in generations_for_label(m, lab) if g not in gens]
    if not gens and src.generations:
        gens = list(src.generations)  # whole source applies to these generations (see manifest basis)

    store_dir = get_settings().documents_dir / src.id
    store_dir.mkdir(parents=True, exist_ok=True)
    stored = store_dir / f"{digest[:16]}{_logical_path(path).suffix.lower()}"
    if not stored.exists():
        stored.write_bytes(raw)

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    retrieval_date = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).strftime("%Y-%m-%d")
    c.execute(
        """INSERT INTO documents(id, doc_key, source_id, publisher, authority, doc_type, title, canonical_url, revision,
           publication_date, retrieval_date, content_hash, models, generations, drive_side, procedure_id, section_path,
           local_path, related, license_note, redistribution_permitted, status, job_id, created_at, region, config_labels,
           parser_version)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'active', ?, ?, ?, ?, ?)""",
        (doc_id, doc_key, src.id, publisher or src.publisher, src.authority, doc_type or doc.doc_type or src.doc_type,
         doc.title, doc.canonical_url, doc.revision, doc.publication_date, retrieval_date, digest, json.dumps(models),
         json.dumps(gens), doc.drive_side, doc.procedure_id, json.dumps(doc.section_path),
         str(stored.relative_to(get_settings().data_dir)), json.dumps(doc.related), src.license,
         1 if src.redistributable else 0, job_id, now, ", ".join(doc.regions) or None, json.dumps(doc.config_labels),
         PARSER_VERSION),
    )
    outcome = "updated" if reparsed else "imported"
    if prev:
        c.execute("UPDATE documents SET status='superseded', superseded_by=? WHERE id=?", (doc_id, prev["id"]))
        outcome = "updated"

    # Document-level fastener-replacement cautions (often in Install while torque is in Remove).
    replace_notes = [w["text"] for ch in doc.chunks for w in ch.warnings
                     if "replace" in w["text"].lower() and any(k in w["text"].lower() for k in
                                                               ("nut", "bolt", "screw", "fastener", "washer"))]
    for i, ch in enumerate(doc.chunks):
        cur = c.execute(
            "INSERT INTO chunks(document_id, ordinal, heading, anchor, kind, text, warnings) VALUES (?,?,?,?,?,?,?)",
            (doc_id, i, ch.heading, ch.anchor, ch.kind, ch.text, json.dumps(ch.warnings)),
        )
        chunk_id = cur.lastrowid
        if ch.text in kept_vecs:
            c.execute("UPDATE chunks SET embedding=?, embedding_model=? WHERE id=?", (*kept_vecs[ch.text], chunk_id))
        c.execute("INSERT INTO chunks_fts(title, heading, body, chunk_id) VALUES (?,?,?,?)",
                  (doc.title, ch.heading, ch.text, chunk_id))
        ids = ident.extract(ch.text)
        if doc.procedure_id:
            ids.append(("correction_code", doc.procedure_id))
        for kind, val in set(ids):
            c.execute("INSERT INTO identifiers(value, kind, chunk_id, document_id) VALUES (?,?,?,?)",
                      (val, kind, chunk_id, doc_id))
        for block in _step_blocks(ch.text):
            first, rest = block[0], " ".join(block[1:])
            whole = first + " " + rest
            for sp in extract_specs(first, rest) + [s for line in block[1:] for s in extract_specs(line, whole)]:
                quals = list(sp.qualifiers)
                low = sp.context.lower()
                for note in replace_notes:
                    nl = note.lower()
                    if any(k in low and k in nl for k in ("nyloc", "nut", "bolt", "screw")):
                        q = f"procedure caution: {note}"
                        if q not in quals:
                            quals.append(q)
                c.execute(
                    "INSERT INTO specs(document_id, chunk_id, kind, value_text, value, unit, qualifiers, context) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (doc_id, chunk_id, sp.kind, sp.value_text, sp.value, sp.unit, json.dumps(quals),
                     (first + (" " + rest if rest else ""))[:1500]),
                )
    return outcome, doc_id


def _delete_document(c, doc_id: str) -> None:
    ids = [r[0] for r in c.execute("SELECT id FROM chunks WHERE document_id=?", (doc_id,))]
    for cid in ids:
        c.execute("DELETE FROM chunks_fts WHERE chunk_id=?", (cid,))
    c.execute("DELETE FROM identifiers WHERE document_id=?", (doc_id,))
    c.execute("DELETE FROM specs WHERE document_id=?", (doc_id,))
    c.execute("DELETE FROM chunks WHERE document_id=?", (doc_id,))
    c.execute("DELETE FROM documents WHERE id=?", (doc_id,))


def _step_blocks(text: str) -> list[list[str]]:
    """Group lines: a 'Step N.' line plus its following non-step lines; other lines stand alone."""
    blocks: list[list[str]] = []
    cur: list[str] | None = None
    for line in text.split("\n")[1:]:  # skip header line
        if line.startswith("Step ") and line[5:6].isdigit():
            cur = [line]
            blocks.append(cur)
        elif cur is not None:
            # Everything up to the next step belongs to the current step: admonitions, figures, and in newer
            # manuals the torque value itself, printed on its own line after a torque icon.
            cur.append(line)
        else:
            blocks.append([line])
    return blocks


def import_path(path: str | Path, source_id: str, attestation: str | None = None, models: list[str] | None = None,
                publisher: str | None = None, doc_type: str | None = None, job_id: int | None = None,
                only: list[str | Path] | None = None) -> dict:
    src = get_source(source_id)
    ok, why = src.manual_import_allowed(attestation)
    if not ok:
        raise ImportRefused(why)
    root = Path(path).expanduser().resolve()
    if not root.exists():
        raise ImportRefused(f"Path does not exist: {root}")
    models = list(models or src.models)
    s = get_settings()
    c = get_conn()
    files = _iter_files(root) if only is None else [Path(f) for f in only]
    with tx(c):
        if job_id is None:
            job_id = c.execute(
                "INSERT INTO import_jobs(source_id, path, status, total, attestation) VALUES (?,?, 'running', ?, ?)",
                (source_id, str(root), len(files), attestation),
            ).lastrowid
        else:
            c.execute("UPDATE import_jobs SET status='running', total=?, finished_at=NULL WHERE id=?", (len(files), job_id))
    counts = {"imported": 0, "unchanged": 0, "updated": 0, "failed": 0, "skipped": 0}
    for p in files:
        outcome, detail = "failed", None
        try:
            size = p.stat().st_size
            if size > s.max_upload_bytes:
                raise ParseError(f"File is {size} bytes, above the {s.max_upload_bytes} byte limit")
            raw = _read(p)
            digest = hashlib.sha256(raw).hexdigest()
            doc = _parse(src, _logical_path(p), raw, models)
            if sum(len(ch.text.split()) for ch in doc.chunks) < 8:
                outcome, detail = "skipped", "no substantive content (index or navigation page)"
            else:
                with tx(c):
                    outcome, detail = _store_document(c, src, job_id, p, raw, digest, doc, models, publisher, doc_type)
        except (ParseError, OSError, UnicodeError, ValueError) as e:
            outcome, detail = "failed", f"{type(e).__name__}: {e}"
            log.warning("import failed %s: %s", p, detail)
        except Exception as e:  # never let one corrupt document kill the job
            outcome, detail = "failed", f"unexpected {type(e).__name__}: {e}"
            log.exception("import crashed on %s", p)
        counts[outcome] += 1
        with tx(c):
            c.execute("INSERT INTO import_events(job_id, path, outcome, detail) VALUES (?,?,?,?)",
                      (job_id, str(p), outcome, detail))
            c.execute("UPDATE import_jobs SET imported=?, unchanged=?, updated=?, failed=? WHERE id=?",
                      (counts["imported"], counts["unchanged"], counts["updated"], counts["failed"], job_id))
    status = "completed" if counts["failed"] == 0 else "completed_with_errors"
    with tx(c):
        c.execute("UPDATE import_jobs SET status=?, finished_at=datetime('now') WHERE id=?", (status, job_id))
    from ..retrieval.search import invalidate_cache
    invalidate_cache()
    return {"job_id": job_id, "status": status, "files": len(files), **counts}


def resume_job(job_id: int) -> dict:
    j = get_conn().execute("SELECT * FROM import_jobs WHERE id=?", (job_id,)).fetchone()
    if not j:
        raise ImportRefused("No such job")
    return import_path(j["path"], j["source_id"], j["attestation"], job_id=job_id)
