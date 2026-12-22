"""Vehicle profile storage. Every attribute records how it is known."""
from __future__ import annotations

import json

from ..db import get_conn, jloads, tx
from .catalog import PROFILE_ATTRIBUTES, STATUSES, model_ids
from .vin import decode_vin, normalize_vin


class ProfileError(ValueError):
    pass


def _clean_attributes(attrs: dict) -> dict:
    out = {}
    for name, a in (attrs or {}).items():
        if name not in PROFILE_ATTRIBUTES:
            raise ProfileError(f"Unknown attribute {name!r}")
        if not isinstance(a, dict):
            a = {"value": a, "status": "user_supplied"}
        status = a.get("status", "user_supplied")
        if status not in STATUSES:
            raise ProfileError(f"Invalid status {status!r} for {name}")
        value = a.get("value")
        if value in ("", None):
            status, value = "unknown", None
        if name == "model" and value is not None and value not in model_ids():
            raise ProfileError(f"Unknown model {value!r}")
        out[name] = {"value": value, "status": status, "source": a.get("source") or (
            "entered by user" if status == "user_supplied" else None), "note": a.get("note")}
    return out


def _row(r) -> dict:
    d = dict(r)
    d["attributes"] = jloads(d["attributes"], {})
    for name in PROFILE_ATTRIBUTES:
        d["attributes"].setdefault(name, {"value": None, "status": "unknown", "source": None, "note": None})
    return d


def list_vehicles() -> list[dict]:
    return [_row(r) for r in get_conn().execute("SELECT * FROM vehicles ORDER BY id")]


def get_vehicle(vid: int) -> dict | None:
    r = get_conn().execute("SELECT * FROM vehicles WHERE id=?", (vid,)).fetchone()
    return _row(r) if r else None


def create_vehicle(label: str, vin: str | None = None, attributes: dict | None = None) -> dict:
    attrs: dict = {}
    if vin:
        dec = decode_vin(vin)
        vin = dec.vin
        if dec.valid_format:
            for k, v in dec.attributes.items():
                attrs[k] = {**v, "note": None}
    # Explicit user entries override inferred values (and are recorded as user_supplied).
    attrs.update(_clean_attributes(attributes or {}))
    with tx() as c:
        cur = c.execute(
            "INSERT INTO vehicles(label, vin, attributes) VALUES (?,?,?)",
            (label.strip() or "My vehicle", normalize_vin(vin) if vin else None, json.dumps(attrs)),
        )
        vid = cur.lastrowid
    return get_vehicle(vid)


def update_vehicle(vid: int, label: str | None = None, attributes: dict | None = None) -> dict:
    v = get_vehicle(vid)
    if not v:
        raise ProfileError("Vehicle not found")
    attrs = {k: a for k, a in v["attributes"].items() if a.get("status") != "unknown"}
    attrs.update(_clean_attributes(attributes or {}))
    with tx() as c:
        c.execute(
            "UPDATE vehicles SET label=?, attributes=?, updated_at=datetime('now') WHERE id=?",
            (label if label is not None else v["label"], json.dumps(attrs), vid),
        )
    return get_vehicle(vid)


def delete_vehicle(vid: int) -> None:
    with tx() as c:
        c.execute("UPDATE repairs SET vehicle_id=NULL WHERE vehicle_id=?", (vid,))
        c.execute("DELETE FROM vehicles WHERE id=?", (vid,))
