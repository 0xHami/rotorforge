"""Raw captures: one row per fetched page or file, keyed by sha256, with the file store under catalog_data/raw/ (DAT-019)."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from rotorforge_engine.catalog.ingest.base import RawCapture

from ..convert import to_naive_utc
from ..models import RawCaptureRow, utcnow
from ._base import Repo


class RawCaptureRepo(Repo):
    """Registers saved captures. Assumes the bytes are already on disk (`rotorforge_scrape.capture.CaptureStore.save` writes them under catalog_data/raw/<host>/ by sha256); the table records where. Captures are deduplicated by sha256: recording a known sha returns the existing row unchanged."""

    async def record(self, sha256: str, url: str, content_type: str | None, path: str, status: int | None = None,
                     headers: Mapping[str, Any] | None = None, screenshot_path: str | None = None,
                     fetched_at: datetime | date | None = None) -> RawCaptureRow:
        """Record one capture; `status` is the HTTP status, `headers` the response headers, `fetched_at` defaults to now."""
        row = await self.get(sha256)
        if row is not None:
            return row
        row = RawCaptureRow(sha256=sha256, url=url, fetched_at=to_naive_utc(fetched_at) or utcnow(), content_type=content_type,
                            path=path, status=status, headers=dict(headers) if headers is not None else None, screenshot_path=screenshot_path)
        self.session.add(row)
        await self.session.flush()
        return row

    async def record_capture(self, capture: RawCapture, status: int | None = None, headers: Mapping[str, Any] | None = None,
                             screenshot_path: str | None = None) -> RawCaptureRow:
        """Record the engine's `RawCapture` dataclass (what `CaptureStore.as_raw_capture` returns)."""
        return await self.record(capture.sha256, capture.url, capture.content_type, capture.path, status, headers, screenshot_path, capture.fetched_at)

    async def get(self, sha256: str) -> RawCaptureRow | None:
        """The capture with this sha256, or None."""
        return await self.session.get(RawCaptureRow, sha256)

    async def exists(self, sha256: str) -> bool:
        """Whether this content has been captured before (the dedupe check before a re-parse)."""
        return await self.get(sha256) is not None
