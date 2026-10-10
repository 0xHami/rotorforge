"""DAT-027: repositories for workshop_items and users, on both dialects."""
from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from rotorforge_db.repo import UserRepo, WorkshopItemRepo

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "catalog_data" / "candidates" / "contractor_v9_workshop_seed.json"


@pytest.mark.asyncio
async def test_workshop_items_seed_filter_and_upsert(session: AsyncSession):
    repo = WorkshopItemRepo(session)
    rows = await repo.seed_from_file(SEED)
    assert len(rows) == 72
    again = await repo.seed_from_file(SEED)  # idempotent by name
    assert len(again) == 72 and len(await repo.list()) == 72
    must = await repo.list(priority="Must have")
    assert must and all(r.priority == "Must have" for r in must) and len(must) < 72
    first = await repo.get(rows[0].id)
    assert first is not None and first.record["name"] == rows[0].record["name"]
    moved = await repo.upsert({**rows[0].record}, station="bench 1", rules={"per": "technician"})
    assert moved.id == rows[0].id and moved.station == "bench 1" and moved.rules == {"per": "technician"}
    assert [r.id for r in await repo.list(station="bench 1")] == [rows[0].id]
    with pytest.raises(ValueError):
        await repo.upsert({"priority": "Must have"})  # no name


@pytest.mark.asyncio
async def test_users_unique_email_and_roles(session: AsyncSession):
    repo = UserRepo(session)
    admin = await repo.add("owner@example.invalid", role="admin")
    user = await repo.add("tech@example.invalid")
    assert admin.role == "admin" and user.role == "user"
    assert (await repo.get_by_email("tech@example.invalid")).id == user.id
    assert [u.email for u in await repo.list()] == ["owner@example.invalid", "tech@example.invalid"]
    assert (await repo.set_role("tech@example.invalid", "admin")).role == "admin"
    with pytest.raises(ValueError):
        await repo.add("owner@example.invalid")
    with pytest.raises(ValueError):
        await repo.set_role("nobody@example.invalid", "admin")
