"""Exact-identifier extraction for documents and queries.

Identifiers are matched exactly (case-insensitive) and boost retrieval far above
semantic similarity: a fault code or part number either appears in a document or it does not.
"""
from __future__ import annotations

import re

PATTERNS: list[tuple[str, re.Pattern]] = [
    ("guid", re.compile(r"\bGUID-[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\b", re.I)),
    # Tesla part numbers are commonly written 1234567-00-A.
    ("part_number", re.compile(r"\b\d{7}-\d{2}-[A-Z]\b")),
    # Tesla alert names, e.g. BMS_a066, VCFRONT_a123, UI_a020.
    ("alert", re.compile(r"\b[A-Z][A-Z0-9]{1,9}_[a-z]\d{3}\b")),
    # OBD-style DTCs (P0A80 etc.).
    ("dtc", re.compile(r"\b[PBCU][0-3][0-9A-F]{3}\b")),
    # Correction / labour operation codes: 8 digits (Roadster) or 10 digits (newer manuals).
    ("correction_code", re.compile(r"(?<![\d.-])(?:\d{10}|\d{8})(?![\d.-])")),
    # Tool numbers referenced in procedures, e.g. "tool 1000991".
    ("tool_number", re.compile(r"(?i)(?<=tool )\d{7}\b")),
    # Connector identifiers such as X050, X909, X030A.
    ("connector", re.compile(r"\bX\d{2,4}[A-Z]?\b")),
    # Ground point identifiers such as G001, G101, G204A.
    ("ground", re.compile(r"\bG\d{3}[A-Z]?\b")),
    # Fuse / relay designators such as F101, F24.
    ("fuse", re.compile(r"\bF\d{2,3}\b")),
    # Firmware version strings, e.g. 2024.14.3
    ("firmware", re.compile(r"\b20\d{2}\.\d{1,2}(?:\.\d{1,3}){1,2}\b")),
]


def extract(text: str) -> list[tuple[str, str]]:
    """Return unique (kind, normalized_value) pairs."""
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str]] = []
    for kind, pat in PATTERNS:
        for m in pat.finditer(text or ""):
            v = m.group(0).upper()
            if (kind, v) not in seen:
                seen.add((kind, v))
                out.append((kind, v))
    return out
