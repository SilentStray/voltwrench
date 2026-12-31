"""Vehicle catalog and applicability resolution."""
from __future__ import annotations

import re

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


def _base_applicability(doc: dict, vehicle: dict | None) -> tuple[str, str]:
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


_CONFIG_ATTRS = ("trim", "motor_config", "battery_config", "component_revisions", "retrofits", "market")


def applicability(doc: dict, vehicle: dict | None) -> tuple[str, str]:
    """Model/generation/drive side, then region and configuration qualifiers from the document title.

    Region mismatch -> not applicable. Region or configuration that cannot be confirmed from the profile ->
    uncertain (never assumed to apply, never silently dropped).
    """
    verdict, why = _base_applicability(doc, vehicle)
    if verdict == "not_applicable" or vehicle is None:
        return verdict, why
    import json as _json
    region = doc.get("region")
    labels = doc.get("config_labels") or []
    if isinstance(labels, str):
        labels = _json.loads(labels or "[]")
    notes = []
    if region:
        market = str(attr_value(vehicle, "market") or "").lower()
        regions = [r.strip() for r in region.split(",")]
        if market:
            if not any(r.lower() in market or market in r.lower() for r in regions):
                return "not_applicable", f"Document is for {region}; vehicle market is {attr_value(vehicle, 'market')}."
        else:
            notes.append(f"region-specific ({region}); vehicle market unknown")
    if labels:
        known = " ".join(str(attr_value(vehicle, a) or "") for a in _CONFIG_ATTRS).lower()
        if not any(lab.lower() in known for lab in labels):
            for lab in labels:
                for options in (load_catalog().get("config_groups") or {}).values():
                    mine = next((o for o in options if lab.lower() in (x.lower() for x in o)), None)
                    if mine is None:
                        continue
                    if any(re.search(rf"\b{re.escape(x.lower())}\b", known) for x in mine):
                        return verdict, why  # a synonym of this option is in the profile
                    other = next((x for o in options if o is not mine for x in o
                                  if re.search(rf"\b{re.escape(x.lower())}\b", known)), None)
                    if other and all(any(lab2.lower() in (x.lower() for x in o) for o in options) for lab2 in labels):
                        return "not_applicable", f"Procedure is for {', '.join(labels)}; vehicle profile says {other}."
            notes.append(f"specific to configuration: {', '.join(labels)} — confirm your vehicle has it")
    if notes:
        return "uncertain", why + " " + "; ".join(notes).capitalize() + "."
    return verdict, why



def _group_options(labels: list[str]) -> tuple[dict[str, set[int]], set[str]]:
    """Map configuration labels to {group: option indexes}; return labels that belong to no group separately."""
    groups = load_catalog().get("config_groups") or {}
    out: dict[str, set[int]] = {}
    ungrouped: set[str] = set()
    for lab in labels or []:
        hit = False
        for gname, options in groups.items():
            for i, opt in enumerate(options):
                if lab.lower() in (x.lower() for x in opt):
                    out.setdefault(gname, set()).add(i)
                    hit = True
        if not hit:
            ungrouped.add(lab.lower())
    return out, ungrouped


def scopes_overlap(a: dict, b: dict) -> bool | None:
    """Can one vehicle be covered by both documents? (VW-004)

    True  - the scopes certainly intersect (unrestricted attributes intersect everything)
    False - they certainly do not (disjoint models, generations, drive sides, regions or exclusive config options)
    None  - unknown (e.g. different configuration labels that belong to no known exclusive group)
    Superseded revisions never take part (callers pass active documents only).
    """
    def norm(v):
        if isinstance(v, str):
            import json as _j
            try:
                v = _j.loads(v)
            except ValueError:
                v = [x.strip() for x in v.split(",") if x.strip()]
        return [x for x in (v or [])]
    if a.get("status") == "superseded" or b.get("status") == "superseded":
        return False
    for f in ("models", "generations"):
        va, vb = set(norm(a.get(f))), set(norm(b.get(f)))
        if va and vb and not (va & vb):
            return False
    if a.get("drive_side") and b.get("drive_side") and a["drive_side"] != b["drive_side"]:
        return False
    ra, rb = set(norm(a.get("region"))), set(norm(b.get("region")))
    if ra and rb and not (ra & rb):
        return False
    ga, ua = _group_options(norm(a.get("config_labels")))
    gb, ub = _group_options(norm(b.get("config_labels")))
    for g in set(ga) & set(gb):
        if not (ga[g] & gb[g]):
            return False
    if ua and ub and ua != ub:
        return None
    pa, pb = a.get("production_range"), b.get("production_range")
    if pa and pb and pa != pb:
        return None  # production ranges are not yet structured; treat differing ranges as unknown
    return True
