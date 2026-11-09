"""Package pub-arducam: Arducam (arducam.com) is a placeholder adapter. Its robots.txt (read 2026-11-09 02:09 UTC, the only request
made to the host) gives every agent it does not name, Rotorforge included, 'User-agent: *' with 'Disallow: /' and only the media and
static asset folders allowed; thirteen named agents get a group of their own that bars only the checkout, account and search paths.
robots.txt is honoured unless the owner records an exception (docs/ACQUISITION.md), so neither the home page nor the page that would
hold the terms was fetched: the register row says terms `unknown` and robots `disallowed`, the adapter has no seeds and names no
part, discovery never fetches, and the register refuses the host (and any subdomain, which inherits the row) before any request.
Settled terms alone would not open it: the fetcher still refuses what robots.txt disallows until the owner records a robots_override
(docs/TODO.md GAT-014).

Saved input: robots.txt, whole and verbatim (tests_scrape/fixtures/arducam.com/robots.txt, the publisher's CRLF line ends kept). No
page of Arducam is kept or copied here: our agent may read none. The texts, sitemap and page behind the naming and open-gate tests
are synthetic, generic words typed here, none read from Arducam's site. The test marked `on_the_captures` checks the capture's own
record (its name, URL, time and final URL) on the machine that holds it (catalog_data/raw/arducam.com, git-ignored); elsewhere it is
skipped, and no other test depends on it. No test opens the network or starts a browser."""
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
from rotorforge_scrape.adapters.manufacturers.arducam import ARDUCAM
from rotorforge_scrape.browser import detect_block
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 9, 3, 0, tzinfo=UTC)
SITE = "https://www.arducam.com/"
BARE = "https://arducam.com/"
SITEMAP = SITE + "sitemap.xml"
ROBOTS_URL = BARE + "robots.txt"
ROBOTS = ("arducam.com", "robots.txt")
# synthetic addresses of the site's shape; no Arducam page or product is named
PAGE = SITE + "a-product.html"
FILE = SITE + "media/a-datasheet.pdf"
SUBDOMAIN = "https://sub.arducam.com/a-page"

# the capture of 2026-11-09 the fixture is, named by its sha256 as CaptureStore filed it
ROBOTS_SHA = "684da97c66315929cc32ccbf7f13e546ee7795b20129ede22c80f9543b7daaeb"
NAMED_AGENTS = ("Googlebot", "Bingbot", "Slurp", "DuckDuckBot", "Yandex", "ClaudeBot", "Claude-SearchBot", "GPTBot", "OAI-SearchBot", "GrokAgent",
                "Twitterbot", "PerplexityBot", "Perplexity-User")
NAMED_BARRED = ("/checkout/", "/customer/", "/wishlist/", "/sendfriend/", "/review/", "/newsletter/", "/catalog/product_compare/", "/catalogsearch/",
                "/index.php/", "/search/", "/*?SID=", "/*?p=", "/*?q=", "/*&SID=")
STAR_GROUP = ("User-agent: *", "Disallow: /", "Allow: /media/", "Allow: /static/", "Allow: /pub/media/")
MAGENTO_PATHS = ("/catalogsearch/", "/sendfriend/", "/catalog/product_compare/", "/*?SID=")


def captures_dir() -> Path | None:
    """The folder that holds the capture on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / "arducam.com"
        if (folder / f"{ROBOTS_SHA}.txt").is_file() and (folder / "index.jsonl").is_file():
            return folder
    return None


CAPTURES = captures_dir()
on_the_captures = pytest.mark.skipif(CAPTURES is None, reason="the capture of 2026-11-09 lives under catalog_data/raw/arducam.com (git-ignored) on the machine that read it")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def robots_texts() -> dict[str, str]:
    """The saved file for both hosts: the bare host's robots.txt redirects to www's (RFC 9309 follows it), so one file governs both."""
    text = fixture_text(*ROBOTS)
    return {"arducam.com": text, "www.arducam.com": text}


def register_copy(tmp_path: Path, *, override: bool = False, robots_override: bool = False) -> Path:
    """A temporary copy of the register whose arducam.com row carries a synthetic owner override (the terms settled) and, when asked,
    a synthetic robots_override: the gate opened for one test only."""
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    for r in data["hosts"]:
        if r["host"] == "arducam.com":
            if override:
                r["override"] = {"by": "test", "date": "2026-11-09", "reason": "synthetic: the terms settled for this test only"}
            if robots_override:
                r["robots_override"] = {"by": "test", "date": "2026-11-09", "reason": "synthetic: robots.txt overridden for this test only"}
    path = tmp_path / "access_register.json"
    path.write_text(json.dumps(data))
    return path


def synthetic_sitemap() -> str:
    """A sitemap of the site's shape: two pages and one file under /media/, none of them an Arducam page or product."""
    locs = (PAGE, SITE + "a-category.html", FILE)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"<url><loc>{u}</loc></url>\n" for u in locs) + "</urlset>\n")


def synthetic_page() -> str:
    """A product page whose JSON-LD Product names the brand, a generic title and a SKU, with a one-row table and enough visible text to
    read as content (a page of script and under 15 words is a JavaScript shell to the block detector): still no rule names it."""
    ld = {"@context": "https://schema.org", "@type": "Product", "name": "Global Shutter Camera Module", "sku": "A-SKU", "brand": {"@type": "Brand", "name": "Arducam"}, "url": PAGE}
    return (f'<!doctype html><html><head><title>Global Shutter Camera Module</title><script type="application/ld+json">{json.dumps(ld)}</script></head>'
            "<body><h1>Global Shutter Camera Module</h1><p>A synthetic page built for this test. It has the shape of a shop page, with a "
            "title, a brand and a stock keeping unit, and it names no product of any maker.</p>"
            "<table><tr><th>Weight</th><td>1 g</td></tr></table></body></html>")


def discover_with_the_gate_open(rt) -> dict:
    saved = ARDUCAM.status, ARDUCAM.seeds
    try:
        ARDUCAM.status, ARDUCAM.seeds = "built", (ARDUCAM.extra["seed_when_permitted"],)
        return jobs.discover("arducam", rt=rt)
    finally:
        ARDUCAM.status, ARDUCAM.seeds = saved


# ---------------------------------------------------------------- the adapter and its register row

def test_arducam_is_a_registered_placeholder_without_seeds():
    a = ARDUCAM
    assert REGISTRY["arducam"] is a and a in adapters(kind="manufacturer", status="placeholder") and a not in adapters(status="built")
    assert a.status == "placeholder" and a.seeds == () and a.hosts == ("arducam.com",) and a.file_hosts == () and a.product_url_patterns == ()
    assert (a.publisher, a.brand, a.kind, a.platform, a.route.value, a.licence.value) == ("Arducam", "Arducam", "manufacturer", "magento", "http", "unknown")
    assert "'User-agent: *' with 'Disallow: /'" in a.note and "GAT-014" in a.note and "no part is named" in a.note and a.describe()["status"] == "placeholder"
    assert a.extra == {"seed_when_permitted": SITEMAP, "robots_url": ROBOTS_URL}
    assert adapter_for_url(PAGE) is a and adapter_for_url(SUBDOMAIN) is a and {x.name for x in adapters_for_host("www.arducam.com")} == {"arducam"}


def test_the_register_row_records_robots_and_refuses_the_host_before_any_fetch():
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    assert [r["host"] for r in data["hosts"]].count("arducam.com") == 1
    reg = Register()
    row = reg.rule_for_host("www.arducam.com")
    assert row is not None and row.host == "arducam.com" and row.publisher == "Arducam" and row.publisher_class == "manufacturer"
    # the terms were not read, so no date of reading: the robots read is dated in the note
    assert (row.terms.value, row.cost.value, row.robots.value, row.access.value, row.licence.value, row.read_on) == (
        "unknown", "free", "disallowed", "http", "unknown", None)
    assert "read 2026-11-09 02:09 UTC" in row.note and "GAT-014" in row.note and row.override is None and reg.robots_override("arducam.com") is None
    assert all(r.host != "arducam.com" for r in reg.paid_rows())  # free: never flagged as paid
    # every address is refused before a request: pages, the sitemap, a file robots allows, and a subdomain, which inherits the row
    for url in (SITE, BARE, SITEMAP, PAGE, FILE, SUBDOMAIN):
        with pytest.raises(AccessDenied, match="terms not read yet"):
            reg.check(url)
    assert all(reg.rule_for_host(h) is not None for h in ARDUCAM.hosts + ARDUCAM.file_hosts)  # the registry rule: every host of an adapter has its row


def test_the_register_note_and_the_adapter_quote_the_saved_robots_file():
    """The verdict rests on the saved file, not on the note: every rule, agent and path the note quotes is a line of the file."""
    lines = fixture_text(*ROBOTS).splitlines()
    note = Register().rule_for_host("arducam.com").note
    star = lines.index("User-agent: *")
    assert tuple(lines[star:star + len(STAR_GROUP)]) == STAR_GROUP and lines[-1] == "Sitemap: " + SITEMAP
    for line in (*STAR_GROUP, "Sitemap: " + SITEMAP):
        assert f"'{line}'" in note, line
    named = tuple(x.split(":", 1)[1].strip() for x in lines[:star] if x.startswith("User-agent:"))
    barred = tuple(x.split(":", 1)[1].strip() for x in lines[:star] if x.startswith("Disallow:"))
    assert named == NAMED_AGENTS and barred == NAMED_BARRED and not any(x.startswith("Allow:") for x in lines[:star])
    assert f"Thirteen named agents ({', '.join(NAMED_AGENTS)})" in note and all(p in note for p in NAMED_BARRED)
    assert all(f"Disallow: {p}" in lines and p in note for p in MAGENTO_PATHS) and "The paths are Magento's" in note
    assert not any(x.lower().startswith("crawl-delay") for x in lines) and "no Crawl-delay" in note
    assert "758 bytes" in note and len(fixture_bytes(*ROBOTS)) == 758
    assert "'User-agent: *' with 'Disallow: /'" in ARDUCAM.note and "thirteen named agents" in ARDUCAM.note


def test_the_robots_fixture_is_the_whole_capture():
    """Byte for byte the body CaptureStore filed: its sha256 is the capture's name, so the publisher's CRLF line ends (all but the last
    line's) are kept, never normalised by an editor or by git."""
    body = fixture_bytes(*ROBOTS)
    assert hashlib.sha256(body).hexdigest() == ROBOTS_SHA
    assert body.count(b"\r\n") == 36 and body.endswith(b"Sitemap: https://www.arducam.com/sitemap.xml\n") and not body.endswith(b"\r\n")


def test_robots_fixture_matches_the_register_claim():
    """The row says robots 'disallowed': our token gets the '*' group, which disallows / and allows only the media and static asset
    folders, so the home page, the sitemap the file names, any page (the one that would hold the terms among them) and any search are
    disallowed on both hosts. The named agents' group admits those pages and bars only the checkout, account and search paths; our
    agent is not among them."""
    text = fixture_text(*ROBOTS)
    robots = Robots.parse(text)
    assert robots.group_for("Rotorforge").agents == ["*"]
    rc = RobotsCache(None)
    for host, body in robots_texts().items():
        rc.load_text(host, body)
    disallowed = (SITE, BARE, SITEMAP, PAGE, SITE + "a-page", BARE + "a-page", SITE + "catalogsearch/result/?q=camera", SITE + "customer/account/")
    for u in disallowed:
        assert not rc.allowed(u) and rc.verdict(u).value == "disallowed", u
    for u in (FILE, SITE + "media/catalog/product/a.jpg", SITE + "static/frontend/a.css", SITE + "pub/media/a.pdf", BARE + "media/a.pdf"):
        assert rc.allowed(u), u
    assert rc.sitemaps("www.arducam.com") == [SITEMAP] and rc.crawl_delay("www.arducam.com") is None
    assert rc.verdict(SITE).value == Register().rule_for_host("arducam.com").robots.value == "disallowed"
    for agent in NAMED_AGENTS:
        assert robots.group_for(agent).agents == [x.lower() for x in NAMED_AGENTS], agent
        assert robots.allowed(SITE, agent) and robots.allowed(SITEMAP, agent) and robots.allowed(PAGE, agent), agent
        assert not robots.allowed(SITE + "checkout/", agent) and not robots.allowed(SITE + "catalogsearch/result/?q=camera", agent), agent
    assert "rotorforge" not in robots.group_for("ClaudeBot").agents


# ---------------------------------------------------------------- the holds: nothing named, nothing fetched

def test_the_placeholder_names_no_part():
    """Our agent may read no page of the site, so no rule names a part: any text, URL, SKU or URL key gives no category and no MPN, and
    no URL is a product URL. The texts are the schema's own category names, alone and in pairs, and generic camera words typed here,
    among them the shapes the shared keyword guess files wrongly (a motorized focus as a motor, a frame rate as a frame, 'fluorescent'
    as an ESC, a camera's cable or lens as a camera). None was read from Arducam's site."""
    names = [c.value.replace("_", " ") for c in Category]
    misfiled = {"Motorized Focus Camera": "motor", "High Frame Rate Camera": "frame", "Camera Module with Fluorescent Light Filter": "esc",
                "Camera Extension Cable": "camera", "Lens for Camera": "camera"}
    texts = [*names, *(f"{a} {b}" for a in names for b in names if a != b), *misfiled,
             "Global Shutter Camera", "Rolling Shutter Camera", "Mono Camera Module", "MIPI CSI-2 Camera", "USB Camera", "Camera Adapter Board"]
    for t in texts:
        page = SITE + slug(t) + ".html"
        for args in ((None, t), (None, None, t), (page,), (page, t, t, (t,))):
            assert ARDUCAM.category_of(*args) is None, args
        assert ARDUCAM.mpn_of(t) is None and ARDUCAM.mpn_of(t, t, slug(t)) is None and ARDUCAM.mpn_of(None, None, page) is None, t
    urls = (SITE, BARE, SITEMAP, PAGE, PAGE + "?a=1", PAGE + "#a", SITE + "a-category.html", FILE, SITE + "media/catalog/product/a.jpg", SUBDOMAIN,
            "https://other.example/a-product.html")
    assert not any(ARDUCAM.is_product_url(u) for u in urls)
    for u in urls:
        assert ARDUCAM.category_of(u) is None and ARDUCAM.mpn_of(None, None, u) is None, u
    # what the overrides replace: the shared keyword guess and the shared MPN default name such texts
    assert {t: SourceAdapter.category_of(ARDUCAM, None, None, t) for t in misfiled} == misfiled
    assert SourceAdapter.mpn_of(ARDUCAM, "A Product", "SKU-1", "a-product") == "SKU-1"
    # nor does a page's own JSON-LD name it: the brand agrees, so nothing is held for another maker, and nothing is named
    assert ARDUCAM.name_from_page(synthetic_page(), PAGE) == {"title": "Global Shutter Camera Module", "category": None, "mpn": None, "named_by": {}, "held": None}


def test_discovery_skips_the_placeholder_and_a_filed_record_is_refused_without_a_request(tmp_path):
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots_texts())
    rep = jobs.discover("arducam", rt=rt)
    assert rep["added"] == 0 and rep["errors"] == [] and "placeholder" in rep["skipped"] and ARDUCAM.note in rep["skipped"]
    # a record that reached the frontier some other way, named by hand, is still refused by the register (terms unknown) before any request
    fr = Frontier(rt.settings.frontier_dir, "arducam")
    fr.add(PAGE, "product", meta={"category": "camera", "mpn": "A-PRODUCT"})
    fr.save()
    out = jobs.refresh_specs("arducam", rt=rt)
    assert (out["due"], out["fetched"], out["failed"], out["candidates"]) == (1, 0, 1, 0) and "terms not read yet" in out["errors"][0]
    assert sess.calls == []


def test_settled_terms_alone_leave_robots_refusing_every_page(tmp_path):
    """Were the owner to settle the terms (a synthetic override on a temporary copy of the row) without a robots_override, the fetcher
    would still refuse every page robots.txt disallows, before any request."""
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots_texts(), register_path=register_copy(tmp_path, override=True))
    assert rt.register.check(PAGE).override is not None and rt.register.robots_override("www.arducam.com") is None
    fr = Frontier(rt.settings.frontier_dir, "arducam")
    fr.add(PAGE, "product", meta={"category": "camera", "mpn": "A-PRODUCT"})
    fr.save()
    out = jobs.refresh_specs("arducam", rt=rt)
    assert (out["due"], out["fetched"], out["failed"], out["candidates"]) == (1, 0, 1, 0)
    assert "robots.txt disallows it for our user agent" in out["errors"][0] and "robots_override" in out["errors"][0]
    assert sess.calls == []


def test_with_the_gate_open_discovery_and_refresh_file_nothing(tmp_path):
    """Were the gate opened (a synthetic override and robots_override in a temporary copy of the register) and the sitemap seed set,
    discovery would read the sitemap once and file no page, since no URL is a product URL, only the linked file, unnamed; the spec
    refresh would fetch that file and a page filed by hand and hold both for a human: no candidate, no block. Sitemap and page are
    synthetic."""
    page = synthetic_page()
    assert detect_block(200, None, page) is None  # content to the block detector, so the hold below is the naming rule's, not a shell's
    sess = FakeSession()
    sess.add(SITEMAP, 200, synthetic_sitemap(), "application/xml")
    sess.add(PAGE, 200, page)
    sess.add(FILE, 200, b"%PDF-1.4 synthetic", "application/pdf")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots_texts(), register_path=register_copy(tmp_path, override=True, robots_override=True))
    rep = discover_with_the_gate_open(rt)
    assert rep["errors"] == [] and rep["added"] == 1 and sess.urls() == [SITEMAP]
    fr = Frontier(rt.settings.frontier_dir, "arducam")
    assert {u: (r.kind, r.meta["category"], r.meta["mpn"]) for u, r in fr.records.items()} == {FILE: ("pdf", None, None)}
    fr.add(PAGE, "product")  # a page that reached the frontier by hand, named by nothing
    fr.save()
    out = jobs.refresh_specs("arducam", rt=rt)
    assert (out["due"], out["fetched"], out["candidates"], out["errors"]) == (2, 2, 0, [])
    assert sorted((h["url"], h["why"]) for h in out["held"]) == sorted([
        (FILE, f"category and MPN unknown; {jobs.HUMAN_NAMES_IT}"),
        (PAGE, f"category and MPN unknown to the frontier entry and to the page; {jobs.HUMAN_NAMES_IT}")])
    assert sorted(sess.urls()[1:]) == sorted([FILE, PAGE])
    assert {u: r.status for u, r in Frontier(rt.settings.frontier_dir, "arducam").records.items()} == {FILE: "fetched", PAGE: "fetched"}
    assert ARDUCAM.status == "placeholder" and ARDUCAM.seeds == ()


@on_the_captures
def test_the_capture_record_on_this_machine():
    """Provenance on the machine that read the file: the capture is the file CaptureStore filed (its sha256 is its name, and the
    fixture is that file), and its row in index.jsonl gives the URL asked, the time, the status and the final URL on www."""
    capture = (CAPTURES / f"{ROBOTS_SHA}.txt").read_bytes()
    assert hashlib.sha256(capture).hexdigest() == ROBOTS_SHA and capture == fixture_bytes(*ROBOTS)
    rows = [r for r in map(json.loads, (CAPTURES / "index.jsonl").read_text().splitlines()) if r["sha256"] == ROBOTS_SHA]
    assert rows and (rows[0]["url"], rows[0]["status"], rows[0]["fetched_at"], rows[0]["size"]) == (ROBOTS_URL, 200, "2026-11-09T02:09:37+00:00", 758)
    assert rows[0]["headers"]["x-final-url"] == SITE + "robots.txt" and rows[0]["headers"]["server"] == "cloudflare"
