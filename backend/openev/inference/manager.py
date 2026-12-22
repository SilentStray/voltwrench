"""Background local-AI management: hardware detection, Ollama process lifecycle, model downloads.

The app never installs software by itself. If Ollama is installed but not running, the app starts it in the
background (hidden, loopback only) and stops it again on exit. Model downloads happen only when the user
clicks Download in the app.
"""
from __future__ import annotations

import atexit
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from functools import lru_cache
from pathlib import Path

import httpx
import yaml

from ..config import REPO_ROOT, get_settings
from ..netguard import guarded_client
from .backends import InferenceUnavailable, get_backend

_proc: subprocess.Popen | None = None
_pulls: dict[str, dict] = {}


def _bundle_root() -> Path:
    return Path(getattr(sys, "_MEIPASS", REPO_ROOT))


@lru_cache(maxsize=1)
def recommendations() -> dict:
    p = _bundle_root() / "models" / "configurations" / "recommended.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def hardware() -> dict:
    info: dict = {"os": platform.platform(), "cpu": platform.processor() or platform.machine(), "gpus": []}
    try:
        import ctypes

        if sys.platform == "win32":
            class MEMSTAT(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("a", ctypes.c_ulonglong), ("b", ctypes.c_ulonglong), ("c", ctypes.c_ulonglong),
                            ("d", ctypes.c_ulonglong), ("e", ctypes.c_ulonglong)]
            m = MEMSTAT()
            m.dwLength = ctypes.sizeof(MEMSTAT)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            info["ram_gb"] = round(m.ullTotalPhys / 2**30, 1)
        elif hasattr(os, "sysconf"):
            info["ram_gb"] = round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1)
    except Exception:
        info["ram_gb"] = None
    smi = shutil.which("nvidia-smi")
    if smi:
        try:
            out = subprocess.run([smi, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=15, **_no_window()).stdout
            for line in out.strip().splitlines():
                name, mem = [x.strip() for x in line.rsplit(",", 1)]
                info["gpus"].append({"name": name, "vram_gb": round(float(mem) / 1024, 1), "vendor": "nvidia"})
        except Exception:
            pass
    if sys.platform == "darwin" and platform.machine() == "arm64":
        # Apple Silicon: unified memory; Ollama can use most of it.
        info["gpus"].append({"name": "Apple Silicon (unified memory)", "vram_gb": round((info.get("ram_gb") or 0) * 0.66, 1),
                             "vendor": "apple"})
    vram = max([g["vram_gb"] for g in info["gpus"]], default=0)
    tier = None
    for t in recommendations()["tiers"]:
        if vram >= t["min_vram_gb"]:
            tier = t
    info["vram_gb"] = vram
    info["tier"] = {"id": tier["id"], "label": tier["label"]} if tier else None
    return info


def _no_window() -> dict:
    if sys.platform == "win32":
        return {"creationflags": 0x08000000}  # CREATE_NO_WINDOW
    return {}


def find_ollama() -> str | None:
    p = shutil.which("ollama")
    if p:
        return p
    candidates = []
    if sys.platform == "win32":
        la = os.environ.get("LOCALAPPDATA", "")
        candidates += [Path(la) / "Programs" / "Ollama" / "ollama.exe", Path("C:/Program Files/Ollama/ollama.exe")]
    elif sys.platform == "darwin":
        candidates += [Path("/Applications/Ollama.app/Contents/Resources/ollama"), Path("/usr/local/bin/ollama")]
    else:
        candidates += [Path("/usr/local/bin/ollama"), Path("/usr/bin/ollama")]
    for c in candidates:
        if c.exists():
            return str(c)
    return None


def is_running() -> bool:
    try:
        get_backend().list_models()
        return True
    except InferenceUnavailable:
        return False


def ensure_running(timeout_s: float = 30) -> dict:
    """Start `ollama serve` in the background if it is installed and not already running."""
    global _proc
    s = get_settings()
    if s.llm_backend != "ollama":
        return {"running": is_running(), "managed": False, "note": "Using an external OpenAI-compatible endpoint."}
    if is_running():
        return {"running": True, "managed": _proc is not None}
    exe = find_ollama()
    if not exe:
        return {"running": False, "installed": False, "managed": False,
                "note": "Ollama is not installed. Install it from https://ollama.com/download, then reopen OpenEV Workshop."}
    env = dict(os.environ)
    env["OLLAMA_HOST"] = s.llm_base_url.split("://", 1)[-1]  # loopback only (default 127.0.0.1:11434)
    _proc = subprocess.Popen([exe, "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL, **_no_window())
    atexit.register(stop_managed)
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        if is_running():
            return {"running": True, "installed": True, "managed": True}
        if _proc.poll() is not None:
            return {"running": False, "installed": True, "managed": False, "note": "Ollama exited during start-up."}
        time.sleep(0.5)
    return {"running": False, "installed": True, "managed": True, "note": "Ollama did not answer in time."}


def stop_managed() -> None:
    global _proc
    if _proc and _proc.poll() is None:
        _proc.terminate()
        try:
            _proc.wait(10)
        except subprocess.TimeoutExpired:
            _proc.kill()
    _proc = None


def pull(model: str) -> dict:
    """Start a background `ollama pull` with progress (user-initiated)."""
    if model in _pulls and _pulls[model]["status"] == "running":
        return _pulls[model]
    st = {"model": model, "status": "running", "completed": 0, "total": None, "message": "starting"}
    _pulls[model] = st

    def run():
        try:
            base = get_settings().llm_base_url.rstrip("/")
            with guarded_client("inference", timeout=None) as c:  # type: ignore[arg-type]
                with c.stream("POST", f"{base}/api/pull", json={"model": model, "stream": True}) as r:
                    r.raise_for_status()
                    for line in r.iter_lines():
                        if not line:
                            continue
                        d = json.loads(line)
                        if "error" in d:
                            raise RuntimeError(d["error"])
                        st["message"] = d.get("status", "")
                        if d.get("total"):
                            st["total"], st["completed"] = d["total"], d.get("completed", 0)
            st["status"] = "completed"
        except (httpx.HTTPError, RuntimeError, InferenceUnavailable) as e:
            st.update(status="failed", message=str(e))

    threading.Thread(target=run, daemon=True).start()
    return st


def pulls() -> list[dict]:
    return list(_pulls.values())
