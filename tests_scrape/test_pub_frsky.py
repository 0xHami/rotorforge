"""Package pub-frsky: FrSky (frsky-rc.com) is a placeholder adapter. Its robots.txt was read on both hosts, one plain GET each and
neither redirected (https://frsky-rc.com/robots.txt at 2026-11-09 03:09 UTC, https://www.frsky-rc.com/robots.txt at 03:10 UTC), the
only two requests made to the site: the same 26 bytes on both, 'User-agent: *' and 'Disallow: /'. Every agent, Rotorforge included,
is disallowed from every path. robots.txt is honoured unless the owner records an exception (docs/ACQUISITION.md), so neither the
home page nor the page that would hold the terms was fetched: the register row says terms `unknown` and robots `disallowed`, the
adapter has no seeds and names no part, discovery never fetches, and the register refuses the host (and any subdomain, which
inherits the row) before any request. Settled terms alone would not open it: the fetcher still refuses what robots.txt disallows
until the owner records a robots_override (docs/TODO.md GAT-014).

Saved input: robots.txt, whole and byte for byte (tests_scrape/fixtures/frsky-rc.com/robots.txt; the www host served the same
bytes). No page of FrSky is kept or copied here: our agent may read none. The texts, addresses, sitemap and page behind the naming
and open-gate tests are synthetic, generic words typed here, none read from FrSky's site and no FrSky product named. The test
marked `on_the_captures` checks the two captures' own records (name, URL, time, status, headers) on the machine that holds them
(catalog_data/raw/frsky-rc.com and catalog_data/raw/www.frsky-rc.com, git-ignored); elsewhere it is skipped, and no other test
depends on it. No test opens the network or starts a browser."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from rotorforge_engine.schema.components import Category
from rotorforge_scrape import jobs
from rotorforge_scrape.access import AccessDenied, Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.base import SourceAdapter
from rotorforge_scrape.adapters.manufacturers.frsky import FRSKY
from rotorforge_scrape.browser import detect_block
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 9, 4, 0, tzinfo=UTC)
SITE = "https://www.frsky-rc.com/"
BARE = "https://frsky-rc.com/"
ROBOTS_URLS = (BARE + "robots.txt", SITE + "robots.txt")
ROBOTS = ("frsky-rc.com", "robots.txt")
ROBOTS_LINES = ["User-agent: *", "Disallow: /"]
# synthetic addresses on the site's hosts, chosen here: no FrSky page, product or URL shape is known, since none may be read
PAGE = SITE + "a-product/"
FILE = SITE + "a-manual.pdf"
SUBDOMAIN = "https://sub.frsky-rc.com/a-page"
SITEMAP = SITE + "sitemap.xml"  # the conventional address, the open-gate test's own choice: robots.txt names no sitemap

# the two captures of 2026-11-09, one per host, the same body filed under its sha256 by CaptureStore: the URL asked, the time of
# the read and the server's Date header
ROBOTS_SHA = "331ea9090db0c9f6f597bd9840fd5b171830f6e0b3ba1cb24dfa91f0c95aedc1"
READS = {"frsky-rc.com": (BARE + "robots.txt", "2026-11-09T03:09:38+00:00", "Mon, 09 Nov 2026 03:09:38 GMT"),
         "www.frsky-rc.com": (SITE + "robots.txt", "2026-11-09T03:10:27+00:00", "Mon, 09 Nov 2026 03:10:28 GMT")}
LAST_MODIFIED = "Mon, 21 Apr 2025 05:22:18 GMT"
ETAG = '"6805d60a-1a"'


def captures_root() -> Path | None:
    """The raw folder that holds both captures on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        if all((raw / host / f"{ROBOTS_SHA}.txt").is_file() and (raw / host / "index.jsonl").is_file() for host in READS):
            return raw
    return None


CAPTURES = captures_root()
on_the_captures = pytest.mark.skipif(CAPTURES is None, reason="the captures of 2026-11-09 live under catalog_data/raw/frsky-rc.com and www.frsky-rc.com (git-ignored) on the machine that read them")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def robots_texts() -> dict[str, str]:
    """The saved file for both hosts: each host served it from its own robots.txt, unredirected, byte for byte the same."""
    text = fixture_text(*ROBOTS)
    return {"frsky-rc.com": text, "www.frsky-rc.com": text}


def register_copy(tmp_path: Path, *, override: bool = False, robots_override: bool = False) -> Path:
    """A temporary copy of the register whose frsky-rc.com row carries a synthetic owner override (the terms settled) and, when asked,
    a synthetic robots_override: the gate opened for one test only."""
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    for r in data["hosts"]:
        if r["host"] == "frsky-rc.com":
            if override:
                r["override"] = {"by": "test", "date": "2026-11-09", "reason": "synthetic: the terms settled for this test only"}
            if robots_override:
                r["robots_override"] = {"by": "test", "date": "2026-11-09", "reason": "synthetic: robots.txt overridden for this test only"}
    path = tmp_path / "access_register.json"
    path.write_text(json.dumps(data))
    return path


def synthetic_sitemap() -> str:
    """A sitemap on the site's host: two pages and one file, none of them a FrSky page or product."""
    locs = (PAGE, SITE + "a-category/", FILE)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"<url><loc>{u}</loc></url>\n" for u in locs) + "</urlset>\n")


def synthetic_page() -> str:
    """A product page whose JSON-LD Product names the brand, a generic title and a SKU, with a one-row table and enough visible text to
    read as content (a page of script and under 15 words is a JavaScript shell to the block detector): still no rule names it."""
    ld = {"@context": "https://schema.org", "@type": "Product", "name": "Long Range Receiver", "sku": "A-SKU", "brand": {"@type": "Brand", "name": "FrSky"}, "url": PAGE}
    return (f'<!doctype html><html><head><title>Long Range Receiver</title><script type="application/ld+json">{json.dumps(ld)}</script></head>'
            "<body><h1>Long Range Receiver</h1><p>A synthetic page built for this test. It has the shape of a product page, with a "
            "title, a brand and a stock keeping unit, and it names no product of any maker.</p>"
            "<table><tr><th>Weight</th><td>1 g</td></tr></table></body></html>")


def discover_with_the_gate_open(rt) -> dict:
    saved = FRSKY.status, FRSKY.seeds
    try:
        FRSKY.status, FRSKY.seeds = "built", (SITEMAP,)
        return jobs.discover("frsky", rt=rt)
    finally:
        FRSKY.status, FRSKY.seeds = saved


# ---------------------------------------------------------------- the adapter and its register row

def test_frsky_is_a_registered_placeholder_without_seeds():
    a = FRSKY
    assert REGISTRY["frsky"] is a and a in adapters(kind="manufacturer", status="placeholder") and a not in adapters(status="built")
    assert a.status == "placeholder" and a.seeds == () and a.hosts == ("frsky-rc.com",) and a.file_hosts == () and a.product_url_patterns == ()
    assert (a.publisher, a.brand, a.kind, a.platform, a.route.value, a.licence.value) == ("FrSky", "FrSky", "manufacturer", "custom", "http", "unknown")
    assert "'User-agent: *' with 'Disallow: /'" in a.note and "GAT-014" in a.note and "no part is named" in a.note and a.describe()["status"] == "placeholder"
    assert a.extra == {"robots_urls": ROBOTS_URLS} and "seed_when_permitted" not in a.extra  # robots.txt names no sitemap: no seed is known
    assert adapter_for_url(PAGE) is a and adapter_for_url(BARE) is a and adapter_for_url(SUBDOMAIN) is a
    assert {x.name for x in adapters_for_host("www.frsky-rc.com")} == {x.name for x in adapters_for_host("frsky-rc.com")} == {"frsky"}


def test_the_register_row_records_robots_and_refuses_the_host_before_any_fetch():
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    assert [r["host"] for r in data["hosts"]].count("frsky-rc.com") == 1
    reg = Register()
    row = reg.rule_for_host("www.frsky-rc.com")
    assert row is not None and row is reg.rule_for_host("frsky-rc.com") and row.host == "frsky-rc.com"
    assert (row.publisher, row.publisher_class) == ("FrSky", "manufacturer")
    # the terms were not read, so no date of reading: the robots reads are dated in the note
    assert (row.terms.value, row.cost.value, row.robots.value, row.access.value, row.licence.value, row.read_on) == (
        "unknown", "free", "disallowed", "http", "unknown", None)
    assert "2026-11-09 03:09 UTC" in row.note and "03:10 UTC" in row.note and "GAT-014" in row.note
    assert row.override is None and reg.robots_override("frsky-rc.com") is None and reg.robots_override("www.frsky-rc.com") is None
    assert all(r.host != "frsky-rc.com" for r in reg.paid_rows())  # free: never flagged as paid
    # every address is refused before a request: both hosts, pages, a file, the conventional sitemap address, and a subdomain, which inherits the row
    for url in (SITE, BARE, PAGE, FILE, SITEMAP, BARE + "a-product/", SUBDOMAIN):
        with pytest.raises(AccessDenied, match="terms not read yet"):
            reg.check(url)
    assert all(reg.rule_for_host(h) is not None for h in FRSKY.hosts + FRSKY.file_hosts)  # the registry rule: every host of an adapter has its row


def test_the_register_note_and_the_adapter_quote_the_saved_robots_file():
    """The verdict rests on the saved file, not on the note: the two lines the note quotes are the whole file, its size is the
    note's, and what the note says the file lacks (a sitemap, a Crawl-delay) is absent from it, as is any Allow rule."""
    text = fixture_text(*ROBOTS)
    lines = text.splitlines()
    note = Register().rule_for_host("frsky-rc.com").note
    assert lines == ROBOTS_LINES and text == "User-agent: *\nDisallow: /\n"
    assert "two lines, 'User-agent: *' and 'Disallow: /'" in note and "26 bytes" in note and len(fixture_bytes(*ROBOTS)) == 26
    assert all(u in note for u in ROBOTS_URLS) and "neither redirected" in note and "the same sha256" in note
    assert not any(x.lower().startswith(("sitemap", "crawl-delay", "allow")) for x in lines)
    assert "names no sitemap" in note and "no Crawl-delay" in note
    assert f"'Last-Modified: {LAST_MODIFIED}'" in note and f"'ETag: {ETAG}'" in note  # checked against the captures below, where they exist
    assert "'User-agent: *' with 'Disallow: /'" in FRSKY.note and "the same 26 bytes on both" in FRSKY.note
    assert all(u in note for u in FRSKY.extra["robots_urls"])  # the adapter's two files are the two the note dates


def test_the_robots_fixture_is_the_whole_capture():
    """Byte for byte the body CaptureStore filed for both reads: its sha256 is the captures' name."""
    body = fixture_bytes(*ROBOTS)
    assert hashlib.sha256(body).hexdigest() == ROBOTS_SHA and body == b"User-agent: *\nDisallow: /\n"


def test_robots_fixture_matches_the_register_claim():
    """The row says robots 'disallowed': the file holds one group, '*', so our token falls under it, and its one rule disallows every
    path on both hosts, the home page, any page (the one that would hold the terms among them), any file, any query and the
    conventional sitemap address included. Nothing is allowed, the file names no sitemap and sets no crawl delay."""
    robots = Robots.parse(fixture_text(*ROBOTS))
    assert [g.agents for g in robots.groups] == [["*"]] and robots.group_for("Rotorforge").agents == ["*"] and robots.sitemaps == []
    rc = RobotsCache(None)
    for host, body in robots_texts().items():
        rc.load_text(host, body)
    for base in (SITE, BARE):
        for u in (base, base + "a-product/", base + "a-page", base + "a-manual.pdf", base + "sitemap.xml", base + "wp-content/a.pdf", base + "?s=receiver",
                  base + "a-category/?page=2"):
            assert not rc.allowed(u) and rc.verdict(u).value == "disallowed", u
    for host in robots_texts():
        assert rc.sitemaps(host) == [] and rc.crawl_delay(host) is None
    assert rc.verdict(SITE).value == rc.verdict(BARE).value == Register().rule_for_host("frsky-rc.com").robots.value == "disallowed"
    for agent in ("Googlebot", "Bingbot", "ClaudeBot", "GPTBot"):  # no agent is exempt: every name falls under the one '*' group
        assert robots.group_for(agent).agents == ["*"] and not robots.allowed(SITE, agent), agent


# ---------------------------------------------------------------- the holds: nothing named, nothing fetched

def test_the_placeholder_names_no_part():
    """Our agent may read no page of the site, so no rule names a part: any text, URL, SKU or URL slug gives no category and no MPN,
    and no URL is a product URL. The texts are the schema's own category names, alone and in pairs, and generic radio-gear words
    typed here, among them the shapes the shared keyword guess files wrongly: a receiver's antenna as a receiver, a telescopic
    antenna as an ESC (the keyword inside the word), a voltage or current sensor as a battery or an ESC, a speed sensor as a motor or
    a propeller, a handset's battery as a flight pack and a servo motor as a motor. None was read from FrSky's site."""
    names = [c.value.replace("_", " ") for c in Category]
    misfiled = {"Receiver Antenna": "receiver", "Antenna for Receiver": "receiver", "Telescopic Antenna": "esc", "Battery Voltage Sensor": "battery",
                "Current Sensor for ESC": "esc", "Motor RPM Sensor": "motor", "Propeller RPM Sensor": "propeller", "Transmitter Battery": "battery",
                "Brushless Servo Motor": "motor"}
    texts = [*names, *(f"{a} {b}" for a in names for b in names if a != b), *misfiled,
             "Radio Transmitter", "Radio Handset", "Transmitter Module", "2.4GHz Receiver", "900MHz Receiver", "Long Range Receiver",
             "Telemetry Receiver", "Redundancy Receiver", "Dipole Antenna", "Patch Antenna", "Variometer Sensor", "GPS Receiver", "Servo"]
    for t in texts:
        page = SITE + slug(t) + "/"
        for args in ((None, t), (None, None, t), (page,), (page, t, t, (t,))):
            assert FRSKY.category_of(*args) is None, args
        assert FRSKY.mpn_of(t) is None and FRSKY.mpn_of(t, t, slug(t)) is None and FRSKY.mpn_of(None, None, page) is None, t
    urls = (SITE, BARE, SITEMAP, PAGE, PAGE + "?a=1", PAGE + "#a", BARE + "a-product/", SITE + "a-category/", FILE, SUBDOMAIN, "https://other.example/a-product/")
    assert not any(FRSKY.is_product_url(u) for u in urls)
    for u in urls:
        assert FRSKY.category_of(u) is None and FRSKY.mpn_of(None, None, u) is None, u
    # what the overrides replace: the shared keyword guess and the shared MPN default name such texts
    assert {t: SourceAdapter.category_of(FRSKY, None, None, t) for t in misfiled} == misfiled
    assert SourceAdapter.mpn_of(FRSKY, "A Product", "SKU-1", "a-product") == "SKU-1"
    # nor does a page's own JSON-LD name it: the brand agrees, so nothing is held for another maker, and nothing is named
    assert FRSKY.name_from_page(synthetic_page(), PAGE) == {"title": "Long Range Receiver", "category": None, "mpn": None, "named_by": {}, "held": None}


def test_discovery_skips_the_placeholder_and_a_filed_record_is_refused_without_a_request(tmp_path):
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots_texts())
    rep = jobs.discover("frsky", rt=rt)
    assert rep["added"] == 0 and rep["errors"] == [] and "placeholder" in rep["skipped"] and FRSKY.note in rep["skipped"]
    # a record that reached the frontier some other way, named by hand, is still refused by the register (terms unknown) before any request
    fr = Frontier(rt.settings.frontier_dir, "frsky")
    fr.add(PAGE, "product", meta={"category": "receiver", "mpn": "A-PRODUCT"})
    fr.save()
    out = jobs.refresh_specs("frsky", rt=rt)
    assert (out["due"], out["fetched"], out["failed"], out["candidates"]) == (1, 0, 1, 0) and "terms not read yet" in out["errors"][0]
    assert sess.calls == []


def test_settled_terms_alone_leave_robots_refusing_every_page(tmp_path):
    """Were the owner to settle the terms (a synthetic override on a temporary copy of the row) without a robots_override, the fetcher
    would still refuse every page robots.txt disallows, on either host, before any request."""
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots_texts(), register_path=register_copy(tmp_path, override=True))
    assert rt.register.check(PAGE).override is not None and rt.register.robots_override("www.frsky-rc.com") is None
    fr = Frontier(rt.settings.frontier_dir, "frsky")
    for url in (PAGE, BARE + "a-product/"):
        fr.add(url, "product", meta={"category": "receiver", "mpn": "A-PRODUCT"})
    fr.save()
    out = jobs.refresh_specs("frsky", rt=rt)
    assert (out["due"], out["fetched"], out["failed"], out["candidates"]) == (2, 0, 2, 0)
    assert all("robots.txt disallows it for our user agent" in e and "robots_override" in e for e in out["errors"]) and len(out["errors"]) == 2
    assert sess.calls == []


def test_with_the_gate_open_discovery_and_refresh_file_nothing(tmp_path):
    """Were the gate opened (a synthetic override and robots_override in a temporary copy of the register) and a seed set (the
    conventional sitemap address, the test's own choice, since robots.txt names none), discovery would read the sitemap once and file
    no page, since no URL is a product URL, only the linked file, unnamed; the spec refresh would fetch that file and a page filed by
    hand and hold both for a human: no candidate, no block. Sitemap and page are synthetic."""
    page = synthetic_page()
    assert detect_block(200, None, page) is None  # content to the block detector, so the hold below is the naming rule's, not a shell's
    sess = FakeSession()
    sess.add(SITEMAP, 200, synthetic_sitemap(), "application/xml")
    sess.add(PAGE, 200, page)
    sess.add(FILE, 200, b"%PDF-1.4 synthetic", "application/pdf")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots_texts(), register_path=register_copy(tmp_path, override=True, robots_override=True))
    rep = discover_with_the_gate_open(rt)
    assert rep["errors"] == [] and rep["added"] == 1 and sess.urls() == [SITEMAP]
    fr = Frontier(rt.settings.frontier_dir, "frsky")
    assert {u: (r.kind, r.meta["category"], r.meta["mpn"]) for u, r in fr.records.items()} == {FILE: ("pdf", None, None)}
    fr.add(PAGE, "product")  # a page that reached the frontier by hand, named by nothing
    fr.save()
    out = jobs.refresh_specs("frsky", rt=rt)
    assert (out["due"], out["fetched"], out["candidates"], out["errors"]) == (2, 2, 0, [])
    assert sorted((h["url"], h["why"]) for h in out["held"]) == sorted([
        (FILE, f"category and MPN unknown; {jobs.HUMAN_NAMES_IT}"),
        (PAGE, f"category and MPN unknown to the frontier entry and to the page; {jobs.HUMAN_NAMES_IT}")])
    assert sorted(sess.urls()[1:]) == sorted([FILE, PAGE])
    assert {u: r.status for u, r in Frontier(rt.settings.frontier_dir, "frsky").records.items()} == {FILE: "fetched", PAGE: "fetched"}
    assert FRSKY.status == "placeholder" and FRSKY.seeds == ()


@on_the_captures
def test_the_capture_records_on_this_machine():
    """Provenance on the machine that read the files: each host's folder holds the file CaptureStore filed (its sha256 is its name,
    and the fixture is that file), and its row in index.jsonl gives the URL asked, the time, the status, the size, no redirect (the
    final URL is the URL asked) and the server's headers the note quotes: nginx, the same ETag and Last-Modified on both hosts."""
    for host, (url, fetched_at, date) in READS.items():
        capture = (CAPTURES / host / f"{ROBOTS_SHA}.txt").read_bytes()
        assert hashlib.sha256(capture).hexdigest() == ROBOTS_SHA and capture == fixture_bytes(*ROBOTS), host
        rows = [r for r in map(json.loads, (CAPTURES / host / "index.jsonl").read_text().splitlines()) if r["sha256"] == ROBOTS_SHA]
        assert rows and (rows[0]["url"], rows[0]["status"], rows[0]["fetched_at"], rows[0]["size"], rows[0]["content_type"]) == (url, 200, fetched_at, 26, "text/plain"), host
        headers = rows[0]["headers"]
        assert (headers["x-final-url"], headers["server"], headers["etag"], headers["last-modified"], headers["date"]) == (url, "nginx", ETAG, LAST_MODIFIED, date), host
