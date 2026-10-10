"""Policies: the policy table history, every saved version kept (DAT-017, pairs with ENG-002)."""
from __future__ import annotations

from sqlalchemy import select

from rotorforge_engine.policy import Policy

from ..models import PolicyRow
from ._base import Repo

DEFAULT_POLICY_NAME = "default"


class PolicyRepo(Repo):
    """Versioned policy tables. Assumes the caller bumps `Policy.version` (`Policy.bump`) before saving a changed table; every save is a new row, nothing is overwritten."""

    async def save(self, policy: Policy, created_by: str | None = None, name: str = DEFAULT_POLICY_NAME) -> PolicyRow:
        """Append one version: name, `policy.version`, the full `model_dump` as values, who saved it."""
        row = PolicyRow(name=name, version=policy.version, values=policy.model_dump(mode="json"), created_by=created_by)
        self.session.add(row)
        await self.session.flush()
        return row

    async def history(self, name: str = DEFAULT_POLICY_NAME) -> list[PolicyRow]:
        """Every saved version of `name`, oldest first (version, then insertion order)."""
        stmt = select(PolicyRow).where(PolicyRow.name == name).order_by(PolicyRow.version, PolicyRow.id)
        return list(await self.session.scalars(stmt))

    async def latest(self, name: str = DEFAULT_POLICY_NAME) -> PolicyRow | None:
        """The highest version of `name` (the most recently saved row on a tie), or None."""
        stmt = select(PolicyRow).where(PolicyRow.name == name).order_by(PolicyRow.version.desc(), PolicyRow.id.desc()).limit(1)
        return await self.session.scalar(stmt)

    async def get(self, policy_id: int) -> PolicyRow | None:
        """One saved version by row id (what `builds.policy_id` points at), or None."""
        return await self.session.get(PolicyRow, policy_id)

    @staticmethod
    def load(row: PolicyRow) -> Policy:
        """The stored values as the engine's `Policy`."""
        return Policy.model_validate(row.values)
