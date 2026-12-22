import shutil
from pathlib import Path

import pytest

from openev import config, db
from openev.retrieval import search
from openev.sources import registry

FIXTURES = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Every test gets its own data folder and a manifest set = real manifests + the fixture manual."""
    man = tmp_path / "manifests"
    shutil.copytree(REPO / "sources" / "manifests", man)
    shutil.copy(FIXTURES / "manifests" / "fixture-manual.yaml", man)
    for k in ("OPENEV_ONLINE", "OPENEV_LLM_MODEL", "OPENEV_ACCESS_TOKEN", "OPENEV_ALLOW_REMOTE_INFERENCE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("OPENEV_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OPENEV_MANIFESTS_DIR", str(man))
    # Point inference at a port nothing listens on, so tests never touch a real local model.
    monkeypatch.setenv("OPENEV_LLM_URL", "http://127.0.0.1:9")
    db.reset_conn()
    config._settings = None
    registry._load.cache_clear()
    search.invalidate_cache()
    yield tmp_path
    db.reset_conn()
    config._settings = None


@pytest.fixture
def fixture_kb():
    from openev.ingestion.pipeline import import_path
    return import_path(FIXTURES / "dita", "fixture-manual")


@pytest.fixture
def roadster25():
    from openev.vehicles.profiles import create_vehicle
    return create_vehicle("Test 2.5", attributes={"model": "roadster", "generation": "2.5"})


@pytest.fixture
def roadster15():
    from openev.vehicles.profiles import create_vehicle
    return create_vehicle("Test 1.5", attributes={"model": "roadster", "generation": "1.5"})
