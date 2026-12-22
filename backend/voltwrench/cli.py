"""Command line interface: serve, import, embed, ask, eval."""
from __future__ import annotations

import argparse
import json
import sys

from .config import get_settings
from .netguard import is_loopback


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="voltwrench", description="VoltWrench (local-first, not affiliated with Tesla)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="Run the web application")
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    i = sub.add_parser("import", help="Import documents you are authorized to possess")
    i.add_argument("path")
    i.add_argument("--source", required=True, help="Source id from sources/manifests")
    i.add_argument("--attest", default="", help="Your statement of authorization (required for most sources)")
    i.add_argument("--models", default="", help="Comma-separated model ids (overrides the source's models)")
    sub.add_parser("embed", help="Compute embeddings for chunks that have none")
    a = sub.add_parser("ask", help="Ask a question from the command line")
    a.add_argument("question")
    a.add_argument("--vehicle", type=int)
    a.add_argument("--no-llm", action="store_true")
    e = sub.add_parser("eval", help="Run an evaluation suite")
    e.add_argument("suite")
    e.add_argument("--no-llm", action="store_true")
    e.add_argument("--out")
    args = ap.parse_args(argv)
    st = get_settings()
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]

    if args.cmd == "serve":
        import uvicorn
        host = args.host or st.host
        st.host = host
        if not is_loopback(host) and not st.access_token:
            print("Refusing to listen on a non-loopback address without VOLTWRENCH_ACCESS_TOKEN set.", file=sys.stderr)
            return 2
        uvicorn.run("voltwrench.api.app:app", host=host, port=args.port or st.port, log_level="info")
        return 0
    if args.cmd == "import":
        from .ingestion.pipeline import import_path
        models = [m for m in args.models.split(",") if m] or None
        print(json.dumps(import_path(args.path, args.source, args.attest, models), indent=2))
        return 0
    if args.cmd == "embed":
        from .retrieval.search import index_embeddings
        print(json.dumps(index_embeddings(progress=lambda n: print(f"  embedded {n}", flush=True))))
        return 0
    if args.cmd == "ask":
        from .assistant.pipeline import ask
        print(json.dumps(ask(args.question, args.vehicle, use_llm=not args.no_llm), indent=2, default=str))
        return 0
    if args.cmd == "eval":
        from .evaluation import run_suite
        res = run_suite(args.suite, use_llm=not args.no_llm, out=args.out)
        return 0 if res["release_blocking_failures"] == 0 else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
