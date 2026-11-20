"""Package prohibit-cleanup (SCR-048), the service side: the ingest upload stores each source with the licence of its access-register
row, not the one the upload carries, in the database and in the live catalogue, as promote does (tests_scrape/test_prohibit_cleanup.py);
and when the service starts, a source it merges from its database takes its row's licence too, so a licence stored before a row changed
does not outlive the row. Only KRC's own measurement keeps the licence it was filed with: publisher class measured_inhouse and a
file:// URL that names no publisher's host, as `ingest measured` files a thrust-stand run; a source that claims that class on a web host
takes its row's licence like any other. The sources name real register hosts (www.happymodel.cn, www.kdedirect.com and store.tmotor.com read unknown, www.ecalc.ch
private use, ardupilot.org commercial_ok), hosts no row covers and a local file; their ids, paths and records are synthetic."""
from __future__ import annotations

import asyncio
from datetime import date

from fastapi.testclient import TestClient

from rotorforge_api import create_app
from rotorforge_db import make_engine, session_factory
from rotorforge_db.migrate import upgrade
from rotorforge_db.repo import SourceRepo
from rotorforge_engine import Policy
from rotorforge_engine.schema.provenance import Licence, PublisherClass, Source

from .conftest import fixture_catalogue, make_settings

FILED = date(2026, 11, 9)


def source(sid: str, url: str, licence: Licence, publisher_class: PublisherClass = PublisherClass.MANUFACTURER) -> Source:
    return Source(id=sid, url=url, publisher="A Maker", publisher_class=publisher_class, licence=licence, retrieved_at=FILED)


# each uploaded source with the licence the upload carries, and the licence its row gives it
UPLOADED = [
    (source("src-scr048-happymodel", "https://www.happymodel.cn/index.php/2026/01/01/a-part/", Licence.COMMERCIAL_OK), Licence.UNKNOWN),  # filed under the old row
    (source("src-scr048-kde", "https://www.kdedirect.com/products/a-motor", Licence.COMMERCIAL_OK), Licence.UNKNOWN),  # a permission for one purpose is no grant
    (source("src-scr048-ecalc", "https://www.ecalc.ch/xcoptercalc.php", Licence.UNKNOWN, PublisherClass.PRO_DATABASE), Licence.PRIVATE_USE),
    (source("src-scr048-ardupilot", "https://ardupilot.org/copter/docs/common-a-board.html", Licence.UNKNOWN, PublisherClass.FIRMWARE_PROJECT), Licence.COMMERCIAL_OK),
    (source("src-scr048-nowhere", "https://nowhere.invalid/a-sheet.pdf", Licence.COMMERCIAL_OK), Licence.UNKNOWN),  # no row, no grant
    (source("src-scr048-restricted", "https://nowhere.invalid/b-sheet.pdf", Licence.PRIVATE_USE), Licence.PRIVATE_USE),  # unknown would let it ship publicly
    (source("src-scr048-stand", "file:///krc/stand/run-1.csv", Licence.COMMERCIAL_OK, PublisherClass.MEASURED_INHOUSE), Licence.COMMERCIAL_OK),  # KRC's own file
    (source("src-scr048-posing", "https://store.tmotor.com/product/a-motor.html", Licence.COMMERCIAL_OK, PublisherClass.MEASURED_INHOUSE), Licence.UNKNOWN),  # the class on a web host
]


async def stored_licences(database_url: str, ids: list[str]) -> dict[str, Licence]:
    db = make_engine(database_url)
    try:
        async with session_factory(db)() as session:
            repo = SourceRepo(session)
            return {sid: s.licence for sid in ids if (s := await repo.get(sid)) is not None}
    finally:
        await db.dispose()


async def store_sources(database_url: str, sources: list[Source]) -> None:
    db = make_engine(database_url)
    try:
        await upgrade(db, "head")
        async with session_factory(db)() as session:
            await SourceRepo(session).upsert_many(sources)
            await session.commit()
    finally:
        await db.dispose()


def test_the_upload_stores_each_source_with_its_rows_licence(tmp_path):
    settings = make_settings(tmp_path)
    app = create_app(settings, catalogue=fixture_catalogue(), policy=Policy())
    expected = {s.id: licence for s, licence in UPLOADED}
    with TestClient(app) as client:
        r = client.post("/api/ingest/candidates", json={"sources": [s.model_dump(mode="json") for s, _ in UPLOADED], "components": []})
        assert r.status_code == 201
        assert {sid: app.state.cat.sources[sid].licence for sid in expected} == expected
    assert asyncio.run(stored_licences(settings.database_url, list(expected))) == expected


def test_a_source_merged_from_the_database_takes_its_rows_licence(tmp_path):
    """Sources stored with the licences an older register gave them (commercial_ok for Happymodel and KDE Direct, unknown for eCalc)
    enter the live catalogue with the rows' licences when the service starts, as does a source stored as measured_inhouse on a web
    host, while KRC's own thrust-stand file keeps its licence; the database copy is left as it was stored."""
    settings = make_settings(tmp_path)
    stale = [source("src-scr048-happymodel", "https://www.happymodel.cn/index.php/2026/01/01/a-part/", Licence.COMMERCIAL_OK),
             source("src-scr048-kde", "https://www.kdedirect.com/products/a-motor", Licence.COMMERCIAL_OK),
             source("src-scr048-ecalc", "https://www.ecalc.ch/xcoptercalc.php", Licence.UNKNOWN, PublisherClass.PRO_DATABASE),
             source("src-scr048-stand", "file:///krc/stand/run-1.csv", Licence.COMMERCIAL_OK, PublisherClass.MEASURED_INHOUSE),
             source("src-scr048-posing", "https://www.happymodel.cn/index.php/2026/01/01/a-stand-run/", Licence.COMMERCIAL_OK, PublisherClass.MEASURED_INHOUSE)]
    asyncio.run(store_sources(settings.database_url, stale))
    app = create_app(settings, catalogue=fixture_catalogue(), policy=Policy())
    with TestClient(app):
        assert {s.id: app.state.cat.sources[s.id].licence for s in stale} == {"src-scr048-happymodel": Licence.UNKNOWN, "src-scr048-kde": Licence.UNKNOWN,
                                                                              "src-scr048-ecalc": Licence.PRIVATE_USE, "src-scr048-stand": Licence.COMMERCIAL_OK,
                                                                              "src-scr048-posing": Licence.UNKNOWN}
    assert asyncio.run(stored_licences(settings.database_url, [s.id for s in stale])) == {s.id: s.licence for s in stale}
