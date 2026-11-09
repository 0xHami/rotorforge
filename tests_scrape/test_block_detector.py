"""Package block-detector (SCR-050): `browser.detect_block` reads a short page that has text of its own by that text and its markup
outside inline script bodies, not by the code of its inline scripts. Every Wix page names 'captcha' among its runtime's siteFeatures
inside an inline script, and every Squarespace page names captchaSettings in its inline context, so HDZero's home page (179 visible
words, under the 200-word short-page threshold) read as a CAPTCHA and its host would have been stopped for a challenge it never
served. A CAPTCHA vendor's script src or widget element is markup and still counts; a near-empty page (under 15 visible words, the
empty-shell rule's bound) keeps the full-markup reading and the empty-shell rule; a long page and the strong markers are read as before.

Saved inputs: the pages below are synthetic and name no real page. HDZero's home page is not among the fixtures: the
tests_scrape/fixtures/hd-zero.com/ folder keeps robots.txt and terms passages only, because HDZero's terms prohibit copying, so the
test on that page runs on its capture where the machine holds it (catalog_data/raw/www.hd-zero.com, git-ignored; RAW_DIR names the
raw folder from a worktree) and is skipped elsewhere. No test opens the network."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from rotorforge_scrape.access import Register
from rotorforge_scrape.browser import (
    EMPTY_SHELL,
    NEAR_EMPTY_WORDS,
    SHORT_PAGE_WORDS,
    Blocked,
    FakeBrowser,
    detect_block,
    markup_without_script_bodies,
    visible_words,
)
from rotorforge_scrape.capture import CaptureStore
from rotorforge_scrape.http import HttpFetcher
from rotorforge_scrape.pacing import Pacer
from rotorforge_scrape.robots import RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FakeClock, FakeSession, settings_for

TITLE = "A synthetic page"
# the page's own text: 33 visible words, so it is short and has text of its own
TEXT = (f"<h1>{TITLE}</h1><p>A page built for this test only. It shows a heading, a paragraph and a short list, and names no part, "
        "product or maker.</p><ul><li>First plain item</li><li>Second plain item</li></ul>")
# a site builder's runtime in inline code: a JSON data block whose feature list names 'captcha' after a quoted, escaped script tag
# (as Wix's viewer model carries one), and an inline context that names captchaSettings and a reCAPTCHA site key (as Squarespace's does)
RUNTIME = ('<script type="application/json" id="runtime-model">{"embeds":"<script type=\'text\\/javascript\' src=\'https:\\/\\/widget.example\\/w.js\'>'
           '<\\/script>","siteFeatures":["featureOne","captcha","featureTwo"]}</script>'
           '<script>window.context = {"captchaSettings": {"enabledForForms": false}, "recaptchaEnterpriseContext": {"siteKey": "synthetic"}};</script>')
SITE_KEY = 'data-sitekey="synthetic-key"'


def page(head: str = "", body: str = "", text: str = TEXT, title: str = TITLE, runtime: str = RUNTIME) -> str:
    """A synthetic page: the title, the runtime's inline code and `head` in the head; the text, `body` and one inline call in the body."""
    return (f"<!doctype html><html><head><title>{title}</title>{runtime}{head}</head>"
            f"<body>{text}{body}<script>window.render && window.render();</script></body></html>")


def words(n: int, first: tuple[str, ...] = ()) -> str:
    """A paragraph of exactly n visible words, opening with `first`."""
    return "<p>" + " ".join([*first, *(f"word{i}" for i in range(n - len(first)))]) + "</p>"


def has_text_of_its_own(markup: str) -> bool:
    return NEAR_EMPTY_WORDS <= visible_words(markup) < SHORT_PAGE_WORDS


# a CAPTCHA vendor named in a page's markup: in its text, as a widget element or as a script src
VENDOR_MARKUP = (
    ("body", "<p>Please complete the CAPTCHA to continue.</p>", "CAPTCHA"),
    ("body", f'<div class="g-recaptcha" {SITE_KEY}></div>', "CAPTCHA"),
    ("head", '<script src="https://www.google.com/recaptcha/api.js" async defer></script>', "CAPTCHA"),
    ("body", f'<div class="h-captcha" {SITE_KEY}></div>', "CAPTCHA"),
    ("head", '<script src="https://js.hcaptcha.com/1/api.js" async defer></script>', "CAPTCHA"),
    ("head", '<script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>', "CAPTCHA (Cloudflare Turnstile)"),
    ("body", f'<div class="cf-turnstile" {SITE_KEY}></div>', "CAPTCHA (Cloudflare Turnstile)"),
    ("head", '<script src="/cdn-cgi/challenge-platform/h/b/orchestrate/chl_page/v1?ray=synthetic"></script>', "challenge interstitial"),
)
URL = "https://www.kdedirect.com/pages/synthetic"  # a host the register permits; the bodies are the synthetic pages above
HOST = "www.kdedirect.com"


def fetcher(tmp_path: Path, session: FakeSession) -> HttpFetcher:
    s = settings_for(tmp_path)
    rc = RobotsCache(None)
    clock = FakeClock()
    return HttpFetcher(s, CaptureStore(s.raw_dir), Pacer(s, rc, clock=clock, sleep=clock.sleep), rc, Register(), session)


def test_a_short_page_whose_only_captcha_is_inline_script_code_is_content():
    markup = page()
    assert has_text_of_its_own(markup) and visible_words(markup) == 33
    assert markup.lower().count("captcha") == 3 and "captcha" not in markup_without_script_bodies(markup.lower())
    assert detect_block(200, None, markup) is None  # HttpFetcher's call: the title is read from the markup
    assert detect_block(None, TITLE, markup) is None  # the browser's call, with the driver's title
    assert FakeBrowser({URL: (markup, TITLE, 200)}).get(URL).html == markup


@pytest.mark.parametrize(("where", "markup", "reason"), VENDOR_MARKUP)
def test_the_same_page_with_captcha_in_its_text_a_vendor_widget_or_a_vendor_script_src_reads_captcha(where, markup, reason):
    blocked = page(head=markup) if where == "head" else page(body=markup)
    assert has_text_of_its_own(blocked)
    assert detect_block(200, None, blocked) == reason and detect_block(None, TITLE, blocked) == reason
    with pytest.raises(Blocked, match=re.escape(reason)):
        FakeBrowser({URL: (blocked, TITLE, 200)}).get(URL)


def test_on_a_page_with_text_inline_code_is_not_read_but_the_strong_markers_and_the_title_are():
    """The challenge words and a vendor's script URL are read in the page's text and markup only: inline code that holds them as
    strings, or loads the vendor's script itself, leaves the page content. The strong markers are read anywhere, inline code
    included, and the title markers in the title, as before."""
    loader = ("<script>var s = document.createElement('script'); s.src = 'https://www.google.com/recaptcha/api.js'; document.head.appendChild(s);"
              " var t = 'https://challenges.cloudflare.com/turnstile/v0/api.js';</script>")
    messages = '<script>var messages = {"denied": "Access denied", "check": "Verify you are human", "busy": "Unusual traffic"};</script>'
    for head in (loader, messages):
        assert has_text_of_its_own(page(head=head)) and detect_block(200, None, page(head=head)) is None
    assert detect_block(200, None, page(body="<p>Verify you are human to continue.</p>")) == "human verification challenge"
    assert detect_block(200, None, page(body="<p>Access denied.</p>")) == "access denied"
    assert detect_block(200, None, page(head="<script>window._cf_chl_opt = {cType: 'managed'};</script>")) == "challenge interstitial"
    assert detect_block(200, None, page(head="<script>var dd = {'host': 'geo.captcha-delivery.com'};</script>")) == "CAPTCHA (bot management)"
    assert detect_block(200, None, page(title="Just a moment...")) == "challenge interstitial"
    assert detect_block(200, "Access Denied", page()) == "access denied"
    assert detect_block(403, None, page()) == "HTTP 403"


def test_a_near_empty_page_keeps_the_full_markup_reading_and_the_empty_shell_rule():
    """Under NEAR_EMPTY_WORDS visible words a page has no text of its own to be read by: its whole markup is read, inline code
    included, and a script with no marker makes it an empty shell. The bound is the empty-shell rule's."""
    loading = "<p>Loading the page</p>"
    near_empty = page(text=loading)
    assert visible_words(near_empty) == 3 and detect_block(200, None, near_empty) == "CAPTCHA"
    assert detect_block(200, None, page(text=loading, runtime="")) == EMPTY_SHELL
    assert detect_block(200, None, "<html><head><title>Not found</title></head><body><p>Page not found</p></body></html>") is None
    turnstile = '<script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>'
    assert detect_block(200, None, page(text=loading, runtime="", head=turnstile)) == "CAPTCHA (Cloudflare Turnstile)"
    assert NEAR_EMPTY_WORDS == 15
    under, at = page(text=words(NEAR_EMPTY_WORDS - 1)), page(text=words(NEAR_EMPTY_WORDS))
    assert visible_words(under) == NEAR_EMPTY_WORDS - 1 and detect_block(200, None, under) == "CAPTCHA"
    assert visible_words(at) == NEAR_EMPTY_WORDS and detect_block(200, None, at) is None


def test_a_long_page_is_read_as_before():
    """From SHORT_PAGE_WORDS visible words on, a page is read by its status, the strong markers and its title only: the word in its
    text and a vendor's widget or script src leave it content (a shop page with a protected contact form), a strong marker in its
    inline code does not."""
    vendors = "".join(m for _, m, r in VENDOR_MARKUP if r != "challenge interstitial")
    long_page = page(text=words(SHORT_PAGE_WORDS), body=vendors)
    assert visible_words(long_page) >= SHORT_PAGE_WORDS and detect_block(200, None, long_page) is None
    assert detect_block(200, None, page(text=words(SHORT_PAGE_WORDS), head="<script>window._cf_chl_opt = {};</script>")) == "challenge interstitial"
    asks = ("Complete", "the", "CAPTCHA")
    short, long_ = page(text=words(SHORT_PAGE_WORDS - 1, asks)), page(text=words(SHORT_PAGE_WORDS, asks))
    assert visible_words(short) == SHORT_PAGE_WORDS - 1 and detect_block(200, None, short) == "CAPTCHA"
    assert visible_words(long_) == SHORT_PAGE_WORDS and detect_block(200, None, long_) is None


def test_a_script_body_ends_where_a_browser_ends_it():
    """Every script body is dropped and its tags kept: a quoted, escaped script tag inside the code does not end it, the first
    </script does (in any case, with or without a space), and a script left open runs to the end of the document."""
    data = ('<script type="application/json">{"a":"<script type=\'text\\/javascript\' src=\'x\'>","b":"captcha <\\/script>"}</script>'
            f'<div class="g-recaptcha" {SITE_KEY}></div>')
    assert markup_without_script_bodies(data) == f'<script type="application/json"></script><div class="g-recaptcha" {SITE_KEY}></div>'
    assert markup_without_script_bodies("<p>a</p><SCRIPT>captcha()</SCRIPT ><p>b</p><script>captcha()</script>") == "<p>a</p><SCRIPT></SCRIPT ><p>b</p><script></script>"
    assert markup_without_script_bodies("<p>a</p><script>captcha(") == "<p>a</p><script>"
    src = '<script src="https://www.google.com/recaptcha/api.js" async defer></script><p>scripted text</p>'
    assert markup_without_script_bodies(src) == src


def test_the_fetcher_files_such_a_page_and_keeps_the_host_open_while_a_vendor_widget_still_stops_it(tmp_path):
    """The symptom on HDZero's host: the fetcher stopped the host for a page whose only 'captcha' was runtime code. Now the page
    is filed as content with no block mark and the host stays open; the same page with a reCAPTCHA widget stops the host and is
    kept as evidence."""
    sess = FakeSession()
    sess.add(URL, 200, page())
    sess.add(URL + "-widget", 200, page(body=f'<div class="g-recaptcha" {SITE_KEY}></div>'))
    f = fetcher(tmp_path, sess)
    r = f.fetch(URL)
    assert r.status == 200 and r.capture is not None and not f.pacer.state(HOST).blocked
    assert ["x-rotorforge-blocked" in row["headers"] for row in f.store.index(HOST)] == [False]
    with pytest.raises(Blocked, match="CAPTCHA"):
        f.fetch(URL + "-widget")
    assert f.pacer.state(HOST).blocked_reason == "CAPTCHA"
    assert [row["headers"].get("x-rotorforge-blocked") for row in f.store.index(HOST)] == [None, "CAPTCHA"]


# HDZero's home page as CaptureStore filed it on 2026-11-07 (its name is its sha256)
HOME_SHA = "29a4e52e389c7bc4c5aecb4bf5f5567120b4d0dfa710a0a43ddb9afd2b93f87b"


def hdzero_captures() -> Path | None:
    """The folder that holds the home page's capture and its index on this machine (RAW_DIR, else the repository's raw store), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / "www.hd-zero.com"
        if (folder / f"{HOME_SHA}.html").is_file() and (folder / "index.jsonl").is_file():
            return folder
    return None


CAPTURES = hdzero_captures()


@pytest.mark.skipif(CAPTURES is None, reason="the capture of 2026-11-07 lives under catalog_data/raw/www.hd-zero.com (git-ignored) on the machine that read it")
def test_the_saved_hdzero_home_page_reads_as_content():
    """On the capture itself: the detector of the read marked it 'CAPTCHA' on its index row; it has 179 visible words, text of its
    own under the short-page threshold, and 'captcha' twice, both inside inline script bodies, so it now reads as content by either
    call. Nothing of the page is kept in the repository."""
    assert CAPTURES is not None
    raw = (CAPTURES / f"{HOME_SHA}.html").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == HOME_SHA
    row = next(r for r in map(json.loads, (CAPTURES / "index.jsonl").read_text().splitlines()) if r["sha256"] == HOME_SHA)
    assert (row["url"], row["status"], row["headers"].get("x-rotorforge-blocked")) == ("https://www.hd-zero.com/", 200, "CAPTCHA")
    home = raw.decode("utf-8")
    assert visible_words(home) == 179 and has_text_of_its_own(home)
    assert home.lower().count("captcha") == 2 and "captcha" not in markup_without_script_bodies(home.lower())
    assert detect_block(row["status"], None, home) is None and detect_block(None, None, home) is None
