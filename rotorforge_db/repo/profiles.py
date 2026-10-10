"""Profiles: named RequirementSets for Mode 1, seeded from catalog_data/profiles/*.json (DAT-016)."""
from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from sqlalchemy import select

from rotorforge_engine.schema import RequirementSet

from ..models import ProfileRow
from ._base import Repo


class ProfileRepo(Repo):
    """Saved requirement sets. A profile stores what the user asked (the set fields only), not the derived fields, so the engine re-derives them with its current rules."""

    async def save(self, name: str, requirement: Mapping[str, Any] | RequirementSet, owner: str | None = None) -> ProfileRow:
        """Insert or update the profile `(owner, name)`. The requirement is validated as a `RequirementSet` first; invalid input raises."""
        req = requirement.model_dump(mode="json", exclude_unset=True) if isinstance(requirement, RequirementSet) else dict(requirement)
        RequirementSet.model_validate(req)
        row = await self.get(name, owner)
        if row is None:
            row = ProfileRow(name=name, requirement=req, owner=owner)
            self.session.add(row)
        else:
            row.requirement = req
        await self.session.flush()
        return row

    async def get(self, name: str, owner: str | None = None) -> ProfileRow | None:
        """The profile `(owner, name)`, or None. `owner=None` addresses the shared (seeded) profiles."""
        stmt = select(ProfileRow).where(ProfileRow.name == name)
        stmt = stmt.where(ProfileRow.owner.is_(None)) if owner is None else stmt.where(ProfileRow.owner == owner)
        return await self.session.scalar(stmt.order_by(ProfileRow.id))

    async def list(self, owner: str | None = None, include_shared: bool = True) -> list[ProfileRow]:
        """Profiles in id order: the shared ones (owner NULL) when `include_shared`, plus `owner`'s own when given."""
        stmt = select(ProfileRow)
        if owner is None:
            if include_shared:
                stmt = stmt.where(ProfileRow.owner.is_(None))
        elif include_shared:
            stmt = stmt.where((ProfileRow.owner == owner) | ProfileRow.owner.is_(None))
        else:
            stmt = stmt.where(ProfileRow.owner == owner)
        return list(await self.session.scalars(stmt.order_by(ProfileRow.id)))

    async def seed_from_dir(self, path: str | Path, owner: str | None = None) -> list[ProfileRow]:
        """Upsert every `*.json` file in `path` as a shared profile.

        Each file is `{"name": ..., "requirement": {...}}`, the requirement being RequirementSet
        fields as the user would type them. Files are taken in name order; a file that does not
        validate raises, so a bad profile never half-seeds. Re-running is idempotent.
        """
        rows: list[ProfileRow] = []
        for f in sorted(Path(path).glob("*.json")):
            data = json.loads(f.read_text())
            if not isinstance(data, dict) or "name" not in data or "requirement" not in data:
                raise ValueError(f"{f}: a profile file needs 'name' and 'requirement'")
            rows.append(await self.save(str(data["name"]), data["requirement"], owner))
        return rows

    @staticmethod
    def requirement(row: ProfileRow) -> RequirementSet:
        """The stored requirement as the engine's `RequirementSet` (derived fields recomputed now)."""
        return RequirementSet.model_validate(row.requirement)
