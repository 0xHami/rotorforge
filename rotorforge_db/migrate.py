"""Run Alembic programmatically against the package's own `alembic.ini` (DAT-011).

The async functions share the caller's engine: the migration runs on one of its connections,
inside `engine.begin()`, through `AsyncConnection.run_sync`, which is how the tests exercise the
real migration on both dialects and how the API can migrate at start-up. The `*_url` functions
are for the command line: they let `alembic/env.py` open its own engine with `asyncio.run`, so
they must not be called while an event loop is running.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

PACKAGE_DIR = Path(__file__).resolve().parent
INI_PATH = PACKAGE_DIR / "alembic.ini"
SCRIPT_LOCATION = PACKAGE_DIR / "alembic"


def alembic_config(url: str | None = None) -> Config:
    """The Alembic `Config` for this package, with `script_location` pinned to the package directory and `sqlalchemy.url` set to `url` when given (percent signs escaped for configparser)."""
    cfg = Config(str(INI_PATH))
    cfg.set_main_option("script_location", str(SCRIPT_LOCATION))
    if url is not None:
        cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


def _with_connection(connection: Connection, cfg: Config, fn: Callable[[Config, str], None], revision: str) -> None:
    cfg.attributes["connection"] = connection
    fn(cfg, revision)


async def upgrade(engine: AsyncEngine, revision: str = "head") -> None:
    """Migrate the database behind `engine` up to `revision` on one of its connections, in one transaction."""
    cfg = alembic_config(engine.url.render_as_string(hide_password=False))
    async with engine.begin() as conn:
        await conn.run_sync(_with_connection, cfg, command.upgrade, revision)


async def downgrade(engine: AsyncEngine, revision: str = "base") -> None:
    """Migrate the database behind `engine` down to `revision` (default: drop every table but `alembic_version`)."""
    cfg = alembic_config(engine.url.render_as_string(hide_password=False))
    async with engine.begin() as conn:
        await conn.run_sync(_with_connection, cfg, command.downgrade, revision)


async def current_revision(engine: AsyncEngine) -> str | None:
    """The revision the database is at, or None when it has never been migrated."""
    async with engine.connect() as conn:
        return await conn.run_sync(lambda c: MigrationContext.configure(c).get_current_revision())


def upgrade_url(url: str, revision: str = "head") -> None:
    """Command-line path: migrate the database at `url` up to `revision`; `env.py` opens its own async engine. Not for use inside a running event loop."""
    command.upgrade(alembic_config(url), revision)


def downgrade_url(url: str, revision: str = "base") -> None:
    """Command-line path: migrate the database at `url` down to `revision`. Not for use inside a running event loop."""
    command.downgrade(alembic_config(url), revision)
