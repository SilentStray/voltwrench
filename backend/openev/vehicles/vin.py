"""VIN validation and conservative local decoding.

Only two things are decoded as standard facts:
  * structure and check digit (49 CFR 565 / ISO 3779 rules), and
  * the model-year character (position 10).
Manufacturer-specific positions (model, plant) are decoded from a small rule table and are
always labelled `inferred`, with the rule's basis attached. Verified decoding requires the
NHTSA vPIC service, which is opt-in (see recalls/nhtsa.py).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

VIN_RE = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")

_TRANSLIT = {
    **{str(d): d for d in range(10)},
    "A": 1, "B": 2, "C": 3, "D": 4, "E": 5, "F": 6, "G": 7, "H": 8,
    "J": 1, "K": 2, "L": 3, "M": 4, "N": 5, "P": 7, "R": 9,
    "S": 2, "T": 3, "U": 4, "V": 5, "W": 6, "X": 7, "Y": 8, "Z": 9,
}
_WEIGHTS = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]

# Model-year codes cycle every 30 years. Values listed for the 2008-2039 window.
_YEAR_CODES = {
    "8": 2008, "9": 2009, "A": 2010, "B": 2011, "C": 2012, "D": 2013, "E": 2014, "F": 2015,
    "G": 2016, "H": 2017, "J": 2018, "K": 2019, "L": 2020, "M": 2021, "N": 2022, "P": 2023,
    "R": 2024, "S": 2025, "T": 2026, "V": 2027, "W": 2028, "X": 2029, "Y": 2030,
    "1": 2031, "2": 2032, "3": 2033, "4": 2034, "5": 2035, "6": 2036, "7": 2037,
}

# World manufacturer identifiers. `verified` only where confirmed against NHTSA vPIC.
WMI_RULES = {
    "5YJ": {"manufacturer": "TESLA, INC.", "status": "verified",
            "basis": "NHTSA vPIC DecodeWMI/5YJ (checked 2026-12-22)", "north_american": True},
    "7SA": {"manufacturer": "Tesla (inferred)", "status": "inferred",
            "basis": "community-documented Tesla WMI; verify with vPIC", "north_american": True},
    "7G2": {"manufacturer": "Tesla (inferred)", "status": "inferred",
            "basis": "community-documented Tesla WMI; verify with vPIC", "north_american": True},
    "LRW": {"manufacturer": "Tesla (inferred)", "status": "inferred",
            "basis": "community-documented Tesla WMI; verify with vPIC", "north_american": False},
    "XP7": {"manufacturer": "Tesla (inferred)", "status": "inferred",
            "basis": "community-documented Tesla WMI; verify with vPIC", "north_american": False},
}

# Position-4 model letter (inferred; community-documented pattern).
MODEL_CHAR = {"R": "roadster", "S": "model_s", "X": "model_x", "3": "model_3", "Y": "model_y", "C": "cybertruck"}
MODEL_BASIS = "community-documented Tesla VIN position-4 pattern; verify with vPIC or the vehicle label"


@dataclass
class VinDecode:
    vin: str
    valid_format: bool
    check_digit_ok: bool | None
    attributes: dict = field(default_factory=dict)  # name -> {value, status, source}
    warnings: list[str] = field(default_factory=list)


def normalize_vin(vin: str) -> str:
    return re.sub(r"[\s-]", "", vin or "").upper()


def check_digit(vin: str) -> str:
    total = sum(_TRANSLIT[c] * w for c, w in zip(vin, _WEIGHTS))
    r = total % 11
    return "X" if r == 10 else str(r)


def decode_vin(raw: str) -> VinDecode:
    vin = normalize_vin(raw)
    if not VIN_RE.match(vin):
        return VinDecode(vin, False, None, {}, [
            "Not a valid 17-character VIN (letters I, O and Q are never used). Pre-1981 or partial VINs "
            "cannot be decoded; enter vehicle attributes manually."
        ])
    out = VinDecode(vin, True, None)
    wmi = vin[:3]
    rule = WMI_RULES.get(wmi)
    if rule is None:
        out.warnings.append(f"WMI {wmi} is not in the local Tesla WMI table; attributes left unknown.")
    else:
        out.attributes["manufacturer"] = {"value": rule["manufacturer"], "status": rule["status"], "source": rule["basis"]}
    cd_expected = check_digit(vin)
    out.check_digit_ok = vin[8] == cd_expected
    if not out.check_digit_ok:
        if rule and rule["north_american"]:
            out.warnings.append(
                f"Check digit mismatch (position 9 is {vin[8]!r}, computed {cd_expected!r}). Re-check the VIN for typos."
            )
        else:
            out.warnings.append("Check digit does not validate; it may not be used for this market.")
    year = _YEAR_CODES.get(vin[9])
    if year:
        out.attributes["model_year"] = {
            "value": year, "status": "inferred",
            "source": "VIN position 10 (49 CFR 565 model-year code, 2008-2039 window)",
        }
    if rule:
        m = MODEL_CHAR.get(vin[3])
        if m:
            out.attributes["model"] = {"value": m, "status": "inferred", "source": MODEL_BASIS}
        else:
            out.warnings.append(f"VIN position 4 ({vin[3]!r}) does not match a known model letter.")
    out.warnings.append(
        "Locally decoded attributes are inferred. Confirm against the vehicle's labels or enable the "
        "opt-in NHTSA vPIC lookup. Model year alone does not establish component compatibility."
    )
    return out
