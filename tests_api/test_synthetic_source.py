"""CAT-052: the synthetic test fixture's source (tests/fixtures/synthetic_catalogue.py) is classed manufacturer so the engine's tests build
on it; the service never takes or serves a part that cites it. An upload citing it is rejected (test_api.py's upload test); here a sourced
directory and a database row that cite it serve nothing at startup, while a test-only maker's part beside them is served. The parts are
the fixture's own records; the test-only maker's copy cites `UPLOAD_SOURCE` (conftest.py)."""
from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from rotorforge_api import create_app
from rotorforge_db import make_engine, session_factory, to_db
from rotorforge_db.migrate import upgrade
from rotorforge_engine import Catalogue, Policy
from rotorforge_engine.schema import parse_component

from .conftest import UPLOAD_SOURCE, cited_by, fixture_catalogue, make_settings

FIXTURE_MOTOR = "RF-MOT-S2306"
MAKERS_MOTOR = "RF-MOT-UPLOADED9"


def _two_motors() -> Catalogue:
    """The fixture's 2306 motor as the fixture states it (citing the synthetic source) and a test-only maker's copy under its own id."""
    fixture = fixture_catalogue()
    motor = fixture.get(FIXTURE_MOTOR)
    cat = Catalogue()
    cat.add_source(fixture.sources["src-synthetic-fixture"])
    cat.add_source(UPLOAD_SOURCE)
    cat.add_component(motor)
    cat.add_component(parse_component(cited_by(motor.model_dump(mode="json"), UPLOAD_SOURCE.id) | {"id": MAKERS_MOTOR, "mpn": "UPLOAD-9"}))
    cat.rebuild_summaries()
    return cat


def _served(app_settings) -> dict:
    with TestClient(create_app(app_settings, policy=Policy())) as client:
        health = client.get("/health").json()
        return {"health": health, "fixture": client.get(f"/api/components/{FIXTURE_MOTOR}").status_code,
                "maker": client.get(f"/api/components/{MAKERS_MOTOR}").status_code}


def test_a_sourced_directory_citing_the_synthetic_source_serves_none_of_it(tmp_path):
    sourced = tmp_path / "sourced"
    _two_motors().save_dir(sourced)
    got = _served(make_settings(tmp_path, catalog_dir=str(sourced)))
    assert got["fixture"] == 404 and got["maker"] == 200
    assert got["health"]["catalogue_kind"] == "sourced" and got["health"]["components"] == 1
    assert "catalogue: 1 components citing the synthetic test fixture left out (test data is never served)" in got["health"]["notes"]


def test_a_database_row_citing_the_synthetic_source_is_never_merged_at_startup(tmp_path):
    settings = make_settings(tmp_path, catalog_dir=str(tmp_path / "empty"))

    async def store() -> None:
        db = make_engine(settings.database_url)
        await upgrade(db, "head")
        async with session_factory(db)() as session:
            await to_db(_two_motors(), session)  # both rows stored sourced: the stored set's own gate reads the fixture as a maker
            await session.commit()
        await db.dispose()

    asyncio.run(store())
    got = _served(settings)
    assert got["fixture"] == 404 and got["maker"] == 200 and got["health"]["components"] == 1
    assert "catalogue: 1 components merged from the database" in got["health"]["notes"]
