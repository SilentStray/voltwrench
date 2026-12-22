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
    fastener_mismatches: int = 0

    @property
    def ok(self) -> bool:
        return not self.removed

    def as_dict(self) -> dict:
        return {"removed": self.removed, "fabricated_citations": self.fabricated_citations,
                "ungrounded_values": self.ungrounded_values, "weak_support": self.weak_support,
                "fastener_mismatches": self.fastener_mismatches,
                "passed": self.ok}


def _content_words(t: str) -> set[str]:
    return {w for w in _WORD.findall(t.lower()) if w not in _STOP}


def _norm_tokens(text: str) -> set[str]:
    return set(numeric_tokens(text))


_REL = re.compile(r"\b(?:attach(?:es|ed|ing)?|secur(?:e|es|ed|ing)|connect(?:s|ed|ing)?|mount(?:s|ed|ing)?|"
                  r"fix(?:es|ed|ing)?|fasten(?:s|ed|ing)?|hold(?:s|ing)?|install(?:s|ed|ing)?)\b[^.|;]{0,80}?"
                  r"\b(?:to|onto|on) (?:the )?([a-z0-9/ -]{2,60}?)(?=$|[.|;,()?!:]|\b(?:and|with|using|then|by|in|at|"
                  r"while|until|so|before|after|is|are|was|were|must|should|be|to|for|tighten\w*|torque\w*)\b)", re.I)
_SIDE = {"lh", "rh", "left", "right", "front", "rear", "upper", "lower", "inner", "outer", "new", "lh/rh", "the", "a"}


def relation_objects(text: str) -> set[str]:
    """Head nouns of 'attaches/secures/installs ... to <phrase>': what a fastener attaches TO.
    'to the LH rear brake caliper bracket' -> {'bracket'}; 'to the knuckle' -> {'knuckle'}."""
    out = set()
    for m in _REL.finditer(text or ""):
        words = [w for w in re.findall(r"[a-z][a-z-]*", m.group(1).lower()) if w not in _SIDE]
        if words:
            out.add(words[-1].rstrip("s") if len(words[-1]) > 3 else words[-1])
    return out


def value_contexts(source: str, token: str) -> list[str]:
    """Source steps / table rows that contain a normalized value token (e.g. '83Nm')."""
    units = re.split(r"\n(?=Step \d+\.)|\n(?=\|)", source or "")
    return [u.strip() for u in units if token in _norm_tokens(u)]


def _strip_listing(q: str) -> str:
    """Remove prefixes the model may copy from our spec listing: '- ★ 175 Nm - S2 - '."""
    return re.sub(r"^\s*-?\s*★?\s*(?:[\d.]+\s*\S+\s*-\s*)?S\d+\s*-\s*", "", q.strip())


def _squash(t: str) -> str:
    """Whitespace/case/punctuation-insensitive form used for verbatim quote matching."""
    t = re.sub(r"\[[^\]]*\]", " ", t or "")  # figure references and our own [qualifier] annotations
    return re.sub(r"[^a-z0-9.]+", " ", t.lower()).strip()


def check_item(item: dict, sources: dict[str, str], require_citation: bool,
               allowed_text: str = "", require_quote: bool = True) -> tuple[bool, list[str], dict]:
    """allowed_text: text whose identifiers may be repeated without a source (the user's own question)."""
    problems: list[str] = []
    text = str(item.get("text", "")).strip()
    # Models sometimes decorate ids ("S1 - Step 3. ...", "[S2]"): keep the leading source id. The id must still be one
    # that was actually supplied, so this cannot create a citation.
    cites = []
    for c in item.get("citations") or []:
        m = re.match(r"\s*\[?\s*(S\d+)\b", str(c))
        cid = m.group(1) if m else str(c).strip()
        if cid not in cites:
            cites.append(cid)
    item["citations"] = cites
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
    # A value must say what it is for: "25 Nm" alone is useless and dangerous to act on.
    if _norm_tokens(text):
        words = [w for w in re.findall(r"[a-z]{3,}", re.sub(r"\d+(?:\.\d+)?\s*[a-zA-Z°%Ω-]+", " ", text).lower())
                 if w not in _STOP and w not in {"torque", "value", "spec", "specification"}]
        if len(words) < 2:
            problems.append("a value must name the part or fastener it belongs to")
    # Deterministic anchoring: where does each value actually occur in the cited sources, and is it the same
    # fastener? (This, not the model's quote, is what the reader is shown.)
    anchors = []
    stmt_objects = relation_objects(text)
    for tok in _norm_tokens(text):
        ctxs = [x for c in good for x in value_contexts(sources[c], tok)]
        anchors += [x[:400] for x in ctxs[:2] if x[:400] not in anchors]
        if stmt_objects and ctxs:
            ctx_objects = set().union(*(relation_objects(x) for x in ctxs))
            if ctx_objects and not (stmt_objects & ctx_objects):
                problems.append(f"fastener mismatch: statement says 'to the {', '.join(sorted(stmt_objects))}' but "
                                f"{tok} in the source is for 'to the {', '.join(sorted(ctx_objects))}'")
                info["fastener_mismatch"] = True
    info["anchors"] = anchors
    # The model's quote is checked, but a missing/inexact quote is only fatal when no source location could be
    # found for the statement's values (the located source text replaces the quote).
    needs_quote = bool(_norm_tokens(text)) or any(k != "guid" for k, _ in ident.extract(text))
    if needs_quote and require_quote:
        quote = _strip_listing(str(item.get("quote") or ""))
        nq = _squash(quote)
        ok_quote = bool(quote) and any(nq and nq in _squash(sources[c]) for c in good) and \
            all(t in _norm_tokens(quote) for t in _norm_tokens(text)) and \
            len([w for w in re.findall(r"[a-z]{3,}", quote.lower()) if w not in _STOP]) >= 3
        if not ok_quote:
            if anchors:
                info["quote_replaced"] = True
            elif _norm_tokens(text):
                problems.append("no source text containing the stated value could be located")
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
            rep.fastener_mismatches += int(bool(info.get("fastener_mismatch")))
            rep.ungrounded_values += info["ungrounded"]
            if ok:
                clean = {**item, "type": typ, "support": info.get("support"), "source_context": info.get("anchors") or []}
                if info["weak"]:
                    clean["weak_support"] = True
                    rep.weak_support.append(item.get("text", "")[:120])
                (rep.statements if section == "statements" else rep.next_steps).append(clean)
            else:
                rep.removed.append({"section": section, "text": item.get("text"), "problems": problems})
    return rep
