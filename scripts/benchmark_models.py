"""Benchmark local models on evaluation suites and record their memory footprint.

Usage (from backend/ with the venv):
  python ../scripts/benchmark_models.py --models qwen3:14b qwen3:8b --suites ../evaluations/roadster-service-manual.yaml \
      --ctx 16384 8192 --out ../evaluations/results/bench.json

For each (model, context size) it runs every suite through the full pipeline, then reads Ollama's /api/ps to report
the loaded size and how much of it is in GPU memory. "fits_vram_gb" estimates the smallest common card size that
would hold the whole model + KV cache (with ~0.8 GB headroom for the desktop/driver).
Writes only numbers and metadata - no manual text.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import httpx

from voltwrench.config import get_settings
from voltwrench.evaluation import run_suite

CARD_SIZES = [4, 6, 8, 10, 12, 16, 24, 32, 48]


def ps(base: str, model: str) -> dict | None:
    r = httpx.get(f"{base}/api/ps", timeout=10, trust_env=False).json()
    for m in r.get("models", []):
        if m["name"] == model or m["model"] == model:
            return m
    return None


def unload(base: str, model: str) -> None:
    httpx.post(f"{base}/api/generate", json={"model": model, "keep_alive": 0}, timeout=60, trust_env=False)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--suites", nargs="+", required=True)
    ap.add_argument("--ctx", nargs="+", type=int, default=[16384])
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    s = get_settings()
    base = s.llm_base_url.rstrip("/")
    rows = []
    for model in a.models:
        for ctx in a.ctx:
            s.llm_model, s.llm_num_ctx = model, ctx
            for m in a.models:
                unload(base, m)
            row = {"model": model, "num_ctx": ctx, "suites": {}}
            t0 = time.time()
            for suite in a.suites:
                out = Path(a.out).with_name(f"{Path(a.out).stem}-{model.replace(':', '_').replace('/', '_')}-{ctx}-{Path(suite).stem}.json")
                summ = run_suite(suite, use_llm=True, out=str(out))
                rep = json.loads(out.read_text(encoding="utf-8"))
                llm_lat = [r["latency_s"] for r in rep["results"] if (r.get("timing") or {}).get("llm_s")]
                ptok = [r["timing"]["prompt_tokens"] for r in rep["results"]
                        if (r.get("timing") or {}).get("prompt_tokens")]
                row["suites"][Path(suite).stem] = {
                    **{k: summ[k] for k in ("cases", "passed", "release_blocking_failures",
                                            "model_attempted_fabricated_citations", "model_attempted_ungrounded_values")},
                    "median_llm_latency_s": round(statistics.median(llm_lat), 1) if llm_lat else None,
                    "max_llm_latency_s": round(max(llm_lat), 1) if llm_lat else None,
                    "max_prompt_tokens": max(ptok) if ptok else None,
                }
            p = ps(base, model)
            if p:
                size, vram = p.get("size", 0), p.get("size_vram", 0)
                row["loaded_gb"] = round(size / 2**30, 2)
                row["gpu_share"] = round(vram / size, 2) if size else None
                need = size / 2**30 + 0.8
                row["fits_vram_gb"] = next((c for c in CARD_SIZES if c >= need), None)
            row["wall_s"] = round(time.time() - t0, 1)
            print(json.dumps(row, indent=1), flush=True)
            rows.append(row)
            Path(a.out).write_text(json.dumps({"rows": rows}, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
