"""Electrical, connector, ground, fuse, and circuit lookup (Phase 4 — Issue #10).

Deterministic queries over imported service manuals and electrical reference documents,
respecting vehicle applicability and flagging high-voltage / specialist (risk level 4) circuits.
"""
from __future__ import annotations

from .db import get_conn, jloads
from .safety.policy import classify
from .vehicles.catalog import applicability
from .vehicles.profiles import get_vehicle

ELECTRICAL_ID_KINDS = ("connector", "ground", "fuse")
ELECTRICAL_SPEC_KINDS = ("voltage", "current", "resistance")


def _doc_dict(row) -> dict:
    d = dict(row)
    for f in ("models", "generations", "section_path", "related", "config_labels"):
        if f in d:
            d[f] = jloads(d.get(f), [])
    return d


def _is_applicable(doc: dict, vehicle: dict | None) -> tuple[bool, str, str]:
    verdict, why = applicability(doc, vehicle)
    return (verdict != "not_applicable"), verdict, why


def _is_specialist(title: str, text: str = "") -> bool:
    return classify([("title", title or ""), ("text", text or "")]).level >= 4


def overview(vehicle_id: int | None = None, q: str = "", kind: str | None = None, limit: int = 200) -> dict:
    """List distinct connectors, grounds, and fuses referenced in applicable active documents."""
    vehicle = get_vehicle(vehicle_id) if vehicle_id else None
    c = get_conn()
    kinds = (kind,) if kind in ELECTRICAL_ID_KINDS else ELECTRICAL_ID_KINDS
    placeholders = ",".join("?" * len(kinds))
    rows = c.execute(
        f"""SELECT i.kind, i.value, i.document_id, d.title, d.models, d.generations, d.drive_side,
                   d.region, d.config_labels, d.status
            FROM identifiers i
            JOIN documents d ON d.id = i.document_id
            WHERE d.status = 'active' AND i.kind IN ({placeholders})""",
        kinds,
    ).fetchall()

    q_low = (q or "").strip().lower()
    doc_ok: dict[str, bool] = {}
    grouped: dict[tuple[str, str], dict] = {}

    for r in rows:
        did = r["document_id"]
        if did not in doc_ok:
            ok, _, _ = _is_applicable(_doc_dict(r), vehicle)
            doc_ok[did] = ok
        if not doc_ok[did]:
            continue
        code = r["value"]
        k = r["kind"]
        title = r["title"] or ""
        if q_low and q_low not in code.lower() and q_low not in title.lower():
            continue
        entry = grouped.setdefault((k, code), {
            "code": code, "kind": k, "count": 0, "doc_ids": set(), "titles": [], "specialist": False
        })
        entry["count"] += 1
        if did not in entry["doc_ids"]:
            entry["doc_ids"].add(did)
            if len(entry["titles"]) < 4:
                entry["titles"].append(title)
            if not entry["specialist"] and _is_specialist(title):
                entry["specialist"] = True

    items = []
    counts = {"connector": 0, "ground": 0, "fuse": 0}
    for entry in grouped.values():
        counts[entry["kind"]] = counts.get(entry["kind"], 0) + 1
        items.append({
            "code": entry["code"],
            "kind": entry["kind"],
            "count": entry["count"],
            "procedures_count": len(entry["doc_ids"]),
            "sample_titles": entry["titles"],
            "specialist": entry["specialist"],
        })
    items.sort(key=lambda x: (-x["procedures_count"], -x["count"], x["code"]))

    # Summary spec counts for active docs (fast aggregate)
    spec_counts = {r["kind"]: r["n"] for r in c.execute(
        """SELECT s.kind, count(*) n FROM specs s JOIN documents d ON d.id = s.document_id
           WHERE d.status = 'active' AND s.kind IN ('voltage','current','resistance') GROUP BY s.kind"""
    ).fetchall()}
    return {
        "items": items[:limit],
        "total_items": len(items),
        "counts": {**counts, **{k: spec_counts.get(k, 0) for k in ELECTRICAL_SPEC_KINDS}},
    }


def detail(code: str, vehicle_id: int | None = None) -> dict:
    """Return procedures, verbatim warnings, co-occurring electrical codes (graph), and related electrical specs."""
    norm = (code or "").strip().upper()
    vehicle = get_vehicle(vehicle_id) if vehicle_id else None
    c = get_conn()
    rows = c.execute(
        """SELECT i.kind, i.document_id, i.chunk_id, ch.heading, ch.text, ch.warnings,
                  d.title, d.procedure_id, d.canonical_url, d.models, d.generations, d.drive_side,
                  d.region, d.config_labels, d.status
           FROM identifiers i
           JOIN chunks ch ON ch.id = i.chunk_id
           JOIN documents d ON d.id = i.document_id
           WHERE d.status = 'active' AND upper(i.value) = ? AND i.kind IN ('connector','ground','fuse')
           ORDER BY d.title, ch.id""",
        (norm,),
    ).fetchall()

    kind = rows[0]["kind"] if rows else "connector"
    procedures = []
    seen_chunks: set[int] = set()
    doc_ids: list[str] = []
    any_specialist = False

    for r in rows:
        ok, verdict, why = _is_applicable(_doc_dict(r), vehicle)
        if not ok:
            continue
        if r["chunk_id"] in seen_chunks:
            continue
        seen_chunks.add(r["chunk_id"])
        if r["document_id"] not in doc_ids:
            doc_ids.append(r["document_id"])
        spec_flag = _is_specialist(r["title"], r["text"])
        any_specialist = any_specialist or spec_flag
        warnings = [w for w in jloads(r["warnings"], []) if w.get("level") in ("danger", "warning", "caution")]
        # Extract snippet around the connector code
        text = r["text"] or ""
        idx = text.upper().find(norm)
        start = max(0, idx - 140) if idx >= 0 else 0
        snippet = text[start:start + 360].strip()
        procedures.append({
            "document_id": r["document_id"],
            "title": r["title"],
            "procedure_id": r["procedure_id"],
            "heading": r["heading"],
            "snippet": snippet,
            "warnings": warnings,
            "specialist": spec_flag,
            "applicability": {"verdict": verdict, "explanation": why},
        })

    related_codes: list[dict] = []
    related_specs: list[dict] = []
    if doc_ids:
        ph = ",".join("?" * len(doc_ids))
        rel_rows = c.execute(
            f"""SELECT kind, value, count(DISTINCT document_id) shared
                FROM identifiers
                WHERE document_id IN ({ph}) AND kind IN ('connector','ground','fuse') AND upper(value) != ?
                GROUP BY kind, value ORDER BY shared DESC, value LIMIT 25""",
            (*doc_ids, norm),
        ).fetchall()
        related_codes = [{"code": r["value"], "kind": r["kind"], "shared_procedures": r["shared"]} for r in rel_rows]

        sp_rows = c.execute(
            f"""SELECT s.kind, s.value_text, s.unit, s.context, s.qualifiers, d.title, d.id document_id
                FROM specs s JOIN documents d ON d.id = s.document_id
                WHERE s.document_id IN ({ph}) AND s.kind IN ('voltage','current','resistance')
                ORDER BY s.kind, s.id LIMIT 40""",
            doc_ids,
        ).fetchall()
        related_specs = [
            {"kind": r["kind"], "value_text": r["value_text"], "unit": r["unit"],
             "context": r["context"], "qualifiers": jloads(r["qualifiers"], []),
             "title": r["title"], "document_id": r["document_id"]}
            for r in sp_rows
        ]

    return {
        "code": norm,
        "kind": kind,
        "specialist": any_specialist,
        "procedures": procedures[:60],
        "related_codes": related_codes,
        "specs": related_specs,
    }


def electrical_specs(vehicle_id: int | None = None, kind: str | None = None, q: str = "", limit: int = 100) -> list[dict]:
    """Filterable lookup of voltage, current, and resistance specs in applicable active documents."""
    vehicle = get_vehicle(vehicle_id) if vehicle_id else None
    c = get_conn()
    kinds = (kind,) if kind in ELECTRICAL_SPEC_KINDS else ELECTRICAL_SPEC_KINDS
    ph = ",".join("?" * len(kinds))
    params: list = list(kinds)
    q_clause = ""
    if (q or "").strip():
        like = f"%{q.strip()}%"
        q_clause = " AND (d.title LIKE ? OR s.context LIKE ? OR s.value_text LIKE ?)"
        params.extend([like, like, like])
    rows = c.execute(
        f"""SELECT s.id, s.kind, s.value_text, s.unit, s.context, s.qualifiers,
                   d.id document_id, d.title, d.procedure_id, d.models, d.generations,
                   d.drive_side, d.region, d.config_labels, d.status
            FROM specs s JOIN documents d ON d.id = s.document_id
            WHERE d.status = 'active' AND s.kind IN ({ph}){q_clause}
            ORDER BY d.title, s.id LIMIT ?""",
        (*params, limit * 4),
    ).fetchall()
    out = []
    for r in rows:
        ok, verdict, _ = _is_applicable(_doc_dict(r), vehicle)
        if not ok:
            continue
        out.append({
            "id": r["id"],
            "kind": r["kind"],
            "value_text": r["value_text"],
            "unit": r["unit"],
            "context": r["context"],
            "qualifiers": jloads(r["qualifiers"], []),
            "document_id": r["document_id"],
            "title": r["title"],
            "procedure_id": r["procedure_id"],
            "applicability": verdict,
            "specialist": _is_specialist(r["title"], r["context"]),
        })
        if len(out) >= limit:
            break
    return out
