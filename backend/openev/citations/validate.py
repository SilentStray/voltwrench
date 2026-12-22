"""Deterministic validation of model output against the retrieved sources.

Checks, per statement:
  1. Every citation id refers to a source actually supplied to the model (no fabricated citations).
  2. Factual statements (documented_fact / documented_spec) cite at least one source.
  3. Every numeric value with a unit (torque, voltage, pressure, capacity, ...) appears in a cited source.
  4. Every identifier (part number, correction code, alert code, DTC, connector) appears in a cited source.
  5. Lexical support: the statement shares enough content words with its cited sources; weak support
     is flagged (not silently accepted).
Statements failing 1-4 are removed and reported. Nothing is "repaired" by guessing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..ingestion import identifiers as ident
from ..ingestion.specs import numeric_tokens

FACT_TYPES = {"documented_fact", "documented_spec"}
_WORD = re.compile(r"[a-z][a-z0-9]{2,}")
_STOP = set("""the and for with that this from are was were have has had not but can may must should will
into onto then than when where which while your you its their there these those been being also only
each other such procedure vehicle step steps""".split())


@dataclass
class ValidationReport:
    statements: list[dict] = field(default_factory=list)
    next_steps: list[dict] = field(default_factory=list)
    removed: list[dict] = field(default_factory=list)
    fabricated_citations: list[str] = field(default_factory=list)
    ungrounded_values: list[str] = field(default_factory=list)
    weak_support: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.removed

    def as_dict(self) -> dict:
        return {"removed": self.removed, "fabricated_citations": self.fabricated_citations,
                "ungrounded_values": self.ungrounded_values, "weak_support": self.weak_support,
                "passed": self.ok}


def _content_words(t: str) -> set[str]:
    return {w for w in _WORD.findall(t.lower()) if w not in _STOP}


def _norm_tokens(text: str) -> set[str]:
    return set(numeric_tokens(text))


def check_item(item: dict, sources: dict[str, str], require_citation: bool,
               allowed_text: str = "") -> tuple[bool, list[str], dict]:
    """allowed_text: text whose identifiers may be repeated without a source (the user's own question)."""
    problems: list[str] = []
    text = str(item.get("text", "")).strip()
    cites = [str(c).strip() for c in (item.get("citations") or [])]
    info: dict = {"fabricated": [], "ungrounded": [], "weak": False}
    bad = [c for c in cites if c not in sources]
    if bad:
        problems.append(f"cites unknown source(s) {bad}")
        info["fabricated"] = bad
    good = [c for c in cites if c in sources]
    if require_citation and not good:
        problems.append("factual statement without a valid citation")
    cited_text = "\n".join(sources[c] for c in good)
    cited_nums = _norm_tokens(cited_text)
    for tok in _norm_tokens(text):
        if tok not in cited_nums:
            problems.append(f"value {tok} not found in cited source(s)")
            info["ungrounded"].append(tok)
    cited_ids = {v for _, v in ident.extract(cited_text + "\n" + allowed_text)}
    for kind, val in ident.extract(text):
        if kind == "guid":
            continue
        if val not in cited_ids:
            problems.append(f"{kind} {val} not found in cited source(s)")
            info["ungrounded"].append(val)
    if good and text:
        sw = _content_words(text)
        if sw:
            overlap = len(sw & _content_words(cited_text)) / len(sw)
            info["support"] = round(overlap, 2)
            if overlap < 0.35:
                info["weak"] = True
    return (not problems), problems, info


def validate(output: dict, sources: dict[str, str]) -> ValidationReport:
    rep = ValidationReport()
    for section in ("statements", "next_steps"):
        for item in output.get(section) or []:
            if not isinstance(item, dict):
                continue
            typ = item.get("type", "documented_fact" if section == "statements" else "general_guidance")
            ok, problems, info = check_item(item, sources, require_citation=typ in FACT_TYPES)
            rep.fabricated_citations += info["fabricated"]
            rep.ungrounded_values += info["ungrounded"]
            if ok:
                clean = {**item, "type": typ, "support": info.get("support")}
                if info["weak"]:
                    clean["weak_support"] = True
                    rep.weak_support.append(item.get("text", "")[:120])
                (rep.statements if section == "statements" else rep.next_steps).append(clean)
            else:
                rep.removed.append({"section": section, "text": item.get("text"), "problems": problems})
    return rep
