"""Unit and API tests for Phase 4 Electrical & Connectors (Issue #10)."""
from fastapi.testclient import TestClient

from voltwrench import electrical
from voltwrench.ingestion import identifiers as ident
from voltwrench.ingestion.pipeline import import_path


def test_electrical_identifier_extraction():
    found = dict((v, k) for k, v in ident.extract("Disconnect connector X050, check ground G101 and fuse F102."))
    assert found["X050"] == "connector"
    assert found["G101"] == "ground"
    assert found["F102"] == "fuse"


def test_electrical_overview_detail_and_specs(tmp_path):
    d = tmp_path / "elec"
    d.mkdir()
    (d / "harness.md").write_text(
        "# Front Harness Check\n\n## Inspect\n"
        "Disconnect connector X050 and inspect ground G101. Measure 12.5 V and 0.2 ohm across fuse F102.\n",
        encoding="utf-8",
    )
    (d / "hv_conn.md").write_text(
        "# High Voltage Battery Contactor\n\n## Disconnect\n"
        "Disconnect high voltage connector X909 after isolating the 400 V battery pack. Also check X050.\n",
        encoding="utf-8",
    )
    r = import_path(d, "user-documents", attestation="unit test")
    assert r["imported"] == 2

    ov = electrical.overview()
    codes = {it["code"]: it for it in ov["items"]}
    assert "X050" in codes and codes["X050"]["procedures_count"] == 2
    assert "X909" in codes and codes["X909"]["specialist"] is True
    assert "G101" in codes and codes["G101"]["kind"] == "ground"
    assert "F102" in codes and codes["F102"]["kind"] == "fuse"

    det = electrical.detail("X050")
    assert det["code"] == "X050" and len(det["procedures"]) == 2
    rel = {x["code"] for x in det["related_codes"]}
    assert {"G101", "F102", "X909"} <= rel
    assert any(sp["kind"] == "voltage" for sp in det["specs"])

    v_specs = electrical.electrical_specs(kind="voltage")
    assert any("12.5" in sp["value_text"] or "400" in sp["value_text"] for sp in v_specs)

    from voltwrench.api.app import app
    c = TestClient(app, base_url="http://127.0.0.1")
    assert c.get("/api/electrical/overview").status_code == 200
    assert c.get("/api/electrical/detail/X050").json()["code"] == "X050"
    assert c.get("/api/electrical/specs?kind=voltage").status_code == 200
