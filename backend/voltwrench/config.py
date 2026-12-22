"""Runtime configuration.

All settings come from environment variables (VOLTWRENCH_*) with safe defaults:
localhost-only binding, no online services, local inference only.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
# Read-only application resources (manifests, catalog, frontend). In a standalone build they live in the bundle.
REPO_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))


def _default_data_dir() -> Path:
    """Development: <repo>/data. Standalone: a 'data' folder next to the program (portable) if writable,
    otherwise the per-user application data folder."""
    if not FROZEN:
        return REPO_ROOT / "data"
    exe_dir = Path(sys.executable).resolve().parent
    portable = exe_dir / "data"
    try:
        portable.mkdir(exist_ok=True)
        probe = portable / ".write-test"
        probe.write_text("ok")
        probe.unlink()
        return portable
    except OSError:
        base = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
        return base / "VoltWrench"


def _env_bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("VOLTWRENCH_DATA_DIR") or _default_data_dir()))
    manifests_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("VOLTWRENCH_MANIFESTS_DIR", REPO_ROOT / "sources" / "manifests"))
    )
    host: str = field(default_factory=lambda: os.environ.get("VOLTWRENCH_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.environ.get("VOLTWRENCH_PORT", "8765")))
    # Required when binding to anything other than loopback.
    access_token: str | None = field(default_factory=lambda: os.environ.get("VOLTWRENCH_ACCESS_TOKEN") or None)

    # Inference: local only by default.
    llm_backend: str = field(default_factory=lambda: os.environ.get("VOLTWRENCH_LLM_BACKEND", "ollama"))
    llm_base_url: str = field(default_factory=lambda: os.environ.get("VOLTWRENCH_LLM_URL", "http://127.0.0.1:11434"))
    llm_model: str = field(default_factory=lambda: os.environ.get("VOLTWRENCH_LLM_MODEL", ""))
    llm_num_ctx: int = field(default_factory=lambda: int(os.environ.get("VOLTWRENCH_LLM_NUM_CTX", "16384")))
    llm_timeout_s: float = field(default_factory=lambda: float(os.environ.get("VOLTWRENCH_LLM_TIMEOUT", "600")))
    embed_model: str = field(default_factory=lambda: os.environ.get("VOLTWRENCH_EMBED_MODEL", "nomic-embed-text"))
    # Allow an inference endpoint on a non-loopback host (e.g. a GPU box on the LAN). Off by default.
    allow_remote_inference: bool = field(default_factory=lambda: _env_bool("VOLTWRENCH_ALLOW_REMOTE_INFERENCE", False))

    # Online services (NHTSA recalls, vPIC VIN decode). Explicit opt-in.
    online_enabled: bool = field(default_factory=lambda: _env_bool("VOLTWRENCH_ONLINE", False))

    max_upload_bytes: int = field(default_factory=lambda: int(os.environ.get("VOLTWRENCH_MAX_UPLOAD_MB", "200")) * 1024 * 1024)
    max_pdf_pages: int = field(default_factory=lambda: int(os.environ.get("VOLTWRENCH_MAX_PDF_PAGES", "5000")))

    @property
    def db_path(self) -> Path:
        return self.data_dir / "voltwrench.sqlite3"

    @property
    def documents_dir(self) -> Path:
        return self.data_dir / "documents"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    def ensure_dirs(self) -> None:
        for p in (self.data_dir, self.documents_dir, self.uploads_dir):
            p.mkdir(parents=True, exist_ok=True)


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
        _settings.ensure_dirs()
    return _settings


def set_settings(s: Settings) -> None:
    global _settings
    _settings = s
    s.ensure_dirs()
