"""Package pub-raspberrypi: Raspberry Pi (www.raspberrypi.com; the product briefs the package names on datasheets.raspberrypi.com) is a
placeholder adapter. Two requests reached www.raspberrypi.com on 2026-11-09 (UTC): robots.txt answered 200 at 02:11:58, and the home
page, read to find the terms link, answered HTTP 403 at 02:12:26 with a Cloudflare managed challenge. A challenge stops the host
(docs/ACQUISITION.md), so the terms page was never requested: the register row says terms `unknown`, the register refuses the site and
the briefs host (which inherits the row) before any request, the adapter has no seeds and names no part, and discovery never fetches,
until the owner reads the terms in a browser, sets the row and decides the route (docs/TODO.md GAT-014).

Saved inputs: robots.txt whole and the challenge page as eight verbatim passages (tests_scrape/fixtures/raspberrypi.com/). No other
page of the site was read, so no product text of Raspberry Pi is kept here. The sitemaps, pages and file behind the open-gate test are
synthetic and name no Raspberry Pi product. The test marked `on_the_captures` checks that both fixtures are verbatim excerpts of their
captures, on the machine that holds them (catalog_data/raw/www.raspberrypi.com, git-ignored); elsewhere it is skipped, and no other
test depends on it. No test opens the network."""
from __future__ import annotations

import hashlib
import html as htmllib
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
from rotorforge_scrape.adapters.manufacturers import raspberrypi
from rotorforge_scrape.adapters.manufacturers.raspberrypi import RASPBERRYPI
from rotorforge_scrape.browser import detect_block
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.jobs import HUMAN_NAMES_IT
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 9, 23, 0, tzinfo=UTC)
SITE = "https://www.raspberrypi.com/"
SITEMAP_INDEX = SITE + "sitemap_index.xml"  # the Sitemap line of the saved robots.txt
CHILD_SITEMAP = SITE + "a-sitemap.xml"  # synthetic
PAGE = SITE + "products/a-product/"  # a page of the site under the shared default's product path; a placeholder, no Raspberry Pi product
BRIEF = "https://datasheets.raspberrypi.com/a-product/a-product-brief.pdf"  # a file on the briefs host; a placeholder name
ROBOTS = ("raspberrypi.com", "robots.txt")
CHALLENGE = ("raspberrypi.com", "home_403_challenge_excerpt.html")
OMITTED = "\n<!-- [passage omitted] -->\n"
RAY = "a5794ae2ce3baadc"  # the challenge's ray id, in the page's challenge-platform URL
CHALLENGE_QUOTES = ("Just a moment...", "Enable JavaScript and cookies to continue", "cType: 'managed'", "cZone: 'www.raspberrypi.com'", RAY)
REFUSED = "terms not read yet"
HELD_PAGE = f"category and MPN unknown to the frontier entry and to the page; {HUMAN_NAMES_IT}"  # jobs.py names a page from the page first (SCR-040)
HELD_FILE = f"category and MPN unknown; {HUMAN_NAMES_IT}"  # a file is named only by its frontier entry

# The two captures of 2026-11-09 the fixtures are excerpts of, named by their sha256 as CaptureStore filed them
HOME_SHA = "bfb1cdd13dfda9a6c83e0ea0b575daf6b2a7383d54d74b6ef2928ad99a8c0969"
ROBOTS_SHA = "1dacb789370224d29370021260537b7a1d8c85a850e1d4b77b142e226304c85f"
CAPTURE_NAMES = (f"{HOME_SHA}.html", f"{ROBOTS_SHA}.txt")


def captures_dir() -> Path | None:
    """The folder that holds both captures on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / "www.raspberrypi.com"
        if all((folder / n).is_file() for n in CAPTURE_NAMES):
            return folder
    return None


CAPTURES = captures_dir()
on_the_captures = pytest.mark.skipif(CAPTURES is None, reason="the captures of 2026-11-09 live under catalog_data/raw/www.raspberrypi.com (git-ignored) on the machine that read them")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def visible_text(markup: str) -> str:
    """The text a reader sees: scripts dropped, every tag and comment read as a space, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<script\b.*?</script>", " ", markup, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def override_register(tmp_path: Path) -> Path:
    """A temporary copy of the register whose raspberrypi.com row carries a synthetic owner override: the gate open for one test."""
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    for r in data["hosts"]:
        if r["host"] == "raspberrypi.com":
            r["override"] = {"by": "test", "date": "2026-11-09", "reason": "synthetic: the gate opened for this test only"}
    path = tmp_path / "access_register.json"
    path.write_text(json.dumps(data))
    return path


def sitemap_index(children: list[str]) -> str:
    """A synthetic sitemap index."""
    return ('<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(f"<sitemap><loc>{c}</loc></sitemap>" for c in children) + "</sitemapindex>")


def urlset(urls: list[str]) -> str:
    """A synthetic sitemap of pages."""
    return '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>"


def discover_with_the_gate_open(rt) -> dict:
    saved = RASPBERRYPI.status, RASPBERRYPI.seeds
    try:
        RASPBERRYPI.status, RASPBERRYPI.seeds = "built", (RASPBERRYPI.extra["seed_when_permitted"],)
        return jobs.discover("raspberrypi", rt=rt)
    finally:
        RASPBERRYPI.status, RASPBERRYPI.seeds = saved


def test_raspberrypi_is_a_registered_placeholder_without_seeds():
    a = RASPBERRYPI
    assert REGISTRY["raspberrypi"] is a and a in adapters(kind="manufacturer", status="placeholder") and a not in adapters(status="built")
    assert a.status == "placeholder" and a.seeds == () and a.hosts == ("raspberrypi.com",) and a.file_hosts == ("datasheets.raspberrypi.com",)
    assert (a.publisher, a.brand, a.kind, a.platform, a.route.value, a.licence.value) == ("Raspberry Pi", "Raspberry Pi", "manufacturer", "custom", "http", "unknown")
    assert a.product_url_patterns == () and a.describe()["status"] == "placeholder"
    assert "HTTP 403" in a.note and "managed challenge" in a.note and "GAT-014" in a.note and "no part is named" in a.note
    assert a.extra["seed_when_permitted"] == SITEMAP_INDEX and a.extra["briefs_host"].startswith("datasheets.raspberrypi.com")
    for u in (SITE, "https://raspberrypi.com/", PAGE, SITEMAP_INDEX, BRIEF):
        assert adapter_for_url(u) is a, u
    assert [x.name for x in adapters_for_host("www.raspberrypi.com")] == ["raspberrypi"] == [x.name for x in adapters_for_host("datasheets.raspberrypi.com")]


def test_the_register_row_records_the_block_and_refuses_both_hosts_before_any_fetch():
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    hosts = [r["host"] for r in data["hosts"]]
    assert hosts.count("raspberrypi.com") == 1 and not any(h.endswith(".raspberrypi.com") for h in hosts)  # one row: the briefs host inherits it
    reg = Register()
    row = reg.rule_for_host("www.raspberrypi.com")
    assert row is not None and row.host == "raspberrypi.com" and row.publisher == "Raspberry Pi" and row.publisher_class == "manufacturer"
    assert (row.terms.value, row.cost.value, row.robots.value, row.access.value, row.licence.value) == ("unknown", "free", "allowed", "http", "unknown")
    assert row.read_on is None and row.override is None  # the terms were never read; no owner decision yet
    assert "BLOCKED 2026-11-09 02:12:26 UTC" in row.note and "read 2026-11-09 02:11:58 UTC" in row.note and "GAT-014" in row.note
    assert reg.rule_for_host("datasheets.raspberrypi.com") is row and "datasheets.raspberrypi.com" in row.note
    for url in (SITE, "https://raspberrypi.com/", SITEMAP_INDEX, PAGE, BRIEF):
        with pytest.raises(AccessDenied, match=REFUSED):
            reg.check(url)
    assert all(reg.rule_for_host(h) is not None for h in RASPBERRYPI.hosts + RASPBERRYPI.file_hosts)  # the registry rule: every host of an adapter has its row


def test_the_block_rests_on_the_saved_challenge():
    """The verdict rests on the saved page, not on the note: every quote of the challenge the note and the docstring carry is in the
    excerpt, and the project's own block detector calls the excerpt a challenge from its markup alone, before the status is known.
    The page holds no word of the site's own: the challenge replaced the home page whole."""
    markup = fixture_text(*CHALLENGE)
    note = Register().rule_for_host("raspberrypi.com").note
    doc = " ".join((raspberrypi.__doc__ or "").split())
    assert markup.startswith('<!DOCTYPE html><html lang="en-US"><head><title>Just a moment...</title>') and markup.endswith("</script></body></html>")
    for quote in CHALLENGE_QUOTES:
        assert quote in note and quote in markup, quote
    for quote in ("'Just a moment...'", "'Enable JavaScript and cookies to continue'", "cType 'managed'", "HTTP 403 at 02:12:26", "200 at 02:11:58"):
        assert quote in doc, quote
    assert "/cdn-cgi/challenge-platform/h/" in markup and "_cf_chl_opt" in markup and f"?ray={RAY}" in markup
    assert detect_block(None, None, markup) == "challenge interstitial" and detect_block(403, None, markup) == "HTTP 403"
    pieces = markup.split(OMITTED)
    assert len(pieces) == 8 and pieces[2].count("Enable JavaScript and cookies to continue") == 1
    assert visible_text(markup) == "Just a moment... Enable JavaScript and cookies to continue"  # the challenge's two lines; nothing of the home page
    assert "HTTP 403" in note and "managed challenge" in note and "never requested" in note


def test_robots_fixture_matches_the_register_claim():
    """The row says robots 'allowed': the saved file gives our token the first of its two '*' groups (the Yoast group's empty
    'Disallow:' adds no rule, so merging the groups would change nothing), which allows / (so the two reads of 2026-11-09, robots.txt and
    the home page), the sitemap index and any page outside four paths: the admin path (its AJAX endpoint allowed), the news archive and
    the two success-story query traps. It names the sitemap index and sets no crawl delay."""
    text = fixture_text(*ROBOTS)
    parsed = Robots.parse(text)
    assert [g.agents for g in parsed.groups] == [["*"], ["*"]] and parsed.groups[1].rules == [] and parsed.group_for("Rotorforge").rules == parsed.groups[0].rules  # RFC 9309 combines split groups; the second adds no rule
    assert [(r.allow, r.pattern) for r in parsed.groups[0].rules] == [(False, "/wp/wp-admin/"), (True, "/wp/wp-admin/admin-ajax.php"), (False, "/news/archive/"),
                                                                     (False, "/success-stories/*?*solution"), (False, "/success-stories/*?*industry")]
    rc = RobotsCache(None)
    rc.load_text("www.raspberrypi.com", text)
    for u in (SITE + "robots.txt", SITE, SITEMAP_INDEX, CHILD_SITEMAP, PAGE, SITE + "wp/wp-admin/admin-ajax.php", SITE + "news/a-post/", SITE + "success-stories/a-story/"):
        assert rc.allowed(u), u
    for u in (SITE + "wp/wp-admin/", SITE + "wp/wp-admin/options.php", SITE + "news/archive/", SITE + "success-stories/?solution=a", SITE + "success-stories/a-story/?industry=b"):
        assert not rc.allowed(u), u
    assert rc.sitemaps("www.raspberrypi.com") == [SITEMAP_INDEX] and rc.crawl_delay("www.raspberrypi.com") is None
    assert rc.verdict(SITE).value == "allowed" == Register().rule_for_host("raspberrypi.com").robots.value
    note = Register().rule_for_host("raspberrypi.com").note
    for quote in ("'Allow: /wp/wp-admin/admin-ajax.php'", "/news/archive/", "/success-stories/*?*solution", "/success-stories/*?*industry", f"'Sitemap: {SITEMAP_INDEX}'",
                  "two 'User-agent: *' groups", "the Yoast group's empty 'Disallow:' bars nothing", "355 bytes"):
        assert quote in note, quote
    assert len(fixture_bytes(*ROBOTS)) == 355 and "# START YOAST BLOCK" in text


def test_discovery_skips_the_placeholder_and_a_filed_record_is_refused_without_a_request(tmp_path):
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"www.raspberrypi.com": fixture_text(*ROBOTS)})
    rep = jobs.discover("raspberrypi", rt=rt)
    assert rep["added"] == 0 and rep["errors"] == [] and "placeholder" in rep["skipped"] and RASPBERRYPI.note in rep["skipped"]
    # records that reached the frontier some other way, named by hand, are still refused by the register (no override on the row) before any request
    fr = Frontier(rt.settings.frontier_dir, "raspberrypi")
    fr.add(PAGE, "product", meta={"category": "compute", "mpn": "A-PRODUCT"})
    fr.add(BRIEF, "pdf", meta={"category": "compute", "mpn": "A-PRODUCT"})
    fr.save()
    out = jobs.refresh_specs("raspberrypi", rt=rt)
    assert (out["due"], out["fetched"], out["failed"], out["candidates"]) == (2, 0, 2, 0) and len(out["errors"]) == 2 and all(REFUSED in e for e in out["errors"])
    assert sess.calls == []


def test_the_placeholder_names_no_part():
    """No page of Raspberry Pi could be read, so no rule names a part: any text, URL, SKU or handle gives no category and no MPN, and no
    URL is a product URL, not even one under the shared default's /products/ path. The texts are the schema's own category names, alone
    and in pairs, and generic shapes a first-keyword rule files wrongly: a cable or a case that names the camera or the battery it serves,
    an antenna that names its receiver, a GPS receiver. The shared defaults the placeholder overrides name such texts."""
    names = [c.value.replace("_", " ") for c in Category]
    texts = [*names, *(f"{a} {b}" for a in names for b in names if a != b),
             "Camera Cable", "Camera Case", "Battery Holder", "Antenna for Receiver", "GPS Receiver", "Board with Camera Connector", "Computer with Wireless Receiver"]
    for t in texts:
        page = SITE + "products/" + slug(t) + "/"
        brief = f"https://datasheets.raspberrypi.com/{slug(t)}/{slug(t)}-product-brief.pdf"
        for args in ((None, t), (None, None, t), (page,), (brief,), (page, t, t, (t,))):
            assert RASPBERRYPI.category_of(*args) is None, args
        assert RASPBERRYPI.mpn_of(t) is None and RASPBERRYPI.mpn_of(t, t, slug(t)) is None and RASPBERRYPI.mpn_of(None, None, page) is None, t
        assert RASPBERRYPI.mpn_of(None, None, brief) is None and RASPBERRYPI.mpn_of(None, None, slug(t)) is None, t
    urls = (SITE, "https://raspberrypi.com/products/a-product/", PAGE, PAGE + "?variant=1", PAGE + "#specifications", SITEMAP_INDEX, BRIEF,
            "https://datasheets.raspberrypi.com/", "https://other.example/products/a-product/")
    assert not any(RASPBERRYPI.is_product_url(u) for u in urls)
    assert SourceAdapter("default", ("raspberrypi.com",), "Raspberry Pi", "manufacturer").is_product_url(PAGE)  # the shared default pattern the placeholder drops
    named = {t: SourceAdapter.category_of(RASPBERRYPI, None, None, t) for t in ("Camera Cable", "Battery Holder", "Antenna for Receiver", "GPS Receiver")}
    assert all(named.values()) and SourceAdapter.mpn_of(RASPBERRYPI, "A Product", "SKU-1", "a-product") == "SKU-1"  # what the overrides replace


def test_with_the_gate_open_discovery_and_refresh_file_nothing(tmp_path):
    """Were the gate opened (a synthetic owner override in a temporary copy of the register) and the sitemap seed set, discovery would
    walk the sitemap index robots.txt names and file no page, because no URL shape says which page is a product. A page a person filed
    by hand without a name would be fetched and held, since the page names nothing either, and the brief it links would join the
    frontier without a name; the next refresh would fetch the brief and hold it too: no candidate. The sitemaps, the page and the file
    are synthetic and name no Raspberry Pi product."""
    sess = FakeSession()
    sess.add(SITEMAP_INDEX, 200, sitemap_index([CHILD_SITEMAP]), "application/xml")
    sess.add(CHILD_SITEMAP, 200, urlset([PAGE, SITE + "news/a-post/"]), "application/xml")
    sess.add(PAGE, 200, f'<!doctype html><html><head><title>A Product</title></head><body><h1>A Product</h1><a href="{BRIEF}">Product brief</a></body></html>')
    sess.add(BRIEF, 200, b"%PDF-1.4 synthetic", "application/pdf")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"www.raspberrypi.com": fixture_text(*ROBOTS)}, register_path=override_register(tmp_path))
    rep = discover_with_the_gate_open(rt)
    assert rep["errors"] == [] and rep["added"] == 0 and sess.urls() == [SITEMAP_INDEX, CHILD_SITEMAP]
    fr = Frontier(rt.settings.frontier_dir, "raspberrypi")
    assert fr.records == {}
    fr.add(PAGE, "product")
    fr.save()
    first = jobs.refresh_specs("raspberrypi", rt=rt)
    assert (first["due"], first["fetched"], first["linked"], first["candidates"], first["errors"]) == (1, 1, 1, 0, []) and first["held"] == [{"url": PAGE, "why": HELD_PAGE}]
    fr = Frontier(rt.settings.frontier_dir, "raspberrypi")
    assert (fr.records[BRIEF].kind, fr.records[BRIEF].parent_url, fr.records[BRIEF].meta.get("category"), fr.records[BRIEF].meta.get("mpn")) == ("pdf", PAGE, None, None)
    second = jobs.refresh_specs("raspberrypi", rt=rt)
    assert (second["due"], second["fetched"], second["candidates"], second["errors"]) == (1, 1, 0, []) and second["held"] == [{"url": BRIEF, "why": HELD_FILE}]
    assert sess.urls() == [SITEMAP_INDEX, CHILD_SITEMAP, PAGE, BRIEF]
    assert RASPBERRYPI.status == "placeholder" and RASPBERRYPI.seeds == ()


@on_the_captures
def test_the_fixtures_are_verbatim_excerpts_of_their_captures():
    """Provenance on the machine that read the pages: each capture is the file CaptureStore filed (its sha256 is its name, its row in
    index.jsonl gives the URL, the status and the time of the read, and the home page's row the block the fetch reported), the challenge
    excerpt is eight passages of the capture in page order, and the robots fixture is the capture whole."""
    for name in CAPTURE_NAMES:
        assert hashlib.sha256((CAPTURES / name).read_bytes()).hexdigest() == name.split(".")[0]
    index = {r["sha256"]: r for r in reversed(list(map(json.loads, (CAPTURES / "index.jsonl").read_text().splitlines())))}  # the first read of each body: an unchanged re-read adds a later row
    home, robots = index[HOME_SHA], index[ROBOTS_SHA]
    assert (home["url"], home["status"], home["fetched_at"], home["headers"]["x-rotorforge-blocked"]) == (SITE, 403, "2026-11-09T02:12:26+00:00", "HTTP 403")
    assert (robots["url"], robots["status"], robots["fetched_at"], robots["size"]) == (SITE + "robots.txt", 200, "2026-11-09T02:11:58+00:00", 355)
    page = (CAPTURES / f"{HOME_SHA}.html").read_bytes()
    pieces = fixture_bytes(*CHALLENGE).split(OMITTED.encode())
    assert len(pieces) == 8 and all(page.count(p) == 1 for p in pieces)
    assert [page.index(p) for p in pieces] == sorted(page.index(p) for p in pieces)  # in page order
    assert page.startswith(pieces[0]) and page.endswith(pieces[-1])
    assert (CAPTURES / f"{ROBOTS_SHA}.txt").read_bytes() == fixture_bytes(*ROBOTS)  # whole and verbatim
