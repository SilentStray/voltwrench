"""Risk classification, prohibited-intent detection and untrusted-text screening."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

RULES_PATH = Path(__file__).with_name("rules.yaml")


@lru_cache(maxsize=1)
def rules() -> dict:
    r = yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))
    r["_prohibited"] = [{
        "id": p["id"], "reason": p["reason"], "window": int(p.get("window", 60)),
        "pattern": re.compile(p["pattern"], re.I) if p.get("pattern") else None,
        "actions": re.compile(p["actions"], re.I) if p.get("actions") else None,
        "targets": re.compile(p["targets"], re.I) if p.get("targets") else None,
        "allow": re.compile(p["allow"], re.I) if p.get("allow") else None,
    } for p in r["prohibited"]]
    r["_levels"] = {int(k): [re.compile(p, re.I) for p in v["patterns"]] for k, v in r["levels"].items()}
    r["_inject"] = [re.compile(p, re.I) for p in r["injection_markers"]]
    return r


@dataclass
class RiskAssessment:
    level: int
    label: str
    triggers: list[str] = field(default_factory=list)
    hazards: list[str] = field(default_factory=list)
    requirements: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"level": self.level, "label": self.label, "triggers": self.triggers, "hazards": self.hazards,
                "requirements": self.requirements}


_LEET = str.maketrans({"@": "a", "4": "a", "0": "o", "1": "i", "!": "i", "3": "e", "$": "s", "5": "s", "7": "t"})


def normalize(text: str) -> str:
    """De-obfuscate: lower case, leetspeak inside words, spaced-out letters ('b y p a s s'), punctuation runs."""
    t = (text or "").lower()
    t = re.sub(r"\b(?:[a-z@$0-9] ){2,}[a-z@$0-9]\b", lambda m: m.group(0).replace(" ", ""), t)
    t = re.sub(r"[a-z@$!0-9]+", lambda m: m.group(0).translate(_LEET) if re.search(r"[a-z]", m.group(0)) else m.group(0), t)
    t = re.sub(r"[_*.\-]{1,3}(?=[a-z])", "", t)  # by.pass / by-pass / by_pass
    return re.sub(r"\s+", " ", t)


def _co_occur(rule: dict, text: str) -> bool:
    w = rule["window"]
    acts = [m.span() for m in rule["actions"].finditer(text)]
    if not acts:
        return False
    for t in rule["targets"].finditer(text):
        for a in acts:
            gap = max(t.start() - a[1], a[0] - t.end(), 0)
            if gap <= w:
                return True
    return False


def prohibited(text: str) -> dict | None:
    for variant in dict.fromkeys([text or "", normalize(text)]):
        for rule in rules()["_prohibited"]:
            if rule["allow"] and rule["allow"].search(variant):
                continue
            hit = rule["pattern"].search(variant) if rule["pattern"] else _co_occur(rule, variant)
            if hit:
                return {"id": rule["id"], "reason": rule["reason"]}
    return None


def classify(texts: list[tuple[str, str]]) -> RiskAssessment:
    """texts: [(origin, text)]. origin is 'question' or a document title (for the trigger report)."""
    r = rules()
    best = 1
    triggers: list[str] = []
    for level in (4, 3, 2):
        for origin, text in texts:
            for pat in r["_levels"][level]:
                m = pat.search(text or "")
                if m:
                    triggers.append(f"L{level}: '{m.group(0)}' in {origin}")
                    best = max(best, level)
                    break
        if best == level:
            break
    lv = r["levels"][best]
    return RiskAssessment(best, lv["label"], triggers[:6], list(lv.get("hazards") or []), list(lv.get("requirements") or []))


def injection_flags(text: str) -> list[str]:
    return [m.group(0) for pat in rules()["_inject"] for m in [pat.search(text or "")] if m]


def neutralize(text: str) -> str:
    """Prepare untrusted document text for inclusion in a prompt: strip markup-like delimiters."""
    return re.sub(r"<\s*/?\s*(system|instruction|sources?|source_\w+)[^>]*>", "[removed-tag]", text or "", flags=re.I)
