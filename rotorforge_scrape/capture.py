"""The raw capture store (SCR-007): every fetched body saved verbatim under `catalog_data/raw/<host>/<sha256>.<ext>` with an
`index.jsonl` per host (url, sha, time, status, content type, the caching headers, the screenshot path). The same body
fetched twice is stored once (sha256) and indexed twice, so a parser fix never needs a refetch and a refetch never
duplicates a file. `as_raw_capture` hands a capture to the engine's parsers in the dataclass they expect; `attribute_redirect`
makes a record parsed from a redirected capture name the URL that served it."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, make_source

from .robots import STATUS_FILE

NOT_CAPTURES = ("index.jsonl", "robots.txt", STATUS_FILE)  # the files of a host's directory that are no capture: a capture is <sha256>.<ext>
EXT = {"text/html": "html", "application/xhtml+xml": "html", "application/pdf": "pdf", "text/plain": "txt", "application/json": "json", "text/json": "json",
       "application/xml": "xml", "text/xml": "xml", "application/gzip": "gz", "application/x-gzip": "gz", "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp",
       "text/csv": "csv", "text/markdown": "md", "text/x-markdown": "md", "application/octet-stream": "bin"}
KEEP_HEADERS = ("etag", "last-modified", "content-type", "content-length", "cache-control", "date", "server", "x-rotorforge-blocked", "x-rotorforge-route", "x-final-url",
                "x-redirect-chain")
# the headers Rotorforge writes onto a capture itself: where a redirected request ended and its chain, a block's reason, the route;
# a server's response never supplies them (`http.HttpFetcher.fetch` drops any it sends), so a capture's are always Rotorforge's own
OWN_HEADERS = ("x-final-url", "x-redirect-chain", "x-rotorforge-blocked", "x-rotorforge-route")


def capture_host(url: str) -> str:
    """The directory a URL's captures are filed in: its host name in lower case, never the user info or the port ('unknown' for
    a URL without one)."""
    return urlsplit(url).hostname or "unknown"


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
    route: str | None = None  # how the request went out: "http" (HttpFetcher) or "browser" (the browser session); None on index lines older than SCR-054
    user_agent: str | None = None  # the User-Agent the request carried: Rotorforge's own on HTTP, the browser's on the browser route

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
             screenshot: bytes | None = None, fetched_at: datetime | None = None, route: str | None = None, user_agent: str | None = None) -> Capture:
        """The body under its sha256, with an index line naming the URL asked, the time, the status, the kept headers, the route
        the request went out on and the user agent it carried (SCR-054), so a saved page shows how it was read."""
        host = capture_host(url)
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
        cap = Capture(sha, str(path), url, host, (fetched_at or datetime.now(UTC)).isoformat(timespec="seconds"), status, content_type, kept, shot_path, duplicate, len(content),
                      route, user_agent)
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
            # the captures: not the index, a screenshot or the robots cache that shares the directory (`robots.RobotsCache`)
            files = [p for p in host_dir.iterdir() if p.is_file() and p.name not in NOT_CAPTURES and not p.name.endswith(".png")]
            out[host_dir.name] = {"fetches": len(rows), "files": len(files), "bytes": sum(p.stat().st_size for p in files),
                                  "last": max((r["fetched_at"] for r in rows), default=None)}
        return out

    @staticmethod
    def as_raw_capture(cap: Capture) -> RawCapture:
        """The engine's capture record for `ingest_capture` (date-level timestamp, as the parsers expect), under the URL asked:
        the adapters key their own rules on the URL they filed. `attribute_redirect` points the parsed record's source at the
        URL that served the body."""
        return RawCapture(url=cap.url, fetched_at=datetime.fromisoformat(cap.fetched_at).date(), content_type=cap.content_type or "application/octet-stream",
                          sha256=cap.sha256, path=cap.path)


def served_from(cap: Capture) -> str:
    """The URL whose response is the capture's body: where a redirected request ended (`x-final-url`), else the URL asked."""
    return cap.headers.get("x-final-url") or cap.url


def redirect_note(asked: str, final: str) -> str:
    """The note a record parsed from a redirected capture carries (`attribute_redirect`): the URL asked and the URL that served
    the body. The provenance check reads it back to know which capture served a record's source (`verify.CaptureFinder`)."""
    return f"Requested as {asked}; the request ended at {final}, which served this content"


def attribute_redirect(rec: CandidateRecord, cap: Capture) -> None:
    """A record parsed from a capture whose request ended elsewhere (SCR-049) names the URL that served the body as its source,
    the id derived from that URL as `make_source` derives every source id, and notes the URL asked. A source the parser built
    for another URL is left as it is; a capture the URL asked served changes nothing."""
    final = served_from(cap)
    if final == cap.url:
        return
    src = rec.source
    if src is not None and src.url == cap.url:
        moved = make_source(final, src.publisher, src.publisher_class, src.licence, title=src.title, retrieved_at=src.retrieved_at)
        rec.source = src.model_copy(update={"id": moved.id, "url": moved.url})
    rec.notes.append(redirect_note(cap.url, final))
