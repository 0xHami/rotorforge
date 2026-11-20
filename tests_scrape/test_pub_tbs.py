"""Package pub-tbs: Team BlackSheep (team-blacksheep.com). The register row (terms silent: no terms published; robots allowed;
licence unknown) agrees with the saved footer, Legal Information page and robots.txt, and with the adapter; the `tbs` adapter is
built and registered and its seeds are category listings the register and robots permit; every category of the shop's two saved
menus (the sidebar tree and the slide-out CATEGORIES menu) is decided, each seed under TBS's own heading for its catalogue
category; discovery on the saved 5G8 omni antenna
listing files TBS's own antennas with category and MPN and leaves the resold brands, the antenna packs and the two-piece sets out,
directly and through `jobs.discover`; `parse_specs` checks each saved product page's own shop category, reads the receiver, VTX,
antenna and radio pages with TBS provenance, files a band only as printed or, marked computed, from TBS's band name inside the
printed limits and never beside a frequency it does not read, files a weight range at its upper figure, leaves a figure printed as
a bound out (the Unify's 'Output Power: 25 / 100 / 400 / 500+ mW' gives no power_mw_max), and holds a record the category's model
cannot be built from (the Crossfire receiver, which prints no single band); through `jobs.refresh_specs` and the engine's promote
the VTX, antenna and radio reach the sourced catalogue. The saved pages are listed with their provenance in
tests_scrape/fixtures/README.md; the pages and pairs built inside a test are labelled synthetic. No test opens the network."""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import UTC, date, datetime
from html.parser import HTMLParser
from pathlib import Path

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, make_source
from rotorforge_engine.catalog.ingest.cli import main as ingest_main
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.catalog.ingest.normalise import normalise_record
from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema.components import REQUIRED_FIELDS, Category, ComponentBase, parse_component
from rotorforge_engine.schema.provenance import Derivation, Licence, PublisherClass
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters
from rotorforge_scrape.adapters.manufacturers.tbs import (
    LISTING_CATEGORY,
    PARENTS_OF_SEEDED_LEAVES,
    SEEDS,
    SHOP,
    TBS,
    clean,
    link_fields,
    mass_from_range,
    model_required,
    page_title,
    pieces,
    printed_frequencies,
    shop_category,
    stray_figures,
)
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.http import apply_rule
from rotorforge_scrape.robots import Robots
from rotorforge_scrape.settings import REPO_ROOT

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

HOST = "team-blacksheep.com"
NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
PRODUCTS = "https://www.team-blacksheep.com/products/"
OMNI = SHOP + "fpv-equipment-antennas-5g8-omni-directional"
LISTING = "shop_cat_antennas-5g8-omni_excerpt.html"
RX = PRODUCTS + "prod:crossfire_nano_rx"
PAGES = {  # category -> (saved excerpt, product handle)
    "receiver": ("product_crossfire_nano_rx_excerpt.html", "prod:crossfire_nano_rx"),
    "vtx": ("product_unifypro32_nano_excerpt.html", "prod:unifypro32_nano"),
    "antenna": ("product_triumph_pro_ufl_excerpt.html", "prod:triumph_pro_ufl"),
    "radio": ("product_tango2_pro_excerpt.html", "prod:tbs_tango2_pro"),
}
# the 21 TBS antennas of the saved listing (58 cards: 30 resold VAS, IB Crazy and ORT items, 2 TBS antenna packs and 5 TBS two-piece
# sets are not filed)
EXPECTED_ANTENNAS = {
    "product:8876": "AIRSCREW STUB (RHCP SMA)", "prod:tbs_airscrew_rhcpufl": "AIRSCREW (U.FL)", "prod:tbs_airscrew_rhcpmmc": "AIRSCREW (MMCX)",
    "prod:tbs_airscrew_rhsma90": "AIRSCREW (SMA 90 DEGREE)", "prod:tbs_airscrew_rhcpsma": "AIRSCREW (RHCP SMA)",
    "prod:triumph_pro_lsma_lr": "TRIUMPH PRO (LHCP SMA) LONG RANGE", "prod:triumph_pro_sma_lr": "TRIUMPH PRO (SMA) LONG RANGE",
    "prod:triumphpro_lhcp_smas": "TRIUMPH PRO (LHCP SMA STUB)", "prod:triumphpro_lhcp_sma": "TRIUMPH PRO (LHCP SMA)",
    "prod:triumphpro_lhcp_mm90": "TRIUMPH PRO (LHCP MMCX 90°)", "prod:triumphpro_lhcp_mmcx": "TRIUMPH PRO (LHCP MMCX)",
    "prod:triumphpro_lhcp_ufl": "TRIUMPH PRO (LHCP U.FL)", "prod:triumph_pro_smastub": "TRIUMPH PRO (SMA STUB)", "prod:triumph_pro_sma": "TRIUMPH PRO (SMA)",
    "prod:triumph_pro_ufl": "TRIUMPH PRO (U.FL)", "prod:triumph_pro_mmcx": "TRIUMPH PRO (MMCX)", "prod:triumph_pro_mmcx90": "TRIUMPH PRO (MMCX 90°)",
    "prod:5g8_microant": "5G8 MICRO ANTENNA", "prod:oblivion_dogs_rocket": "OBLIVION DOG'S ROCKET", "product:1914": "5G8 MMCX LINEAR ANTENNA",
    "product:984": "UNIFY PRO 5G8 LINEAR ANTENNA",
}
# the five TBS two-piece sets of the saved listing, by handle and card title
SETS = {
    "prod:rpsma_stub_triumph_l": "TBS Triumph-Stub RPSMA (LHCP 2pcs) BLOWOUT", "prod:rpsma_stub_triumph_r": "TBS Triumph-Stub RPSMA (RHCP 2pcs)",
    "prod:sma_stub_triumph_r": "TBS Triumph-Stub SMA (RHCP 2pcs)", "prod:tbs_triumph_sma": "TBS Triumph SMA (RHCP 2pcs)", "prod:tbs_triumph": "TBS Triumph RP-SMA (RHCP 2pcs)",
}
CARD = re.compile(r'<a href="/products/([^"]+)"[^>]*>\s*<img\b[^>]*>\s*<p>\s*<b>(.*?)</b>', re.S)


def capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 7), content_type="text/html; charset=UTF-8", sha256="0" * 64, path="/tmp/x.html")


def parse(category: str) -> CandidateRecord:
    """The saved page through parse_specs as `jobs.refresh_specs` calls it (frontier MPN and title from the card), the register row applied."""
    page, handle = PAGES[category]
    content = fixture_bytes(HOST, page)
    title = page_title(content.decode())
    mpn = TBS.mpn_of(title)
    assert mpn is not None
    rec = TBS.parse_specs(capture(PRODUCTS + handle), content, category, mpn, title)
    apply_rule(rec, Register().rule_for_host(HOST))
    return rec


def gate(rec: CandidateRecord) -> tuple[ComponentBase, bool]:
    """The candidate as promote builds it (`parse_component`), and whether it passes the validator and the sourced gate."""
    cat = Catalogue()
    assert rec.source is not None
    cat.add_source(rec.source)
    comp = parse_component(rec.to_component_dict())
    cat.add_component(comp)
    return comp, cat.is_sourced(comp) and not validate_all([comp]).errors(comp.id)


def sidebar(*chain: tuple[str, str]) -> str:
    """Synthetic: a shop sidebar whose `category active` entries are `chain` (slug, name), from the top down, as TBS marks a product's."""
    opened = "".join(f'<li class="category active loadable" x-cms-id="{i}"><a href="/shop/cat:{slug}">{name}</a><ul class="displayNone">' for i, (slug, name) in enumerate(chain))
    return '<ul class="category">' + opened + "</ul></li>" * len(chain) + "</ul>"


def product_page(title: str, specs: dict[str, str], chain: tuple[tuple[str, str], ...] = ()) -> bytes:
    """Synthetic: a TBS product page with a sidebar chain, a title and a specification list."""
    items = "".join(f"<li>{k}: {v}</li>" for k, v in specs.items())
    return (sidebar(*chain) + f'<div id="product_description"><div><h1 class="category-header text-left">{title}</h1></div></div><ul>{items}</ul>').encode()


OMNI_CHAIN = (("fpv-equipment", "FPV Equipment"), ("fpv-equipment-antennas", "Antennas"), ("fpv-equipment-antennas-5g8", "5G8"),
              ("fpv-equipment-antennas-5g8-omni-directional", "Omni Directional"))


class MenuPaths(HTMLParser):
    """TBS's names, from the top down, of every /shop/cat: entry of one saved category menu: a nested list whose entries are links
    (the sidebar tree), onclick spans (the slide-out CATEGORIES menu) or plain-text headings."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.levels: list[str | None] = [None]
        self.paths: dict[str, tuple[str, ...]] = {}
        self.slug: str | None = None
        self.text: list[str] = []

    def name(self) -> None:
        name = " ".join("".join(self.text).split())
        if name and self.levels[-1] is None:
            self.levels[-1] = name
        self.text = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "ul":
            self.name()  # a plain-text heading names its entry when the entry's own list opens
            self.levels.append(None)
        elif tag == "li":
            self.levels[-1], self.text = None, []
        m = re.match(r"/shop/cat:([\w-]+)$", a.get("href") or "") or re.search(r"self\.location='/shop/cat:([\w-]+)'", a.get("onclick") or "")
        if m:
            self.slug, self.text = m.group(1), []

    def handle_data(self, data: str) -> None:
        self.text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("a", "span") and self.slug is not None:
            self.name()
            self.paths.setdefault(self.slug, tuple(n for n in self.levels if n))
            self.slug = None
        elif tag == "ul" and len(self.levels) > 1:
            self.levels.pop()


def menus() -> tuple[dict[str, tuple[str, ...]], dict[str, tuple[str, ...]]]:
    """The saved listing's two category menus, each one line of the page: the sidebar tree and the slide-out CATEGORIES menu."""
    lines = fixture_text(HOST, LISTING).splitlines()
    found = []
    for marker in ('<ul class="category">', "self.location='/shop/cat:"):
        (line,) = [text for text in lines if marker in text]
        parser = MenuPaths()
        parser.feed(line)
        found.append(parser.paths)
    return found[0], found[1]


# ---------------------------------------------------------------- terms, robots, register, registry

def test_the_register_row_says_terms_silent_robots_allowed_licence_unknown_and_the_saved_pages_agree():
    reg = Register()
    rule = reg.rule_for_host("www.team-blacksheep.com")
    assert rule is not None and rule.publisher_class == "manufacturer" and rule.robots is not None and rule.access is not None
    assert (rule.terms.value, rule.robots.value, rule.cost.value, rule.access.value, rule.licence.value, rule.read_on) == ("silent", "allowed", "free", "http", "unknown", "2026-11-07")
    assert TBS.licence is Licence.UNKNOWN and rule.licence is TBS.licence  # the row and the adapter agree: no saved page states a licence
    assert reg.check(RX).host == HOST and reg.cost_flag(RX) is None
    footer, legal = fixture_text(HOST, "home_footer_excerpt.html"), fixture_text(HOST, "legal_about_excerpt.html")
    assert [h for h in re.findall(r'href="([^"]+)"', footer) if h.startswith("/")] == ["/map", "/privacy", "/about", "/"]  # no terms page is linked
    assert "© 2026 TEAM BLACKSHEEP. All Rights Reserved." in footer and "Blacksheep Avionics Co Ltd" in legal and "Conceptos Pirker GmbH" in legal
    for page in (footer, legal):
        assert not re.search(r"terms|condition|robot|scrap|crawl|automat|reproduc|licen[cs]e", page, re.I)
    robots = Robots.parse(fixture_text(HOST, "robots.txt"))
    assert robots.allowed(RX) and robots.allowed(OMNI) and not robots.allowed("https://www.team-blacksheep.com/invoice.php?id=1") and robots.sitemaps == []
    assert robots.allowed("https://www.team-blacksheep.com/") and robots.allowed("https://www.team-blacksheep.com/about")  # the two pages read before robots.txt
    assert rule.note is not None and "LEGAL INFORMATION / IMPRESSUM" in rule.note and "Disallow: /invoice.php*" in rule.note
    assert "read before robots.txt at 17:41:17 UTC, which allows both" in rule.note and "Licence unknown: neither page states a licence" in rule.note


def test_the_adapter_is_built_registered_and_every_seed_is_a_listing_the_register_and_robots_permit():
    assert REGISTRY["tbs"] is TBS and TBS in adapters(kind="manufacturer", status="built")
    assert (TBS.brand, TBS.publisher, TBS.publisher_class, TBS.route.value, TBS.file_hosts) == ("Team BlackSheep", "Team BlackSheep", PublisherClass.MANUFACTURER, "http", ())
    reg, robots = Register(), Robots.parse(fixture_text(HOST, "robots.txt"))
    assert all(reg.rule_for_host(h) is not None for h in TBS.hosts)
    for seed in TBS.seeds:
        assert reg.check(seed).host == HOST and robots.allowed(seed)
    assert adapter_for_url(RX) is TBS and adapter_for_url(OMNI) is TBS
    assert TBS.is_product_url(RX) and TBS.is_product_url(PRODUCTS + "product:8876")
    assert not TBS.is_product_url(OMNI) and not TBS.is_product_url("https://www.team-blacksheep.com/about") and not TBS.is_product_url("https://other.example/products/prod:x")


def test_every_category_of_the_saved_menus_is_decided_and_each_seed_holds_one_catalogue_category():
    side, menu = menus()
    assert len(side) == 159 and set(side) == set(re.findall(r'href="/shop/cat:([^"]+)"', fixture_text(HOST, LISTING)))
    assert len(menu) == 155 and len(set(menu) - set(side)) == 24 and set(LISTING_CATEGORY) == set(side) | set(menu)  # the slide-out menu adds 24
    assert all(side[s] == menu[s] for s in set(side) & set(menu))  # the two menus place each category they share alike
    seeded = [s.removeprefix(SHOP) for s in SEEDS]
    assert set(seeded) == {slug for slug, cat in LISTING_CATEGORY.items() if cat} - PARENTS_OF_SEEDED_LEAVES and len(seeded) == len(set(seeded)) == 82
    assert Counter(LISTING_CATEGORY[s] for s in seeded) == {"frame": 10, "propeller": 18, "motor": 21, "antenna": 7, "battery": 7, "receiver": 3, "stack": 2,
                                                            "goggles": 2, "camera": 5, "flight_controller": 1, "esc": 1, "gps": 1, "vtx": 3, "radio": 1}
    # the catalogue categories only the slide-out menu names, each seeded
    assert {s: LISTING_CATEGORY[s] for s in set(menu) - set(side) if LISTING_CATEGORY[s]} == {
        "fpv-equipment-vtx-1g3": "vtx", "fpv-equipment-vtx-2g4": "vtx", "battery-3s": "battery", "battery-5s": "battery", "battery-7s": "battery",
        "motors-08xx": "motor", "motors-11xx": "motor", "motors-16xx": "motor", "fpv-equipment-fpv-cameras-2122mm": "camera",
        "fpv-equipment-fpv-cameras-26mm": "camera", "fpv-equipment-fpv-cameras-whoop": "camera"}
    # TX modules, mixed pages, frame parts, video receivers, OSD boards, brushed motors (the engine models brushless ones), other brands,
    # accessories: no catalogue part
    for slug in ("rc-link-tx-modules-2g4", "cat_crossfire", "cat_tracer", "frames-frame-parts-source-one", "fpv-equipment-vrx-5g8", "fpv-equipment-vrx-2g4",
                 "fpv-equipment-osd", "motors-brushed", "clearance", "ethix", "rc-link-receivers-accessories"):
        assert LISTING_CATEGORY[slug] is None, slug


def test_each_seed_sits_in_the_saved_menus_under_the_tbs_heading_of_its_catalogue_category():
    """The table follows TBS's own category names in the saved menus, not the slugs: a family of size or band classes sits under one
    heading ('Frames > 5" Frame'), every other seed is named for its kind ('Electronics > GPS')."""
    side, menu = menus()
    paths = {**menu, **side}
    families = {"frame": {"Frames"}, "motor": {"Motors"}, "propeller": {"Props"}, "battery": {"Battery"}, "camera": {"FPV Equipment > FPV Cameras"},
                "vtx": {"FPV Equipment > VTX"}, "antenna": {"FPV Equipment > Antennas", "FPV Equipment > Antennas > 5G8", "RC Link > Antennas"}}
    kinds = {"flight_controller": {"Electronics > Flight Controllers (FC)"}, "esc": {"Electronics > Electronic Speed Controllers (ESC)"},
             "stack": {"Electronics > Stacks", "Electronics > AIO (All-in-one)"}, "gps": {"Electronics > GPS"},
             "goggles": {"FPV Equipment > Goggles", "FPV Equipment > Screens"}, "radio": {"RC Link > Radio"},
             "receiver": {"RC Link > Receivers > 2G4", "RC Link > Receivers > 868/915", "TBS Crossfire > Radio Receivers"}}
    seen: dict[str, set[str]] = defaultdict(set)
    for seed in SEEDS:
        slug = seed.removeprefix(SHOP)
        cat = LISTING_CATEGORY[slug]
        assert cat is not None
        seen[cat].add(" > ".join(paths[slug][:-1] if cat in families else paths[slug]))
    assert seen == {**families, **kinds}
    assert (paths["frames-5-frame"], paths["motors-22xx"], paths["props-5-props"], paths["battery-7s"], paths["fpv-equipment-vtx-2g4"]) == (
        ("Frames", '5" Frame'), ("Motors", "22XX"), ("Props", '5" Props'), ("Battery", "7S+"), ("FPV Equipment", "VTX", "2G4"))
    assert paths["frames-frame-parts-source-one"] == ("Frames", "Frame Parts", "Source one") and paths["motors-brushed"] == ("Motors", "Brushed")


# ---------------------------------------------------------------- discovery and naming

def test_index_entries_file_the_tbs_antennas_and_leave_resold_brands_packs_and_sets_out():
    html = fixture_text(HOST, LISTING)
    cards = re.findall(r'<a href="(/products/[^"]+)"', html)
    entries = dict(TBS.index_entries(html, OMNI))
    assert len(cards) == 58 and {u.removeprefix(PRODUCTS): m["mpn"] for u, m in entries.items()} == EXPECTED_ANTENNAS
    assert all(m["category"] == "antenna" and m["listing"] == OMNI.removeprefix(SHOP) and m["title"].startswith("TBS ") for m in entries.values())
    assert entries[PRODUCTS + "prod:oblivion_dogs_rocket"]["title"] == "TBS Oblivion Dog's Rocket"  # entities decoded
    left_out = {c.strip() for c in cards} - {u.removeprefix("https://www.team-blacksheep.com") for u in entries}
    assert {"/products/prod:fusion_ant_pack", "/products/prod:fusion_vasant_pack", "/products/prod:minion_pro_r_ufl", "/products/product:7609"} <= left_out
    assert {"/products/" + h for h in SETS} <= left_out and len(left_out) == 37
    titles = {h.strip(): clean(t) for h, t in CARD.findall(html)}
    for handle, title in SETS.items():  # each set's own card states two pieces: a set of parts, never one antenna
        assert titles[handle] == title and pieces(title) == (2, "2pcs")
        assert TBS.category_of(product_type=OMNI.removeprefix(SHOP), title=title) is None


def test_discovery_through_jobs_reads_every_seed_once_and_files_the_saved_listing(tmp_path):
    """The saved listing answers its seed; every other seed answers 404 on the fake session and is reported, never guessed."""
    sess = FakeSession()
    sess.add(OMNI, 200, fixture_bytes(HOST, LISTING))
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"www.team-blacksheep.com": fixture_text(HOST, "robots.txt")})
    rep = jobs.discover("tbs", rt=rt)
    assert sess.urls() == list(SEEDS)
    assert rep["added"] == 21 and sorted(e.split(": ", 1)[0] for e in rep["errors"]) == sorted(set(SEEDS) - {OMNI})  # each unanswered seed reported once
    fr = Frontier(rt.settings.frontier_dir, "tbs")
    assert {u: r.meta["mpn"] for u, r in fr.records.items()} == {PRODUCTS + h: m for h, m in EXPECTED_ANTENNAS.items()}
    assert all(r.kind == "product" and r.parent_url == OMNI and r.meta["category"] == "antenna" and r.meta["title"] for r in fr.records.values())


def test_category_and_mpn_come_from_tbs_titles_and_listings_only():
    assert TBS.mpn_of("TBS Crossfire Nano Rx - FPV LONG RANGE DRONE RECEIVER") == "CROSSFIRE NANO RX"
    assert TBS.mpn_of("TBS CROSSFIRE NANO RX (SE) - FPV LONG RANGE DRONE RECEIVER") == "CROSSFIRE NANO RX (SE)"  # the home page's spelling of the SE card
    assert TBS.mpn_of("TBS Unify Pro32 Nano 5G8 V1.1") == "UNIFY PRO32 NANO 5G8 V1.1" and TBS.mpn_of("TBS Tango 2 Pro - FPV RC Radio Drone Controller") == "TANGO 2 PRO"
    assert TBS.mpn_of("TBS Crossfire Nano RX - FPV Long Range Drone Receiver | Team BlackSheep") == "CROSSFIRE NANO RX"  # the page's og:title
    assert TBS.mpn_of(SETS["prod:rpsma_stub_triumph_l"]) == "TRIUMPH-STUB RPSMA (LHCP 2PCS)"  # the sale tag is no part of a name
    assert TBS.mpn_of("VAS Minion Pro Antenna RHCP 5.8GHz (U.FL)") is None  # a resold brand
    assert TBS.mpn_of(None, sku="0741587426240", handle="prod:crossfire_nano_rx") is None  # the SKU is the GTIN and the handle names no part
    assert TBS.category_of(product_type="tbs-crossfire-radio-receivers", title="TBS Crossfire Nano Rx - FPV LONG RANGE DRONE RECEIVER") == "receiver"
    assert TBS.category_of(url=SHOP + "fpv-equipment-vtx-5g8", title="TBS Unify Pro32 Nano 5G8 V1.1") == "vtx"
    assert TBS.category_of(product_type="rc-link-radio", title="TBS Tango 2 Pro - FPV RC Radio Drone Controller") == "radio"
    assert TBS.category_of(product_type="fpv-equipment-antennas-5g8-omni-directional", title="TBS Fusion Antenna Pack") is None
    assert TBS.category_of(product_type="fpv-equipment-antennas-5g8-omni-directional", title="VAS Minion Pro Antenna RHCP 5.8GHz (U.FL)") is None
    assert TBS.category_of(product_type="rc-link-radio", title="TBS Tango 2 Neck Strap Mount") is None  # synthetic title: an accessory word
    for title in ("TBS Triumph Pro (U.FL) set of 4", "TBS Airscrew (MMCX) pair", "TBS Ethix Prop 2 CW + 2 CCW"):  # synthetic titles: a count of pieces
        assert TBS.category_of(product_type="props-5-props", title=title) is None, title
    assert TBS.category_of(product_type="rc-link-tx-moduldes-868915", title="TBS Crossfire Micro TX V2") is None  # TX modules are no catalogue category
    assert TBS.category_of(url=RX) is None and TBS.category_of(url=RX, title="TBS Crossfire Nano Rx") is None  # a product URL names nothing
    # the reference builds carry the contractor's unsourced Unify Pro32 Nano: the TBS page re-sources it under the same id
    contractor = json.loads((REPO_ROOT / "catalog_data" / "candidates" / "contractor_v9_unsourced.json").read_text())
    rows = contractor["components"] if isinstance(contractor, dict) else contractor
    old = next(c for c in rows if c.get("brand") == "Team BlackSheep" and c.get("mpn") == "Unify Pro32 Nano 5G8 V1.1")
    assert parse("vtx").component_id() == old["id"] == "RF-VTX-184A2457"


# ---------------------------------------------------------------- the page's own shop category

def test_each_saved_product_page_marks_its_own_shop_category_and_it_agrees_with_the_listing():
    chains = {cat: shop_category(fixture_text(HOST, page)) for cat, (page, _) in PAGES.items()}
    assert chains["receiver"] == [("rc-link", "RC Link"), ("rc-link-receivers", "Receivers"), ("rc-link-receivers-868915", "868/915")]
    assert chains["vtx"] == [("fpv-equipment", "FPV Equipment"), ("fpv-equipment-vtx", "VTX"), ("fpv-equipment-vtx-5g8", "5G8")]
    assert chains["antenna"] == list(OMNI_CHAIN) and chains["radio"] == [("rc-link", "RC Link"), ("rc-link-radio", "Radio")]
    assert all(LISTING_CATEGORY[chain[-1][0]] == cat for cat, chain in chains.items())
    for cat in PAGES:
        assert any(n.startswith(f"category {cat}: the page's own shop category is '") for n in parse(cat).notes), cat


def test_a_page_whose_own_shop_category_is_not_the_listings_is_held():
    triumph = fixture_bytes(HOST, PAGES["antenna"][0])
    rec = TBS.parse_specs(capture(PRODUCTS + "prod:triumph_pro_ufl"), triumph, "vtx", "TRIUMPH PRO (U.FL)")  # an antenna listed as a VTX
    assert is_held(rec) == ("the page files the product under 'FPV Equipment > Antennas > 5G8 > Omni Directional' (fpv-equipment-antennas-5g8-omni-directional), "
                            "an antenna; the listing gave vtx")
    parts = (("frames", "Frames"), ("frames-frame-parts", "Frame Parts"), ("frames-frame-parts-source-one", "Source one"))  # synthetic: a frame part in a frame listing
    rec = TBS.parse_specs(capture(PRODUCTS + "prod:x"), product_page("TBS Source One V5 Arm", {"Weight": "12g"}, parts), "frame", "SOURCE ONE V5 ARM")
    assert "(frames-frame-parts-source-one), which holds no catalogue part of one kind" in (is_held(rec) or "")
    rec = TBS.parse_specs(capture(PRODUCTS + "prod:x"), product_page("TBS Thing", {"Weight": "12g"}, (("a-new-category", "New"),)), "frame", "THING")  # synthetic
    assert "a shop category this adapter has not decided" in (is_held(rec) or "")
    rec = TBS.parse_specs(capture(PRODUCTS + "prod:x"), product_page("TBS Thing", {"Weight": "12g"}), "frame", "THING")  # synthetic: no sidebar
    assert is_held(rec) == "the page marks no shop category in its sidebar, so the listing's category (frame) is not checked on it"


# ---------------------------------------------------------------- parse_specs on the saved product pages

def test_the_crossfire_receiver_page_prints_no_single_band_so_the_record_is_held():
    rec = parse("receiver")
    assert (rec.category, rec.brand, rec.mpn, rec.name) == ("receiver", "Team BlackSheep", "CROSSFIRE NANO RX", "TBS Crossfire Nano Rx - FPV LONG RANGE DRONE RECEIVER")
    assert rec.fields == {"mass_g": 0.5, "protocol": "CRSF", "output_protocol": "PPM/SBUS/CRSF/PWM", "gtin": "0741587426240"}  # no band chosen from 868 and 915
    assert set(rec.unmapped) == {"Frequency Min", "Frequency Max", "Range", "Channels", "Height", "Width", "Length", "Input Voltage Min",
                                 "Input Voltage Max"}  # printed, no receiver field
    assert "band_mhz left out: the page prints no single band ('Frequency Min: 868 MHz'; 'Frequency Max: 915 MHz')" in rec.notes
    assert not any("cells_min" in n for n in rec.notes)  # 'Input Voltage Min: 3.3 V' and 'Max: 8.4 V' name no cell count (CAT-028): kept raw
    assert "required fields not read from the page: band_mhz" in rec.notes and model_required("receiver") == ["protocol", "band_mhz"]
    assert is_held(rec) == ("a receiver cannot be built without band_mhz, and the page gives no value for it "
                            "(band_mhz left out: the page prints no single band ('Frequency Min: 868 MHz'; 'Frequency Max: 915 MHz'))")


def test_the_unify_vtx_page_yields_system_connector_mass_and_a_computed_band_and_leaves_its_bounded_power_out():
    rec = parse("vtx")
    assert rec.mpn == "UNIFY PRO32 NANO 5G8 V1.1" and not is_held(rec)
    assert rec.fields == {"dims": {"l_mm": 15.0, "w_mm": 13.0, "h_mm": 2.0}, "mass_g": 1.0, "system": "analog", "antenna_connector": "u.FL",
                          "input_v_min": 5.0, "input_v_max": 13.0, "band_mhz": 5800.0, "gtin": "0741587432678"}
    assert set(REQUIRED_FIELDS[Category.VTX]) <= set(rec.fields)
    assert {"Output Power", "Min Frequency Band", "Max Frequency Band", "Video Format", "Audio", "Pit Mode", "SmartAudio", "OSD Support"} <= set(rec.unmapped)  # as printed
    # the page prints its top power setting as a bound, above 500 mW, a figure it does not print: no power_mw_max, the line kept as printed
    assert "<strong>Output Power&nbsp;</strong>: &nbsp;25 / 100 / 400 / 500+ mW</li>" in fixture_text(HOST, PAGES["vtx"][0])
    assert rec.unmapped["Output Power"] == "25 / 100 / 400 / 500+ mW" and "power_mw_max" not in rec.fields
    assert "power_mw_max left out: 'Output Power: 25 / 100 / 400 / 500+ mW' prints its highest figure as a bound ('500+ mW'), not a value" in rec.notes
    assert ("band_mhz 5800 computed, not printed: TBS names the band '5G8', its notation for 5.8 GHz, in the title, the product name and the category path; "
            "within the printed limits 'Min Frequency Band: 5658MHz'; 'Max Frequency Band: 5945MHz'") in rec.notes
    assert rec.field_derivation == {"band_mhz": Derivation.COMPUTED}
    comp, ok = gate(rec)
    assert ok and comp.provenance["band_mhz"].source_id == rec.source.id and comp.provenance["band_mhz"].derivation is Derivation.COMPUTED  # never filed as read
    assert all(p.derivation is Derivation.PARSED_HTML for k, p in comp.provenance.items() if k != "band_mhz")
    assert comp.power_mw_max is None and "power_mw_max" not in comp.provenance


def test_the_triumph_antenna_page_yields_connector_printed_band_polarisation_and_the_upper_weight():
    """The saved Triumph Pro (U.FL) page prints 'Weight: 2-3g', a range the engine's normaliser files no figure of: the adapter files
    its upper figure, 3 g, and the engine's note that left the mass out goes with the raw line (review 5, P2: six saved Triumph Pro
    records carried it beside the mass they file)."""
    rec = parse("antenna")
    assert rec.mpn == "TRIUMPH PRO (U.FL)" and not is_held(rec)
    assert rec.fields == {"mass_g": 3.0, "connector": "U.FL", "polarisation": "RHCP", "band_mhz": 5800.0, "gtin": "0741587433422"}
    assert set(REQUIRED_FIELDS[Category.ANTENNA]) <= set(rec.fields) and {"Frequency range", "Gain", "Axial Ratio", "Cable", "Height", "Dimensions"} == set(rec.unmapped)
    assert rec.unmapped["Dimensions"] == "PDF"  # a link's label, no figures: kept raw, never dropped
    assert any("band_mhz 5800 (printed: the product name 'TBS Triumph Pro (U.FL) - FPV Drone 5.8 Ghz Antennas'; within 'Frequency range: 5500-6000MHz')" in n for n in rec.notes)
    assert any(n.startswith("mass_g 3: the upper figure of the printed range 'Weight: 2-3g'") for n in rec.notes)
    assert not any("mass_g left out" in n for n in rec.notes) and "mass_g left out" not in rec.to_component_dict()["notes"]
    assert rec.field_derivation == {} and gate(rec)[1]  # every field read off the page


def test_the_tango_radio_page_yields_protocol_bands_channels_and_mass():
    rec = parse("radio")
    assert rec.mpn == "TANGO 2 PRO" and not is_held(rec)
    assert rec.fields == {"mass_g": 565.0, "protocol": "CRSF", "channels": 12, "bands_mhz": [868.0, 915.0], "gtin": "0766234649483"}
    assert set(REQUIRED_FIELDS[Category.RADIO]) <= set(rec.fields) and "Max Output Power" in rec.unmapped and {"RC System", "Frequency Bands"}.isdisjoint(rec.unmapped)
    assert any("bands_mhz 868, 915 (the bands printed: 'Frequency Bands: 868/915MHz')" in n for n in rec.notes)
    assert any("this page names the link 'TBS Crossfire'" in n for n in rec.notes)
    assert gate(rec)[1]


def test_every_field_carries_the_tbs_page_as_its_source_and_the_rows_terms():
    for category, (_page, handle) in PAGES.items():
        rec = parse(category)
        d = rec.to_component_dict()
        assert rec.source is not None and rec.source.url == PRODUCTS + handle and rec.source.publisher == "Team BlackSheep"
        assert rec.source.publisher_class == PublisherClass.MANUFACTURER and (rec.source.terms.value, rec.source.licence.value, rec.source.cost.value) == ("silent", "unknown", "free")
        assert set(d["provenance"]) == set(rec.fields), category
        for field, p in d["provenance"].items():
            derivation = "computed" if (category, field) == ("vtx", "band_mhz") else "parsed_html"
            assert p == {"source_id": rec.source.id, "derivation": derivation, "retrieved_at": "2026-11-07"}, (category, field)


def test_refresh_specs_and_promote_take_the_saved_pages_into_the_sourced_catalogue(tmp_path, capsys):
    """The four saved product pages through `jobs.refresh_specs` (fake session), then the engine's promote: the VTX, the antenna and
    the radio reach the sourced catalogue with TBS provenance; the receiver is reported held with its reason and never written, so
    promote, which builds every candidate through the model, runs through."""
    sess = FakeSession()
    for page, handle in PAGES.values():
        sess.add(PRODUCTS + handle, 200, fixture_bytes(HOST, page))
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"www.team-blacksheep.com": fixture_text(HOST, "robots.txt")})
    fr = Frontier(rt.settings.frontier_dir, "tbs")
    for cat, (page, handle) in PAGES.items():  # as discovery files a card: the listing's category, the card's title and its MPN
        title = page_title(fixture_text(HOST, page))
        fr.add(PRODUCTS + handle, "product", meta={"category": cat, "mpn": TBS.mpn_of(title), "title": title})
    fr.save()
    rep = jobs.refresh_specs("tbs", rt=rt)
    assert (rep["fetched"], rep["candidates"], rep["errors"]) == (4, 3, []) and [h["url"] for h in rep["held"]] == [RX]
    assert rep["held"][0]["why"].startswith("a receiver cannot be built without band_mhz, and the page gives no value for it (band_mhz left out: ")
    out = tmp_path / "sourced"
    assert ingest_main(["promote", "--candidates", str(Path(rep["candidates_file"]).parent), "--out", str(out)]) == 0
    assert "promoted 3, held 0" in capsys.readouterr().out
    cat = Catalogue.load_dir(out, allow_unsourced=False)
    assert sorted(cat.components) == sorted(parse(c).component_id() for c in ("vtx", "antenna", "radio")) and all(cat.is_sourced(c) for c in cat.components.values())
    assert cat.components["RF-VTX-184A2457"].provenance["band_mhz"].derivation is Derivation.COMPUTED
    assert {s.licence.value for s in cat.sources.values()} == {"unknown"} and not cat.licence_audit()  # nothing private-use or paid


def test_the_saved_video_link_pairs_and_the_crossfire_ground_link_waits_for_a_receiver_band():
    """The analog video link (Unify and Triumph Pro u.FL) pairs as the planner pairs it; the Tango 2 is sourced with the bands it prints,
    and the Crossfire receiver it would pair with is held because its page prints no single band."""
    vtx, ant = (gate(parse(c))[0] for c in ("vtx", "antenna"))
    assert ant.connector.split(" ")[0].lower() == vtx.antenna_connector.split(" ")[0].lower()  # the planner's antenna rule
    assert ant.band_mhz == vtx.band_mhz == 5800.0
    radio, ok = gate(parse("radio"))
    assert ok and radio.bands_mhz == [868.0, 915.0] and radio.protocol == "CRSF"
    assert "cannot be built without band_mhz" in (is_held(parse("receiver")) or "")


# ---------------------------------------------------------------- what the adapter refuses to read

def test_a_page_whose_title_is_not_tbs_or_names_a_set_or_an_accessory_is_held():
    page = b'<div id="product_description"><div><h1 class="category-header text-left">VAS Minion Pro Antenna RHCP 5.8GHz (U.FL)</h1></div></div><ul><li>Weight: 3g</li></ul>'  # synthetic
    rec = TBS.parse_specs(capture(PRODUCTS + "prod:minion_pro_r_ufl"), page, "antenna", "X")
    assert "not a Team BlackSheep product" in (is_held(rec) or "")
    rec = TBS.parse_specs(capture(PRODUCTS + "prod:tbs_triumph_sma"), product_page(SETS["prod:tbs_triumph_sma"], {"Weight": "3g"}, OMNI_CHAIN), "antenna", "TRIUMPH SMA (RHCP 2PCS)")  # synthetic page, saved title
    assert is_held(rec) == "'TBS Triumph SMA (RHCP 2pcs)' states 2 pieces ('2pcs'): a set of parts, never one catalogue part"
    rec = TBS.parse_specs(capture(PRODUCTS + "prod:x"), product_page("TBS Unify PRO 5G8 SMA Pigtail (MMCX)", {"Weight": "1g"}, OMNI_CHAIN), "antenna", "X")  # synthetic page, the home page's title
    assert is_held(rec) == "'TBS Unify PRO 5G8 SMA Pigtail (MMCX)' names an accessory, not a catalogue part"


def test_a_record_the_categorys_model_cannot_be_built_from_is_held():
    chain = (("frames", "Frames"), ("frames-5-frame", '5" Frame'))
    rec = TBS.parse_specs(capture(PRODUCTS + "prod:frame_x"), product_page("TBS Frame X", {"Wheelbase": "226mm", "Weight": "120g"}, chain), "frame", "FRAME X")  # synthetic
    assert rec.fields == {"wheelbase_mm": 226.0, "mass_g": 120.0} and "required fields not read from the page: arms, max_prop_in" in rec.notes
    assert is_held(rec) == "a frame cannot be built without arms, max_prop_in, and the page gives no value for them"
    stack = (("electronics", "Electronics"), ("electronics-stacks", "Stacks"))
    rec = TBS.parse_specs(capture(PRODUCTS + "prod:stack_x"), product_page("TBS Stack X", {"Weight": "20g"}, stack), "stack", "STACK X")  # synthetic
    assert model_required("stack") == ["fc", "esc"] and is_held(rec) == "a stack cannot be built without fc, esc, and the page gives no value for them"


def test_frequencies_are_read_by_their_printed_units_and_a_band_is_read_or_computed_never_chosen():
    """Synthetic values and pairs for the readers' branches."""
    assert printed_frequencies("868/915MHz") == ([868.0, 915.0], []) and printed_frequencies("868, 915 MHz") == ([868.0, 915.0], [])
    assert printed_frequencies("5500-6000MHz") == ([], [(5500.0, 6000.0)]) and printed_frequencies("FPV Drone 5.8 Ghz Antennas") == ([5800.0], [])
    assert printed_frequencies("TBS Unify Pro32 Nano 5G8 V1.1") == ([], []) and printed_frequencies("5,8 GHz") == ([], [])  # no unit after a figure, a decimal comma
    assert stray_figures("1,200MHz") and stray_figures("2.4GHz (CH1-CH8)") and not stray_figures("Frequency 2.4GHz") and not stray_figures("5658MHz")
    fields, read, _, computed = link_fields({"Output Power": "1W", "Video System": "Analog", "Frequency range": "5.8GHz"}, "vtx", {"the title": "TBS Some VTX"})
    assert fields == {"system": "analog", "power_mw_max": 1000.0, "band_mhz": 5800.0} and read == ["Video System", "Output Power", "Frequency range"] and not computed
    assert link_fields({"Output Power": "25/200/800mW"}, "vtx")[0] == {"power_mw_max": 800.0}
    assert link_fields({"Output Power": "25mW / 1.2W"}, "vtx")[0] == {"power_mw_max": 1200.0}  # each figure in its own unit
    assert link_fields({"Output Power": "25 / 200 / 800"}, "vtx")[0] == {}  # no unit printed: no power
    fields, _, notes, _ = link_fields({"Video System": "Digital", "Frequency range": "5600-6000"}, "vtx", {"the title": "TBS Dual 1G3 5G8 VTX"})
    assert fields == {} and any("gives no system" in n for n in notes)  # 'Digital' is no schema value
    assert "'Frequency range: 5600-6000' prints figures with no frequency unit after them: not read" in notes and "band_mhz left out: the page prints no single band" in notes
    # a 2.4 GHz receiver that prints its range's limits: no band from the limits; TBS's band name inside them gives 2400, computed
    tracer = {"Signal format": "Tracer", "Frequency Min": "2400 MHz", "Frequency Max": "2480 MHz"}
    fields, read, notes, computed = link_fields(tracer, "receiver")
    assert fields == {"protocol": "Tracer"} and "band_mhz left out: the page prints no single band ('Frequency Min: 2400 MHz'; 'Frequency Max: 2480 MHz')" in notes
    fields, read, notes, computed = link_fields(tracer, "receiver", {"the title": "TBS Tracer Nano RX", "the category path": "RC Link/Receivers/2G4"})
    assert fields == {"protocol": "Tracer", "band_mhz": 2400.0} and computed == {"band_mhz"} and read == ["Signal format"]  # the limits stay unmapped
    assert ("band_mhz 2400 computed, not printed: TBS names the band '2G4', its notation for 2.4 GHz, in the category path; "
            "within the printed limits 'Frequency Min: 2400 MHz'; 'Frequency Max: 2480 MHz'") in notes
    # a named or printed band outside the printed limits, several bands, limits only: no band
    notes = link_fields({"Frequency range": "2400-2480MHz"}, "antenna", {"the title": "TBS Thing 5G8"})[2]
    assert "band_mhz left out: TBS names the band '5G8' (5800 MHz), outside the printed limits 'Frequency range: 2400-2480MHz'" in notes
    notes = link_fields({"Frequency": "5.8GHz", "Frequency range": "2400-2480MHz"}, "antenna")[2]
    assert "band_mhz left out: the band printed, 5800 MHz, lies outside the printed limits 'Frequency range: 2400-2480MHz'" in notes
    fields, _, notes, _ = link_fields({"Frequency Bands": "868/915MHz"}, "receiver")
    assert fields == {} and "band_mhz left out: the page prints 2 bands, 868, 915 MHz ('Frequency Bands: 868/915MHz'), and a receiver record holds one" in notes
    fields, _, notes, _ = link_fields({"Frequency range": "2400-2480MHz"}, "radio")
    assert fields == {} and "bands_mhz left out: the page prints limits, no band ('Frequency range: 2400-2480MHz')" in notes


def test_a_figure_printed_as_a_bound_is_no_value():
    """Synthetic values: a link field whose figure is printed with a bound ('500+ mW', 'up to 1W', 'over 500mW', '16 or more') is left
    out with a note quoting the line; the output power is the highest figure, read only when that figure is printed plain; a power
    figure written with a comma is not read."""
    assert link_fields({"Output Power": "PIT (<0.1mW) / 25 / 200 / 800 mW"}, "vtx")[0] == {"power_mw_max": 800.0}  # a bound below a plain top
    for raw, bound in (("25 / 100 / 400 / 500+ mW", "500+ mW"), ("25/200/500mW+", "500mW+"), ("25/200/800mW (up to 1W)", "up to 1W"),
                       ("max. 800mW", "max. 800mW"), ("25/200/800 mW (max)", "800 mW (max)"), ("over 500mW", "over 500mW"), ("> 500 mW", "> 500 mW"),
                       ("500 mW or more", "500 mW or more"), ("at least 500mW", "at least 500mW"), ("≤1W", "≤1W")):
        fields, read, notes, _ = link_fields({"Output Power": raw}, "vtx")
        assert (fields, read) == ({}, []), raw
        assert f"power_mw_max left out: 'Output Power: {raw}' prints its highest figure as a bound ('{bound}'), not a value" in notes, raw
    fields, _, notes, _ = link_fields({"Output Power": "25/200/1,200mW"}, "vtx")
    assert fields == {} and "power_mw_max left out: 'Output Power: 25/200/1,200mW' prints '1,200', a figure with a comma, which may separate thousands or decimals" in notes
    assert link_fields({"Output Power": "25, 200, 800mW"}, "vtx")[0] == {"power_mw_max": 800.0}  # a comma before a space joins a list
    assert link_fields({"Min Input Voltage": "5 V", "Max Input Voltage": "13V"}, "vtx")[0] == {"input_v_min": 5.0, "input_v_max": 13.0}  # the Unify's values
    fields, _, notes, _ = link_fields({"Min Input Voltage": "5V+", "Max Input Voltage": "up to 13V"}, "vtx")
    assert fields == {} and "input_v_min left out: 'Min Input Voltage: 5V+' prints its figure as a bound ('5V+'), not a value" in notes
    assert "input_v_max left out: 'Max Input Voltage: up to 13V' prints its figure as a bound ('up to 13V'), not a value" in notes
    fields, _, notes, _ = link_fields({"Max Channels": "16 or more"}, "radio")
    assert fields == {} and "channels left out: 'Max Channels: 16 or more' prints its figure as a bound ('16 or more'), not a value" in notes
    assert link_fields({"Max Channels": "12"}, "radio")[0] == {"channels": 12}  # the Tango 2's value


def test_a_frequency_printed_as_a_bound_is_not_read_and_no_band_is_filed_beside_an_unread_frequency():
    """Synthetic pairs and names: a frequency printed with a bound is not read; while the page prints a frequency the adapter does not
    read, no band is filed, printed or computed, since that frequency could contradict it; a '+' between two figures joins them."""
    fields, _, notes, computed = link_fields({}, "antenna", {"the title": "TBS Thing 5G8"})
    assert fields == {"band_mhz": 5800.0} and computed == {"band_mhz"}  # TBS's band name, with nothing printed against it
    fields, _, notes, _ = link_fields({"Frequency range": "up to 6GHz"}, "antenna", {"the title": "TBS Thing 5G8"})
    assert fields == {} and "'Frequency range: up to 6GHz' prints a frequency as a bound ('up to 6GHz'): not read" in notes
    assert ("band_mhz left out: TBS names the band '5G8' (5800 MHz), and the page prints a frequency this adapter does not read "
            "('Frequency range: up to 6GHz') to hold it against") in notes
    fields, _, notes, _ = link_fields({"Frequency": "2.4GHz (CH1-CH8)"}, "vtx", {"the product name": "TBS Thing 5.8GHz"})
    assert fields == {} and ("band_mhz left out: the page prints 5800 MHz (the product name 'TBS Thing 5.8GHz') and a frequency this adapter does not read "
                             "('Frequency: 2.4GHz (CH1-CH8)')") in notes
    names = {"the title": "TBS Thing 5G8", "the product name": "TBS Thing 5G8 - 5.8GHz and above"}
    fields, _, notes, _ = link_fields({"Frequency range": "5500-6000MHz"}, "antenna", names)
    assert fields == {} and "the product name 'TBS Thing 5G8 - 5.8GHz and above' prints a frequency as a bound ('5.8GHz and above'): not read" in notes
    assert ("band_mhz left out: TBS names the band '5G8' (5800 MHz), and the page prints a frequency this adapter does not read "
            "(the product name 'TBS Thing 5G8 - 5.8GHz and above') to hold it against") in notes
    fields, _, notes, _ = link_fields({"Frequency Bands": "868/915MHz", "Frequency": "2.4GHz (CH1-CH8)"}, "radio")
    assert fields == {} and ("bands_mhz left out: the page prints 868, 915 MHz ('Frequency Bands: 868/915MHz') and a frequency this adapter does not read "
                             "('Frequency: 2.4GHz (CH1-CH8)')") in notes
    assert link_fields({"Frequency Bands": "2.4GHz + 5.8GHz"}, "radio")[0] == {"bands_mhz": [2400.0, 5800.0]}


def test_a_weight_printed_as_a_bound_is_left_out():
    """Synthetic pages: the engine's normaliser files a weight's figure and drops its bound ('3g+' -> 3); the record leaves the mass out."""
    for raw, bound in (("3g+", "3g+"), ("<1g", "<1g"), ("up to 10 g", "up to 10 g"), ("3 g max", "3 g max")):
        page = product_page("TBS Thing", {"Weight": raw, "Connector": "u.FL"}, OMNI_CHAIN)
        rec = TBS.parse_specs(capture(PRODUCTS + "prod:x"), page, "antenna", "THING")
        assert "mass_g" not in rec.fields and rec.fields["connector"] == "U.FL", raw
        assert f"mass_g left out: 'Weight: {raw}' prints a figure as a bound ('{bound}'), not a value" in rec.notes, raw
        assert "required fields not read from the page: mass_g" in rec.notes, raw
    rec = TBS.parse_specs(capture(PRODUCTS + "prod:x"), product_page("TBS Thing", {"Weight": "3g", "Connector": "u.FL"}, OMNI_CHAIN), "antenna", "THING")
    assert rec.fields["mass_g"] == 3.0 and not any(n.startswith("mass_g left out") for n in rec.notes)  # a plain weight stands


def test_a_weight_range_is_filed_at_its_upper_figure_in_grams_only():
    def weighed(raw: str) -> tuple[dict, list[str]]:
        """Synthetic: the engine's reading of a weight (no figure of a range, the line kept raw), then the adapter's range rule."""
        fields, unmapped = normalise_record({"Weight": raw}, "antenna")
        rec = CandidateRecord(category="antenna", brand="Team BlackSheep", mpn="X", name="X", fields=dict(fields), unmapped=dict(unmapped),
                              source=make_source(PRODUCTS + "prod:x", "Team BlackSheep", PublisherClass.MANUFACTURER))
        return rec.fields, mass_from_range(rec, {"Weight": raw}, "antenna")
    upper = ("mass_g 130: the upper figure of the printed range 'Weight: 120-130g' (the engine's normaliser files no figure of a range; "
             "the light end would understate the aircraft's mass)")
    assert weighed("120-130g") == ({"mass_g": 130.0}, [upper])
    assert weighed("3.5g - 4g")[0] == {"mass_g": 4.0} and weighed("2 to 3 grams")[0] == {"mass_g": 3.0}
    assert weighed("1-2 oz") == ({}, ["mass_g left out: 'Weight: 1-2 oz' prints a range that is not in grams"])
    assert weighed("2-3") == ({}, ["mass_g left out: 'Weight: 2-3' prints a range that is not in grams"])
    assert weighed("565g") == ({"mass_g": 565.0}, [])  # one weight, no range
    # a range of grams later in the value: the normaliser files no one weight, and the value's first figure opens no range to widen
    assert weighed("120g (incl. 2-3g cable)") == ({}, [])
