"""Builds: every engine run with its run id, policy and catalogue hash (DAT-015)."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sqlalchemy import select

from rotorforge_engine.schema import Build, Refusal, RequirementSet

from ..convert import json_ready
from ..models import BuildRow
from ._base import Repo


class BuildRepo(Repo):
    """Persists engine runs. Assumes `run_id` is the engine's reproducible id (ENG-121): the same inputs on the same catalogue and policy give the same id, so saving an existing run_id updates that row instead of failing."""

    async def save(self, run_id: str, requirement: Mapping[str, Any] | RequirementSet, result: Mapping[str, Any] | Build | Refusal,
                   policy_id: int | None = None, catalogue_hash: str | None = None, owner: str | None = None) -> BuildRow:
        """Store (or refresh) one run. `requirement` and `result` may be Pydantic models or already-dumped dicts; `policy_id` is a `policies.id` or None."""
        req = json_ready(requirement)
        res = json_ready(result)
        row = await self.get(run_id)
        if row is None:
            row = BuildRow(run_id=run_id, requirement=req, result=res, policy_id=policy_id, catalogue_hash=catalogue_hash, owner=owner)
            self.session.add(row)
        else:
            row.requirement, row.result, row.policy_id, row.catalogue_hash, row.owner = req, res, policy_id, catalogue_hash, owner
        await self.session.flush()
        return row

    async def get(self, run_id: str) -> BuildRow | None:
        """The run with this id, or None."""
        return await self.session.scalar(select(BuildRow).where(BuildRow.run_id == run_id))

    async def list(self, owner: str | None = None, limit: int = 50) -> list[BuildRow]:
        """Recent runs, newest first, optionally for one owner."""
        stmt = select(BuildRow)
        if owner is not None:
            stmt = stmt.where(BuildRow.owner == owner)
        return list(await self.session.scalars(stmt.order_by(BuildRow.created_at.desc(), BuildRow.id.desc()).limit(limit)))

    @staticmethod
    def result_model(row: BuildRow) -> Build | Refusal:
        """The stored result as the engine's `Build` or `Refusal` (decided by its `ok` flag)."""
        return Build.model_validate(row.result) if row.result.get("ok") else Refusal.model_validate(row.result)

    @staticmethod
    def requirement_model(row: BuildRow) -> RequirementSet:
        """The stored requirement as the engine's `RequirementSet`."""
        return RequirementSet.model_validate(row.requirement)
