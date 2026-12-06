"""DAT-010 … DAT-022 and DAT-024 (docs/DATA.md), one test per item, each run on SQLite and Postgres."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import fmean, pstdev

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import func, inspect, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from rotorforge_db import from_db, make_engine, to_db
from rotorforge_db.convert import index_values
from rotorforge_db.engine import DEFAULT_URL, database_url
from rotorforge_db.migrate import current_revision, downgrade, upgrade
from rotorforge_db.models import ALL_TABLES, Base, ListingRow, RawCaptureRow
from rotorforge_db.repo import BuildRepo, CandidateRepo, ComponentRepo, FrontierRepo, ListingRepo, MarginPresetRepo, PolicyRepo, ProfileRepo, RawCaptureRepo, SourceRepo
from rotorforge_engine import Engine
from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.policy import Policy
from rotorforge_engine.schema import ESC, Battery, Build, Category, Derivation, FieldProvenance, Frame, Listing, Motor, Propeller, PublisherClass, Refusal, RequirementSet, Source
from rotorforge_scrape.capture import CaptureStore

ROOT = Path(__file__).resolve().parents[1]
PROFILES_DIR = ROOT / "catalog_data" / "profiles"
FIXTURE_SOURCE_ID = "src-synthetic-fixture"

TEST_SOURCE = Source(id="src-test-maker", url="https://example.invalid/test-maker", publisher="TEST MAKER (synthetic)",
                     publisher_class=PublisherClass.MANUFACTURER, retrieved_at=date(2026, 10, 8))


def _motor(cid: str = "RF-MOT-TEST0001") -> Motor:
    """A minimal sourced motor for the listing tests; synthetic, never catalogue data."""
    m = Motor(id=cid, category=Category.MOTOR, brand="Test", mpn=cid, name="synthetic test motor", kv=1000, mass_g=30, cells_min=4, cells_max=6)
    m.provenance = {k: FieldProvenance(source_id=TEST_SOURCE.id, derivation=Derivation.STATED) for k in m.spec_fields()}
    return m


async def _seed_one_motor(session: AsyncSession) -> str:
    await SourceRepo(session).upsert(TEST_SOURCE)
    m = _motor()
    await ComponentRepo(session).upsert(m, "sourced")
    await session.commit()
    return m.id


async def _table_names(engine: AsyncEngine) -> set[str]:
    async with engine.connect() as conn:
        return set(await conn.run_sync(lambda c: inspect(c).get_table_names()))


# --------------------------------------------------------------------------- DAT-010
@pytest.mark.asyncio
async def test_engine_and_session_both_dialects(session: AsyncSession, dialect: str, monkeypatch: pytest.MonkeyPatch) -> None:
    assert session.bind.dialect.name == {"sqlite": "sqlite", "postgres": "postgresql"}[dialect]
    assert (await session.execute(text("SELECT 1"))).scalar_one() == 1
    if dialect == "sqlite":
        assert (await session.execute(text("PRAGMA foreign_keys"))).scalar_one() == 1  # FK behaviour matches Postgres
    # URL resolution: argument, then DATABASE_URL, then the SQLite default (no connection is made)
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///./from-env.db")
    assert database_url() == "sqlite+aiosqlite:///./from-env.db"
    assert database_url("postgresql+asyncpg://u:p@h/db") == "postgresql+asyncpg://u:p@h/db"
    monkeypatch.delenv("DATABASE_URL")
    assert database_url() == DEFAULT_URL
    engine = make_engine()
    assert engine.dialect.name == "sqlite" and engine.url.database == "./rotorforge.db"
    await engine.dispose()


# --------------------------------------------------------------------------- DAT-011
@pytest.mark.asyncio
async def test_migrate_up_and_down(db: AsyncEngine) -> None:
    names = await _table_names(db)
    assert set(ALL_TABLES) <= names and "alembic_version" in names
    assert len(ALL_TABLES) == 17
    assert await current_revision(db) == "0001"
    # the migration and the models describe the same schema
    async with db.connect() as conn:
        diffs = await conn.run_sync(lambda c: compare_metadata(MigrationContext.configure(c), Base.metadata))
    assert diffs == []
    await downgrade(db, "base")
    names = await _table_names(db)
    assert not (set(ALL_TABLES) & names)
    assert await current_revision(db) is None
    await upgrade(db, "head")
    assert set(ALL_TABLES) <= await _table_names(db)
    assert await current_revision(db) == "0001"


# --------------------------------------------------------------------------- DAT-012
@pytest.mark.asyncio
async def test_catalogue_round_trip_hash_and_stats_equal(session: AsyncSession, cat: Catalogue) -> None:
    await to_db(cat, session)
    await session.commit()
    cat2 = await from_db(session)
    assert cat2.hash() == cat.hash()
    assert cat2.stats() == cat.stats()
    assert set(cat2.components) == set(cat.components)
    assert cat2.allow_unsourced is False
    assert {r.status for r in await ComponentRepo(session).rows()} == {"sourced"}  # every fixture part passes the gate
    for cid in cat.listings:
        assert cat2.summary(cid) == cat.summary(cid)
    assert cat2.sources[FIXTURE_SOURCE_ID] == cat.sources[FIXTURE_SOURCE_ID]


# --------------------------------------------------------------------------- DAT-013
@pytest.mark.asyncio
async def test_component_index_matches_spec(session: AsyncSession, cat: Catalogue) -> None:
    await to_db(cat, session)
    await session.commit()
    repo = ComponentRepo(session)
    seen: set[str] = set()
    for c in cat.components.values():
        idx = await repo.index(c.id)
        assert idx is not None, c.id
        got = {k: getattr(idx, k) for k in ("kv", "cells_min", "cells_max", "diameter_in", "wheelbase_mm", "arms", "capacity_mah", "cont_current_a")}
        if isinstance(c, Motor):
            assert (got["kv"], got["cells_min"], got["cells_max"]) == (c.kv, c.cells_min, c.cells_max)
            assert got["diameter_in"] is None and got["wheelbase_mm"] is None and got["capacity_mah"] is None and got["cont_current_a"] is None
        elif isinstance(c, Propeller):
            assert got["diameter_in"] == c.diameter_in and got["kv"] is None
        elif isinstance(c, Frame):
            assert (got["wheelbase_mm"], got["arms"]) == (c.wheelbase_mm, c.arms)
        elif isinstance(c, Battery):
            assert (got["capacity_mah"], got["cells_min"], got["cells_max"]) == (c.capacity_mah, c.cells, c.cells)
        elif isinstance(c, ESC):
            assert (got["cont_current_a"], got["cells_min"], got["cells_max"]) == (c.cont_current_a, c.cells_min, c.cells_max)
        assert got == index_values(c)
        seen.add(c.category.value)
    assert {"motor", "propeller", "frame", "battery", "esc", "powertrain", "stack"} <= seen
    # maintained on write, trigger-free: a changed spec changes the index row and the thrust-table rows
    m = next(c for c in cat.components.values() if isinstance(c, Motor) and c.thrust_tables)
    assert len(await repo.thrust_tables(m.id)) == len(m.thrust_tables)
    changed = m.model_copy(update={"kv": m.kv + 100, "thrust_tables": m.thrust_tables[:1]})
    await repo.upsert(changed, "sourced")
    await session.commit()
    session.expire_all()
    idx = await repo.index(m.id)
    assert idx is not None and idx.kv == m.kv + 100
    tables = await repo.thrust_tables(m.id)
    assert len(tables) == 1 and tables[0].source_id == FIXTURE_SOURCE_ID and tables[0].voltage_v == m.thrust_tables[0].voltage_v


# --------------------------------------------------------------------------- DAT-014
@pytest.mark.asyncio
async def test_listings_append_only_latest_and_history(session: AsyncSession) -> None:
    cid = await _seed_one_motor(session)
    repo = ListingRepo(session)
    first = Listing(component_id=cid, store="Store A", url="https://example.invalid/a", price_usd=10.0, ships_from="US", retrieved_at=date(2026, 10, 1))
    second = first.model_copy(update={"price_usd": 12.0, "retrieved_at": date(2026, 10, 2)})
    await repo.append(first)
    await repo.append(second)
    await session.commit()
    assert len(await repo.history(cid)) == 2
    latest = await repo.latest(cid)
    assert len(latest) == 1 and latest[0].price_usd == 12.0 and latest[0].retrieved_at == date(2026, 10, 2)
    assert await session.scalar(select(func.count()).select_from(ListingRow).where(ListingRow.component_id == cid)) == 2  # nothing overwritten
    # another store is another key in the latest view
    other = first.model_copy(update={"store": "Store B", "url": "https://example.invalid/b", "price_usd": 9.0})
    await repo.append(other)
    await session.commit()
    assert len(await repo.latest(cid)) == 2 and len(await repo.history(cid)) == 3
    # the catalogue built from the database sees exactly the latest view and the whole history
    loaded = await from_db(session)
    assert len(loaded.listings[cid]) == 2 and len(loaded.listing_history[cid]) == 3
    assert loaded.unit_price(cid) == 9.0


# --------------------------------------------------------------------------- DAT-015
@pytest.mark.asyncio
async def test_build_persisted_and_read_back(session: AsyncSession, cat: Catalogue) -> None:
    policy = Policy()
    req = RequirementSet(control_system="radio_fpv", prop_size_in=3, wind="calm")
    result = Engine(cat, policy).build(req)
    assert isinstance(result, (Build, Refusal))
    prow = await PolicyRepo(session).save(policy, created_by="test")
    run_id = result.run.run_id if result.run is not None else "run-without-meta"
    repo = BuildRepo(session)
    await repo.save(run_id, req, result, policy_id=prow.id, catalogue_hash=cat.hash(), owner="tester")
    await session.commit()
    got = await repo.get(run_id)
    assert got is not None
    assert (got.run_id, got.policy_id, got.catalogue_hash, got.owner) == (run_id, prow.id, cat.hash(), "tester")
    assert BuildRepo.requirement_model(got) == req
    back = BuildRepo.result_model(got)
    assert type(back) is type(result)
    assert back.model_dump(mode="json") == result.model_dump(mode="json")
    stored_policy = PolicyRepo.load(prow)
    assert stored_policy.diff(policy) == {}
    # Note: `Policy().hash()` differs from the hash of any validated copy of the same values (defaults are not validated,
    # so `connector_limits_a` holds ints that `Policy.hash()` serialises as 30, not 30.0); the stored copy is a validated one.
    assert stored_policy.hash() == Policy.model_validate(policy.model_dump()).hash()
    # the same run id (same inputs, catalogue and policy) refreshes the row instead of duplicating it
    await repo.save(run_id, req, result, policy_id=prow.id, catalogue_hash=cat.hash(), owner="tester-2")
    await session.commit()
    rows = await repo.list()
    assert len(rows) == 1 and rows[0].owner == "tester-2"
    assert await repo.get("no-such-run") is None


# --------------------------------------------------------------------------- DAT-016
ASKED = {"confidence_refuse_below": 0.9}  # every seeded profile asks a confidence of 0.90 (DECISIONS.md section 5)
EXPECTED_PROFILES = {
    "3-inch trainer": dict(control_system="radio_fpv", prop_size_in=3, wind="calm", margin_overrides=ASKED),
    "5-inch trainer, cheapest": dict(control_system="radio_fpv", prop_size_in=5, wind="calm", objective="cheap", margin_overrides=ASKED),
    "7-inch long range, 10 km": dict(control_system="radio_fpv", prop_size_in=7, wind="calm", range_km=10, margin_overrides=ASKED),
    "fibre, human pilot, 3 kg, 10 km": dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate", margin_overrides=ASKED),
    "fibre, AI ground station, 3 kg, 10 km": dict(control_system="fibre_ai_ground", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate", margin_overrides=ASKED),
    "autonomous, no payload, 1 km, 15 min": dict(control_system="autonomous_onboard", range_km=1, endurance_min=15, wind="moderate", margin_overrides=ASKED),
}


@pytest.mark.asyncio
async def test_the_reference_aircraft_and_the_foundational_types_are_seeded(session: AsyncSession) -> None:
    repo = ProfileRepo(session)
    rows = await repo.seed_from_dir(PROFILES_DIR)
    await session.commit()
    assert len(rows) == 27
    stored = await repo.list()
    assert [r.name for r in stored[:6]] == list(EXPECTED_PROFILES)  # the six reference aircraft, in demo.py order
    for r in stored[:6]:
        assert r.requirement == EXPECTED_PROFILES[r.name]
        req = ProfileRepo.requirement(r)
        assert req == RequirementSet(**EXPECTED_PROFILES[r.name]) and req.missing_fields() == []
    # then the 21 foundational types of the reference guide, in number order, each a whole request asking 90 % confidence
    types = stored[6:]
    assert [r.name[:8] for r in types] == [f"Type {n:02d}:" for n in range(1, 22)]
    for r in types:
        assert ProfileRepo.requirement(r).missing_fields() == [] and r.requirement["margin_overrides"] == ASKED
    # idempotent
    await repo.seed_from_dir(PROFILES_DIR)
    await session.commit()
    assert len(await repo.list()) == 27
    fibre = await repo.get("fibre, human pilot, 3 kg, 10 km")
    assert fibre is not None and ProfileRepo.requirement(fibre).one_way is True


# --------------------------------------------------------------------------- DAT-017
@pytest.mark.asyncio
async def test_policy_versions_kept(session: AsyncSession) -> None:
    repo = PolicyRepo(session)
    v1 = Policy()
    await repo.save(v1, created_by="admin")
    v2 = v1.bump("thrust_derate 0.70 -> 0.75 after bench data", who="admin").model_copy(update={"thrust_derate": 0.75})
    await repo.save(v2, created_by="admin")
    await session.commit()
    history = await repo.history()
    assert [h.version for h in history] == [1, 2]
    assert [h.created_by for h in history] == ["admin", "admin"]
    latest = await repo.latest()
    assert latest is not None and latest.version == 2
    assert PolicyRepo.load(history[0]).thrust_derate == 0.70  # the old version is kept unchanged
    assert PolicyRepo.load(latest).thrust_derate == 0.75
    assert PolicyRepo.load(history[0]).diff(PolicyRepo.load(latest)) == {"thrust_derate": (0.70, 0.75)}
    assert PolicyRepo.load(latest).changelog[-1]["change"].startswith("thrust_derate")
    assert PolicyRepo.load(latest).diff(v2) == {} and PolicyRepo.load(history[0]).diff(v1) == {}
    assert PolicyRepo.load(latest).hash() != PolicyRepo.load(history[0]).hash()  # the hash names the version a result was computed with
    assert await repo.latest("no-such-policy") is None


# --------------------------------------------------------------------------- DAT-018
@pytest.mark.asyncio
async def test_promote_from_candidates_table(session: AsyncSession, cat: Catalogue) -> None:
    """A candidate whose every field cites a maker's source promotes; one with a field from a forum, one the schema refuses and one that
    cites the synthetic test fixture's source are held with the reasons (CAT-052: the fixture is classed manufacturer, and the database
    promote reads its marker)."""
    sources = SourceRepo(session)
    await sources.upsert(cat.sources[FIXTURE_SOURCE_ID])
    maker = Source(id="src-maker-test", url="https://example.invalid/maker", publisher="Maker (test)", publisher_class=PublisherClass.MANUFACTURER, retrieved_at=date(2026, 10, 8))
    forum = Source(id="src-forum", url="https://example.invalid/forum", publisher="a forum", publisher_class=PublisherClass.UNSOURCED, retrieved_at=date(2026, 10, 8))
    await sources.upsert(maker)
    await sources.upsert(forum)
    fixture = next(c for c in cat.components.values() if isinstance(c, Motor))
    good = fixture.model_copy(update={"id": "RF-MOT-MAKER01", "mpn": "MAKER01",
                                      "provenance": {k: p.model_copy(update={"source_id": maker.id}) for k, p in fixture.provenance.items()},
                                      "thrust_tables": [t.model_copy(update={"provenance": t.provenance.model_copy(update={"source_id": maker.id})}) for t in fixture.thrust_tables]})
    unsourced = good.model_copy(update={"id": "RF-MOT-UNSRC01", "mpn": "UNSRC01",
                                        "provenance": {**good.provenance, "kv": FieldProvenance(source_id=forum.id, derivation=Derivation.STATED)}})
    repo = CandidateRepo(session)
    await repo.add(good.model_dump(mode="json"), capture_sha="a" * 64)
    await repo.add(unsourced.model_dump(mode="json"), capture_sha="b" * 64)
    await repo.add({"id": "RF-MOT-BROKEN", "category": "motor", "brand": "X", "mpn": "B", "name": "no kv"})
    await repo.add(fixture.model_dump(mode="json"), capture_sha="c" * 64)
    await session.commit()
    assert len(await repo.new()) == 4
    assert (await sources.publisher_of())[FIXTURE_SOURCE_ID] is PublisherClass.UNSOURCED  # the database never vouches for the fixture

    result = await repo.promote()
    await session.commit()
    assert result.promoted == [good.id]
    assert set(result.held) == {"RF-MOT-UNSRC01", "RF-MOT-BROKEN", fixture.id}
    assert any("kv" in reason for reason in result.held["RF-MOT-UNSRC01"])
    assert any(reason.startswith("parse error") for reason in result.held["RF-MOT-BROKEN"])
    assert result.held[fixture.id][0] == f"cites the synthetic test fixture's source {FIXTURE_SOURCE_ID}: test data is never promoted"
    held = await repo.held()
    assert {h.component_id for h in held} == {"RF-MOT-UNSRC01", "RF-MOT-BROKEN", fixture.id}
    assert all(h.validation and h.validation["held_reason"] for h in held)
    assert [p.component_id for p in await repo.promoted()] == [good.id]
    assert await repo.new() == []
    row = await ComponentRepo(session).row(good.id)
    assert row is not None and row.status == "sourced"
    assert await ComponentRepo(session).row("RF-MOT-UNSRC01") is None and await ComponentRepo(session).row(fixture.id) is None  # held records never reach the components table
    loaded = await from_db(session)
    assert list(loaded.components) == [good.id]
    assert loaded.get(good.id).model_dump(mode="json") == good.model_dump(mode="json")


# --------------------------------------------------------------------------- DAT-019
@pytest.mark.asyncio
async def test_raw_capture_sha_recorded(session: AsyncSession, tmp_path: Path) -> None:
    content = b"<html><body>synthetic page, not a real source</body></html>"
    capture = CaptureStore.as_raw_capture(CaptureStore(tmp_path / "raw").save("https://example.invalid/page", content, "text/html", 200))
    assert capture.sha256 == hashlib.sha256(content).hexdigest()
    assert Path(capture.path).read_bytes() == content
    repo = RawCaptureRepo(session)
    await repo.record_capture(capture, status=200, headers={"content-type": "text/html"})
    await session.commit()
    got = await repo.get(capture.sha256)
    assert got is not None
    assert (got.sha256, got.url, got.path, got.content_type, got.status) == (capture.sha256, capture.url, capture.path, "text/html", 200)
    assert got.headers == {"content-type": "text/html"}
    assert got.fetched_at.date() == capture.fetched_at
    # deduplicated by sha: the same bytes are one capture
    again = await repo.record(capture.sha256, "https://example.invalid/mirror", "text/html", "elsewhere.html")
    await session.commit()
    assert again.url == capture.url
    assert await session.scalar(select(func.count()).select_from(RawCaptureRow)) == 1
    assert await repo.exists(capture.sha256) and not await repo.exists("0" * 64)


# --------------------------------------------------------------------------- DAT-020
@pytest.mark.asyncio
async def test_listing_history_variance(session: AsyncSession) -> None:
    cid = await _seed_one_motor(session)
    repo = ListingRepo(session)
    assert await repo.price_variance(cid) is None
    prices = [10.0, 12.0, 14.0]
    for i, p in enumerate(prices):
        await repo.append(Listing(component_id=cid, store="Store A", url="https://example.invalid/a", price_usd=p, retrieved_at=date(2026, 10, 1 + i)))
    await session.commit()
    cv = await repo.price_variance(cid)
    assert cv == pytest.approx(pstdev(prices) / fmean(prices))
    assert await repo.price_stability(cid) == pytest.approx(Catalogue.price_stability(prices))
    assert await repo.price_stability(cid) == pytest.approx(1 - cv)
    # unit prices: a 4-pack at 48 USD is 12 USD a unit
    await repo.append(Listing(component_id=cid, store="Store A", url="https://example.invalid/a", price_usd=48.0, units_per_listing=4, retrieved_at=date(2026, 10, 5)))
    await session.commit()
    assert await repo.unit_prices(cid) == [10.0, 12.0, 14.0, 12.0]
    # and the catalogue built from the database carries price stability into the summary (ENG-092 input)
    loaded = await from_db(session)
    assert loaded.summary(cid).price_stability == pytest.approx(Catalogue.price_stability([10.0, 12.0, 14.0, 12.0, 12.0]))


# --------------------------------------------------------------------------- DAT-021
@pytest.mark.asyncio
async def test_catalogue_hash_changes_when_a_part_changes(session: AsyncSession, cat: Catalogue) -> None:
    await to_db(cat, session)
    await session.commit()
    h0 = cat.hash()
    assert (await from_db(session)).hash() == h0
    frame = next(c for c in cat.components.values() if isinstance(c, Frame))
    repo = ComponentRepo(session)
    before = await repo.row(frame.id)
    assert before is not None
    created_at, updated_before = before.created_at, before.updated_at
    heavier = frame.model_copy(update={"mass_g": frame.mass_g + 1.0})
    await repo.upsert(heavier, "sourced")
    await session.commit()
    changed = await from_db(session)
    assert changed.hash() != h0
    assert changed.get(frame.id).mass_g == frame.mass_g + 1.0
    assert set(changed.components) == set(cat.components)
    after = await repo.row(frame.id)
    assert after is not None and after.created_at == created_at and after.updated_at >= updated_before
    # the hash is a function of the content: restoring the part restores the hash
    await repo.upsert(frame, "sourced")
    await session.commit()
    assert (await from_db(session)).hash() == h0


# --------------------------------------------------------------------------- DAT-022
@pytest.mark.asyncio
async def test_margin_preset_save_and_reuse(session: AsyncSession) -> None:
    repo = MarginPresetRepo(session)
    overrides = {"thrust_derate": 0.85, "min_twr_moderate": 1.6}
    await repo.save("hamed", "expendable quad", "minimal", overrides, policy=Policy())
    await session.commit()
    presets = await repo.list("hamed")
    assert [p.name for p in presets] == ["expendable quad"]
    fields = MarginPresetRepo.apply(presets[0])
    assert fields == {"margin_profile": "minimal", "margin_overrides": overrides}
    req = RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, layout="quad", **fields)
    assert req.margin_profile.value == "minimal" and req.margin_overrides == overrides
    effective = Policy().effective(req.margin_profile.value, req.margin_overrides)
    assert effective.thrust_derate == 0.85 and effective.min_twr_moderate == 1.6
    # saving the same name again updates in place
    await repo.save("hamed", "expendable quad", "standard", {})
    await session.commit()
    again = await repo.get("hamed", "expendable quad")
    assert again is not None and again.profile == "standard" and again.overrides == {} and len(await repo.list("hamed")) == 1
    assert await repo.list("someone-else") == []
    # invalid presets are refused before anything is stored
    with pytest.raises(ValueError):
        await repo.save("hamed", "bad", "reckless", {})
    with pytest.raises(ValueError):
        await repo.save("hamed", "bad", "minimal", {"thrust_derate": 2.0}, policy=Policy())
    with pytest.raises(ValueError):
        await repo.save("hamed", "bad", "minimal", {"monte_carlo_samples": 10}, policy=Policy())  # not user-adjustable
    assert await repo.get("hamed", "bad") is None


# --------------------------------------------------------------------------- DAT-024
@pytest.mark.asyncio
async def test_frontier_due_query(session: AsyncSession, tmp_path: Path) -> None:
    repo = FrontierRepo(session)
    now = datetime(2026, 10, 9, 12, 0, 0)
    await repo.upsert("tmotor", "https://example.invalid/sitemap.xml", "sitemap")  # discovered, never fetched: due
    await repo.upsert("tmotor", "https://example.invalid/p/1", "product", status="due", next_due=now - timedelta(hours=1))
    await repo.upsert("tmotor", "https://example.invalid/p/2", "product", status="due", next_due=now + timedelta(days=1))  # not yet
    await repo.upsert("tmotor", "https://example.invalid/p/3", "product", status="fetched", next_due=now - timedelta(days=1))  # fetched: not in the due query
    await repo.upsert("tmotor", "https://example.invalid/p/4", "product", status="blocked", next_due=now - timedelta(days=1))  # blocked: never
    await repo.upsert("ecalc", "https://example.invalid/e/1", "json", next_due=now)  # due exactly now
    await session.commit()
    due = [r.url for r in await repo.due(now)]
    assert due == ["https://example.invalid/sitemap.xml", "https://example.invalid/p/1", "https://example.invalid/e/1"]
    assert [r.url for r in await repo.due(now, source="ecalc")] == ["https://example.invalid/e/1"]
    assert [r.url for r in await repo.due(now, limit=1)] == ["https://example.invalid/sitemap.xml"]
    # the file version of the same rule (docs/ACQUISITION.md JSON lines) selects the same rows
    path = tmp_path / "frontier.jsonl"
    assert await repo.export_jsonl(path) == 6
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    file_due = {r["url"] for r in lines if r["status"] in ("discovered", "due") and (r["next_due"] is None or datetime.fromisoformat(r["next_due"]) <= now)}
    assert file_due == set(due)
    # transitions
    await repo.mark_fetched("https://example.invalid/p/1", content_sha="c" * 64, etag='"e1"', last_modified="Thu, 08 Oct 2026 00:00:00 GMT",
                            next_due=now + timedelta(days=30), fetched_at=now)
    await repo.mark_blocked("https://example.invalid/sitemap.xml")
    await session.commit()
    assert [r.url for r in await repo.due(now)] == ["https://example.invalid/e/1"]
    p1 = await repo.get("https://example.invalid/p/1")
    assert p1 is not None and (p1.status, p1.content_sha, p1.etag, p1.last_fetched, p1.failures) == ("fetched", "c" * 64, '"e1"', now, 0)
    assert p1.next_due == now + timedelta(days=30)
    # re-discovery keeps a fetched row's schedule
    await repo.upsert("tmotor", "https://example.invalid/p/3", "product")
    p3 = await repo.get("https://example.invalid/p/3")
    assert p3 is not None and p3.status == "fetched" and p3.next_due == now - timedelta(days=1)
    # thirty-one days on, the scheduler tick puts both overdue fetched pages (p/1, p/3) back in the queue
    later = now + timedelta(days=31)
    assert await repo.promote_due(later) == 2
    await session.commit()
    assert {r.url for r in await repo.due(later)} == {"https://example.invalid/e/1", "https://example.invalid/p/1", "https://example.invalid/p/2", "https://example.invalid/p/3"}
    assert await repo.promote_due(later) == 0
    # failures count; unknown kinds are refused
    assert (await repo.mark_failed("https://example.invalid/p/2")).failures == 1
    with pytest.raises(ValueError):
        await repo.upsert("tmotor", "https://example.invalid/v", "video")
    with pytest.raises(KeyError):
        await repo.mark_blocked("https://example.invalid/unknown")
