"""Package pub-flysky: FlySky (www.flysky-cn.com) is a built adapter. The site is FlySky's own, on Squarespace. It publishes no terms
of use: the home page links none, its store settings read '"termsOfService":null' and none of the sitemap's 919 entries (918
pages) is one. It publishes no licence either, and its robots.txt allows the pages and the sitemap for our agent. So the register
row says silent, robots allowed, access http, licence unknown (read 2026-11-09), and the unread online shop has a row of its own
that refuses it.

Discovery is the sitemap. A product's specification is an English page titled '<model>-SPECIFICATIONS' whose 'Key: value' lines
sit in one Squarespace text block. Slugs do not name parts (the FTr12B's page lives at /ftr8bspecifications-1), so discovery files
the pages unnamed and each page names itself: the MPN from its 'Product Model' line and its title together, the category from its
specification lines.

Squarespace keeps 'captcha' in every page's inline site context script. The block detector reads a page under 200 visible words by
its own text and markup, not that code, so FlySky's short pages are content and a crawl is not stopped on them. Three captures of
2026-11-09 (the home, A8S and FRM302 pages) carry the 'CAPTCHA' mark the detector of that day wrote on their index rows, when it
read a short page whole; `reparse` leaves a marked capture as evidence, and a fetch reads the page again.

Saved inputs (tests_scrape/fixtures/flysky-cn.com/, read 2026-11-09 by plain GETs with the Rotorforge user agent): robots.txt whole;
an excerpt of the sitemap (18 of 919 entries); excerpts of the home page and of four specification pages (the PL18 radio, the FTr10
and FS-A8S receivers, the FRM302 RF module). The products in the synthetic pages below are placeholders, not FlySky's. The test
marked `on_the_captures` checks that every fixture is a verbatim excerpt of its capture, on the machine that holds them
(catalog_data/raw/www.flysky-cn.com, git-ignored); elsewhere it is skipped, and no other test depends on it. No test opens the
network."""
from __future__ import annotations

import hashlib
import html as htmllib
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from rotorforge_engine.catalog.ingest.base import RawCapture
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.catalog.ingest.normalise import canonical_key
from rotorforge_engine.optimise.avionics import _radio_fits
from rotorforge_engine.schema.components import REQUIRED_FIELDS, Category, parse_component
from rotorforge_engine.schema.provenance import Derivation
from rotorforge_scrape import jobs
from rotorforge_scrape.access import AccessDenied, Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.base import SourceAdapter
from rotorforge_scrape.adapters.manufacturers.flysky import FLYSKY, category_from_specs, protocols, spec_block, title_model
from rotorforge_scrape.browser import SHORT_PAGE_WORDS, detect_block, markup_without_script_bodies, visible_words
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.jobs import HUMAN_NAMES_IT
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 9, 23, 0, tzinfo=UTC)
FX = "flysky-cn.com"
HOST = "www.flysky-cn.com"
FS = "https://www.flysky-cn.com/"
SITEMAP = FS + "sitemap.xml"
HTML = "text/html;charset=utf-8"
OMITTED = "\n<!-- [passage omitted] -->\n"
# the saved specification pages: URL -> (fixture, category, MPN, the candidate's name)
PAGES = {
    FS + "pl18specificationsenglishzj": ("product_pl18specificationsenglishzj_excerpt.html", "radio", "PL18", "FlySky Paladin PL18"),
    FS + "ftr10-canshu": ("product_ftr10-canshu_excerpt.html", "receiver", "FTR10", "FlySky FTr10"),
    FS + "a8sspecifications": ("product_a8sspecifications_excerpt.html", "receiver", "FS-A8S", "FlySky FS-A8S"),
    FS + "frm302-canshu-1": ("product_frm302-canshu-1_excerpt.html", None, "FRM302", "FlySky FRM302"),
}
PL18, FTR10, A8S, FRM302 = PAGES
# when the read of 2026-11-09 fetched each saved page, and what the block detector wrote on the index row (x-rotorforge-blocked)
READ_AT = {PL18: "2026-11-09T03:14:12+00:00", FTR10: "2026-11-09T03:15:14+00:00", A8S: "2026-11-09T03:23:56+00:00", FRM302: "2026-11-09T03:25:06+00:00"}
MARKED = {A8S: "CAPTCHA", FRM302: "CAPTCHA"}
# the sitemap excerpt's entries: the specification pages discovery files, then the pages it leaves
SPEC_PAGES = [FS + p for p in ("pl18specificationsenglishzj", "t6-canshu", "x6bcanshu", "ftr10-canshu", "frm302-canshu-1", "ftr8bspecifications-1",
                               "r7p-specifications-1-1", "inr4-gyb-specifications", "fbr12-specifications", "fsr4descspecifications", "a8sspecifications",
                               "pl18-ultraspecifications")]
OTHER_PAGES = [FS + p for p in ("gallery", "journal/2025/7/24/flysky-officially-launches-the-revolutionary-fs-st16-transmitter", "19chxieyi", "contact-us",
                                "0enfaq", "fbr12")]

# the seven captures of 2026-11-09 the fixtures are (excerpts of), named by their sha256 as CaptureStore filed them: fixture -> sha256.ext
CAPTURES_OF = {
    "robots.txt": "8ba3232ac4f7ff40a324f21c51f89a8a5e23cf03bcf673aaa42c4fd81a213155.txt",
    "home_excerpt.html": "4f9d5ff623be2dca80ddf77d6935f763a341b7fe23be72cb785f40a4a5bfe0d1.html",
    "sitemap_excerpt.xml": "e70eccdeb26e6c1118eb21fff36db403e12bea540222d6dfb9d3cce81865f9a7.xml",
    "product_pl18specificationsenglishzj_excerpt.html": "8d91f4ff8847a2a53d725c77c02f241703d699d11e54010c7d1488db39abc5b0.html",
    "product_ftr10-canshu_excerpt.html": "d3e8c2f6a340c7e9d9f0d2dcda13fb5c6dc53f34bfd8aeabf88a8fcaf0b2af1d.html",
    "product_a8sspecifications_excerpt.html": "f3799ebcfbd1809fc8738311feb61aa0b4695248d2026f8d7f0c805a0f3dc67f.html",
    "product_frm302-canshu-1_excerpt.html": "f2b62387bae3db5a6d95710fe9f129d6a4d8c0a8074aca789e706b731fe492f6.html",
}


def captures_dir() -> Path | None:
    """The folder that holds all seven captures on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / HOST
        if all((folder / n).is_file() for n in CAPTURES_OF.values()):
            return folder
    return None


CAPTURES = captures_dir()
on_the_captures = pytest.mark.skipif(CAPTURES is None, reason="the captures of 2026-11-09 live under catalog_data/raw/www.flysky-cn.com (git-ignored) on the machine that read them")


def page_text(markup: str) -> str:
    """The text a reader sees: scripts and styles dropped, every tag read as a space, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<(script|style)\b.*?</\1>", " ", markup, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def capture_of(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 9), content_type=HTML, sha256="0" * 64, path="/tmp/flysky.html")


def parsed(url: str, category: str | None = None, mpn: str | None = None, name: str | None = None):
    fixture, cat, m, _ = PAGES[url]
    return FLYSKY.parse_specs(capture_of(url), fixture_bytes(FX, fixture), category or cat, mpn or m, name)


def sitemap_titles() -> dict[str, set[str]]:
    """Each entry of the saved sitemap excerpt: its page URL and the page titles Squarespace gives its images."""
    xml = fixture_text(FX, "sitemap_excerpt.xml")
    return {re.search(r"<loc>(.*?)</loc>", u).group(1): {t.split(" - ")[0] for t in re.findall(r"<image:title>(.*?)</image:title>", u)}
            for u in re.findall(r"<url>(.*?)</url>", xml, re.S)}


def synthetic_page(title: str, lines: list[str]) -> str:
    """A specification page of the site's shape around placeholder lines (no FlySky product)."""
    rows = "".join(f'<p class="" style="white-space:pre-wrap;">{htmllib.escape(x)}</p>' for x in lines)
    return f'<!doctype html><html><head><title>{title} | Flysky</title></head><body><div class="sqs-html-content" data-sqsp-text-block-content>{rows}</div></body></html>'


def test_flysky_is_a_built_adapter_whose_seed_is_the_sitemap():
    a = FLYSKY
    assert REGISTRY["flysky"] is a and a in adapters(kind="manufacturer", status="built")
    assert (a.hosts, a.file_hosts, a.seeds, a.publisher, a.brand, a.platform, a.route.value, a.licence.value) == (
        ("flysky-cn.com",), (), (SITEMAP,), "FlySky", "FlySky", "custom", "http", "unknown")
    assert a.extra["platform_detail"] == "squarespace" and a.describe()["status"] == "built"
    assert all(adapter_for_url(u) is a and a.is_product_url(u) for u in PAGES)
    assert {x.name for x in adapters_for_host(HOST)} == {"flysky"}


def test_the_register_rows_read_silent_terms_and_refuse_the_unread_shop():
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    hosts = [r["host"] for r in data["hosts"]]
    assert hosts.count("flysky-cn.com") == 1 and hosts.count("shop.flysky-cn.com") == 1
    reg = Register()
    row = reg.rule_for_host(HOST)
    assert row is not None and row.host == "flysky-cn.com" and row.publisher == "FlySky" and row.publisher_class == "manufacturer"
    assert (row.terms.value, row.cost.value, row.robots.value, row.access.value, row.licence.value, row.read_on, row.override) == (
        "silent", "free", "allowed", "http", "unknown", "2026-11-09", None)
    assert all(reg.check(u) is row for u in (FS, SITEMAP, *PAGES))
    shop = reg.rule_for_host("shop.flysky-cn.com")  # the navigation's 'Online Shop': not read, so it must not inherit the silent row
    assert shop is not None and shop.host == "shop.flysky-cn.com" and (shop.terms.value, shop.robots, shop.access, shop.read_on) == ("unknown", None, None, None)
    with pytest.raises(AccessDenied, match="terms not read yet"):
        reg.check("https://shop.flysky-cn.com/")
    with pytest.raises(AccessDenied, match="no row"):
        reg.check("https://www.flyskytech.com/")  # the navigation's '中文' site: another domain, not read
    for host in FLYSKY.hosts + FLYSKY.file_hosts:  # the registry rule (tests_scrape/test_adapters.py checks every built adapter the same way)
        assert reg.rule_for_host(host) is not None
        reg.check(f"https://{host}/")


def test_the_register_note_rests_on_the_saved_home_page_robots_and_sitemap():
    """The silent verdict: the home page's store settings name no terms or privacy policy, and neither its navigation nor its
    footer links one; the navigation's 'Online Shop' and '中文' are the two hosts the rows name. The quoted lines of the note are on
    the saved pages (the anchors of the whole home page and the 919 sitemap entries are checked on the captures,
    `on_the_captures`)."""
    home = fixture_text(FX, "home_excerpt.html")
    note = Register().rule_for_host(HOST).note
    store = '"termsOfService":null,"privacyPolicy":null'
    assert store in home and f"'{store}'" in note
    nav, footer = home[home.index("<header"):home.rindex("</header>")], home[home.index("<footer"):home.index("</footer>")]
    anchors = re.findall(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', nav + footer, re.S)
    assert len(anchors) > 40 and not [a for a in anchors if re.search(r"(?i)terms|privacy|legal|condition|policy|copyright", a[0] + page_text(a[1]))]
    assert ("https://shop.flysky-cn.com", "Online Shop") in anchors and ("http://www.flyskytech.com", "中文") in anchors
    assert "'Online Shop'" in note and "'Online Shop'" in Register().rule_for_host("shop.flysky-cn.com").note and FLYSKY.extra["chinese_site"].startswith("www.flyskytech.com")
    assert page_text(footer).endswith("Anti-Counterfeit Code Query") and "'Anti-Counterfeit Code Query'" in note
    # the footer holds the contact address the note names
    assert "flyskyRC@flysky-cn.net" in page_text(footer) and "contact flyskyRC@flysky-cn.net" in note and "the footer holds the contact address" in note
    assert "<title>Flysky</title>" in home and all(fixture_text(FX, f).count(" | Flysky</title>") == 1 for f, *_ in PAGES.values())
    assert all(re.search(r"<title>[A-Z0-9]+-SPECIFICATIONS \| Flysky</title>", fixture_text(FX, f)) for f, *_ in PAGES.values())
    assert "the home page is titled 'Flysky' and each specification page read '<model>-SPECIFICATIONS | Flysky'" in note
    robots = fixture_text(FX, "robots.txt")
    assert robots.startswith("# Squarespace Robots Txt\n") and "'# Squarespace Robots Txt'" in note
    assert robots.rstrip().endswith("Sitemap: https://www.flysky-cn.com/sitemap.xml") and "'Sitemap: https://www.flysky-cn.com/sitemap.xml'" in note
    assert "none of the 919 entries its sitemap lists (918 pages, /r7p-specifications-1-5 listed twice" in note  # counted on the capture, `on_the_captures`
    assert "licence is unknown" in note and "shop.flysky-cn.com" in note


def test_robots_fixture_matches_the_register_claim():
    """One group holds 29 named agents and '*', so our token gets its rules: the seven reads of 2026-11-09 (robots.txt, the home
    page, the sitemap, four specification pages) and every specification page are allowed; Squarespace's ?format=json view, the
    search, account, API, config and static paths are barred; no crawl delay; the sitemap is the one the adapter seeds."""
    text = fixture_text(FX, "robots.txt")
    group = Robots.parse(text).group_for("Rotorforge")
    assert len(group.agents) == 30 and group.agents[-1] == "*"
    named = [line.split(":", 1)[1].strip() for line in text.splitlines() if line.startswith("User-agent:") and not line.endswith("*")]
    assert len(named) == 29 and (named[0], named[-1]) == ("AI2Bot", "AdsBot-Google-Mobile-Apps")  # the note's named agents, first to last
    note = Register().rule_for_host(HOST).note
    assert len(fixture_bytes(FX, "robots.txt")) == 1508 and "1,508 bytes" in note and "29 named agents (AI2Bot to AdsBot-Google-Mobile-Apps)" in note
    rc = RobotsCache(None)
    rc.load_text(HOST, text)
    for u in (FS, FS + "robots.txt", SITEMAP, *SPEC_PAGES, FS + "api/ui-extensions/x"):
        assert rc.allowed(u), u
    for u in (PL18 + "?format=json", FS + "ftr10-canshu?view=list", FS + "search", FS + "account", FS + "account/x", FS + "api/x", FS + "config",
              FS + "static/x", FS + "commerce/digital-download/x"):
        assert not rc.allowed(u), u
    assert rc.sitemaps(HOST) == [SITEMAP] == list(FLYSKY.seeds) and rc.crawl_delay(HOST) is None
    assert rc.verdict(FTR10).value == "allowed" == Register().rule_for_host(HOST).robots.value
    # the note's 20 query traps: ten parameters, each barred after '?' and after '&'
    traps = [line.split(":", 1)[1].strip() for line in text.splitlines() if line.startswith("Disallow:") and ("?" in line or "&" in line)]
    params = [t[3:] for t in traps if t.startswith("/*?")]
    assert len(traps) == 20 and len(params) == 10 and sorted(traps) == sorted(f"/*{c}{p}" for p in params for c in "?&")
    note = Register().rule_for_host(HOST).note
    assert "20 query traps (" + ", ".join("?" + p.rstrip("*") for p in params[:-1]) + " and ?" + params[-1].rstrip("*") + ", each also after '&')" in note


def test_discovery_on_the_saved_sitemap_files_the_specification_pages_unnamed(tmp_path):
    """The sitemap is the one request; every page whose slug holds 'specification' or 'canshu' is filed with no category and no
    MPN (a slug names nothing: the excerpt's own titles show the FTr12B's page under an FTr8B slug, a T6 overview and a Chinese page
    under 'canshu' slugs and a copy's title; the shared keyword guess would have filed the FS-R4D-ESC receiver as an ESC); the other
    pages are left, the English FBr12 page under the bare slug /fbr12 among them (its content is at /fbr12-specifications too)."""
    sess = FakeSession()
    sess.add(SITEMAP, 200, fixture_bytes(FX, "sitemap_excerpt.xml"), "text/xml;charset=utf-8")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={HOST: fixture_text(FX, "robots.txt")})
    rep = jobs.discover("flysky", rt=rt)
    assert rep["errors"] == [] and rep["added"] == len(SPEC_PAGES) and sess.urls() == [SITEMAP]
    fr = Frontier(rt.settings.frontier_dir, "flysky")
    assert {u: (r.kind, r.meta["category"], r.meta["mpn"]) for u, r in fr.records.items()} == {u: ("product", None, None) for u in SPEC_PAGES}
    titles = sitemap_titles()
    assert set(titles) == set(SPEC_PAGES + OTHER_PAGES) and len(titles) == 18
    assert titles[FS + "ftr8bspecifications-1"] == {"FTR12B-SPECIFICATIONS"} and titles[FS + "t6-canshu"] == {"T6-GAISHU"}
    assert titles[FS + "x6bcanshu"] == {"X6B-CANSHU"} and titles[FS + "r7p-specifications-1-1"] == {"R7P-SPECIFICATIONS (Copy)"}
    assert titles[FS + "fbr12"] == {"FBr12-specifications"} and titles[FS + "fbr12-specifications"] == {"FBr12-SPECIFICATIONS"}


def test_urls_and_slugs_name_nothing_titles_name_models():
    """category_of gives None for every URL, slug and title; mpn_of never reads a slug. A specification page's title names its
    model (every shape among the saved sitemap's titles, and the space-less and singular shapes on placeholders); a Chinese
    page's, an overview's or a copy's title alone names none."""
    for u in SPEC_PAGES + OTHER_PAGES + [SITEMAP, FS]:
        slug = u.rstrip("/").rsplit("/", 1)[-1]
        assert FLYSKY.category_of(u) is None and FLYSKY.category_of(u, None, slug) is None and FLYSKY.mpn_of(None, None, slug) is None, u
    expected = {"PL18-SPECIFICATIONS": ("PL18", False), "FTR10-SPECIFICATIONS": ("FTR10", False), "FRM302-SPECIFICATIONS": ("FRM302", False),
                "FTR12B-SPECIFICATIONS": ("FTR12B", False), "R7P-SPECIFICATIONS (Copy)": ("R7P", True), "INR4-GYB SPECIFICATIONS": ("INR4-GYB", False),
                "FBr12-specifications": ("FBr12", False), "FBr12-SPECIFICATIONS": ("FBr12", False), "A8S-SPECIFICATIONS": ("A8S", False),
                "PL18 Ultra-SPECIFICATIONS": ("PL18 Ultra", False), "FS-R4D-ESC-SPECIFICATIONS": ("FS-R4D-ESC", False), "T6-GAISHU": None, "X6B-CANSHU": None}
    seen = {t for ts in sitemap_titles().values() for t in ts if t in expected}
    assert seen == set(expected)
    for title, want in expected.items():
        assert title_model(title) == want and title_model(title + " | Flysky") == want and FLYSKY.category_of(None, None, title) is None, title
    assert title_model("X1SPECIFICATIONS") == ("X1", False) and title_model("X1-specification") == ("X1", False) and title_model("Flysky") is None
    assert FLYSKY.mpn_of("PL18-SPECIFICATIONS | Flysky") == "PL18" and FLYSKY.mpn_of("PL18 Ultra-SPECIFICATIONS") == "PL18 ULTRA"
    assert FLYSKY.mpn_of("A8S-SPECIFICATIONS | Flysky", "FS-A8S") == "FS-A8S" and FLYSKY.mpn_of("FTR10-SPECIFICATIONS", "FTr10 ") == "FTR10"
    assert FLYSKY.mpn_of("R7P-SPECIFICATIONS (Copy)") is None and FLYSKY.mpn_of("R7P-SPECIFICATIONS (Copy)", "R7P") == "R7P"
    assert FLYSKY.mpn_of("FTR12B-SPECIFICATIONS", "FTr8B") is None and FLYSKY.mpn_of("X6B-CANSHU | Flysky") is None and FLYSKY.mpn_of(None) is None
    assert FLYSKY.mpn_of("X6B-CANSHU | Flysky", "X6B") == "X6B"  # the page's own Product Model line, with a title that names no model
    # what the overrides replace: the shared keyword guess files the FS-R4D-ESC receiver as an ESC from its slug or its title; the shared MPN takes any SKU
    esc = FS + "fsr4descspecifications"
    assert SourceAdapter.category_of(FLYSKY, esc) == "esc" == SourceAdapter.category_of(FLYSKY, None, None, "FS-R4D-ESC-SPECIFICATIONS") and FLYSKY.category_of(esc) is None
    assert SourceAdapter.mpn_of(FLYSKY, None, "SKU-1") == "SKU-1"


def test_each_saved_page_is_named_from_its_title_and_specification_lines():
    """The PL18 is a radio (its Model Type names multi-axis models and it prints an RF Power), the FTr10 and the FS-A8S are
    receivers (a Wireless protocol and a Data port with receiver outputs, no RF Power); the FRM302 RF module is neither: its
    Model Type lists radios, its protocol line is not a receiver's and its ports take PPM and UART in. Its MPN comes from its title
    alone ('Product Name: FRM302', no Product Model line), and the job holds it for want of a category."""
    lines = {PL18: "specification lines (Model Type, RF Power)", FTR10: "specification lines (Wireless protocol, Data port)",
             A8S: "specification lines (Wireless protocol, Data port)"}
    for url, (fixture, category, mpn, name) in PAGES.items():
        got = FLYSKY.name_from_page(fixture_text(FX, fixture), url)
        by_mpn = "page title" if url == FRM302 else "Product Model line and the page title together"
        assert got == {"title": name, "category": category, "mpn": mpn, "held": None,
                       "named_by": {"mpn": by_mpn, **({"category": lines[url]} if category else {})}}, url
    frm = spec_block(fixture_text(FX, PAGES[FRM302][0]))
    assert frm.row("product name") == ("Product Name", "FRM302") and frm.row("product model") is None  # 'Product\tName' read as two words
    assert frm.row("humidity limitz") == ("Humidity Limitz", "20%-95%") and frm.row("model type") == ("Model Type", "PL18/NV14/FS-TH9X")  # a full-width colon
    assert category_from_specs(frm) == (None, None)


def test_a_title_and_a_model_line_that_disagree_hold_the_page():
    page = synthetic_page("X2-SPECIFICATIONS (Copy)", ["Product Model: X3", "Wireless protocol: AFHDS 3", "Data port: PWM", "Weight: 9g"])
    got = FLYSKY.name_from_page(page, FS + "x2-specifications-1")
    assert got["held"] == f"the page title names 'X2' and its Product Model line 'X3'; {HUMAN_NAMES_IT}" and (got["category"], got["mpn"]) == (None, None)


def test_the_category_rules_hold_what_they_do_not_name():
    """Placeholder lines in the site's layout: a handset whose model types are surface vehicles, a receiver line set that also
    prints an RF Power, a protocol line without a receiver output, a non-FlySky protocol and an RF module are all None; the two
    rules name only what they describe."""
    def category(*lines: str) -> str | None:
        return category_from_specs(spec_block(synthetic_page("X1-SPECIFICATIONS", ["Product Model: X1", *lines])))[0]

    assert category("Model Type: multi-axis, fixed wing", "RF Power: < 20 dBm", "2.4GHz Protocol: AFHDS 3") == "radio"
    assert category("Model Type: Crossing Machine", "RF Power: < 20 dBm") == "radio"
    assert category("Model Type: car, boat, crawler", "RF Power: < 20 dBm", "2.4GHz Protocol: AFHDS 3") is None  # a surface handset
    assert category("Model Type: multi-axis", "2.4GHz Protocol: AFHDS 3") is None  # no transmit power printed
    assert category("Wireless protocol: AFHDS 2A", "Data port: PPM / i.bus / s.bus") == "receiver"
    assert category("Wireless protocol: AFHDS 2A", "Data port: PPM / i.bus", "RF Power: < 20 dBm") is None  # a transmitter's line
    assert category("Wireless protocol: AFHDS 3", "Data ports: PPM/UART") is None  # what an RF module takes in, no receiver output
    assert category("Wireless protocol: Bluetooth 5.0", "Data port: s.bus") is None and category("Data port: PWM") is None
    assert category("Model Type: multi-axis", "RF Power: < 20 dBm", "Data port: PWM / i.bus") is None  # a receiver's port on a handset page


def test_the_protocol_reader_names_flysky_links_and_nothing_else():
    """FlySky's spellings give one name each; a version the site does not print, another maker's link or a word containing
    'ant' gives none. A radio's protocol is the first protocol line that names a link."""
    assert protocols("AFHDS3") == protocols("AFHDS 3") == ["AFHDS 3"] and protocols("AFHDS 2A") == protocols("afhds2a") == ["AFHDS 2A"]
    assert protocols("AFHDS 2A / AFHDS") == ["AFHDS 2A", "AFHDS"] and protocols("AFHDS 2") == ["AFHDS 2"] and protocols("ANT") == ["ANT"]
    assert protocols("AFHDS 2B") == protocols("AFHDS 4") == protocols("ELRS 2.4G") == protocols("dual antenna") == protocols("AFHDS3x") == []
    page = synthetic_page("X1-SPECIFICATIONS", ["Product Model: X1", "Model Type: multi-axis", "RF: 2.4G", "RF Power: < 20 dBm",
                                                 "Trainer protocol: PPM", "2.4GHz Protocol: AFHDS 3", "Weight: 400g"]).encode()
    rec = FLYSKY.parse_specs(capture_of(FS + "x1-specifications"), page, "radio", "X1")
    assert rec.fields["protocol"] == "AFHDS 3" and "protocol 'AFHDS 3' from '2.4GHz Protocol: AFHDS 3'" in rec.notes and is_held(rec) is None


def test_parse_specs_reads_the_fields_each_category_needs():
    """Radio: protocol, band, channels, mass and dimensions ('Body weight' is the normaliser's mass now); transmit power stays
    unmapped (printed as a bound, '< 20 dBm', which is no power_mw_max), as does the FTr10's range ('> 3500m (air)', no
    max_range_km). Receivers: protocol, band, output protocols, mass and dimensions. Every field is parsed_html with its source and
    date, the adapter's readings with the printed line in the notes; the schema accepts each record, with no link-range figure,
    and the engine's pairing rule binds the PL18 to the FTr10 (one protocol however FlySky spaces it) and not to the A8S."""
    radio = parsed(PL18)
    assert radio.fields == {"protocol": "AFHDS 3", "bands_mhz": [2400.0], "channels": 18, "mass_g": 946.0, "dims": {"l_mm": 214.0, "w_mm": 86.5, "h_mm": 192.0}}
    assert radio.name == "FlySky Paladin PL18" and radio.unmapped["RF Power"] == "< 20 dBm" and canonical_key("Body weight ") == "mass_g"
    for note in ("protocol 'AFHDS 3' from '2.4GHz Protocol: AFHDS3'", "bands_mhz [2400] from 'RF: 2.4G'", "channels 18 from 'Channels: 18'"):
        assert note in radio.notes
    ftr10 = parsed(FTR10)
    assert ftr10.fields == {"protocol": "AFHDS 3", "band_mhz": 2400.0, "output_protocol": "PWM / PPM / i.bus / s.bus / UART", "mass_g": 22.0,
                            "dims": {"l_mm": 52.0, "w_mm": 28.0, "h_mm": 22.0}}
    assert "protocol 'AFHDS 3' from 'Wireless protocol: AFHDS 3'" in ftr10.notes and "band_mhz 2400 from 'Wireless frequency: 2.4GHz'" in ftr10.notes
    assert "Wireless protocol" not in ftr10.unmapped and "Data port" not in ftr10.unmapped and ftr10.unmapped["Power"] == "3.5-12V"  # a supply range, no watts
    assert ftr10.unmapped["Range"] == "> 3500m (air)"  # a bound, no maximum range
    a8s = parsed(A8S)
    assert a8s.fields == {"protocol": "AFHDS 2A", "band_mhz": 2400.0, "output_protocol": "PPM / i.bus / s.bus", "mass_g": 1.2, "dims": {"l_mm": 20.0, "w_mm": 14.0, "h_mm": 5.3}}
    comps = {}
    for rec, category in ((radio, Category.RADIO), (ftr10, Category.RECEIVER), (a8s, Category.RECEIVER)):
        assert is_held(rec) is None and set(REQUIRED_FIELDS[category]) <= set(rec.fields) and rec.derivation == Derivation.PARSED_HTML
        assert rec.source.publisher == "FlySky" and rec.source.licence.value == "unknown" and rec.brand == "FlySky"
        d = rec.to_component_dict()
        assert set(d["provenance"]) == set(rec.fields) and all(p == {"source_id": rec.source.id, "derivation": "parsed_html", "retrieved_at": "2026-11-09"}
                                                              for p in d["provenance"].values())
        comps[rec.mpn] = parse_component(d)
    assert _radio_fits(comps["PL18"], comps["FTR10"]) and not _radio_fits(comps["PL18"], comps["FS-A8S"])
    assert comps["PL18"].bands_mhz == [2400.0] and comps["FTR10"].band_mhz == 2400.0 and comps["FS-A8S"].mass_g == 1.2
    assert comps["PL18"].power_mw_max is None and all(comps[m].max_range_km is None and comps[m].sensitivity_dbm is None for m in ("FTR10", "FS-A8S"))


def test_parse_specs_holds_what_a_build_cannot_use():
    """A receiver page without a band or a weight, a protocol line naming two protocols, a page without a specification block:
    each is held with the reason, nothing invented."""
    def receiver(*lines: str):
        page = synthetic_page("X1-SPECIFICATIONS", ["Product Model: X1", *lines]).encode()
        return FLYSKY.parse_specs(capture_of(FS + "x1-specifications"), page, "receiver", "X1")

    rec = receiver("Wireless protocol: AFHDS 3", "Data port: PWM", "Weight: 3g")
    assert is_held(rec) == "no band_mhz read from the specification lines, which a receiver needs before a build may use it" and rec.fields == {"protocol": "AFHDS 3", "output_protocol": "PWM", "mass_g": 3.0}
    rec = receiver("Wireless frequency: 2.4GHz", "Wireless protocol: AFHDS 2A / AFHDS", "Data port: PWM", "Weight: 3g")
    assert "protocol" not in rec.fields and is_held(rec).startswith("no protocol read")
    assert "'Wireless protocol: AFHDS 2A / AFHDS' names more than one link protocol (AFHDS 2A, AFHDS); the receiver schema keeps one, so none is filed" in rec.notes
    rec = receiver("Wireless frequency: 2.400-2.483GHz", "Wireless protocol: AFHDS 3", "Data port: PWM")
    assert "band_mhz" not in rec.fields and "'Wireless frequency: 2.400-2.483GHz' prints no single frequency; no band is filed" in rec.notes
    assert is_held(rec) == "no band_mhz, mass_g read from the specification lines, which a receiver needs before a build may use it"
    bare = FLYSKY.parse_specs(capture_of(FS + "x1-specifications"), b"<html><head><title>X1-SPECIFICATIONS | Flysky</title></head><body><p>Weight: 3g</p></body></html>",
                              "receiver", "X1")
    assert is_held(bare).startswith("the page carries no specification block") and bare.fields == {}


def test_discovery_and_refresh_on_saved_pages_file_a_radio_and_two_receivers(tmp_path):
    """The whole route on saved pages: the sitemap files twelve pages; the four saved ones are fetched (the eight others answer
    the fake session's 404 and are gone), and none is a block, though the A8S and FRM302 pages hold under 200 visible words and
    every page names 'captcha' in its inline context script; the PL18, FTr10 and FS-A8S are named from their pages and filed with
    the register row's terms; the FRM302 is held. Each page is kept once, without a block mark."""
    sess = FakeSession()
    sess.add(SITEMAP, 200, fixture_bytes(FX, "sitemap_excerpt.xml"), "text/xml;charset=utf-8")
    for url, (fixture, *_) in PAGES.items():
        sess.add(url, 200, fixture_bytes(FX, fixture), HTML)
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={HOST: fixture_text(FX, "robots.txt")})
    assert jobs.discover("flysky", rt=rt)["added"] == len(SPEC_PAGES)
    out = jobs.refresh_specs("flysky", rt=rt)
    assert (out["due"], out["fetched"], out["gone"], out["blocked"], out["failed"], out["errors"]) == (12, 4, 8, 0, 0, [])
    assert (out["candidates"], out["named_from_page"]) == (3, 3) and out["paused_hosts"] == {} and not rt.fetcher.pacer.state(HOST).blocked
    assert out["held"] == [{"url": FRM302, "why": f"category unknown to the frontier entry and to the page; {HUMAN_NAMES_IT}"}]
    assert sess.urls()[0] == SITEMAP and sorted(sess.urls()[1:]) == sorted(SPEC_PAGES)
    kept = {r["url"]: r["headers"].get("x-rotorforge-blocked") for r in rt.store.index(HOST)}
    assert kept == {SITEMAP: None, **{u: None for u in PAGES}}
    data = json.loads(Path(out["candidates_file"]).read_text())
    comps = {c["mpn"]: c for c in data["components"]}
    assert {m: (c["category"], c["name"], c["datasheet_url"]) for m, c in comps.items()} == {
        "PL18": ("radio", "FlySky Paladin PL18", PL18), "FTR10": ("receiver", "FlySky FTr10", FTR10), "FS-A8S": ("receiver", "FlySky FS-A8S", A8S)}
    assert comps["FTR10"]["notes"].startswith("Named from the page: category receiver from the specification lines (Wireless protocol, Data port), "
                                              "MPN FTR10 from the Product Model line and the page title together")
    assert comps["PL18"]["protocol"] == comps["FTR10"]["protocol"] == "AFHDS 3" and comps["FS-A8S"]["band_mhz"] == 2400.0
    assert {(s["terms"], s["robots"], s["cost"], s["publisher_class"]) for s in data["sources"]} == {("silent", "allowed", "free", "manufacturer")}


def test_reparse_over_the_reads_as_filed_names_a_radio_and_a_receiver(tmp_path):
    """Candidates from the reads as they were filed on 2026-11-09: the sitemap files twelve pages; the PL18 and FTr10 pages are
    plain captures, the A8S and FRM302 pages carry the false 'CAPTCHA' the detector of that day marked on their index rows
    (x-rotorforge-blocked, as on the machine that read them). `reparse` makes no request, names each page it may read from the
    page itself, files the PL18 radio and the FTr10 receiver with the register row's terms and the date of the read, and counts the
    A8S and the FRM302 with the eight pages never read under no_capture: a marked capture is evidence, never parsed."""
    sess = FakeSession()
    sess.add(SITEMAP, 200, fixture_bytes(FX, "sitemap_excerpt.xml"), "text/xml;charset=utf-8")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={HOST: fixture_text(FX, "robots.txt")})
    assert jobs.discover("flysky", rt=rt)["added"] == len(SPEC_PAGES)
    for url, at in READ_AT.items():
        marked = {"x-rotorforge-blocked": MARKED[url]} if url in MARKED else {}
        rt.store.save(url, fixture_bytes(FX, PAGES[url][0]), HTML, 200, {"Content-Type": HTML, **marked}, fetched_at=datetime.fromisoformat(at))
    quiet = FakeSession()
    rep = jobs.reparse("flysky", rt=make_runtime(tmp_path, quiet, NOW))
    assert quiet.urls() == [] and (rep["records"], rep["captures"], rep["no_capture"], rep["reparsed"]) == (12, 2, 10, 2)
    assert (rep["candidates"], rep["named_from_page"], rep["held"], rep["errors"]) == (2, 2, [], [])
    data = json.loads(Path(rep["candidates_file"]).read_text())
    comps = {c["mpn"]: c for c in data["components"]}
    assert {m: (c["category"], c["name"], c["datasheet_url"]) for m, c in comps.items()} == {
        "PL18": ("radio", "FlySky Paladin PL18", PL18), "FTR10": ("receiver", "FlySky FTr10", FTR10)}
    assert comps["FTR10"]["notes"].startswith("Named from the page: category receiver from the specification lines (Wireless protocol, Data port), "
                                              "MPN FTR10 from the Product Model line and the page title together")
    assert comps["PL18"]["protocol"] == comps["FTR10"]["protocol"] == "AFHDS 3" and comps["FTR10"]["band_mhz"] == 2400.0
    assert all(p["retrieved_at"] == "2026-11-09" for c in comps.values() for p in c["provenance"].values())
    assert {(s["terms"], s["robots"], s["cost"], s["publisher_class"]) for s in data["sources"]} == {("silent", "allowed", "free", "manufacturer")}


def test_short_squarespace_pages_are_content_not_a_captcha():
    """Squarespace puts 'captchaSettings', 'recaptchaEnterpriseContext' and 'Captcha validation failed' in every page's inline
    site context script. The home page and the A8S and FRM302 pages hold under 200 visible words (139, 194 and 196 on their
    captures, fewer in the excerpts), and read whole their markup names 'captcha': that is the reading behind the marks on their
    index rows. The detector reads a short page with text of its own by its text and its markup outside script bodies, where these
    pages name no CAPTCHA: each saved page is content, the pages carry their own navigation or specification lines, and the same
    page with a CAPTCHA prompt in its text, a g-recaptcha element or a reCAPTCHA script source is a block."""
    for fixture in ("home_excerpt.html", *(p[0] for p in PAGES.values())):
        assert detect_block(200, None, fixture_text(FX, fixture)) is None, fixture
    for fixture in ("home_excerpt.html", PAGES[A8S][0], PAGES[FRM302][0]):
        page = fixture_text(FX, fixture)
        assert visible_words(page) < SHORT_PAGE_WORDS and "captcha" in page.lower() and "captcha" not in markup_without_script_bodies(page).lower(), fixture
    assert [FLYSKY.name_from_page(fixture_text(FX, PAGES[u][0]), u)["mpn"] for u in (A8S, FRM302)] == ["FS-A8S", "FRM302"]  # the pages themselves
    a8s = fixture_text(FX, PAGES[A8S][0])
    assert detect_block(200, None, a8s.replace("\n  </body>", "<p>Please complete the CAPTCHA to continue</p></body>")) == "CAPTCHA"
    assert detect_block(200, None, a8s.replace("\n  </body>", "<div class='g-recaptcha'></div></body>")) == "CAPTCHA"
    assert detect_block(200, None, a8s.replace("\n  </body>", '<script src="https://www.google.com/recaptcha/api.js"></script></body>')) == "CAPTCHA"


@on_the_captures
def test_the_fixtures_are_verbatim_excerpts_of_their_captures():
    """Provenance on the machine that read the pages: each capture is the file CaptureStore filed (its sha256 is its name, its row
    in index.jsonl gives the URL, the status and the time of the read), robots.txt is the capture whole, each excerpt is passages of
    its capture in page order. The verdict's absences hold on the whole captures: the home page's anchors name no terms, privacy,
    legal or conditions page and none of the sitemap's 919 entries (918 pages: one is listed twice) is one; six of those pages,
    in seven entries, are titled 'R7P-SPECIFICATIONS (Copy)', as the adapter's docstring says. The index rows of the three pages
    under 200 visible words carry the 'CAPTCHA' the detector of the read marked, as the register note says, and the detector
    reads every page as content. The adapter reads from each whole page what it reads from the page's excerpt."""
    rows = {r["sha256"]: r for r in map(json.loads, (CAPTURES / "index.jsonl").read_text().splitlines())}
    reads = {"robots.txt": (FS + "robots.txt", "2026-11-09T03:09:43+00:00"), "home_excerpt.html": (FS, "2026-11-09T03:10:08+00:00"),
             "sitemap_excerpt.xml": (SITEMAP, "2026-11-09T03:12:43+00:00"), **{PAGES[u][0]: (u, at) for u, at in READ_AT.items()}}
    for fixture, name in CAPTURES_OF.items():
        body = (CAPTURES / name).read_bytes()
        sha = name.split(".")[0]
        assert hashlib.sha256(body).hexdigest() == sha and (rows[sha]["url"], rows[sha]["status"], rows[sha]["fetched_at"]) == (*reads[fixture][:1], 200, reads[fixture][1])
        kept = fixture_bytes(FX, fixture)
        if fixture == "robots.txt":
            assert kept == body
            continue
        pieces = kept.split(OMITTED.encode())
        assert len(pieces) >= 3 and all(body.count(p) == 1 for p in pieces) and [body.index(p) for p in pieces] == sorted(body.index(p) for p in pieces), fixture
    home = (CAPTURES / CAPTURES_OF["home_excerpt.html"]).read_text()
    anchors = re.findall(r"<a\b[^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>", home, re.S)
    assert len(anchors) > 60 and not [a for a in anchors if re.search(r"(?i)terms|privacy|legal|conditions|policy", a[0] + page_text(a[1]))]
    # no copyright line or licence statement on the whole home page: every 'licens' is Squarespace's asset attribute
    assert not re.search(r"(?i)©|&copy;|copyright|all rights reserved", home)
    assert {m.group(0) for m in re.finditer(r"(?i)[\w-]*licens[\w-]*", home)} <= {"data-licensed-asset-preview"}
    assert "No copyright line or licence statement appears either, so the licence is unknown" in Register().rule_for_host(HOST).note
    # every read was served by Squarespace, as the note's 'server: Squarespace' says
    assert {rows[name.split(".")[0]]["headers"].get("server") for name in CAPTURES_OF.values()} == {"Squarespace"} and len(CAPTURES_OF) == 7
    sitemap = (CAPTURES / CAPTURES_OF["sitemap_excerpt.xml"]).read_text()
    locs = re.findall(r"<loc>(https://www\.flysky-cn\.com/[^<]*)</loc>", sitemap)
    assert len(re.findall(r"<url>", sitemap)) == len(locs) == 919 and not [u for u in locs if re.search(r"(?i)terms|privacy|legal|condition|policy", u)]
    filed = [u for u in locs if FLYSKY.is_product_url(u)]
    assert len(filed) == 216 and len(set(filed)) == 215  # one specification page is listed twice
    assert len(set(locs)) == 918 and [u for u in dict.fromkeys(locs) if locs.count(u) > 1] == [FS + "r7p-specifications-1-5"]
    copies = [re.search(r"<loc>(.*?)</loc>", u).group(1) for u in re.findall(r"<url>(.*?)</url>", sitemap, re.S)
              if "R7P-SPECIFICATIONS (Copy)" in {t.split(" - ")[0] for t in re.findall(r"<image:title>(.*?)</image:title>", u)}]
    assert len(copies) == 7 and len(set(copies)) == 6
    for fixture, words in (("home_excerpt.html", 139), (PAGES[A8S][0], 194), (PAGES[FRM302][0], 196), (PAGES[PL18][0], 269), (PAGES[FTR10][0], 210)):
        page = (CAPTURES / CAPTURES_OF[fixture]).read_text()
        flagged = rows[CAPTURES_OF[fixture].split(".")[0]]["headers"].get("x-rotorforge-blocked")
        assert visible_words(page) == words and flagged == ("CAPTCHA" if words < SHORT_PAGE_WORDS else None) and detect_block(200, None, page) is None, fixture
        assert "captcha" in page.lower() and "captcha" not in markup_without_script_bodies(page).lower(), fixture
    assert {u: rows[CAPTURES_OF[PAGES[u][0]].split(".")[0]]["headers"].get("x-rotorforge-blocked") for u in PAGES} == {u: MARKED.get(u) for u in PAGES}
    note = Register().rule_for_host(HOST).note
    assert "the home page (139 visible words) and the A8S and FRM302 specification pages (194 and 196)" in note and "(269 and 210)" in note
    for url, (fixture, category, mpn, _) in PAGES.items():
        whole = (CAPTURES / CAPTURES_OF[fixture]).read_bytes()
        assert FLYSKY.name_from_page(whole.decode(), url) == FLYSKY.name_from_page(fixture_text(FX, fixture), url), url
        if category:
            got, excerpt = FLYSKY.parse_specs(capture_of(url), whole, category, mpn), parsed(url)
            assert (got.fields, got.unmapped, got.notes) == (excerpt.fields, excerpt.unmapped, excerpt.notes), url
