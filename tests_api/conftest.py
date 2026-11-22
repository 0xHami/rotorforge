"""tests_api fixtures: one app per module on the synthetic fixture catalogue and a temporary SQLite database; httpx TestClient with lifespan."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))

from synthetic_catalogue import synthetic_catalogue

from rotorforge_api import Settings, create_app
from rotorforge_engine import Policy
from rotorforge_engine.schema import Licence, PublisherClass, Source

# a test-only maker's source for uploads that must be accepted: the synthetic fixture's own source is refused at upload (CAT-052)
UPLOAD_SOURCE = Source(id="src-upload-test", url="https://example.invalid/upload-test", publisher="Upload test maker",
                       publisher_class=PublisherClass.MANUFACTURER, licence=Licence.COMMERCIAL_OK, retrieved_at=date(2026, 10, 8))


def cited_by(record: dict, source_id: str) -> dict:
    """A component dict whose every provenance entry (its fields' and its thrust tables') cites `source_id` instead."""
    out = dict(record)
    out["provenance"] = {k: {**v, "source_id": source_id} for k, v in (record.get("provenance") or {}).items()}
    if record.get("thrust_tables"):
        out["thrust_tables"] = [{**t, "provenance": {**t["provenance"], "source_id": source_id}} for t in record["thrust_tables"]]
    return out


def make_settings(tmp_path: Path, **over) -> Settings:
    s = Settings()
    s.database_url = f"sqlite+aiosqlite:///{tmp_path / 'api.db'}"
    for k, v in over.items():
        setattr(s, k, v)
    return s


def fixture_catalogue():
    """The synthetic fixture as tests inject it (the service itself never loads it; its kind drives the SYNTHETIC FIXTURE banner)."""
    cat = synthetic_catalogue()
    cat.kind = "synthetic_fixture"
    return cat


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("api")
    return create_app(make_settings(tmp), catalogue=fixture_catalogue(), policy=Policy())


@pytest.fixture(scope="module")
def client(app):
    with TestClient(app) as c:
        yield c


def build_request(**over) -> dict:
    base = {"control_system": "radio_fpv", "prop_size_in": 5, "wind": "calm"}
    base.update(over)
    return base
