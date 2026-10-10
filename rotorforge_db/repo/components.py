"""Components: spec records, their query index and their thrust tables (DAT-013)."""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import delete, select

from rotorforge_engine.schema import ComponentBase

from ..convert import (
    component_from_row,
    component_values,
    index_values,
    thrust_table_values,
)
from ..models import (
    COMPONENT_STATUSES,
    ComponentIndexRow,
    ComponentRow,
    ThrustTableRow,
    utcnow,
)
from ._base import Repo, chunks
from .sources import SourceRepo


def check_status(status: str) -> str:
    """Return `status` if it is one of `COMPONENT_STATUSES`, else raise ValueError."""
    if status not in COMPONENT_STATUSES:
        raise ValueError(f"unknown component status '{status}'; known: {', '.join(COMPONENT_STATUSES)}")
    return status


class ComponentRepo(Repo):
    """Writes a component together with its `component_index` row and its `thrust_tables` rows, trigger-free, on every write.

    Assumes the caller has decided the status (the sourced gate is `ComponentBase.is_sourced` /
    `Catalogue.is_sourced`; this layer stores the verdict, it does not make it). Sources named by
    thrust-table provenance should already be in `sources`; a table whose source is unknown is
    stored with `source_id = NULL` so the foreign key holds while the spec JSON keeps the id.
    """

    async def upsert(self, component: ComponentBase, status: str = "candidate") -> ComponentRow:
        """Insert or update one component (by id) with its index and thrust tables."""
        return (await self.upsert_many([(component, status)]))[0]

    async def upsert_many(self, items: Iterable[tuple[ComponentBase, str]]) -> list[ComponentRow]:
        """Insert or update many `(component, status)` pairs in a few round trips; returns the rows in input order."""
        pairs = list(items)
        for _, status in pairs:
            check_status(status)
        ids = [c.id for c, _ in pairs]
        existing: dict[str, ComponentRow] = {}
        existing_idx: dict[str, ComponentIndexRow] = {}
        for chunk in chunks(ids):
            for row in await self.session.scalars(select(ComponentRow).where(ComponentRow.id.in_(chunk))):
                existing[row.id] = row
            for idx in await self.session.scalars(select(ComponentIndexRow).where(ComponentIndexRow.component_id.in_(chunk))):
                existing_idx[idx.component_id] = idx
        tables = {c.id: thrust_table_values(c) for c, _ in pairs}
        known_sources = await SourceRepo(self.session).known_ids(t["source_id"] for ts in tables.values() for t in ts)

        now = utcnow()
        out: list[ComponentRow] = []
        for c, status in pairs:
            values = component_values(c, status)
            row = existing.get(c.id)
            if row is None:
                row = ComponentRow(**values, created_at=now, updated_at=now)
                self.session.add(row)
                existing[c.id] = row
            else:
                for k, v in values.items():
                    setattr(row, k, v)
                row.updated_at = now
            out.append(row)
        await self.session.flush()  # components exist before the rows that reference them

        for c, _ in pairs:
            iv = index_values(c)
            idx = existing_idx.get(c.id)
            if idx is None:
                idx = ComponentIndexRow(component_id=c.id, **iv)
                self.session.add(idx)
                existing_idx[c.id] = idx
            else:
                for k, v in iv.items():
                    setattr(idx, k, v)
        for chunk in chunks(ids):
            await self.session.execute(delete(ThrustTableRow).where(ThrustTableRow.component_id.in_(chunk)))
        for c, _ in pairs:
            for t in tables[c.id]:
                if t["source_id"] not in known_sources:
                    t = {**t, "source_id": None}
                self.session.add(ThrustTableRow(component_id=c.id, **t))
        await self.session.flush()
        return out

    async def row(self, component_id: str) -> ComponentRow | None:
        """The stored row, or None."""
        return await self.session.get(ComponentRow, component_id)

    async def get(self, component_id: str) -> ComponentBase | None:
        """The typed component rebuilt from its spec, or None."""
        row = await self.row(component_id)
        return component_from_row(row) if row is not None else None

    async def rows(self, statuses: Iterable[str] | None = None, category: str | None = None) -> list[ComponentRow]:
        """Rows filtered by status (None = every status) and category, ordered by id."""
        stmt = select(ComponentRow)
        if statuses is not None:
            stmt = stmt.where(ComponentRow.status.in_([check_status(s) for s in statuses]))
        if category is not None:
            stmt = stmt.where(ComponentRow.category == category)
        return list(await self.session.scalars(stmt.order_by(ComponentRow.id)))

    async def list(self, statuses: Iterable[str] | None = None, category: str | None = None) -> list[ComponentBase]:
        """Typed components filtered by status (None = every status) and category, ordered by id."""
        return [component_from_row(r) for r in await self.rows(statuses, category)]

    async def ids(self, statuses: Iterable[str] | None = None) -> list[str]:
        """Component ids filtered by status, ordered."""
        stmt = select(ComponentRow.id)
        if statuses is not None:
            stmt = stmt.where(ComponentRow.status.in_([check_status(s) for s in statuses]))
        return list(await self.session.scalars(stmt.order_by(ComponentRow.id)))

    async def set_status(self, component_id: str, status: str) -> ComponentRow | None:
        """Change a component's status (candidate / sourced / held / retired); returns the row or None when absent."""
        check_status(status)
        row = await self.row(component_id)
        if row is not None:
            row.status = status
            row.updated_at = utcnow()
            await self.session.flush()
        return row

    async def index(self, component_id: str) -> ComponentIndexRow | None:
        """The `component_index` row, or None."""
        return await self.session.get(ComponentIndexRow, component_id)

    async def thrust_tables(self, component_id: str) -> list[ThrustTableRow]:
        """The `thrust_tables` rows of a component, in insertion order."""
        stmt = select(ThrustTableRow).where(ThrustTableRow.component_id == component_id).order_by(ThrustTableRow.id)
        return list(await self.session.scalars(stmt))
