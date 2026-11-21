"""Jumper (jumper-rc.com), package pub-jumper: the register row and the evidence behind it (terms silent: Jumper publishes none;
licence unknown: the footer reserves all rights and grants nothing), discovery from the saved WordPress sitemaps, category and MPN
naming (the site's section names the part, the page's own title the MPN), and `parse_specs` on four saved product pages. The T15
page prints a text Specification: the engine's parser reads mass_g and dims, the adapter reads protocol ELRS from its Built-in RF
row and no band, since the row joins two bands with a slash. The T-Lite V2, 2.4GHZ ELRS RX MINI and P16 GEMINI RECEIVER pages
carry their description as pictures and are held. The robots file holds two `*` groups, which RFC 9309 reads as one group; each
group alone and the two combined allow every read, so the robots verdict does not rest on how a parser joins them.

Eight plain GETs on 2026-11-09 with the Rotorforge user agent, at least 30 s apart, each body filed verbatim under
catalog_data/raw/www.jumper-rc.com/ (tests_scrape/fixtures/README.md lists the fixtures cut from them). Inputs edited or written
inside a test are labelled synthetic and name no Jumper product's figures. The test marked `on_the_captures` checks the fixtures
against the captures on the machine that holds them (RAW_DIR, else the repository's catalog_data/raw, git-ignored); elsewhere it is
skipped, and no other test depends on it. No test opens the network (the conftest blocks sockets) or starts a browser."""
from __future__ import annotations

import hashlib
import html as htmllib
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema.components import GroundItem, parse_component
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Derivation, Licence, PublisherClass, RobotsState, Terms
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.manufacturers.jumper import JUMPER, NO_TEXT_SPECIFICATION, SITEMAP, needed_fields, specification_html
from rotorforge_scrape.discovery import parse_sitemap
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.robots import Group, Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FIXTURES, FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 9, 23, 0, tzinfo=UTC)
FX = "jumper-rc.com"
WWW = "https://www.jumper-rc.com/"
PAGES_SITEMAP = WWW + "wp-sitemap-posts-page-1.xml"
T15, TLITE, RXMINI, P16 = (WWW + p for p in ("transmitters/t15/", "transmitters/t-lite-v2/", "receivers/2-4ghz-elrs-rx-mini/", "p16-gemini-receiver-2/"))
PAGES = {T15: "product_t15_excerpt.html", TLITE: "product_t-lite-v2_excerpt.html", RXMINI: "product_2-4ghz-elrs-rx-mini_excerpt.html",
         P16: "product_p16-gemini-receiver-2_excerpt.html"}
XML, HTML = "application/xml; charset=UTF-8", "text/html; charset=UTF-8"
OMITTED = "\n<!-- [passage omitted] -->\n"
RF_ROW = "Built-in RF: ELRS,(915MHz/2.4GHz)"

# every product page of the saved page sitemap with the category its section gives, named by hand from the URL
HANDSETS = ("t20-3", "t-pro-s", "t-lite-v2", "t-pro-v2", "t14-3", "t20-2", "t20", "t14-2", "t15", "t-lite-v2-2", "bumblebee", "t12-max", "jumper-smart", "t15pro")
RECEIVERS = ("elrs-915", "r1-v2-mini-d16-3", "2-4ghz-elrs-rx-mini", "2-4ghz-elrs-rx-mini-se", "2-4-915-dual-band-expresslrs-receiver",
             "370m-915m-dual-band-expresslrs-receiver", "370m750m-dual-band-expresslrs-receiver")
FILED = {**{WWW + f"transmitters/{s}/": "radio" for s in HANDSETS}, **{WWW + f"receivers/{s}/": "receiver" for s in RECEIVERS},
         **{WWW + f"{s}/": "radio" for s in ("t22-duo", "t15-duo", "t18-h7")}, P16: "receiver"}

# the reads of 2026-11-09 behind the row and the fixtures, in the order made: the eight plain GETs behind the register's row, then the T20-2
# page the acquisition run saved (its Specification items written as headings, read by the engine's HTML parser, CAT-025):
# fixture -> (capture sha256, URL, time of the read)
T20_2 = WWW + "transmitters/t20-2/"
READS = {
    "robots.txt": ("927482d703b93ce891d8d7121abe56e3a71889408b13ac7c917b4b881403665f", WWW + "robots.txt", "2026-11-09T03:27:35+00:00"),
    "home_excerpt.html": ("350f7298f4a3c9ecfa2775ef64538b99d2863cb5baaaf77b6cd6008c67f035ed", WWW, "2026-11-09T03:28:49+00:00"),
    "wp-sitemap-posts-page-1.xml": ("2cd6e3699cd87c3933b190bf37b92dbf18c7af94a39d2918cc19d197d9c06919", PAGES_SITEMAP, "2026-11-09T03:30:03+00:00"),
    "wp-sitemap.xml": ("c688baa93178149e9742f641d87e036b87fbe641115355b5ec01dd8d6fbe9656", SITEMAP, "2026-11-09T03:33:05+00:00"),
    PAGES[T15]: ("770c92494675a89ed94d3a30305791417120b144dc6a3b042af8e9ccd6107f1a", T15, "2026-11-09T03:33:43+00:00"),
    PAGES[TLITE]: ("049dbf241cf0306a30435602fe2c84267f60827dda5dcb716b953f969ad92ce5", TLITE, "2026-11-09T03:35:01+00:00"),
    PAGES[RXMINI]: ("3b20db52ec8fad1ed8ad2cf978be1f87311905850f4ea44c0e249bc43441aff0", RXMINI, "2026-11-09T03:35:33+00:00"),
    PAGES[P16]: ("f1eb7fb2c1e4eaba3f07a5630a910f257aa3ceaf72cec4eb0320ce56d7d1fd66", P16, "2026-11-09T03:36:05+00:00"),
    "product_t20-2_excerpt.html": ("402b36d49137e9b40c729807aa250b10531853fe7f1addd5d3d1d21e19c6f16a", T20_2, "2026-11-09T04:25:55+00:00"),
}
WHOLE = ("robots.txt", "wp-sitemap.xml", "wp-sitemap-posts-page-1.xml")  # kept byte for byte; the others are excerpts


def capture_name(fixture: str) -> str:
    """The file CaptureStore filed the fixture's body as: its sha256 and the extension of its content type."""
    ext = "txt" if fixture == "robots.txt" else "xml" if fixture.endswith(".xml") else "html"
    return f"{READS[fixture][0]}.{ext}"


def captures_dir() -> Path | None:
    """The folder that holds the index and the nine captures on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / "www.jumper-rc.com"
        if (folder / "index.jsonl").is_file() and all((folder / capture_name(n)).is_file() for n in READS):
            return folder
    return None


CAPTURES = captures_dir()
on_the_captures = pytest.mark.skipif(CAPTURES is None, reason="the captures of 2026-11-09 live under catalog_data/raw/www.jumper-rc.com (git-ignored) on the machine that read them")


def page_text(markup: str) -> str:
    """The text a reader sees: scripts and styles dropped, every tag and comment read as a space, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<(script|style)\b.*?</\1>", " ", markup, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 9), content_type=HTML, sha256="0" * 64, path="/tmp/jumper.html")


def parse(url: str, category: str, mpn: str, name: str | None = None, html: str | None = None):
    body = html if html is not None else fixture_text(FX, PAGES[url])
    return JUMPER.parse_specs(capture(url), body.encode("utf-8"), category, mpn, name)


def session_with_the_sitemaps() -> FakeSession:
    sess = FakeSession()
    sess.add(SITEMAP, 200, fixture_bytes(FX, "wp-sitemap.xml"), XML)
    sess.add(PAGES_SITEMAP, 200, fixture_bytes(FX, "wp-sitemap-posts-page-1.xml"), XML)
    return sess


def runtime_for(tmp_path: Path, sess: FakeSession):
    return make_runtime(tmp_path, sess, NOW, robots_texts={"www.jumper-rc.com": fixture_text(FX, "robots.txt")})


# ---------------------------------------------------------------- the register row and its evidence

def test_jumper_is_a_built_adapter_with_its_register_row():
    a = JUMPER
    assert REGISTRY["jumper"] is a and a in adapters(kind="manufacturer", status="built")
    assert (a.publisher, a.brand, a.kind, a.platform, a.route, a.licence, a.publisher_class) == (
        "Jumper", "Jumper", "manufacturer", "custom", AccessRoute.HTTP, Licence.UNKNOWN, PublisherClass.MANUFACTURER)
    assert a.seeds == (SITEMAP,) == (WWW + "wp-sitemap.xml",) and a.hosts == ("jumper-rc.com",) and a.file_hosts == () and a.note
    assert adapter_for_url(T15, kind="manufacturer") is a and {x.name for x in adapters_for_host("www.jumper-rc.com")} == {"jumper"}
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    assert [r["host"] for r in data["hosts"]].count("jumper-rc.com") == 1
    reg = Register()
    row = reg.rule_for_host("www.jumper-rc.com")  # every page was read at www.; the bare host shares the row
    assert row is not None and row.host == "jumper-rc.com" and (row.publisher, row.publisher_class) == ("Jumper", "manufacturer")
    assert (row.terms, row.cost, row.robots, row.access, row.licence, row.read_on, row.override) == (
        Terms.SILENT, CostClass.FREE, RobotsState.ALLOWED, AccessRoute.HTTP, Licence.UNKNOWN, "2026-11-09", None)
    assert row.allowed and reg.cost_flag(SITEMAP) is None and a.licence == row.licence  # silent: read at the robots pacing, nobody asked
    for url in (WWW, WWW + "robots.txt", SITEMAP, PAGES_SITEMAP, *PAGES, "https://jumper-rc.com/transmitters/t15/"):
        assert reg.check(url) is row, url
    for host in a.hosts + a.file_hosts:  # the registry consistency rule (tests_scrape/test_adapters.py) for this adapter
        assert reg.rule_for_host(host) is not None
        reg.check(f"https://{host}/")


def test_the_register_note_quotes_the_saved_pages():
    """The verdict rests on the saved pages, not on the note: the generator tag, the footer's address, e-mail, copyright line and link
    list are the home page's own; the 105 pages and the root product pages are the page sitemap's; the robots rules are the file's;
    the three Specification rows are the T15 page's."""
    note = Register().rule_for_host("jumper-rc.com").note
    home = fixture_text(FX, "home_excerpt.html")
    text = page_text(home)
    assert '<meta name="generator" content="WordPress 6.6.11" />' in note and '<meta name="generator" content="WordPress 6.6.11" />' in home
    for quote in ("Copyright © 2020 Jumper. All Right Reserved.", "support@jumper-rc.com", "Changzhou, Jiangsu, China"):
        assert quote in note and quote in text, quote
    footer = home[home.index("<p>08B, Zhonglou"):]
    assert [t for _u, t in re.findall(r'<li><a href="([^"]+)"><(?:strong|b)>([^<]+)</(?:strong|b)></a></li>', footer)] == ["Home", "Contact", "Support", "About Us", "Download"]
    assert "a link list of Home, Contact, Support, About Us and Download" in note
    assert '"privacy_error":"You must accept the privacy policy"' in home and "The newsletter form's script carries 'You must accept the privacy policy'" in note
    pages, children = parse_sitemap(fixture_bytes(FX, "wp-sitemap-posts-page-1.xml"))
    assert len(pages) == len(set(pages)) == 105 and children == [] and "lists 105 published pages" in note
    assert [u for u in pages if re.search(r"term|condition|privacy|legal|polic", u)] == []  # no terms, conditions, privacy or legal page
    assert WWW + "jumper-warranty/" in pages and "(the warranty page, /jumper-warranty/, was not read)" in note
    for root in ("t15-duo", "t18-h7", "t22-duo", "p16-gemini-receiver-2"):
        assert WWW + root + "/" in pages and f"/{root}/" in note, root
    index_pages, index_children = parse_sitemap(fixture_bytes(FX, "wp-sitemap.xml"))
    assert index_pages == [] and PAGES_SITEMAP in index_children and "the page child of the /wp-sitemap.xml index that robots.txt names" in note
    t15 = page_text(fixture_text(FX, PAGES[T15]))
    for quote in (RF_ROW, "Transmission power: Max 1000mW", "Weight: 481g (battery not included)"):
        assert f"'{quote}'" in note and quote in t15, quote
    robots = fixture_text(FX, "robots.txt")
    for quote in ("Disallow: /go/", "Disallow: /wp-admin/", "Allow: /wp-admin/admin-ajax.php", "Sitemap: https://www.jumper-rc.com/wp-sitemap.xml"):
        assert f"'{quote}'" in note and quote in robots, quote
    assert "(SEO Ultimate's Link Mask Generator)" in note and robots.startswith("# Added by SEO Ultimate's Link Mask Generator module")
    assert f"robots.txt ({len(fixture_bytes(FX, 'robots.txt'))} bytes)" in note and "Crawl-delay" not in robots and "no Crawl-delay" in note
    for words in ("No terms are published", "Silent: read at the robots pacing, nobody is asked", "so the licence is unknown", "Eight plain GETs",
                  "at least 30 s apart", "the bare host was not asked and shares this row"):
        assert words in note, words


def test_robots_fixture_matches_the_register_claim():
    """The row says robots 'allowed': the saved file holds two `*` groups and gives our token none of its own; RFC 9309 §2.2.1 reads
    them as one group. Each group alone and the two combined allow the eight reads, every other product page the adapter files and the
    sitemaps, so the verdict does not rest on how a parser joins them. The first group bars the SEO plugin's /go/ link mask, the second
    /wp-admin/ (admin-ajax.php excepted), the combined group both. The file names the sitemap index and sets no crawl delay."""
    text = fixture_text(FX, "robots.txt")
    robots = Robots.parse(text)
    assert [(g.agents, [(r.allow, r.pattern) for r in g.rules], g.crawl_delay) for g in robots.groups] == [
        (["*"], [(False, "/go/")], None), (["*"], [(False, "/wp-admin/"), (True, "/wp-admin/admin-ajax.php")], None)]
    first, second = (Robots([g], []) for g in robots.groups)
    combined = Robots([Group(["*"], [r for g in robots.groups for r in g.rules])], [])  # RFC 9309 §2.2.1: groups that match one agent are one group
    for reading in (first, second, combined, robots):  # `robots` is the parser's own reading of the file
        for u in (*(READS[n][1] for n in READS), *FILED, WWW + "wp-sitemap-posts-us_portfolio-1.xml", WWW + "wp-admin/admin-ajax.php"):
            assert reading.allowed(u), u
    for u in (WWW + "go/", WWW + "go/a-link"):
        assert not first.allowed(u) and second.allowed(u) and not combined.allowed(u) and not robots.allowed(u), u
    for u in (WWW + "wp-admin/", WWW + "wp-admin/options.php"):
        assert first.allowed(u) and not second.allowed(u) and not combined.allowed(u), u
    rc = RobotsCache(None)
    rc.load_text("www.jumper-rc.com", text)
    assert all(rc.allowed(READS[n][1]) for n in READS) and not rc.allowed(WWW + "go/a-link")
    assert rc.sitemaps("www.jumper-rc.com") == [SITEMAP] and rc.crawl_delay("www.jumper-rc.com") is None
    assert rc.verdict(T15) == RobotsState.ALLOWED == Register().rule_for_host("jumper-rc.com").robots


# ---------------------------------------------------------------- discovery and naming

def test_discovery_files_the_product_pages_of_the_saved_sitemaps(tmp_path):
    """The seed is the index robots.txt names; its page child lists 105 pages, of which the 25 product pages are filed with the
    category their URL gives and no MPN (the page's own title names it at fetch). The index's three other children answer 404 here,
    which is no error."""
    sess = session_with_the_sitemaps()
    rt = runtime_for(tmp_path, sess)
    rep = jobs.discover("jumper", rt=rt)
    assert rep["errors"] == [] and rep["added"] == len(FILED) == 25
    children = [WWW + n for n in ("wp-sitemap-posts-page-1.xml", "wp-sitemap-posts-us_portfolio-1.xml", "wp-sitemap-taxonomies-us_portfolio_tag-1.xml", "wp-sitemap-users-1.xml")]
    assert sess.urls() == [SITEMAP, *children]
    fr = Frontier(rt.settings.frontier_dir, "jumper")
    assert {u: (r.kind, r.meta.get("category"), r.meta.get("mpn")) for u, r in fr.records.items()} == {u: ("product", c, None) for u, c in FILED.items()}


def test_the_section_names_the_category_and_the_page_title_the_mpn():
    pages = parse_sitemap(fixture_bytes(FX, "wp-sitemap-posts-page-1.xml"))[0]
    assert {u: JUMPER.category_of(u) for u in pages if JUMPER.is_product_url(u)} == FILED
    # the other 80 pages name no part and are no product URLs: section and listing pages, modules, accessories, the drone, the plane,
    # certificates (with a model code in their slug) and the site's own pages
    others = [u for u in pages if u not in FILED]
    assert len(others) == 80 and not any(JUMPER.is_product_url(u) or JUMPER.category_of(u) for u in others)
    for u in ("transmitters/", "receivers/", "products/", "modules/jumper-2-4g-elrs-tx-module/", "accessories/t20-mainboard/", "fpv-drone/x68t-micro-fpv-drone/",
              "paper-plane/rc-paper-plane/", "t15-ce-certificate/", "t14-rohs/", "t12-fcc-certificate/", "bumblebee-fcc/", "t0-equipment-type-approval-certificate/",
              "jumper-warranty/", "troubleshooting/", "download/"):
        assert WWW + u in others, u
    # the same page with a query or a fragment is no second product; the bare host is the same site; another host is not Jumper's
    for u in (T15 + "?x=1", T15 + "#specification", "https://other.example/transmitters/t15/"):
        assert not JUMPER.is_product_url(u), u
    assert JUMPER.is_product_url("https://jumper-rc.com/transmitters/t15/") and JUMPER.is_product_url(WWW + "transmitters/t15")
    assert JUMPER.category_of("https://other.example/transmitters/t15/") is None
    # a title alone names no category; at the root a title may say receiver (synthetic pages of the root's shape)
    assert JUMPER.category_of(None, None, "T15") is None and JUMPER.category_of(title="T15 Panel transparent case") is None
    assert JUMPER.category_of(WWW + "t30-a-page/", None, "T30 Receiver") == "receiver" and JUMPER.category_of(WWW + "t30-a-page/") == "radio"
    assert JUMPER.category_of(WWW + "p20-a-page/") is None  # a P code that does not say receiver
    # the MPN is the page's own title in capitals, the title tag's suffix removed; no SKU and no slug names it
    assert JUMPER.mpn_of("T15") == JUMPER.mpn_of("T15 | jumper-rc") == "T15" and JUMPER.mpn_of("T-Lite V2") == "T-LITE V2"
    assert JUMPER.mpn_of("2.4GHz   ELRS RX MINI-SE") == "2.4GHZ ELRS RX MINI-SE" and JUMPER.mpn_of("   ") is None
    for args in ((None, "SKU-1"), (None, None, "t20-2"), (None, None, T15), (None, None, "t15")):
        assert JUMPER.mpn_of(*args) is None, args


@pytest.mark.parametrize("url, category, mpn, title", [
    (T15, "radio", "T15", "T15"),
    (TLITE, "radio", "T-LITE V2", "T-Lite V2"),
    (RXMINI, "receiver", "2.4GHZ ELRS RX MINI", "2.4GHZ ELRS RX MINI"),
    (P16, "receiver", "P16 GEMINI RECEIVER", "P16 GEMINI RECEIVER"),
])
def test_each_saved_page_names_its_part(url, category, mpn, title):
    """The pages carry no JSON-LD: the category comes from the URL, the MPN from the Open Graph title (the P16 page has no h1)."""
    assert JUMPER.name_from_page(fixture_text(FX, PAGES[url]), url) == {
        "title": title, "category": category, "mpn": mpn, "named_by": {"category": "URL", "mpn": "Open Graph title"}, "held": None}


# ---------------------------------------------------------------- parse_specs

def test_the_t15_specification_gives_protocol_mass_and_size():
    rec = parse(T15, "radio", "T15", "T15")
    assert (rec.name, rec.brand, rec.mpn, rec.category, rec.source.publisher, rec.source.url) == ("Jumper T15", "Jumper", "T15", "radio", "Jumper", T15)
    assert rec.fields == {"mass_g": 481.0, "dims": {"l_mm": 185.0, "w_mm": 175.0, "h_mm": 79.0}, "protocol": "ELRS"}
    assert rec.derivation == Derivation.PARSED_HTML and rec.field_derivation == {"protocol": Derivation.PARSED_HTML} and is_held(rec) is None
    # the engine's typing names the row it keeps raw (a flight controller's MCU, no field of a radio) before the adapter's notes
    assert rec.notes == ["kept raw: 'MCU' reads as mcu, which a radio does not carry", f"protocol 'ELRS' from '{RF_ROW}'",
                         (f"bands_mhz not read from '{RF_ROW}': it names 915 MHz and 2400 MHz, which does not say whether one handset transmits on all of "
                          "them or each version on one")]
    # printed rows without a field of the radio schema travel unmapped: the transmit power, and the MCU the normaliser maps on any page
    assert rec.unmapped == {"Screen size": "3.5″ IPS display, 480*320 resolution", "Rocker Stick Size": "Standard professional gimbal",
                            "Hall Sensor gimbals": "Hall sensor / RDC90 high-precision gimbal", "Transmission power": "Max 1000mW",
                            "External module interface": "Reserved JR MODULE slot", "TF card": "Built-in chip storage (officially recommended by EDGETX)",
                            "Working voltage": "6-8.4V", "Battery": "2×21700 battery (not included)", "MCU": "STM32F429IGT6"}
    d = rec.to_component_dict()
    assert set(d["provenance"]) == set(rec.fields) and d["datasheet_url"] == T15 and d["id"] == rec.component_id() and d["id"].startswith("RF-RAD-")
    assert all((p["source_id"], p["derivation"], p["retrieved_at"]) == (rec.source.id, "parsed_html", "2026-11-09") for p in d["provenance"].values())
    radio = parse_component(d)
    assert isinstance(radio, GroundItem) and (radio.protocol, radio.bands_mhz, radio.mass_g) == ("ELRS", [], 481.0)
    assert radio.is_sourced({rec.source.id: PublisherClass.MANUFACTURER}) and validate_all([radio]).errors(radio.id) == []
    assert needed_fields("radio") == ["protocol"] and needed_fields("receiver") == ["protocol", "band_mhz", "mass_g"]


@pytest.mark.parametrize("printed, fields, note", [
    ("ELRS 2.4GHz", {"protocol": "ELRS", "bands_mhz": [2400.0]}, "bands_mhz 2400 from 'Built-in RF: ELRS 2.4GHz'"),
    ("ExpressLRS 915MHz", {"protocol": "ELRS", "bands_mhz": [915.0]}, "bands_mhz 915 from 'Built-in RF: ExpressLRS 915MHz'"),
    ("ELRS 2.4G (1000mW)", {"protocol": "ELRS", "bands_mhz": [2400.0]}, "bands_mhz 2400 from 'Built-in RF: ELRS 2.4G (1000mW)'"),
    ("ELRS 2.4G/915", {"protocol": "ELRS"}, ("bands_mhz not read from 'Built-in RF: ELRS 2.4G/915': it names 2400 MHz beside a figure without a unit (915), "
                                            "which does not say which band one handset transmits on")),
    ("ELRS", {"protocol": "ELRS"}, "bands_mhz not read from 'Built-in RF: ELRS': it names no band"),
])
def test_the_built_in_rf_row_gives_one_band_or_none(printed, fields, note):
    """Synthetic: the saved T15 page with its Built-in RF row edited. One band with its unit is read; a band beside a figure without
    a unit, or no band, is not, and the note says why. A row the adapter read leaves the unmapped rows."""
    html = fixture_text(FX, PAGES[T15])
    assert RF_ROW in html
    rec = parse(T15, "radio", "T15", html=html.replace(RF_ROW, "Built-in RF: " + printed))
    assert {k: rec.fields[k] for k in ("protocol", "bands_mhz") if k in rec.fields} == fields and note in rec.notes
    assert is_held(rec) is None and "Built-in RF" not in rec.unmapped and rec.fields["mass_g"] == 481.0


@pytest.mark.parametrize("printed", ["JP4IN1 Multi-protocol", "ELRS / JP4IN1", "ELRS, multi-protocol module", "D16", "2.4GHz"])
def test_a_handset_whose_rf_row_names_no_single_elrs_link_is_held(printed):
    """Synthetic: the saved T15 page with its Built-in RF row edited to name a multiprotocol module, ELRS beside another link, or no
    link: the schema's one protocol field cannot hold several, so no protocol is read and the handset is held for want of it."""
    rec = parse(T15, "radio", "T15", html=fixture_text(FX, PAGES[T15]).replace(RF_ROW, "Built-in RF: " + printed))
    assert "protocol" not in rec.fields and is_held(rec) == "the Specification prints no protocol, which the radio needs"


@pytest.mark.parametrize("url, category, mpn, main_text", [
    (TLITE, "radio", "T-LITE V2", "T-Lite V2 Home Transmitters T-Lite V2"),
    (RXMINI, "receiver", "2.4GHZ ELRS RX MINI", "2.4GHZ ELRS RX MINI Home Receivers 2.4GHZ ELRS RX MINI"),
    (P16, "receiver", "P16 GEMINI RECEIVER", "[/vc_column_text][/vc_column][/vc_row]"),
])
def test_a_page_whose_description_is_pictures_is_held(url, category, mpn, main_text):
    """The only text in these pages' main section is the title and breadcrumbs (the P16 page: a stray WPBakery shortcode); the rest
    is pictures from the site's uploads. No Specification: held, nothing read."""
    html = fixture_text(FX, PAGES[url])
    main = html[html.index("<main"):html.index("</main>")]
    assert page_text(main) == main_text and re.search(r"<img\b[^>]*wp-content/uploads/", main) and specification_html(html) is None
    rec = parse(url, category, mpn)
    assert rec.fields == {} and rec.unmapped == {} and is_held(rec) == NO_TEXT_SPECIFICATION and rec.source.url == url


def test_a_specification_without_a_field_its_category_needs_is_held_and_a_table_is_read():
    """Synthetic: the T15's Specification filed as a receiver gives mass and size but no protocol or band (the Built-in RF readings
    are a handset's), so it is held; a Specification printed as a table on a placeholder page is read like the list."""
    rec = parse(T15, "receiver", "T15")
    assert rec.fields == {"mass_g": 481.0, "dims": {"l_mm": 185.0, "w_mm": 175.0, "h_mm": 79.0}}
    assert is_held(rec) == "the Specification prints no protocol, band_mhz, which the receiver needs"
    table = ("<html><body><main><h2>Specification</h2><table><tr><td>Built-in RF</td><td>ELRS 2.4GHz</td></tr><tr><td>Weight</td><td>390g</td></tr>"
             "</table></main></body></html>")
    rec = parse(WWW + "transmitters/a-handset/", "radio", "A-HANDSET", html=table)
    assert rec.fields == {"mass_g": 390.0, "protocol": "ELRS", "bands_mhz": [2400.0]} and is_held(rec) is None and rec.name == "Jumper A-HANDSET"


# ---------------------------------------------------------------- the whole route on the fake session

def test_refresh_writes_the_t15_and_holds_the_three_picture_pages(tmp_path):
    sess = session_with_the_sitemaps()
    for url, name in PAGES.items():
        sess.add(url, 200, fixture_bytes(FX, name), HTML)
    rt = runtime_for(tmp_path, sess)
    jobs.discover("jumper", rt=rt)
    rep = jobs.refresh_specs("jumper", rt=rt)
    assert rep["errors"] == [] and rep["blocked"] == 0 and rep["fetched"] == 4 and rep["gone"] == len(FILED) - 4  # the other product pages answer 404 here
    assert rep["named_from_page"] == 4 and rep["candidates"] == 1 and rep["linked"] == 0  # no PDF is linked from the pages read
    assert {h["url"]: h["why"] for h in rep["held"]} == {TLITE: NO_TEXT_SPECIFICATION, RXMINI: NO_TEXT_SPECIFICATION, P16: NO_TEXT_SPECIFICATION}
    sources, comps = read_candidates(rep["candidates_file"])
    assert len(comps) == 1 and len(sources) == 1
    c, src = comps[0], sources[0]
    assert (c["category"], c["brand"], c["mpn"], c["name"], c["protocol"], c["mass_g"], c["datasheet_url"]) == ("radio", "Jumper", "T15", "Jumper T15", "ELRS", 481.0, T15)
    assert "bands_mhz" not in c and c["notes"].startswith("Named from the page: MPN T15 from the Open Graph title")
    assert (src.publisher, src.publisher_class, src.terms, src.licence, src.access, src.robots, src.cost, src.url) == (
        "Jumper", PublisherClass.MANUFACTURER, Terms.SILENT, Licence.UNKNOWN, AccessRoute.HTTP, RobotsState.ALLOWED, CostClass.FREE, T15)


# ---------------------------------------------------------------- the fixtures

def test_the_fixture_folder_and_its_readme_rows():
    """Nine files (the eight reads behind the register's row and the T20-2 page the acquisition run saved), each with its README row
    naming the capture it is cut from (by sha256) and its own size; the excerpts' passage counts are the rows' own."""
    names = sorted(p.name for p in (FIXTURES / FX).iterdir())
    assert names == sorted(READS)
    rows = {line.split("`")[1]: line for line in (FIXTURES / "README.md").read_text().splitlines() if line.startswith(f"| `{FX}/")}
    assert set(rows) == {f"{FX}/{n}" for n in names}
    for name in names:
        row = rows[f"{FX}/{name}"]
        assert f"`catalog_data/raw/www.jumper-rc.com/{READS[name][0][:8]}…" in row and f"({len(fixture_bytes(FX, name)):,} B)" in row, name
        assert READS[name][2][11:19] + " UTC" in row, name
        if name not in WHOLE:
            count = fixture_bytes(FX, name).decode("utf-8").count(OMITTED) + 1
            words = {3: "three", 4: "four", 6: "six", 7: "seven", 8: "eight"}[count]
            assert f"{words} verbatim passages" in row or (name == PAGES[RXMINI] and "the same seven passages" in row), name


@on_the_captures
def test_the_fixtures_are_verbatim_copies_and_excerpts_of_their_captures():
    """Provenance on the machine that read the pages: each capture is the file CaptureStore filed (its sha256 is its name; its first
    row in index.jsonl gives the URL, the status, the time and the size; no redirect, no block), the reads were at least 30 s apart,
    the whole files are the captures byte for byte and every excerpt passage occurs once in its capture, in page order. On the whole
    pages: the home page links no terms, conditions, privacy or legal page and its only privacy wording is the newsletter script's;
    the picture pages' main sections hold no other text and 14, 5 and 12 pictures; the whole T15 page parses as its excerpt does."""
    assert CAPTURES is not None
    index: dict[str, dict] = {}
    for line in (CAPTURES / "index.jsonl").read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            index.setdefault(r["sha256"], r)  # the first read of each body; a later crawl appends rows
    times = []
    for name, (sha, url, at) in READS.items():
        body = (CAPTURES / capture_name(name)).read_bytes()
        assert hashlib.sha256(body).hexdigest() == sha, name
        row = index[sha]
        assert (row["url"], row["status"], row["fetched_at"], row["size"]) == (url, 200, at, len(body)), name
        assert "x-final-url" not in row["headers"] and "x-rotorforge-blocked" not in row["headers"], name
        times.append(datetime.fromisoformat(at))
        kept = fixture_bytes(FX, name)
        if name in WHOLE:
            assert kept == body, name
        else:
            pieces = kept.split(OMITTED.encode())
            assert all(body.count(p) == 1 for p in pieces), name
            assert [body.index(p) for p in pieces] == sorted(body.index(p) for p in pieces), name
    assert min((b - a).total_seconds() for a, b in zip(times, times[1:])) >= 30
    home = (CAPTURES / capture_name("home_excerpt.html")).read_bytes().decode("utf-8")
    anchors = re.findall(r"<a\b[^>]*?\bhref=[\"']([^\"']*)[\"'][^>]*>(.*?)</a>", home, flags=re.S)
    legal = re.compile(r"term|condition|privacy|legal|polic", re.I)
    assert len(anchors) > 50 and [(u, page_text(t)) for u, t in anchors if legal.search(u) or legal.search(page_text(t))] == []
    script = home[home.index('<script type="text/javascript" id="newsletter-subscription-js-extra">'):]
    assert home.lower().count("privacy") == script.lower().count("privacy") == 2  # "privacy_error" and its message, in the newsletter script only
    for name, pictures, text in ((PAGES[TLITE], 14, "T-Lite V2 Home Transmitters T-Lite V2"), (PAGES[RXMINI], 5, "2.4GHZ ELRS RX MINI Home Receivers 2.4GHZ ELRS RX MINI"),
                                 (PAGES[P16], 12, "[/vc_column_text][/vc_column][/vc_row]")):
        page = (CAPTURES / capture_name(name)).read_bytes().decode("utf-8")
        main = page[page.index("<main"):page.index("</main>")]
        assert page_text(main) == text and specification_html(page) is None, name
        assert len(set(re.findall(r"<img\b[^>]*?\b(?:data-src|src)=\"(https://www\.jumper-rc\.com/wp-content/uploads/[^\"]+)\"", main))) == pictures, name
    whole = (CAPTURES / capture_name(PAGES[T15])).read_bytes().decode("utf-8")
    a, b = parse(T15, "radio", "T15", "T15", html=whole), parse(T15, "radio", "T15", "T15")
    assert whole.count("Specification</h2>") == 1 and (a.fields, a.notes, a.unmapped) == (b.fields, b.notes, b.unmapped)
