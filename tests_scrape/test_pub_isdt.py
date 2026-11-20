"""ISDT (isdt.co), package pub-isdt: the register row and the evidence behind it (terms silent: ISDT publishes no terms, and the one
policy its footer links covers the warranty; robots.txt allows every path; licence unknown), discovery from the saved English home
page's product menu (the Hobby group's cards, named from the menu: the AC, AC+DC and DC charger subcategories are chargers), and
`parse_specs` on three saved product pages of three menu subcategories: the K4 (AC+DC), the X16 (AC) and the 608PD (DC) give
cells_max, mass and dimensions, the K4 and X16 channels, the 608PD power_w. The same K4 page at the bare URL the sitemap lists is the
Chinese page and is held; the manual PDFs every page's Support menu links are held. Nine GETs on 2026-11-09 between 03:22 and 03:35
UTC, plain requests with the user agent 'Rotorforge/0.1 (+kohihamed3@gmail.com; catalogue research)', at least seven seconds apart,
no redirect met, each body filed verbatim by CaptureStore under catalog_data/raw/www.isdt.co/ (tests_scrape/fixtures/README.md lists
the excerpts). The few inputs edited inside a test are labelled synthetic. The test marked `on_the_captures` checks the fixtures
against the captures on the machine that holds them and is skipped elsewhere. No test opens the network (the conftest blocks sockets)
or starts a browser."""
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
from rotorforge_engine.catalog.ingest.html_tables import spec_pairs
from rotorforge_engine.catalog.ingest.normalise import canonical_key, normalise_record
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema.components import GroundItem, parse_component
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Derivation, Licence, PublisherClass, RobotsState, Terms
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.manufacturers.isdt import (
    ISDT,
    MANUAL_PDF,
    NO_LIPO_CELLS,
    NO_SPEC_TABLE,
    channels_of,
    lipo_cells_max,
    menu_cards,
    single_power,
    spec_table,
)
from rotorforge_scrape.discovery import parse_sitemap
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 9, 23, 0, tzinfo=UTC)
FX = "isdt.co"
SITE = "https://www.isdt.co/"
HOME = SITE + "?lang=en"
K4 = SITE + "k4.html?lang=en"
X16 = SITE + "x16.html?lang=en"
PD608 = SITE + "608pd.html?lang=en"
K4_BARE = SITE + "k4.html"  # the form the sitemap lists
PAGES = {K4: "product_k4_en_excerpt.html", X16: "product_x16_en_excerpt.html", PD608: "product_608pd_en_excerpt.html"}
TITLES = {K4: "K4 DC 1200W/AC 400W Dual-Channel Smart Charger", X16: "X16 2200W Dual-Channel Smart Charger For 16S Battery Pack",
          PD608: "608PD Compact 240W Smart Charger With USB-C PD Power Input"}
ROBOTS = (FX, "robots.txt")
COPYRIGHT = "Copyright © 2025 Isdt Inc. All rights reserved."
WARRANTY = "you can enjoy the warranty service within 180 days after leaving the factory"
OMITTED = "\n<!-- [passage omitted] -->\n"

# every Hobby card of the saved menu, named by hand from the card's subcategory and model name: (category, MPN)
NAMED: dict[str, tuple[str | None, str | None]] = {
    SITE + "b80-b60.html?lang=en": ("charger", None),  # one card for two models: no MPN, held for a human
    X16: ("charger", "X16"),
    SITE + "d2-2.html?lang=en": ("charger", "D2"),  # the slug carries WordPress's duplicate suffix; the model name is the D2
    SITE + "k2air.html?lang=en": ("charger", "K2-AIR"),
    K4: ("charger", "K4"),
    SITE + "608ac.html?lang=en": ("charger", "608AC"),
    SITE + "q6-retro.html?lang=en": ("charger", "Q6-RETRO"),
    PD608: ("charger", "608PD"),
    SITE + "p10-p20.html?lang=en": ("charger", None),  # two models
    SITE + "qseries.html?lang=en": ("charger", None),  # a series page
    SITE + "e625.html?lang=en": (None, "E625"),  # 'Others': a six-channel charger the menu does not file with the pack chargers
    SITE + "esc70.html?lang=en": (None, None),  # 'Others': a brushed ESC page for two models
    SITE + "safe.html?lang=en": (None, "PC-4860S"),  # 'Others': a parallel charging board
    SITE + "sp2417.html?lang=en": (None, None),  # 'Power Supply', two models
    SITE + "sp3060-2.html?lang=en": (None, "SP3060"),  # 'Power Supply'
}

# the nine captures of 2026-11-09, named by their sha256 as CaptureStore filed them: fixture -> (capture, URL, time, whole or excerpt)
CAPTURES = {
    "robots.txt": ("172f346f4475ce8cad35fae63a9d4da4a92aa5b970fe74796fe0ae59c63bce87.txt", SITE + "robots.txt", "03:22:41", "whole"),
    "home_en_excerpt.html": ("e9fc90fe3afcb33f0f19f063247b1fc8c996db7dd4ec59a405ed74df2a5e6623.html", HOME, "03:22:58", "excerpt"),
    "service_en_excerpt.html": ("d446777a42d60fbdf34092ab5ce4c1ed15c47bc162553108cf0df73c61127554.html", SITE + "service?lang=en", "03:24:05", "excerpt"),
    "sitemap_index.xml": ("113ba94320ac8c55083f86cf4b487bcfd58c4f8ac8277631ff50d943e0f3a8c4.xml", SITE + "sitemap_index.xml", "03:27:01", "whole"),
    "post-sitemap_excerpt.xml": ("35d5395882c24d43489fce307ed1fc543308232329b0060dae547db3ac462f1c.xml", SITE + "post-sitemap.xml", "03:27:38", "excerpt"),
    "product_k4_en_excerpt.html": ("8403a42896ab53b74be641724bb318ffde7751ab07790d2e341a3418583a1834.html", K4, "03:27:59", "excerpt"),
    "product_x16_en_excerpt.html": ("496fe630b96ae2f504486433b6eeb0b4ceb67f49595077ffffd576dd6d973e2c.html", X16, "03:30:19", "excerpt"),
    "product_608pd_en_excerpt.html": ("f5d6fc8e6704ee4a3998d2dff9bdedb37c058dd8e875cd16ac66768e0808b5b5.html", PD608, "03:31:12", "excerpt"),
    "product_k4_zh_excerpt.html": ("7d81edfa6e5b5ffe067738c8757a1b808b057accedcdf8719ef6505f0723cc7e.html", K4_BARE, "03:35:14", "excerpt"),
}


def captures_dir() -> Path | None:
    """The folder that holds the nine captures on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / "www.isdt.co"
        if all((folder / c[0]).is_file() for c in CAPTURES.values()):
            return folder
    return None


CAPTURE_DIR = captures_dir()
on_the_captures = pytest.mark.skipif(CAPTURE_DIR is None, reason="the captures of 2026-11-09 live under catalog_data/raw/www.isdt.co (git-ignored) on the machine that read them")


def capture(url: str, content_type: str = "text/html; charset=UTF-8", path: str = "/tmp/isdt.html") -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 9), content_type=content_type, sha256="0" * 64, path=path)


def parse(url: str, mpn: str, html: str | None = None, category: str = "charger"):
    body = html if html is not None else fixture_text(FX, PAGES[url])
    return ISDT.parse_specs(capture(url), body.encode("utf-8"), category, mpn, TITLES.get(url))


def visible(markup: str) -> str:
    """The text a reader sees: scripts dropped, every tag read as a space, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<script\b.*?</script>", " ", markup, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def footer(markup: str) -> str:
    return markup[markup.index('<footer id="sidt-footer">'):markup.index("</footer>")]


def runtime(tmp_path: Path, sess: FakeSession):
    return make_runtime(tmp_path, sess, NOW, robots_texts={"www.isdt.co": fixture_text(*ROBOTS)})


# ---------------------------------------------------------------- the register row and its evidence

def test_isdt_is_a_built_http_adapter_with_its_register_row():
    a = ISDT
    assert REGISTRY["isdt"] is a and a in adapters(kind="manufacturer", status="built")
    assert (a.publisher, a.brand, a.kind, a.platform, a.route, a.licence, a.publisher_class) == (
        "ISDT", "ISDT", "manufacturer", "custom", AccessRoute.HTTP, Licence.UNKNOWN, PublisherClass.MANUFACTURER)
    assert a.seeds == (HOME,) and a.hosts == ("isdt.co",) and a.file_hosts == () and a.note
    assert adapter_for_url(K4, kind="manufacturer") is a and a in adapters_for_host("www.isdt.co")
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    assert [r["host"] for r in data["hosts"]].count("isdt.co") == 1
    reg = Register()
    rule = reg.check(K4)  # the register permits the product pages and the menu
    assert reg.check(HOME).host == "isdt.co" and reg.cost_flag(K4) is None
    assert (rule.terms, rule.robots, rule.access, rule.licence, rule.cost, rule.read_on, rule.publisher_class) == (
        Terms.SILENT, RobotsState.ALLOWED, AccessRoute.HTTP, Licence.UNKNOWN, CostClass.FREE, "2026-11-09", "manufacturer")
    for quote in (COPYRIGHT, "'After-sales service policy'", WARRANTY, "'User-agent: *' with an empty 'Disallow:'", "/cnpolicy.html", "og:locale zh_CN",
                  "isdtshop.com"):
        assert quote in rule.note, quote
    # the registry consistency rule for this adapter (tests_scrape/test_adapters.py checks every built adapter the same way)
    for host in a.hosts + a.file_hosts:
        assert reg.rule_for_host(host) is not None
        reg.check(f"https://{host}/")
    assert reg.rule_for_host("isdtshop.com") is None  # ISDT's shop is another host, not read


def test_the_saved_robots_file_carries_the_rows_claim():
    """The row says robots 'allowed': the saved file (Yoast's block) gives our token the '*' group with an empty Disallow, so the nine
    reads, the product pages in any language and the manual PDFs are allowed; AdsBot alone is barred; the sitemap index is named."""
    text = fixture_text(*ROBOTS)
    robots = Robots.parse(text)
    assert robots.group_for("Rotorforge").agents == ["*"] and not robots.allowed(K4, token="AdsBot")
    rc = RobotsCache(None)
    rc.load_text("www.isdt.co", text)
    for url in (SITE + "robots.txt", HOME, SITE + "service?lang=en", SITE + "sitemap_index.xml", SITE + "post-sitemap.xml", K4, X16, PD608, K4_BARE,
                SITE + "down/pdf/K4.pdf", SITE + "cnpolicy.html"):
        assert rc.allowed(url), url
    assert rc.sitemaps("www.isdt.co") == [SITE + "sitemap_index.xml"] and rc.crawl_delay("www.isdt.co") is None
    assert rc.verdict(K4) == RobotsState.ALLOWED and Register().rule_for_host("isdt.co").robots == RobotsState.ALLOWED


def test_the_saved_pages_publish_no_terms_and_a_warranty_only_policy():
    """Terms silent: the footer the pages carry lists no terms, conditions or privacy page and closes with the copyright line, the only
    rights statement (so the licence is unknown); the one policy it links is the after-sales service policy, which covers the
    warranty and says nothing on automated access, crawling or copying."""
    home, service = fixture_text(FX, "home_en_excerpt.html"), fixture_text(FX, "service_en_excerpt.html")
    for markup in (home, service):
        foot = visible(footer(markup))
        for link in ("Mall", "Device comparison", "After-sales service policy", "Discontinue", "Q & A", "Facebook", "YouTube", "Contact Us", "About Isdt", "NEWS"):
            assert link in foot, link
        assert foot.endswith(COPYRIGHT) and not re.search(r"terms|conditions|privacy|legal notice|licen", foot, re.I)
        assert '<a href="/service">After-sales service policy</a>' in markup
    assert "<title>After-sales service policy - ISDT</title>" in service
    policy = visible(service[service.index("<main>"):service.index("</main>")])
    assert policy.startswith("*For your interests, we strongly recommend that you purchase from official stores") and WARRANTY in policy
    assert policy.endswith("4.3 The product serial number is blurred, damaged or missing corners beyond recognition.")
    assert not re.search(r"scrap|crawl|robot|spider|automat|copy|reproduc|terms|licen", policy, re.I)
    for name in ("home_en_excerpt.html", "service_en_excerpt.html", *PAGES.values()):
        assert "licen" not in fixture_text(FX, name).lower(), name


def test_the_sitemap_lists_bare_urls_that_serve_the_chinese_page():
    """Why the sitemap is no seed: its post sitemap lists the products under bare URLs, without a language, beside advertisement, news,
    FAQ and policy posts, and names no product type; the bare K4 URL serves the Chinese page, which the adapter holds."""
    pages, children = parse_sitemap(fixture_bytes(FX, "sitemap_index.xml"))
    assert pages == [] and children == [SITE + f"{k}-sitemap.xml" for k in ("post", "page", "category", "post_tag", "author")]
    posts, _ = parse_sitemap(fixture_bytes(FX, "post-sitemap_excerpt.xml"))
    assert posts == [SITE, SITE + "pd60%e5%b9%bf%e5%91%8a.html", SITE + "newsrooms-20220210.html", SITE + "cnpolicy.html", SITE + "power-200-faq.html", K4_BARE]
    assert not any("lang=" in u for u in posts) and "hreflang" not in fixture_text(FX, "post-sitemap_excerpt.xml")
    assert not any(ISDT.is_product_url(u) for u in posts) and all("sitemap" not in s for s in ISDT.seeds)
    zh = fixture_text(FX, "product_k4_zh_excerpt.html")
    assert '<meta property="og:locale" content="zh_CN" />' in zh and '<link rel="canonical" href="https://www.isdt.co/k4.html" />' in zh
    pairs = spec_pairs(spec_table(zh) or "")
    assert pairs["重量:"] == "约1230g" and pairs["支持电池类型及串数:"].startswith("LiFe,LiIon,LiPo 1~8S")  # the K4's figures under Chinese keys
    assert normalise_record(pairs, "charger") == ({}, pairs)  # the engine's parser reads no Chinese key
    rec = ISDT.parse_specs(capture(K4_BARE), zh.encode("utf-8"), "charger", "K4")
    assert rec.fields == {} and is_held(rec) == ("the page is the zh_CN version (og:locale): a URL without ?lang=en serves the Chinese page, whose "
                                                 "specification keys the engine's parser does not read")


# ---------------------------------------------------------------- discovery and naming

def test_discovery_files_the_hobby_cards_of_the_saved_menu(tmp_path):
    sess = FakeSession()
    sess.add(HOME, 200, fixture_bytes(FX, "home_en_excerpt.html"), "text/html; charset=UTF-8")
    rt = runtime(tmp_path, sess)
    rep = jobs.discover("isdt", rt=rt)
    assert rep["errors"] == [] and rep["added"] == len(NAMED) == 15 and sess.urls() == [HOME]  # one request: the menu
    fr = Frontier(rt.settings.frontier_dir, "isdt")
    assert {u: (r.kind, r.meta["category"], r.meta["mpn"]) for u, r in fr.records.items()} == {u: ("product", c, m) for u, (c, m) in NAMED.items()}
    assert all(r.parent_url == HOME for r in fr.records.values())
    assert fr.records[K4].meta == {"title": TITLES[K4], "model": "K4", "product_type": "Hobby / AC+DC Charger", "category": "charger", "mpn": "K4"}
    # the Drones & Camcorders cards on the same menu are DJI-battery chargers: not filed
    assert SITE + "mc234.html?lang=en" not in fr.records and SITE + "uc342.html?lang=en" not in fr.records


def test_category_and_mpn_come_from_the_menu():
    home = fixture_text(FX, "home_en_excerpt.html")
    cards = menu_cards(home, HOME)
    assert [(c.group, c.subcategory, c.model) for c in cards[:2]] == [("Drones & Camcorders", "Drone charger", "MC234AC"), ("Drones & Camcorders", "Drone charger", "UC342")]
    assert cards[2].description == "3000W Smart Charger For 22S/16S Lithium Battery Pack" and cards[2].product_type == "Hobby / AC Charger"
    entries = dict(ISDT.index_entries(home, HOME))
    assert {u: (m["category"], m["mpn"]) for u, m in entries.items()} == NAMED
    assert {m["product_type"] for m in entries.values()} == {"Hobby / AC Charger", "Hobby / AC+DC Charger", "Hobby / DC Charger", "Hobby / Others", "Hobby / Power Supply"}
    # the menu's charger subcategories of the Hobby group name a charger; nothing else does, a title or URL alone included
    for pt in ("Hobby / AC Charger", "Hobby / AC+DC Charger", "Hobby / DC Charger"):
        assert ISDT.category_of(product_type=pt) == "charger"
    for pt in ("Hobby / Others", "Hobby / Power Supply", "Hobby", "Drones & Camcorders / Drone charger", "Desktop Power Supply", "AC Charger"):
        assert ISDT.category_of(product_type=pt) is None, pt
    for title in ("608PD - Power bank for laptop", "UC342 200W Three-Channel Intelligent Charger", TITLES[K4], "MC234AC DJI Mini 3/4 Drone Battery Intelligent Charger"):
        assert ISDT.category_of(K4, None, title) is None and ISDT.category_of(title=title) is None, title
    # MPN: the model name, or a page title's part before ' - '; never two models, a series, a slug or a SKU
    for title, mpn in (("K4", "K4"), ("X16", "X16"), ("Q6 Retro", "Q6-RETRO"), ("K2 Air", "K2-AIR"), ("PC-4860S", "PC-4860S"), ("K4 - ISDT", "K4"),
                       ("608PD - Power bank for laptop", "608PD"), ("K4 - ISDT-艾斯特", "K4"), (" 608PD", "608PD")):
        assert ISDT.mpn_of(title) == mpn, title
    for title in ("B80 / B60", "P10 / P20", "Q SERIES", "POWER 200 SERIES", "SP2417/SP2433", "N8/N16/N24", "BattAir Plugin", TITLES[K4], TITLES[X16], "", None):
        assert ISDT.mpn_of(title) is None, title
    assert ISDT.mpn_of(None, "SKU-1", "d2-2") is None and ISDT.mpn_of(None, None, "k4.html?lang=en") is None
    for url in (K4, X16, PD608, "https://isdt.co/k4.html?lang=en"):
        assert ISDT.is_product_url(url), url
    for url in (K4_BARE, SITE + "k4.html?lang=zh", HOME, SITE + "down/pdf/K4.pdf", "https://isdtshop.com/en-hk/products/k4", SITE + "service?lang=en", "https://other.example/k4.html?lang=en"):
        assert not ISDT.is_product_url(url), url


def test_a_page_reached_without_the_menu_names_no_category():
    """A product page whose frontier entry lacks the menu's product type is named from the page: its title gives the MPN, nothing gives
    the category, so the record is held for a human. The 608PD page's own title and first heading call it a power bank."""
    pd = fixture_text(FX, PAGES[PD608])
    got = ISDT.name_from_page(pd, PD608)
    assert (got["title"], got["category"], got["mpn"], got["held"]) == ("608PD - Power bank for laptop", None, "608PD", None)
    assert '<h1 style="position:absolute;z-index:-1">Portable power bank.Best power bank.Power bank charger.' in pd
    assert ISDT.name_from_page(fixture_text(FX, PAGES[K4]), K4)["mpn"] == "K4" and ISDT.name_from_page(fixture_text(FX, PAGES[K4]), K4)["category"] is None


# ---------------------------------------------------------------- parse_specs on the three product pages

def test_the_k4_table_gives_cells_channels_mass_and_dims():
    rec = parse(K4, "K4")
    assert rec.fields == {"mass_g": 1230.0, "dims": {"l_mm": 176.0, "w_mm": 183.0, "h_mm": 57.0}, "cells_max": 8, "channels": 2}
    assert rec.derivation == Derivation.PARSED_HTML and rec.field_derivation == {"channels": Derivation.COMPUTED}
    assert is_held(rec) is None and rec.brand == "ISDT" and rec.name == TITLES[K4] and rec.source.publisher == "ISDT"
    assert rec.notes == [
        ("power_w not filed: 'Max. charging power: AC 400W / DC 600W ×2' gives the charging power per supply or per channel, which the schema's "
         "one power_w does not state"),
        ("cells_max 8 from 'Supported battery types and cell count: LiFe,LiIon,LiPo 1~8S；LiHv,ULiHv 1~7S; Pb 1~14S；NiMH/Cd 1~18S' (the range "
         "printed after the chemistries that name LiPo)"),
        "channels 2 from 'Charging current: 0.2~20.0A ×2' (the charging current printed per channel, times 2)"]
    # the input voltage is the charger's supply, not a cell count: unmapped, and no cells_min appears
    assert rec.unmapped["Input voltage:"] == "AC 100~240V / DC 10~34V" and "cells_min" not in rec.fields
    # rows the adapter read leave the unmapped list; the rest travel in the notes
    assert not {"Supported battery types and cell count:", "Charging current:", "Weight:", "Dimension:"} & set(rec.unmapped)
    assert {"Model No:", "Max. charging power:", "Balance current:", "Max. input current:"} <= set(rec.unmapped)
    # the connector is named only in prose about BattAir, outside the table: no connectors field
    html = fixture_text(FX, PAGES[K4])
    assert "connects the battery through the XT60 interface" in html and "XT60" not in (spec_table(html) or "") and "connectors" not in rec.fields
    d = rec.to_component_dict()
    assert set(d["provenance"]) == set(rec.fields) and all(p["source_id"] == rec.source.id and p["retrieved_at"] == "2026-11-09" for p in d["provenance"].values())
    assert {f: p["derivation"] for f, p in d["provenance"].items()} == {"mass_g": "parsed_html", "dims": "parsed_html", "cells_max": "parsed_html", "channels": "computed"}
    assert d["datasheet_url"] == K4 and d["id"].startswith("RF-CHG-")
    charger = parse_component(d)
    assert isinstance(charger, GroundItem) and charger.category.value == "charger" and (charger.cells_max, charger.channels, charger.mass_g) == (8, 2, 1230.0)
    assert charger.is_sourced({rec.source.id: PublisherClass.MANUFACTURER}) and validate_all([charger]).errors(charger.id) == []


def test_the_x16_table_gives_16_cells_and_its_mass_in_kilograms():
    rec = parse(X16, "X16")
    assert rec.fields == {"mass_g": 3500.0, "dims": {"l_mm": 276.0, "w_mm": 246.0, "h_mm": 82.0}, "cells_max": 16, "channels": 2}
    assert is_held(rec) is None and rec.field_derivation == {"channels": Derivation.COMPUTED}
    assert rec.notes == [
        "mass_g 3500 from 'Weight: About 3.5kg' (printed in kilograms)",
        "channels 2 from 'Charging current: 1.0~20.0A ×2' (the charging current printed per channel, times 2)",
        ("power_w not filed: 'Max. charging power: 1100W ×2(@220V AC) 800W x2(@110V AC)' gives the charging power per supply or per channel, which "
         "the schema's one power_w does not state"),
        ("cells_max 16 from 'Supported battery types and cell count: LiFe，LiPo，LiHv，ULiHv (2~16S)' (the range printed after the chemistries that "
         "name LiPo)")]
    charger = parse_component(rec.to_component_dict())
    assert charger.cells_max == 16 and charger.is_sourced({rec.source.id: PublisherClass.MANUFACTURER})


def test_the_608pd_table_gives_6_cells_and_240_w():
    rec = parse(PD608, "608PD")
    assert rec.fields == {"mass_g": 85.0, "dims": {"l_mm": 72.5, "w_mm": 60.0, "h_mm": 26.6}, "power_w": 240.0, "cells_max": 6}
    assert is_held(rec) is None and rec.field_derivation == {}
    assert rec.notes == ["power_w 240 from 'Maximum charging power: 240W/10A'",
                         ("cells_max 6 from 'Supported Battery Types and Strings: LiFe,LiPo,LiHv(4.35~4.50V)1-6S' (the range printed after the "
                          "chemistries that name LiPo)")]
    # one channel is printed as no multiplier, not as a count: channels stays absent; the input voltage range is the supply
    assert rec.unmapped["Charging current:"] == "0.5~10.0A" and "channels" not in rec.fields
    assert rec.unmapped["Input voltage range:"] == "DC 5-30V,USB-C 5-28V" and "cells_min" not in rec.fields
    # XT60 is named as the DC input, outside the table: no connectors field
    assert "<span>XT60/USB-C PD 3.1 Dual Mode Inputs</span>" in fixture_text(FX, PAGES[PD608]) and "connectors" not in rec.fields
    charger = parse_component(rec.to_component_dict())
    assert (charger.cells_max, charger.power_w, charger.mass_g) == (6, 240.0, 85.0) and charger.is_sourced({rec.source.id: PublisherClass.MANUFACTURER})


def test_what_a_page_does_not_print_stays_absent():
    """Synthetic: the saved K4 page with one row edited, or other captures. Without LiPo in the cell row the charger has no cells_max
    and is held (the LiHv range is never taken for it); without the multiplier there are no channels; a page without a table, a table
    whose Model No is another model's and a PDF capture are held."""
    html = fixture_text(FX, PAGES[K4])
    row = "LiFe,LiIon,LiPo 1~8S；LiHv,ULiHv 1~7S;<br /> Pb 1~14S；NiMH/Cd 1~18S"
    assert row in html
    rec = parse(K4, "K4", html.replace(row, row.replace(",LiPo", "")))
    assert "cells_max" not in rec.fields and is_held(rec) == NO_LIPO_CELLS and rec.fields["mass_g"] == 1230.0
    rec = parse(K4, "K4", html.replace("0.2~20.0A ×2", "0.2~20.0A"))
    assert "channels" not in rec.fields and rec.fields["cells_max"] == 8 and is_held(rec) is None
    rec = parse(K4, "K4", html.replace("AC 400W /  DC 600W ×2", "600W"))
    assert rec.fields["power_w"] == 600.0
    no_table = html[:html.index("<table")] + html[html.index("</table>") + len("</table>"):]
    rec = parse(K4, "K4", no_table)
    assert rec.fields == {} and is_held(rec) == NO_SPEC_TABLE
    rec = parse(K4, "K2")
    assert is_held(rec) == "the table's Model No 'K4' is not the part's MPN 'K2'" and "cells_max" not in rec.fields
    pdf = ISDT.parse_specs(capture(SITE + "down/pdf/X16.pdf", "application/pdf", "/nonexistent/X16.pdf"), b"%PDF-1.4 synthetic", "charger", "K4", TITLES[K4])
    assert pdf.fields == {} and is_held(pdf) == MANUAL_PDF and pdf.source.url == SITE + "down/pdf/X16.pdf"
    # the readings on their own, on the rows the three pages print and on edited ones
    assert lipo_cells_max("LiFe,LiIon,LiPo 1~8S；LiHv,ULiHv 1~7S; Pb 1~14S；NiMH/Cd 1~18S") == 8
    assert lipo_cells_max("LiFe，LiPo，LiHv，ULiHv (2~16S)") == 16 and lipo_cells_max("LiFe,LiPo,LiHv(4.35~4.50V)1-6S") == 6
    assert lipo_cells_max("LiPo 6S") == 6 and lipo_cells_max("LiHv,ULiHv 1~7S; Pb 1~14S") is None and lipo_cells_max("Support") is None
    assert channels_of("0.2~20.0A ×2") == 2 and channels_of("0.5~10.0A") is None
    assert single_power("240W/10A") == 240.0 and single_power("AC 400W / DC 600W ×2") is None and single_power("1100W ×2(@220V AC) 800W x2(@110V AC)") is None


def test_a_chargers_input_voltage_is_no_cell_count():
    """The normaliser's synonym for chargers: the shared 'input voltage' synonym reads a cell count the value states; a charger's supply
    'AC 100~240V / DC 10~34V' states none (no part reads a count from volts, CAT-028), and for a charger the row stays unmapped whatever it
    prints. Other categories read a stated count as before."""
    row = {"Input voltage:": "AC 100~240V / DC 10~34V"}
    assert normalise_record(row, None) == ({}, row)  # a voltage names no cell count on any part
    assert normalise_record(row, "charger") == ({}, row)
    assert normalise_record({"Input voltage range:": "DC 5-30V,USB-C 5-28V"}, "charger")[0] == {}
    assert canonical_key("Input voltage", "esc") == "cells" and normalise_record({"Input voltage": "3-6S"}, "esc")[0] == {"cells_min": 3, "cells_max": 6}


# ---------------------------------------------------------------- the spec refresh end to end

def test_refresh_writes_three_sourced_chargers_and_holds_the_menus_manuals(tmp_path):
    """The three named pages give three charger candidates carrying the register row's terms. The K4 page links three manuals from
    its Support menu; the framework files them under the K4's name, which is not theirs, and the next refresh holds each one."""
    sess = FakeSession()
    for url, name in PAGES.items():
        sess.add(url, 200, fixture_bytes(FX, name), "text/html; charset=UTF-8")
    for pdf in ("X16.pdf", "K4.pdf", "608PD.pdf"):
        sess.add(SITE + "down/pdf/" + pdf, 200, b"%PDF-1.4 synthetic manual", "application/pdf")
    rt = runtime(tmp_path, sess)
    fr = Frontier(rt.settings.frontier_dir, "isdt")
    entries = dict(ISDT.index_entries(fixture_text(FX, "home_en_excerpt.html"), HOME))
    for url in PAGES:
        fr.add(url, "product", parent_url=HOME, meta=entries[url])
    fr.save()
    out = jobs.refresh_specs("isdt", rt=rt)
    assert (out["due"], out["fetched"], out["candidates"], out["held"], out["errors"], out["linked"]) == (3, 3, 3, [], [], 3)
    sources, comps = read_candidates(out["candidates_file"])
    got = {c["mpn"]: c for c in comps}
    assert set(got) == {"K4", "X16", "608PD"} and {m: got[m]["cells_max"] for m in got} == {"K4": 8, "X16": 16, "608PD": 6}
    assert all(c["category"] == "charger" and c["brand"] == "ISDT" for c in comps)
    assert {(s.terms, s.cost, s.robots, s.access) for s in sources} == {(Terms.SILENT, CostClass.FREE, RobotsState.ALLOWED, AccessRoute.HTTP)}
    fr = Frontier(rt.settings.frontier_dir, "isdt")
    manuals = {u: r for u, r in fr.records.items() if r.kind == "pdf"}
    assert set(manuals) == {SITE + "down/pdf/" + p for p in ("X16.pdf", "K4.pdf", "608PD.pdf")}
    assert all((r.meta["category"], r.meta["mpn"], r.parent_url) == ("charger", "K4", K4) for r in manuals.values())  # the K4's name on every manual
    again = jobs.refresh_specs("isdt", rt=rt)
    assert (again["due"], again["fetched"], again["candidates"], again["errors"]) == (3, 3, 0, [])
    assert sorted((h["url"], h["why"]) for h in again["held"]) == sorted((u, MANUAL_PDF) for u in manuals)


# ---------------------------------------------------------------- the fixtures against their captures

@on_the_captures
def test_the_fixtures_are_verbatim_excerpts_of_their_captures():
    """Provenance on the machine that read the pages: each capture is the file CaptureStore filed (its sha256 is its name; its row in
    index.jsonl gives the URL, the status and the time of the read); robots.txt and the sitemap index are whole, every other fixture
    is passages of its capture in page order. On the whole captures: no page read links terms, conditions, privacy or the unread
    policy post; the full menu files 33 Hobby cards, 22 of them chargers; the post sitemap's 163 URLs carry no language."""
    assert CAPTURE_DIR is not None
    index = {r["sha256"]: r for r in reversed(list(map(json.loads, (CAPTURE_DIR / "index.jsonl").read_text().splitlines())))}  # the first read of each body: an unchanged re-read adds a later row
    for name, (file, url, at, kind) in CAPTURES.items():
        body = (CAPTURE_DIR / file).read_bytes()
        sha = file.split(".")[0]
        assert hashlib.sha256(body).hexdigest() == sha
        assert (index[sha]["url"], index[sha]["status"], index[sha]["fetched_at"]) == (url, 200, f"2026-11-09T{at}+00:00"), name
        fixture = fixture_bytes(FX, name)
        if kind == "whole":
            assert fixture == body, name
            continue
        marker = b"\n\t<!-- [passage omitted] -->\n" if name.endswith(".xml") else OMITTED.encode()
        pos = 0
        for piece in fixture.split(marker):
            found = body.find(piece, pos)
            assert found >= 0, (name, piece[:80])
            pos = found + len(piece)
    for name in (n for n in CAPTURES if n.endswith(".html")):
        page = (CAPTURE_DIR / CAPTURES[name][0]).read_text()
        assert not re.search(r"cnpolicy|privacy|terms of|/terms|licen", page, re.I), name
        assert (COPYRIGHT if "_zh_" not in name else "Copyright © 2025 Isdt Inc. 保留所有权利。") in page, name  # the Chinese footer's own words
    home = (CAPTURE_DIR / CAPTURES["home_en_excerpt.html"][0]).read_text()
    entries = ISDT.index_entries(home, HOME)
    assert len(entries) == 33 and sum(m["category"] == "charger" for _, m in entries) == 22 and len(menu_cards(home, HOME)) == 63
    posts, _ = parse_sitemap((CAPTURE_DIR / CAPTURES["post-sitemap_excerpt.xml"][0]).read_bytes())
    assert len(posts) == 163 and not any("lang=" in u for u in posts) and SITE + "cnpolicy.html" in posts
