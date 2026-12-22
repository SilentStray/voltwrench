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
    r["_prohibited"] = [(p["id"], re.compile(p["pattern"], re.I), p["reason"]) for p in r["prohibited"]]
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


def prohibited(text: str) -> dict | None:
    for pid, pat, reason in rules()["_prohibited"]:
        if pat.search(text or ""):
            return {"id": pid, "reason": reason}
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
