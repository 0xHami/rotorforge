"""tests_db fixtures: a freshly migrated database per test, on SQLite always and on Postgres when ROTORFORGE_TEST_PG_URL is set.

Every parametrisation runs the real Alembic migration (`alembic upgrade head`) through the async
engine, so the migration itself is exercised on both dialects. Postgres isolation: each test gets
its own schema (`rf_test_<hex>`) selected through asyncpg's `search_path`, dropped afterwards.
The synthetic catalogue is imported exactly as tests/conftest.py imports it.
"""
from __future__ import annotations

import os
import sys
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))

from synthetic_catalogue import synthetic_catalogue  # noqa: E402

from rotorforge_engine.catalog.store import Catalogue  # noqa: E402

from rotorforge_db.engine import make_engine, session_factory  # noqa: E402
from rotorforge_db.migrate import upgrade  # noqa: E402

PG_URL = os.environ.get("ROTORFORGE_TEST_PG_URL")
PG_SKIP = pytest.mark.skip(reason="ROTORFORGE_TEST_PG_URL is not set; export a postgresql+asyncpg:// URL to run the Postgres leg")

DIALECTS = [
    pytest.param("sqlite", id="sqlite"),
    pytest.param("postgres", id="postgres", marks=[] if PG_URL else [PG_SKIP]),
]


@pytest.fixture(params=DIALECTS)
def dialect(request: pytest.FixtureRequest) -> str:
    """'sqlite' or 'postgres'; the Postgres leg is skipped (with the reason) when no URL is configured."""
    return request.param


@pytest.fixture(scope="session")
def cat() -> Catalogue:
    """The synthetic fixture catalogue (never mutated by the tests)."""
    return synthetic_catalogue()


@pytest_asyncio.fixture
async def db(dialect: str, tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    """An engine on a fresh database migrated to head; disposed (and, on Postgres, its schema dropped) afterwards."""
    if dialect == "sqlite":
        engine = make_engine(f"sqlite+aiosqlite:///{tmp_path / 'rotorforge_test.db'}")
        try:
            await upgrade(engine, "head")
            yield engine
        finally:
            await engine.dispose()
        return

    assert PG_URL is not None
    schema = f"rf_test_{uuid.uuid4().hex[:12]}"
    admin = create_async_engine(PG_URL)
    try:
        async with admin.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    finally:
        await admin.dispose()
    engine = make_engine(PG_URL, connect_args={"server_settings": {"search_path": schema}})
    try:
        await upgrade(engine, "head")
        yield engine
    finally:
        await engine.dispose()
        admin = create_async_engine(PG_URL)
        try:
            async with admin.begin() as conn:
                await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        finally:
            await admin.dispose()


@pytest_asyncio.fixture
async def session(db: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """An AsyncSession on the migrated database."""
    async with session_factory(db)() as s:
        yield s
