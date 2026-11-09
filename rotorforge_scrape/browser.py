"""Browser sessions (SCR-005): undetected-chromedriver on a real Chrome/Chromium with a persistent profile, behind an interface
an adapter never bypasses. `get(url, wait_for)` waits for a selector or a settled document, scrolls to trigger lazy tables,
and returns the final DOM with a screenshot; `detect_block` recognises challenge and interstitial pages so pacing can stop
the host (a block is stopped, never fought). Fallbacks behind the same interface when UC cannot drive the installed Chrome:
SeleniumBase's UC mode, then nodriver (docs/ACQUISITION.md). Playwright is for UI tests, never here."""
from __future__ import annotations

import contextlib
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .settings import ScrapeSettings


class Blocked(RuntimeError):
    """The page is a challenge, a CAPTCHA, an access-denied interstitial or an empty shell: stop the host, keep the screenshot."""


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
    status: int | None = None
    elapsed_s: float = 0.0


class BrowserSession(Protocol):
    def get(self, url: str, wait_for: str | None = None, scroll: bool = True, timeout_s: float = 45.0) -> PageCapture: ...

    def close(self) -> None: ...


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

    def get(self, url: str, wait_for: str | None = None, scroll: bool = True, timeout_s: float = 45.0) -> PageCapture:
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
        html = self.driver.page_source
        title = self.driver.title or ""
        shot = None
        try:
            shot = self.driver.get_screenshot_as_png()
        except Exception:
            shot = None
        cap = PageCapture(url, self.driver.current_url, title, html, shot, None, time.monotonic() - t0)
        reason = detect_block(None, title, html)
        if reason:
            raise Blocked(f"{url}: {reason}")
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
            self.driver = Driver(uc=True, headless=not headed, user_data_dir=str(settings.uc_profile_dir), binary_location=settings.chrome_binary)
        except Exception as e:
            raise RuntimeError(f"seleniumbase could not start Chrome: {e}") from e
        self._uc = UCSession.__new__(UCSession)
        self._uc.driver = self.driver
        self._uc.settings = settings

    def get(self, url: str, wait_for: str | None = None, scroll: bool = True, timeout_s: float = 45.0) -> PageCapture:
        return UCSession.get(self._uc, url, wait_for, scroll, timeout_s)

    def close(self) -> None:
        UCSession.close(self._uc)


class FakeBrowser:
    """Saved pages for tests: `pages[url] = (html, title, status)`; the same block detection as the real sessions."""

    name = "fake"

    def __init__(self, pages: dict[str, tuple[str, str, int | None]]) -> None:
        self.pages = pages
        self.visited: list[str] = []

    def get(self, url: str, wait_for: str | None = None, scroll: bool = True, timeout_s: float = 45.0) -> PageCapture:
        self.visited.append(url)
        if url not in self.pages:
            raise KeyError(f"no saved page for {url}")
        html, title, status = self.pages[url]
        reason = detect_block(status, title, html)
        if reason:
            raise Blocked(f"{url}: {reason}")
        return PageCapture(url, url, title, html, None, status)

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
    raise RuntimeError("no browser session could be started; " + "; ".join(errors) + "; nodriver is the third option (pip install nodriver; not wired yet)")
