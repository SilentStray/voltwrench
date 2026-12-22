"""Source authorization registry.

Each source is described by a YAML manifest in sources/manifests/. The registry is the single
authority on whether a source may be fetched automatically, indexed locally, or redistributed.
Unknown permissions are treated as "no".
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from ..config import get_settings

Perm = Literal["permitted", "not_permitted", "unknown", "user_attested", "user_initiated"]


class Permissions(BaseModel):
    automated_retrieval: Perm = "unknown"
    local_indexing: Perm = "unknown"
    redistribution: Perm = "unknown"


class Download(BaseModel):
    kind: Literal["dita_manual"]
    index_url: str


class Source(BaseModel):
    id: str
    title: str
    publisher: str
    authority: Literal["official", "government", "community", "user"]
    doc_type: str
    url: str | None = None
    canonical_base_url: str | None = None
    parser: str = "auto"
    models: list[str] = Field(default_factory=list)
    # Generations every document of this source applies to ([] = not restricted by the source).
    generations: list[str] = Field(default_factory=list)
    generation_basis: str | None = None
    license: str
    terms_url: str | None = None
    terms_summary: str | None = None
    permissions: Permissions
    last_verified: str | None = None
    notes: str | None = None
    download: Download | None = None

    @property
    def automated_acquisition_enabled(self) -> bool:
        """Scheduled/unattended fetching. Never true for user_initiated or unknown sources."""
        return self.permissions.automated_retrieval == "permitted"

    @property
    def user_download_available(self) -> bool:
        """The user may start a download of this source, after acknowledging its terms."""
        return self.download is not None and self.permissions.automated_retrieval in ("permitted", "user_initiated")

    def manual_import_allowed(self, attestation: str | None) -> tuple[bool, str]:
        p = self.permissions.local_indexing
        if p == "permitted":
            return True, "Local indexing permitted by source terms."
        if p in ("user_attested", "unknown"):
            if attestation and attestation.strip():
                return True, "User attested authorization to possess and process this material."
            return False, (
                "This source requires you to confirm you are authorized to possess and process the "
                "material (for example, you saved publicly offered pages for personal repair research)."
            )
        return False, "Local indexing of this source is not permitted by its registry entry."

    @property
    def redistributable(self) -> bool:
        return self.permissions.redistribution == "permitted"


@lru_cache(maxsize=4)
def _load(dir_: str) -> dict[str, Source]:
    out: dict[str, Source] = {}
    for p in sorted(Path(dir_).glob("*.yaml")):
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        src = Source.model_validate(data)
        if src.id in out:
            raise ValueError(f"Duplicate source id {src.id} in {p}")
        out[src.id] = src
    return out


def all_sources() -> dict[str, Source]:
    return _load(str(get_settings().manifests_dir))


def get_source(source_id: str) -> Source:
    s = all_sources().get(source_id)
    if s is None:
        raise KeyError(f"Unknown source {source_id!r}")
    return s
