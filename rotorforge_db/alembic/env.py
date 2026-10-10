"""Alembic environment for rotorforge_db.

Two ways in:
- Command line (`python -m rotorforge_db upgrade`): no connection is supplied, so an async engine
  is built from `sqlalchemy.url` and the migrations run through `AsyncConnection.run_sync`.
- Programmatic (`rotorforge_db.migrate.upgrade(engine)`, the tests, the API at start-up): the
  caller puts an open sync `Connection` in `config.attributes["connection"]` from inside
  `run_sync`; Alembic then runs on that connection and inside the caller's transaction.
"""
from __future__ import annotations

import asyncio
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root, so rotorforge_db imports without being installed

from rotorforge_db.models import Base  # noqa: E402

config = context.config
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Emit SQL to stdout without a database connection (`alembic upgrade head --sql`)."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True, dialect_opts={"paramstyle": "named"},
                      render_as_batch=url is not None and url.startswith("sqlite"))
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Run the migrations on an open sync connection (Alembic skips its own transaction when the connection already has one)."""
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True,
                      render_as_batch=connection.dialect.name == "sqlite")
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Build the async engine from the ini/CLI URL and run the migrations through `run_sync`."""
    connectable = async_engine_from_config(config.get_section(config.config_ini_section, {}), prefix="sqlalchemy.", poolclass=pool.NullPool)
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    """Use the connection handed in by the caller when there is one, else open our own."""
    connection = config.attributes.get("connection")
    if connection is None:
        if config.config_file_name is not None:
            fileConfig(config.config_file_name, disable_existing_loggers=False)
        asyncio.run(run_async_migrations())
    else:
        do_run_migrations(connection)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
