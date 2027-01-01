"""Service Mode alerts, DTCs, and service bulletins lookup (Phase 3 / Issue #10).

Deterministic index over imported service manuals, service bulletins, and Service Mode release notes.
"""
from __future__ import annotations

from .db import get_conn, jloads
from .safety.policy import classify
from .vehicles.catalog import applicability
from .vehicles.profiles import get_vehicle


def _doc_dict(row) -> dict:
    d = dict(row)
    for f in ("models", "generations", "section_path", "related", "config_labels"):
        if f in d:
            d[f] = jloads(d.get(f), [])
    return d


def list_alerts(vehicle_id: int | None = None, q: str = "", limit: int = 200) -> dict:
    vehicle = get_vehicle(vehicle_id) if vehicle_id else None
    c = get_conn()
    rows = c.execute(
        """SELECT i.kind, i.value, i.document_id, d.title, d.models, d.generations,
                  d.drive_side, d.region, d.config_labels, d.status
           FROM identifiers i
           JOIN documents d ON d.id = i.document_id
           WHERE d.status = 'active' AND i.kind IN ('alert', 'dtc')""",
    ).fetchall()

    q_low = (q or "").strip().lower()
    doc_ok: dict[str, bool] = {}
    grouped: dict[tuple[str, str], dict] = {}
    for r in rows:
        did = r["document_id"]
        if did not in doc_ok:
            verdict, _ = applicability(_doc_dict(r), vehicle)
            doc_ok[did] = verdict != "not_applicable"
        if not doc_ok[did]:
            continue
        code, k, title = r["value"], r["kind"], r["title"] or ""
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
            if not entry["specialist"] and classify([("title", title)]).level >= 4:
                entry["specialist"] = True

    items = [
        {
            "code": e["code"], "kind": e["kind"], "count": e["count"],
            "procedures_count": len(e["doc_ids"]), "sample_titles": e["titles"],
            "specialist": e["specialist"],
        }
        for e in grouped.values()
    ]
    items.sort(key=lambda x: (-x["procedures_count"], x["code"]))

    # Also list any imported service bulletins / service mode release notes
    b_rows = c.execute(
        """SELECT id, title, doc_type, revision, publication_date, procedure_id,
                  models, generations, drive_side, region, config_labels, status
           FROM documents
           WHERE status = 'active' AND doc_type IN ('service_bulletin', 'service_mode_notes', 'bulletin')
           ORDER BY publication_date DESC, title"""
    ).fetchall()
    bulletins = []
    for r in b_rows:
        verdict, why = applicability(_doc_dict(r), vehicle)
        if verdict == "not_applicable":
            continue
        if q_low and q_low not in (r["title"] or "").lower():
            continue
        bulletins.append({
            "document_id": r["id"], "title": r["title"], "doc_type": r["doc_type"],
            "revision": r["revision"], "publication_date": r["publication_date"],
            "applicability": {"verdict": verdict, "explanation": why},
        })

    return {"alerts": items[:limit], "total_alerts": len(items), "bulletins": bulletins[:100]}


def alert_detail(code: str, vehicle_id: int | None = None) -> dict:
    norm = (code or "").strip().upper()
    vehicle = get_vehicle(vehicle_id) if vehicle_id else None
    c = get_conn()
    rows = c.execute(
        """SELECT i.kind, i.document_id, i.chunk_id, ch.heading, ch.text, ch.warnings,
                  d.title, d.procedure_id, d.models, d.generations, d.drive_side,
                  d.region, d.config_labels, d.status
           FROM identifiers i
           JOIN chunks ch ON ch.id = i.chunk_id
           JOIN documents d ON d.id = i.document_id
           WHERE d.status = 'active' AND upper(i.value) = ? AND i.kind IN ('alert', 'dtc')
           ORDER BY d.title, ch.id""",
        (norm,),
    ).fetchall()

    procedures = []
    seen: set[int] = set()
    any_specialist = False
    for r in rows:
        verdict, why = applicability(_doc_dict(r), vehicle)
        if verdict == "not_applicable" or r["chunk_id"] in seen:
            continue
        seen.add(r["chunk_id"])
        spec = classify([("title", r["title"] or ""), ("text", r["text"] or "")]).level >= 4
        any_specialist = any_specialist or spec
        text = r["text"] or ""
        idx = text.upper().find(norm)
        start = max(0, idx - 120) if idx >= 0 else 0
        procedures.append({
            "document_id": r["document_id"], "title": r["title"], "procedure_id": r["procedure_id"],
            "heading": r["heading"], "snippet": text[start:start + 360].strip(),
            "warnings": [w for w in jloads(r["warnings"], []) if w.get("level") in ("danger", "warning", "caution")],
            "specialist": spec,
            "applicability": {"verdict": verdict, "explanation": why},
        })
    return {
        "code": norm,
        "kind": rows[0]["kind"] if rows else "alert",
        "specialist": any_specialist,
        "procedures": procedures[:60],
    }
