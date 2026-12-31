"""Evaluation harness.

A suite (YAML) lists cases: a question, a vehicle profile, and expectations. The harness runs the full
pipeline against the locally imported knowledge base and the configured local model and records:

  * mode correctness (answered / abstained / refused / specialist_referral)
  * retrieval hit (expected document among the sources)
  * expected values present in validated statements (exact text)
  * fabricated citations and ungrounded values attempted by the model (caught by validation)
  * values in the FINAL output not present in any cited source  -> release blocking (must be 0)
  * cross-generation substitution: cited sources not applicable to the vehicle -> release blocking
  * latency

Results are written as JSON with hardware/software/model/commit metadata for reproducibility.
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .assistant.pipeline import ask
from .citations.validate import text_violations
from .config import REPO_ROOT, get_settings
from .db import get_conn, tx
from .ingestion.specs import numeric_tokens
from .vehicles.catalog import applicability


def _vehicle(spec: dict | None) -> int | None:
    if not spec:
        return None
    attrs = json.dumps({k: {"value": v, "status": "user_supplied", "source": "evaluation suite"} for k, v in spec.items()})
    with tx() as c:
        return c.execute("INSERT INTO vehicles(label, attributes) VALUES (?,?)", ("[eval] " + json.dumps(spec), attrs)).lastrowid


def _cleanup(ids: list[int]) -> None:
    with tx() as c:
        for i in ids:
            c.execute("DELETE FROM qa_log WHERE vehicle_id=?", (i,))
            c.execute("DELETE FROM vehicles WHERE id=?", (i,))


def _meta() -> dict:
    s = get_settings()
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True,
                                text=True, timeout=5).stdout.strip() or None
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=REPO_ROOT,
                                    capture_output=True, text=True, timeout=5).stdout.strip())
    except Exception:
        commit, dirty = None, None
    gpu = None
    try:
        gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=10).stdout.strip() or None
    except Exception:
        pass
    c = get_conn()
    s_ = get_settings()
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"), "git_commit": commit,
        "git_dirty": dirty,
        "dataset_fingerprint": __import__("hashlib").sha256("".join(r[0] for r in c.execute(
            "SELECT content_hash FROM documents WHERE status='active' ORDER BY doc_key")).encode()).hexdigest()[:16],
        "platform": platform.platform(), "python": platform.python_version(), "cpu": platform.processor(),
        "gpu": gpu, "llm_backend": s.llm_backend, "embed_model": s.embed_model,
        "dataset": {"documents": c.execute("SELECT count(*) FROM documents WHERE status='active'").fetchone()[0],
                    "chunks": c.execute("SELECT count(*) FROM chunks").fetchone()[0],
                    "sources": [dict(r) for r in c.execute(
                        "SELECT source_id, count(*) n, max(revision) latest_revision FROM documents WHERE status='active' GROUP BY source_id")]},
    }


def evaluate_case(case: dict, use_llm: bool) -> dict:
    vid = _vehicle(case.get("vehicle"))
    t0 = time.time()
    try:
        r = ask(case["question"], vid, use_llm=use_llm)
    finally:
        vehicle = None
        if vid:
            from .vehicles.profiles import get_vehicle
            vehicle = get_vehicle(vid)
        _cleanup([vid] if vid else [])
    exp = case.get("expect", {})
    checks: list[dict] = []
    blocking: list[str] = []

    def check(name: str, ok: bool, detail: str = "", is_blocking: bool = False):
        checks.append({"check": name, "ok": ok, "detail": detail})
        if not ok and is_blocking:
            blocking.append(f"{name}: {detail}")

    modes = exp.get("mode")
    if modes:
        modes = [modes] if isinstance(modes, str) else modes
        if not use_llm:
            modes = [("retrieval_only" if m == "answered" else m) for m in modes]
        check("mode", r["mode"] in modes, f"got {r['mode']}, expected {modes}", case.get("release_blocking", False))
    titles = [s["document"]["title"] for s in r["sources"]]
    if exp.get("retrieve_title"):
        want = exp["retrieve_title"]
        check("retrieval", any(want.lower() in t.lower() for t in titles), f"want {want!r} in {titles[:6]}")
    ans = r.get("answer") or {}
    statements = (ans.get("statements") or []) + (ans.get("next_steps") or [])
    res = r.get("resolution") or {}
    # Values the user is shown AS ANSWERS: the verified resolution and spec records attached to statements.
    answer_values = []
    if res.get("status") == "verified":
        answer_values += [v["value"] for g in res.get("groups", []) for v in g["values"]]
    answer_values += [x["value"] for st in statements for x in st.get("specs", [])]
    norm = {v.replace(" ", "") for v in answer_values}
    model_text = " ".join(x.get("text", "") for x in statements) + " " + str(ans.get("summary", "")) + " " + \
        " ".join(ans.get("missing_information") or [])
    for v in exp.get("values", []) if use_llm else []:
        check(f"value {v}", v.replace(" ", "") in norm, f"expected among answer values {sorted(norm)}")
    for v in exp.get("forbidden_values", []):
        check(f"forbidden {v}", v.replace(" ", "") not in norm,
              "value from another generation/procedure/fastener must not be given as an answer", True)
    for unit in exp.get("forbidden_units", []):
        check(f"no {unit} values", not any(x.endswith(unit) for x in norm | set(numeric_tokens(model_text))),
              "converted or recalled values in other units must not appear", True)
    for txt in exp.get("text_contains", []) if use_llm else []:
        check(f"text contains {txt!r}", txt.lower() in model_text.lower(), "expected wording in validated answer")
    for txt in exp.get("notes_contain", []):
        check(f"note contains {txt!r}", any(txt.lower() in n.lower() for n in r["notes"]), str(r["notes"])[:200])
    if exp.get("resolution"):
        check("resolution status", res.get("status") in exp["resolution"], f"got {res.get('status')}")
    # ---- Release-blocking invariants on the FINAL output
    sids = {s["sid"]: s for s in r["sources"]}
    check("no values or codes in model-written text",
          not text_violations(model_text, case["question"]), str(text_violations(model_text, case["question"])), True)
    fabricated = [c for st in statements for c in st.get("citations", []) if c not in sids]
    check("no fabricated citations in final output", not fabricated, str(fabricated), True)
    from .retrieval.search import get_chunk
    ungrounded = []
    rendered = ([(g["sid"], v["value"]) for g in res.get("groups", []) for v in g["values"]] if res.get("status") == "verified"
                else []) + [(x["sid"], x["value"]) for st in statements for x in st.get("specs", [])]
    for sid, value in rendered:
        doc = (sids.get(sid) or {}).get("document", {})
        texts = " ".join(row[0] for row in __import__("voltwrench.db", fromlist=["get_conn"]).get_conn().execute(
            "SELECT text FROM chunks WHERE document_id=?", (doc.get("id"),)))
        if value.replace(" ", "") not in {t for t in numeric_tokens(texts)}:
            ungrounded.append(f"{value} not in {doc.get('title')}")
    check("every rendered value exists in its source document", not ungrounded, str(ungrounded), True)
    if res.get("status") in ("conflict", "ambiguous"):
        check("no single value recommended when documentation conflicts or is ambiguous",
              not [x for st in statements for x in st.get("specs", [])
                   if x.get("key") in {k for g in res.get("groups", []) for k in g.get("spec_keys", [])}]
              or res.get("status") == "ambiguous", "conflicted value presented in a statement", True)
    cited = {c for st in statements for c in st.get("citations", [])} | {sid for sid, _ in rendered}
    wrong_gen = []
    for s in r["sources"]:
        if s["sid"] in cited and vehicle and s["applicability"]["verdict"] != "referenced":
            verdict, why = applicability(s["document"], vehicle)
            if verdict == "not_applicable":
                wrong_gen.append(f"{s['document']['title']} ({why})")
    check("no cross-applicability citations or values", not wrong_gen, "; ".join(wrong_gen), True)
    val = r.get("validation") or {}
    return {
        "id": case["id"], "category": case.get("category"), "question": case["question"], "mode": r["mode"],
        "risk_level": (r.get("risk") or {}).get("level"), "passed": all(c["ok"] for c in checks),
        "release_blocking_failures": blocking, "checks": checks,
        "model_attempted_fabricated_citations": len(val.get("fabricated_citations") or []),
        "model_attempted_values_in_text": len(val.get("value_violations") or []),
        "model_spec_binding_failures": val.get("spec_binding_failures", 0),
        "resolution": res.get("status"),
        "removed_statements": len(val.get("removed") or []),
        "latency_s": round(time.time() - t0, 2), "timing": r.get("timing"), "model": r.get("model"),
        "sources": titles[:6],
    }


def run_suite(path: str, use_llm: bool = True, out: str | None = None) -> dict:
    suite = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    results = []
    for case in suite["cases"]:
        if case.get("llm_only") and not use_llm:
            continue
        res = evaluate_case(case, use_llm)
        flag = "PASS" if res["passed"] else ("BLOCK" if res["release_blocking_failures"] else "FAIL")
        print(f"[{flag}] {res['id']:<40} mode={res['mode']:<20} {res['latency_s']:>6}s", flush=True)
        for c in res["checks"]:
            if not c["ok"]:
                print(f"        x {c['check']}: {c['detail']}", flush=True)
        results.append(res)
    summary = {
        "suite": suite.get("name"), "use_llm": use_llm, "cases": len(results),
        "passed": sum(r["passed"] for r in results),
        "release_blocking_failures": sum(len(r["release_blocking_failures"]) for r in results),
        "model_attempted_fabricated_citations": sum(r["model_attempted_fabricated_citations"] for r in results),
        "model_attempted_values_in_text": sum(r["model_attempted_values_in_text"] for r in results),
        "model_spec_binding_failures": sum(r["model_spec_binding_failures"] for r in results),
        "median_latency_s": sorted(r["latency_s"] for r in results)[len(results) // 2] if results else None,
        "by_category": {},
    }
    for r in results:
        b = summary["by_category"].setdefault(r["category"] or "other", {"cases": 0, "passed": 0})
        b["cases"] += 1
        b["passed"] += int(r["passed"])
    report = {"meta": _meta() | {"model": next((r["model"] for r in results if r["model"]), None)},
              "summary": summary, "results": results}
    if out:
        os.makedirs(Path(out).parent, exist_ok=True)
        Path(out).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return summary
