"""Crawl frontier: the acquisition queue, replacing the JSON-lines files (DAT-024; export kept)."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from sqlalchemy import or_, select

from ..convert import to_naive_utc
from ..models import FRONTIER_KINDS, FRONTIER_STATUSES, CrawlFrontierRow, utcnow
from ._base import Repo

DUE_STATUSES: tuple[str, ...] = ("discovered", "due")


def _check(value: str, allowed: tuple[str, ...], what: str) -> str:
    if value not in allowed:
        raise ValueError(f"unknown frontier {what} '{value}'; known: {', '.join(allowed)}")
    return value


class FrontierRepo(Repo):
    """One row per URL. Assumes a URL belongs to one source, so `url` is the key for every transition.

    Times are naive UTC. A row with no `next_due` is due (a discovered URL has never been
    fetched); the cadence table in docs/ACQUISITION.md decides the `next_due` a caller passes to `mark_fetched`.
    """

    async def upsert(self, source: str, url: str, kind: str, status: str | None = None, next_due: datetime | None = None,
                     etag: str | None = None, last_modified: str | None = None) -> CrawlFrontierRow:
        """Insert a discovered URL, or update an existing one's source/kind (and status, next_due, etag, last_modified when given).

        A new row defaults to status discovered and no next_due (due now); an existing row keeps its
        status and schedule unless the call says otherwise, so re-discovery does not reset a fetched URL.
        """
        _check(kind, FRONTIER_KINDS, "kind")
        if status is not None:
            _check(status, FRONTIER_STATUSES, "status")
        row = await self.get(url)
        if row is None:
            row = CrawlFrontierRow(source=source, url=url, kind=kind, status=status or "discovered", next_due=to_naive_utc(next_due),
                                   etag=etag, last_modified=last_modified, failures=0)
            self.session.add(row)
        else:
            row.source, row.kind = source, kind
            if status is not None:
                row.status = status
            if next_due is not None:
                row.next_due = to_naive_utc(next_due)
            if etag is not None:
                row.etag = etag
            if last_modified is not None:
                row.last_modified = last_modified
        await self.session.flush()
        return row

    async def get(self, url: str) -> CrawlFrontierRow | None:
        """The row for this URL, or None."""
        return await self.session.scalar(select(CrawlFrontierRow).where(CrawlFrontierRow.url == url))

    async def _require(self, url: str) -> CrawlFrontierRow:
        row = await self.get(url)
        if row is None:
            raise KeyError(f"frontier has no row for {url}")
        return row

    async def due(self, now: datetime | None = None, source: str | None = None, limit: int | None = None) -> list[CrawlFrontierRow]:
        """Rows ready to fetch: status discovered or due, and `next_due <= now` (or no next_due), earliest first. `now` defaults to the current naive UTC time."""
        at = to_naive_utc(now) or utcnow()
        stmt = select(CrawlFrontierRow).where(
            CrawlFrontierRow.status.in_(DUE_STATUSES),
            or_(CrawlFrontierRow.next_due.is_(None), CrawlFrontierRow.next_due <= at),
        )
        if source is not None:
            stmt = stmt.where(CrawlFrontierRow.source == source)
        # explicit NULLS FIRST: SQLite sorts NULL first by default, Postgres last
        stmt = stmt.order_by(CrawlFrontierRow.next_due.asc().nulls_first(), CrawlFrontierRow.id)
        if limit is not None:
            stmt = stmt.limit(limit)
        return list(await self.session.scalars(stmt))

    async def promote_due(self, now: datetime | None = None, source: str | None = None) -> int:
        """The scheduler tick: fetched rows whose `next_due` has passed become due again; returns how many changed."""
        at = to_naive_utc(now) or utcnow()
        stmt = select(CrawlFrontierRow).where(CrawlFrontierRow.status == "fetched", CrawlFrontierRow.next_due.is_not(None), CrawlFrontierRow.next_due <= at)
        if source is not None:
            stmt = stmt.where(CrawlFrontierRow.source == source)
        rows = list(await self.session.scalars(stmt))
        for row in rows:
            row.status = "due"
        if rows:
            await self.session.flush()
        return len(rows)

    async def mark_fetched(self, url: str, content_sha: str | None, etag: str | None = None, last_modified: str | None = None,
                          next_due: datetime | None = None, fetched_at: datetime | None = None) -> CrawlFrontierRow:
        """Record a successful fetch: status fetched, last_fetched now (or `fetched_at`), validators and content hash stored, failures reset, `next_due` from the caller's cadence."""
        row = await self._require(url)
        row.status = "fetched"
        row.last_fetched = to_naive_utc(fetched_at) or utcnow()
        row.content_sha, row.etag, row.last_modified = content_sha, etag, last_modified
        row.next_due = to_naive_utc(next_due)
        row.failures = 0
        await self.session.flush()
        return row

    async def mark_blocked(self, url: str) -> CrawlFrontierRow:
        """Record that robots, terms or the access register forbid this URL: never due again until a person changes it."""
        return await self._set_status(url, "blocked")

    async def mark_gone(self, url: str) -> CrawlFrontierRow:
        """Record a 404/410: the page no longer exists."""
        return await self._set_status(url, "gone")

    async def mark_due(self, url: str, next_due: datetime | None = None) -> CrawlFrontierRow:
        """Put a fetched URL back in the queue (status due), optionally at a given time."""
        row = await self._set_status(url, "due")
        row.next_due = to_naive_utc(next_due)
        await self.session.flush()
        return row

    async def mark_failed(self, url: str, next_due: datetime | None = None) -> CrawlFrontierRow:
        """Count a transient failure (status unchanged) and optionally reschedule."""
        row = await self._require(url)
        row.failures = (row.failures or 0) + 1
        if next_due is not None:
            row.next_due = to_naive_utc(next_due)
        await self.session.flush()
        return row

    async def _set_status(self, url: str, status: str) -> CrawlFrontierRow:
        row = await self._require(url)
        row.status = _check(status, FRONTIER_STATUSES, "status")
        await self.session.flush()
        return row

    async def for_source(self, source: str) -> list[CrawlFrontierRow]:
        """Every row of one source, in id order."""
        return list(await self.session.scalars(select(CrawlFrontierRow).where(CrawlFrontierRow.source == source).order_by(CrawlFrontierRow.id)))

    async def export_jsonl(self, path: str | Path, source: str | None = None) -> int:
        """Write the frontier (or one source's part) as JSON lines in the pre-DAT-024 file format; returns the row count."""
        stmt = select(CrawlFrontierRow).order_by(CrawlFrontierRow.source, CrawlFrontierRow.id)
        if source is not None:
            stmt = stmt.where(CrawlFrontierRow.source == source)
        rows = list(await self.session.scalars(stmt))
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("w") as fh:
            for r in rows:
                fh.write(json.dumps({
                    "source": r.source, "url": r.url, "kind": r.kind, "status": r.status,
                    "last_fetched": r.last_fetched.isoformat() if r.last_fetched else None,
                    "next_due": r.next_due.isoformat() if r.next_due else None,
                    "etag": r.etag, "last_modified": r.last_modified, "content_sha": r.content_sha, "failures": r.failures,
                }) + "\n")
        return len(rows)
