"""Unit and API tests for interactive diagnostic decision trees (Issue #10)."""
from fastapi.testclient import TestClient

from voltwrench.diagnostics import trees


def test_all_diagnostic_trees_have_valid_graph_structure():
    all_t = trees.list_trees()
    assert len(all_t) >= 5
    for summary in all_t:
        t = trees.get_tree(summary["id"])
        assert t is not None
        nodes = t["nodes"]
        assert t["start"] in nodes
        for nid, node in nodes.items():
            assert node.get("prompt")
            assert node.get("safety_level") in (1, 2, 3, 4)
            if node.get("specialist_referral"):
                assert node["safety_level"] == 4 and node.get("outcome")
            else:
                opts = node.get("options") or []
                assert opts, f"{summary['id']}.{nid} has no options"
                for opt in opts:
                    assert opt.get("label")
                    if opt.get("next"):
                        assert opt["next"] in nodes, f"Broken edge {summary['id']}.{nid} -> {opt['next']}"
                    else:
                        assert opt.get("outcome")


def test_diagnostic_trees_api_endpoints():
    from voltwrench.api.app import app
    c = TestClient(app, base_url="http://127.0.0.1")
    r = c.get("/api/diagnostics/trees")
    assert r.status_code == 200 and len(r.json()) >= 5
    tid = r.json()[0]["id"]
    d = c.get(f"/api/diagnostics/trees/{tid}")
    assert d.status_code == 200 and d.json()["id"] == tid
    assert c.get("/api/diagnostics/trees/does-not-exist").status_code == 404
