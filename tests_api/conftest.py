"""tests_api fixtures: one app per module on the synthetic fixture catalogue and a temporary SQLite database; httpx TestClient with lifespan."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))

from synthetic_catalogue import synthetic_catalogue  # noqa: E402

from rotorforge_api import Settings, create_app  # noqa: E402
from rotorforge_engine import Policy  # noqa: E402


def make_settings(tmp_path: Path, **over) -> Settings:
    s = Settings()
    s.database_url = f"sqlite+aiosqlite:///{tmp_path / 'api.db'}"
    s.catalogue_source = "fixture"
    for k, v in over.items():
        setattr(s, k, v)
    return s


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("api")
    return create_app(make_settings(tmp), catalogue=synthetic_catalogue(), policy=Policy())


@pytest.fixture(scope="module")
def client(app):
    with TestClient(app) as c:
        yield c


def build_request(**over) -> dict:
    base = {"control_system": "radio_fpv", "prop_size_in": 5, "wind": "calm"}
    base.update(over)
    return base
