"""Release & repository hygiene guard (VW-006).

Modes:
  --repo              Scan git-tracked files for forbidden binaries, databases, logs, model weights,
                      build outputs, eval results, or manufacturer manual HTML.
  --artifact <path>   Scan a built directory or .zip archive for forbidden files (DBs, model weights,
                      manual HTML, GUID-* pages) or leaked manual text markers.

Exit code 0 if clean, 1 if any violation is found.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
import zipfile
from pathlib import Path

FORBIDDEN_TRACKED_RE = re.compile(
    r"(^data/|^evaluations/results/|^dist/|^build/|"
    r"\.(?:exe|zip|7z|sqlite\d*|db|log|gguf|safetensors|bin|html\.gz)$)",
    re.I,
)
GUID_HTML_RE = re.compile(r"(?:^|/)GUID-[0-9A-F-]+\.html$", re.I)
FORBIDDEN_ARTIFACT_EXT = {".sqlite", ".sqlite3", ".db", ".gguf", ".safetensors", ".gz"}
MANUAL_TEXT_MARKERS = (
    b"service.tesla.com/docs/Model3",
    b"service.tesla.com/docs/Roadster",
    b"GUID-00000000-",
)


def check_repo(root: Path) -> list[str]:
    out = subprocess.check_output(["git", "-C", str(root), "ls-files"], text=True)
    violations = []
    for rel in out.splitlines():
        rel = rel.strip()
        if not rel:
            continue
        if FORBIDDEN_TRACKED_RE.search(rel):
            violations.append(f"forbidden tracked path: {rel}")
        if GUID_HTML_RE.search(rel) and not rel.startswith("backend/tests/fixtures/"):
            violations.append(f"manufacturer manual HTML outside fixtures: {rel}")
    return violations


def _scan_member(name: str, data: bytes | None) -> list[str]:
    v = []
    low = name.replace("\\", "/").lower()
    p = Path(low)
    if p.suffix in FORBIDDEN_ARTIFACT_EXT or ".sqlite" in p.name:
        v.append(f"forbidden artifact file: {name}")
    if GUID_HTML_RE.search(name):
        v.append(f"manual HTML in artifact: {name}")
    if data and p.suffix in {".html", ".htm", ".txt", ".json", ".yaml", ".yml", ".md"} and "sources/manifests/" not in low:
        for marker in MANUAL_TEXT_MARKERS:
            if marker in data:
                v.append(f"manual content marker {marker.decode()} in artifact: {name}")
    return v


def check_artifact(target: Path) -> list[str]:
    violations = []
    if target.is_file() and target.suffix.lower() == ".zip":
        with zipfile.ZipFile(target, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                data = zf.read(info.filename) if info.file_size < 5 * 1024 * 1024 else None
                violations.extend(_scan_member(info.filename, data))
    elif target.is_dir():
        for f in target.rglob("*"):
            if not f.is_file():
                continue
            rel = str(f.relative_to(target))
            data = f.read_bytes() if f.stat().st_size < 5 * 1024 * 1024 else None
            violations.extend(_scan_member(rel, data))
    else:
        violations.append(f"artifact path not found: {target}")
    return violations


def write_sha256(target: Path) -> Path:
    h = hashlib.sha256()
    with target.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    out = target.with_name(target.name + ".sha256")
    out.write_text(f"{h.hexdigest()}  {target.name}\n", encoding="utf-8")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="VoltWrench release hygiene checker (VW-006)")
    ap.add_argument("--repo", action="store_true", help="Check git-tracked files")
    ap.add_argument("--artifact", type=Path, help="Check a built directory or zip archive")
    ap.add_argument("--sha256", type=Path, help="Write SHA-256 checksum file for the given artifact")
    args = ap.parse_args()
    root = Path(__file__).resolve().parents[1]
    violations: list[str] = []
    if args.repo:
        violations.extend(check_repo(root))
    if args.artifact:
        violations.extend(check_artifact(args.artifact))
    if violations:
        print("Release guard FAILED:", file=sys.stderr)
        for v in violations:
            print(f"  - {v}", file=sys.stderr)
        return 1
    if args.sha256:
        out = write_sha256(args.sha256)
        print(f"SHA-256 written: {out}")
    print("Release guard OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
