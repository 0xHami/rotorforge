"""Lumenier (lumenier.com), package pub-lumenier: the register row and the evidence behind it (terms silent, robots allowed,
licence unknown: the footer reserves all rights and nothing grants any), discovery on the saved sitemap and the saved fibre-optic
collection page, category and MPN naming on Lumenier's own titles, handles and SKUs, the store's brand rule ('General' is filed
under Lumenier on the fibre-optic line only), and `parse_specs` on the four saved product pages: the 10 km fibre canister gives
length_m and spool_mass_g (a fibre_kit), the AXII 2 antenna gives connector, band, polarisation and mass, and the sky and ground
modules sold alone are held. Nine GETs on 2026-11-07 (robots.txt, the home page, the terms, the sitemap, one collection page, four
product pages), each body saved verbatim under catalog_data/raw/www.lumenier.com/ (tests_scrape/fixtures/README.md lists the
excerpts). Inputs edited inside a test are labelled synthetic. No test opens the network (the conftest blocks sockets) or starts a
browser."""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from datetime import UTC, date, datetime

import pytest

from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.schema.components import REQUIRED_FIELDS, Antenna, Category, FibreKit, parse_component
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Derivation, Licence, PublisherClass, RobotsState, Terms
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters_for_host
from rotorforge_scrape.adapters.manufacturers.lumenier import (
    COLLECTION_CATEGORY,
    LUMENIER,
    PDF_HELD,
    SEEDS,
    band_mhz,
    brand_problem,
    grams,
    handle_of,
    metres,
    number,
    polarisation,
)
from rotorforge_scrape.discovery import parse_sitemap
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.robots import RobotsCache

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
FX = "lumenier.com"
SITE = "https://www.lumenier.com"
SITEMAP = f"{SITE}/sitemap.xml"
FIBRE = f"{SITE}/collections/fiber-optic-solutions"
CANISTER = f"{SITE}/products/fiber-optic-canister-v2-10km"
ANTENNA = f"{SITE}/products/lumenier-axii-2-u-fl-5-8ghz-antenna-rhcp"
GROUND = f"{SITE}/products/fiber-optic-ground-module-system-v2"
SKY = f"{SITE}/products/fiber-optic-sky-module-system-v2"
PAGES = {CANISTER: "product_fiber-optic-canister-v2-10km_excerpt.html", ANTENNA: "product_lumenier-axii-2-u-fl-5-8ghz-antenna-rhcp_excerpt.html",
         GROUND: "product_fiber-optic-ground-module-system-v2_excerpt.html", SKY: "product_fiber-optic-sky-module-system-v2_excerpt.html"}
GUIDE = "https://cdn.shopify.com/s/files/1/0698/9525/8342/files/Fiber_Optic_User_Guide_2025.pdf?v=1765569275"
CHART = "https://lumeniercom.sharepoint.com/:b:/s/Marketing818/EQ1epTs6PVJKnbr5ZEU1pjYBfSitYp2yqbVle0pXQJMI9w?e=SAcMkU"

# the twelve canisters of the saved fibre-optic collection page: handle -> the SKU of the card's add-to-cart form
CANISTERS = {
    "fiber-optic-canister-10km": "G23813CN1Z", "fiber-optic-canister-v2-1km": "G24718CN1Z", "fiber-optic-canister-v2-2km": "G24719CN1Z",
    "fiber-optic-canister-v2-3km": "G24720CN1Z", "fiber-optic-canister-v2-5km": "G24721CN1Z", "fiber-optic-canister-v2-10km": "G24722CN1Z",
    "fiber-optic-canister-v2-15km": "G24723CN1Z", "fiber-optic-canister-v2-20km": "G24724CN1Z", "fiber-optic-canister-v2-25km": "G24725CN1Z",
    "fiber-optic-canister-v2-30km": "G24726CN1Z", "fiber-optic-canister-v2-40km": "G24727CN1Z", "fiber-optic-canister-v2-50km": "G24728CN1Z",
}
# the four fibre modules sold alone on the same page: a module of a kit, not a kit
MODULES = {"fiber-optic-ground-module-system": "Fiber Optic Ground Module System", "fiber-optic-ground-module-system-v2": "Fiber Optic Ground Module System V2",
           "fiber-optic-sky-module": "Fiber Optic Sky Module V1", "fiber-optic-sky-module-system-v2": "Fiber Optic Sky Module System V2"}


def capture(url: str, content_type: str = "text/html; charset=utf-8") -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 7), content_type=content_type, sha256="0" * 64, path="/tmp/lumenier.html")


def page(url: str) -> bytes:
    return fixture_bytes(FX, PAGES[url])  # bytes: the antenna page keeps the CRLF line ends it was served with


def parse(url: str, category: str, mpn: str, name: str | None = None, body: bytes | None = None):
    return LUMENIER.parse_specs(capture(url), body if body is not None else page(url), category, mpn, name)


def sitemap_products() -> list[str]:
    pages, children = parse_sitemap(fixture_bytes(FX, "sitemap.xml"))
    assert children == [] and len(pages) == 358
    return [u for u in pages if "/products/" in u]


# ---------------------------------------------------------------- the register row and its evidence

def test_lumenier_is_a_built_adapter_with_its_register_row():
    assert REGISTRY["lumenier"] is LUMENIER and LUMENIER.kind == "manufacturer" and LUMENIER.status == "built" and LUMENIER.platform == "shopify"
    assert LUMENIER.route == AccessRoute.HTTP and LUMENIER.licence == Licence.UNKNOWN and LUMENIER.file_hosts == ("cdn.shopify.com",)
    assert LUMENIER.brand == LUMENIER.publisher == "Lumenier" and LUMENIER.publisher_class == PublisherClass.MANUFACTURER and LUMENIER.note
    # the seeds: the sitemap, then every collection of the shop menu that is one catalogue category
    assert LUMENIER.seeds == SEEDS and SEEDS[0] == SITEMAP and len(SEEDS) == 20
    assert set(SEEDS[1:]) == {f"{SITE}/collections/{c}" for c, cat in COLLECTION_CATEGORY.items() if cat}
    assert {f"{SITE}/collections/{c}" for c in ("fiber-optic-solutions", "video-antennas", "radio-antennas", "frame-kits", "motors")} <= set(SEEDS)
    assert LUMENIER in adapters_for_host("www.lumenier.com") and adapter_for_url(CANISTER, kind="manufacturer") is LUMENIER
    assert adapter_for_url(FIBRE) is LUMENIER  # a seed URL names its adapter
    reg = Register()
    rule = reg.check(CANISTER)
    assert reg.check(SITEMAP).host == "lumenier.com" and reg.cost_flag(FIBRE) is None
    assert (rule.terms, rule.robots, rule.access, rule.licence, rule.cost, rule.read_on) == (
        Terms.SILENT, RobotsState.ALLOWED, AccessRoute.HTTP, Licence.UNKNOWN, CostClass.FREE, "2026-11-07")
    assert "'Lumenier.com is the online store owned and operated by Lumenier Holdco, LLC" in rule.note
    assert "nothing on automated access, crawling, scraping or copying" in rule.note and "Silent: read at the robots pacing" in rule.note
    # no grant is published: the licence is unknown, as the adapter itself declares, and the row quotes the rights statement
    assert "'Copyright © 2026 Lumenier. All Rights Reserved.', so the licence is unknown" in rule.note
    # the registry consistency rule for this adapter (tests_scrape/test_adapters.py checks every built adapter the same way)
    for host in LUMENIER.hosts + LUMENIER.file_hosts:
        assert reg.rule_for_host(host) is not None
        reg.check(f"https://{host}/")
    assert reg.rule_for_host("lumeniercom.sharepoint.com") is None  # the performance chart's host has no row: never fetched


def test_the_saved_terms_robots_and_footer_carry_the_rows_claims():
    rc = RobotsCache(None)
    rc.load_text("www.lumenier.com", fixture_text(FX, "robots.txt"))
    for url in (SITEMAP, CANISTER, FIBRE, f"{SITE}/collections/motors", f"{SITE}/collections/frame-kits", f"{SITE}/terms-and-conditions", f"{SITE}/"):
        assert rc.allowed(url), url
    for url in (f"{SITE}/cart", f"{SITE}/checkout", f"{SITE}/account", f"{SITE}/collections/motors?sort_by=price-ascending",
                f"{SITE}/policies/terms-of-service", f"{SITE}/search?q=motor", f"{SITE}/admin"):
        assert not rc.allowed(url), url
    assert rc.crawl_delay("www.lumenier.com") is None and set(rc.sitemaps("www.lumenier.com")) == {SITEMAP}  # named in three groups
    robots = fixture_text(FX, "robots.txt")
    assert len(fixture_bytes(FX, "robots.txt")) == 3488 and "User-agent: AhrefsBot\nCrawl-delay: 10" in robots and "User-agent: Nutch\nDisallow: /" in robots
    terms = fixture_text(FX, "terms-and-conditions_excerpt.html")
    assert "<title>Terms and Conditions | Lumenier</title>" in terms and 'href="/terms-and-conditions"' in terms and ">Terms &amp; Conditions</a>" in terms
    assert ("Lumenier.com is the online store owned and operated by Lumenier Holdco, LLC, a limited liability company under the laws of the state of "
            "Delaware, USA (&quot;Lumenier&quot;).") in terms
    assert "3.2 Incorrectly Published Product Details" in terms and "Please note that specifications and prices are subject to change without notice." in terms
    for heading in ("FPV Rules and Regulations", "Warning Notice", "No Warranty / Liability", "Questions About Terms?"):
        assert f">{heading}</h2>" in terms
    assert not any(w in terms.lower() for w in ("scrap", "crawl", "robot", "spider", "automat", "data mining", "harvest", "reproduc", "permission"))
    # the rights statement reserves all rights; the only 'license' on the page is the radio operator's licence of the FPV rules
    assert "Copyright © <!-- -->2026<!-- --> Lumenier. All Rights Reserved." in terms
    assert terms.lower().count("licen") == 2 and "may require a license and some countries may forbid its use" in terms
    assert 'In the USA, you will need a "HAM" amateur radio license.' in terms


def test_the_fibre_line_is_the_one_the_store_presents_as_its_own():
    """The evidence on the saved pages for filing the 'General' fibre-optic products under Lumenier: each links the performance chart
    on Lumenier's SharePoint and the manual in the store's own files, and the sky module's pictures carry Lumenier's name."""
    store_files = "https://cdn.shopify.com/s/files/1/0698/9525/8342/files/"  # where the store keeps its own product pictures
    assert GUIDE.startswith(store_files)
    for url in (CANISTER, GROUND, SKY):
        html = page(url).decode()
        assert f'href="{CHART}"' in html and ">Fiber Optics Performance Chart</a>" in html, url
        assert f'href="{GUIDE}"' in html and ">Fiber Optics Manual</a>" in html, url
        assert '"brand":{"@type":"Brand","name":"General"}' in html and f'"image":["{store_files}' in html, url
    assert "/files/lumenier-fiber-optics-sky-module-v2-front.jpg" in page(SKY).decode()
    assert '"brand":{"@type":"Brand","name":"Lumenier"}' in page(ANTENNA).decode()


# ---------------------------------------------------------------- discovery

def test_the_sitemap_is_cut_at_250_products_with_no_motor_frame_or_fibre_product():
    prods = sitemap_products()
    handles = [handle_of(u) or "" for u in prods]
    assert len(prods) == 250 and not [h for h in handles if "motor" in h or "frame" in h or "fiber-optic" in h]
    filed = [u for u in prods if LUMENIER.is_product_url(u)]
    assert len(filed) == 155
    assert Counter(LUMENIER.category_of(u) for u in filed) == Counter({"battery": 110, "antenna": 36, "esc": 7, "pdb": 1, "gps": 1})
    # what the handle settles, as a sitemap entry carries it (the MPN waits for the page's SKU)
    named = {
        "lumenier-axii-2-u-fl-5-8ghz-antenna-rhcp": "antenna",
        "lumenier-axii-hd-stubby-5-8ghz-antenna-for-dji-digital-hd-fpv-goggles": "antenna",  # the head ends at ' for ': an antenna
        "lumenier-elite-pro-60a-2-6s-blheli-32-4-in-1-esc": "esc",
        "lumenier-qav-pro-power-distribution-board": "pdb",
        "lumenier-sam-m10q-gps-module-ndaa": "gps",
        "lumenier-1300mah-4s-95c-lipo-battery-xt60": "battery",
    }
    for h, cat in named.items():
        url = f"{SITE}/products/{h}"
        assert url in prods and LUMENIER.is_product_url(url) and LUMENIER.category_of(url) == cat, h
        assert LUMENIER.mpn_of(None, None, h) is None
    # accessories, packs, bundles, a handset's battery, Remote ID and LED parts are never filed, whatever part word they carry
    for h in ("m3-anti-vibration-silicone-grommet-insert-for-flight-controllers-clear-5-pcs", "10cm-mmcx-male-to-mmcx-female-rg316-extension-cable",
              "lumenier-axii-2-5-8ghz-antenna-rhcp-2-pcs", "lumenier-axii-2-diversity-antenna-bundle-5-8ghz-rhcp",
              "lumenier-duality-dual-mox-hd-2-4-5-8ghz-dual-band-high-gain-antenna-combo-4pcs", "lumenier-2500mah-3s-radio-transmitter-lipo-battery",
              "lumenier-nav-3000mah-1s-18650-lithium-ion-battery-2pcs", "lumenier-rid-remote-id-module", "lumenier-qav-pro-led-kit", "lumenier-rgb-wireguard-led",
              "lumenier-adapter-plates-for-dji-o3-air-unit-module-m3-20x20", "lumenier-3k-carbon-fiber-sheet-4mm"):
        url = f"{SITE}/products/{h}"
        assert url in prods and not LUMENIER.is_product_url(url) and LUMENIER.category_of(url) is None, h


def test_the_collection_page_files_its_canisters_with_their_skus():
    html = fixture_text(FX, "collections_fiber-optic-solutions_excerpt.html")
    assert html.count("<h3 ") == 16
    entries = dict(LUMENIER.index_entries(html, FIBRE))
    assert set(entries) == {f"{SITE}/products/{h}" for h in CANISTERS}
    for h, sku in CANISTERS.items():
        meta = entries[f"{SITE}/products/{h}"]
        assert meta == {"title": meta["title"], "handle": h, "sku": sku, "listing": "fiber-optic-solutions", "category": "fibre_kit"}, h
        assert meta["title"].startswith("Fiber Optic Canister V")
    assert entries[CANISTER]["title"] == "Fiber Optic Canister V2 - 10km" and "mpn" not in entries[CANISTER]  # the MPN is the page's own SKU
    # the modules sold alone are on the page and are not filed; nor is the 'Load more' cursor link
    for h, title in MODULES.items():
        assert f'href="/products/{h}"' in html and f">{title}</a></h3>" in html and f"{SITE}/products/{h}" not in entries
        assert LUMENIER.category_of(title=title) is None and not LUMENIER.is_product_url(f"{SITE}/products/{h}")
    cursor = re.search(r'href="(/collections/fiber-optic-solutions\?cursor=[^"]+)"[^>]*>Load more</a>', html)
    assert cursor and not any("cursor=" in u for u in entries)
    # the collection table decides every collection the saved shop menu links, and nothing else
    menu = set(re.findall(r'href="/collections/([^"?#]+)"', html.splitlines()[1]))
    assert len(menu) == 44 and menu == set(COLLECTION_CATEGORY)


def test_discovery_reads_the_sitemap_and_the_collections(tmp_path):
    sess = FakeSession()
    sess.add(SITEMAP, 200, fixture_bytes(FX, "sitemap.xml"), "application/xml")
    sess.add(FIBRE, 200, fixture_bytes(FX, "collections_fiber-optic-solutions_excerpt.html"))
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"www.lumenier.com": fixture_text(FX, "robots.txt")})
    rep = jobs.discover("lumenier", rt=rt)
    others = [s for s in SEEDS if s not in (SITEMAP, FIBRE)]
    assert sess.urls() == list(SEEDS)  # one request per seed, the sitemap first; the robots Sitemap: line is the same URL
    assert rep["errors"] == [f"{s}: HTTP 404" for s in others]  # the collection pages not saved answer 404 here
    fr = Frontier(rt.settings.frontier_dir, "lumenier")
    assert rep["added"] == len(fr.records) == 155 + 12 and all(r.kind == "product" for r in fr.records.values())
    assert fr.records[CANISTER].meta == {"title": "Fiber Optic Canister V2 - 10km", "handle": "fiber-optic-canister-v2-10km", "sku": "G24722CN1Z",
                                         "listing": "fiber-optic-solutions", "category": "fibre_kit"}
    assert fr.records[CANISTER].parent_url == FIBRE
    assert fr.records[ANTENNA].meta == {"category": "antenna", "mpn": None} and fr.records[ANTENNA].parent_url is None
    assert GROUND not in fr.records and SKY not in fr.records


# ---------------------------------------------------------------- naming

def test_category_and_mpn_come_from_lumeniers_titles_and_skus():
    titles = {CANISTER: ("Fiber Optic Canister V2 - 10km", "fibre_kit", "G24722CN1Z"), ANTENNA: ("Lumenier AXII 2 U.FL 5.8GHz Antenna (RHCP)", "antenna", "10525"),
              GROUND: ("Fiber Optic Ground Module System V2", None, "G24729CN1Z"), SKY: ("Fiber Optic Sky Module System V2", None, "G24730CN1Z")}
    for url, (title, cat, sku) in titles.items():
        html = page(url).decode()
        assert f'"name":"{title}"' in html and f'"sku":"{sku}"' in html and f'<td class="px-4 py-2">{sku}</td>' in html, url
        assert LUMENIER.category_of(url=url, title=title) == cat and LUMENIER.mpn_of(title, sku) == sku, url
        named = LUMENIER.name_from_page(html, url)
        assert (named["category"], named["mpn"], named["held"]) == (cat, sku, None), url
        assert named["named_by"] == ({"category": "JSON-LD Product name", "mpn": "JSON-LD Product sku"} if cat else {"mpn": "JSON-LD Product sku"}), url
    # the page's own title, not the card's or the sitemap's, gives the name; a title or handle alone gives no MPN
    assert LUMENIER.mpn_of("Fiber Optic Canister V2 - 10km") is None and LUMENIER.mpn_of(None, "  ", "fiber-optic-canister-v2-10km") is None
    assert LUMENIER.mpn_of(None, "g24722cn1z ") == "G24722CN1Z" and LUMENIER.mpn_of(None, "not a sku!") is None
    for url in (CANISTER, ANTENNA, CANISTER + "/"):
        assert LUMENIER.is_product_url(url), url
    for url in (GROUND, SKY, FIBRE, CANISTER + "?variant=47738784612582", f"{SITE}/collections/fiber-optic-solutions?cursor=x&direction=next",
                f"{SITE}/terms-and-conditions", "https://lumenier.example/products/fiber-optic-canister-v2-10km", GUIDE):
        assert not LUMENIER.is_product_url(url), url


def test_the_brand_rule_files_lumenier_and_the_fibre_line_and_holds_the_rest():
    """Synthetic: the saved antenna and canister pages with their JSON-LD brand edited. Another maker's brand holds the page; the
    store's vendor 'General' holds it unless the product is of the fibre-optic line; Lumenier passes, and so does a page without a brand."""
    antenna, canister = page(ANTENNA).decode(), page(CANISTER).decode()
    lumenier_brand, general_brand = '"brand":{"@type":"Brand","name":"Lumenier"}', '"brand":{"@type":"Brand","name":"General"}'
    assert lumenier_brand in antenna and general_brand in canister
    cases = {
        "another maker": (antenna.replace(lumenier_brand, '"brand":{"@type":"Brand","name":"TBS"}'), ANTENNA, "antenna", "10525",
                          "the page's JSON-LD brand 'TBS' is another maker's: Lumenier resells it, and a reseller page is not a source"),
        "General off the fibre line": (antenna.replace(lumenier_brand, general_brand), ANTENNA, "antenna", "10525",
                                       ("the page's JSON-LD brand 'General' is the store's vendor for products sold without a maker's name, and the product "
                                        "is not of the fibre-optic line Lumenier presents as its own: no maker is named")),
    }
    for label, (html, url, cat, mpn, why) in cases.items():
        named = LUMENIER.name_from_page(html, url)
        assert (named["category"], named["mpn"], named["held"]) == (None, None, f"{why}; capture saved, a human names the part"), label
        rec = parse(url, cat, mpn, body=html.encode())
        assert is_held(rec) == why, label
    rec = parse(CANISTER, "fibre_kit", "G24722CN1Z", body=canister.replace(general_brand, lumenier_brand).encode())
    assert is_held(rec) is None and not any("General" in n for n in rec.notes)
    rec = parse(CANISTER, "fibre_kit", "G24722CN1Z", body=canister.replace(general_brand + ",", "").encode())
    assert is_held(rec) is None and rec.fields["length_m"] == 10100
    assert brand_problem(["Lumenier", "LUMENIER"], None) is None and brand_problem(["General"], "Fibre-Optic Spool") is None and brand_problem([], None) is None


# ---------------------------------------------------------------- parse_specs: the fibre canister and the antenna

def test_the_10km_canister_gives_its_fibre_length_and_spool_mass():
    """The canister's printed length, spool mass and fibre diameter (PHY-018: 'Wire diameter: 0.26 mm (30AWG)'; the page prints no
    mass per metre, so the payout rate needs a sourced density)."""
    html = page(CANISTER).decode()
    for printed in ("<li>Fiber length: ~10,100 m (10 km)</li>", "<li>Weight (with fiber): 0.95kg</li>", "<li>Sky Module: Built-in</li>",
                    "<li>Dimensions: 101 mm diameter × 355 mm height</li>", "<li>Wire diameter: 0.26 mm (30AWG)</li>"):
        assert printed in html
    rec = parse(CANISTER, "fibre_kit", "G24722CN1Z", "Fiber Optic Canister V2 - 10km")
    assert is_held(rec) is None and rec.category == "fibre_kit" and rec.brand == "Lumenier" and rec.name == "Fiber Optic Canister V2 - 10km"
    assert rec.fields == {"mass_g": 950.0, "length_m": 10100.0, "spool_mass_g": 950.0, "fibre_diameter_mm": 0.26, "gtin": "723326382703"}
    assert "fibre_g_per_m" not in rec.fields
    # the normaliser reads the weight in its printed unit (950 g), so the adapter has no mass to convert and no note to write
    assert rec.derivation == Derivation.PARSED_HTML and rec.field_derivation == {f: Derivation.PARSED_HTML for f in ("length_m", "spool_mass_g", "fibre_diameter_mm", "gtin")}
    assert rec.notes == [
        ("the page's JSON-LD brand is 'General', the store's vendor for products sold without a maker's name; the fibre-optic line is the one the store "
         "presents as its own: filed under Lumenier, the publisher of the page"),
        ("fibre fields read from Lumenier's labels: length_m 10100 ('Fiber length: ~10,100 m (10 km)'); spool_mass_g 950 ('Weight (with fiber): 0.95kg', "
         "the canister with its fibre); fibre_diameter_mm 0.26 ('Wire diameter: 0.26 mm (30AWG)')"),
        "gtin 723326382703 from the JSON-LD Product gtin",
        "the page names no video or control interface: video_in, control_out, ground_video_out and ground_control_in stay empty",
    ]
    # what the schema has no field for, and the size the normaliser cannot read (two figures, not three), travel in the notes unread
    assert rec.unmapped == {"Country of Origin": "China", "Note": "This is the V2 Canister. It is not compatible with V1 modules and components.",
                            "Outlet nozzle": "Aluminum alloy for smooth payout", "Shell material": "ABS",
                            "Sky Module": "Built-in", "Dimensions": "101 mm diameter × 355 mm height"}
    assert "dims" not in rec.fields and "fibre_g_per_m" not in rec.fields and "airborne_unit_mass_g" not in rec.fields
    d = rec.to_component_dict()
    assert set(d["provenance"]) == set(rec.fields) and all(p["source_id"] == rec.source.id and p["retrieved_at"] == "2026-11-07"
                                                           and p["derivation"] == "parsed_html" for p in d["provenance"].values())
    assert d["datasheet_url"] == CANISTER and rec.source.publisher == "Lumenier" and rec.source.licence == Licence.UNKNOWN
    kit = parse_component(d)
    assert isinstance(kit, FibreKit) and kit.length_m == 10100 and kit.spool_mass_g == 950 and kit.video_in == [] and kit.ground_video_out == []
    assert kit.is_sourced({rec.source.id: PublisherClass.MANUFACTURER}) and set(REQUIRED_FIELDS[Category.FIBRE_KIT]) <= set(rec.fields)


def test_the_axii_2_antenna_gives_connector_band_polarisation_and_mass():
    html = page(ANTENNA).decode()
    for printed in ("<strong>Weight:</strong> 2.4g", "<strong>Connector:</strong> U.FL", "<strong>Bandwidth:</strong> 5.3GHz-6.2GHz",
                    "<li>Right Hand Circular (RHCP)</li>", "<strong>Size:</strong> 77mm x 17mm"):  # no-break spaces as served
        assert printed in html, printed
    rec = parse(ANTENNA, "antenna", "10525")
    assert is_held(rec) is None and rec.name == "Lumenier AXII 2 U.FL 5.8GHz Antenna (RHCP)"  # no name handed over: the page's own title
    assert rec.fields == {"mass_g": 2.4, "connector": "U.FL", "band_mhz": 5800.0, "polarisation": "RHCP", "gtin": "082652057670"}
    assert rec.field_derivation == {"band_mhz": Derivation.PARSED_HTML, "polarisation": Derivation.PARSED_HTML, "gtin": Derivation.PARSED_HTML}
    assert rec.notes == ["band_mhz 5800 and polarisation RHCP from the title Lumenier names the antenna by ('Lumenier AXII 2 U.FL 5.8GHz Antenna (RHCP)')",
                         "gtin 082652057670 from the JSON-LD Product gtin"]
    # the printed bandwidth is a range, not the band the antenna is named for; the size has two figures: both stay unread
    assert rec.unmapped["Bandwidth"] == "5.3GHz-6.2GHz" and rec.unmapped["Size"] == "77mm x 17mm" and rec.unmapped["Gain"] == "2.2dbic"
    assert "SKU" not in rec.unmapped and "UPC (GTIN)" not in rec.unmapped and "dims" not in rec.fields
    ant = parse_component(rec.to_component_dict())
    assert isinstance(ant, Antenna) and (ant.connector, ant.band_mhz, ant.polarisation, ant.mass_g) == ("U.FL", 5800.0, "RHCP", 2.4)
    assert ant.is_sourced({rec.source.id: PublisherClass.MANUFACTURER}) and set(REQUIRED_FIELDS[Category.ANTENNA]) <= set(rec.fields)


def test_an_antenna_whose_title_names_no_single_band_is_held():
    """Synthetic: the saved antenna page with its title naming two bands. The antenna schema requires band_mhz, so the record is held
    with the reason rather than written for promote to refuse."""
    body = page(ANTENNA).decode().replace('"name":"Lumenier AXII 2 U.FL 5.8GHz Antenna (RHCP)"', '"name":"Lumenier AXII 2 U.FL 2.4/5.8GHz Antenna (RHCP)"')
    rec = parse(ANTENNA, "antenna", "10525", body=body.encode())
    assert "band_mhz" not in rec.fields and rec.fields["polarisation"] == "RHCP" and rec.fields["connector"] == "U.FL"
    assert "band_mhz" not in REQUIRED_FIELDS[Category.ANTENNA]  # the sourced gate does not ask for it; the Antenna model does
    assert is_held(rec) == "the antenna schema cannot hold the record: needs band_mhz, which the page does not give"


@pytest.mark.parametrize("url, mpn, figures", [
    (GROUND, "G24729CN1Z", ("<li>Capacity: 7800 mAh</li>", "<li>Connections: Standard FPV interface</li>")),  # a narrow no-break space as served
    (SKY, "G24730CN1Z", ("<li>Power supply: 9V~24V ≤1A</li>", "<li>Weight: 15.5g</li>")),
])
def test_a_fibre_module_sold_alone_is_no_kit_and_is_held(url, mpn, figures):
    html = page(url).decode()
    assert all(f in html for f in figures) and "Fiber length" not in html and "Weight (with fiber)" not in html
    named = LUMENIER.name_from_page(html, url)
    assert named["category"] is None and named["mpn"] == mpn and not LUMENIER.is_product_url(url)
    # handed the fibre_kit category anyway, the record is held: a module prints neither the fibre length nor the spool mass
    rec = parse(url, "fibre_kit", mpn)
    assert "required fields the page does not print: length_m, spool_mass_g" in rec.notes
    assert is_held(rec) == "the fibre_kit schema cannot hold the record: needs length_m, spool_mass_g, which the page does not give"


def test_a_linked_pdf_is_held_unread():
    rec = LUMENIER.parse_specs(capture(GUIDE, "application/pdf"), b"%PDF-1.7 synthetic", "fibre_kit", "G24722CN1Z", "Fiber Optic Canister V2 - 10km")
    assert rec.fields == {} and is_held(rec) == PDF_HELD.removeprefix("held: ") and rec.source.url == GUIDE


def test_the_unit_readers_take_the_printed_unit_only():
    """Synthetic strings in the shapes Lumenier prints."""
    assert number("~10,100 m (10 km)") == 10100 and number("2,050") == 2050 and number("0,95") == 0.95 and number("0,386") == 0.386 and number("n/a") is None
    assert grams("0.95kg") == 950 and grams("2.4g") == 2.4 and grams("1 lb") == 453.592 and grams("3.5 oz") == 99.223 and grams("950") is None
    assert metres("~10,100 m (10 km)") == 10100 and metres("2 km") == 2000 and metres("0.26 mm (30AWG)") is None and metres("10100") is None
    assert band_mhz("Lumenier AXII 2 U.FL 5.8GHz Antenna (RHCP)") == 5800 and band_mhz("Lumenier 915MHz Antenna") == 915
    assert band_mhz("Lumenier Duality Dual MOX HD 2.4/5.8GHz Dual Band High Gain Antenna (1pc)") is None and band_mhz("Lumenier AXII Patch Antenna") is None
    assert polarisation("Lumenier AXII 2 Long Range 5.8GHz Antenna (LHCP)") == "LHCP" and polarisation("RHCP and LHCP set") is None and polarisation(None) is None


# ---------------------------------------------------------------- the whole route on the fake session

def test_refresh_writes_the_canister_and_the_antenna_and_holds_the_manual(tmp_path):
    sess = FakeSession()
    sess.add(SITEMAP, 200, fixture_bytes(FX, "sitemap.xml"), "application/xml")
    sess.add(FIBRE, 200, fixture_bytes(FX, "collections_fiber-optic-solutions_excerpt.html"))
    for url in PAGES:
        sess.add(url, 200, page(url))
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"www.lumenier.com": fixture_text(FX, "robots.txt")})
    jobs.discover("lumenier", rt=rt)
    rep = jobs.refresh_specs("lumenier", rt=rt)
    assert rep["errors"] == [] and rep["blocked"] == 0 and rep["held"] == []
    assert rep["fetched"] == 2 and rep["gone"] == 165 and rep["named_from_page"] == 2  # the other product pages answer 404 here
    assert GROUND not in sess.urls() and SKY not in sess.urls()  # the modules sold alone are never requested
    assert rep["candidates"] == 2 and rep["linked"] == 1  # the manual on cdn.shopify.com (a register row) joins the frontier; the chart does not
    sources, comps = read_candidates(rep["candidates_file"])
    by_mpn = {c["mpn"]: c for c in comps}
    assert set(by_mpn) == {"G24722CN1Z", "10525"}
    kit, ant = by_mpn["G24722CN1Z"], by_mpn["10525"]
    assert (kit["category"], kit["brand"], kit["name"], kit["length_m"], kit["spool_mass_g"]) == ("fibre_kit", "Lumenier", "Fiber Optic Canister V2 - 10km", 10100.0, 950.0)
    assert (ant["category"], ant["name"], ant["band_mhz"], ant["connector"]) == ("antenna", "Lumenier AXII 2 U.FL 5.8GHz Antenna (RHCP)", 5800.0, "U.FL")
    assert kit["notes"].startswith("Named from the page: MPN G24722CN1Z from the JSON-LD Product sku; ")
    assert ant["notes"].startswith("Named from the page: MPN 10525 from the JSON-LD Product sku; ")
    assert {(s.publisher, s.terms, s.licence, s.access, s.robots, s.cost) for s in sources} == {
        ("Lumenier", Terms.SILENT, Licence.UNKNOWN, AccessRoute.HTTP, RobotsState.ALLOWED, CostClass.FREE)}
    assert sorted(s.url for s in sources) == sorted([CANISTER, ANTENNA]) and all(s.publisher_class == PublisherClass.MANUFACTURER for s in sources)
    fr = Frontier(rt.settings.frontier_dir, "lumenier")
    guide = fr.records[GUIDE]
    assert guide.kind == "pdf" and guide.parent_url == CANISTER and (guide.meta["category"], guide.meta["mpn"]) == ("fibre_kit", "G24722CN1Z")
    # the next run fetches the manual and holds it unread (synthetic body: the adapter never reads it)
    sess.add(GUIDE, 200, b"%PDF-1.7 synthetic", "application/pdf")
    rep2 = jobs.refresh_specs("lumenier", rt=rt)
    assert rep2["fetched"] == 1 and rep2["candidates"] == 0 and rep2["held"] == [{"url": GUIDE, "why": PDF_HELD.removeprefix("held: ")}]


def test_the_whole_files_are_their_captures_and_every_fixture_has_its_readme_line():
    """robots.txt and the sitemap are kept whole: their sha256 is the one of the capture under catalog_data/raw/www.lumenier.com/
    (git-ignored) that the README line names. Every Lumenier fixture has its README line."""
    whole = {"robots.txt": "569a4c12e400714ad1262d27057e4cd02c4cb956a6c126aef118b0c3067810bc",
             "sitemap.xml": "84d55bc9bfb714eb6739909ef13dccc0d06030868e00c81586d744702518cd81"}
    readme = fixture_text("README.md")
    for name, sha in whole.items():
        assert hashlib.sha256(fixture_bytes(FX, name)).hexdigest() == sha and f"`{sha[:8]}…`" in readme, name
    for name in ("robots.txt", "sitemap.xml", "terms-and-conditions_excerpt.html", "collections_fiber-optic-solutions_excerpt.html", *PAGES.values()):
        assert f"`lumenier.com/{name}`" in readme, name
