"""robots.txt for our user agent (SCR-003): fetched once per host, cached 24 h, `Disallow`, `Allow` and `Crawl-delay` honoured.

The matcher follows RFC 9309: the groups for our product token (else the `*` groups), combined into one when a file splits
them; the most specific matching rule wins (longest pattern, `*` wildcards and `$` anchors), and `Allow` wins a tie.
Python's `urllib.robotparser` applies rules in file order instead, so a file that opens its `*` group with `Allow: /`
(Shopify storefronts since 2026) would read as "everything allowed" there, including `/checkout`; that is why the parser
is our own. Directive names are matched after Unicode hyphens are normalised: one Shopify store spells `User‑agent` with
U+2011, which would otherwise leave its file without a group and every path allowed.

The fetch is injected (a callable returning status and text), so tests feed saved files and the real run uses the HTTP
fetcher without pacing (one small file per host per day). With a `cache_dir` the text is kept at
`<cache_dir>/<host>/robots.txt` and reused across job runs inside the TTL, so four timers do not mean four reads. A host
without a robots.txt allows everything (`none`); a host that refuses our path is `disallowed` for that URL; `Sitemap:`
lines are the first discovery seeds (docs/ACQUISITION.md).
"""
from __future__ import annotations

import contextlib
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

from rotorforge_engine.schema.provenance import RobotsState

UA_TOKEN = "Rotorforge"
_HYPHENS = dict.fromkeys(map(ord, "‐‑‒–—―−­"), "-")


def host_of(url: str) -> str:
    return urlsplit(url).netloc.lower().split(":")[0]


@dataclass
class Rule:
    allow: bool
    pattern: str
    regex: re.Pattern

    @staticmethod
    def compile(allow: bool, pattern: str) -> Rule:
        anchored = pattern.endswith("$")
        core = pattern[:-1] if anchored else pattern
        rx = "^" + ".*".join(re.escape(part) for part in core.split("*")) + ("$" if anchored else "")
        return Rule(allow, pattern, re.compile(rx))


@dataclass
class Group:
    agents: list[str]
    rules: list[Rule] = field(default_factory=list)
    crawl_delay: float | None = None


@dataclass
class Robots:
    groups: list[Group]
    sitemaps: list[str]

    @classmethod
    def parse(cls, text: str) -> Robots:
        groups: list[Group] = []
        sitemaps: list[str] = []
        current: Group | None = None
        collecting_agents = False
        for raw in text.lstrip("﻿").splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line or ":" not in line:
                continue
            key, _, value = line.partition(":")
            key, value = key.strip().lower().translate(_HYPHENS), value.strip()
            if key == "user-agent":
                if current is None or not collecting_agents:
                    current = Group([])
                    groups.append(current)
                    collecting_agents = True
                current.agents.append(value.lower())
            elif key in ("allow", "disallow"):
                collecting_agents = False
                if current is None or value == "":
                    continue  # a rule before any group is ignored (RFC 9309); 'Disallow:' empty allows everything
                current.rules.append(Rule.compile(key == "allow", unquote(value) if "%" in value else value))
            elif key == "crawl-delay":
                collecting_agents = False
                if current is not None:
                    with contextlib.suppress(ValueError):
                        current.crawl_delay = float(value)
            elif key == "sitemap":
                sitemaps.append(value)
        return cls(groups, sitemaps)

    def group_for(self, token: str = UA_TOKEN) -> Group | None:
        """The rules for `token`: every group that names it, else every `*` group, combined into one, as RFC 9309 section 2.2.1
        requires when a file splits them (NVIDIA's two hosts open with a `*` group that holds 'Allow: /' and list their disallows
        in a second; ReadyMadeRC also writes two). One matching group comes back as it is; a combined group keeps the longest
        Crawl-delay among them, so no stated delay is shortened. None when no group applies."""
        t = token.lower()
        named = [g for g in self.groups if any(a == t or a.startswith(t) or (t.startswith(a) and a not in ("*", "")) for a in g.agents)]
        matching = named or [g for g in self.groups if "*" in g.agents]
        if len(matching) < 2:
            return matching[0] if matching else None
        delays = [g.crawl_delay for g in matching if g.crawl_delay is not None]
        return Group(list(dict.fromkeys(a for g in matching for a in g.agents)), [r for g in matching for r in g.rules], max(delays) if delays else None)

    def allowed(self, url: str, token: str = UA_TOKEN) -> bool:
        g = self.group_for(token)
        if g is None:
            return True
        parts = urlsplit(url)
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        best: Rule | None = None
        for r in g.rules:
            matched = r.regex.match(path) or (path != unquote(path) and r.regex.match(unquote(path)))
            if matched and (best is None or len(r.pattern) > len(best.pattern) or (len(r.pattern) == len(best.pattern) and r.allow and not best.allow)):
                best = r
        return True if best is None else best.allow

    def crawl_delay(self, token: str = UA_TOKEN) -> float | None:
        g = self.group_for(token)
        return g.crawl_delay if g is not None else None


@dataclass
class RobotsEntry:
    host: str
    status: int
    text: str
    fetched_at: float
    robots: Robots | None
    sitemaps: list[str] = field(default_factory=list)

    @property
    def exists(self) -> bool:
        return self.robots is not None


class RobotsCache:
    """Per-host robots.txt with a time-to-live. `fetch_text(url) -> (status, text)` is how it reaches the network; `cache_dir`
    keeps the text on disk (`<cache_dir>/<host>/robots.txt`, a 404 as an empty file) so separate processes share one read a day."""

    def __init__(self, fetch_text: Callable[[str], tuple[int, str]] | None, ttl_s: float = 24 * 3600.0, clock: Callable[[], float] = time.time,
                 cache_dir: str | Path | None = None) -> None:
        self.fetch_text = fetch_text
        self.ttl_s = ttl_s
        self.clock = clock
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.entries: dict[str, RobotsEntry] = {}

    def load_text(self, host: str, text: str, status: int = 200, fetched_at: float | None = None) -> RobotsEntry:
        """Install a robots.txt body for a host (tests, saved fixtures, the disk cache, or the fetch path)."""
        robots: Robots | None = None
        sitemaps: list[str] = []
        if status == 200 and text.strip():
            robots = Robots.parse(text)
            sitemaps = list(robots.sitemaps)
        entry = RobotsEntry(host, status, text, self.clock() if fetched_at is None else fetched_at, robots, sitemaps)
        self.entries[host] = entry
        return entry

    def _cache_file(self, host: str) -> Path | None:
        return self.cache_dir / host / "robots.txt" if self.cache_dir else None

    def _from_disk(self, host: str) -> RobotsEntry | None:
        p = self._cache_file(host)
        if p is None or not p.is_file():
            return None
        age = time.time() - p.stat().st_mtime
        if age >= self.ttl_s:
            return None
        text = p.read_text()
        return self.load_text(host, text, 200 if text.strip() else 404, fetched_at=self.clock() - age)

    def _to_disk(self, host: str, status: int, text: str) -> None:
        p = self._cache_file(host)
        if p is None:
            return
        with contextlib.suppress(OSError):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text if status == 200 else "")

    def entry(self, host: str) -> RobotsEntry:
        e = self.entries.get(host)
        if e is not None and self.clock() - e.fetched_at < self.ttl_s:
            return e
        cached = self._from_disk(host)
        if cached is not None:
            return cached
        if self.fetch_text is None:
            return self.load_text(host, "", 404)  # no fetcher (offline): treat as absent, allow
        try:
            status, text = self.fetch_text(f"https://{host}/robots.txt")
        except Exception:
            status, text = 599, ""
        self._to_disk(host, status, text)
        return self.load_text(host, text if status == 200 else "", status)

    def allowed(self, url: str) -> bool:
        e = self.entry(host_of(url))
        return True if e.robots is None else e.robots.allowed(url)

    def crawl_delay(self, host: str) -> float | None:
        e = self.entry(host)
        return None if e.robots is None else e.robots.crawl_delay()

    def verdict(self, url: str) -> RobotsState:
        e = self.entry(host_of(url))
        if e.robots is None:
            return RobotsState.NONE
        return RobotsState.ALLOWED if e.robots.allowed(url) else RobotsState.DISALLOWED

    def sitemaps(self, host: str) -> list[str]:
        return list(self.entry(host).sitemaps)
