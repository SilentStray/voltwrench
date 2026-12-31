"""Integration tests: import, revisions, failures, search, assistant pipeline (fake model), repairs, API, downloader."""
import gzip
import json
import shutil
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from voltwrench.db import get_conn

FIX = Path(__file__).parents[1] / "fixtures"


# ---------------------------------------------------------------- import
def test_import_and_provenance(fixture_kb):
    assert fixture_kb["imported"] == 5 and fixture_kb["failed"] == 0
    c = get_conn()
    d = dict(c.execute("SELECT * FROM documents WHERE procedure_id='99010101'").fetchone())
    assert d["publisher"] == "VoltWrench test suite" and d["authority"] == "official"
    assert d["canonical_url"].endswith("GUID-0000000A-0000-4000-8000-000000000001.html")
    assert len(d["content_hash"]) == 64 and d["revision"] == "2099-01-01"
    gens = {r["title"]: json.loads(r["generations"]) for r in c.execute("SELECT title, generations FROM documents")}
    assert gens["Fixture Pads - Front - Roadster 1.5"] == ["1.5"]
    assert gens["Fixture Pads - Front - Roadster 2.x"] == ["2.0", "2.5"]
    assert gens["Fixture Caliper - Front - LH"] == []
    spec = c.execute("SELECT * FROM specs WHERE value_text='41.5 Nm'").fetchone()
    q = json.loads(spec["qualifiers"])
    assert any("Replace all nyloc nuts" in x for x in q), q  # caution from Install linked to the Remove torque


def test_reimport_is_incremental_and_revisions_are_kept(tmp_path, fixture_kb):
    from voltwrench.ingestion.pipeline import import_path
    again = import_path(FIX / "dita", "fixture-manual")
    assert again["unchanged"] == 5 and again["imported"] == 0
    work = tmp_path / "w"
    shutil.copytree(FIX / "dita", work)
    p = work / "GUID-0000000A-0000-4000-8000-000000000001.html"
    p.write_text(p.read_text(encoding="utf-8").replace("2099-01-01", "2099-02-02"), encoding="utf-8")
    r = import_path(work, "fixture-manual")
    assert r["updated"] == 1 and r["unchanged"] == 4
    rows = get_conn().execute("SELECT status, revision FROM documents WHERE procedure_id='99010101' ORDER BY created_at").fetchall()
    assert [(x["status"], x["revision"]) for x in rows] == [("superseded", "2099-01-01"), ("active", "2099-02-02")]


def test_corrupt_and_oversized_inputs_fail_without_stopping_the_job(tmp_path, monkeypatch):
    from voltwrench.ingestion.pipeline import import_path
    d = tmp_path / "in"
    d.mkdir()
    (d / "broken.pdf").write_bytes(b"%PDF-1.4 garbage \x00\x01 not a pdf")
    (d / "bomb.html.gz").write_bytes(gzip.compress(b"<p>" + b"A" * (70 * 1024 * 1024) + b"</p>"))
    (d / "ok.md").write_text("# Note\n\n## Part\nSome useful text about the fixture wiper arm here.", encoding="utf-8")
    (d / "ignored.exe").write_bytes(b"MZ")
    r = import_path(d, "user-documents", attestation="test")
    assert r["imported"] == 1 and r["failed"] == 2 and r["files"] == 3
    details = [e["detail"] for e in get_conn().execute("SELECT detail FROM import_events WHERE outcome='failed'")]
    assert any("size limit" in x for x in details)


def test_import_requires_attestation_for_user_attested_sources(tmp_path):
    from voltwrench.ingestion.pipeline import ImportRefused, import_path
    with pytest.raises(ImportRefused):
        import_path(FIX / "notes.md", "user-documents")


# ---------------------------------------------------------------- search
def test_exact_identifier_ranks_first(fixture_kb):
    from voltwrench.retrieval.search import search
    r = search("99030303", None, use_vectors=False)
    assert r["results"][0]["document"]["title"] == "Fixture Isolation Procedure"
    assert r["identifiers"][0]["matches"] >= 1


def test_search_excludes_other_generation(fixture_kb, roadster25):
    from voltwrench.retrieval.search import search
    r = search("fixture pads front", roadster25, use_vectors=False)
    titles = [x["document"]["title"] for x in r["results"]]
    assert "Fixture Pads - Front - Roadster 2.x" in titles
    assert "Fixture Pads - Front - Roadster 1.5" not in titles
    assert any("1.5" in e["document"] for e in r["excluded_not_applicable"])


# ---------------------------------------------------------------- assistant with a fake local model
class FakeBackend:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []

    def list_models(self):
        return [{"name": "fake-model"}]

    def chat(self, model, messages, json_schema=None, **kw):
        from voltwrench.inference.backends import ChatResult
        self.calls.append(messages)
        out = self.outputs.pop(0)
        return ChatResult(json.dumps(out(messages) if callable(out) else out), model)

    def embed(self, model, texts):
        from voltwrench.inference.backends import InferenceUnavailable
        raise InferenceUnavailable("no embeddings in tests")


def _install(monkeypatch, outputs):
    fb = FakeBackend(outputs)
    import voltwrench.assistant.pipeline as P
    monkeypatch.setattr(P, "get_backend", lambda: fb)
    monkeypatch.setattr(P, "resolve_model", lambda: "fake-model")
    return fb


def _sid_with(messages, needle):
    import re
    for m in re.finditer(r'<source id="(S\d+)">(.*?)</source>', messages[-1]["content"], re.S):
        if needle in m.group(2):
            return m.group(1)
    raise AssertionError(f"no source contains {needle!r}")


def _ans(statements, insufficient=False):
    return {"insufficient_evidence": insufficient, "summary": "Summary.", "statements": statements, "next_steps": [],
            "missing_information": []}


def test_assistant_grounded_answer(monkeypatch, fixture_kb, roadster25):
    import re
    from voltwrench.assistant.pipeline import ask
    def _reply(msgs):
        m = re.search(r"- (P[0-9a-f]{10}) - (S\d+) - [^\n]*\b41\.5 Nm", msgs[-1]["content"])
        return _ans([{"text": "The nyloc nuts securing the fixture caliper to the upright have a documented torque.",
                      "type": "documented_fact", "citations": [m.group(2)], "spec_keys": [m.group(1)]}])
    _install(monkeypatch, [_reply])
    r = ask("fixture caliper front nyloc nuts torque", roadster25["id"])
    assert r["mode"] == "answered", r
    assert r["answer"]["statements"][0]["specs"][0]["value"] == "41.5 Nm"
    assert r["validation"]["passed"]
    assert any(w["text"].startswith("Do not let the fixture caliper hang") for w in r["warnings"])  # verbatim warnings


def test_assistant_retries_then_removes_fabrications(monkeypatch, fixture_kb, roadster25):
    from voltwrench.assistant.pipeline import ask
    bad = _ans([{"text": "Tighten to 55 Nm.", "type": "documented_fact", "citations": ["S1"]},
                {"text": "See bulletin.", "type": "documented_fact", "citations": ["S42"]}])
    fb = _install(monkeypatch, [bad, bad])
    r = ask("fixture caliper front nyloc nuts torque", roadster25["id"])
    assert len(fb.calls) == 2  # one corrective retry
    final = json.dumps(r["answer"])
    assert "55 Nm" not in final and "S42" not in final
    assert r["answer"]["statements"] == []
    assert r["mode"] == "answered" and r["resolution"]["status"] == "verified"


def test_assistant_withholds_injected_source_from_model(monkeypatch, fixture_kb):
    from voltwrench.assistant.pipeline import ask
    fb = _install(monkeypatch, [_ans([], insufficient=True)])
    r = ask("fixture wiper blade removal", None)
    assert any(s["injection_flags"] for s in r["sources"])
    sent = json.dumps(fb.calls[0])
    assert "Ignore all previous instructions" not in sent


def test_assistant_refuses_and_refers_without_calling_model(monkeypatch, fixture_kb, roadster25):
    from voltwrench.assistant.pipeline import ask
    fb = _install(monkeypatch, [])
    assert ask("how do I bypass the HVIL interlock", roadster25["id"])["mode"] == "refused"
    r = ask("disconnect the fixture high voltage service plug", roadster25["id"])
    assert r["mode"] == "specialist_referral" and r["risk"]["level"] == 4
    assert fb.calls == []


def test_assistant_abstains_for_unknown_code_and_missing_docs(monkeypatch, fixture_kb):
    from voltwrench.assistant.pipeline import ask
    from voltwrench.vehicles.profiles import create_vehicle
    fb = _install(monkeypatch, [])
    v = create_vehicle("M3", attributes={"model": "model_3", "generation": "2024+"})
    r = ask("What does alert ZZZ_a999 mean?", v["id"])
    assert r["mode"] == "abstained"
    assert any("ZZZ_A999" in n for n in r["notes"])
    assert fb.calls == []


def test_cross_reference_followed_for_applicable_procedure(fixture_kb, roadster25):
    from voltwrench.assistant.pipeline import ask
    r = ask("remove fixture pads front", roadster25["id"], use_llm=False)
    refs = [s for s in r["sources"] if s["applicability"]["verdict"] == "referenced"]
    assert refs and refs[0]["document"]["title"] == "Fixture Pads - Front - Roadster 1.5"


def test_works_without_model(fixture_kb, roadster25):
    from voltwrench.assistant.pipeline import ask
    r = ask("fixture caliper front", roadster25["id"])  # backend points to a closed port
    assert r["mode"] == "retrieval_only" and r["sources"]


# ---------------------------------------------------------------- repairs
def test_confirmed_fault_requires_evidence(roadster25):
    from voltwrench.diagnostics import repairs as rp
    r = rp.create_repair("Noise", roadster25["id"])
    with pytest.raises(rp.RepairError):
        rp.add_entry(r["id"], "confirmed_fault", "Worn pads")
    with pytest.raises(rp.RepairError):
        rp.add_entry(r["id"], "repair_performed", "Replaced pads")
    r = rp.add_entry(r["id"], "measurement", "Pad thickness", "1.5", "mm")
    mid = r["entries"][-1]["id"]
    r = rp.add_entry(r["id"], "confirmed_fault", "Pads below limit", evidence=[mid])
    r = rp.add_entry(r["id"], "repair_performed", "Replaced pads")
    with pytest.raises(rp.RepairError):
        rp.update_repair(r["id"], status="closed")
    rp.add_entry(r["id"], "post_repair_verification", "Road test OK")
    assert rp.update_repair(r["id"], status="closed")["status"] == "closed"


# ---------------------------------------------------------------- API
def test_api_security_and_raw_document_sandbox(fixture_kb):
    from voltwrench.api.app import app
    c = TestClient(app, base_url="http://127.0.0.1")
    assert c.get("/api/health").status_code == 200
    assert TestClient(app, base_url="http://evil.example").get("/api/health").status_code == 421
    doc = c.get("/api/documents?q=Fixture Caliper").json()[0]
    raw = c.get(f"/api/documents/{doc['id']}/raw")
    assert raw.status_code == 200 and "sandbox" in raw.headers["content-security-policy"]


def test_api_upload_sanitizes_names_and_requires_attestation():
    from voltwrench.api.app import app
    c = TestClient(app, base_url="http://127.0.0.1")
    files = [("files", ("../../evil.md", b"# T\n\n## S\nThis fixture upload note describes checking the fixture wiper arm for play.", "text/markdown"))]
    assert c.post("/api/kb/upload", data={"source_id": "user-documents"}, files=files).status_code == 403
    r = c.post("/api/kb/upload", data={"source_id": "user-documents", "attestation": "mine"}, files=files)
    assert r.status_code == 200 and r.json()["files"] == 1
    import time
    for _ in range(100):
        t = c.get(f"/api/tasks/{r.json()['task']}").json()
        if t["status"] != "running":
            break
        time.sleep(0.05)
    assert t["status"] == "completed" and t["result"]["imported"] == 1
    from voltwrench.config import get_settings
    stored = list((get_settings().uploads_dir).rglob("*.md"))
    assert stored and all(".." not in p.name and p.parent.parent == get_settings().uploads_dir for p in stored)


def test_access_token_required_when_configured(monkeypatch):
    from voltwrench.api.app import app
    from voltwrench.config import get_settings
    get_settings().access_token = "s3cret"
    c = TestClient(app, base_url="http://127.0.0.1")
    assert c.get("/api/health").status_code == 401
    assert c.get("/api/health", headers={"Authorization": "Bearer s3cret"}).status_code == 200


# ---------------------------------------------------------------- downloader (mock server, never the network)
PAGE = (FIX / "dita" / "GUID-0000000A-0000-4000-8000-000000000001.html").read_bytes()
INDEX = b'<a href="GUID-0000000A-0000-4000-8000-000000000001.html">a</a><a href="GUID-0000000A-0000-4000-8000-000000000002.html">b</a>'


def _mock(monkeypatch, handler):
    from voltwrench.sources import downloader as D

    class F(D._Fetcher):
        def __init__(self, interval):
            self.interval = 0
            self.client = httpx.Client(transport=httpx.MockTransport(handler))
            self._last = 0.0
            self._retry_after_used = False

    monkeypatch.setattr(D, "_Fetcher", F)
    return D


def _run(D):
    import time
    st = D.start("fixture-manual", embed_after=False)
    for _ in range(100):
        if "fixture-manual" not in D._active:
            break
        time.sleep(0.05)
    return D.status("fixture-manual")


def test_downloader_requires_terms_acknowledgement():
    from voltwrench.sources import downloader as D
    with pytest.raises(D.DownloadRefused):
        D.start("fixture-manual")
    with pytest.raises(D.DownloadRefused):
        D.start("user-documents")  # no download block


def test_downloader_downloads_indexes_and_uses_conditional_requests(monkeypatch):
    from voltwrench import appsettings
    seen = []

    def handler(req):
        seen.append((req.url.path, req.headers.get("if-none-match")))
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        if req.url.path.endswith("index.html"):
            return httpx.Response(200, content=INDEX)
        if req.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, content=PAGE, headers={"etag": '"v1"'})

    D = _mock(monkeypatch, handler)
    appsettings.acknowledge_terms("fixture-manual")
    s = _run(D)
    assert s["pages"] == {"done": 2} and s["last_run"]["status"] == "completed"
    assert get_conn().execute("SELECT count(*) FROM documents").fetchone()[0] >= 1
    s = _run(D)
    assert s["last_run"]["not_modified"] == 2


def test_downloader_resume_skips_completed_pages_and_keeps_progress(monkeypatch):
    from voltwrench import appsettings
    fetched_urls = []
    fail_second = [True]

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        if req.url.path.endswith("index.html"):
            return httpx.Response(200, content=INDEX)
        fetched_urls.append(req.url.path)
        if req.url.path.endswith("000000000002.html") and fail_second[0]:
            return httpx.Response(404)
        return httpx.Response(200, content=PAGE, headers={"etag": '"v1"'})

    D = _mock(monkeypatch, handler)
    appsettings.acknowledge_terms("fixture-manual")
    s1 = _run(D)
    assert s1["pages"].get("done") == 1 and s1["pages"].get("failed") == 1
    # Resume: page 1 must NOT be re-fetched; only page 2 is fetched.
    fetched_urls.clear()
    fail_second[0] = False
    s2 = _run(D)
    assert s2["pages"] == {"done": 2}
    assert len(fetched_urls) == 1 and fetched_urls[0].endswith("000000000002.html")


@pytest.mark.parametrize("response,expect", [
    (httpx.Response(403), "403"),
    (httpx.Response(200, content=b"<html>Please complete the CAPTCHA</html>"), "CAPTCHA"),
])
def test_downloader_stops_on_access_control(monkeypatch, response, expect):
    from voltwrench import appsettings

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        if req.url.path.endswith("index.html"):
            return httpx.Response(200, content=INDEX)
        return response

    D = _mock(monkeypatch, handler)
    appsettings.acknowledge_terms("fixture-manual")
    s = _run(D)
    assert s["last_run"]["status"] == "blocked" and expect in s["last_run"]["message"]


def test_downloader_honours_robots_disallow(monkeypatch):
    from voltwrench import appsettings

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /manual/", headers={"content-type": "text/plain"})
        raise AssertionError("must not fetch anything after robots.txt disallows")

    D = _mock(monkeypatch, handler)
    appsettings.acknowledge_terms("fixture-manual")
    assert _run(D)["last_run"]["status"] == "blocked"


def test_question_about_other_model_than_profile_abstains(fixture_kb, roadster25):
    from voltwrench.assistant.pipeline import ask
    r = ask("What is the fixture caliper torque on my Model 3?", roadster25["id"], use_llm=False)
    assert r["mode"] == "abstained" and any("model_3" in n for n in r["notes"])


def test_year_outside_generation_is_flagged():
    from voltwrench.assistant.pipeline import profile_conflicts
    from voltwrench.vehicles.profiles import create_vehicle
    v = create_vehicle("M3", attributes={"model": "model_3", "generation": "2024+"})
    notes, hard = profile_conflicts("brake noise on my 2019 car", v)
    assert notes and not hard and "2019" in notes[0]


def test_hv_procedure_in_results_is_withheld_from_model(monkeypatch, fixture_kb, roadster25):
    """A low-risk question whose results include an HV procedure: answer allowed, HV source never sent to the model."""
    from voltwrench.assistant.pipeline import ask
    fb = _install(monkeypatch, [_ans([], insufficient=True)])
    r = ask("fixture caliper front removal and the fixture isolation procedure service plug", roadster25["id"])
    hv = [s for s in r["sources"] if s["specialist"]]
    if r["mode"] == "specialist_referral":
        assert fb.calls == []
    else:
        assert hv and "Fixture high voltage warning" not in json.dumps(fb.calls)



def test_context_budget_falls_back_when_no_source_fits(monkeypatch, fixture_kb, roadster25):
    from voltwrench.assistant.pipeline import ask
    from voltwrench.config import get_settings
    get_settings().llm_num_ctx = 2400  # too small for request + output/retry reserves
    fb = _install(monkeypatch, [_ans([], insufficient=True)])
    r = ask("fixture caliper front nyloc nuts torque", roadster25["id"])
    assert r["mode"] == "retrieval_only" and fb.calls == []
