"""The raw capture store (SCR-007): every fetched body saved verbatim under `catalog_data/raw/<host>/<sha256>.<ext>` with an
`index.jsonl` per host (url, sha, time, status, content type, the caching headers, the screenshot path). The same body
fetched twice is stored once (sha256) and indexed twice, so a parser fix never needs a refetch and a refetch never
duplicates a file. `as_raw_capture` hands a capture to the engine's parsers in the dataclass they expect."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from rotorforge_engine.catalog.ingest.base import RawCapture

EXT = {"text/html": "html", "application/xhtml+xml": "html", "application/pdf": "pdf", "text/plain": "txt", "application/json": "json", "text/json": "json",
       "application/xml": "xml", "text/xml": "xml", "application/gzip": "gz", "application/x-gzip": "gz", "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp",
       "text/csv": "csv", "text/markdown": "md", "text/x-markdown": "md", "application/octet-stream": "bin"}
KEEP_HEADERS = ("etag", "last-modified", "content-type", "content-length", "cache-control", "date", "server", "x-rotorforge-blocked", "x-rotorforge-route", "x-final-url")


def ext_for(content_type: str | None, url: str) -> str:
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct in EXT:
        if ct == "application/octet-stream":
            tail = urlsplit(url).path.rsplit(".", 1)
            if len(tail) == 2 and 1 <= len(tail[1]) <= 4:
                return tail[1].lower()
        return EXT[ct]
    tail = urlsplit(url).path.rsplit(".", 1)
    if len(tail) == 2 and 1 <= len(tail[1]) <= 4:
        return tail[1].lower()
    return "bin"


@dataclass
class Capture:
    sha256: str
    path: str
    url: str
    host: str
    fetched_at: str  # ISO 8601 UTC
    status: int | None
    content_type: str | None
    headers: dict[str, str]
    screenshot_path: str | None = None
    duplicate: bool = False  # the body was already in the store
    size: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


class CaptureStore:
    def __init__(self, raw_dir: str | Path) -> None:
        self.raw_dir = Path(raw_dir)

    def host_dir(self, host: str) -> Path:
        d = self.raw_dir / host
        d.mkdir(parents=True, exist_ok=True)
        return d

    def save(self, url: str, content: bytes, content_type: str | None, status: int | None = None, headers: Mapping[str, str] | None = None,
             screenshot: bytes | None = None, fetched_at: datetime | None = None) -> Capture:
        host = urlsplit(url).netloc.lower().split(":")[0] or "unknown"
        d = self.host_dir(host)
        sha = hashlib.sha256(content).hexdigest()
        path = d / f"{sha}.{ext_for(content_type, url)}"
        duplicate = path.exists()
        if not duplicate:
            path.write_bytes(content)
        shot_path = None
        if screenshot:
            shot_path = str(d / f"{sha}.png")
            Path(shot_path).write_bytes(screenshot)
        kept = {k.lower(): v for k, v in (headers or {}).items() if k.lower() in KEEP_HEADERS}
        cap = Capture(sha, str(path), url, host, (fetched_at or datetime.now(UTC)).isoformat(timespec="seconds"), status, content_type, kept, shot_path, duplicate, len(content))
        with (d / "index.jsonl").open("a") as fh:
            fh.write(json.dumps(cap.as_dict()) + "\n")
        return cap

    def index(self, host: str) -> list[dict]:
        p = self.raw_dir / host / "index.jsonl"
        if not p.exists():
            return []
        return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]

    def find(self, sha256: str) -> Capture | None:
        if not self.raw_dir.exists():
            return None
        for host_dir in self.raw_dir.iterdir():
            idx = host_dir / "index.jsonl"
            if idx.is_file():
                for line in idx.read_text().splitlines():
                    if sha256 in line:
                        d = json.loads(line)
                        if d.get("sha256") == sha256:
                            return Capture(**d)
        return None

    def stats(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        if not self.raw_dir.exists():
            return out
        for host_dir in sorted(p for p in self.raw_dir.iterdir() if p.is_dir()):
            rows = self.index(host_dir.name)
            files = [p for p in host_dir.iterdir() if p.is_file() and p.name != "index.jsonl" and not p.name.endswith(".png")]
            out[host_dir.name] = {"fetches": len(rows), "files": len(files), "bytes": sum(p.stat().st_size for p in files),
                                  "last": max((r["fetched_at"] for r in rows), default=None)}
        return out

    @staticmethod
    def as_raw_capture(cap: Capture) -> RawCapture:
        """The engine's capture record for `ingest_capture` (date-level timestamp, as the parsers expect)."""
        return RawCapture(url=cap.url, fetched_at=datetime.fromisoformat(cap.fetched_at).date(), content_type=cap.content_type or "application/octet-stream",
                          sha256=cap.sha256, path=cap.path)
