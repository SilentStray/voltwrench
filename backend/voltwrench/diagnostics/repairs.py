"""Repair projects and the diagnostic record.

Entry kinds follow the diagnostic lifecycle. Evidence rules are enforced here, not in the UI:
  * confirmed_fault must cite at least one test_failed or measurement entry of the same repair.
  * repair_performed requires a confirmed_fault.
  * post_repair_verification requires a repair_performed.
A suspected cause can never be stored as confirmed without that evidence.
"""
from __future__ import annotations

import json

from ..db import get_conn, jloads, tx

ENTRY_KINDS = [
    "reported_symptom", "diagnostic_code", "note", "suspected_cause", "test_required", "test_passed", "test_failed",
    "measurement", "confirmed_fault", "repair_performed", "post_repair_verification", "part_used", "cost",
    "assistant_answer",
]
REPAIR_STATUSES = ["open", "diagnosing", "repairing", "verifying", "closed"]
EVIDENCE_KINDS = {"test_failed", "measurement"}


class RepairError(ValueError):
    pass


def _entries(repair_id: int) -> list[dict]:
    rows = get_conn().execute("SELECT * FROM repair_entries WHERE repair_id=? ORDER BY id", (repair_id,)).fetchall()
    return [{**dict(r), "evidence": jloads(r["evidence"], [])} for r in rows]


def get_repair(rid: int) -> dict | None:
    r = get_conn().execute("SELECT * FROM repairs WHERE id=?", (rid,)).fetchone()
    if not r:
        return None
    return {**dict(r), "entries": _entries(rid)}


def list_repairs(vehicle_id: int | None = None) -> list[dict]:
    q, a = "SELECT * FROM repairs", []
    if vehicle_id:
        q += " WHERE vehicle_id=?"
        a.append(vehicle_id)
    q += " ORDER BY updated_at DESC"
    out = []
    for r in get_conn().execute(q, a):
        d = dict(r)
        d["entry_count"] = get_conn().execute("SELECT count(*) FROM repair_entries WHERE repair_id=?",
                                              (r["id"],)).fetchone()[0]
        out.append(d)
    return out


def create_repair(title: str, vehicle_id: int | None, mileage: str | None = None) -> dict:
    if not title.strip():
        raise RepairError("Title required")
    with tx() as c:
        rid = c.execute("INSERT INTO repairs(vehicle_id, title, mileage) VALUES (?,?,?)",
                        (vehicle_id, title.strip(), mileage)).lastrowid
    return get_repair(rid)


def update_repair(rid: int, **fields) -> dict:
    allowed = {k: v for k, v in fields.items() if k in ("title", "status", "mileage", "cost") and v is not None}
    if "status" in allowed and allowed["status"] not in REPAIR_STATUSES:
        raise RepairError(f"Invalid status {allowed['status']}")
    if allowed.get("status") == "closed":
        kinds = {e["kind"] for e in _entries(rid)}
        if "repair_performed" in kinds and "post_repair_verification" not in kinds:
            raise RepairError("Record a post-repair verification before closing a repair in which work was performed.")
    if allowed:
        sets = ", ".join(f"{k}=?" for k in allowed)
        with tx() as c:
            c.execute(f"UPDATE repairs SET {sets}, updated_at=datetime('now') WHERE id=?", (*allowed.values(), rid))
    return get_repair(rid)


def add_entry(rid: int, kind: str, text: str, value: str | None = None, unit: str | None = None,
              evidence: list | None = None) -> dict:
    if kind not in ENTRY_KINDS:
        raise RepairError(f"Unknown entry kind {kind!r}")
    if not get_repair(rid):
        raise RepairError("Repair not found")
    entries = {e["id"]: e for e in _entries(rid)}
    evidence = list(evidence or [])
    if kind == "confirmed_fault":
        ev_ok = [e for e in evidence if isinstance(e, int) and e in entries and entries[e]["kind"] in EVIDENCE_KINDS]
        if not ev_ok:
            raise RepairError("A confirmed fault must reference at least one recorded failed test or measurement "
                              "from this repair as evidence. Record it as a suspected cause until then.")
    if kind == "repair_performed" and not any(e["kind"] == "confirmed_fault" for e in entries.values()):
        raise RepairError("Record the confirmed fault (with evidence) before recording a repair.")
    if kind == "post_repair_verification" and not any(e["kind"] == "repair_performed" for e in entries.values()):
        raise RepairError("There is no recorded repair to verify.")
    if kind == "measurement" and (value is None or str(value).strip() == ""):
        raise RepairError("A measurement needs a value (and unit).")
    with tx() as c:
        c.execute("INSERT INTO repair_entries(repair_id, kind, text, value, unit, evidence) VALUES (?,?,?,?,?,?)",
                  (rid, kind, text.strip(), value, unit, json.dumps(evidence)))
        c.execute("UPDATE repairs SET updated_at=datetime('now') WHERE id=?", (rid,))
    return get_repair(rid)


def delete_repair(rid: int) -> None:
    with tx() as c:
        c.execute("DELETE FROM repair_entries WHERE repair_id=?", (rid,))
        c.execute("DELETE FROM repairs WHERE id=?", (rid,))
