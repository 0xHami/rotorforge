"""Sources: the provenance register (`sources` table)."""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select

from rotorforge_engine.schema import PublisherClass, Source

from ..convert import source_from_row, source_values
from ..models import SourceRow
from ._base import Repo, chunks


class SourceRepo(Repo):
    """Reads and writes `Source` records. Assumes source ids are stable (`src-<hash10>`), so a write with a known id updates that row."""

    async def upsert(self, source: Source) -> SourceRow:
        """Insert or update one source by id."""
        return (await self.upsert_many([source]))[0]

    async def upsert_many(self, sources: Iterable[Source]) -> list[SourceRow]:
        """Insert or update sources by id in one pass; returns the rows in input order."""
        items = list(sources)
        existing: dict[str, SourceRow] = {}
        for chunk in chunks([s.id for s in items]):
            for row in await self.session.scalars(select(SourceRow).where(SourceRow.id.in_(chunk))):
                existing[row.id] = row
        out: list[SourceRow] = []
        for s in items:
            values = source_values(s)
            row = existing.get(s.id)
            if row is None:
                row = SourceRow(**values)
                self.session.add(row)
                existing[s.id] = row
            else:
                for k, v in values.items():
                    setattr(row, k, v)
            out.append(row)
        await self.session.flush()
        return out

    async def get(self, source_id: str) -> Source | None:
        """The source with this id, or None."""
        row = await self.session.get(SourceRow, source_id)
        return source_from_row(row) if row is not None else None

    async def all(self) -> list[Source]:
        """Every source, ordered by id."""
        rows = await self.session.scalars(select(SourceRow).order_by(SourceRow.id))
        return [source_from_row(r) for r in rows]

    async def publisher_of(self) -> dict[str, PublisherClass]:
        """{source id: publisher class} for the sourced gate (`ComponentBase.is_sourced`), from every stored source."""
        rows = await self.session.execute(select(SourceRow.id, SourceRow.publisher_class))
        return {sid: PublisherClass(pc) for sid, pc in rows}

    async def known_ids(self, ids: Iterable[str]) -> set[str]:
        """The subset of `ids` that exists in the table."""
        wanted = {i for i in ids if i}
        found: set[str] = set()
        for chunk in chunks(sorted(wanted)):
            found.update((await self.session.scalars(select(SourceRow.id).where(SourceRow.id.in_(chunk)))).all())
        return found
