"""DAT-026: the command line drives the real migration and seeds on both dialects.

The CLI runs Alembic through its own engine (`alembic/env.py` uses `asyncio.run`), so these tests are
synchronous and call `rotorforge_db.cli.main` in-process. SQLite uses a temp file; Postgres gets a
throwaway database created and dropped around the test (the schema trick of conftest cannot reach the
CLI, which opens its own connections).
"""
from __future__ import annotations

import asyncio
import os
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from rotorforge_db.cli import build_parser, main

PG_URL = os.environ.get("ROTORFORGE_TEST_PG_URL")


async def _pg_exec(url: str, sql: str) -> None:
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            await conn.execute(text(sql))
    finally:
        await engine.dispose()


@pytest.fixture
def cli_url(dialect: str, tmp_path):
    """A database URL for the CLI: a temp SQLite file, or a fresh Postgres database dropped afterwards."""
    if dialect == "sqlite":
        yield f"sqlite+aiosqlite:///{tmp_path / 'cli.db'}"
        return
    assert PG_URL is not None
    name = f"rf_cli_{uuid.uuid4().hex[:10]}"
    asyncio.run(_pg_exec(PG_URL, f'CREATE DATABASE "{name}"'))
    try:
        yield make_url(PG_URL).set(database=name).render_as_string(hide_password=False)
    finally:
        asyncio.run(_pg_exec(PG_URL, f'DROP DATABASE "{name}"'))


def test_cli_help_lists_the_four_commands():
    helptext = build_parser().format_help()
    assert all(cmd in helptext for cmd in ("upgrade", "downgrade", "seed", "current"))


def test_cli_upgrade_seed_current_downgrade(cli_url: str, capsys):
    assert main(["current", "--url", cli_url]) == 0
    assert "not migrated" in capsys.readouterr().out
    assert main(["upgrade", "--url", cli_url]) == 0
    assert "upgraded to head" in capsys.readouterr().out
    assert main(["current", "--url", cli_url]) == 0
    assert "0001" in capsys.readouterr().out
    assert main(["seed", "--url", cli_url]) == 0
    assert "seeded 27 profiles, 1 policy version(s)" in capsys.readouterr().out  # the six reference aircraft and the 21 foundational types
    assert main(["seed", "--url", cli_url]) == 0  # idempotent: the same profiles, no new policy version
    assert "seeded 27 profiles, 0 policy version(s)" in capsys.readouterr().out
    assert main(["downgrade", "--url", cli_url]) == 0
    assert "downgraded to base" in capsys.readouterr().out
    assert main(["current", "--url", cli_url]) == 0
    assert "not migrated" in capsys.readouterr().out
    if "postgres" in cli_url:  # the password never reaches the output
        assert "rotorforge@" not in capsys.readouterr().out
