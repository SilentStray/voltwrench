"""Hybrid retrieval: exact identifiers + FTS5 (BM25) + optional vectors, fused with reciprocal rank fusion,
then filtered and re-weighted by vehicle applicability and source authority.

Works without any model: if embeddings are unavailable the vector signal is simply absent and the
response says so.
"""
from __future__ import annotations

import functools
import logging
import re
import threading

import numpy as np

from ..db import get_conn, jloads, tx
from ..inference.backends import InferenceUnavailable, embed_texts
from ..ingestion import identifiers as ident
from ..vehicles.catalog import applicability

log = logging.getLogger("voltwrench.retrieval")

RRF_K = 60
COVERAGE_BONUS = 0.05
WEIGHTS = {"exact": 3.0, "fts": 1.0, "phrase": 1.5, "vector": 1.0}
APPLICABILITY_FACTOR = {"applies": 1.03, "unrestricted": 1.0, "uncertain": 0.95, "not_applicable": 0.0}
AUTHORITY_FACTOR = {"official": 1.05, "government": 1.05, "user": 1.0, "community": 0.9}

_STOP = set("""a an and are as at be by can do does for from how i if in is it my of on or should the this to what
when where which why with you your me we our its was were will would could there their them then than into out
up down over under about after before vehicle car tesla""".split())

_vec_cache: dict = {"key": None, "ids": None, "mat": None}
_vec_lock = threading.Lock()


def invalidate_cache() -> None:
    with _vec_lock:
        _vec_cache.update(key=None, ids=None, mat=None)


@functools.lru_cache(maxsize=1)
def _glossary() -> dict[str, list[str]]:
    import yaml
    from pathlib import Path
    return yaml.safe_load((Path(__file__).with_name("glossary.yaml")).read_text(encoding="utf-8")) or {}


def expand_query(q: str) -> str:
    """Append manual terminology for everyday terms found in the question (original words are kept)."""
    low = " " + re.sub(r"[^a-z0-9/ ]+", " ", q.lower()) + " "
    extra = []
    for term, alts in _glossary().items():
        if f" {term} " in low:
            extra += [a for a in alts if a not in extra]
    return q if not extra else q + " " + " ".join(extra)


def _fts_query(q: str) -> str | None:
    toks = [t for t in re.findall(r"[A-Za-z0-9]+(?:\.[0-9]+)?", q.lower()) if t not in _STOP and len(t) > 1]
    if not toks:
        return None
    return " OR ".join(f'"{t}"' for t in dict.fromkeys(toks))


def _vehicle_sql(vehicle: dict | None) -> tuple[str, list]:
    """SQL WHERE fragment keeping only documents whose model/generation can apply to `vehicle`."""
    if not vehicle:
        return "", []
    attrs = vehicle.get("attributes") or {}
    v_model = (attrs.get("model") or {}).get("value")
    v_gen = (attrs.get("generation") or {}).get("value")
    clauses, params = [], []
    if v_model:
        clauses.append("(d.models = '[]' OR d.models LIKE ?)")
        params.append(f'%"{v_model}"%')
    if v_gen:
        clauses.append("(d.generations = '[]' OR d.generations LIKE ?)")
        params.append(f'%"{v_gen}"%')
    return (" AND " + " AND ".join(clauses)) if clauses else "", params


def _fts(c, q: str, limit: int, vehicle: dict | None = None) -> list[int]:
    fq = _fts_query(q)
    if not fq:
        return []
    vsql, vparams = _vehicle_sql(vehicle)
    rows = c.execute(
        f"""SELECT f.chunk_id FROM chunks_fts f JOIN chunks ch ON ch.id = f.chunk_id
            JOIN documents d ON d.id = ch.document_id
            WHERE chunks_fts MATCH ? AND d.status='active'{vsql}
            ORDER BY bm25(chunks_fts, 6.0, 3.0, 1.0) LIMIT ?""",
        (fq, *vparams, limit),
    ).fetchall()
    return [r[0] for r in rows]


def _phrase(c, q: str, limit: int, vehicle: dict | None = None) -> list[tuple[int, float]]:
    """Adjacent-word phrases matched in body text: rewards chunks that say exactly what was asked
    (e.g. 'upper anchor point') over chunks whose title merely shares single words."""
    toks = [t for t in re.findall(r"[A-Za-z0-9]+", q.lower()) if t not in _STOP and len(t) > 1]
    pairs = list(dict.fromkeys(f"{a} {b}" for a, b in zip(toks, toks[1:])))
    if not pairs:
        return []
    fq = "body : (" + " OR ".join(f'"{p}"' for p in pairs) + ")"
    vsql, vparams = _vehicle_sql(vehicle)
    rows = c.execute(
        f"""SELECT f.chunk_id, lower(ch.text) FROM chunks_fts f JOIN chunks ch ON ch.id = f.chunk_id
            JOIN documents d ON d.id = ch.document_id
            WHERE chunks_fts MATCH ? AND d.status='active'{vsql}
            ORDER BY bm25(chunks_fts, 0.0, 0.0, 1.0) LIMIT 300""",
        (fq, *vparams),
    ).fetchall()
    # Coverage first (how many distinct query phrases the chunk contains), BM25 order as tie-break.
    def coverage(text: str) -> int:
        words = " ".join(re.findall(r"[a-z0-9]+", text))
        return sum(1 for p in pairs if p in words or _stem_pair(p) in words)
    ranked = sorted(((coverage(r[1]), i, r[0]) for i, r in enumerate(rows)), key=lambda t: (-t[0], t[1]))
    return [(cid, cov / len(pairs)) for cov, _, cid in ranked[:limit]]


def _stem_pair(p: str) -> str:
    return " ".join(w[:-1] if w.endswith("s") and len(w) > 3 else w for w in p.split())


def _exact(c, q: str) -> tuple[list[int], list[dict]]:
    found = ident.extract(q)
    hits: list[int] = []
    matched = []
    for kind, val in found:
        rows = c.execute(
            """SELECT i.chunk_id FROM identifiers i JOIN documents d ON d.id=i.document_id
               WHERE i.value=? AND d.status='active'""", (val,)).fetchall()
        matched.append({"kind": kind, "value": val, "matches": len(rows)})
        for r in rows:
            if r[0] not in hits:
                hits.append(r[0])
    return hits, matched


def _vectors(c):
    key = c.execute("SELECT count(*), max(id) FROM chunks WHERE embedding IS NOT NULL").fetchone()
    key = tuple(key)
    with _vec_lock:
        if _vec_cache["key"] == key:
            return _vec_cache["ids"], _vec_cache["mat"]
        rows = c.execute(
            """SELECT ch.id, ch.embedding FROM chunks ch JOIN documents d ON d.id=ch.document_id
               WHERE ch.embedding IS NOT NULL AND d.status='active'""").fetchall()
        if not rows:
            _vec_cache.update(key=key, ids=[], mat=None)
            return [], None
        ids = [r[0] for r in rows]
        mat = np.vstack([np.frombuffer(r[1], dtype=np.float32) for r in rows])
        mat /= np.linalg.norm(mat, axis=1, keepdims=True) + 1e-9
        _vec_cache.update(key=key, ids=ids, mat=mat)
        return ids, mat


def _vector(c, q: str, limit: int) -> tuple[list[int], str]:
    ids, mat = _vectors(c)
    if mat is None:
        return [], "no embeddings indexed"
    try:
        qv = np.asarray(embed_texts([q], kind="query")[0], dtype=np.float32)
    except InferenceUnavailable as e:
        return [], f"unavailable ({e})"
    if qv.shape[0] != mat.shape[1]:
        return [], "embedding dimension mismatch (re-index embeddings)"
    qv /= np.linalg.norm(qv) + 1e-9
    sims = mat @ qv
    top = np.argsort(-sims)[:limit]
    return [ids[i] for i in top], "ok"


def _doc_meta(c, doc_id: str) -> dict:
    d = dict(c.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone())
    for f in ("models", "generations", "section_path", "related", "config_labels"):
        d[f] = jloads(d.get(f), [])
    return d


def search(query: str, vehicle: dict | None = None, limit: int = 8, include_not_applicable: bool = False,
           use_vectors: bool = True, authorities: list[str] | None = None) -> dict:
    c = get_conn()
    exact_ids, matched_ids = _exact(c, query)
    expanded = expand_query(query)
    v_filter = None if include_not_applicable else vehicle
    fts_ids = _fts(c, expanded, 60, v_filter)
    phrase_hits = _phrase(c, expanded, 30, v_filter)
    phrase_ids = [cid for cid, _ in phrase_hits]
    vec_ids, vec_status = (_vector(c, query, 60) if use_vectors else ([], "disabled"))
    # When pre-filtered by vehicle, also inspect a small unfiltered FTS probe solely to report excluded_not_applicable.
    excluded_probe = _fts(c, expanded, 10, None) if v_filter is not None else []
    scores: dict[int, float] = {}
    signals: dict[int, dict] = {}
    for name, ids in (("exact", exact_ids), ("fts", fts_ids), ("phrase", phrase_ids), ("vector", vec_ids)):
        for rank, cid in enumerate(ids):
            scores[cid] = scores.get(cid, 0.0) + WEIGHTS[name] / (RRF_K + rank + 1)
            signals.setdefault(cid, {})[name] = rank + 1
    # Coverage bonus: a chunk containing most of the question's word pairs is very likely the answer.
    for cid, cov in phrase_hits:
        if cov >= 0.4:
            scores[cid] += COVERAGE_BONUS * cov * cov
            signals[cid]["phrase_coverage"] = round(cov, 2)
    results = []
    excluded = []
    doc_cache: dict[str, dict] = {}
    for cid, sc in sorted(scores.items(), key=lambda kv: -kv[1])[: max(limit * 6, 40)]:
        ch = c.execute("SELECT * FROM chunks WHERE id=?", (cid,)).fetchone()
        if ch is None:
            continue
        doc = doc_cache.get(ch["document_id"]) or _doc_meta(c, ch["document_id"])
        doc_cache[ch["document_id"]] = doc
        if authorities and doc["authority"] not in authorities:
            continue
        verdict, why = applicability(doc, vehicle)
        item = {
            "chunk_id": cid, "heading": ch["heading"], "text": ch["text"], "kind": ch["kind"],
            "warnings": jloads(ch["warnings"], []), "anchor": ch["anchor"],
            "score": round(sc * APPLICABILITY_FACTOR.get(verdict, 1.0) * AUTHORITY_FACTOR.get(doc["authority"], 1.0), 6),
            "signals": signals.get(cid, {}),
            "applicability": {"verdict": verdict, "explanation": why},
            "document": {k: doc[k] for k in ("id", "doc_key", "title", "source_id", "publisher", "authority", "doc_type",
                                              "canonical_url", "revision", "publication_date", "retrieval_date",
                                              "procedure_id", "section_path", "models", "generations", "drive_side",
                                              "status", "license_note", "region", "config_labels")},
        }
        if verdict == "not_applicable" and not include_not_applicable:
            excluded.append({"document": doc["title"], "reason": why})
            continue
        results.append(item)
    results.sort(key=lambda r: -r["score"])
    # Collapse: at most 2 chunks per document in the top list, so one long procedure cannot crowd out others.
    per_doc: dict[str, int] = {}
    final = []
    for r in results:
        k = r["document"]["id"]
        if per_doc.get(k, 0) >= 2:
            continue
        per_doc[k] = per_doc.get(k, 0) + 1
        final.append(r)
        if len(final) >= limit:
            break
    for cid in excluded_probe:
        ch = c.execute("SELECT document_id FROM chunks WHERE id=?", (cid,)).fetchone()
        if ch is None:
            continue
        doc = doc_cache.get(ch["document_id"]) or _doc_meta(c, ch["document_id"])
        doc_cache[ch["document_id"]] = doc
        verdict, why = applicability(doc, vehicle)
        if verdict == "not_applicable":
            excluded.append({"document": doc["title"], "reason": why})
    seen_ex = set()
    excluded = [e for e in excluded if not (e["document"] in seen_ex or seen_ex.add(e["document"]))]
    return {
        "query": query,
        "results": final,
        "identifiers": matched_ids,
        "vector_status": vec_status,
        "excluded_not_applicable": excluded[:10],
    }


def get_chunk(chunk_id: int) -> dict | None:
    c = get_conn()
    ch = c.execute("SELECT * FROM chunks WHERE id=?", (chunk_id,)).fetchone()
    if not ch:
        return None
    return {"chunk_id": ch["id"], "heading": ch["heading"], "text": ch["text"], "warnings": jloads(ch["warnings"], []),
            "document": _doc_meta(c, ch["document_id"])}


def index_embeddings(batch_size: int = 32, max_chunks: int | None = None, progress=None) -> dict:
    """Embed chunks that have no embedding (or a different model's). Resumable."""
    from ..config import get_settings

    model = get_settings().embed_model
    c = get_conn()
    done = 0
    while True:
        rows = c.execute(
            """SELECT ch.id, d.title, ch.text FROM chunks ch JOIN documents d ON d.id=ch.document_id
               WHERE d.status='active' AND (ch.embedding IS NULL OR ch.embedding_model != ?) LIMIT ?""",
            (model, batch_size)).fetchall()
        if not rows:
            break
        vecs = embed_texts([r["text"][:6000] for r in rows], kind="document")
        with tx(c):
            for r, v in zip(rows, vecs):
                c.execute("UPDATE chunks SET embedding=?, embedding_model=? WHERE id=?",
                          (np.asarray(v, dtype=np.float32).tobytes(), model, r["id"]))
        done += len(rows)
        if progress:
            progress(done)
        if max_chunks and done >= max_chunks:
            break
    invalidate_cache()
    remaining = c.execute(
        """SELECT count(*) FROM chunks ch JOIN documents d ON d.id=ch.document_id
           WHERE d.status='active' AND (ch.embedding IS NULL OR ch.embedding_model != ?)""", (model,)).fetchone()[0]
    return {"embedded": done, "remaining": remaining, "model": model}


def expand_references(results: list[dict], vehicle: dict | None, question: str, max_docs: int = 2) -> list[dict]:
    """Follow manufacturer cross-references ("refer to procedure") from the top applicable results.

    A referenced procedure is included even when its own title names another variant, because the applicable
    procedure explicitly directs the reader to it. It is labelled verdict="referenced" so the user sees why.
    """
    c = get_conn()
    have = {r["document"]["id"] for r in results}
    qwords = set(re.findall(r"[a-z]{4,}", question.lower()))
    candidates: list[tuple[int, dict, dict]] = []
    for parent in results[:3]:
        if parent["applicability"]["verdict"] not in ("applies", "unrestricted"):
            continue
        pdoc = _doc_meta(c, parent["document"]["id"])
        for rel in pdoc["related"]:
            row = c.execute("SELECT id FROM documents WHERE doc_key=? AND status='active'",
                            (f"{pdoc['source_id']}:{rel['target']}",)).fetchone()
            if not row or row["id"] in have:
                continue
            doc = _doc_meta(c, row["id"])
            overlap = len(qwords & set(re.findall(r"[a-z]{4,}", doc["title"].lower())))
            candidates.append((overlap, doc, parent))
    added: list[dict] = []
    for overlap, doc, parent in sorted(candidates, key=lambda t: -t[0]):
        if len(added) >= max_docs or doc["id"] in have or overlap == 0:
            continue
        have.add(doc["id"])
        verdict, why = applicability(doc, vehicle)
        if verdict == "not_applicable":
            verdict, why = "referenced", (f"Referenced by '{parent['document']['title']}', which applies to your vehicle "
                                          f"(manufacturer cross-reference). Its own title names: {', '.join(doc['generations']) or 'n/a'}.")
        for ch in c.execute("SELECT * FROM chunks WHERE document_id=? AND kind != 'overview' ORDER BY ordinal LIMIT 2",
                            (doc["id"],)):
            added.append({
                "chunk_id": ch["id"], "heading": ch["heading"], "text": ch["text"], "kind": ch["kind"],
                "warnings": jloads(ch["warnings"], []), "anchor": ch["anchor"], "score": 0.0,
                "signals": {"cross_reference": parent["chunk_id"]},
                "applicability": {"verdict": verdict, "explanation": why},
                "document": {k: doc[k] for k in ("id", "doc_key", "title", "source_id", "publisher", "authority",
                                                  "doc_type", "canonical_url", "revision", "publication_date",
                                                  "retrieval_date", "procedure_id", "section_path", "models",
                                                  "generations", "drive_side", "status", "license_note",
                                                  "region", "config_labels")},
            })
    return added
