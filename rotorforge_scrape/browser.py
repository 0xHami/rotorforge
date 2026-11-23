"""Browser sessions (SCR-005): undetected-chromedriver on a real Chrome/Chromium with a persistent profile, behind an interface
an adapter never bypasses. `get(url, wait_for)` waits for a selector or a settled document, scrolls to trigger lazy tables,
and returns the final DOM with a screenshot; `detect_block` recognises challenge and interstitial pages so pacing can stop
the host (a block is stopped, never fought). Fallbacks behind the same interface when UC cannot drive the installed Chrome:
SeleniumBase's UC mode, then nodriver (docs/ACQUISITION.md). Playwright is for UI tests, never here.

Chrome follows redirects, refreshes and script navigations by itself. `get(url, gate=...)` holds every navigation of the page
after `url` until `gate` has passed it (`NavigationGuard`, through the page's DevTools Fetch domain, SCR-049), so a target the
register or robots.txt refuses is never requested, and closes every page the page opens before it loads (`PopupGuard`, through
the browser's DevTools auto-attach); `hold` and `release` keep one guard on the page across several navigations for a caller
that drives the page itself (the eCalc reader, the operator's login window). The guard fails every frame's document and every
speculative load the page's Fetch domain holds (a link prefetch), and takes the page's requests off service workers; the
popup guard fails a speculative document the browser's own Fetch domain holds (a `<link rel=prerender>`, which loads in a
context of its own); the sessions start Chrome with its network prediction off (`no_speculative_loads`), which stops the
prefetch and prerender of a page's speculation rules. A block names the page that served it (`Blocked.url`); a page that never
comes back raises `NoPage`, naming the main-frame request that was out. A page is read only if it is the same document before
and after its DOM, title and screenshot are read (`UCSession._load`: its `performance.timeOrigin` and its origin) and the guard
let no main-frame navigation through in between (a page back from Chrome's back/forward cache keeps its token); an address a
script rewrites in the same document keeps it."""
from __future__ import annotations

import contextlib
import functools
import itertools
import json
import re
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

from .settings import ScrapeSettings


class Blocked(RuntimeError):
    """The page is a challenge, a CAPTCHA, an access-denied interstitial or an empty shell: stop the host, keep the screenshot.
    `url` is the page that was the block, where a redirect or the browser ended, so the host that served it is the one stopped;
    None when the raiser did not say, and the URL asked stands for it."""

    def __init__(self, message: str = "", url: str | None = None) -> None:
        super().__init__(message)
        self.url = url


EMPTY_SHELL = "empty shell (JavaScript-only page)"


class EmptyShell(Blocked):
    """The body carries script and no visible text: this one page needs the browser route. The host is not stopped for it."""


# markers that mean a block wherever they appear (challenge-platform scripts, bot-management vendors' challenge pages)
STRONG_MARKERS: tuple[tuple[str, str], ...] = (
    ("cf-challenge-running", "challenge interstitial"),
    # the challenge orchestrator lives under /h/; Cloudflare also injects a passive /cdn-cgi/challenge-platform/scripts/jsd/main.js
    # into ordinary pages (APC's index carries it), so the bare prefix would call every Cloudflare-fronted page a challenge
    ("/cdn-cgi/challenge-platform/h/", "challenge interstitial"),
    ("_cf_chl_opt", "challenge interstitial"),
    ("px-captcha", "CAPTCHA (bot management)"),
    ("captcha-delivery.com", "CAPTCHA (bot management)"),
    ("geo.captcha-delivery", "CAPTCHA (bot management)"),
    ("awswaf-captcha", "CAPTCHA (bot management)"),
)
# markers that mean a block in the title, or on a short page (a shop page merely loading a reCAPTCHA script for its
# contact form is content, not a block)
TITLE_MARKERS: tuple[tuple[str, str], ...] = (
    ("just a moment", "challenge interstitial"),
    ("attention required", "challenge interstitial"),
    ("access denied", "access denied"),
    ("verify you are human", "human verification challenge"),
    ("checking your browser", "browser check interstitial"),
    ("request blocked", "request blocked"),
    ("security check", "security check interstitial"),
    ("bot verification", "human verification challenge"),
    ("human verification", "human verification challenge"),
    ("pardon our interruption", "bot-management interstitial"),
    ("captcha", "CAPTCHA"),
    ("unusual traffic", "rate-limit interstitial"),
    ("automated access", "automated-access notice"),
    ("enable javascript and cookies to continue", "JavaScript challenge"),
)
# a CAPTCHA vendor whose script src and widget element lack the word 'captcha' (reCAPTCHA's and hCaptcha's carry it, as do the
# g-recaptcha and h-captcha elements, so TITLE_MARKERS reads them): Cloudflare Turnstile's script path and widget class, read on
# a short page wherever TITLE_MARKERS is read there
CAPTCHA_VENDOR_MARKERS: tuple[tuple[str, str], ...] = (
    ("challenges.cloudflare.com/turnstile", "CAPTCHA (Cloudflare Turnstile)"),
    ("cf-turnstile", "CAPTCHA (Cloudflare Turnstile)"),
)
SHORT_PAGE_WORDS = 200
# the empty-shell rule's bound: under it a page has no text of its own, so it is read by its whole markup, inline code included
NEAR_EMPTY_WORDS = 15
# a script element ends at the first </script, as a browser ends it, even when its code carries a quoted "<script ...>"; one left
# open runs to the end of the document
SCRIPT_BODY = re.compile(r"(<script\b[^>]*>).*?(</script\b[^>]*>|\Z)", re.S | re.I)


def visible_words(html: str) -> int:
    body = re.search(r"<body[^>]*>(.*)</body>", html, re.S | re.I)
    text = body.group(1) if body else html
    text = re.sub(r"<script.*?</script>|<style.*?</style>|<noscript.*?</noscript>|<[^>]+>", " ", text, flags=re.S | re.I)
    return len(text.split())


def markup_without_script_bodies(html: str) -> str:
    """The markup with the body of every script element dropped and its tags kept: the page's text and its markup, with a script's
    src attribute, but not the code or data its inline scripts carry. Assumes nothing about the scripts' types: an inline JSON
    data block is dropped like inline JavaScript."""
    return SCRIPT_BODY.sub(r"\1\2", html)


def detect_block(status: int | None, title: str | None, html: str | None) -> str | None:
    """A reason string when the page is a block; None when it looks like content. Pure: tests run it on saved pages.

    Read in order: the status (401, 403, 429); the strong markers anywhere in the markup; the title markers in the title. A page
    under SHORT_PAGE_WORDS visible words is then read for the title markers and the CAPTCHA vendor markers as well: by its text and
    its markup outside inline script bodies when it has text of its own (NEAR_EMPTY_WORDS visible words or more), so a site
    builder's runtime that names 'captcha' in its inline code (Wix's siteFeatures, Squarespace's captchaSettings) is content while
    a vendor's script src or widget element still counts; by its whole markup when it is near-empty, where a script then makes it an
    empty shell. A long page is read by its status, the strong markers and its title only."""
    if status in (401, 403, 429):
        return f"HTTP {status}"
    t = (title or "").lower()
    h = (html or "")
    low = h.lower()
    if not t:
        m = re.search(r"<title[^>]*>(.*?)</title>", h, re.S | re.I)
        t = re.sub(r"\s+", " ", m.group(1)).strip().lower() if m else ""
    for marker, reason in STRONG_MARKERS:
        if marker in low:
            return reason
    for marker, reason in TITLE_MARKERS:
        if marker in t:
            return reason
    if low:
        words = visible_words(h)
        if words < SHORT_PAGE_WORDS:
            near_empty = words < NEAR_EMPTY_WORDS
            read = low if near_empty else markup_without_script_bodies(low)
            for marker, reason in TITLE_MARKERS + CAPTCHA_VENDOR_MARKERS:
                if marker in read:
                    return reason
            if near_empty and "<script" in low:
                return EMPTY_SHELL
    return None


@dataclass
class PageCapture:
    url: str
    final_url: str
    title: str
    html: str
    screenshot_png: bytes | None
    status: int | None = None  # the document's HTTP status (Navigation Timing `responseStatus`); None when the page cannot tell
    elapsed_s: float = 0.0
    user_agent: str | None = None  # the browser's own User-Agent (`navigator.userAgent`), the one the request carried


Gate = Callable[[str], object]  # the checks for one URL (`HttpFetcher.gate_next`): returns to let it be requested, raises to refuse it


@functools.cache
def driver_errors() -> tuple[type[BaseException], ...]:
    """The exceptions a browser session raises when the page did not come back: selenium's WebDriverException and its
    subclasses (the page-load timeout, a net:: error page, a crashed tab). Empty without selenium, where only a FakeBrowser runs."""
    try:
        from selenium.common.exceptions import WebDriverException
    except ImportError:
        return ()
    return (WebDriverException,)


@functools.cache
def driver_timeouts() -> tuple[type[BaseException], ...]:
    """The driver errors that are a timeout (selenium's TimeoutException: the page-load timeout, a wait that ran out); empty
    without selenium."""
    try:
        from selenium.common.exceptions import TimeoutException
    except ImportError:
        return ()
    return (TimeoutException,)


def describe_driver_error(e: BaseException) -> str:
    """'<type>: <first line of the driver's message>', the way a report names a page that did not come back: selenium's own
    text adds the session info and chromedriver's stack trace."""
    msg = str(getattr(e, "msg", None) or e)
    return f"{type(e).__name__}: {next((line.strip() for line in msg.splitlines() if line.strip()), '')}"


class NoBrowser(RuntimeError):
    """No browser session could be started here: neither undetected-chromedriver nor SeleniumBase could drive a Chrome. Raised
    before anything is requested or paced; a spec run keeps every browser-route record due and names it (SCR-056)."""


class NoPage(RuntimeError):
    """The browser brought no page back: the driver raised `cause` (one of `driver_errors()`: the page-load timeout, a net::
    error page, a crashed tab) while `url` was the main-frame request out: the URL asked, or the last redirect or navigation
    the guard let through. The host of `url` is the one that did not answer, unless `held`: the guard was still holding a
    request for its checks (a pacing turn, a robots.txt read) when the driver gave up, so the time ran out with Rotorforge."""

    def __init__(self, url: str, cause: BaseException, held: bool = False) -> None:
        super().__init__(f"{url}: {describe_driver_error(cause)}")
        self.url, self.cause, self.held = url, cause, held


class BrowserSession(Protocol):
    def get(self, url: str, wait_for: str | None = None, scroll: bool = True, timeout_s: float = 45.0, gate: Gate | None = None) -> PageCapture: ...

    def close(self) -> None: ...


def same_document(a: str, b: str) -> bool:
    """True when two URLs ask for the same document: scheme and host in any case, the scheme's default port written or not, an
    empty path as '/', the fragment (never sent) ignored."""
    def key(u: str) -> tuple[str, ...]:
        p = urlsplit(u)
        scheme = p.scheme.lower()
        try:
            port = p.port
        except ValueError:
            return (u,)
        default = {"http": 80, "https": 443}.get(scheme)
        return (scheme, (p.hostname or "") + (f":{port}" if port and port != default else ""), p.path or "/", p.query)

    return key(a) == key(b)


def same_origin(a: str, b: str) -> bool:
    """True when two URLs share an origin: scheme and host in any case, and the port, the scheme's default written or not."""
    def key(u: str) -> tuple[object, ...]:
        p = urlsplit(u)
        scheme = p.scheme.lower()
        try:
            port = p.port or {"http": 80, "https": 443}.get(scheme)
        except ValueError:
            return (u,)
        return (scheme, (p.hostname or ""), port)

    return key(a) == key(b)


class DevTools(Protocol):
    """One DevTools connection: `send` writes a JSON message, `recv` returns the next one or None when none came within
    `timeout_s`, `close` ends it."""

    def send(self, message: dict) -> None: ...

    def recv(self, timeout_s: float) -> dict | None: ...

    def close(self) -> None: ...


class WebSocketDevTools:
    """`DevTools` over websocket-client (a selenium dependency) without an Origin header: Chrome refuses a DevTools websocket
    whose Origin it was not told to allow, and a client that sends none is not a web page."""

    def __init__(self, ws_url: str, timeout_s: float = 10.0) -> None:
        import websocket

        self._timeout = websocket.WebSocketTimeoutException
        self._ws = websocket.create_connection(ws_url, timeout=timeout_s, suppress_origin=True)

    def send(self, message: dict) -> None:
        self._ws.send(json.dumps(message))

    def recv(self, timeout_s: float) -> dict | None:
        self._ws.settimeout(timeout_s)
        try:
            return json.loads(self._ws.recv())
        except self._timeout:
            return None

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self._ws.close()


def devtools_address(driver) -> str:
    """The host:port of the Chrome the driver controls: its `goog:chromeOptions.debuggerAddress` (undetected-chromedriver also
    keeps it on its options). Raises when the driver names none."""
    caps = getattr(driver, "capabilities", None) or {}
    address = (caps.get("goog:chromeOptions") or {}).get("debuggerAddress") or getattr(getattr(driver, "options", None), "debugger_address", None)
    if not address:
        raise RuntimeError("the driver names no DevTools address (goog:chromeOptions.debuggerAddress)")
    return str(address)


def browser_devtools(driver, timeout_s: float = 10.0) -> DevTools:
    """A DevTools connection to the browser itself (the `webSocketDebuggerUrl` of Chrome's `/json/version` at the driver's
    address, on this machine), where a page another page opens is seen before it loads."""
    import urllib.request

    with urllib.request.urlopen(f"http://{devtools_address(driver)}/json/version", timeout=timeout_s) as r:
        ws_url = json.load(r)["webSocketDebuggerUrl"]
    return WebSocketDevTools(ws_url, timeout_s)


def page_devtools(driver, timeout_s: float = 10.0) -> tuple[DevTools, str]:
    """A DevTools connection to the page the driver controls, and that page's target id. The address is `devtools_address`;
    the page is the target whose id is the window handle (chromedriver names a window by its target id, once with a
    'CDwindow-' prefix), else the only page. The target list is read from Chrome's own DevTools port on this machine. Raises
    when there is no such page."""
    import urllib.request

    address = devtools_address(driver)
    with urllib.request.urlopen(f"http://{address}/json/list", timeout=timeout_s) as r:
        pages = [t for t in json.load(r) if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
    handle = str(driver.current_window_handle).removeprefix("CDwindow-").upper()
    target = next((t for t in pages if str(t.get("id", "")).upper() == handle), pages[0] if len(pages) == 1 else None)
    if target is None:
        raise RuntimeError(f"no page among the {len(pages)} at {address} is the window {handle}")
    return WebSocketDevTools(target["webSocketDebuggerUrl"], timeout_s), str(target["id"])


class DevToolsClient:
    """One DevTools connection answered on a thread. `command` sends a command and, with `wait_s`, waits for its reply while it
    answers the messages that come first; `handle` answers one message (each guard its own); `listen` answers messages on a
    daemon thread until `quiet`, which stops the thread once it has answered the message in hand; `lost` is told when the
    connection breaks under the thread."""

    def __init__(self, devtools: DevTools) -> None:
        self.devtools = devtools
        self._ids = itertools.count(1)
        self._send_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def handle(self, msg: dict) -> None:
        """One message that is not the reply being waited for."""

    def lost(self, e: BaseException) -> None:
        """The connection broke under the thread (`e`)."""

    def command(self, method: str, params: dict | None = None, wait_s: float | None = None) -> dict | None:
        """Send one command; with `wait_s`, wait that long for its reply (messages that come first are handled) and return its
        result. Raises on an error reply or when no reply came in time."""
        mid = next(self._ids)
        with self._send_lock:
            self.devtools.send({"id": mid, "method": method, "params": params or {}})
        if wait_s is None:
            return None
        deadline = time.monotonic() + wait_s
        while (left := deadline - time.monotonic()) > 0:
            msg = self.devtools.recv(left)
            if msg is None:
                break
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"DevTools {method}: {msg['error']}")
                return msg.get("result") or {}
            self.handle(msg)
        raise TimeoutError(f"DevTools {method}: no reply within {wait_s:g} s")

    def listen(self, name: str) -> None:
        """Answer messages on a daemon thread until `quiet`."""
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                msg = self.devtools.recv(0.2)
                if msg is not None:
                    self.handle(msg)
            except Exception as e:  # the connection broke: what the page did since cannot be vouched for
                self.lost(e)
                return

    def quiet(self) -> None:
        """Stop the thread once it has answered the message in hand (a gate may be waiting for its turn from the pacer)."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join()


def speculative(request: dict) -> bool:
    """Whether a paused request is a load the page only guesses at: its `Sec-Purpose` names prefetch or prerender (a link
    prefetch, a speculation rule's prefetch or prerender, a `<link rel=prerender>`)."""
    purpose = next((str(v) for k, v in (request.get("headers") or {}).items() if str(k).lower() == "sec-purpose"), "").lower()
    return "prefetch" in purpose or "prerender" in purpose


class PopupGuard(DevToolsClient):
    """Closes every other page that comes up while a page is guarded (SCR-049): a popup or a window a script opens, a link or a
    form that targets a new one. Each is a DevTools target of its own, out of reach of the guarded page's Fetch domain, so its
    document would go out unchecked. Chrome's browser-level auto-attach (`Target.setAutoAttach` with waitForDebuggerOnStart,
    pages only) stops each new page before its first request, and this guard closes it there (`Target.closeTarget`) without
    ever letting it run, so nothing it would have loaded is requested; a page that was open already, other than the guarded
    one, is closed the same way. `closed` lists the URL each closed page was opened for. A `<link rel=prerender>` loads in a
    context of its own that neither the page's Fetch domain nor the page auto-attach sees, and Chrome's network-prediction
    setting does not stop it: the browser's own Fetch domain, enabled here for documents, holds its request, which carries a
    `Sec-Purpose` of prefetch, and this guard fails it (listed in `speculative`) and lets every other document it holds go on
    to the checks of its own page. `refusal` is set when the connection breaks, since a page opened after that may have loaded
    unchecked. `start` enables the domain and turns the auto-attach on, waiting for Chrome's reply to each, and answers on a
    thread until `stop`, which turns both off and closes the connection."""

    AUTO_ATTACH = {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True, "filter": [{"type": "page"}]}
    PATTERNS = ({"urlPattern": "*", "resourceType": "Document", "requestStage": "Request"},)

    def __init__(self, devtools: DevTools, page_target: str) -> None:
        super().__init__(devtools)
        self.page_target = page_target
        self.closed: list[str] = []
        self.speculative: list[str] = []  # the speculative documents the browser's own Fetch domain held and failed
        self.refusal: BaseException | None = None

    def handle(self, msg: dict) -> None:
        """A document the browser's Fetch domain holds is failed when it is speculative and goes on otherwise; a page the
        auto-attach reports is closed unless it is the guarded one; any other message is ignored."""
        if msg.get("method") == "Fetch.requestPaused":
            p = msg.get("params") or {}
            request = p.get("request") or {}
            if speculative(request):
                self.speculative.append(str(request.get("url") or ""))
                self.command("Fetch.failRequest", {"requestId": p.get("requestId"), "errorReason": "BlockedByClient"})
            else:
                self.command("Fetch.continueRequest", {"requestId": p.get("requestId")})
            return
        if msg.get("method") != "Target.attachedToTarget":
            return
        info = (msg.get("params") or {}).get("targetInfo") or {}
        target = str(info.get("targetId") or "")
        if info.get("type") != "page" or not target or target.upper() == self.page_target.upper():
            return
        self.closed.append(str(info.get("url") or ""))
        self.command("Target.closeTarget", {"targetId": target})

    def lost(self, e: BaseException) -> None:
        if self.refusal is None:
            from .http import RedirectError  # http imports this module

            self.refusal = RedirectError(f"the popup guard lost its DevTools connection ({type(e).__name__}: {e}), so a page the guarded page opened since "
                                         "may have loaded unchecked; nothing it read is kept")

    def start(self, wait_s: float = 10.0) -> PopupGuard:
        self.command("Fetch.enable", {"patterns": list(self.PATTERNS)}, wait_s=wait_s)
        self.command("Target.setAutoAttach", dict(self.AUTO_ATTACH), wait_s=wait_s)
        self.listen("popup-guard")
        return self

    def stop(self, wait_s: float = 10.0) -> None:
        self.quiet()
        with contextlib.suppress(Exception):
            self.command("Target.setAutoAttach", {"autoAttach": False, "waitForDebuggerOnStart": False, "flatten": True}, wait_s=wait_s)
        with contextlib.suppress(Exception):
            self.command("Fetch.disable", wait_s=wait_s)
        self.devtools.close()


FRAME_NOT_REQUESTED = ("a frame's document is never requested: the capture is the main document's DOM, and a cross-site frame's own "
                       "navigations run in a process of its own, past the page's Fetch domain")


class NavigationGuard(DevToolsClient):
    """Holds every document request of one page until `gate` has passed it (SCR-049). The page's DevTools Fetch domain is
    enabled for documents at the request stage, so Chrome pauses each one before it is sent, with service workers bypassed so
    that none answers a navigation off the domain. The first request in the main frame for the URL asked (which the caller's
    own check has passed: `asked`, or the URL `expect` names before the caller's next navigation) goes on, once. Every other one
    in the main frame (a redirect target, a form's submission, a refresh, a script navigation) goes on only when `gate(url)`
    returns; when it raises, the request is failed as blocked by the client, so nothing is sent, and the first such refusal is
    kept in `refusal` for the session to raise in place of the page. A frame's document is failed without the gate and listed
    in `blocked_frames` (FRAME_NOT_REQUESTED): the capture is the main document's DOM, and a cross-site frame, once loaded,
    navigates itself where this domain never sees it, so no frame is loaded at all. A speculative load (a request with a
    `Sec-Purpose` of prefetch or prerender: a link prefetch, which Chrome sends as a Fetch request, or a speculation rule's) is
    failed and listed in `speculative`; every other Fetch request (the page's own fetch and XHR) goes on unchecked, as
    scripts, styles and pictures do. `current` is the main-frame request let through last, the one out while the page has not
    come back. `popups`, a `PopupGuard` on the browser, closes every page the guarded one opens before it loads. `handle`
    answers one DevTools message; `start` sets the page up and answers messages on a thread until `stop`, which disables the
    domain and returns the refusal."""

    PATTERNS = ({"urlPattern": "*", "resourceType": "Document", "requestStage": "Request"}, {"urlPattern": "*", "resourceType": "Fetch", "requestStage": "Request"})

    def __init__(self, devtools: DevTools, gate: Gate, asked: str | None, main_frame: str, popups: PopupGuard | None = None) -> None:
        super().__init__(devtools)
        self.gate, self.main_frame, self.popups = gate, main_frame, popups
        self._refusal: BaseException | None = None
        self.passed: list[str] = []  # the document requests after the URL asked that the gate let through, in order
        self.blocked_frames: list[tuple[str, str]] = []  # (url, why) of each frame document that was not requested
        self.speculative: list[str] = []  # the speculative loads (prefetch, prerender) that were not requested
        self.current: str | None = None  # the main-frame request let through last: the URL asked, then each redirect or navigation passed
        self.holding: str | None = None  # the request whose checks are running now: it is with Rotorforge, not out at a host
        self.asked: str | None = None
        self._asked_pending = False  # the main-frame request for `asked` has not come yet
        self._asked_lock = threading.Lock()
        self.expect(asked)

    @property
    def refusal(self) -> BaseException | None:
        """The first refusal in the main frame, else why the guard can no longer vouch for the page (its own connection or the
        popup guard's broke); None while every navigation passed."""
        if self._refusal is not None:
            return self._refusal
        return self.popups.refusal if self.popups is not None else None

    def expect(self, url: str | None) -> None:
        """The caller has checked `url` and is about to send the main frame there: the first request for it goes on without
        `gate`, once (a second request for it, a redirect to it or a frame's is checked like any other). None withdraws it."""
        with self._asked_lock:
            self.asked, self._asked_pending = url, url is not None

    def _is_asked(self, url: str, main: bool, redirected: bool) -> bool:
        """True, once, for the main-frame request the caller announced with `expect` (not a redirect's)."""
        with self._asked_lock:
            if main and self._asked_pending and not redirected and self.asked is not None and same_document(url, self.asked):
                self._asked_pending = False
                return True
            return False

    def _fail(self, rid: object) -> None:
        self.command("Fetch.failRequest", {"requestId": rid, "errorReason": "BlockedByClient"})

    def handle(self, msg: dict) -> None:
        """One DevTools message: a paused request goes on or is failed; any other message is ignored."""
        if msg.get("method") != "Fetch.requestPaused":
            return
        p = msg.get("params") or {}
        request = p.get("request") or {}
        rid, url = p.get("requestId"), request.get("url") or ""
        if speculative(request):  # a load the page did not ask for, only guessed at: never sent
            self.speculative.append(url)
            self._fail(rid)
            return
        if (p.get("resourceType") or "Document") != "Document":  # the page's own fetch and XHR: not a navigation
            self.command("Fetch.continueRequest", {"requestId": rid})
            return
        main = p.get("frameId") == self.main_frame
        if not main:
            self.blocked_frames.append((url, FRAME_NOT_REQUESTED))
            self._fail(rid)
            return
        if self._is_asked(url, main, bool(p.get("redirectedRequestId"))):
            self.current = url
            self.command("Fetch.continueRequest", {"requestId": rid})
            return
        self.holding = url
        try:
            self.gate(url)
        except Exception as e:  # a refusal, or the gate itself failing: either way the request is not sent
            if self._refusal is None:
                self._refusal = e
            self._fail(rid)
            return
        finally:
            self.holding = None
        self.passed.append(url)
        self.current = url
        self.command("Fetch.continueRequest", {"requestId": rid})

    def lost(self, e: BaseException) -> None:
        if self._refusal is None:
            from .http import RedirectError  # http imports this module

            self._refusal = RedirectError(f"{self.asked}: the navigation guard lost its DevTools connection ({type(e).__name__}: {e}), so the page's "
                                          "navigations since were not held for the checks; nothing it read is kept")

    def start(self, wait_s: float = 10.0) -> NavigationGuard:
        """Read the main frame's id from the page's frame tree (the target id names it when the tree cannot be read), start the
        popup guard, take the page's requests off service workers (Network.enable, then Network.setBypassServiceWorker: a worker
        a site installed in the persistent profile would otherwise answer a navigation where the Fetch domain never sees it),
        then enable the Fetch domain, waiting for Chrome's reply to each so that no page comes up and no navigation starts
        before the guard holds it, and answer messages on a thread. Raises, with the popup guard stopped and nothing requested,
        when Chrome refuses one of them or does not answer."""
        with contextlib.suppress(Exception):
            self.main_frame = (self.command("Page.getFrameTree", wait_s=wait_s) or {})["frameTree"]["frame"]["id"]
        if self.popups is not None:
            self.popups.start(wait_s)
        try:
            self.command("Network.enable", wait_s=wait_s)
            self.command("Network.setBypassServiceWorker", {"bypass": True}, wait_s=wait_s)
            self.command("Fetch.enable", {"patterns": list(self.PATTERNS)}, wait_s=wait_s)
        except Exception:
            if self.popups is not None:
                self.popups.stop(wait_s)
            raise
        self.listen("navigation-guard")
        return self

    def stop(self, wait_s: float = 10.0) -> BaseException | None:
        """Stop the thread once it has answered the message in hand (a gate may be waiting for its turn from the pacer), disable
        the Fetch domain, answering what comes before Chrome's reply, close the connection, then stop the popup guard. Returns
        `refusal`: None when every navigation passed."""
        self.quiet()
        with contextlib.suppress(Exception):
            self.command("Fetch.disable", wait_s=wait_s)
        self.devtools.close()
        if self.popups is not None:
            self.popups.stop(wait_s)
        return self.refusal


def no_speculative_loads(profile_dir: str | Path) -> None:
    """Chrome's network prediction off in the persistent profile, before Chrome starts on it: `net.network_prediction_options`
    = 2 merged into `<profile>/Default/Preferences`, where Chrome reads its settings, so a page's speculation rules prefetch and
    prerender nothing (on Chromium 157 both stopped), and no page loads where no guard holds it. A file that is not JSON is
    replaced, as Chrome would reset it; one that cannot be written raises OSError, and the session is not started."""
    path = Path(profile_dir) / "Default" / "Preferences"
    prefs: dict = {}
    with contextlib.suppress(FileNotFoundError, ValueError):
        loaded = json.loads(path.read_bytes())
        prefs = loaded if isinstance(loaded, dict) else {}
    net = prefs.get("net")
    prefs["net"] = {**(net if isinstance(net, dict) else {}), "network_prediction_options": 2}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(prefs))


def chrome_major_version(binary: str | None) -> int | None:
    """`<binary> --version` → major version, so the matching chromedriver is fetched (snap Chromium reports e.g. 'Chromium 154.0...')."""
    if not binary:
        return None
    try:
        out = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=20, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"(\d+)\.\d+\.\d+", out)
    return int(m.group(1)) if m else None


def devtools_close(address: str) -> bool:
    """Send `Browser.close` to a Chrome listening at `address` (host:port) over its DevTools websocket; True when it answered.
    Used when the driver is gone but the browser (a snap Chromium, which refuses signals) still holds the profile."""
    import json
    import urllib.request

    try:
        import websocket  # websocket-client, a selenium dependency

        with urllib.request.urlopen(f"http://{address}/json/version", timeout=5) as r:
            ws_url = json.load(r)["webSocketDebuggerUrl"]
        ws = websocket.create_connection(ws_url, timeout=10)
        ws.send(json.dumps({"id": 1, "method": "Browser.close"}))
        ws.recv()
        return True
    except Exception:
        return False


class UCSession:
    """undetected-chromedriver on the configured Chrome/Chromium with the persistent profile. Lazy import: constructing it
    without the package installed or importable raises RuntimeError with the fallback order."""

    name = "undetected-chromedriver"

    def __init__(self, settings: ScrapeSettings, headed: bool = False) -> None:
        try:
            import undetected_chromedriver as uc
        except ImportError as e:
            raise RuntimeError("undetected-chromedriver is not importable (on Python 3.12+ it needs `pip install setuptools` for distutils); fallbacks: SeleniumBase UC mode, nodriver") from e
        self.settings = settings
        Path(settings.uc_profile_dir).mkdir(parents=True, exist_ok=True)
        try:
            no_speculative_loads(settings.uc_profile_dir)
        except OSError as e:
            raise RuntimeError(f"the profile's network prediction could not be turned off ({type(e).__name__}: {e}); Chrome was not started") from e
        opts = uc.ChromeOptions()
        opts.add_argument(f"--user-data-dir={settings.uc_profile_dir}")
        opts.add_argument("--window-size=1400,1000")
        opts.add_argument("--lang=en-US")
        try:
            self.driver = uc.Chrome(options=opts, headless=not headed, browser_executable_path=settings.chrome_binary, version_main=chrome_major_version(settings.chrome_binary),
                                    use_subprocess=True, user_data_dir=str(settings.uc_profile_dir))
        except Exception as e:
            raise RuntimeError(f"undetected-chromedriver could not start Chrome ({settings.chrome_binary or 'default binary'}): {e}") from e
        self.driver.set_page_load_timeout(int(settings.timeout_s))

    def get(self, url: str, wait_for: str | None = None, scroll: bool = True, timeout_s: float = 45.0, gate: Gate | None = None) -> PageCapture:
        """The page at `url` once it has settled. With `gate`, a `NavigationGuard` on the page's DevTools holds every navigation
        after `url` (a redirect, a refresh, a script) until `gate` passes it, from the request for `url` until the page is left
        for about:blank, which stops its timers before the guard is lifted: a refused navigation is never requested and its
        refusal is raised in place of the page, even after the page has loaded; a frame's document and a speculative load are
        never requested, and a page the page opens is closed before it loads. When the guard cannot be
        set up, `RedirectError` is raised and nothing is requested. A page that never comes back (the driver raised one of
        `driver_errors()`) raises `NoPage` naming the main-frame request that was out, the URL asked or the last redirect or
        navigation the guard let through, and whether the guard was still holding a request for its checks at that moment."""
        if gate is None:
            try:
                return self._load(url, wait_for, scroll, timeout_s)
            except driver_errors() as e:
                raise NoPage(url, e) from e
        guard = self.hold(gate, url)
        try:
            page = self._load(url, wait_for, scroll, timeout_s, guard)
        except Exception as e:  # a block, a timeout, or the error page of a refused navigation: the refusal, if any, is the cause
            where, held = guard.current or url, guard.holding is not None  # as the driver gave up, before the guard is lifted
            refusal = self.release(guard)
            if refusal is not None:
                raise refusal from e
            if isinstance(e, driver_errors()):
                raise NoPage(where, e, held) from e
            raise
        refusal = self.release(guard)
        if refusal is not None:
            raise refusal
        return page

    def hold(self, gate: Gate, asked: str | None = None) -> NavigationGuard:
        """A started `NavigationGuard` on this session's page: every document request waits for `gate` from now until `release`,
        except the first main-frame request for `asked` (or for the URL `NavigationGuard.expect` names before each navigation
        the caller makes), which the caller has checked itself; its `PopupGuard`, on the browser's own DevTools connection,
        closes every page the page opens before that page loads. `get` holds one page load; the eCalc reader holds its whole
        session. RedirectError when the page's or the browser's DevTools cannot be reached; nothing has been requested then."""
        opened: list[DevTools] = []
        try:
            devtools, target = page_devtools(self.driver)
            opened.append(devtools)
            browser = browser_devtools(self.driver)
            opened.append(browser)
            return NavigationGuard(devtools, gate, asked, target, PopupGuard(browser, target)).start()
        except Exception as e:
            for connection in opened:
                connection.close()
            from .http import RedirectError  # http imports this module

            raise RedirectError(f"{asked or 'the page'}: not requested: the browser follows redirects by itself, and without its page's DevTools "
                                f"Fetch domain they cannot be held for the register and robots checks ({type(e).__name__}: {e})") from e

    def release(self, guard: NavigationGuard) -> BaseException | None:
        """Leave the page for about:blank while the guard still holds, so no timer or script of it navigates unchecked, then stop
        the guard; returns its refusal, if any."""
        with contextlib.suppress(Exception):
            self.driver.get("about:blank")
        return guard.stop()

    def _document(self) -> object:
        """A token of the document the page shows, which only a new document changes (`performance.timeOrigin`; an address a
        script rewrites with history.replaceState or pushState keeps it); None when the page cannot tell."""
        try:
            return self.driver.execute_script("return performance.timeOrigin")
        except Exception:
            return None

    def _status(self) -> int | None:
        """The document's HTTP status as Chrome records it (Navigation Timing `responseStatus`, Chrome 109 and later); None when
        the page cannot tell (the script fails, or the entry gives 0)."""
        try:
            status = self.driver.execute_script("const n = performance.getEntriesByType('navigation')[0]; return n ? n.responseStatus : null")
        except Exception:
            return None
        return int(status) if isinstance(status, int | float) and not isinstance(status, bool) and status > 0 else None

    def _user_agent(self) -> str | None:
        """The User-Agent the browser sends (`navigator.userAgent`), read once per session; None when the page cannot tell."""
        if getattr(self, "_agent", None) is None:
            try:
                agent = self.driver.execute_script("return navigator.userAgent")
            except Exception:
                return None
            self._agent = agent if isinstance(agent, str) and agent else None
        return self._agent

    def _load(self, url: str, wait_for: str | None, scroll: bool, timeout_s: float, guard: NavigationGuard | None = None) -> PageCapture:
        """`url` loaded and settled, then read: its DOM, title and screenshot, between two reads of the address it shows and of
        its document's token (`_document`), and, with `guard`, of the count of main-frame navigations it let through. When a
        navigation committed between them (another document, or another origin), what was read may be another page's, so nothing
        is kept: `RedirectError` names both addresses. Nothing is kept either when the guard let a main-frame navigation through
        in between: a page that left and came back from Chrome's back/forward cache shows its own document and token again,
        though what was read may be the other page's. An address a script rewrote in the same document is no navigation: the
        page is kept, named by the address it ended at. When the page cannot tell its document, two addresses that name different documents are taken as a
        navigation. The document's own HTTP status (`_status`) is read with it, and a block, by status (401, 403, 429) or by
        markup, raises `Blocked` naming where the page ended."""
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support import expected_conditions as ec
        from selenium.webdriver.support.ui import WebDriverWait

        t0 = time.monotonic()
        self.driver.get(url)
        wait = WebDriverWait(self.driver, timeout_s)
        if wait_for:
            with contextlib.suppress(Exception):
                wait.until(ec.presence_of_element_located((By.CSS_SELECTOR, wait_for)))
        else:
            wait.until(lambda d: d.execute_script("return document.readyState") == "complete")
            time.sleep(1.5)
        if scroll:
            height = self.driver.execute_script("return document.body ? document.body.scrollHeight : 0") or 0
            for y in range(0, int(height), 700):
                self.driver.execute_script(f"window.scrollTo(0, {y});")
                time.sleep(0.25)
            self.driver.execute_script("window.scrollTo(0, 0);")
        passed = len(guard.passed) if guard is not None else 0
        before, before_doc = self.driver.current_url, self._document()
        html = self.driver.page_source
        title = self.driver.title or ""
        status = self._status()
        shot = None
        try:
            shot = self.driver.get_screenshot_as_png()
        except Exception:
            shot = None
        after, after_doc = self.driver.current_url, self._document()
        went = guard.passed[passed:] if guard is not None else []
        if before_doc is None or after_doc is None:
            moved = not same_document(before, after)
        else:
            moved = before_doc != after_doc or not same_origin(before, after)
        if moved or went:
            from .http import RedirectError  # http imports this module

            how = f"moved from {before} to {after}" if moved else f"navigated to {went[0]} and shows {after} again"
            raise RedirectError(f"{url}: the page {how} while it was read; what was read may be either page's, so nothing is kept")
        cap = PageCapture(url, after, title, html, shot, status, time.monotonic() - t0, self._user_agent())
        reason = detect_block(status, title, html)
        if reason:
            raise Blocked(f"{url}: {reason}" + (f" at {cap.final_url}" if cap.final_url != url else ""), cap.final_url)
        return cap

    def close(self) -> None:
        """Ask Chrome to exit over DevTools (`Browser.close`) before `quit()`: a snap-confined Chromium refuses the signal that
        `quit()` falls back on, and would otherwise stay alive holding the profile lock so the next session cannot start. When
        the driver itself is gone, the same command goes straight to the browser's DevTools socket."""
        try:
            self.driver.execute_cdp_cmd("Browser.close", {})
        except Exception:
            address = getattr(getattr(self.driver, "options", None), "debugger_address", None)
            if address:
                devtools_close(address)
        with contextlib.suppress(Exception):
            self.driver.quit()


class SeleniumBaseSession:
    """Fallback 1: SeleniumBase's UC mode (same technique). Constructed only when `seleniumbase` is importable."""

    name = "seleniumbase-uc"

    def __init__(self, settings: ScrapeSettings, headed: bool = False) -> None:
        try:
            from seleniumbase import Driver
        except ImportError as e:
            raise RuntimeError("seleniumbase is not installed") from e
        try:
            Path(settings.uc_profile_dir).mkdir(parents=True, exist_ok=True)
            no_speculative_loads(settings.uc_profile_dir)
        except OSError as e:
            raise RuntimeError(f"the profile's network prediction could not be turned off ({type(e).__name__}: {e}); Chrome was not started") from e
        try:
            self.driver = Driver(uc=True, headless=not headed, user_data_dir=str(settings.uc_profile_dir), binary_location=settings.chrome_binary)
        except Exception as e:
            raise RuntimeError(f"seleniumbase could not start Chrome: {e}") from e
        self._uc = UCSession.__new__(UCSession)
        self._uc.driver = self.driver
        self._uc.settings = settings

    def get(self, url: str, wait_for: str | None = None, scroll: bool = True, timeout_s: float = 45.0, gate: Gate | None = None) -> PageCapture:
        return UCSession.get(self._uc, url, wait_for, scroll, timeout_s, gate)

    def hold(self, gate: Gate, asked: str | None = None) -> NavigationGuard:
        return UCSession.hold(self._uc, gate, asked)

    def release(self, guard: NavigationGuard) -> BaseException | None:
        return UCSession.release(self._uc, guard)

    def close(self) -> None:
        UCSession.close(self._uc)


class FakeBrowser:
    """Saved pages for tests: `pages[url] = (html, title, status)`; `redirects[url] = target` sends a navigation on, as a server's
    redirect or a page's script would. With `gate`, each navigation after the URL asked passes it before it is made (and listed
    in `visited`), as the guard holds Chrome's; a refusal propagates. The same block detection as the real sessions."""

    name = "fake"

    def __init__(self, pages: dict[str, tuple[str, str, int | None]], redirects: dict[str, str] | None = None, user_agent: str | None = "FakeBrowser (synthetic)") -> None:
        self.pages = pages
        self.redirects = dict(redirects or {})
        self.visited: list[str] = []
        self.user_agent = user_agent

    def get(self, url: str, wait_for: str | None = None, scroll: bool = True, timeout_s: float = 45.0, gate: Gate | None = None) -> PageCapture:
        self.visited.append(url)
        current, seen = url, {url}
        while current in self.redirects:
            current = self.redirects[current]
            if current in seen:
                raise RuntimeError(f"{url}: the saved redirects loop at {current}")
            if gate is not None:
                gate(current)
            seen.add(current)
            self.visited.append(current)
        if current not in self.pages:
            raise KeyError(f"no saved page for {current}")
        html, title, status = self.pages[current]
        reason = detect_block(status, title, html)
        if reason:
            raise Blocked(f"{url}: {reason}" + (f" at {current}" if current != url else ""), current)
        return PageCapture(url, current, title, html, None, status, user_agent=self.user_agent)

    def close(self) -> None:
        return None


def make_browser(settings: ScrapeSettings, headed: bool = False) -> BrowserSession:
    """UC first, then SeleniumBase UC mode, then nodriver; the error names what to install when none works."""
    errors: list[str] = []
    for cls in (UCSession, SeleniumBaseSession):
        try:
            return cls(settings, headed=headed)
        except RuntimeError as e:
            errors.append(f"{cls.name}: {e}")
    raise NoBrowser("no browser session could be started; " + "; ".join(errors) + "; nodriver is the third option (pip install nodriver; not wired yet)")
