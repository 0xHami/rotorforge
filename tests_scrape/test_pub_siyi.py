"""SIYI (siyi.biz), package pub-siyi: the register rows and the evidence behind them (terms silent and licence unknown: SIYI publishes
neither terms of use nor a licence, only an after-sale policy and a copyright line; robots.txt bars only the agency and preview paths),
discovery from the saved sitemap (the English spec pages only), category from SIYI's product type and MPN from the page title, and
`parse_specs` on four saved spec pages: the R1M FPV HD Camera files a sourced camera; the MK32 (a handset) and the HM30 (a datalink,
filed as its air unit) print no open protocol and file a radio and an air unit of one closed link, SIYI HM30, named by the air unit
the pages name (ENG-142), which pair, and the air unit takes the R1M; the A8 mini (three video outputs) is held with the reason.

Nine GETs on 2026-11-09 between 03:10 and 03:21 UTC, plain requests with the Rotorforge user agent, one at a time and at least 15 s apart:
robots.txt, the home page, the after-sale policy (the three reads behind the register row), the sitemap index, its child and four spec
pages. Each body is saved verbatim under catalog_data/raw/siyi.biz/ (git-ignored); tests_scrape/fixtures/README.md lists the excerpts.
The test marked `on_the_captures` checks that every fixture is a verbatim excerpt of its capture on the machine that holds them;
elsewhere it is skipped and no other test depends on it. Inputs edited inside a test are labelled synthetic. No test opens the network
(the conftest blocks sockets) or starts a browser."""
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
from rotorforge_engine.catalog.ingest.normalise import normalise_record
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.optimise.avionics import _radio_fits
from rotorforge_engine.schema.components import REQUIRED_FIELDS, AirUnit, Camera, Category, GroundItem, Receiver, parse_component, takes_camera
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Derivation, Licence, PublisherClass, RobotsState, Terms
from rotorforge_scrape import jobs
from rotorforge_scrape.access import AccessDenied, Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.manufacturers.siyi import (
    NO_SPEC_BLOCK,
    SIYI,
    Row,
    not_this_part,
    own_value,
    product_name,
    required,
    spec_groups,
    video_output,
)
from rotorforge_scrape.discovery import parse_sitemap
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 9, 4, 0, tzinfo=UTC)
FX = "siyi.biz"
SITE = "https://siyi.biz"
SITEMAP, SITEMAP0 = f"{SITE}/sitemap.xml", f"{SITE}/sitemap-0.xml"
MK32 = f"{SITE}/en/product/hand-gcs/mk32/spec/"
HM30 = f"{SITE}/en/product/image-digital-link/hm30/spec/"
A8 = f"{SITE}/en/product/tri-axis-single-camera-gimbal/a8-mini/spec/"
R1M = f"{SITE}/en/product/accessories/r1m-fpv-hd-camera/spec/"
PAGES = {MK32: "spec_mk32_excerpt.html", HM30: "spec_hm30_excerpt.html", A8: "spec_a8-mini_excerpt.html", R1M: "spec_r1m-fpv-hd-camera_excerpt.html"}
TITLES = {MK32: "MK32 - Specifications", HM30: "HM30 - Specifications", A8: "A8 mini - Specs - SIYI", R1M: "R1M FPV HD Camera - Specs - SIYI"}
POLICY = "after-sale-policy_excerpt.html"
OMITTED = "\n<!-- [passage omitted] -->\n"

# every English spec page of the saved sitemap (<type>/<slug>) -> the category SIYI's product type names (None: no part, held)
SPEC_CATEGORY: dict[str, str | None] = {
    "hand-gcs/uni-rc-10-pro": "radio", "hand-gcs/uni-rc7": "radio", "hand-gcs/mk32": "radio", "hand-gcs/mk15-industry": "radio",
    "hand-gcs/mk15-plant-protection": "radio",
    "image-digital-link/dk32s": "receiver", "image-digital-link/hm30": "receiver",  # a datalink's air unit, the air end of a closed link
    "image-digital-link/2dot4g-data-transmission-radio": None,  # the 2.4G Datalink: a data radio, no video
    "model-plane-rc/ft24": None, "model-plane-rc/fm30": None,  # RC Hobby: no saved page says which part each is
    "controller-parts/sky-end-card-recording-hdmi-in-module": None, "controller-parts/ethernet-port-to-hdmi-module": None,
    "tri-axis-multi-sensor-gimbal-pod/zt30": "camera", "tri-axis-multi-sensor-gimbal-pod/zt6": "camera",
    "tri-axis-single-camera-gimbal/a8-mini": "camera", "tri-axis-single-camera-gimbal/zr30": "camera", "tri-axis-single-camera-gimbal/zr10": "camera",
    "single-axis-agri-camera/a2-mini": "camera",
    "accessories/industrial-hd-fpv-camera": "camera", "accessories/ai-tracking-module-v2": None, "accessories/r1m-fpv-hd-camera": "camera",
    "flight-control/unifc-6-pico": "flight_controller", "flight-control/n7": "flight_controller",
    "gps-rtk/unignss-m10": "gps", "gps-rtk/rtk": "gps", "gps-rtk/f9p-rtk": "gps",
    "autopilot-power/hall-power-module": None, "autopilot-power/n7-power-module": None,
    "airspeed-meter/uniasp-l10d": None, "airspeed-meter/ms4525-airspeed-meter": None,
    "all-in-one-propulsion-kit/e8": "powertrain", "all-in-one-propulsion-kit/e6": "powertrain", "all-in-one-propulsion-kit/e3": "powertrain",
    "all-in-one-propulsion-kit/d6": "powertrain",
}
SPEC_URLS = {f"{SITE}/en/product/{p}/spec/": c for p, c in SPEC_CATEGORY.items()}
# the other pages of the saved sitemap excerpt: none is a product page here
OTHER_PAGES = [f"{SITE}/en/home/", f"{SITE}/en/agency/", f"{SITE}/en/privacyPolicy/", f"{SITE}/zh/product/hand-gcs/mk32/spec/"] + [
    f"{SITE}/en/product/hand-gcs/mk32/{sub}" for sub in ("", "comparison/", "download/", "faq/", "gallery/", "list/")]

# the nine captures of 2026-11-09, named by their sha256 as CaptureStore filed them: (url requested, time of the read, fixture or None)
CAPTURES = {
    "a599407d1ec2483382cadb79eb72005cdc782baea0763811af498eb1f5c543a4.txt": (f"{SITE}/robots.txt", "2026-11-09T03:10:03+00:00", "robots.txt"),
    "cd87da51e168f63ef503ff28da9acc28ca65027562e0267f44d9a38346ca2c1c.html": (f"{SITE}/", "2026-11-09T03:10:25+00:00", None),
    "1b8e142d3fd1078ec0345e056b2c5eede0306188358ed2b75ae1f65a2f8c888e.html": (f"{SITE}/en/privacyPolicy", "2026-11-09T03:11:25+00:00", POLICY),
    "890462fe4b83da5627a425db6c6f2d442598f43fd841be8f373d15883b8517f4.xml": (SITEMAP, "2026-11-09T03:13:04+00:00", "sitemap.xml"),
    "61269f3c1c003310ae46fc47da7d61cc02f62e4f066c480fedb48430d32e219d.xml": (SITEMAP0, "2026-11-09T03:13:20+00:00", "sitemap-0_excerpt.xml"),
    "fc2a09fa8251dd260b924f53abadeb573d374b433adfd18e64192c8bb6ec9a36.html": (MK32, "2026-11-09T03:14:34+00:00", PAGES[MK32]),
    "dc163f122fa75614d3454fb0aaeb7623d1adb5e6fadc2c41fd2bed31e4a4fc3b.html": (HM30, "2026-11-09T03:17:06+00:00", PAGES[HM30]),
    "d008b7d6c189fe032d009289c4e01cea957ca51abab87c56fa47740ae5d79629.html": (A8, "2026-11-09T03:18:20+00:00", PAGES[A8]),
    "16bee09723abe9ca86129717615fe57c3edf5c48468139ae6c9da6ad6ad30e37.html": (R1M, "2026-11-09T03:20:13+00:00", PAGES[R1M]),
}


def captures_dir() -> Path | None:
    """The folder that holds the nine captures on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / FX
        if all((folder / n).is_file() for n in CAPTURES):
            return folder
    return None


CAPTURE_DIR = captures_dir()
on_the_captures = pytest.mark.skipif(CAPTURE_DIR is None, reason="the captures of 2026-11-09 live under catalog_data/raw/siyi.biz (git-ignored) on the machine that read them")


def page_text(markup: str) -> str:
    """The text a reader sees: scripts dropped, every tag read as a space, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<script\b.*?</script>", " ", markup, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 9), content_type="text/html", sha256="0" * 64, path="/tmp/siyi.html")


def parse(url: str, category: str, html: str | None = None):
    body = html if html is not None else fixture_text(FX, PAGES[url])
    return SIYI.parse_specs(capture(url), body.encode("utf-8"), category, SIYI.mpn_of(TITLES[url]) or "", TITLES[url])


def block_text(url: str) -> str:
    """The reader's text of a saved page's Technical Specifications block."""
    html = fixture_text(FX, PAGES[url])
    return page_text(html[html.index('class="product-param-part"'):])


def sitemap_session(**pages: str) -> FakeSession:
    sess = FakeSession()
    sess.add(SITEMAP, 200, fixture_bytes(FX, "sitemap.xml"), "text/xml")
    sess.add(SITEMAP0, 200, fixture_bytes(FX, "sitemap-0_excerpt.xml"), "text/xml")
    for url, name in pages.items():
        sess.add(url, 200, fixture_text(FX, name), "text/html")
    return sess


# ---------------------------------------------------------------- the register rows and their evidence

def test_siyi_is_a_built_sitemap_adapter_with_its_register_row():
    assert REGISTRY["siyi"] is SIYI and SIYI in adapters(kind="manufacturer", status="built")
    assert (SIYI.publisher, SIYI.brand, SIYI.kind, SIYI.platform, SIYI.route, SIYI.licence) == ("SIYI", "SIYI", "manufacturer", "custom", AccessRoute.HTTP, Licence.UNKNOWN)
    assert SIYI.seeds == (SITEMAP,) and SIYI.hosts == ("siyi.biz",) and SIYI.file_hosts == () and SIYI.publisher_class == PublisherClass.MANUFACTURER
    assert {a.name for a in adapters_for_host("www.siyi.biz")} == {"siyi"} and adapter_for_url(MK32, kind="manufacturer") is SIYI
    reg = Register()
    rule = reg.check(MK32)  # the register permits the spec pages and the sitemap
    assert reg.check(SITEMAP0).host == "siyi.biz" and reg.cost_flag(SITEMAP) is None
    assert (rule.publisher, rule.publisher_class, rule.terms, rule.robots, rule.access, rule.licence, rule.cost, rule.read_on, rule.override) == (
        "SIYI", "manufacturer", Terms.SILENT, RobotsState.ALLOWED, AccessRoute.HTTP, Licence.UNKNOWN, CostClass.FREE, "2026-11-09", None)
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    assert [r["host"] for r in data["hosts"]].count("siyi.biz") == 1 and [r["host"] for r in data["hosts"]].count("shop.siyi.biz") == 1
    # the registry consistency rule for this adapter (tests_scrape/test_adapters.py checks every built adapter the same way)
    for host in SIYI.hosts + SIYI.file_hosts:
        assert reg.rule_for_host(host) is not None
        reg.check(f"https://{host}/")
    # the store the footer links has a row of its own, so it does not inherit the site's verdict: refused until its terms are read
    shop = reg.rule_for_host("shop.siyi.biz")
    assert shop is not None and shop.host == "shop.siyi.biz" and shop.terms == Terms.UNKNOWN and shop.read_on is None and shop.robots is None
    assert "no request was made to this host" in shop.note and "'Online Stores'" in shop.note
    with pytest.raises(AccessDenied, match="terms not read yet"):
        reg.check("https://shop.siyi.biz/products/a-product")
    assert reg.rule_for_host("res.siyi.biz") is rule  # the site's own image host inherits the site's row


def test_the_saved_robots_and_sitemap_carry_the_rows_claims():
    """The row says robots 'allowed': the saved file gives our token the '*' group, which bars only /*/agency, /*/preview and /preview,
    so the nine reads, the spec pages and the sitemap are allowed; no Crawl-delay; the Sitemap line is the adapter's seed, an index whose
    one child is sitemap-0.xml."""
    text = fixture_text(FX, "robots.txt")
    assert Robots.parse(text).group_for("Rotorforge").agents == ["*"]
    rc = RobotsCache(None)
    rc.load_text(FX, text)
    for url in [f"{SITE}/", f"{SITE}/robots.txt", f"{SITE}/en/privacyPolicy", SITEMAP, SITEMAP0, *PAGES, *SPEC_URLS, *OTHER_PAGES[:1], *OTHER_PAGES[2:]]:
        assert rc.allowed(url), url
    for url in (f"{SITE}/en/agency/", f"{SITE}/zh/agency", f"{SITE}/en/preview", f"{SITE}/preview"):
        assert not rc.allowed(url), url
    assert rc.crawl_delay(FX) is None and rc.sitemaps(FX) == [SITEMAP] and SIYI.seeds == (SITEMAP,)
    assert rc.verdict(MK32) == RobotsState.ALLOWED == Register().rule_for_host(FX).robots
    for line in ("User-agent: *", "Disallow: /*/agency", "Disallow: /*/preview", "Disallow: /preview", "Host: https://siyi.biz", "Sitemap: https://siyi.biz/sitemap.xml"):
        assert line in text.splitlines() and f"'{line}'" in Register().rule_for_host(FX).note, line
    assert parse_sitemap(fixture_bytes(FX, "sitemap.xml")) == ([], [SITEMAP0])


def test_the_register_note_quotes_the_saved_policy_page():
    """Terms silent: no terms of use are published. The footer links one policy, 'After-sale Service', which is SIYI's After-Sale
    Policy: five chapters on returns, exchanges, warranty and repairs, nothing on automated access, crawling or copying. The only rights
    statement is the footer's copyright line, so the licence is unknown. Every quote of the note is on the saved page."""
    markup = fixture_text(FX, POLICY)
    note = Register().rule_for_host(FX).note
    assert "<title>After-sale Service - SIYI</title>" in markup and '<link rel="canonical" href="https://siyi.biz/en/privacyPolicy/"/>' in markup
    policy = page_text(markup[markup.index('<section class="huge-rich-text'):markup.index(OMITTED, markup.index('<section class="huge-rich-text'))])
    scope = ("This after-sales policy is applicable only to products related to SIYI Technology (Shenzhen) Co., Ltd. (hereinafter referred to "
             "as \"SIYI Technology\") purchased through authorized official channels.")
    assert policy.startswith("After-Sale Policy Chapter 1: Scope of Application 1. " + scope) and scope in note
    assert re.findall(r"Chapter \d:\s?[A-Z][A-Za-z -]+?(?= \d|$)", policy) == [
        "Chapter 1: Scope of Application", "Chapter 2: Return Service", "Chapter 3: Exchange Service", "Chapter 4: Warranty Service",
        "Chapter 5:General After-Sales Terms"]
    for word in ("crawl", "scrape", "scraping", "spider", "robot", "automated", "copy", "reproduce", "licen", "intellectual", "terms of use", "terms of service"):
        assert word not in policy.lower(), word
    # the footer: the Explore column holds the policy and no terms page; the store link; the copyright line, the only rights statement
    footer = page_text(markup[markup.index(">Explore</div>") + 1:])
    assert footer.startswith("Explore After-sale Service Download Center Video Center Application Case")
    assert '<a href="/en/privacyPolicy" class=' in markup and '<a href="https://shop.siyi.biz/" class=' in markup and "Online Stores" in footer
    assert "Copyright @ 2017-2026 SIYI Technology All Rights Reserved." in footer
    for quote in ("'After-sale Service'", "'Copyright @ 2017-2026 SIYI Technology All Rights Reserved.'", "the licence is unknown", "售后政策",
                  "Silent: read at the robots pacing, nobody is asked", "'Online Stores'"):
        assert quote in note, quote
    for page in [markup] + [fixture_text(FX, p) for p in PAGES.values()]:
        assert "licen" not in page_text(page).lower()  # no saved page grants a licence


# ---------------------------------------------------------------- discovery and naming

def test_discovery_files_the_english_spec_pages_of_the_saved_sitemap(tmp_path):
    sess = sitemap_session()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={FX: fixture_text(FX, "robots.txt")})
    rep = jobs.discover("siyi", rt=rt)
    assert rep["errors"] == [] and rep["added"] == len(SPEC_URLS) == 34
    assert sess.urls() == [SITEMAP, SITEMAP0]  # the index, then its one child; robots' Sitemap line is the seed itself
    fr = Frontier(rt.settings.frontier_dir, "siyi")
    assert set(fr.records) == set(SPEC_URLS) and all(r.kind == "product" for r in fr.records.values())
    # the URL names the category; no URL names the MPN (the last segment is 'spec'), so each page is named from its title when fetched
    assert {u: r.meta for u, r in fr.records.items()} == {u: {"category": c, "mpn": None} for u, c in SPEC_URLS.items()}
    assert not set(OTHER_PAGES) & set(fr.records)


def test_category_comes_from_siyis_product_type_and_the_mpn_from_the_page_title():
    for url, category in SPEC_URLS.items():
        assert SIYI.is_product_url(url) and SIYI.category_of(url) == category, url
        for same in (url.rstrip("/"), url.replace("https://siyi.biz", "https://www.siyi.biz"), url.replace("/spec/", "/"), url.replace("/en/", "/zh/")):
            assert SIYI.category_of(same) == category, same  # the product type decides, whichever page of the product
    for url in OTHER_PAGES[4:] + [OTHER_PAGES[3], f"{SITE}/en/home/", MK32 + "?lang=en", MK32 + "#top", f"{SITE}/en/product/hand-gcs/mk32/spec/x/",
                                  "https://shop.siyi.biz/en/product/hand-gcs/mk32/spec/", "https://other.example/en/product/hand-gcs/mk32/spec/"]:
        assert not SIYI.is_product_url(url), url
    assert SIYI.category_of(f"{SITE}/en/home/") is None and SIYI.category_of(None, None, TITLES[MK32]) is None  # a title alone names no type
    # the MPN is the product's name as the page title prints it; the site publishes no SKU and a slug is not the name
    assert {u: SIYI.mpn_of(t) for u, t in TITLES.items()} == {MK32: "MK32", HM30: "HM30", A8: "A8 MINI", R1M: "R1M FPV HD CAMERA"}
    assert {u: product_name(t) for u, t in TITLES.items()} == {MK32: "MK32", HM30: "HM30", A8: "A8 mini", R1M: "R1M FPV HD Camera"}
    assert SIYI.mpn_of(None, None, "spec") is None and SIYI.mpn_of(None, None, "mk15-industry") is None and SIYI.mpn_of(None, "SKU-1") is None
    assert SIYI.mpn_of("A8 mini") == "A8 MINI" and SIYI.mpn_of("SIYI AI Tracking Module II") == "AI TRACKING MODULE II"  # the menus' product names
    assert SIYI.mpn_of(" - Specifications") is None and product_name("SIYI") is None
    # a fetched page names itself: the category from the URL, the MPN from the page title (no JSON-LD, no heading, no Open Graph title)
    for url in PAGES:
        assert SIYI.name_from_page(fixture_text(FX, PAGES[url]), url) == {
            "title": TITLES[url], "category": SPEC_URLS[url], "mpn": SIYI.mpn_of(TITLES[url]), "named_by": {"category": "URL", "mpn": "page title"}, "held": None}


# ---------------------------------------------------------------- parse_specs on the four saved pages

def test_the_r1m_page_files_a_sourced_ethernet_camera():
    rec = parse(R1M, "camera")
    assert rec.fields == {"mass_g": 39.0, "dims": {"l_mm": 42.0, "w_mm": 42.0, "h_mm": 25.0}, "system": "ethernet", "interface": "Ethernet"}
    assert is_held(rec) is None and rec.name == "SIYI R1M FPV HD Camera" and rec.mpn == "R1M FPV HD CAMERA" and rec.brand == rec.source.publisher == "SIYI"
    assert rec.derivation == Derivation.PARSED_HTML and rec.field_derivation == {"system": Derivation.PARSED_HTML, "interface": Derivation.PARSED_HTML}
    assert rec.notes == ["read the groups 'General Specifications', 'Camera Specifications', 'Imaging & Storage Specifications'",
                         "system 'ethernet' and interface 'Ethernet' from 'Video Output Interface: Ethernet Port'"]
    # the operating voltage names no cell count: the normaliser estimates none from volts (CAT-028), and the row stays unmapped
    assert normalise_record({"Operating Voltage": "12V"}, "camera") == ({}, {"Operating Voltage": "12V"}) and not {"cells_min", "cells_max"} & set(rec.fields)
    assert {"Operating Voltage", "Power Consumption", "Cable Length", "Image Sensor", "Network Stream Protocol"} <= set(rec.unmapped)
    assert not {"Weight", "Dimensions", "Video Output Interface"} & set(rec.unmapped)
    d = rec.to_component_dict()
    assert set(d["provenance"]) == set(rec.fields) and all(p["source_id"] == rec.source.id and p["retrieved_at"] == "2026-11-09" for p in d["provenance"].values())
    assert {f: p["derivation"] for f, p in d["provenance"].items()} == dict.fromkeys(rec.fields, "parsed_html") and d["datasheet_url"] == R1M
    cam = parse_component(d)
    assert isinstance(cam, Camera) and (cam.system, cam.interface, cam.mass_g, cam.shutter) == ("ethernet", "Ethernet", 39.0, None)
    assert cam.is_sourced({rec.source.id: PublisherClass.MANUFACTURER}) and validate_all([cam]).errors(cam.id) == []
    # the R1M's own page disagrees with the R1M group the HM30 and MK32 pages print among their optional accessories (23 g, 2.5 W);
    # those groups are never read, so the camera's figures are its own page's
    text = block_text(R1M)
    assert "Weight 39g" in text and "Power Consumption 3W" in text
    for url in (HM30, MK32):
        other = block_text(url)
        assert "R1M Recording FPV Camera (Optional, packed with both HM30 combos)" in other and "Weight 23 g" in other and "Power Consumption 2.5 W" in other


def test_the_mk32_handset_files_the_radio_of_the_hm30_closed_link():
    rec = parse(MK32, "radio")
    assert rec.fields == {"mass_g": 1440.0, "dims": {"l_mm": 308.0, "w_mm": 148.0, "h_mm": 72.0}, "closed_link": "SIYI HM30", "max_range_km": 15.0,
                          "screen_in": 7.0}
    assert rec.name == "SIYI MK32" and is_held(rec) is None
    assert required("radio") == ["protocol"] == REQUIRED_FIELDS[Category.RADIO] and required("radio", closed_link=True) == ["closed_link"]
    groups = ("read the groups 'Overall', 'Ground Station - Basic Spes', 'Ground Station - Transmission & Interfaces'; not read: 'Air Unit' (the air end of "
              "the link), 'Air Unit HDMI Input Converter (Optional, packed with MK32 / MK15 HDMI combo)' (an optional accessory), 'R1M Recording FPV Camera "
              "(Optional, packed with both HM30 combos)' (an optional accessory)")
    link = ("closed_link 'SIYI HM30' from 'HM30 Air Unit:' in 'Power Supply', 'Weight (Without Antennas)', 'Average Power Consumption' of 'Air Unit', the "
            "air end of the handset's link: SIYI pairs and packs the handset with the 'HM30 Air Unit'")
    stated = "max_range_km 15 from 'Transmission: 15 km / (Unobstructed, free of interference)' in 'Overall': the range SIYI states for the link, under its printed condition"
    screen = "screen_in 7 from 'Monitor Size: 7-inch' in 'Ground Station - Basic Spes': the handset's own screen"  # ENG-142: the video's display
    assert rec.notes == [groups, link, stated, screen]
    assert rec.field_derivation == {"closed_link": Derivation.PARSED_HTML, "max_range_km": Derivation.PARSED_HTML, "screen_in": Derivation.PARSED_HTML}
    # the page prints no protocol, band or transmit power for the link (SIYI left its Frequency row empty, so it is not rendered)
    text = block_text(MK32)
    assert "Frequency" not in text and not re.search(r"protocol|GHz|MHz|dBm|\d\s*mW\b", text, re.I)
    # the air unit's and the accessories' weights are on the page and are not the handset's; a battery row is no battery's capacity
    assert "HM30 Air Unit: 74 g" in text and "Weight 26 g" in text and "Weight 23 g" in text
    assert rec.unmapped["Battery Capacity"] == "10200 mAh 7.4V 2S Li-ion / 75.48 Wh" and normalise_record({"Battery Capacity": "10200 mAh"}, "radio")[0] == {"capacity_mah": 10200.0}
    assert {"Physical Channels", "Antennas", "External Interfaces"} <= set(rec.unmapped) and not {"Transmission", "Monitor Size"} & set(rec.unmapped)
    assert not {"RC Signal Output", "Power Supply", "Video Input", "Video Output Port"} & set(rec.unmapped)  # rows of the groups not read
    radio = parse_component(rec.to_component_dict())
    assert isinstance(radio, GroundItem) and (radio.closed_link, radio.protocol, radio.max_range_km, radio.screen_in) == ("SIYI HM30", None, 15.0, 7.0)
    assert radio.required_fields() == ["closed_link"] and radio.is_sourced({rec.source.id: PublisherClass.MANUFACTURER}) and validate_all([radio]).errors(radio.id) == []


def test_the_hm30_page_files_the_air_unit_of_the_closed_link():
    rec = parse(HM30, "receiver")
    assert rec.fields == {"mass_g": 74.0, "dims": {"l_mm": 70.0, "w_mm": 55.0, "h_mm": 16.0}, "closed_link": "SIYI HM30", "max_range_km": 20.0,
                          "video_in": ["Ethernet"], "output_protocol": "SBUS"}
    assert rec.name == "SIYI HM30" and is_held(rec) is None and required("receiver", closed_link=True) == ["closed_link", "mass_g"]
    groups = ("read the groups 'Overall', 'Air Unit'; not read: 'Ground Unit' (the ground end of the link), 'R1M Recording FPV Camera (Optional, "
              "packed with both HM30 combos)' (an optional accessory), 'Air Unit HDMI Input Converter (Optional, packed with MK32 / MK15 HDMI combo)' "
              "(an optional accessory), 'Ethernet to HDMI Output Converter (Optional)' (an optional accessory)")
    weight = ("mass_g 74 from 'Weight: HM30 Air Unit: / 74 g / HM30 Air Unit + 4S to 18S Power Module: / 109 g' in 'Air Unit': the lines under "
              "'HM30 Air Unit:', the configuration that names the part alone")
    link = ("closed_link 'SIYI HM30' from 'HM30 Air Unit:' in 'Weight', 'Power Consumption' of 'Air Unit': the page's own air unit; a handset whose page "
            "names the 'HM30 Air Unit' as its air unit pairs with it")
    stated = ("max_range_km 20 from 'Max Transmission Range: 20 km / (Unobstructed, free of interference)' in 'Overall': the range SIYI states for the link, "
              "under its printed condition")
    # the air unit prints its video input as 'LAN', not 'Ethernet': the value is computed from that line and the page's own name for its LAN port,
    # and the note quotes the camera SIYI packs with the link, whose output is Ethernet
    video = ("video_in ['Ethernet'] computed from 'Video Input / Network Communication: LAN (GH1.25 8-Pin)' in 'Interface & Ports' of 'Air Unit', which "
             "prints the port as LAN, and the page's own name for its LAN port, an Ethernet port ('Ethernet Port: LAN (GH1.25 4-pin)' in 'Interface & Ports' "
             "of 'Ground Unit'); the part SIYI packs with the link gives Ethernet video ('Video Output Port: Ethernet' in 'R1M Recording FPV Camera "
             "(Optional, packed with both HM30 combos)')")
    output = ("output_protocol 'SBUS' from 'S.Bus RC Signal Output: S.Bus Out (GH1.25 3-Pin)' in 'Interface & Ports' of 'Air Unit': the RC signal the air "
              "unit gives the flight controller")
    assert rec.notes == [groups, weight, link, stated, video, output]
    assert rec.field_derivation == {"closed_link": Derivation.PARSED_HTML, "max_range_km": Derivation.PARSED_HTML, "video_in": Derivation.COMPUTED,
                                    "output_protocol": Derivation.PARSED_HTML}
    assert rec.to_component_dict()["provenance"]["video_in"] == {
        "source_id": rec.source.id, "derivation": "computed", "retrieved_at": rec.source.retrieved_at.isoformat(),
        "derived_from": ["Air Unit / Interface & Ports: Video Input / Network Communication: LAN (GH1.25 8-Pin)",
                         "Ground Unit / Interface & Ports: Ethernet Port: LAN (GH1.25 4-pin)",
                         "R1M Recording FPV Camera (Optional, packed with both HM30 combos) / Video Output Port: Ethernet"],
        "note": "the air unit prints its video input as LAN; the page names its LAN port an Ethernet port"}
    # why the sub-label rule: read whole, the joined text gives no mass, its first figure being the 30 of 'HM30', in no mass unit
    joined = {"Weight": "HM30 Air Unit: 74 g HM30 Air Unit + 4S to 18S Power Module: 109 g"}
    assert normalise_record(joined, "receiver") == ({}, joined)
    text = block_text(HM30)
    assert "Weight 132 g" in text and "Weight 25 g" in text  # the ground unit and an accessory, not read
    assert not re.search(r"analog|\bdji\b|walksnail|hdzero|GHz|MHz|dBm|\d\s*mW\b", text, re.I) and "Frequency" not in text
    assert "Fast Charging Protocol PD 30W" in text  # the only 'protocol' on the page: the ground unit's charging
    # the working voltage lists two configurations, one of them optional, under lines that are not all sub-labels: not read
    assert rec.unmapped["Working Voltage"].startswith("HM30 Air Unit / 3S ~ 6S / 12.6 ~ 25.2 V") and "Signal Output" in rec.unmapped
    air = parse_component(rec.to_component_dict())
    assert isinstance(air, AirUnit) and (air.closed_link, air.protocol, air.band_mhz, air.video_in) == ("SIYI HM30", None, None, ["Ethernet"])
    assert air.is_sourced({rec.source.id: PublisherClass.MANUFACTURER}) and validate_all([air]).errors(air.id) == []
    # read as a video transmitter it stays held: the vtx schema's systems have no value for a closed link
    assert is_held(parse(HM30, "vtx")) == ("the spec page prints no system, which a vtx record requires: the vtx schema's system takes analog, dji, "
                                           "walksnail or hdzero and the page names none of them")


def test_the_saved_mk32_and_hm30_pages_file_one_closed_link_that_pairs_and_the_hm30_takes_the_r1m():
    pub = {}
    comps = {}
    for url, category in ((MK32, "radio"), (HM30, "receiver"), (R1M, "camera")):
        rec = parse(url, category)
        pub[rec.source.id] = PublisherClass.MANUFACTURER
        comps[category] = parse_component(rec.to_component_dict())
    radio, air, cam = comps["radio"], comps["receiver"], comps["camera"]
    assert all(c.is_sourced(pub) for c in comps.values())
    assert _radio_fits(radio, air)  # the handset and the air unit of one closed link
    assert isinstance(air, AirUnit) and isinstance(cam, Camera) and takes_camera(air.video_in, cam)  # the HM30's Ethernet input takes the R1M
    # synthetic: an open ELRS receiver and an open handset; neither pairs with a part of the closed link
    open_rx = Receiver(id="RF-RX-SYNTH24", brand="Synthetic", mpn="RX24", name="Synthetic ELRS receiver", protocol="ELRS", band_mhz=2400, mass_g=1)
    open_radio = GroundItem(id="RF-RAD-SYNTH", category=Category.RADIO, brand="Synthetic", mpn="RAD", name="Synthetic ELRS handset", protocol="ELRS", bands_mhz=[2400])
    assert not _radio_fits(radio, open_rx) and not _radio_fits(open_radio, air) and _radio_fits(open_radio, open_rx)


def test_the_a8_mini_names_three_video_outputs_and_is_held():
    rec = parse(A8, "camera")
    assert rec.fields == {"mass_g": 95.0, "dims": {"l_mm": 55.0, "w_mm": 55.0, "h_mm": 70.0}} and rec.name == "SIYI A8 mini"
    assert is_held(rec) == ("the spec page prints no system, which a camera record requires: the 'Video Output Port' row names 3 outputs (Ethernet, "
                            "CVBS, Micro-HDMI) and the camera schema's system holds one")
    assert rec.notes[0] == "read the groups 'General Specification', 'Gimbal Specification', 'Camera Specification'"
    assert rec.unmapped["Video Output Port"] == "Ethernet / CVBS / Micro-HDMI" and "interface" not in rec.fields


def test_the_group_value_and_output_rules():
    """The rules on synthetic rows: which group is the part, which line of a configured value is its own, which output row gives a
    camera system. Each mirrors a shape of the saved pages."""
    assert not_this_part("Air Unit", "radio") == "the air end of the link" and not_this_part("Air Unit", "vtx") is None
    assert not_this_part("Ground Unit", "vtx") == "the ground end of the link" and not_this_part("Ground Station - Basic Spes", "radio") is None
    assert not_this_part("Ethernet to HDMI Output Converter (Optional)", "camera") == "an optional accessory" and not_this_part("Overall", "vtx") is None
    assert own_value(["95 g"]) == ("95 g", None) and own_value(["10200 mAh 7.4V 2S Li-ion", "75.48 Wh"]) == ("10200 mAh 7.4V 2S Li-ion 75.48 Wh", None)
    assert own_value(["HM30 Air Unit:", "74 g", "HM30 Air Unit + 4S to 18S Power Module:", "109 g"]) == ("74 g", "HM30 Air Unit:")
    assert own_value(["Kit A:", "74 g", "Kit B:", "80 g"]) == (None, None)  # two configurations, neither a combination: no rule picks one
    assert own_value(["Power Module (Optional):", "16.8 ~ 75.6 V"]) == (None, None) and own_value([]) == (None, None)
    assert video_output([Row("Video Output Port", ["Ethernet"])])[:2] == ({"system": "ethernet", "interface": "Ethernet"}, "system 'ethernet' and interface 'Ethernet' from 'Video Output Port: Ethernet'")
    assert video_output([Row("Video Output", ["Ethernet / CVBS"])])[0] == {}  # two outputs on one line
    assert video_output([Row("Video Output Port", ["CVBS"])])[:2] == ({}, "the 'Video Output Port' row names 'CVBS', which this adapter reads as no camera system")
    assert video_output([Row("Image Sensor", ["1/2.9 Inch"])])[:2] == ({}, "the page prints no video output row")
    assert spec_groups("<html><body><table><tr><td>Weight</td><td>9 g</td></tr></table></body></html>") is None


def test_a_page_without_the_block_and_rows_that_disagree_are_held():
    """Synthetic: a page with no Technical Specifications block is held; the saved R1M page with a second Weight row of another value
    files no mass (the rows disagree) and is held for it; a powertrain page is held for the nested records the schema requires."""
    rec = parse(R1M, "camera", html="<!DOCTYPE html><html><head><title>R1M FPV HD Camera - Specs - SIYI</title></head><body><h2>Overview</h2></body></html>")
    assert rec.fields == {} and is_held(rec) == NO_SPEC_BLOCK and rec.name == "SIYI R1M FPV HD Camera"
    html = fixture_text(FX, PAGES[R1M])
    weight = '<span class="ql-size-16px">39g</span>'
    assert html.count(weight) == 1
    row_start = html.rindex('<div class="param-row', 0, html.index(weight))
    row_end = html.index('<div class="param-row', html.index(weight))
    second = html[row_start:row_end].replace(weight, '<span class="ql-size-16px">41g</span>')
    rec = parse(R1M, "camera", html=html[:row_end] + second + html[row_end:])
    assert "mass_g" not in rec.fields and rec.fields["system"] == "ethernet"
    assert "mass_g not filed: the rows disagree ('Weight: 39g' in 'General Specifications'; 'Weight: 41g' in 'General Specifications')" in rec.notes
    assert is_held(rec) == "the spec page prints no mass_g, which a camera record requires"
    assert required("powertrain") == ["motor", "esc", "mass_g", "cells_min", "cells_max"] and required("vtx") == ["system", "mass_g"]


def test_the_record_is_named_from_the_decoded_page_title():
    """Synthetic: the saved R1M page under a title with an entity, as SIYI's menus print 'RTK Positioning &amp; Orientation Module'. The
    record's name and the MPN `name_from_page` gives read the same decoded title; without a title the name passed in is used."""
    html = fixture_text(FX, PAGES[R1M])
    entity = "<title>RTK Positioning &amp; Orientation Module - Specifications</title>"
    rec = parse(R1M, "camera", html=html.replace(f"<title>{TITLES[R1M]}</title>", entity))
    assert rec.name == "SIYI RTK Positioning & Orientation Module"
    assert SIYI.name_from_page(html.replace(f"<title>{TITLES[R1M]}</title>", entity), R1M)["mpn"] == "RTK POSITIONING & ORIENTATION MODULE"
    untitled = html.replace(f"<title>{TITLES[R1M]}</title>", "")
    assert parse(R1M, "camera", html=untitled).name == "SIYI R1M FPV HD Camera" and SIYI.name_from_page(untitled, R1M)["mpn"] is None


# ---------------------------------------------------------------- the whole route on the fake session

def test_refresh_files_the_camera_the_handset_and_the_air_unit_and_holds_the_a8(tmp_path):
    sess = sitemap_session(**{u: n for u, n in PAGES.items()})
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={FX: fixture_text(FX, "robots.txt")})
    jobs.discover("siyi", rt=rt)
    rep = jobs.refresh_specs("siyi", rt=rt)
    assert rep["errors"] == [] and rep["blocked"] == 0 and rep["fetched"] == 4 and rep["gone"] == len(SPEC_URLS) - 4  # the other pages answer 404 here
    assert rep["named_from_page"] == 4 and rep["linked"] == 0 and rep["candidates"] == 3
    assert {h["url"]: h["why"] for h in rep["held"]} == {A8: is_held(parse(A8, "camera"))}
    sources, comps = read_candidates(rep["candidates_file"])
    by = {c["category"]: c for c in comps}
    assert set(by) == {"camera", "radio", "receiver"}
    cam = by["camera"]
    assert (cam["category"], cam["brand"], cam["mpn"], cam["name"], cam["system"], cam["interface"], cam["mass_g"]) == (
        "camera", "SIYI", "R1M FPV HD CAMERA", "SIYI R1M FPV HD Camera", "ethernet", "Ethernet", 39.0)
    assert cam["notes"].startswith(jobs.PAGE_NOTE.format(found="MPN R1M FPV HD CAMERA from the page title") + "; read the groups 'General Specifications'")
    assert (by["radio"]["mpn"], by["radio"]["closed_link"], by["radio"]["max_range_km"]) == ("MK32", "SIYI HM30", 15.0)
    assert (by["receiver"]["mpn"], by["receiver"]["closed_link"], by["receiver"]["video_in"], by["receiver"]["max_range_km"]) == ("HM30", "SIYI HM30", ["Ethernet"], 20.0)
    assert {s.url for s in sources} == {R1M, MK32, HM30}
    for src in sources:
        assert (src.publisher, src.publisher_class, src.terms, src.licence, src.access, src.robots, src.cost) == (
            "SIYI", PublisherClass.MANUFACTURER, Terms.SILENT, Licence.UNKNOWN, AccessRoute.HTTP, RobotsState.ALLOWED, CostClass.FREE)
    assert sess.urls()[:2] == [SITEMAP, SITEMAP0] and set(sess.urls()[2:]) == set(SPEC_URLS)


@on_the_captures
def test_the_fixtures_are_verbatim_excerpts_of_their_captures():
    """Provenance on the machine that read the pages: each capture is the file CaptureStore filed (its sha256 is its name, its row in
    index.jsonl gives the URL, the status and the time of the read); robots.txt and the sitemap index are their captures whole; every
    other fixture is passages of its capture in page order, each found once, joined by the omission line."""
    assert CAPTURE_DIR is not None
    index: dict[str, list[dict]] = {}  # a body read again unchanged keeps its file and gains a row, so one sha256 may have several reads
    for r in map(json.loads, (CAPTURE_DIR / "index.jsonl").read_text().splitlines()):
        index.setdefault(r["sha256"], []).append(r)
    for name, (url, fetched_at, fixture) in CAPTURES.items():
        sha = name.split(".")[0]
        body = (CAPTURE_DIR / name).read_bytes()
        assert hashlib.sha256(body).hexdigest() == sha and any((r["url"], r["status"], r["fetched_at"]) == (url, 200, fetched_at) for r in index[sha])
        if fixture is None:
            continue
        kept = fixture_bytes(FX, fixture)
        if fixture in ("robots.txt", "sitemap.xml"):
            assert kept == body
            continue
        if kept.endswith(b"\n") and not body.endswith(b"\n"):
            kept = kept[:-1]  # the line end that closes the fixture file, not the publisher's
        pieces = kept.split(OMITTED.encode())
        assert len(pieces) > 1 and all(body.count(p) == 1 for p in pieces), fixture
        assert [body.index(p) for p in pieces] == sorted(body.index(p) for p in pieces), fixture
    assert any(r["headers"].get("x-final-url") == f"{SITE}/en/privacyPolicy/" for r in index["1b8e142d3fd1078ec0345e056b2c5eede0306188358ed2b75ae1f65a2f8c888e"])
