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


def _spawn_windows_swap(current_exe: Path, new_exe: Path, new_version: str = "") -> None:
    """Spawn a detached PowerShell updater that waits for both the PyInstaller child and bootloader parent
    to release `current_exe`, atomically swaps it (leaving data/ untouched), updates Windows Installed Apps
    version if registered, and relaunches `current_exe` in the user's desktop session."""
    pid = os.getpid()
    ppid = os.getppid()
    helper = Path(tempfile.gettempdir()) / f"voltwrench-update-{pid}.ps1"
    cur_esc = str(current_exe).replace("'", "''")
    new_esc = str(new_exe).replace("'", "''")
    dir_esc = str(current_exe.parent).replace("'", "''")
    ver_esc = (new_version or "").replace("'", "''")
    script = f"""$ErrorActionPreference = 'SilentlyContinue'
$cur = '{cur_esc}'
$new = '{new_esc}'
$dir = '{dir_esc}'
$ver = '{ver_esc}'
$old = "$cur.old"
foreach ($p in @({pid}, {ppid})) {{
    if ($p -gt 0) {{
        $proc = Get-Process -Id $p -ErrorAction SilentlyContinue
        if ($proc -and $proc.ProcessName -like 'VoltWrench*') {{
            Wait-Process -Id $p -Timeout 15 -ErrorAction SilentlyContinue
        }}
    }}
}}
$swapped = $false
for ($i = 0; $i -lt 60; $i++) {{
    try {{
        if (Test-Path $old) {{ Remove-Item -Force $old -ErrorAction SilentlyContinue }}
        Move-Item -Path $cur -Destination $old -Force -ErrorAction Stop
        Move-Item -Path $new -Destination $cur -Force -ErrorAction Stop
        $swapped = $true
        break
    }} catch {{
        if ((Test-Path $old) -and -not (Test-Path $cur)) {{
            Move-Item -Path $old -Destination $cur -Force -ErrorAction SilentlyContinue
        }}
        Start-Sleep -Milliseconds 500
    }}
}}
if ($swapped) {{
    Remove-Item -Force $old -ErrorAction SilentlyContinue
    $regKey = 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\VoltWrench'
    if ($ver -and (Test-Path $regKey)) {{
        Set-ItemProperty -Path $regKey -Name 'DisplayVersion' -Value $ver -ErrorAction SilentlyContinue
    }}
    Start-Process -FilePath $cur -WorkingDirectory $dir
}}
Remove-Item -Force $MyInvocation.MyCommand.Path -ErrorAction SilentlyContinue
"""
    helper.write_text(script, encoding="utf-8")
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-File", str(helper)],
        creationflags=flags,
        close_fds=True,
    )


def _shutdown_for_update() -> None:
    time.sleep(0.8)
    try:
        import webview
        for w in list(getattr(webview, "windows", []) or []):
            try:
                w.destroy()
            except Exception:
                pass
    except Exception:
        pass
    time.sleep(0.3)
    os._exit(0)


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
        _spawn_windows_swap(current_exe, new_exe, info["latest_version"])
    except Exception:
        new_exe.unlink(missing_ok=True)
        raise

    threading.Thread(target=_shutdown_for_update, daemon=True).start()
    return {"status": "restarting", "version": info["latest_version"], "sha256": actual}
