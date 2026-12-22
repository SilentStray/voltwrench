"""Structured specification extraction.

Values are stored exactly as written, with their unit, qualifiers and the full step text they came
from. Nothing is converted, rounded, or filled in. If a step contains several values (multi-stage
tightening), each is stored separately with the same context, so the sequence is never lost.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Number followed by a unit. Order matters: longer units first.
_UNIT_KIND = [
    (r"N\s?·?m|Nm", "Nm", "torque"),
    (r"lbs?[-\s]?ft|ft[-\s]?lbs?|lbf[-\s]?ft", "lb-ft", "torque"),
    (r"in[-\s]?lbs?|lbs?[-\s]?in|lbf[-\s]?in", "in-lb", "torque"),
    (r"kPa", "kPa", "pressure"),
    (r"psi", "psi", "pressure"),
    (r"bar", "bar", "pressure"),
    (r"mΩ|milliohms?", "mΩ", "resistance"),
    (r"kΩ|kilohms?", "kΩ", "resistance"),
    (r"Ω|ohms?", "Ω", "resistance"),
    (r"kV", "kV", "voltage"),
    (r"mV", "mV", "voltage"),
    (r"V(?:DC|AC)?", "V", "voltage"),
    (r"mA", "mA", "current"),
    (r"A", "A", "current"),
    (r"°\s?C", "°C", "temperature"),
    (r"°\s?F", "°F", "temperature"),
    (r"ml|mL", "mL", "capacity"),
    (r"(?:L|litres?|liters?)", "L", "capacity"),
    (r"mm", "mm", "length"),
    (r"kg", "kg", "mass"),
    (r"g", "g", "mass"),
    (r"%", "%", "ratio"),
]
_UNIT_RE = "|".join(f"(?P<u{i}>{p})" for i, (p, _, _) in enumerate(_UNIT_KIND))
SPEC_RE = re.compile(
    r"(?<![\w.])(?P<num>\d+(?:\.\d+)?(?:\s?(?:-|–|to)\s?\d+(?:\.\d+)?)?)\s?(?:" + _UNIT_RE + r")(?![\w%])"
)
ANGLE_RE = re.compile(r"(?<![\w.])\d+(?:\.\d+)?\s?°(?!\s?[CF])")

_QUALIFIERS = [
    (re.compile(r"\b(replace|new)\b[^.]{0,40}\b(bolt|nut|screw|fastener|washer|nyloc)s?\b|\bdo not re-?use\b|\bsingle[- ]use\b", re.I),
     "fastener must be replaced"),
    (re.compile(r"\b(then|plus|additional)\b[^.]{0,20}\d+\s?°", re.I), "torque plus angle"),
    (re.compile(r"\brepeat\b|\bstage\b|\bsequence\b", re.I), "multi-stage or sequenced tightening"),
    (re.compile(r"\bminimum\b|\bat least\b|\bmin\.?\b", re.I), "minimum"),
    (re.compile(r"\bmaximum\b|\bno more than\b|\bmax\.?\b", re.I), "maximum"),
    (re.compile(r"\bthread ?lock|loctite", re.I), "thread-locking compound specified"),
    (re.compile(r"\bsuspension (is )?(at )?ride height|vehicle on (its )?wheels|loaded\b", re.I),
     "tighten at specified load condition"),
]


@dataclass
class Spec:
    kind: str
    value_text: str
    value: float | None
    unit: str
    qualifiers: list[str] = field(default_factory=list)
    context: str = ""


def _unit_for(m: re.Match) -> tuple[str, str]:
    for i, (_, unit, kind) in enumerate(_UNIT_KIND):
        if m.group(f"u{i}"):
            return unit, kind
    raise AssertionError


def extract_specs(step_text: str, related_text: str = "") -> list[Spec]:
    """Extract specs from one step. `related_text` = admonitions attached to the same step."""
    out: list[Spec] = []
    quals_src = f"{step_text} {related_text}"
    quals = [q for pat, q in _QUALIFIERS if pat.search(quals_src)]
    # Torque tables: "| Description | Torque Value | Recommended Tools | Reuse/Replace | Notes |"
    if "|" in step_text:
        cells = [c.strip().lower() for c in step_text.split("|")]
        if "replace" in cells and "fastener must be replaced" not in quals:
            quals.append("fastener must be replaced (torque table: Replace)")
        elif "reuse" in cells:
            quals.append("fastener may be reused (torque table: Reuse)")
    if ANGLE_RE.search(step_text) and "torque plus angle" not in quals and re.search(r"\bangle\b|°", step_text):
        quals.append("angle value present in step")
    for m in SPEC_RE.finditer(step_text):
        unit, kind = _unit_for(m)
        num = m.group("num")
        # A bare "A" (amps) is too ambiguous unless preceded by a digit and followed by a fuse/current context.
        if unit == "A" and not re.search(r"fuse|current|amp|draw|load", step_text, re.I):
            continue
        try:
            value = float(num) if re.fullmatch(r"\d+(?:\.\d+)?", num) else None
        except ValueError:
            value = None
        out.append(Spec(kind=kind, value_text=m.group(0).strip(), value=value, unit=unit,
                        qualifiers=list(quals), context=step_text.strip()))
    return out


def numeric_tokens(text: str) -> list[str]:
    """Normalized numeric+unit tokens, used by answer validation."""
    toks = []
    for m in SPEC_RE.finditer(text or ""):
        unit, _ = _unit_for(m)
        num = re.sub(r"\s", "", m.group("num")).replace("–", "-").replace("to", "-")
        toks.append(f"{num}{unit}")
    return toks
