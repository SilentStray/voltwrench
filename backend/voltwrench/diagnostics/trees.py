"""Interactive diagnostic decision trees (Phase 3 / Issue #10)."""
from __future__ import annotations

import functools
from pathlib import Path

import yaml

from ..retrieval.search import search
from ..vehicles.profiles import get_vehicle

TREES_PATH = Path(__file__).with_name("trees.yaml")


@functools.lru_cache(maxsize=1)
def _load() -> list[dict]:
    data = yaml.safe_load(TREES_PATH.read_text(encoding="utf-8")) or {}
    return list(data.get("trees") or [])


def list_trees() -> list[dict]:
    return [
        {
            "id": t["id"],
            "title": t["title"],
            "category": t.get("category", "general"),
            "summary": t.get("summary", ""),
            "step_count": len(t.get("nodes") or {}),
        }
        for t in _load()
    ]


def get_tree(tree_id: str, vehicle_id: int | None = None) -> dict | None:
    tree = next((t for t in _load() if t["id"] == tree_id), None)
    if tree is None:
        return None
    vehicle = get_vehicle(vehicle_id) if vehicle_id else None
    out = {
        "id": tree["id"],
        "title": tree["title"],
        "category": tree.get("category", "general"),
        "summary": tree.get("summary", ""),
        "start": tree["start"],
        "nodes": {},
    }
    # Attach top applicable local manual matches for each node's manual_query (fast, deterministic FTS5, no vectors).
    for nid, node in (tree.get("nodes") or {}).items():
        n = dict(node)
        mq = n.get("manual_query")
        if mq:
            sr = search(mq, vehicle, limit=3, use_vectors=False)
            n["procedures"] = [
                {"document_id": r["document"]["id"], "title": r["document"]["title"], "procedure_id": r["document"].get("procedure_id")}
                for r in sr["results"]
            ]
        else:
            n["procedures"] = []
        out["nodes"][nid] = n
    return out
