"""Workshop items (11_WORKSHOP) and users (DAT-027).

Workshop items are component-like tool records with a station, a priority and the rules that
require them; the contractor's 72-item list seeds them (seed data only, unsourced). Users are a
placeholder for the later access layer: an email, a role, nothing else.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from sqlalchemy import select

from ..models import UserRow, WorkshopItemRow
from ._base import Repo


class WorkshopItemRepo(Repo):
    """Tool records for the workshop picker. A record is identified by its `name`; upserts are by name."""

    async def get(self, item_id: int) -> WorkshopItemRow | None:
        return await self.session.get(WorkshopItemRow, item_id)

    async def get_by_name(self, name: str) -> WorkshopItemRow | None:
        rows = await self.session.scalars(select(WorkshopItemRow).order_by(WorkshopItemRow.id))
        for row in rows:
            if row.record.get("name") == name:
                return row
        return None

    async def upsert(self, record: Mapping[str, Any], station: str | None = None, priority: str | None = None,
                     rules: Mapping[str, Any] | None = None) -> WorkshopItemRow:
        """Insert or update the item whose record `name` matches. `priority` defaults to the record's own priority field."""
        if "name" not in record:
            raise ValueError("a workshop item record needs a 'name'")
        row = await self.get_by_name(str(record["name"]))
        prio = priority if priority is not None else record.get("priority")
        if row is None:
            row = WorkshopItemRow(record=dict(record), station=station, priority=prio, rules=dict(rules) if rules else None)
            self.session.add(row)
        else:
            row.record = dict(record)
            row.station = station if station is not None else row.station
            row.priority = prio
            row.rules = dict(rules) if rules else row.rules
        await self.session.flush()
        return row

    async def list(self, station: str | None = None, priority: str | None = None) -> list[WorkshopItemRow]:
        """Items in id order, optionally filtered by station and/or priority (exact match)."""
        stmt = select(WorkshopItemRow)
        if station is not None:
            stmt = stmt.where(WorkshopItemRow.station == station)
        if priority is not None:
            stmt = stmt.where(WorkshopItemRow.priority == priority)
        return list(await self.session.scalars(stmt.order_by(WorkshopItemRow.id)))

    async def seed_from_file(self, path: str | Path) -> list[WorkshopItemRow]:
        """Upsert every item of a JSON list file such as catalog_data/candidates/contractor_v9_workshop_seed.json.

        Assumes each entry has at least a `name`; `priority` is taken from the entry when present. Re-running is
        idempotent (matched by name). The records stay what they are: unsourced seed data, never catalogue specs.
        """
        data = json.loads(Path(path).read_text())
        if not isinstance(data, list):
            raise ValueError(f"{path}: expected a JSON list of workshop items")
        return [await self.upsert(item) for item in data if isinstance(item, dict)]


class UserRepo(Repo):
    """Users by unique email with a role. The engine is private use now; this is the hook for the access layer later."""

    async def add(self, email: str, role: str = "user") -> UserRow:
        """Insert a user; a duplicate email raises ValueError before the database does."""
        if await self.get_by_email(email) is not None:
            raise ValueError(f"a user with email {email!r} already exists")
        row = UserRow(email=email, role=role)
        self.session.add(row)
        await self.session.flush()
        return row

    async def get_by_email(self, email: str) -> UserRow | None:
        return await self.session.scalar(select(UserRow).where(UserRow.email == email))

    async def list(self) -> list[UserRow]:
        return list(await self.session.scalars(select(UserRow).order_by(UserRow.id)))

    async def set_role(self, email: str, role: str) -> UserRow:
        """Change a user's role; unknown email raises ValueError."""
        row = await self.get_by_email(email)
        if row is None:
            raise ValueError(f"no user with email {email!r}")
        row.role = role
        await self.session.flush()
        return row
