"""User settings persisted in the local database (things a desktop user changes in the UI)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from .db import get_conn, tx

TERMS_ACK_VERSION = 1


def get(key: str, default: Any = None) -> Any:
    r = get_conn().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(r["value"]) if r else default


def put(key: str, value: Any) -> None:
    with tx() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?,?)", (key, json.dumps(value)))


def online_enabled() -> bool:
    from .config import get_settings
    return bool(get_settings().online_enabled or get("online_enabled", False))


def terms_ack(source_id: str) -> dict | None:
    a = get(f"terms_ack:{source_id}")
    return a if a and a.get("version") == TERMS_ACK_VERSION else None


def acknowledge_terms(source_id: str) -> dict:
    a = {"version": TERMS_ACK_VERSION, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    put(f"terms_ack:{source_id}", a)
    return a


def effective_num_ctx() -> int:
    """Context size: environment override, else the value chosen with the model in the app, else the default."""
    import os
    from .config import get_settings
    if os.environ.get("VOLTWRENCH_LLM_NUM_CTX"):
        return get_settings().llm_num_ctx
    v = get("llm_num_ctx")
    return int(v) if v else get_settings().llm_num_ctx
