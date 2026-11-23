"""Plain HTTP fetching (SCR-006): a `requests` session with the descriptive user agent, conditional GET (ETag / If-Modified-Since),
the access register, robots and pacing in front of every request, and the capture store behind it. This is the network half
that used to sit in the engine's `catalog/ingest/fetch.py`; the engine keeps only the parsers (`ingest_capture`) and the
acquisition layer hands it captures. `fetch_and_ingest` is the one-URL path the ingest CLI used to offer; `fetch_and_ingest_variants`,
the fetch command's path, gives one candidate per variant when the page states fields per variant.

A request that gets no response (refused, dropped, reset, timed out) is retried once after the host's pacing delay; a second
failure raises `NetworkError` and the pacer counts it, so the caller fails that one record and goes on (SCR-039).

A redirect is a new request (SCR-049). The session is told never to follow one (`allow_redirects=False`): `fetch` follows a
301, 302, 303, 307 or 308 itself, and each Location, resolved against the URL that answered and prepared as the session will
send it (escapes decoded, dot segments removed), passes the same register row, robots.txt (or the row's robots_override) and
pacing before it is requested, up to requests' own limit of MAX_REDIRECTS. A target that is refused is never requested: the
refusal keeps its class and names the chain. The session is the fetcher's own (`FetcherSession`), which does not read a
redirect either, so a Location that cannot be read reaches `fetch`, which logs the answer and does not follow it
(`RedirectError`). A URL that carries user info is never requested (`CredentialsInUrl`); a host is a URL's host name whatever
user info or port it writes (`host_of`), and a URL that requests would send to another host (a backslash in the authority) or
cannot send is never requested either (`UncheckableUrl`). The capture is filed under the URL asked; a redirected
one records the final URL (`x-final-url`) and the chain (`x-redirect-chain`), and `FetchResult` carries the register row of
the host that served the body (`final_rule`). Those names, and Rotorforge's other own headers (`capture.OWN_HEADERS`), are
never taken from a server's response. A body is the publisher's of the URL asked only when that host speaks for it: the same
host, the same register row, or one of the adapter's own hosts (`redirect_refusal`); any other body is saved as it came and
attributed to nobody. Only `text_no_checks` lets the session follow redirects: robots.txt, which RFC 9309 follows across them;
its answer is counted by the pacer, and a block there stops the host."""
from __future__ import annotations

import contextlib
import functools
import json
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

import requests
from requests.models import PreparedRequest

from rotorforge_engine.catalog.ingest.base import CandidateRecord
from rotorforge_engine.catalog.ingest.fetch import ingest_capture, ingest_variants
from rotorforge_engine.schema.provenance import Licence, PublisherClass

from .access import AccessDenied, AccessRule, Register
from .browser import EMPTY_SHELL, Blocked, EmptyShell, detect_block
from .capture import OWN_HEADERS, Capture, CaptureStore, attribute_redirect
from .pacing import HostBlocked, Pacer, PacingError
from .robots import RobotsCache, host_of
from .settings import ScrapeSettings

REDIRECT_STATUSES = (301, 302, 303, 307, 308)  # the statuses requests follows when a Location comes with them (requests.models.REDIRECT_STATI)
MAX_REDIRECTS = 30  # requests' own limit (requests.models.DEFAULT_REDIRECT_LIMIT): the redirect after the 30th is not followed


class RobotsDisallowed(RuntimeError):
    pass


class CredentialsInUrl(AccessDenied):
    """A URL that carries user info (`user:password@` before its host), from a page's link or a server's Location: never
    requested. Rotorforge sends no credentials a URL names, and refuses such a URL before any other check, so no host takes a
    turn for it."""


class UncheckableUrl(AccessDenied):
    """A URL whose host the checks cannot vouch for: requests would send it to another host than the one the register,
    robots.txt and the pacer read (a backslash in the authority, which a URL parser keeps in the host name and requests ends
    the authority at; a host name requests spells otherwise), or cannot send it at all. Never requested: refused after user info
    and before every other check, so no robots.txt is read for it and no host takes a turn."""


class FetcherSession(requests.Session):
    """The fetcher's own session. It never follows a redirect for `fetch` (`allow_redirects=False`: `fetch` follows each through
    the checks), so it never reads one either: requests computes `Response.next` for every response even then, by resolving the
    redirect (`resolve_redirects(yield_requests=True)`), and a Location it cannot read raises there, inside `get`, before `fetch`
    has logged or paced the answer. Here that yields nothing, and `fetch` reads the Location itself (`redirect_target`).
    `text_no_checks` still follows robots.txt's redirects."""

    def resolve_redirects(self, resp, req, *args, yield_requests=False, **kwargs):  # type: ignore[no-untyped-def]
        if yield_requests:
            return iter(())
        return super().resolve_redirects(resp, req, *args, yield_requests=yield_requests, **kwargs)


class RedirectError(RuntimeError):
    """A redirect that is not followed because it cannot pass the checks: a chain longer than MAX_REDIRECTS (requests' own
    limit), a Location that is not an http(s) URL with a host or cannot be read as a URL at all, or a browser page whose
    navigations cannot be held for the checks. Nothing is requested past it and the message names the chain; the caller fails
    that one record and goes on."""


class ForeignBody(RedirectError):
    """A redirected request ended on a host that does not speak for the publisher of the URL asked (`redirect_refusal`): the
    body is saved as it came, and nothing in it is attributed to that publisher."""


class NetworkError(RuntimeError):
    """No HTTP response after one retry: the connection was refused, dropped or reset, or the request timed out. One record
    fails (the frontier retries it on its backoff) and the run goes on. `paused` is the reason when this failure took the host
    out of the rest of the run (`ScrapeSettings.max_network_failures` in a row), else None."""

    def __init__(self, message: str, url: str, host: str, paused: str | None = None) -> None:
        super().__init__(message)
        self.url, self.host, self.paused = url, host, paused


class RequestFailed(RuntimeError):
    """A request that failed past the network errors (SCR-058): requests' TooManyRedirects, ContentDecodingError, InvalidURL and
    every other RequestException `network_errors` does not name. It is logged ('request failed'), never retried and never counted
    against the host by the pacer; the record fails and the run goes on."""

    def __init__(self, message: str, url: str, host: str, error: str) -> None:
        super().__init__(message)
        self.url, self.host, self.error = url, host, error  # `error`: requests' own error, '<type>: <message>', as the log names it


@functools.cache
def request_errors() -> tuple[type[BaseException], ...]:
    """requests' RequestException, the base of every error its session raises; empty without requests."""
    try:
        import requests

        return (requests.exceptions.RequestException,)
    except ImportError:
        return ()


@functools.cache
def network_errors() -> tuple[type[BaseException], ...]:
    """The exceptions that mean no HTTP response came back: requests' ConnectionError (refused, reset, aborted, TLS), Timeout
    and ChunkedEncodingError, urllib3's ProtocolError, and the socket-level ConnectionError and TimeoutError a session that is
    not `requests` may raise. Assumes nothing else: an HTTP status, even 5xx, is a response and goes through the pacer."""
    found: list[type[BaseException]] = [ConnectionError, TimeoutError]
    try:
        import requests

        found += [requests.exceptions.ConnectionError, requests.exceptions.Timeout, requests.exceptions.ChunkedEncodingError]
    except ImportError:
        pass
    try:
        import urllib3

        found.append(urllib3.exceptions.ProtocolError)
    except ImportError:
        pass
    return tuple(found)


def describe(e: BaseException) -> str:
    """'<type>: <message>', the way every report names an exception (SCR-039: never a bare 'not fetched')."""
    return f"{type(e).__name__}: {e}"


def header(headers: Mapping[str, str], name: str) -> str | None:
    """A response header by name in any case (a requests response keeps the server's spelling once copied into a dict)."""
    low = name.lower()
    return next((v for k, v in headers.items() if k.lower() == low), None)


def redirect_target(url: str, status: int, headers: Mapping[str, str]) -> str | None:
    """Where a response sends the client next, read as requests reads it: a status in REDIRECT_STATUSES with a non-empty
    Location, the header's bytes taken as UTF-8 (http.client decodes headers as Latin-1), resolved against the URL that
    answered (a relative or scheme-relative Location), then prepared as requests prepares a URL it sends (its escapes of
    unreserved characters decoded, its dot segments removed, its host normalised) until preparing it changes nothing, which is
    the URL the session puts on the wire when it is handed this one: '/products/%2e%2e/admin' is '/admin'. The checks see that
    URL. A Location that names no host comes back as resolved, for `fetch` to refuse; one that cannot be read as a URL, or that
    requests cannot prepare (an invalid port or name), raises ValueError, which `fetch` reports as a redirect it does not
    follow. None for any other response: a 3xx without a Location, a 300, a 304, is the final response."""
    location = header(headers, "Location") if status in REDIRECT_STATUSES else None
    if not location or not location.strip():
        return None
    with contextlib.suppress(UnicodeError):  # a header that is not UTF-8 read as Latin-1 is kept as received
        location = location.encode("latin1").decode("utf-8")
    target = urljoin(url, location.strip())
    if not urlsplit(target).hostname:  # raises ValueError for a host that cannot be read (an unclosed IPv6 bracket)
        return target
    for _ in range(5):  # one pass decodes '%2e' into a dot and the next removes the dot segment: a few passes reach the fixed point
        prepared = PreparedRequest()
        try:
            prepared.prepare_url(target, None)
        except Exception as e:  # requests cannot send it, so neither is it followed
            raise ValueError(f"requests cannot prepare it: {describe(e)}") from e
        if not prepared.url or prepared.url == target:
            break
        target = prepared.url
    return target


def redirect_refusal(asked: str, served: str, asked_rule: AccessRule | None, served_rule: AccessRule | None, own_hosts: Iterable[str] = ()) -> str | None:
    """Why the body a request of `asked` found at `served` is not attributed to the publisher `asked` was read for (SCR-049); None
    when it is: the request was not redirected, or it ended on the host asked, on a host of the same register row (the row a
    subdomain inherits included), or on one of `own_hosts`, the hosts and file hosts an adapter reads for its publisher (a
    subdomain of one included). A host of another row speaks for that row's publisher, never for the one asked: a manufacturer's page sent on to a
    store or to another maker is not the manufacturer's documentation (CLAUDE.md rule 3). Assumes a row is named by the host the
    register keys it on (`AccessRule.host`); without a register both rows are None and only the host itself and `own_hosts`
    speak for the publisher."""
    host, there = (urlsplit(asked).hostname or "").lower(), (urlsplit(served).hostname or "").lower()
    if served == asked or there == host:
        return None
    if asked_rule is not None and served_rule is not None and asked_rule.host == served_rule.host:
        return None
    if any(there == h or there.endswith("." + h) for h in own_hosts):
        return None
    whose = f"the register row of {served_rule.host} ({served_rule.publisher}, {served_rule.publisher_class})" if served_rule is not None else "no register row"
    return (f"{asked}: the request ended at {served}, a host under {whose}, which does not speak for the publisher of {host}; "
            "nothing it served is attributed to that publisher (the capture is kept)")


def describe_chain(chain: Sequence[tuple[str, int]]) -> str:
    """'<url> (HTTP 302), then <url> (HTTP 301)': the requests of a redirect chain in order, as refusals and errors name them."""
    return ", then ".join(f"{u} (HTTP {s})" for u, s in chain)


@dataclass
class FetchResult:
    url: str
    status: int
    content: bytes
    content_type: str | None
    headers: dict[str, str] = field(default_factory=dict)
    capture: Capture | None = None
    unchanged: bool = False  # 304: the stored body is still current
    elapsed_s: float = 0.0
    rule: AccessRule | None = None  # the register row of the URL asked
    final_url: str = ""  # where the request ended after its redirects; the URL asked when there was none
    chain: list[tuple[str, int]] = field(default_factory=list)  # every HTTP request in order as (url, status): the URL asked first, the final URL last
    final_rule: AccessRule | None = None  # the register row of the host that served the body: `rule` when the request ended where it was asked

    def __post_init__(self) -> None:
        self.final_url = self.final_url or self.url
        if self.final_rule is None and self.final_url == self.url:
            self.final_rule = self.rule

    def refusal(self, own_hosts: Iterable[str] = ()) -> str | None:
        """`redirect_refusal` for this response: why its body is not the publisher's of the URL asked, None when it is."""
        return redirect_refusal(self.url, self.final_url, self.rule, self.final_rule, own_hosts)

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", "replace")


class HttpFetcher:
    """`fetch(url)` goes through register → robots → pacing → GET → capture, and through the same checks for every redirect.
    `session` is any object with `get(url, headers=, timeout=, allow_redirects=)` returning `status_code`, `content`, `headers`
    and raising one of `network_errors()` when no response comes back (a `requests.Session` in production, a fake in tests)."""

    def __init__(self, settings: ScrapeSettings | None = None, store: CaptureStore | None = None, pacer: Pacer | None = None, robots: RobotsCache | None = None,
                 register: Register | None = None, session=None) -> None:
        self.settings = settings or ScrapeSettings.from_env()
        self.store = store or CaptureStore(self.settings.raw_dir)
        self.register = register
        self.robots = robots if robots is not None else RobotsCache(self.text_no_checks)
        self.pacer = pacer or Pacer(self.settings, self.robots)
        self._session = session
        self.log: list[dict] = []

    @property
    def session(self):
        if self._session is None:
            s = FetcherSession()
            s.headers["User-Agent"] = self.settings.user_agent
            self._session = s
        return self._session

    def text_no_checks(self, url: str) -> tuple[int, str]:
        """GET without register/robots/pacing, for robots.txt itself: still our user agent, still logged, and the answer counted
        by the pacer of the host that gave it as every answer is (a 429 or 503 backs it off). The session follows redirects here,
        as RFC 9309 asks of a robots.txt read (at least five, across hosts); the log names where it ended. An answer that is a
        block (401, 403 or 429, as `detect_block` reads a status) stops that host as a page's block stops it, with the body kept
        as the evidence; `gate` stops the host whose robots.txt it was. A read that raises (no response) is logged with the
        error and raised to the robots cache, which reads it as unreachable."""
        try:
            r = self.session.get(url, headers={"User-Agent": self.settings.user_agent}, timeout=self.settings.timeout_s, allow_redirects=True)
        except Exception as e:
            self.log.append({"url": url, "status": None, "checks": False, "error": describe(e)})
            raise
        final = getattr(r, "url", None) or url
        status, answered = int(r.status_code), host_of(final)
        action = self.pacer.record(answered, status)
        blocked = detect_block(status, None, None)
        if blocked:
            reason = f"robots.txt answered {blocked}"
            hdrs = {k: v for k, v in r.headers.items() if k.lower() not in OWN_HEADERS}
            if r.content:  # the evidence a human reads; a full disk loses the evidence, never the block
                with contextlib.suppress(OSError):
                    self.store.save(url, r.content, header(hdrs, "Content-Type"), status, {**hdrs, "x-rotorforge-blocked": reason, **({"x-final-url": final} if final != url else {})},
                                    route="http", user_agent=self.settings.user_agent)
            self.pacer.block(answered, reason)
            action = "blocked"
        self.log.append({"url": url, "status": status, "checks": False, "action": action, **({"final_url": final} if final != url else {})})
        return status, r.content.decode("utf-8", "replace")

    def gate(self, url: str, *, pace: bool = True) -> AccessRule | None:
        """The checks in front of one request: a URL that carries user info is refused first (`CredentialsInUrl`); then the
        register row (AccessDenied propagates: the run stops with the row to add); then the host's robots.txt read: one that
        answered 401, 403 or 429 is a block, and the host is stopped as a page's block stops it (`HostBlocked`); then robots.txt
        for our user agent unless the row records the owner's robots_override (RobotsDisallowed; a robots.txt that could not be
        read, a 5xx or no response, refuses every path of its host until it is read again), then the host's turn from the pacer
        (a PacingError when the host is blocked, paused or over budget; the wait otherwise). The host is the URL's host name,
        whatever user info or port precedes or follows it (`host_of`), and must be the host requests sends the request to: a URL
        whose authority holds a backslash, which requests ends the authority at, or whose host requests spells otherwise or cannot
        send to at all, is refused before the register and robots.txt are read (`UncheckableUrl`). `pace=False` checks without
        taking a turn. Returns the register row, None without a register. Every redirect target passes it, and the browser route
        runs it before each navigation."""
        try:
            netloc, host = urlsplit(url).netloc, host_of(url)
        except ValueError as e:  # an unclosed IPv6 bracket: no host can be read
            raise UncheckableUrl(f"{url}: no host can be read from it ({e}); not requested") from e
        if "@" in netloc:
            raise CredentialsInUrl(f"{url}: the URL carries user info, credentials Rotorforge never sends; not requested")
        try:
            prepared = PreparedRequest()
            prepared.prepare_url(url, None)
        except Exception as e:
            raise UncheckableUrl(f"{url}: requests cannot send it ({describe(e)}); not requested") from e
        sent_to = urlsplit(prepared.url or "").hostname or ""
        if sent_to != host:
            raise UncheckableUrl(f"{url}: requests sends it to {sent_to or 'no host'}, not to {host or 'no host'}, the host the register, robots.txt "
                                 "and the pacer read; not requested")
        if "\\" in netloc:
            raise UncheckableUrl(f"{url}: its authority holds a backslash, where requests ends the authority and the checks do not; not requested")
        rule = self.register.check(url) if self.register is not None else None
        if self.robots is not None:
            blocked = detect_block(self.robots.entry(host).status, None, None)
            if blocked:  # the host refused our robots.txt read itself: a block, never routed around
                reason = f"robots.txt answered {blocked}"
                self.pacer.block(host, reason)
                raise HostBlocked(f"{host} is blocked for the day: {reason}; a human decides (docs/ACQUISITION.md)", host)
            if not self.robots.allowed(url):
                override = self.register.robots_override(host) if self.register is not None else None
                if not override:
                    raise RobotsDisallowed(f"{url}: {self.robots.refusal(url)}; the owner may record a robots_override in the register row")
        if pace:
            self.pacer.acquire(host)
        return rule

    def gate_next(self, url: str, how: str, *, pace: bool = True) -> AccessRule | None:
        """`gate` for a request the fetcher did not choose: a redirect target, or a navigation the browser was sent on. A refusal
        keeps its class (AccessDenied, RobotsDisallowed, a PacingError with its host) and adds `how`: the chain that led there and
        that the URL was not requested."""
        try:
            return self.gate(url, pace=pace)
        except PacingError as e:
            raise type(e)(f"{e}; {how}", e.host) from e
        except (AccessDenied, RobotsDisallowed) as e:
            raise type(e)(f"{e}; {how}") from e

    def fetch(self, url: str, *, etag: str | None = None, last_modified: str | None = None, check: bool = True, save: bool = True) -> FetchResult:
        """`url` through `gate`, the GET, block detection and the capture store. A 301, 302, 303, 307 or 308 with a Location is
        followed here, never by the session: the target, resolved against the URL that answered, passes `gate` before it is
        requested (a refusal stops the fetch, and nothing is requested from the target), with the same user agent and
        conditional headers, up to MAX_REDIRECTS; past that, or to a Location that is not http(s), `RedirectError` names the
        chain. Each response is counted by the pacer of the host that gave it. The capture is filed under `url`; a redirected
        one records `x-final-url` and `x-redirect-chain` (JSON, [url, status] per request), which `FetchResult` carries as well,
        with the register row of the host that served the body (`final_rule`, the row the last target passed).
        `check=False` skips the checks and the pacer on every request; `save=False` keeps nothing."""
        rule = self.gate(url) if check else None
        final_rule = rule
        headers = {"User-Agent": self.settings.user_agent}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        current, elapsed = url, 0.0
        chain: list[tuple[str, int]] = []
        while True:
            host = host_of(current)
            t0 = time.monotonic()
            r = self._get(current, host, headers, check)
            took = time.monotonic() - t0
            elapsed += took
            status = int(r.status_code)
            hdrs = {k: v for k, v in r.headers.items() if k.lower() not in OWN_HEADERS}  # a server never speaks under Rotorforge's own names
            action = self.pacer.record(host, status) if check else "ok"
            chain.append((current, status))
            unreadable: ValueError | None = None
            try:
                target = redirect_target(current, status, hdrs)
            except ValueError as e:  # a Location that is no URL (an unclosed IPv6 bracket): this answer is logged, and nothing follows it
                target, unreadable = None, e
            self.log.append({"url": current, "status": status, "action": action, "elapsed_s": round(took, 3), **({"redirect": target} if target else {})})
            if unreadable is not None:
                raise RedirectError(f"{url}: a redirect to {header(hdrs, 'Location')}, which cannot be read as a URL ({unreadable}), was not followed; "
                                    f"the chain: {describe_chain(chain)}") from unreadable
            if target is None:
                break
            try:
                parts = urlsplit(target)
                target_host = parts.hostname  # raises for a host that is none (an unclosed IPv6 bracket)
            except ValueError as e:
                raise RedirectError(f"{url}: a redirect to {target}, which cannot be read as a URL ({e}), was not followed; the chain: {describe_chain(chain)}") from e
            if parts.scheme not in ("http", "https"):
                raise RedirectError(f"{url}: a redirect to {target}, which is not an http(s) URL, was not followed; the chain: {describe_chain(chain)}")
            if not target_host:
                raise RedirectError(f"{url}: a redirect to {target}, which names no host, was not followed; the chain: {describe_chain(chain)}")
            if "@" in parts.netloc:
                raise CredentialsInUrl(f"{target}: the URL carries user info, credentials Rotorforge never sends; it was reached by a redirect from "
                                       f"{describe_chain(chain)} and was not requested")
            if len(chain) > MAX_REDIRECTS:
                raise RedirectError(f"{url}: more than {MAX_REDIRECTS} redirects (requests' own limit); {target} was not requested; the chain: {describe_chain(chain)}")
            if check:
                final_rule = self.gate_next(target, f"{target} was reached by a redirect from {describe_chain(chain)} and was not requested")
            current = target
        if current != url:
            hdrs["x-final-url"], hdrs["x-redirect-chain"] = current, json.dumps([[u, s] for u, s in chain])
        ctype = header(hdrs, "Content-Type")
        if status == 304:
            return FetchResult(url, status, b"", ctype, hdrs, None, True, elapsed, rule, current, chain, final_rule)
        content = r.content
        # the whole body, never a prefix: a Shopify page opens with tens of kilobytes of inline script before its first visible word,
        # and a prefix made the empty-shell rule call a normal product page a block (KDE, 2026-11-07)
        reason = detect_block(status, None, content.decode("utf-8", "replace") if ctype and "html" in ctype else None)
        if reason:
            evidence = (self.store.save(url, content, ctype, status, {**hdrs, "x-rotorforge-blocked": reason}, route="http", user_agent=headers["User-Agent"])
                        if save and content else None)  # the page is kept: a human reads it
            where = (f" at {current}" if current != url else "") + (f" (saved {evidence.path})" if evidence else "")
            if reason == EMPTY_SHELL:
                raise EmptyShell(f"{url}: {reason}{where}", current)  # one page that needs the browser; the host is not stopped
            self.pacer.block(host, reason)  # the host that served the block page
            raise Blocked(f"{url}: {reason}{where}", current)
        if status >= 400:
            return FetchResult(url, status, content, ctype, hdrs, None, False, elapsed, rule, current, chain, final_rule)
        cap = self.store.save(url, content, ctype, status, hdrs, route="http", user_agent=headers["User-Agent"]) if save else None
        return FetchResult(url, status, content, ctype, hdrs, cap, False, elapsed, rule, current, chain, final_rule)

    def _failed(self, url: str, host: str, e: BaseException) -> RequestFailed:
        """The `RequestFailed` of a request that failed past the network errors, logged as 'request failed'."""
        error = describe(e)
        self.log.append({"url": url, "status": None, "action": "request failed", "error": error})
        return RequestFailed(f"{url}: {error} (the request failed; not retried)", url, host, error)

    def _get(self, url: str, host: str, headers: dict[str, str], check: bool) -> Any:
        """The GET with one retry when no response comes back; the session never follows a redirect (`fetch` does, through the
        checks). The retry is a request like any other: it waits the host's whole pacing delay from the failure (never shorter
        than Crawl-delay; the pacer's injectable sleep) and counts against the day's budget. A second failure is counted by the
        pacer for the host and raised as `NetworkError`."""
        errors = network_errors()
        try:
            return self.session.get(url, headers=headers, timeout=self.settings.timeout_s, allow_redirects=False)
        except errors as e:
            self.log.append({"url": url, "status": None, "action": "retry", "error": describe(e)})
        except request_errors() as e:  # a request that failed past the network errors: logged, never retried (SCR-058)
            raise self._failed(url, host, e) from e
        if check:
            self.pacer.acquire(host, full_delay=True)
        else:  # an unchecked fetch skips robots and pacing, so the pause is the host class's delay alone
            self.pacer.sleep(self.pacer.rng.uniform(*self.settings.delay_range(self.pacer.host_class_of(host))))
        try:
            return self.session.get(url, headers=headers, timeout=self.settings.timeout_s, allow_redirects=False)
        except errors as e:
            error, cause = describe(e), e
        except request_errors() as e:
            raise self._failed(url, host, e) from e
        paused = self.pacer.network_failure(host, error) if check else None
        self.log.append({"url": url, "status": None, "action": "paused" if paused else "network error", "error": error})
        tail = f"; {host} sits out the rest of this run: {paused}" if paused else ""
        raise NetworkError(f"{url}: {error} (no response after one retry){tail}", url, host, paused) from cause


def apply_rule(rec: CandidateRecord, rule: AccessRule | None) -> None:
    """Copy the register row's terms, cost, robots and route onto the candidate's source (the engine's `_apply_rule`)."""
    if rec.source is None or rule is None:
        return
    src = rec.source
    src.terms, src.cost, src.cost_note, src.robots, src.access = rule.terms, rule.cost, rule.cost_note, rule.robots, rule.access
    if src.licence.value == "unknown":
        src.licence = rule.licence


def _fetch_capture(fetcher: HttpFetcher, url: str, own_hosts: Iterable[str] = ()) -> tuple[FetchResult, Capture]:
    """`url` through the fetcher for the one-URL paths: the response and its capture. Raises when there is nothing to parse, and
    `ForeignBody` when the request ended on a host that does not speak for the publisher of `url` (`redirect_refusal`: the host
    asked, its register row and `own_hosts`, the hosts and file hosts of the adapter that reads `url`, when the caller names
    them); the capture is kept either way."""
    res = fetcher.fetch(url)
    if res.capture is None:
        raise AccessDenied(f"{url}: HTTP {res.status}, nothing to parse") if res.status >= 400 else RuntimeError(f"{url}: no capture (304 without a stored body?)")
    foreign = res.refusal(own_hosts)
    if foreign:
        raise ForeignBody(foreign)
    return res, res.capture


def fetch_and_ingest(fetcher: HttpFetcher, url: str, category: str, brand: str, mpn: str, publisher: str, publisher_class: PublisherClass = PublisherClass.MANUFACTURER,
                     licence: Licence = Licence.UNKNOWN, name: str | None = None, own_hosts: Iterable[str] = ()) -> CandidateRecord:
    """One URL → one candidate: the register and robots are consulted, the body saved, the engine's parsers run on the capture.
    A redirected request's record names the final URL as its source, notes the URL asked and takes the register row of the host
    that served it; a request that ended on a host that does not speak for the publisher (another row, and none of `own_hosts`,
    the hosts and file hosts of the adapter that reads `url`) raises `ForeignBody` and gives no record."""
    res, cap = _fetch_capture(fetcher, url, own_hosts)
    rec = ingest_capture(CaptureStore.as_raw_capture(cap), res.content, category, brand, mpn, publisher, publisher_class, licence, name)
    attribute_redirect(rec, cap)
    apply_rule(rec, res.final_rule)
    return rec


def fetch_and_ingest_variants(fetcher: HttpFetcher, url: str, category: str, brand: str, mpn: str, publisher: str,
                              publisher_class: PublisherClass = PublisherClass.MANUFACTURER, licence: Licence = Licence.UNKNOWN,
                              name: str | None = None, own_hosts: Iterable[str] = ()) -> list[CandidateRecord]:
    """One URL → its candidates, as `fetch_and_ingest` fetches it: one per variant when the page states fields per variant or lists
    several KV variants (the engine's `ingest_variants`: the Pixhawk 6C's mass per case, the MN805-S page's KV120, 150 and 170), else
    the one record; a redirected request's records are attributed as `fetch_and_ingest` attributes its one."""
    res, cap = _fetch_capture(fetcher, url, own_hosts)
    recs = ingest_variants(CaptureStore.as_raw_capture(cap), res.content, category, brand, mpn, publisher, publisher_class, licence, name)
    for rec in recs:
        attribute_redirect(rec, cap)
        apply_rule(rec, res.final_rule)
    return recs
