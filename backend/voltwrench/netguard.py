"""Outbound network policy.

Every outbound HTTP request made by the application goes through `guarded_client()`.
Rules:
  * Loopback destinations (local inference) are always allowed.
  * Non-loopback inference hosts require VOLTWRENCH_ALLOW_REMOTE_INFERENCE.
  * Online services (NHTSA) require the user's online opt-in and must be on the explicit allowlist.
  * Document downloads may reach only hosts of registered sources that declare a download block.
  * Everything else is refused.
There is no silent cloud fallback anywhere in the code base.
"""
from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

import httpx

from .config import get_settings

# Hosts the application may contact when online services are explicitly enabled.
ONLINE_ALLOWLIST = {
    "api.nhtsa.gov": "NHTSA recalls and complaints API (US government, public data)",
    "vpic.nhtsa.dot.gov": "NHTSA vPIC VIN decoder (US government, public data)",
}

# Hosts the application may contact ONLY when the user explicitly checks for or installs an app update.
UPDATE_ALLOWLIST = {
    "api.github.com",
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}


class OutboundBlocked(Exception):
    pass


def _document_hosts() -> set[str]:
    from .sources.registry import all_sources
    return {(urlparse(src.download.index_url).hostname or "").lower()
            for src in all_sources().values() if src.user_download_available}


def is_loopback(host: str) -> bool:
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def check_url(url: str, purpose: str) -> None:
    host = (urlparse(url).hostname or "").lower()
    s = get_settings()
    if purpose == "inference":
        if is_loopback(host) or s.allow_remote_inference:
            return
        raise OutboundBlocked(
            f"Inference endpoint {host!r} is not loopback; set VOLTWRENCH_ALLOW_REMOTE_INFERENCE=1 to allow it."
        )
    if purpose == "documents":
        # Document downloads: only hosts of sources that declare a download, only when the user started it
        # (the caller enforces the per-source terms acknowledgement).
        if host in _document_hosts():
            return
        raise OutboundBlocked(f"Host {host!r} is not a registered document source.")
    if purpose == "online":
        from .appsettings import online_enabled
        if not online_enabled():
            raise OutboundBlocked("Online services are disabled (set VOLTWRENCH_ONLINE=1 to opt in).")
        if host not in ONLINE_ALLOWLIST:
            raise OutboundBlocked(f"Host {host!r} is not on the online-services allowlist.")
        return
    if purpose == "updates":
        if host in UPDATE_ALLOWLIST:
            return
        raise OutboundBlocked(f"Host {host!r} is not on the GitHub release update allowlist.")
    raise OutboundBlocked(f"Unknown outbound purpose {purpose!r}")


def _hook(purpose: str):
    def hook(request: httpx.Request) -> None:
        check_url(str(request.url), purpose)

    return hook


def guarded_client(purpose: str, timeout: float = 30.0, follow_redirects: bool = False) -> httpx.Client:
    # trust_env=False: never route through system proxies implicitly.
    return httpx.Client(
        timeout=timeout,
        trust_env=False,
        follow_redirects=follow_redirects,
        event_hooks={"request": [_hook(purpose)]},
        headers={"User-Agent": "VoltWrench/0.1 (+local-first right-to-repair tool)"},
    )
