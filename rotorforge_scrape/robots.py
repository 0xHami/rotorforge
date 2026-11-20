"""robots.txt for our user agent (SCR-003): fetched once per host, cached 24 h, `Disallow`, `Allow` and `Crawl-delay` honoured.

The matcher follows RFC 9309: the groups for our product token (else the `*` groups), combined into one when a file splits
them; the most specific matching rule wins (longest pattern, `*` wildcards and `$` anchors), and `Allow` wins a tie.
Python's `urllib.robotparser` applies rules in file order instead, so a file that opens its `*` group with `Allow: /`
(Shopify storefronts since 2026) would read as "everything allowed" there, including `/checkout`; that is why the parser
is our own. Directive names are matched after Unicode hyphens are normalised: one Shopify store spells `User‑agent` with
U+2011, which would otherwise leave its file without a group and every path allowed.

The fetch is injected (a callable returning status and text), so tests feed saved files and the real run uses the HTTP
fetcher without pacing (one small file per host per day). With a `cache_dir` the read is kept at
`<cache_dir>/<host>/robots.txt` (the body a 2xx served, else empty) with its status beside it (`STATUS_FILE`) and reused
across job runs inside the TTL, so four timers do not mean four reads. What a read found decides, as RFC 9309 section 2.3.1
says: a 2xx body is the file; a 4xx means there is none, so everything is allowed (`none`); a 5xx, or a read that got no
response at all (`NO_RESPONSE`), leaves the file undefined, so every path of the host is `disallowed` until it is read again
(section 2.3.1.4). A 401, 403 or 429 is a block as well, which the fetcher's gate stops the host for (`http.HttpFetcher.gate`).
A URL is allowed only when every reading of its path is (`readings`): as the request names it (`sent_path`: RFC 9309's form,
its dot segments kept), the same resolved (`resolved_sent_path`), decoded as written (`decoded_path`: every escape decoded, dot
segments kept) and decoded then resolved (`served_path`), each also with runs of '/' merged first (`merge_slashes`, as nginx
reads a path by default), for the URL as written and for the URL as requests puts it on the wire (`wire_url`, which resolves the
dot segments of the path as written before it decodes anything), so neither an escaped character, a dot segment nor an empty
segment walks a request past a rule; a rule's '*' matches any character, a decoded newline too. A host that refuses our path
is `disallowed` for that URL; `Sitemap:` lines are the first discovery seeds (docs/ACQUISITION.md). Known limits, which no
reading here covers: a server that decodes twice ('%252e'), Tomcat's '..;' segments, a backslash as a path separator (IIS),
full-width dots, which no client sends as dots.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

from requests.models import PreparedRequest

from rotorforge_engine.schema.provenance import RobotsState

UA_TOKEN = "Rotorforge"
_HYPHENS = dict.fromkeys(map(ord, "‐‑‒–—―−­"), "-")
NO_RESPONSE = 599  # the status of a read that got no HTTP response (refused, reset, timed out, a redirect loop): unreachable, as a 5xx is
STATUS_FILE = "robots.status.json"  # beside the cached robots.txt: the read's status, its error and the sha256 of the body it kept


def host_of(url: str) -> str:
    """The host a URL's request goes to, in lower case: its host name, never the user info before it or the port after it
    ('https://a@www.kdedirect.com:443/x' is www.kdedirect.com), so robots.txt, pacing, budgets, backoff and blocks are kept
    for the host that answers. '' for a URL without one."""
    return urlsplit(url).hostname or ""


def remove_dot_segments(path: str) -> str:
    """RFC 3986 section 5.2.4: a path's '.' and '..' segments resolved as a server resolves them ('/products/../admin' is
    '/admin', '/a/./b' is '/a/b'); every other segment kept as written."""
    out: list[str] = []
    rest = path
    while rest:
        if rest.startswith("../"):
            rest = rest[3:]
        elif rest.startswith(("./", "/./")):  # './x' is 'x', '/./x' is '/x'
            rest = rest[2:]
        elif rest == "/.":
            rest = "/"
        elif rest.startswith("/../"):
            rest = rest[3:]
            if out:
                out.pop()
        elif rest == "/..":
            rest = "/"
            if out:
                out.pop()
        elif rest in (".", ".."):
            rest = ""
        else:
            end = rest.find("/", 1)
            out.append(rest if end == -1 else rest[:end])
            rest = "" if end == -1 else rest[end:]
    return "".join(out)


_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")  # RFC 3986 section 2.3
_ESCAPE = re.compile(r"%([0-9A-Fa-f]{2})")


def sent_form(text: str) -> str:
    """RFC 9309 section 2.2.2's form of a URI or a rule for comparison, as requests sends a URL: a character outside US-ASCII
    percent-encoded (its UTF-8 octets), an escaped unreserved character decoded ('%7E' is '~', '%2e' is '.'), every other escape
    kept, in upper case ('%2f' is '%2F'), and '%' before anything but two hex digits kept as written."""
    ascii_only = "".join(c if ord(c) < 128 else "".join(f"%{b:02X}" for b in c.encode("utf-8")) for c in text)

    def one(m: re.Match) -> str:
        c = chr(int(m.group(1), 16))
        return c if c in _UNRESERVED else f"%{m.group(1).upper()}"

    return _ESCAPE.sub(one, ascii_only)


_SLASH_RUN = re.compile(r"/{2,}")


def merge_slashes(path: str) -> str:
    """`path` with every run of '/' made one, as a server that merges slashes reads it before it resolves the path (nginx's
    merge_slashes, on by default): '//checkout/x' is '/checkout/x', and '/a//../checkout' is '/a/../checkout', so '/checkout'."""
    return _SLASH_RUN.sub("/", path)


def _slashes(path: str, merged: bool) -> str:
    return merge_slashes(path) if merged else path


def sent_path(url: str, merged: bool = False) -> str:
    """The path and query a robots.txt rule is matched against as the request names them: RFC 9309's form (`sent_form`, every
    reserved escape kept), its dot segments kept as well, since requests puts them on the wire as decoded dots
    ('/checkout/%2e%2e/products/x' goes out as '/checkout/../products/x', under /checkout) and an escaped slash stays escaped
    ('/checkout%2F..%2Fproducts/x' too). `resolved_sent_path` and `served_path` resolve them. With `merged`, runs of '/' in the
    path are merged (`merge_slashes`), here and in the other three readings, before any dot segment is resolved."""
    parts = urlsplit(url)
    path = _slashes(sent_form(parts.path or "/"), merged) or "/"
    return path + (f"?{sent_form(parts.query)}" if parts.query else "")


def served_path(url: str, merged: bool = False) -> str:
    """The path and query a robots.txt rule is matched against as a server may resolve them: every escape decoded (a server may
    decode '%2f' before it resolves the path) and the dot segments removed after it, so '/products/..%2fadmin' is '/admin'."""
    parts = urlsplit(url)
    path = remove_dot_segments(_slashes(unquote(parts.path or "/"), merged)) or "/"
    return path + (f"?{unquote(parts.query)}" if parts.query else "")


def decoded_path(url: str, merged: bool = False) -> str:
    """The path and query a robots.txt rule is matched against as a server that decodes before it routes may read them: every
    escape decoded and the dot segments kept, so '/private%2F..%2Fpublic' is '/private/../public', under /private/."""
    parts = urlsplit(url)
    path = _slashes(unquote(parts.path or "/"), merged) or "/"
    return path + (f"?{unquote(parts.query)}" if parts.query else "")


def resolved_sent_path(url: str, merged: bool = False) -> str:
    """`sent_path` with its dot segments removed, as a server that resolves the path before it decodes anything reads it: an
    escaped slash is no separator there, so '/zz%2Fyy/../admin' is '/admin'."""
    parts = urlsplit(url)
    path = remove_dot_segments(_slashes(sent_form(parts.path or "/"), merged)) or "/"
    return path + (f"?{sent_form(parts.query)}" if parts.query else "")


def prepared_url(url: str) -> str | None:
    """`url` as requests puts it on the wire for a fetch asked directly: one PreparedRequest, which ends the authority at a
    backslash (a.example\\b.example/x goes to a.example), removes the literal dot segments of the path as written, where an
    escaped slash is no separator ('/pages%2Fa/../admin' goes out as '/admin'), then decodes the unreserved escapes
    ('/checkout/%2e%2e/x' goes out as '/checkout/../x'). None when requests cannot prepare it: nothing can be sent then."""
    try:
        prepared = PreparedRequest()
        prepared.prepare_url(url, None)
    except Exception:
        return None
    return prepared.url or None


def wire_url(url: str) -> str:
    """`prepared_url`, or `url` itself when requests cannot prepare it (the URL as written is read either way)."""
    return prepared_url(url) or url


def readings(url: str) -> tuple[tuple[str, bool], ...]:
    """The forms of `url`'s path and query a rule is matched against, each with whether it is RFC 9309's (matched against each
    rule's `sent`) or decoded (against its `pattern`): as the request names it (`sent_path`) and resolved (`resolved_sent_path`),
    decoded as written (`decoded_path`) and decoded then resolved (`served_path`), each also with runs of '/' merged first, as a
    server that merges slashes reads the path; a form two readings share is read once."""
    return tuple(dict.fromkeys((read(url, merged), sent) for merged in (False, True)
                               for read, sent in ((sent_path, True), (resolved_sent_path, True), (decoded_path, False), (served_path, False))))


def _rule_regex(pattern: str) -> re.Pattern:
    """A rule as a regex matched from the start of a path: '*' any run of characters, a decoded newline among them (DOTALL), and a
    final '$' the very end of the path (\\Z, where '$' would match before a final newline as well), as RFC 9309 reads them."""
    anchored = pattern.endswith("$")
    core = pattern[:-1] if anchored else pattern
    return re.compile("^" + ".*".join(re.escape(part) for part in core.split("*")) + (r"\Z" if anchored else ""), re.DOTALL)


@dataclass
class Rule:
    """One Allow or Disallow line in both of the forms a path is compared in: `pattern` decoded (matched against `served_path`
    and `decoded_path`), `sent` in RFC 9309's form (matched against `sent_path`)."""

    allow: bool
    pattern: str
    regex: re.Pattern
    sent: str = ""
    sent_regex: re.Pattern | None = None

    @staticmethod
    def compile(allow: bool, value: str) -> Rule:
        """The rule as robots.txt writes it, `*` wildcards and a `$` anchor included."""
        served = unquote(value) if "%" in value else value
        sent = sent_form(value)
        return Rule(allow, served, _rule_regex(served), sent, _rule_regex(sent))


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
                current.rules.append(Rule.compile(key == "allow", value))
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
        """Whether `token` may fetch `url`: allowed only when every reading of its path (`readings`: as the request names it and
        resolved, in RFC 9309's form; decoded as written and decoded then resolved; each also with runs of '/' merged) is, for
        `url` as written and for `url` as requests puts it on the wire (`wire_url`), each decided by the most specific matching
        rule of the group (the longest pattern; Allow wins a tie). An escaped slash then cannot walk a request out of a
        disallowed prefix, nor can a dot segment, whichever of the two resolves first, nor an empty segment a merging server
        drops, on the URL asked or on what goes out, and a rule that names an escape (Shopify's `ls%3` trap) still matches it.
        The host is the fetcher's to check: `http.HttpFetcher.gate` refuses a URL requests would send to another host."""
        g = self.group_for(token)
        if g is None:
            return True
        return all(_decides(g.rules, path, sent=sent) for u in dict.fromkeys((url, wire_url(url))) for path, sent in readings(u))

    def crawl_delay(self, token: str = UA_TOKEN) -> float | None:
        g = self.group_for(token)
        return g.crawl_delay if g is not None else None


def _decides(rules: list[Rule], path: str, *, sent: bool) -> bool:
    """The most specific of `rules` that matches `path` in one form (`sent`: RFC 9309's, else the decoded one): its Allow or
    Disallow; allowed when none matches."""
    best: Rule | None = None
    best_len = -1
    for r in rules:
        pattern, regex = (r.sent, r.sent_regex) if sent else (r.pattern, r.regex)
        if regex is not None and regex.match(path) and (best is None or len(pattern) > best_len or (len(pattern) == best_len and r.allow and not best.allow)):
            best, best_len = r, len(pattern)
    return True if best is None else best.allow


@dataclass
class RobotsEntry:
    host: str
    status: int
    text: str
    fetched_at: float
    robots: Robots | None
    sitemaps: list[str] = field(default_factory=list)
    error: str | None = None  # a read without a response (NO_RESPONSE): the exception's type and message

    @property
    def exists(self) -> bool:
        return self.robots is not None

    @property
    def unreachable(self) -> bool:
        """RFC 9309 section 2.3.1.4: a server error (5xx) or no response at all leaves the file undefined, and the crawler must
        assume complete disallow; a 4xx (section 2.3.1.3) means there is no file."""
        return self.status >= 500

    def why_unreachable(self) -> str:
        """'HTTP 503', or 'no response (<type>: <message>)' for a read that got none."""
        return f"no response ({self.error})" if self.error else f"HTTP {self.status}"


class RobotsCache:
    """Per-host robots.txt with a time-to-live. `fetch_text(url) -> (status, text)` is how it reaches the network; an exception
    from it is a read without a response (`NO_RESPONSE`). `cache_dir` keeps each read on disk (`<cache_dir>/<host>/robots.txt`
    and its status in `STATUS_FILE`) so separate processes share one read a day, an unreachable file's complete disallow
    included."""

    def __init__(self, fetch_text: Callable[[str], tuple[int, str]] | None, ttl_s: float = 24 * 3600.0, clock: Callable[[], float] = time.time,
                 cache_dir: str | Path | None = None) -> None:
        self.fetch_text = fetch_text
        self.ttl_s = ttl_s
        self.clock = clock
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.entries: dict[str, RobotsEntry] = {}

    def load_text(self, host: str, text: str, status: int = 200, fetched_at: float | None = None, error: str | None = None) -> RobotsEntry:
        """Install a robots.txt read for a host (tests, saved fixtures, the disk cache, or the fetch path): a 2xx body is parsed;
        any other status keeps no rules, and `allowed` reads it as RFC 9309 does (a 4xx allows everything, a 5xx or no response
        nothing). `error` is why a read got no response."""
        robots: Robots | None = None
        sitemaps: list[str] = []
        if 200 <= status < 300 and text.strip():
            robots = Robots.parse(text)
            sitemaps = list(robots.sitemaps)
        entry = RobotsEntry(host, status, text, self.clock() if fetched_at is None else fetched_at, robots, sitemaps, error)
        self.entries[host] = entry
        return entry

    def _cache_file(self, host: str) -> Path | None:
        return self.cache_dir / host / "robots.txt" if self.cache_dir else None

    def _status_file(self, host: str) -> Path | None:
        return self.cache_dir / host / STATUS_FILE if self.cache_dir else None

    def _from_disk(self, host: str) -> RobotsEntry | None:
        """The read a process made inside the TTL, with its status and error; None when there is none, it is older than the TTL,
        or its status file does not vouch for the body beside it (missing, as in a cache of an older layout or a write cut
        short; unreadable; another body's sha256), so the file is read again."""
        p, s = self._cache_file(host), self._status_file(host)
        if p is None or s is None or not p.is_file() or not s.is_file():
            return None
        age = time.time() - s.stat().st_mtime
        if age >= self.ttl_s:
            return None
        try:
            meta = json.loads(s.read_text(encoding="utf-8"))
            status, body = int(meta["status"]), p.read_bytes()
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if meta.get("sha256") != hashlib.sha256(body).hexdigest():
            return None
        return self.load_text(host, body.decode("utf-8", "replace"), status, fetched_at=self.clock() - age, error=meta.get("error"))

    def _to_disk(self, host: str, status: int, text: str, error: str | None = None) -> None:
        """One read on disk: the body as `robots.txt`, then its status, error and the body's sha256 in `STATUS_FILE`. The old status
        goes first and the new one comes last, so a body is read back only with the status of the read that kept it."""
        p, s = self._cache_file(host), self._status_file(host)
        if p is None or s is None:
            return
        body = text.encode("utf-8")
        with contextlib.suppress(OSError):
            p.parent.mkdir(parents=True, exist_ok=True)
            s.unlink(missing_ok=True)
            p.write_bytes(body)
            s.write_text(json.dumps({"status": status, "error": error, "sha256": hashlib.sha256(body).hexdigest()}), encoding="utf-8")

    def entry(self, host: str) -> RobotsEntry:
        """The host's read: from memory or the disk cache inside the TTL, else read now. The body is kept only when a 2xx served
        it; a read that raises got no response (`NO_RESPONSE`, with the error)."""
        held = self.entries.get(host)
        if held is not None and self.clock() - held.fetched_at < self.ttl_s:
            return held
        cached = self._from_disk(host)
        if cached is not None:
            return cached
        if self.fetch_text is None:
            return self.load_text(host, "", 404)  # no fetcher (offline): treat as absent, allow
        error: str | None = None
        try:
            status, text = self.fetch_text(f"https://{host}/robots.txt")
        except Exception as e:  # refused, reset, timed out, a redirect loop: no response to read
            status, text, error = NO_RESPONSE, "", f"{type(e).__name__}: {e}"
        body = text if 200 <= status < 300 else ""
        self._to_disk(host, status, body, error)
        return self.load_text(host, body, status, error=error)

    def allowed(self, url: str) -> bool:
        """Whether our user agent may fetch `url`: the file's rules; everything when the host has none (a 4xx, or no fetcher);
        nothing while the file is unreachable (RFC 9309 section 2.3.1.4: a 5xx or no response, until the next read)."""
        e = self.entry(host_of(url))
        if e.unreachable:
            return False
        return True if e.robots is None else e.robots.allowed(url)

    def refusal(self, url: str) -> str:
        """Why `allowed(url)` is False, as a refusal names it: the file's rules, or the read that left the file unreachable."""
        e = self.entry(host_of(url))
        if e.unreachable:
            return f"robots.txt of {e.host} could not be read: {e.why_unreachable()}; RFC 9309 reads that as a complete disallow until it is read again"
        return "robots.txt disallows it for our user agent"

    def crawl_delay(self, host: str) -> float | None:
        e = self.entry(host)
        return None if e.robots is None else e.robots.crawl_delay()

    def verdict(self, url: str) -> RobotsState:
        e = self.entry(host_of(url))
        if e.unreachable:
            return RobotsState.DISALLOWED
        if e.robots is None:
            return RobotsState.NONE
        return RobotsState.ALLOWED if e.robots.allowed(url) else RobotsState.DISALLOWED

    def sitemaps(self, host: str) -> list[str]:
        return list(self.entry(host).sitemaps)
