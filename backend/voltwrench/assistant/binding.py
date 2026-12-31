"""Positive, row-level binding of critical specifications (review finding VW-001).

A torque value is only presented as the answer to a question when the specification record it comes from is
positively matched to the fastener the question asks about:

  * fastener type (bolt / nut / screw / lug nut ...)        - compatible when both are known
  * component being fastened ("rear caliper")               - head noun must match; question words must be present
  * destination ("to the bracket")                          - must match when the question names one
  * position (LH/RH, front/rear, upper/lower, inner/outer)  - must not contradict
  * configuration / applicability of the source document   - must be applies / unrestricted / referenced
  * tightening stages and alternative values in the same row - always rendered together, never one picked

Anything that cannot be positively bound is NOT given as an answer (the caller abstains), and several bound
records with different values are presented as ambiguous or conflicting, never reduced to a single value.
Values are rendered from the stored records, never from model text.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

FASTENER_HEADS = ("bolt", "nut", "screw", "stud", "rivet", "clamp", "union", "plug", "valve", "fastener", "clip")
FASTENER_RE = re.compile(
    r"\b((?:(?:patch|shoulder|flange|flanged|torx|allen|hex|security|nyloc|lug|tube|bleed|banjo|drain|"
    r"fill|filler|level|pivot|ground|earth|captive|m\d+)\s+)*"
    r"(?:bolt|nut|screw|stud|rivet|clamp|union|plug|valve|fastener)s?)\b", re.I)
VERB = (r"(?:attach(?:es|ed|ing)?|secur(?:e|es|ed|ing)|connect(?:s|ed|ing)?|hold(?:s|ing)?|fix(?:es|ed|ing)?|"
        r"fasten(?:s|ed|ing)?|mount(?:s|ed|ing)?|retain(?:s|ed|ing)?|install(?:s|ed|ing)?|position(?:s|ed|ing)?)")
REL_RE = re.compile(VERB + r"\s+(?:the\s+)?(?P<comp>[a-z0-9/ -]{2,70}?)\s+(?:to|onto|on)\s+(?:the\s+|its\s+)?"
                    r"(?P<dest>[a-z0-9/ -]{2,70}?)(?=$|[.|;,()?!:]|\s+(?:and|with|using|then|by|in|at|while|until|so|"
                    r"before|after|is|are|was|were|have|has|had|use|uses|require|requires|need|needs|must|should|be|for|tighten\w*|torque\w*)\b)", re.I)
REL2_RE = re.compile(VERB + r"\s+(?:the\s+)?(?P<comp>[a-z0-9/ -]{2,70}?)(?=$|[.|;,()?!:]|\s+(?:and|with|using|then|by|in|at|"
                     r"while|until|is|are|was|were|have|has|had|use|uses|require|requires|need|needs|must|should|be|for|tighten\w*|torque\w*)\b)", re.I)
# "Install the X onto the Y" / "Remove the X" with no fastener named.
POSITIONS = {"lh": "side", "rh": "side", "left": "side", "right": "side", "front": "fore_aft", "rear": "fore_aft",
             "upper": "height", "lower": "height", "inner": "inout", "outer": "inout", "forward": "fore_aft",
             "rearward": "fore_aft"}
_POS_NORM = {"left": "lh", "right": "rh", "forward": "front", "rearward": "rear"}
_DROP = set("""the a an its their this that these those of for and or with from into onto on in at by to new existing
x2 x3 x4 x5 x6 x8 brake note tip caution warning step install remove refit torque fully tighten a/c ac""".split()) | set(POSITIONS)
_INTENT = re.compile(r"\b(torque|tighten\w*|how tight|ft-?lbs?|lbs?-?ft|nm|newton|spec(?:ification)?s?)\b", re.I)


def _norm(words: list[str]) -> list[str]:
    return [w[:-1] if w.endswith("s") and len(w) > 3 and not w.endswith("ss") else w for w in words]


def _phrase_tokens(text: str | None) -> list[str]:
    if not text:
        return []
    t = re.sub(r"\(x\d+\)|\bx\d+\b|\d+(?:\.\d+)?\s*\S*", " ", text.lower())
    return _norm([w for w in re.findall(r"[a-z][a-z/-]*", t) if w not in _DROP])


def _positions(text: str) -> set[str]:
    return {_POS_NORM.get(w, w) for w in re.findall(r"[a-z]+", (text or "").lower()) if w in POSITIONS}


@dataclass
class Desc:
    fastener: str | None = None          # "lug nut", "bolt"
    component: str | None = None         # "rear caliper"
    destination: str | None = None       # "bracket"
    positions: list[str] = field(default_factory=list)

    @property
    def fastener_head(self) -> str | None:
        return _phrase_tokens(self.fastener)[-1] if self.fastener and _phrase_tokens(self.fastener) else None

    def as_dict(self) -> dict:
        return asdict(self)


def describe(text: str) -> Desc:
    """Structured description of the fastener a sentence/row talks about."""
    t = re.sub(r"\[[^\]]*\]", " ", text or "")
    t = re.sub(r"\s+", " ", t).strip()
    low = t.lower()
    d = Desc(positions=sorted(_positions(low)))
    fm = FASTENER_RE.search(low)
    if fm:
        d.fastener = " ".join(_phrase_tokens(fm.group(1))) or None
    rm = REL_RE.search(low)
    if rm:
        comp = " ".join(_phrase_tokens(rm.group("comp")))
        # "bolts that attach X to Y": drop the fastener words if they were captured into the component
        if d.fastener:
            comp = " ".join(w for w in comp.split() if w not in d.fastener.split())
        d.component = comp or None
        d.destination = " ".join(_phrase_tokens(rm.group("dest"))) or None
    elif fm and REL2_RE.search(low[fm.end():]):
        # "the bolt securing the seat belt upper anchor point" (no destination named)
        comp = " ".join(_phrase_tokens(REL2_RE.search(low[fm.end():]).group("comp")))
        d.component = comp or None
    elif fm:
        # "front brake caliper bolts", "wheel lug nuts": the words before the fastener name the component
        before = low[:fm.start()]
        before = re.split(r"\b(?:for|of|the|what|is|are|torque|on|my|which)\b", before)[-1]
        comp = " ".join(w for w in _phrase_tokens(before) if w not in {"torque", "spec", "value", "what"})
        d.component = comp or None
    else:
        m = re.search(r"\b(?:remove|install|refit|tighten|fit)\s+(?:the\s+)?([a-z][a-z /-]{2,40}?)(?=\s*\(|$|[.,;])", low)
        if m:
            d.component = " ".join(_phrase_tokens(m.group(1))) or None
    return d


def is_spec_question(question: str) -> bool:
    return bool(_INTENT.search(question or ""))


def _head(phrase: str | None) -> str | None:
    toks = _phrase_tokens(phrase)
    return toks[-1] if toks else None


def _match_phrase(q: str | None, r: str | None) -> bool | None:
    """True: same head noun and all question words present. False: contradicts. None: unknown (one side missing)."""
    if not q or not r:
        return None
    qt, rt = _phrase_tokens(q), _phrase_tokens(r)
    if not qt or not rt:
        return None
    if qt[-1] != rt[-1]:
        return False
    return set(qt) <= set(rt) or None  # same head but extra unconfirmed words in the question -> not positive


def _positions_conflict(q: list[str], r: list[str]) -> bool:
    for axis in set(POSITIONS.values()):
        qa = {p for p in q if POSITIONS.get(p) == axis}
        ra = {p for p in r if POSITIONS.get(p) == axis}
        if qa and ra and not (qa & ra):
            return True
    return False


@dataclass
class BindResult:
    status: str                     # bound | rejected | unknown
    reasons: list[str] = field(default_factory=list)


def bind(q: Desc, r: Desc, applicability_verdict: str) -> BindResult:
    reasons: list[str] = []
    if applicability_verdict not in ("applies", "unrestricted", "referenced"):
        return BindResult("rejected", [f"source applicability is '{applicability_verdict}'"])
    if _positions_conflict(q.positions, r.positions):
        return BindResult("rejected", [f"position {q.positions} contradicts {r.positions}"])
    comp = _match_phrase(q.component, r.component)
    dest = _match_phrase(q.destination, r.destination)
    fast = None
    if q.fastener_head and r.fastener_head:
        fast = q.fastener_head == r.fastener_head
    if comp is False:
        return BindResult("rejected", [f"component '{q.component}' != '{r.component}'"])
    if dest is False:
        return BindResult("rejected", [f"destination '{q.destination}' != '{r.destination}'"])
    if q.destination and dest is None:
        return BindResult("unknown", [f"record does not state what it attaches to (question: '{q.destination}')"])
    if fast is False:
        reasons.append(f"fastener type '{q.fastener}' vs '{r.fastener}'")
        return BindResult("unknown", reasons)
    # Positive identity: the component matches, or (no component in the question) a specific fastener matches.
    if comp is True:
        return BindResult("bound", [])
    if q.component is None and fast and q.fastener and r.fastener and \
            set(_phrase_tokens(q.fastener)) <= set(_phrase_tokens(r.fastener)) and len(_phrase_tokens(q.fastener)) >= 2:
        return BindResult("bound", [])
    if q.component and r.component is None and fast and q.fastener and r.fastener and \
            _phrase_tokens(q.fastener) == _phrase_tokens(r.fastener) and len(_phrase_tokens(q.fastener)) >= 2:
        # "wheel lug nuts" vs "Fully tighten the lug nuts": specific fastener, record names no component
        return BindResult("bound", [])
    return BindResult("unknown", ["fastener identity not established"])


# --------------------------------------------------------------------------------------------- resolution
@dataclass
class Resolution:
    status: str                    # verified | ambiguous | conflict | unbound | not_applicable_question
    question: dict
    groups: list[dict] = field(default_factory=list)       # bound record groups (each = one row/step)
    related: list[dict] = field(default_factory=list)      # same component+fastener, different destination
    reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def _group_key(sp: dict) -> tuple:
    return (sp["document_id"], sp["chunk_id"], sp.get("clause") or sp["context"][:200])


def resolve(question: str, specs: list[dict], applicability: dict[str, str], overlap=None) -> Resolution:
    """specs: eligible spec records (dicts incl. sid, document_id, value_text, unit, qualifiers, stage info,
    fastener/component/destination/positions). applicability: sid -> verdict."""
    q = describe(question)
    res = Resolution("unbound", q.as_dict())
    if not is_spec_question(question):
        res.status = "not_applicable_question"
        return res
    torque = [s for s in specs if s["kind"] == "torque" and s["unit"] == "Nm"]
    groups: dict[tuple, dict] = {}
    rejected: list[str] = []
    for sp in torque:
        rd = Desc(sp.get("fastener"), sp.get("component"), sp.get("destination"), sp.get("positions") or [])
        b = bind(q, rd, applicability.get(sp["sid"], "uncertain"))
        key = _group_key(sp)
        if b.status == "bound":
            g = groups.setdefault(key, {"sid": sp["sid"], "title": sp.get("title"), "document_id": sp["document_id"],
                                        "procedure_id": sp.get("procedure_id"), "row": sp.get("clause") or sp["context"],
                                        "description": rd.as_dict(), "values": [], "qualifiers": [],
                                        "value_group": sp.get("value_group", "single"), "spec_keys": []})
            g["values"].append({"value": sp["value_text"], "stage": sp.get("stage", 1)})
            g["spec_keys"].append(sp.get("spec_key"))
            for qq in sp.get("qualifiers") or []:
                if qq not in g["qualifiers"]:
                    g["qualifiers"].append(qq)
        else:
            rejected += b.reasons
            if q.component and rd.component and _match_phrase(q.component, rd.component) and \
                    q.fastener_head == rd.fastener_head and rd.destination and q.destination and \
                    _match_phrase(q.destination, rd.destination) is False:
                res.related.append({"sid": sp["sid"], "title": sp.get("title"), "value": sp["value_text"],
                                    "row": sp.get("clause") or sp["context"], "reason": b.reasons[0] if b.reasons else ""})
    for g in groups.values():
        g["values"].sort(key=lambda v: v["stage"])
    res.groups = list(groups.values())
    if not res.groups:
        res.reasons = sorted(set(rejected))[:6] or ["no documented specification matches the fastener described"]
        return res
    # Rows that list alternative values (e.g. per caliper make) cannot be reduced to one value.
    if any(g["value_group"] == "alternatives" for g in res.groups):
        res.status = "ambiguous"
        res.reasons = ["the documented row lists alternative values; the source text says which applies"]
        return res
    signatures = {}
    for g in res.groups:
        sig = (tuple(v["value"] for v in g["values"]), tuple(sorted(x for x in g["qualifiers"] if "torque table" not in x)))
        signatures.setdefault(sig, []).append(g)
    if len(signatures) == 1:
        res.status = "verified"
        return res
    # Different values: a conflict if the descriptions are the same fastener and the scopes overlap, otherwise the
    # question matches several different fasteners (ambiguous). Either way no single value is recommended.
    descs = {(g["description"]["fastener"], g["description"]["component"], g["description"]["destination"],
              tuple(g["description"]["positions"])) for g in res.groups}
    same_identity = len(descs) == 1
    overlapping = True
    if overlap is not None:
        ids = [g["document_id"] for g in res.groups]
        overlapping = any(overlap(a, b) is not False for i, a in enumerate(ids) for b in ids[i + 1:] if a != b)
    res.status = "conflict" if same_identity and overlapping else "ambiguous"
    res.reasons = (["the documentation gives different values for the same fastener"] if res.status == "conflict"
                   else ["several documented fasteners match the question; it does not say which one"])
    return res
