"""Margin presets: a user's saved margin profile plus overrides, reusable across builds (DAT-022, WEB-017)."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sqlalchemy import select

from rotorforge_engine.policy import Policy
from rotorforge_engine.schema import MarginProfile

from ..models import MarginPresetRow
from ._base import Repo


class MarginPresetRepo(Repo):
    """Saved `(margin_profile, margin_overrides)` pairs per owner. The profile name is checked against `MarginProfile`; overrides are checked against a `Policy` when one is given (the engine's `with_overrides` rules), otherwise stored as given and validated by the engine at build time."""

    async def save(self, owner: str | None, name: str, profile: str, overrides: Mapping[str, float | str] | None = None,
                   policy: Policy | None = None) -> MarginPresetRow:
        """Insert or update the preset `(owner, name)`. Raises ValueError for an unknown profile or, with `policy`, an invalid override."""
        profile = MarginProfile(profile).value
        clean: dict[str, float | str] = dict(overrides or {})
        if policy is not None:
            policy.with_overrides(clean)
        row = await self.get(owner, name)
        if row is None:
            row = MarginPresetRow(owner=owner, name=name, profile=profile, overrides=clean)
            self.session.add(row)
        else:
            row.profile, row.overrides = profile, clean
        await self.session.flush()
        return row

    async def get(self, owner: str | None, name: str) -> MarginPresetRow | None:
        """The preset `(owner, name)`, or None."""
        stmt = select(MarginPresetRow).where(MarginPresetRow.name == name)
        stmt = stmt.where(MarginPresetRow.owner.is_(None)) if owner is None else stmt.where(MarginPresetRow.owner == owner)
        return await self.session.scalar(stmt.order_by(MarginPresetRow.id))

    async def delete(self, owner: str | None, name: str) -> bool:
        """Remove the preset `(owner, name)`; True when one existed."""
        row = await self.get(owner, name)
        if row is None:
            return False
        await self.session.delete(row)
        await self.session.flush()
        return True

    async def list(self, owner: str | None) -> list[MarginPresetRow]:
        """An owner's presets by name (owner None = the shared presets)."""
        stmt = select(MarginPresetRow)
        stmt = stmt.where(MarginPresetRow.owner.is_(None)) if owner is None else stmt.where(MarginPresetRow.owner == owner)
        return list(await self.session.scalars(stmt.order_by(MarginPresetRow.name, MarginPresetRow.id)))

    @staticmethod
    def apply(preset: MarginPresetRow) -> dict[str, Any]:
        """RequirementSet fields for this preset: `{"margin_profile": ..., "margin_overrides": {...}}`, usable as `RequirementSet(**fields, ...)`."""
        return {"margin_profile": preset.profile, "margin_overrides": dict(preset.overrides or {})}
