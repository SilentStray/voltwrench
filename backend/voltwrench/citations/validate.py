"""Deterministic validation of model output (review findings VW-001 and VW-005).

The model never supplies a value, part number or code. Every user-visible model field is checked:

  statements / next_steps
    * types: documented_fact | hypothesis | general_guidance (anything else is rejected)
    * citations must be ids of sources actually supplied to the model (decorations such as "S1 - Step 3" are
      reduced to the id; unknown ids are rejected)
    * documented_fact must cite at least one supplied source
    * the text must not contain numbers with units, part numbers, correction codes, alert codes or DTCs
    * a statement may reference documented values only through `spec_keys`; each key must belong to a record from
      a supplied source that the statement cites, and the record must bind positively to the part the statement
      describes (binding.bind). Hypotheses and guidance may not reference values.
    * weak lexical support is flagged (not treated as proof)
  summary / missing_information
    * no values or identifiers; otherwise withheld
Values shown to the user are rendered from the stored records, never from model text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..assistant.binding import Desc, bind, describe
from ..ingestion import identifiers as ident
from ..ingestion.specs import numeric_tokens

FACT_TYPES = {"documented_fact"}
ALLOWED_TYPES = {"documented_fact", "hypothesis", "general_guidance"}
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
    value_violations: list[str] = field(default_factory=list)
    spec_binding_failures: int = 0
    weak_support: list[str] = field(default_factory=list)
    summary: str | None = None
    summary_withheld: list[str] = field(default_factory=list)
    missing_information: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.removed

    def as_dict(self) -> dict:
        return {"removed": self.removed, "fabricated_citations": self.fabricated_citations,
                "value_violations": self.value_violations, "spec_binding_failures": self.spec_binding_failures,
                "weak_support": self.weak_support, "summary_withheld": self.summary_withheld, "passed": self.ok}


def _content_words(t: str) -> set[str]:
    return {w for w in _WORD.findall(t.lower()) if w not in _STOP}


def text_violations(text: str, allowed_text: str = "") -> list[str]:
    """Values and identifiers are never accepted in model-written text."""
    problems = []
    toks = numeric_tokens(text)
    if toks:
        problems.append(f"contains value(s) {toks}: values are shown only from verified specification records")
    allowed = {v for _, v in ident.extract(allowed_text)}
    ids = [v for k, v in ident.extract(text) if k != "guid" and v not in allowed]
    if ids:
        problems.append(f"contains code/part number(s) {ids}: identifiers are shown only from the sources")
    return problems


def normalize_citations(raw) -> list[str]:
    cites = []
    for c in raw or []:
        m = re.match(r"\s*\[?\s*(S\d+)\b", str(c))
        cid = m.group(1) if m else str(c).strip()
        if cid not in cites:
            cites.append(cid)
    return cites


def check_item(item: dict, sources: dict[str, str], specs_by_key: dict[str, dict], applicability: dict[str, str],
               section: str, allowed_text: str = "") -> tuple[bool, list[str], dict]:
    problems: list[str] = []
    info: dict = {"fabricated": [], "values": [], "binding_failed": False}
    text = str(item.get("text", "")).strip()
    typ = item.get("type") or ("documented_fact" if section == "statements" else "general_guidance")
    if typ == "documented_spec":
        typ = "documented_fact"
    if typ not in ALLOWED_TYPES:
        problems.append(f"unknown statement type {typ!r}")
    if not text:
        problems.append("empty text")
    cites = normalize_citations(item.get("citations"))
    bad = [c for c in cites if c not in sources]
    if bad:
        problems.append(f"cites unknown source(s) {bad}")
        info["fabricated"] = bad
    good = [c for c in cites if c in sources]
    if typ in FACT_TYPES and not good:
        problems.append("documented fact without a valid citation")
    tv = text_violations(text, allowed_text)
    if tv:
        problems += tv
        info["values"] = numeric_tokens(text)
    keys = [str(k).strip() for k in item.get("spec_keys") or [] if str(k).strip()]
    rendered = []
    if keys and typ != "documented_fact":
        problems.append(f"{typ} may not reference documented values")
    desc = describe(text)
    for k in keys:
        rec = specs_by_key.get(k)
        if rec is None:
            problems.append(f"unknown specification key {k}")
            info["fabricated"].append(k)
            continue
        if rec["sid"] not in good:
            problems.append(f"specification {k} is from {rec['sid']}, which this statement does not cite")
            continue
        r = Desc(rec.get("fastener"), rec.get("component"), rec.get("destination"), rec.get("positions") or [])
        b = bind(desc, r, applicability.get(rec["sid"], "uncertain"))
        if b.status != "bound":
            problems.append(f"specification {k} ({rec['value_text']}, '{rec.get('clause', '')[:80]}') is not positively "
                            f"matched to the part described: {'; '.join(b.reasons) or 'identity not established'}")
            info["binding_failed"] = True
            continue
        rendered.append({"key": k, "value": rec["value_text"], "stage": rec.get("stage", 1),
                         "value_group": rec.get("value_group", "single"), "row": rec.get("clause") or rec["context"],
                         "qualifiers": rec.get("qualifiers") or [], "sid": rec["sid"], "title": rec.get("title")})
    info["rendered"] = rendered
    info["type"], info["citations"] = typ, good
    if good and text:
        sw = _content_words(text)
        cited_text = "\n".join(sources[c] for c in good)
        if sw:
            overlap = len(sw & _content_words(cited_text)) / len(sw)
            info["support"] = round(overlap, 2)
            info["weak"] = overlap < 0.35
    return (not problems), problems, info


def validate(output: dict, sources: dict[str, str], specs_by_key: dict[str, dict] | None = None,
             applicability: dict[str, str] | None = None, question: str = "") -> ValidationReport:
    specs_by_key = specs_by_key or {}
    applicability = applicability or {}
    rep = ValidationReport()
    for section in ("statements", "next_steps"):
        for item in output.get(section) or []:
            if not isinstance(item, dict):
                continue
            ok, problems, info = check_item(item, sources, specs_by_key, applicability, section, question)
            rep.fabricated_citations += info["fabricated"]
            rep.value_violations += info["values"]
            rep.spec_binding_failures += int(info["binding_failed"])
            if ok:
                clean = {"text": str(item.get("text", "")).strip(), "type": info["type"], "citations": info["citations"],
                         "specs": info["rendered"], "support": info.get("support"), "ai_written": True}
                if info.get("weak"):
                    clean["weak_support"] = True
                    rep.weak_support.append(clean["text"][:120])
                (rep.statements if section == "statements" else rep.next_steps).append(clean)
            else:
                rep.removed.append({"section": section, "text": item.get("text"), "problems": problems})
    summary = str(output.get("summary") or "").strip()
    sv = text_violations(summary, question) if summary else []
    if sv:
        rep.summary_withheld = sv
    else:
        rep.summary = summary or None
    for m in output.get("missing_information") or []:
        m = str(m).strip()
        if m and not text_violations(m, question):
            rep.missing_information.append(m)
    return rep
