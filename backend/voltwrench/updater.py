"""User-initiated self-updater from GitHub Releases (with mandatory SHA-256 verification).

Never contacts the network automatically: only runs when the user clicks "Check for updates" or
"Download & Install Update" in the app. All requests go through `netguard.guarded_client("updates")`
which restricts hosts strictly to GitHub release domains (including every redirect hop).
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import __version__
from .netguard import guarded_client

GITHUB_REPO = "SilentStray/voltwrench"
LATEST_RELEASE_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"


class UpdateError(Exception):
    pass


def parse_version(v: str) -> tuple[int, ...]:
    cleaned = re.sub(r"^v", "", (v or "").strip(), flags=re.I)
    parts = [int(p) for p in re.findall(r"\d+", cleaned)]
    return tuple(parts) if parts else (0,)


def is_newer(latest: str, current: str = __version__) -> bool:
    return parse_version(latest) > parse_version(current)


def can_self_update() -> bool:
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False)) and Path(sys.executable).suffix.lower() == ".exe"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def parse_expected_sha256(text: str) -> str | None:
    m = re.search(r"\b([0-9a-fA-F]{64})\b", text or "")
    return m.group(1).lower() if m else None


def verify_sha256(path: Path, sha256_text: str) -> tuple[bool, str, str | None]:
    expected = parse_expected_sha256(sha256_text)
    actual = sha256_file(path)
    return (expected is not None and actual == expected), actual, expected


def check_update() -> dict:
    with guarded_client("updates", timeout=20.0, follow_redirects=True) as client:
        r = client.get(LATEST_RELEASE_URL, headers={"Accept": "application/vnd.github+json"})
        if r.status_code != 200:
            raise UpdateError(f"GitHub API returned HTTP {r.status_code}")
        data = r.json()
    tag = str(data.get("tag_name") or "").strip()
    if not tag:
        raise UpdateError("Latest release has no tag_name.")
    assets = data.get("assets") or []
    exe_asset = next((a for a in assets if str(a.get("name", "")).lower() == "voltwrench.exe"), None)
    sha_asset = next((a for a in assets if str(a.get("name", "")).lower() == "voltwrench.exe.sha256"), None)
    return {
        "current_version": __version__,
        "latest_version": tag.lstrip("vV"),
        "latest_tag": tag,
        "update_available": is_newer(tag, __version__),
        "release_url": data.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases/tag/{tag}",
        "release_notes": str(data.get("body") or "")[:4000],
        "published_at": data.get("published_at"),
        "asset_url": exe_asset.get("browser_download_url") if exe_asset else None,
        "asset_size": exe_asset.get("size") if exe_asset else None,
        "sha256_url": sha_asset.get("browser_download_url") if sha_asset else None,
        "can_self_update": can_self_update() and bool(exe_asset and sha_asset),
    }


def _spawn_windows_swap(current_exe: Path, new_exe: Path) -> None:
    pid = os.getpid()
    helper = Path(tempfile.gettempdir()) / f"voltwrench-update-{pid}.cmd"
    # Waits for current VoltWrench.exe PID to exit, atomically swaps exe (leaving data/ untouched), relaunches.
    script = (
        "@echo off\r\n"
        f":wait\r\n"
        f"tasklist /FI \"PID eq {pid}\" 2>NUL | find \"{pid}\" >NUL\r\n"
        f"if not errorlevel 1 (\r\n"
        f"  timeout /t 1 /nobreak >NUL\r\n"
        f"  goto wait\r\n"
        f")\r\n"
        f"timeout /t 1 /nobreak >NUL\r\n"
        f"move /Y \"{current_exe}\" \"{current_exe}.old\" >NUL 2>&1\r\n"
        f"move /Y \"{new_exe}\" \"{current_exe}\" >NUL 2>&1\r\n"
        f"if errorlevel 1 (\r\n"
        f"  move /Y \"{current_exe}.old\" \"{current_exe}\" >NUL 2>&1\r\n"
        f"  exit /b 1\r\n"
        f")\r\n"
        f"del /F /Q \"{current_exe}.old\" >NUL 2>&1\r\n"
        f"start \"\" \"{current_exe}\"\r\n"
        f"del /F /Q \"%~f0\" >NUL 2>&1\r\n"
    )
    helper.write_text(script, encoding="utf-8")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(["cmd.exe", "/c", str(helper)], creationflags=flags, close_fds=True)


def install_latest() -> dict:
    if not can_self_update():
        raise UpdateError("Self-update is only available when running the standalone Windows VoltWrench.exe.")
    info = check_update()
    if not info["update_available"]:
        return {"status": "up_to_date", "version": __version__}
    if not info["asset_url"] or not info["sha256_url"]:
        raise UpdateError("Latest release is missing VoltWrench.exe or its .sha256 checksum file.")
    current_exe = Path(sys.executable).resolve()
    new_exe = current_exe.with_name(current_exe.name + ".new")
    try:
        with guarded_client("updates", timeout=300.0, follow_redirects=True) as client:
            sha_resp = client.get(info["sha256_url"])
            if sha_resp.status_code != 200:
                raise UpdateError(f"Could not download SHA-256 file (HTTP {sha_resp.status_code}).")
            sha_text = sha_resp.text
            with client.stream("GET", info["asset_url"]) as r:
                if r.status_code != 200:
                    raise UpdateError(f"Could not download VoltWrench.exe (HTTP {r.status_code}).")
                with new_exe.open("wb") as fh:
                    for chunk in r.iter_bytes(chunk_size=1024 * 256):
                        fh.write(chunk)
        ok, actual, expected = verify_sha256(new_exe, sha_text)
        if not ok:
            new_exe.unlink(missing_ok=True)
            raise UpdateError(f"SHA-256 mismatch (expected {expected}, got {actual}); update aborted.")
        _spawn_windows_swap(current_exe, new_exe)
    except Exception:
        new_exe.unlink(missing_ok=True)
        raise

    def _delayed_exit():
        time.sleep(1.2)
        os._exit(0)

    threading.Thread(target=_delayed_exit, daemon=True).start()
    return {"status": "restarting", "version": info["latest_version"], "sha256": actual}
