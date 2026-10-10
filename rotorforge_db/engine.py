"""Async engine and session factory (DAT-010).

Assumes the URL names an async driver: `sqlite+aiosqlite:///...` (laptop profile) or
`postgresql+asyncpg://...` (Docker Compose `db`). `DATABASE_URL` in the environment is the
default; the fallback is a SQLite file `rotorforge.db` in the working directory. On SQLite
every pooled connection switches `PRAGMA foreign_keys=ON` so foreign keys behave as they do
on Postgres.
"""
from __future__ import annotations

import os
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

DEFAULT_URL = "sqlite+aiosqlite:///./rotorforge.db"
ENV_VAR = "DATABASE_URL"


def database_url(url: str | None = None) -> str:
    """The URL to use: the argument, else `DATABASE_URL`, else `DEFAULT_URL`. Assumes an async driver is named."""
    return url or os.environ.get(ENV_VAR) or DEFAULT_URL


def make_engine(url: str | None = None, **engine_kwargs: Any) -> AsyncEngine:
    """Create the async engine for `database_url(url)`; extra keyword arguments go to `create_async_engine`.

    Assumes the driver is installed (aiosqlite or asyncpg). Nothing connects until first use.
    """
    engine = create_async_engine(database_url(url), **engine_kwargs)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine.sync_engine, "connect")
        def _enable_foreign_keys(dbapi_connection: Any, _record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """An `async_sessionmaker` bound to `engine`.

    Sessions do not expire attributes on commit (`expire_on_commit=False`) so rows read before a
    commit stay usable afterwards without implicit IO, which an async session cannot perform.
    """
    return async_sessionmaker(engine, expire_on_commit=False)
