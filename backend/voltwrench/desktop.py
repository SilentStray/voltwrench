"""Standalone desktop launcher.

Starts the local API on a free loopback port, starts the local AI (Ollama) in the background if it is
installed, and opens the interface in a native window. Closing the window shuts everything down,
including an Ollama process this program started (an Ollama that was already running is left alone).
"""
from __future__ import annotations

import logging
import os
import socket
import sys
import threading
import time
import webbrowser
from logging.handlers import RotatingFileHandler

import httpx
import uvicorn

from .config import get_settings


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _setup_logging() -> None:
    s = get_settings()
    logdir = s.data_dir / "logs"
    logdir.mkdir(parents=True, exist_ok=True)
    h = RotatingFileHandler(logdir / "voltwrench.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(h)


def main() -> int:
    args = set(sys.argv[1:])
    if "--install" in args:
        from . import wininstall
        wininstall.install_app()
        return 0
    if "--uninstall" in args:
        from . import wininstall
        wininstall.uninstall_app(delete_exe=True)
        return 0
    _setup_logging()
    log = logging.getLogger("voltwrench.desktop")
    try:
        from . import wininstall
        wininstall.refresh_registry_version()
    except Exception:
        pass
    s = get_settings()
    s.host = "127.0.0.1"  # the desktop app is never exposed on the network
    s.port = int(os.environ.get("VOLTWRENCH_PORT") or 0) or _free_port()
    from .api.app import app
    from .inference import manager as ai

    config = uvicorn.Config(app, host=s.host, port=s.port, log_config=None, access_log=False)
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True, name="api")
    t.start()
    url = f"http://127.0.0.1:{s.port}/"
    for _ in range(200):
        try:
            if httpx.get(url + "api/openapi.json", timeout=1, trust_env=False).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    log.info("API listening on %s (data: %s)", url, s.data_dir)
    threading.Thread(target=lambda: log.info("local AI: %s", ai.ensure_running()), daemon=True, name="ai").start()

    try:
        if os.environ.get("VOLTWRENCH_HEADLESS") == "1":
            webview = None
        else:
            import webview  # pywebview: native window using the system web engine (WebView2 on Windows)
    except ImportError:
        webview = None
    try:
        if webview is not None:
            webview.create_window("VoltWrench", url, width=1440, height=920, min_size=(900, 600),
                                  text_select=True)
            webview.start(private_mode=False, storage_path=str(s.data_dir / "webview"))
        else:
            if os.environ.get("VOLTWRENCH_HEADLESS") != "1":
                webbrowser.open(url)
            print(f"VoltWrench is running at {url} - press Ctrl+C to quit.")
            while t.is_alive():
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        server.should_exit = True
        ai.stop_managed()
        t.join(timeout=10)
    return 0


if __name__ == "__main__":
    sys.exit(main())
