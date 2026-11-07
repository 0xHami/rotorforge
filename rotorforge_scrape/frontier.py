"""The URL frontier (SCR-008): what was discovered, what is due, what was fetched, blocked or gone, as JSON lines per source
under `catalog_data/frontier/` (the `crawl_frontier` table, DAT-024, mirrors it when a database is present). `next_due` comes
from the cadence table in docs/ACQUISITION.md; a blocked URL is never due until a human clears it; a gone URL stays for the record."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

KINDS = ("sitemap", "category", "product", "pdf", "image", "json", "dat", "database", "listing", "fx")
STATUSES = ("discovered", "due", "fetched", "blocked", "gone")
CADENCE_DAYS: dict[str, float] = {"sitemap": 7, "category": 30, "product": 30, "pdf": 30, "image": 30, "json": 30, "dat": 30, "database": 90, "listing": 7, "fx": 1}
HOT_LISTING_DAYS = 1.0  # listings for parts in a saved build or profile


def _iso(t: datetime | None) -> str | None:
    return t.isoformat(timespec="seconds") if t else None


def _parse(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


@dataclass
class FrontierRecord:
    source: str
    url: str
    kind: str
    status: str = "discovered"
    last_fetched: str | None = None
    next_due: str | None = None
    etag: str | None = None
    last_modified: str | None = None
    content_sha: str | None = None
    failures: int = 0
    parent_url: str | None = None  # the product page a PDF/image/.dat was found on (SCR-018)
    note: str | None = None
    meta: dict = field(default_factory=dict)  # what discovery knew: title, product_type, handle, sku, category, mpn

    def is_due(self, now: datetime) -> bool:
        """Blocked and gone records never are; a record without `next_due` (discovered, never failed) is at once; any other waits
        for its `next_due`: the cadence after a fetch, the backoff of `mark_failed` (also before a first success, as the
        `crawl_frontier` table has it)."""
        if self.status in ("blocked", "gone"):
            return False
        if self.next_due is None:
            return True
        return datetime.fromisoformat(self.next_due) <= now


def next_due_for(kind: str, now: datetime, hot: bool = False) -> datetime:
    days = HOT_LISTING_DAYS if (kind == "listing" and hot) else CADENCE_DAYS.get(kind, 30)
    return now + timedelta(days=days)


class Frontier:
    """One source's records, loaded from and saved to `<dir>/<source>.jsonl`."""

    def __init__(self, directory: str | Path, source: str) -> None:
        self.dir = Path(directory)
        self.source = source
        self.path = self.dir / f"{source}.jsonl"
        self.records: dict[str, FrontierRecord] = {}
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                if line.strip():
                    d = json.loads(line)
                    self.records[d["url"]] = FrontierRecord(**d)

    def save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path.write_text("".join(json.dumps(asdict(r)) + "\n" for r in self.records.values()))

    def add(self, url: str, kind: str, parent_url: str | None = None, note: str | None = None, meta: dict | None = None) -> FrontierRecord:
        if kind not in KINDS:
            raise ValueError(f"unknown frontier kind {kind!r}; known: {', '.join(KINDS)}")
        rec = self.records.get(url)
        if rec is None:
            rec = FrontierRecord(self.source, url, kind, parent_url=parent_url, note=note, meta=dict(meta or {}))
            self.records[url] = rec
        else:
            rec.kind = kind  # re-discovery never resets a fetched URL's schedule
            if parent_url and not rec.parent_url:
                rec.parent_url = parent_url
            if meta:
                rec.meta = {**rec.meta, **{k: v for k, v in meta.items() if v is not None}}
        return rec

    def due(self, now: datetime | None = None, kind: str | None = None, limit: int | None = None) -> list[FrontierRecord]:
        now = now or datetime.now(UTC)
        out = [r for r in self.records.values() if (kind is None or r.kind == kind) and r.is_due(now)]
        out.sort(key=lambda r: (r.next_due or "", r.url))
        return out[:limit] if limit else out

    def mark_fetched(self, url: str, content_sha: str | None, etag: str | None = None, last_modified: str | None = None, now: datetime | None = None, hot: bool = False) -> FrontierRecord:
        now = now or datetime.now(UTC)
        rec = self.records[url]
        changed = content_sha is not None and content_sha != rec.content_sha
        rec.status, rec.last_fetched, rec.failures = "fetched", _iso(now), 0
        rec.next_due = _iso(next_due_for(rec.kind, now, hot))
        if content_sha is not None:
            rec.content_sha = content_sha
        rec.etag, rec.last_modified = etag or rec.etag, last_modified or rec.last_modified
        rec.note = "changed" if changed and rec.last_fetched else rec.note
        return rec

    def mark_unchanged(self, url: str, now: datetime | None = None, hot: bool = False) -> FrontierRecord:
        now = now or datetime.now(UTC)
        rec = self.records[url]
        rec.status, rec.last_fetched, rec.failures = "fetched", _iso(now), 0
        rec.next_due = _iso(next_due_for(rec.kind, now, hot))
        rec.note = "unchanged"
        return rec

    def mark_blocked(self, url: str, reason: str) -> FrontierRecord:
        rec = self.records[url]
        rec.status, rec.note, rec.next_due = "blocked", reason, None
        rec.failures += 1
        return rec

    def mark_gone(self, url: str, status: int) -> FrontierRecord:
        rec = self.records[url]
        rec.status, rec.note, rec.next_due = "gone", f"HTTP {status}", None
        return rec

    def mark_failed(self, url: str, reason: str, now: datetime | None = None, retry_hours: float = 24.0) -> FrontierRecord:
        now = now or datetime.now(UTC)
        rec = self.records[url]
        rec.failures += 1
        rec.note = reason
        rec.next_due = _iso(now + timedelta(hours=retry_hours * rec.failures))
        return rec

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {s: 0 for s in STATUSES}
        for r in self.records.values():
            out[r.status] = out.get(r.status, 0) + 1
        out["total"] = len(self.records)
        return out


def frontier_sources(directory: str | Path) -> list[str]:
    d = Path(directory)
    return sorted(p.stem for p in d.glob("*.jsonl")) if d.exists() else []
