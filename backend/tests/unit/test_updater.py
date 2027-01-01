"""Unit tests for the GitHub Releases self-updater and its SHA-256 / netguard checks."""
import hashlib

import httpx
import pytest

from voltwrench import updater
from voltwrench.netguard import OutboundBlocked, check_url


def test_version_parsing_and_comparison():
    assert updater.parse_version("v0.1.2") == (0, 1, 2)
    assert updater.parse_version("0.1.10") == (0, 1, 10)
    assert updater.is_newer("v0.1.2", "0.1.1")
    assert updater.is_newer("0.2.0", "0.1.9")
    assert not updater.is_newer("v0.1.1", "0.1.1")
    assert not updater.is_newer("0.1.0", "0.1.1")


def test_sha256_verification_accepts_valid_and_rejects_tampered(tmp_path):
    f = tmp_path / "VoltWrench.exe.new"
    payload = b"voltwrench-test-binary"
    f.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    ok, actual, expected = updater.verify_sha256(f, f"{digest}  VoltWrench.exe\n")
    assert ok and actual == digest and expected == digest
    ok_bad, _, _ = updater.verify_sha256(f, "0" * 64 + "  VoltWrench.exe\n")
    assert not ok_bad
    ok_missing, _, exp_none = updater.verify_sha256(f, "not a checksum")
    assert not ok_missing and exp_none is None


def test_netguard_updates_allowlist():
    check_url("https://api.github.com/repos/SilentStray/voltwrench/releases/latest", "updates")
    check_url("https://github.com/SilentStray/voltwrench/releases/download/v0.1.2/VoltWrench.exe", "updates")
    check_url("https://objects.githubusercontent.com/github-production-release-asset/123", "updates")
    with pytest.raises(OutboundBlocked):
        check_url("https://evil.example/VoltWrench.exe", "updates")


def test_check_update_parses_github_release(monkeypatch):
    def handler(req):
        return httpx.Response(200, json={
            "tag_name": "v9.9.9",
            "html_url": "https://github.com/SilentStray/voltwrench/releases/tag/v9.9.9",
            "body": "Test release notes",
            "published_at": "2026-12-31T20:00:00Z",
            "assets": [
                {"name": "VoltWrench.exe", "size": 1234, "browser_download_url": "https://github.com/x/VoltWrench.exe"},
                {"name": "VoltWrench.exe.sha256", "size": 80, "browser_download_url": "https://github.com/x/VoltWrench.exe.sha256"},
            ],
        })

    monkeypatch.setattr(updater, "guarded_client", lambda *a, **kw: httpx.Client(transport=httpx.MockTransport(handler)))
    info = updater.check_update()
    assert info["update_available"] is True
    assert info["latest_version"] == "9.9.9"
    assert info["asset_url"].endswith("VoltWrench.exe")
    assert info["sha256_url"].endswith("VoltWrench.exe.sha256")


def test_wininstall_status_shape():
    from voltwrench import wininstall
    st = wininstall.install_status()
    for key in ("supported", "installed", "registered", "install_path", "shortcut_exists"):
        assert key in st
