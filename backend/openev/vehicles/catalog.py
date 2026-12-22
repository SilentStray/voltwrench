"""Vehicle catalog and applicability resolution."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

CATALOG_PATH = Path(__file__).with_name("catalog.yaml")

# Profile attributes, in display order. Every attribute carries a status.
PROFILE_ATTRIBUTES = [
    "model", "generation", "model_year", "production_date", "facility", "market", "drive_side", "trim",
    "motor_config", "battery_config", "battery_chemistry", "lv_architecture", "infotainment_hw",
    "autopilot_hw", "firmware", "retrofits", "component_revisions", "manufacturer",
]
STATUSES = ("verified", "user_supplied", "inferred", "unknown")


@lru_cache(maxsize=1)
def load_catalog() -> dict:
    return yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))


def model_ids() -> list[str]:
    return list(load_catalog()["models"].keys())


def generations_for_label(model: str, label: str) -> list[str]:
    m = load_catalog()["models"].get(model) or {}
    return list((m.get("doc_labels") or {}).get(label, []))


def doc_labels(model: str) -> dict[str, list[str]]:
    m = load_catalog()["models"].get(model) or {}
    return dict(m.get("doc_labels") or {})


def attr_value(vehicle: dict | None, name: str):
    if not vehicle:
        return None
    a = (vehicle.get("attributes") or {}).get(name) or {}
    if a.get("status") == "unknown":
        return None
    return a.get("value")


def applicability(doc: dict, vehicle: dict | None) -> tuple[str, str]:
    """Return (verdict, explanation). verdict: applies | not_applicable | uncertain | unrestricted.

    `applies` requires an explicit match; we never widen applicability by guessing.
    """
    if vehicle is None:
        return "uncertain", "No vehicle selected; applicability not checked."
    v_model = attr_value(vehicle, "model")
    d_models = doc.get("models") or []
    if not d_models:
        return "uncertain", "Document does not declare which models it covers."
    if v_model is None:
        return "uncertain", "Vehicle model is unknown."
    if v_model not in d_models:
        return "not_applicable", f"Document covers {', '.join(d_models)}; vehicle is {v_model}."
    d_gens = doc.get("generations") or []
    v_gen = attr_value(vehicle, "generation")
    side = doc.get("drive_side")
    v_side = attr_value(vehicle, "drive_side")
    if side and v_side and side != v_side:
        return "not_applicable", f"Document is for {side} vehicles; vehicle is {v_side}."
    if not d_gens:
        note = "Document is not restricted to a generation within this model."
        if side and not v_side:
            return "uncertain", f"Document is {side}-specific and the vehicle's drive side is unknown."
        return "unrestricted", note
    if v_gen is None:
        return "uncertain", f"Document applies only to generation(s) {', '.join(d_gens)}; vehicle generation unknown."
    if v_gen in d_gens:
        if side and not v_side:
            return "uncertain", f"Document is {side}-specific and the vehicle's drive side is unknown."
        return "applies", f"Document applies to generation {v_gen}."
    return "not_applicable", f"Document applies to generation(s) {', '.join(d_gens)}; vehicle is {v_gen}."
