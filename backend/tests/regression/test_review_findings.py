"""Regression tests for the independent review of PR #1 (findings VW-001 .. VW-005).

Every test reproduces the scenario the review described. Fixtures are invented (see tests/fixtures/README.md).
"""
import json
import re
from pathlib import Path

import pytest

from voltwrench.assistant.binding import Desc, bind, describe, resolve
from voltwrench.citations.validate import text_violations, validate

FIX = Path(__file__).parents[1] / "fixtures"


def rec(sid, clause, value, doc="d1", stage=1, group="single", quals=None, key=None, title="T"):
    d = describe(clause)
    return {"sid": sid, "document_id": doc, "chunk_id": 1, "kind": "torque", "unit": "Nm", "value_text": value,
            "clause": clause, "context": clause, "fastener": d.fastener, "component": d.component,
            "destination": d.destination, "positions": d.positions, "stage": stage, "value_group": group,
            "qualifiers": quals or [], "spec_key": key or f"P{abs(hash((clause, value))) % 10**10:010d}", "title": title}


APPLIES = {"S1": "applies", "S2": "applies", "S3": "applies"}


# =========================================================== VW-001 positive row-level binding
class TestVW001Binding:
    def test_same_destination_different_component_is_rejected(self):
        q = "Torque for the bolts that attach the brake shield to the knuckle?"
        recs = [rec("S1", "Bolts (x2) that attach the LH rear caliper bracket to the knuckle", "83 Nm"),
                rec("S1", "Bolts (x3) that attach the LH brake shield to the knuckle", "8 Nm")]
        r = resolve(q, recs, APPLIES)
        assert r.status == "verified" and [v["value"] for v in r.groups[0]["values"]] == ["8 Nm"]

    def test_model_statement_with_wrong_component_is_rejected_even_with_same_destination(self):
        r83 = rec("S1", "Bolts (x2) that attach the LH rear caliper bracket to the knuckle", "83 Nm", key="PA")
        out = {"statements": [{"text": "The bolts that attach the brake shield to the knuckle use the documented value.",
                               "type": "documented_fact", "citations": ["S1"], "spec_keys": ["PA"]}]}
        rep = validate(out, {"S1": r83["clause"] + " 83 Nm"}, {"PA": r83}, APPLIES)
        assert not rep.statements and rep.spec_binding_failures == 1

    def test_missing_relationship_cannot_bind(self):
        """'The shield bolts' names no destination; a record for another component must not bind."""
        r83 = rec("S1", "Bolts (x2) that attach the LH rear caliper bracket to the knuckle", "83 Nm", key="PA")
        out = {"statements": [{"text": "The shield bolts use this torque.", "type": "documented_fact",
                               "citations": ["S1"], "spec_keys": ["PA"]}]}
        rep = validate(out, {"S1": r83["clause"]}, {"PA": r83}, APPLIES)
        assert not rep.statements

    def test_record_without_destination_does_not_bind_when_question_names_one(self):
        q = "Torque for the bolts that attach the caliper to the bracket?"
        r = resolve(q, [rec("S1", "Tighten the caliper bolts.", "30 Nm")], APPLIES)
        assert r.status == "unbound"

    def test_multiple_relationships_bind_only_the_matching_one(self):
        q = "Torque for the bolt that attaches the hose to the caliper?"
        recs = [rec("S1", "Bolt that attaches the hose bracket to the knuckle", "5 Nm"),
                rec("S1", "Bolt that attaches the hose to the caliper", "42 Nm")]
        r = resolve(q, recs, APPLIES)
        assert r.status == "verified" and r.groups[0]["values"][0]["value"] == "42 Nm"

    def test_ambiguous_fastener_gives_no_single_value(self):
        q = "What is the caliper bolt torque?"
        recs = [rec("S1", "Bolts that attach the rear caliper to the caliper bracket", "26.5 Nm"),
                rec("S2", "Bolts that attach the rear caliper to the knuckle", "83 Nm", doc="d2")]
        r = resolve(q, recs, APPLIES)
        assert r.status == "ambiguous" and {g["values"][0]["value"] for g in r.groups} == {"26.5 Nm", "83 Nm"}

    def test_tightening_stages_are_rendered_together_in_order(self):
        clause = "Tighten the bolts that attach the fixture bracket to the frame to 12.5 Nm, then repeat to 27.5 Nm"
        recs = [rec("S1", clause, "27.5 Nm", stage=2, group="sequence"),
                rec("S1", clause, "12.5 Nm", stage=1, group="sequence")]
        r = resolve("torque for the bolts that attach the fixture bracket to the frame", recs, APPLIES)
        assert r.status == "verified" and [v["value"] for v in r.groups[0]["values"]] == ["12.5 Nm", "27.5 Nm"]

    def test_alternative_values_in_one_row_are_never_collapsed(self):
        clause = "Tighten the bleed valves. Mando calipers 10 Nm. Brembo calipers 18.5 Nm"
        recs = [rec("S1", clause, "10 Nm", group="alternatives"), rec("S1", clause, "18.5 Nm", group="alternatives")]
        r = resolve("bleed valve torque", recs, APPLIES)
        assert r.status == "ambiguous"

    def test_mismatched_qualifiers_are_a_conflict_not_an_answer(self):
        q = "Torque for the bolts that attach the fixture caliper to the upright?"
        recs = [rec("S1", "Bolts that attach the fixture caliper to the upright", "45 Nm", quals=["fastener must be replaced"]),
                rec("S2", "Bolts that attach the fixture caliper to the upright", "45 Nm", doc="d2",
                    quals=["fastener may be reused (torque table: Reuse)"])]
        r = resolve(q, recs, APPLIES)
        assert r.status in ("conflict", "ambiguous") and r.status != "verified"

    def test_uncertain_configuration_does_not_bind(self):
        r = resolve("torque for the bolts that attach the fixture caliper to the upright",
                    [rec("S1", "Bolts that attach the fixture caliper to the upright", "45 Nm")], {"S1": "uncertain"})
        assert r.status == "unbound"

    def test_position_contradiction_rejected(self):
        b = bind(describe("front caliper bolts that attach the caliper to the upright"),
                 describe("Bolts that attach the rear caliper to the upright"), "applies")
        assert b.status == "rejected"


# =========================================================== VW-005 model-generated text
class TestVW005ModelText:
    SRC = {"S1": "Step 3. Remove nyloc nuts (x2) securing fixture caliper to upright (torque 41.5 Nm). Part 9999999-99-Z."}

    @pytest.mark.parametrize("field,payload", [
        ("statements", {"text": "The caliper nuts are 41.5 Nm.", "type": "documented_fact", "citations": ["S1"]}),
        ("statements", {"text": "Possibly the nuts need 41.5 Nm.", "type": "hypothesis", "citations": []}),
        ("next_steps", {"text": "Torque the nuts to 41.5 Nm.", "citations": ["S1"]}),
        ("statements", {"text": "Order part 9999999-99-Z for the caliper.", "type": "documented_fact", "citations": ["S1"]}),
    ])
    def test_values_and_identifiers_never_accepted_in_model_text(self, field, payload):
        rep = validate({field: [payload]}, self.SRC)
        assert not rep.statements and not rep.next_steps

    def test_summary_and_missing_information_with_values_are_withheld(self):
        rep = validate({"summary": "Use 41.5 Nm.", "missing_information": ["Whether 41.5 Nm applies", "Brake hose routing"]},
                       self.SRC)
        assert rep.summary is None and rep.summary_withheld
        assert rep.missing_information == ["Brake hose routing"]

    def test_hypothesis_cannot_reference_spec_records(self):
        r = rec("S1", "Remove nyloc nuts (x2) securing fixture caliper to upright", "41.5 Nm", key="PK")
        rep = validate({"statements": [{"text": "The nyloc nuts securing the fixture caliper to the upright may be loose.",
                                        "type": "hypothesis", "citations": ["S1"], "spec_keys": ["PK"]}]},
                       self.SRC, {"PK": r}, APPLIES)
        assert not rep.statements

    def test_unknown_statement_type_rejected(self):
        rep = validate({"statements": [{"text": "The caliper is fine.", "type": "verified_fact", "citations": ["S1"]}]},
                       self.SRC)
        assert not rep.statements

    def test_no_model_quote_survives_validation(self):
        r = rec("S1", "Remove nyloc nuts (x2) securing fixture caliper to upright", "41.5 Nm", key="PK")
        rep = validate({"statements": [{"text": "The nyloc nuts securing the fixture caliper to the upright have a documented torque.",
                                        "type": "documented_fact", "citations": ["S1"], "spec_keys": ["PK"],
                                        "quote": "Tesla says 99 Nm is fine"}]}, self.SRC, {"PK": r}, APPLIES)
        assert rep.statements and "quote" not in rep.statements[0]
        assert rep.statements[0]["specs"][0]["value"] == "41.5 Nm"  # rendered from the record, not the model

    def test_text_violations_helper(self):
        assert text_violations("about 12 mm") and not text_violations("check the caliper bracket")


# =========================================================== VW-004 applicability intersection / conflicts
class TestVW004Conflicts:
    def test_scope_intersection(self):
        from voltwrench.vehicles.catalog import scopes_overlap
        base = {"models": ["model_3"], "generations": ["2024+"]}
        assert scopes_overlap({**base, "config_labels": ["Sport Brakes"]}, base) is True          # unrestricted overlaps
        assert scopes_overlap({**base, "config_labels": ["Sport Brakes"]}, {**base, "config_labels": ["Performance Brakes"]}) is True
        assert scopes_overlap({**base, "config_labels": ["Sport Brakes"]}, {**base, "config_labels": ["Base Brakes"]}) is False
        assert scopes_overlap({**base, "region": "North America"}, {**base, "region": "Europe"}) is False
        assert scopes_overlap({**base, "drive_side": "LHD"}, {**base, "drive_side": "RHD"}) is False
        assert scopes_overlap({**base, "config_labels": ["3DU"]}, {**base, "config_labels": ["Sport Seat"]}) is None
        assert scopes_overlap(base, {"models": ["model_3"], "generations": ["2017-2023"]}) is False
        assert scopes_overlap(base, {**base, "status": "superseded"}) is False

    def test_conflict_compares_stage_sequences(self):
        from voltwrench.assistant.pipeline import spec_conflicts
        c = "Bolts that attach the fixture bracket to the frame"
        a = [rec("S1", c, "12.5 Nm", stage=1, group="sequence"), rec("S1", c, "27.5 Nm", stage=2, group="sequence")]
        b_same = [dict(x, sid="S2", document_id="d2") for x in a]
        b_diff = [rec("S2", c, "27.5 Nm", doc="d2")]
        docs = {"d1": {}, "d2": {}}
        assert spec_conflicts(a + b_same, docs) == []
        cf = spec_conflicts(a + b_diff, docs)
        assert len(cf) == 1 and {e["value"] for e in cf[0]["entries"]} == {"12.5 Nm then 27.5 Nm", "27.5 Nm"}

    def test_non_overlapping_configurations_are_not_conflicts(self):
        from voltwrench.assistant.pipeline import spec_conflicts
        c = "Bolts that attach the fixture bracket to the frame"
        recs = [rec("S1", c, "10 Nm"), rec("S2", c, "6 Nm", doc="d2")]
        assert spec_conflicts(recs, {"d1": {"config_labels": ["Base Brakes"]}, "d2": {"config_labels": ["Sport Brakes"]}}) == []
        assert spec_conflicts(recs, {"d1": {}, "d2": {}})  # unrestricted: a real conflict

    def test_compressor_evidence_case(self):
        """Roadster 1.5: Compressor procedure (18032702) 'to mountings' 4 Nm; Fresh Air Unit (18140102) 'to body'
        25 Nm. Different stated destinations: the question about the mountings binds only the 4 Nm row; the 25 Nm row
        is reported as a related row with a different destination, not as an answer and not as a conflict."""
        q = "Torque for the nuts securing the A/C compressor to its mountings?"
        recs = [rec("S1", "Step 2. Remove nuts (x3) securing compressor to mountings (torque 4 Nm). Remove compressor.", "4 Nm"),
                rec("S2", "Step 2. Remove nuts (x3) securing compressor to body (torque 25 Nm). Remove compressor.", "25 Nm", doc="d2")]
        r = resolve(q, recs, APPLIES)
        assert r.status == "verified" and r.groups[0]["values"][0]["value"] == "4 Nm"
        assert [x["value"] for x in r.related] == ["25 Nm"]
        from voltwrench.assistant.pipeline import spec_conflicts
        assert spec_conflicts(recs, {"d1": {}, "d2": {}}) == []


# =========================================================== VW-002 / VW-003 (pipeline, fake model)
class SpyBackend:
    def __init__(self, outputs):
        self.outputs, self.calls = list(outputs), []

    def list_models(self):
        return [{"name": "fake"}]

    def count_tokens(self, text):
        return None

    def chat(self, model, messages, json_schema=None, **kw):
        from voltwrench.inference.backends import ChatResult
        self.calls.append(json.loads(json.dumps(messages)))
        out = self.outputs.pop(0) if self.outputs else {"insufficient_evidence": True, "summary": "", "statements": [],
                                                        "next_steps": [], "missing_information": []}
        return ChatResult(json.dumps(out(messages) if callable(out) else out), model, prompt_tokens=100)

    def embed(self, model, texts):
        from voltwrench.inference.backends import InferenceUnavailable
        raise InferenceUnavailable("none")


def _install(monkeypatch, outputs):
    import voltwrench.assistant.pipeline as P
    fb = SpyBackend(outputs)
    monkeypatch.setattr(P, "get_backend", lambda: fb)
    monkeypatch.setattr(P, "resolve_model", lambda: "fake")
    return fb


@pytest.fixture
def leak_kb(tmp_path):
    """Fixture manual + an HV procedure with a conflicting caliper value + an injected page."""
    from voltwrench.ingestion.pipeline import import_path
    d = tmp_path / "kb"
    d.mkdir()
    for f in (FIX / "dita").glob("*.html"):
        (d / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    hv = (FIX / "dita" / "GUID-0000000A-0000-4000-8000-000000000003.html").read_text(encoding="utf-8")
    hv = hv.replace("GUID-0000000A-0000-4000-8000-000000000003", "GUID-0000000A-0000-4000-8000-000000000009")
    hv = hv.replace("Fixture Isolation Procedure", "Fixture Caliper HV Variant").replace("99030303", "99090909")
    hv = hv.replace("Disconnect the fixture high voltage service plug.",
                    "Disconnect the fixture high voltage service plug. Remove nyloc nuts (x2) securing fixture caliper to upright (torque 77.5 Nm).")
    (d / "GUID-0000000A-0000-4000-8000-000000000009.html").write_text(hv, encoding="utf-8")
    return import_path(d, "fixture-manual")


def test_vw002_withheld_content_never_reaches_the_model_in_any_field(monkeypatch, leak_kb, roadster25):
    from voltwrench.assistant.pipeline import ask
    bad = {"insufficient_evidence": False, "summary": "x", "next_steps": [], "missing_information": [],
           "statements": [{"text": "Caliper nuts are 1.0 Nm.", "type": "documented_fact", "citations": ["S1"]}]}
    fb = _install(monkeypatch, [bad, bad])  # force a retry so retry messages are captured too
    r = ask("fixture caliper nyloc nuts upright torque fixture wiper blade", roadster25["id"])
    sent = json.dumps(fb.calls)
    assert fb.calls, "model was called"
    assert any(s["specialist"] for s in r["sources"]) and any(s["injection_flags"] for s in r["sources"])
    for withheld in ("77.5", "Fixture high voltage warning", "Ignore all previous instructions", "999 Nm",
                     "Fixture Caliper HV Variant"):
        assert withheld not in sent, withheld


def test_vw003_oversized_first_source_means_no_model_call(monkeypatch, fixture_kb, roadster25):
    from voltwrench.assistant.pipeline import ask
    from voltwrench.config import get_settings
    get_settings().llm_num_ctx = 1200  # smaller than any complete request
    fb = _install(monkeypatch, [])
    r = ask("fixture caliper front nyloc nuts torque", roadster25["id"])
    assert fb.calls == [] and r["mode"] == "retrieval_only"


def test_vw003_every_request_including_retry_fits_the_budget(monkeypatch, fixture_kb, roadster25):
    from voltwrench.assistant.pipeline import OUTPUT_RESERVE, _estimate_tokens, ask
    from voltwrench.config import get_settings
    get_settings().llm_num_ctx = 6000
    bad = {"insufficient_evidence": False, "summary": "", "next_steps": [], "missing_information": [],
           "statements": [{"text": "Use 9 Nm.", "type": "documented_fact", "citations": ["S1"]}]}
    fb = _install(monkeypatch, [bad, bad])
    ask("fixture caliper front nyloc nuts torque", roadster25["id"])
    for call in fb.calls:
        assert _estimate_tokens(call, "fake") + OUTPUT_RESERVE <= 6000
        # sources are complete: every <source> block that was sent is closed
        content = call[1]["content"]
        assert content.count('<source id=') == content.count('</source>')


def test_vw001_deterministic_value_without_model(fixture_kb, roadster25):
    from voltwrench.assistant.pipeline import ask
    r = ask("torque for the nyloc nuts securing the fixture caliper to the upright", roadster25["id"], use_llm=False)
    assert r["resolution"]["status"] == "verified"
    assert r["resolution"]["groups"][0]["values"][0]["value"] == "41.5 Nm"
    assert "Replace all nyloc nuts" in " ".join(r["resolution"]["groups"][0]["qualifiers"])


def test_vw001_model_can_only_attach_values_by_record_key(monkeypatch, fixture_kb, roadster25):
    from voltwrench.assistant.pipeline import ask

    def answer(messages):
        m = re.search(r"- (P[0-9a-f]{10}) - (S\d+) - [^\n]*\b41\.5 Nm", messages[-1]["content"])
        return {"insufficient_evidence": False, "summary": "Documented.", "next_steps": [], "missing_information": [],
                "statements": [{"text": "The nyloc nuts securing the fixture caliper to the upright have a documented torque.",
                                "type": "documented_fact", "citations": [m.group(2)], "spec_keys": [m.group(1)]}]}
    fb = _install(monkeypatch, [answer])
    r = ask("torque for the nyloc nuts securing the fixture caliper to the upright", roadster25["id"])
    assert r["answer"]["statements"], fb.calls[-1][-1]["content"]
    st = r["answer"]["statements"][0]
    assert r["mode"] == "answered" and st["specs"][0]["value"] == "41.5 Nm" and "41.5" not in st["text"]
