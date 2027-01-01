"""Unit and API tests for Parts & Supersessions and Service Alerts & Bulletins (Issue #10)."""
from fastapi.testclient import TestClient

from voltwrench import bulletins, parts
from voltwrench.ingestion.pipeline import import_path


def test_parts_revision_families_tools_and_alerts(tmp_path):
    d = tmp_path / "docs"
    d.mkdir()
    (d / "caliper_old.md").write_text(
        "# Front Caliper Service\n\n## Replace\n"
        "Replace bolt 1108272-00-A using tool 1000991. Check alert BMS_a123 and DTC P0A80.\n",
        encoding="utf-8",
    )
    (d / "caliper_new.md").write_text(
        "# Updated Front Caliper Service\n\n## Replace\n"
        "Install revised bolt 1108272-00-B.\n",
        encoding="utf-8",
    )
    r = import_path(d, "user-documents", attestation="unit test")
    assert r["imported"] == 2

    assert parts.base_part("1108272-00-B") == ("1108272-00", "B")
    ov = parts.overview(revisions_only=True)
    assert ov["multi_revision_families"] == 1
    codes = {it["code"]: it for it in ov["items"]}
    assert set(codes["1108272-00-A"]["family_revisions"]) == {"1108272-00-A", "1108272-00-B"}

    det = parts.detail("1108272-00-A")
    assert det["base"] == "1108272-00" and det["revision"] == "A"
    assert {s["code"] for s in det["siblings"]} == {"1108272-00-A", "1108272-00-B"}
    assert len(det["procedures"]) == 1

    tools = parts.overview(kind="tool_number")
    assert any(it["code"] == "1000991" for it in tools["items"])

    al = bulletins.list_alerts()
    acodes = {a["code"] for a in al["alerts"]}
    assert {"BMS_A123", "P0A80"} <= acodes
    adet = bulletins.alert_detail("BMS_A123")
    assert adet["code"] == "BMS_A123" and len(adet["procedures"]) == 1

    from voltwrench.api.app import app
    c = TestClient(app, base_url="http://127.0.0.1")
    assert c.get("/api/parts/overview?revisions_only=true").status_code == 200
    assert c.get("/api/parts/detail/1108272-00-A").json()["base"] == "1108272-00"
    assert c.get("/api/alerts/overview").status_code == 200
    assert c.get("/api/alerts/detail/BMS_A123").json()["code"] == "BMS_A123"
