"""Parts, revision families, and special service tool lookup (Phase 4 — Issue #10).

Deterministic queries over imported manuals and user-supplied parts catalogues.
Tesla part numbers follow `XXXXXXX-YY-Z` where `XXXXXXX-YY` is the base part and `-Z` is the
revision letter. Grouping by base part surfaces observed revision families across imported
documentation without inventing unverified supersession claims.
"""
from __future__ import annotations

import re

from .db import get_conn, jloads
from .vehicles.catalog import applicability
from .vehicles.profiles import get_vehicle

PART_RE = re.compile(r"^(\d{7}-\d{2})-([A-Z])$")


def base_part(part_number: str) -> tuple[str, str | None]:
    m = PART_RE.match((part_number or "").strip().upper())
    if m:
        return m.group(1), m.group(2)
    return (part_number or "").strip().upper(), None


def _doc_dict(row) -> dict:
    d = dict(row)
    for f in ("models", "generations", "section_path", "related", "config_labels"):
        if f in d:
            d[f] = jloads(d.get(f), [])
    return d


def overview(vehicle_id: int | None = None, q: str = "", kind: str = "part_number",
             revisions_only: bool = False, limit: int = 200) -> dict:
    vehicle = get_vehicle(vehicle_id) if vehicle_id else None
    kind = kind if kind in ("part_number", "tool_number") else "part_number"
    c = get_conn()
    rows = c.execute(
        """SELECT i.value, i.document_id, d.title, d.models, d.generations, d.drive_side,
                  d.region, d.config_labels, d.status
           FROM identifiers i
           JOIN documents d ON d.id = i.document_id
           WHERE d.status = 'active' AND i.kind = ?""",
        (kind,),
    ).fetchall()

    q_low = (q or "").strip().lower()
    doc_ok: dict[str, bool] = {}
    grouped: dict[str, dict] = {}
    families: dict[str, set[str]] = {}

    for r in rows:
        did = r["document_id"]
        if did not in doc_ok:
            verdict, _ = applicability(_doc_dict(r), vehicle)
            doc_ok[did] = verdict != "not_applicable"
        if not doc_ok[did]:
            continue
        val = r["value"]
        bp, _ = base_part(val)
        families.setdefault(bp, set()).add(val)
        title = r["title"] or ""
        if q_low and q_low not in val.lower() and q_low not in title.lower():
            continue
        entry = grouped.setdefault(val, {
            "code": val, "base": bp, "kind": kind, "count": 0, "doc_ids": set(), "titles": []
        })
        entry["count"] += 1
        if did not in entry["doc_ids"]:
            entry["doc_ids"].add(did)
            if len(entry["titles"]) < 4:
                entry["titles"].append(title)

    items = []
    multi_rev_families = 0
    seen_multi: set[str] = set()
    for entry in grouped.values():
        sibs = sorted(families.get(entry["base"], {entry["code"]}))
        has_revs = len(sibs) > 1
        if has_revs and entry["base"] not in seen_multi:
            seen_multi.add(entry["base"])
            multi_rev_families += 1
        if revisions_only and not has_revs:
            continue
        items.append({
            "code": entry["code"],
            "base": entry["base"],
            "kind": entry["kind"],
            "count": entry["count"],
            "procedures_count": len(entry["doc_ids"]),
            "sample_titles": entry["titles"],
            "family_revisions": sibs,
        })
    items.sort(key=lambda x: (-len(x["family_revisions"]), -x["procedures_count"], -x["count"], x["code"]))
    return {
        "items": items[:limit],
        "total_items": len(items),
        "multi_revision_families": multi_rev_families,
    }


def detail(code: str, vehicle_id: int | None = None, kind: str = "part_number") -> dict:
    norm = (code or "").strip().upper()
    bp, rev = base_part(norm)
    vehicle = get_vehicle(vehicle_id) if vehicle_id else None
    c = get_conn()
    rows = c.execute(
        """SELECT i.kind, i.document_id, i.chunk_id, ch.heading, ch.text,
                  d.title, d.procedure_id, d.models, d.generations, d.drive_side,
                  d.region, d.config_labels, d.status
           FROM identifiers i
           JOIN chunks ch ON ch.id = i.chunk_id
           JOIN documents d ON d.id = i.document_id
           WHERE d.status = 'active' AND upper(i.value) = ? AND i.kind IN ('part_number', 'tool_number')
           ORDER BY d.title, ch.id""",
        (norm,),
    ).fetchall()

    procedures = []
    seen_chunks: set[int] = set()
    detected_kind = rows[0]["kind"] if rows else kind
    for r in rows:
        verdict, why = applicability(_doc_dict(r), vehicle)
        if verdict == "not_applicable":
            continue
        if r["chunk_id"] in seen_chunks:
            continue
        seen_chunks.add(r["chunk_id"])
        text = r["text"] or ""
        idx = text.upper().find(norm)
        start = max(0, idx - 120) if idx >= 0 else 0
        procedures.append({
            "document_id": r["document_id"],
            "title": r["title"],
            "procedure_id": r["procedure_id"],
            "heading": r["heading"],
            "snippet": text[start:start + 340].strip(),
            "applicability": {"verdict": verdict, "explanation": why},
        })

    # Find sibling revisions with the same base part (e.g. 1108272-00-A, 1108272-00-B)
    siblings = []
    if detected_kind == "part_number" and rev is not None:
        sib_rows = c.execute(
            """SELECT DISTINCT i.value, count(DISTINCT i.document_id) docs
               FROM identifiers i JOIN documents d ON d.id = i.document_id
               WHERE d.status = 'active' AND i.kind = 'part_number' AND i.value LIKE ?
               GROUP BY i.value ORDER BY i.value""",
            (f"{bp}-%",),
        ).fetchall()
        siblings = [{"code": r["value"], "procedures_count": r["docs"]} for r in sib_rows]

    return {
        "code": norm,
        "base": bp,
        "revision": rev,
        "kind": detected_kind,
        "siblings": siblings,
        "procedures": procedures[:60],
    }
