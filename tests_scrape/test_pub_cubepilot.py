"""CubePilot (docs.cubepilot.org): the register rows of the three hosts, the robots verdicts, discovery on the saved sitemap, the
naming rules on every URL it lists, and parse_specs / parse_many on the saved pages. Nine files were read on 2026-11-07 (README
lines): robots.txt of cubepilot.com (the company site's app shell), the app's main bundle, the docs host's robots.txt, sitemap index
and page sitemap, and the docs pages of The Cube's specifications, the licences, the Herelink overview and the Here 4 manual. No
test opens the network (the conftest blocks sockets) and nothing here fetches."""
from __future__ import annotations

import re
from datetime import UTC, date, datetime
from itertools import product

from rotorforge_engine.catalog.access import load_register
from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.catalog.ingest.firmware_targets import board_page_facts
from rotorforge_engine.optimise.avionics import _radio_fits
from rotorforge_engine.schema.components import REQUIRED_FIELDS, AirUnit, Category, parse_component
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Derivation, Licence, PublisherClass, RobotsState, Terms
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.base import SourceAdapter
from rotorforge_scrape.adapters.manufacturers.cubepilot import (
    CUBEPILOT,
    SITEMAP,
    bands_mhz,
    cell_versions,
    constellations_of,
    figure_ambiguity,
    gitbook_grids,
    leaf_name,
    link_clause,
    protocol_note,
    select_cell,
    spec_grids,
    versions_clause,
    watts,
)
from rotorforge_scrape.browser import EMPTY_SHELL, detect_block
from rotorforge_scrape.discovery import parse_sitemap
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 8, 23, 0, tzinfo=UTC)
DOCS = "https://docs.cubepilot.org"
SITEMAP_PAGES = f"{DOCS}/sitemap-pages.xml"
HERE4 = f"{DOCS}/here-4/here-4-manual"
HERELINK = f"{DOCS}/herelink/herelink-overview"
FAMILY = f"{DOCS}/autopilot/the-cube/introduction/specifications"
CUBE_RED = f"{DOCS}/autopilot/cube-red/specifications"
FX = "docs.cubepilot.org"

# the product pages of the saved sitemap (213 URLs), with the category and MPN discovery files for each, named by hand
PRODUCTS: dict[str, dict] = {
    HERELINK: {"category": "radio", "mpn": "HERELINK"},
    f"{DOCS}/here-3-3+/here-3-manual": {"category": "gps", "mpn": "HERE-3"},
    f"{DOCS}/here+/here+v2-user-manual": {"category": "gps", "mpn": "HERE+V2"},
    HERE4: {"category": "gps", "mpn": "HERE-4"},
    f"{DOCS}/here-4/here-4-blue": {"category": "gps", "mpn": "HERE-4-BLUE"},
    f"{DOCS}/herepro/herepro-manual": {"category": "gps", "mpn": "HEREPRO"},
    CUBE_RED: {"category": "flight_controller", "mpn": None},  # the last segment names nothing; the folder does, read when the page is fetched
}
# pages of the sitemap that are no product page, each for its reason
NOT_PRODUCTS = (
    FAMILY,  # The Cube family's page ('applies to all The Cubes')
    f"{DOCS}/autopilot/cube-red", f"{DOCS}/autopilot/cube-red/operating-conditions-and-performance",  # the Cube Red's other pages
    f"{DOCS}/here-4/here-4-base",  # an RTK base station on the ground
    f"{DOCS}/here-4/recovering-the-firmware", f"{DOCS}/here-2/updating-here-2-firmware",  # firmware pages
    f"{DOCS}/herelink/herelink-user-guides", f"{DOCS}/herelink/herelink-faq", f"{DOCS}/herelink/herelink-accessories",  # Herelink guides
    f"{DOCS}/cubepilot-ecosystem/cubepilot-partners/union-robotics/herelink-blue/herelink-blue-user-guide/air-unit/air-unit-specifications",  # a partner's product
    f"{DOCS}/flow-senor/here-flow", f"{DOCS}/cubenode/specifications",  # no category the adapter files (not read)
    f"{DOCS}/licences", DOCS,
)
ROUTES = ["home", "about", "news", "accessory", "carrier-board", "cube", "cube-red", "here", "herelink", "herepro", "reseller", "ecosystem", "irukandji",
          "cubevision", "product"]
LICENCE_SCOPE = "Each component in the cube has a separate license."
FMU_CLAUSE = "FMUv3 board CC-BY-SA 3.0 (Schematic ONLY, PCB is Copyright Philip Rowse, and must not be copied as is)"
IMU_CLAUSE = "IMUv3 board is copyright CubePilot CC-BY-NC 3.0 (NO COMMERCIAL USE WITHOUT CONSULTING Mr Philip Rowse)"
LINK_CLAUSE = "Herelink is an integrated remote controller, ground station and wireless digital transmission system"
VERSIONS_CLAUSE = "Herelink 1.1 is based on the original platform and functions of Herelink 1.0"
PAIRING_CLAUSE = "Herelink allows RC control, HD video and telemetry data to be transmitted upto 20km between the ground station and air unit"
WEIGHT_CELL = "(herlink1.0) 516g（Including 2 antennas) | Here Link 1.1: 536g"


def protocol_line(version: str, named: bool = True) -> str:
    """The protocol note a Herelink part of `version` carries, written out by hand from the saved page's two sentences."""
    quoted = f", as the page names the versions apart ('{VERSIONS_CLAUSE}')" if named else ""
    return (f"protocol 'Herelink {version}': the link's own name from the page's opening sentence '{LINK_CLAUSE}', with the part's version{quoted}; "
            "a radio and a receiver pair by protocol, so this part pairs only with the other part of its own version: no pairing across versions is assumed")


def capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 7), content_type="text/html; charset=utf-8", sha256="0" * 64, path="/tmp/cubepilot.html")


def visible(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.split("-->", 1)[1]))


def sitemap_urls() -> list[str]:
    pages, children = parse_sitemap(fixture_bytes(FX, "sitemap-pages.xml"))
    assert children == []
    return pages


# ---------------------------------------------------------------- the register rows and what they quote

def test_register_rows_record_silent_terms_for_the_three_hosts():
    reg = Register()
    docs = reg.rule_for_host("docs.cubepilot.org")
    assert docs is not None and docs.host == "docs.cubepilot.org" and docs.publisher == "CubePilot" and docs.publisher_class == "manufacturer"
    assert (docs.terms, docs.robots, docs.access, docs.cost, docs.licence, docs.read_on, docs.override) == (
        Terms.SILENT, RobotsState.ALLOWED, AccessRoute.HTTP, CostClass.FREE, Licence.UNKNOWN, "2026-11-07", None)
    for quoted in (LICENCE_SCOPE, FMU_CLAUSE, IMU_CLAUSE, "Content-Signal: ai-train=yes, search=yes, ai-input=yes", "'Allow: /'", "lists 213 pages",
                   "No grant for the documentation text is published: licence unknown"):
        assert quoted in docs.note, quoted
    assert reg.check(HERE4) is docs and reg.check(SITEMAP) is docs  # silent terms: the docs host is permitted
    site, com = reg.rule_for_host("www.cubepilot.org"), reg.rule_for_host("cubepilot.com")
    assert site is not None and com is not None and site.host == "cubepilot.org" and com.host == "cubepilot.com"
    for row in (site, com):
        assert (row.terms, row.robots, row.access, row.cost, row.licence, row.read_on, row.override, row.publisher) == (
            Terms.SILENT, RobotsState.NONE, AccessRoute.BROWSER, CostClass.FREE, Licence.UNKNOWN, "2026-11-07", None, "CubePilot")
    assert all(f" {r}," in site.note or f" {r})" in site.note or f"({r}," in site.note for r in ROUTES), "the row lists every route of the app"
    assert EMPTY_SHELL in site.note and "erp.cubepilot.org" in site.note and "no terms, privacy, legal or copyright route or string" in site.note
    assert com.note.startswith("Redirects to cubepilot.org") and "https://cubepilot.org/robots.txt" in com.note
    engine = load_register(REPO_ROOT / "catalog_data" / "access_register.json")  # the engine reads the same rows
    assert engine["docs.cubepilot.org"].terms == Terms.SILENT and engine["cubepilot.org"].access == AccessRoute.BROWSER and engine["cubepilot.com"].robots == RobotsState.NONE


def test_the_saved_pages_carry_what_the_rows_quote():
    licences = fixture_text(FX, "licences_excerpt.html")
    assert "<title>Licenses | CubePilot</title>" in licences
    for quoted in (LICENCE_SCOPE, FMU_CLAUSE, IMU_CLAUSE, "The Cube Autopilot Hardware"):
        assert quoted in licences, quoted
    urls = sitemap_urls()
    assert len(urls) == 213 and f"{DOCS}/licences" in urls
    legal = [u for u in urls if re.search(r"\b(?:terms|privacy|legal|cookies?|polic(?:y|ies)|disclaimer|liability|licen[cs]es?)\b", u.rsplit("/", 1)[-1].replace("-", " "))]
    meadowhawk = f"{DOCS}/cubepilot-ecosystem/cubepilot-partners/union-robotics/meadowhawk-2/meadowhawk-2-user-guide/table-of-contents/"
    # no terms page: the licences page (read) and two sections of a partner's aircraft manual are the only legal titles, as the row says
    assert legal == [f"{DOCS}/licences", meadowhawk + "disclaimer-and-warning", meadowhawk + "limitation-of-liability"]
    assert "Meadowhawk 2 user guide: disclaimer-and-warning, limitation-of-liability; not read" in Register().rule_for_host("docs.cubepilot.org").note
    assert parse_sitemap(fixture_bytes(FX, "sitemap.xml")) == ([], [SITEMAP_PAGES])  # the seed is an index of one child


def test_robots_fixtures_match_the_register_claims():
    text = fixture_text(FX, "robots.txt")
    rc = RobotsCache(None)
    rc.load_text("docs.cubepilot.org", text)
    for url in (SITEMAP, SITEMAP_PAGES, HERE4, HERELINK, FAMILY, CUBE_RED, f"{DOCS}/licences", f"{DOCS}/here-3-3+/here-3-manual"):
        assert rc.allowed(url), url
    assert rc.verdict(HERE4) == RobotsState.ALLOWED and rc.crawl_delay("docs.cubepilot.org") is None and rc.sitemaps("docs.cubepilot.org") == [SITEMAP]
    assert Robots.parse(text).group_for("Rotorforge").agents == ["*"] and "Content-Signal: ai-train=yes, search=yes, ai-input=yes" in text
    shell = fixture_text("cubepilot.org", "robots-txt_response.html")
    parsed = Robots.parse(shell)
    assert parsed.groups == [] and parsed.sitemaps == []  # the app's HTML shell answers /robots.txt: no directive, no robots.txt published
    assert "<app-root></app-root>" in shell and 'src="main-es2017.4e64b813a3f3b6fb7f27.js"' in shell
    assert detect_block(200, None, shell) == EMPTY_SHELL  # a JavaScript-only page: the row's route is the browser


def test_the_app_bundle_names_every_route_and_no_terms_page():
    js = fixture_text("cubepilot.org", "main-es2017_excerpt.js")
    router = next(line for line in js.splitlines() if line.startswith("const a=[{path:"))
    assert re.findall(r'\{path:"([a-z-]*)"', router) == ROUTES + ["", "home", "autopilot-on-module", ""]  # the site's routes, then the AOM variant's
    assert not re.search(r"terms|privacy|legal|policy|condition|copyright", js, re.I)
    assert 'APIBasePath:"https://erp.cubepilot.org/"' in js and 'window.open("https://docs.cubepilot.org/user-guides","_blank")' in js


# ---------------------------------------------------------------- the adapter, discovery and naming

def test_adapter_is_registered_built_and_permitted():
    assert REGISTRY["cubepilot"] is CUBEPILOT and CUBEPILOT in adapters(status="built")
    assert CUBEPILOT.hosts == ("docs.cubepilot.org",) and CUBEPILOT.seeds == (SITEMAP,) and CUBEPILOT.kind == "manufacturer" and CUBEPILOT.platform == "docs"
    assert CUBEPILOT.route == AccessRoute.HTTP and CUBEPILOT.licence == Licence.UNKNOWN and CUBEPILOT.brand == "CubePilot"
    assert CUBEPILOT.publisher_class == PublisherClass.MANUFACTURER and CUBEPILOT.file_hosts == ()
    assert {a.name for a in adapters_for_host("docs.cubepilot.org")} == {"cubepilot"} and adapters_for_host("www.cubepilot.org") == []
    reg = Register()
    for host in CUBEPILOT.hosts + CUBEPILOT.file_hosts:  # the registry consistency rule: a row for every host, and a built adapter with seeds is permitted
        assert reg.rule_for_host(host) is not None
        reg.check(f"https://{host}/")
    assert adapter_for_url(HERE4) is CUBEPILOT and CUBEPILOT.describe()["seeds"] == [SITEMAP]


def test_discovery_files_the_product_pages_of_the_saved_sitemap(tmp_path):
    sess = FakeSession()
    sess.add(SITEMAP, 200, fixture_bytes(FX, "sitemap.xml"), "application/xml")
    sess.add(SITEMAP_PAGES, 200, fixture_bytes(FX, "sitemap-pages.xml"), "application/xml")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"docs.cubepilot.org": fixture_text(FX, "robots.txt")})
    rep = jobs.discover("cubepilot", rt=rt)
    assert rep["errors"] == [] and rep["added"] == len(PRODUCTS) and sess.urls() == [SITEMAP, SITEMAP_PAGES]  # robots' Sitemap line is the seed: read once
    fr = Frontier(rt.settings.frontier_dir, "cubepilot")
    assert {u: r.meta for u, r in fr.records.items()} == PRODUCTS and all(r.kind == "product" for r in fr.records.values())


def test_category_and_mpn_on_every_url_of_the_saved_sitemap():
    urls = sitemap_urls()
    assert set(PRODUCTS) <= set(urls) and set(NOT_PRODUCTS) <= set(urls)
    for u in urls:
        assert CUBEPILOT.is_product_url(u) == (u in PRODUCTS), u
        assert CUBEPILOT.category_of(u) == (PRODUCTS[u]["category"] if u in PRODUCTS else None), u
    # a full URL names every product page, the Cube Red by its folder; the last segment alone, as discovery hands it, names the Here pages only
    assert {u: CUBEPILOT.mpn_of(None, None, u) for u in PRODUCTS} == {u: m["mpn"] or "CUBE-RED" for u, m in PRODUCTS.items()}
    assert [CUBEPILOT.mpn_of(None, None, u) for u in NOT_PRODUCTS] == [None] * len(NOT_PRODUCTS)
    assert CUBEPILOT.mpn_of(None, None, "specifications") is None and CUBEPILOT.mpn_of("Here 4 Manual | CubePilot") is None  # titles are not read
    assert leaf_name("here+v2-user-manual") == "HERE+V2" and leaf_name("herelink-overview") == "HERELINK" and leaf_name("here-4-manual?x=1") == "HERE-4"
    # the autopilot section documents The Cube as one family, the Cube Red, the first flight and the FAQ: no Cube Orange+ or Cube Blue H7 page
    assert {u.split("/")[4] for u in urls if u.startswith(f"{DOCS}/autopilot/")} == {"the-cube", "cube-red", "conducting-the-first-flight", "the-cube-faq"}


def test_name_from_page_reads_the_url_when_the_title_names_no_part():
    here4 = CUBEPILOT.name_from_page(fixture_text(FX, "here-4-manual_excerpt.html"), HERE4)
    assert here4 == {"title": "Here 4 Manual | CubePilot", "category": "gps", "mpn": "HERE-4", "named_by": {"category": "URL", "mpn": "URL"}, "held": None}
    family_html = fixture_text(FX, "the-cube-specifications_excerpt.html")
    assert CUBEPILOT.name_from_page(family_html, FAMILY) == {"title": "Specifications | CubePilot", "category": None, "mpn": None, "named_by": {}, "held": None}
    # the saved page's title names no part ('Specifications | CubePilot'): at a Cube's own specifications URL the folder names it, which the base
    # reading (the titles, then the last path segment 'specifications') cannot do
    assert CUBEPILOT.name_from_page(family_html, CUBE_RED) == {"title": "Specifications | CubePilot", "category": "flight_controller", "mpn": "CUBE-RED",
                                                               "named_by": {"category": "URL", "mpn": "URL"}, "held": None}
    assert SourceAdapter.name_from_page(CUBEPILOT, family_html, CUBE_RED)["mpn"] is None


# ---------------------------------------------------------------- parse_specs and parse_many on the saved pages

def test_the_engine_parser_reads_no_gitbook_table_and_the_adapter_reads_their_cells():
    from rotorforge_engine.catalog.ingest.html_tables import spec_pairs

    html = fixture_text(FX, "here-4-manual_excerpt.html")
    assert "Weight" not in spec_pairs(html)  # GitBook's ARIA grids are no <table>: the engine's key/value parser misses them
    grids = gitbook_grids(html)
    assert [(g.heading, g.header) for g in grids] == [("Specifications", ["Features", ""]), ("Pinout with Case", ["Parameter", "Description"]), ("Power", ["PIN", "Name"])]
    assert [g.heading for g in spec_grids(html)] == ["Specifications", "Pinout with Case"]  # the pin table is left out
    assert ("Weight", "60g (with cable)") in grids[1].pairs() and ("GNSS systems", "GPS, GLONASS, Galileo and BeiDou + SBAS and QZSS") in grids[0].pairs()


def test_here_4_page_gives_mass_and_constellations():
    rec = CUBEPILOT.parse_specs(capture(HERE4), fixture_bytes(FX, "here-4-manual_excerpt.html"), "gps", "HERE-4")
    assert rec.fields == {"mass_g": 60.0, "constellations": ["GPS", "GLONASS", "Galileo", "BeiDou", "SBAS", "QZSS"]}
    assert rec.derivation == Derivation.PARSED_HTML and rec.field_derivation == {"constellations": Derivation.PARSED_HTML} and is_held(rec) is None
    assert (rec.brand, rec.mpn, rec.category, rec.source.url, rec.source.publisher) == ("CubePilot", "HERE-4", "gps", HERE4, "CubePilot")
    # printed, but no gps field takes it, or the schema's form differs (two dimensions, not three); absent: power (not printed), a compass (no row states one)
    assert {k: rec.unmapped[k] for k in ("Processor", "IMU sensor", "Communication Protocol", "Size")} == {
        "Processor": "STM32H757", "IMU sensor": "ICM42688+RM3100", "Communication Protocol": "DroneCAN 8Mbit/s", "Size": "16 x 68 mm"}
    assert not {"has_compass", "interface", "power_w", "dims", "mcu", "imus"} & set(rec.fields)
    assert "constellations ['GPS', 'GLONASS', 'Galileo', 'BeiDou', 'SBAS', 'QZSS'] from 'GNSS systems: GPS, GLONASS, Galileo and BeiDou + SBAS and QZSS'" in rec.notes
    comp = parse_component(rec.to_component_dict())
    assert comp.category == Category.GPS and REQUIRED_FIELDS[Category.GPS] == ["mass_g"] and comp.is_sourced({rec.source.id: PublisherClass.MANUFACTURER})
    assert comp.provenance["mass_g"].derivation == Derivation.PARSED_HTML and comp.provenance["constellations"].source_id == rec.source.id


def test_herelink_page_gives_the_controller_and_the_air_unit_of_each_version():
    recs = CUBEPILOT.parse_many(capture(HERELINK), fixture_bytes(FX, "herelink-overview_excerpt.html"), "radio", "HERELINK")
    controller = {"dims": {"l_mm": 217.0, "w_mm": 106.5, "h_mm": 31.0}, "bands_mhz": [2400.0], "power_w": 4.0, "screen_in": 5.46}
    air_unit = {"dims": {"l_mm": 78.5, "w_mm": 30.0, "h_mm": 15.0}, "band_mhz": 2400.0, "output_protocol": "SBUS", "power_w": 4.0, "video_in": ["HDMI"]}
    link = {v: {"protocol": f"Herelink {v}", "closed_link": f"CubePilot Herelink {v}"} for v in ("1.0", "1.1")}  # ENG-142: one closed link per version
    assert {r.mpn: (r.category, r.name, r.fields) for r in recs} == {
        "HERELINK-1.0-CONTROLLER": ("radio", "Herelink 1.0 Controller", {"mass_g": 516.0, **link["1.0"], **controller}),
        "HERELINK-1.1-CONTROLLER": ("radio", "Herelink 1.1 Controller", {"mass_g": 536.0, **link["1.1"], **controller}),
        "HERELINK-1.0-AIRUNIT": ("receiver", "Herelink 1.0 Airunit", {"mass_g": 95.0, **link["1.0"], **air_unit}),
        "HERELINK-1.1-AIRUNIT": ("receiver", "Herelink 1.1 Airunit", {"mass_g": 98.0, **link["1.1"], **air_unit}),
    }
    assert [is_held(r) for r in recs] == [None] * 4 and len({r.source.id for r in recs}) == 1 and all(r.brand == "CubePilot" for r in recs)
    by = {r.mpn: r for r in recs}
    # a cell that names a version or a part keeps its own segment only; a header row holds the table's first pair
    assert [by[m].unmapped["Screen brightness"] for m in ("HERELINK-1.0-CONTROLLER", "HERELINK-1.1-CONTROLLER")] == ["600nit", "1000nit"]
    assert by["HERELINK-1.1-CONTROLLER"].unmapped["Menory"] == "LPDDR3 2GB" and by["HERELINK-1.1-AIRUNIT"].unmapped["Menory"] == "LPDDR3 1GB"
    assert by["HERELINK-1.0-CONTROLLER"].unmapped["Case Material"] == "Plastic" and by["HERELINK-1.0-AIRUNIT"].unmapped["Case Material"] == "Aluminum Alloy"
    assert "ETH Interface（only supported by Airunit 1.1）" in by["HERELINK-1.1-AIRUNIT"].unmapped and "ETH Interface（only supported by Airunit 1.1）" not in by["HERELINK-1.0-AIRUNIT"].unmapped
    for r in recs:  # every reading the normaliser does not make is parsed_html with its printed row in the notes
        assert all(r.field_derivation[f] == Derivation.PARSED_HTML for f in r.field_derivation) and set(r.field_derivation) == set(r.fields) - {"mass_g", "dims"}
        assert protocol_line(r.mpn.split("-")[1]) in r.notes
        assert (f"closed_link 'CubePilot Herelink {r.mpn.split('-')[1]}': the page pairs the parts of one Herelink ('{PAIRING_CLAUSE}'), a closed link "
                "of their own; a part of it pairs only with the other part of its own version") in r.notes
    assert "bands_mhz [2400.0] from 'Frequency Band: 2.4GHz ISM'" in by["HERELINK-1.0-CONTROLLER"].notes
    for v in ("1.0", "1.1"):  # ENG-142: the controller's own screen, the display the link's HD video reaches; its brightness row stays unmapped
        ctl = by[f"HERELINK-{v}-CONTROLLER"]
        assert "screen_in 5.46 from 'Screen: 5.46 inch，1080P，16 million colors, capacitive touch screen'" in ctl.notes and "Screen" not in ctl.unmapped
    assert "output_protocol 'SBUS' from 'S.bus Interface: Dual RCout ，S.bus1 and S.bus2'" in by["HERELINK-1.1-AIRUNIT"].notes
    assert "power_w 4.0 from 'Power Consumption: The average power consumption does not exceed 4W'" in by["HERELINK-1.0-AIRUNIT"].notes
    # ENG-142: the air unit's camera inputs are its video_in (the HDMI interface the two Micro HDMI rows name); only the telemetry has no field
    for v in ("1.0", "1.1"):
        air = by[f"HERELINK-{v}-AIRUNIT"]
        assert ("video_in ['HDMI'] from 'Micro HDMI 1': 'Camera video signal input (Recommend)' and 'Micro HDMI 2': 'Camera video signal input': the HDMI "
                "interface, on the connectors the labels name") in air.notes
        assert not {"Micro HDMI 1", "Micro HDMI 2"} & set(air.unmapped) and "UART Interface" in air.unmapped
        assert "the air unit also carries telemetry (its 'UART Interface' row), which the receiver schema has no field for" in air.notes
    assert not any("HD video" in n and "no field" in n for r in recs for n in r.notes)
    assert by["HERELINK-1.1-AIRUNIT"].unmapped["ETH Interface（only supported by Airunit 1.1）"] == "Network protocol device access"  # no camera input
    publisher = {recs[0].source.id: PublisherClass.MANUFACTURER}
    comps = {r.mpn: parse_component(r.to_component_dict()) for r in recs}
    assert all(c.is_sourced(publisher) for c in comps.values()) and REQUIRED_FIELDS[Category.RADIO] == ["protocol"]
    assert all(isinstance(comps[f"HERELINK-{v}-AIRUNIT"], AirUnit) for v in ("1.0", "1.1"))  # a receiver that names a closed link is its air unit
    # the engine pairs a handset with an air unit of the same closed link (ENG-142): each controller with the air unit of its own version, and no
    # controller with the other version's air unit, a pairing the page does not state
    for c, a in product(("1.0", "1.1"), repeat=2):
        assert _radio_fits(comps[f"HERELINK-{c}-CONTROLLER"], comps[f"HERELINK-{a}-AIRUNIT"]) == (c == a), (c, a)


def test_cells_that_name_a_version_or_a_part():
    grids = spec_grids(fixture_text(FX, "herelink-overview_excerpt.html"))
    assert [g.heading for g in grids] == ["1. Airunit and Controller", "2. Controller", "Airunit1.0", "Airunit1.1"]  # the pin table is left out
    assert ("Weight", WEIGHT_CELL) in grids[1].pairs() and cell_versions(grids[1]) == ["1.0", "1.1"] and cell_versions(grids[0]) == []
    assert select_cell(WEIGHT_CELL, "controller", "1.0") == "516g（Including 2 antennas)" and select_cell(WEIGHT_CELL, "controller", "1.1") == "536g"
    assert select_cell("Airunit LPDDR3 1GB | Controller LPDDR3 2GB", "airunit", "1.0") == "LPDDR3 1GB"
    assert select_cell("Airunit EMMC: 4GB|Controller EMMC：8G", "controller", "1.1") == "EMMC：8G"
    assert select_cell("Herlink 1.0 ：95g", "airunit", "1.0") == "95g" and select_cell("Herlink 1.0 ：95g", "airunit", "1.1") is None
    assert select_cell("2.4GHz ISM", "controller", "1.1") == "2.4GHz ISM"  # no label: every part and version
    # a cell whose first number is a version label, not its figure, is never handed to the normaliser as it stands
    assert figure_ambiguity(WEIGHT_CELL) == "it prints several values" and figure_ambiguity("Herlink 1.0 ：95g") == "it opens with a product version label"
    assert figure_ambiguity("60g (with cable)") is None and figure_ambiguity("516g（Including 2 antennas)") is None
    assert bands_mhz("2.4GHz ISM") == [2400.0] and bands_mhz("20MHz / 10MHz") == [20.0, 10.0]
    assert watts("The average power consumption does not exceed 4W") == 4.0 and watts("Support micro USB port 5v 2A current charging") is None
    assert constellations_of("GPS, GLONASS, Galileo and BeiDou + SBAS and QZSS") == ["GPS", "GLONASS", "Galileo", "BeiDou", "SBAS", "QZSS"]
    assert link_clause(fixture_text(FX, "herelink-overview_excerpt.html")) == LINK_CLAUSE and link_clause(fixture_text(FX, "here-4-manual_excerpt.html")) is None


def test_the_page_names_the_versions_apart_and_states_no_pairing_across_them():
    html = fixture_text(FX, "herelink-overview_excerpt.html")
    assert versions_clause(html) == VERSIONS_CLAUSE and versions_clause(fixture_text(FX, "here-4-manual_excerpt.html")) is None
    text = visible(html)
    # the only pairing the page speaks of is each air unit's button and light; no word of compatibility between the versions
    assert re.findall(r"\w*pair\w*", text, re.I) == ["pairing"] * 4
    assert text.count("Buttom Used for pairing and state reset") == 2 and text.count("Used to indicate state for pairing and video transmission") == 2
    assert not re.search(r"compatib|interoperab|backward|\bbind", text, re.I)
    assert protocol_note("Herelink", "", LINK_CLAUSE, None) == f"protocol 'Herelink': the link's own name from the page's opening sentence '{LINK_CLAUSE}'"


def test_the_herelink_page_read_as_one_part_is_held_and_its_labelled_cells_set_aside():
    rec = CUBEPILOT.parse_specs(capture(HERELINK), fixture_bytes(FX, "herelink-overview_excerpt.html"), "radio", "HERELINK")
    assert is_held(rec) and "parse_many splits it" in is_held(rec)
    # whatever the engine's normaliser would read in them, the labelled cells never reach it: set aside with the reason, and no mass read
    assert "mass_g" not in rec.fields and rec.unmapped["Weight"] == f"{WEIGHT_CELL} (set aside: it prints several values)"
    assert rec.unmapped["Weight (antenna included)"] == "Herelink 1.1 : 98g (set aside: it opens with a product version label)"
    assert "'Weight (antenna included)' set aside: Herelink 1.1 : 98g (set aside: it opens with a product version label)" in rec.notes


def test_without_the_page_naming_its_link_no_protocol_is_read():
    html = fixture_text(FX, "herelink-overview_excerpt.html")
    assert html.count(LINK_CLAUSE) == 1
    recs = CUBEPILOT.parse_many(capture(HERELINK), html.replace(LINK_CLAUSE, "Herelink is an integrated remote controller").encode(), "radio", "HERELINK")
    by = {r.mpn: r for r in recs}
    assert all("protocol" not in r.fields for r in recs)
    assert is_held(by["HERELINK-1.0-AIRUNIT"]) == "the page prints no protocol, which the receiver schema requires"
    controller = by["HERELINK-1.0-CONTROLLER"]
    assert is_held(controller) is None and not parse_component(controller.to_component_dict()).is_sourced({controller.source.id: PublisherClass.MANUFACTURER})


def test_without_the_sentence_naming_the_versions_the_protocol_keeps_the_part_version():
    # the version comes from the part's cells and tables; the sentence that names the versions apart is only quoted in the note
    html = fixture_text(FX, "herelink-overview_excerpt.html")
    assert html.count(VERSIONS_CLAUSE) == 1
    recs = CUBEPILOT.parse_many(capture(HERELINK), html.replace(VERSIONS_CLAUSE, "Herelink is revised").encode(), "radio", "HERELINK")
    assert {r.mpn: r.fields["protocol"] for r in recs} == {"HERELINK-1.0-CONTROLLER": "Herelink 1.0", "HERELINK-1.1-CONTROLLER": "Herelink 1.1",
                                                           "HERELINK-1.0-AIRUNIT": "Herelink 1.0", "HERELINK-1.1-AIRUNIT": "Herelink 1.1"}
    assert all(protocol_line(r.mpn.split("-")[1], named=False) in r.notes for r in recs)


def test_the_cube_family_page_names_no_part_and_prints_no_mass():
    html = fixture_text(FX, "the-cube-specifications_excerpt.html")
    assert not CUBEPILOT.is_product_url(FAMILY) and CUBEPILOT.category_of(FAMILY) is None and CUBEPILOT.mpn_of(None, None, FAMILY) is None
    text = visible(html)
    assert "Three IMUs (applies to all The Cubes)" in text and "One onboard compass ( Cube Orange and Cube Yellow )" in text
    assert not re.search(r"weigh|mass|gram|processor|STM32|MCU", text, re.I), "no mass and no processor on the family's page"
    assert gitbook_grids(html) == []  # prose lists, no table
    # the engine's prose reader finds the output count; 'Five general-purpose serial ports' is a word, which it does not count
    assert board_page_facts(html) == {"motor_outputs": 14, "motor_outputs_from": "14 PWM servo outputs"} and "Five general-purpose serial ports" in text
    # parse_specs on it, as a human naming the page by hand would get it (the MPN is this test's label, not a part)
    rec = CUBEPILOT.parse_specs(capture(FAMILY), html.encode(), "flight_controller", "TEST-LABEL")
    assert rec.fields == {"motor_outputs": 14} and "motor_outputs 14 from the page's prose ('14 PWM servo outputs')" in rec.notes and is_held(rec) is None
    assert not parse_component(rec.to_component_dict()).is_sourced({rec.source.id: PublisherClass.MANUFACTURER})  # no mass_g: never in a build


def test_refresh_specs_files_the_parts_of_the_saved_pages(tmp_path):
    sess = FakeSession()
    sess.add(HERE4, 200, fixture_bytes(FX, "here-4-manual_excerpt.html"))
    sess.add(HERELINK, 200, fixture_bytes(FX, "herelink-overview_excerpt.html"))
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"docs.cubepilot.org": fixture_text(FX, "robots.txt")})
    fr = Frontier(rt.settings.frontier_dir, "cubepilot")
    for url in (HERE4, HERELINK):
        fr.add(url, "product", meta=PRODUCTS[url])
    fr.save()
    rep = jobs.refresh_specs("cubepilot", rt=rt)
    assert rep["fetched"] == 2 and rep["candidates"] == 5 and rep["held"] == [] and rep["errors"] == [] and sorted(sess.urls()) == sorted([HERE4, HERELINK])
    sources, comps = read_candidates(rep["candidates_file"])
    assert sorted(c["mpn"] for c in comps) == ["HERE-4", "HERELINK-1.0-AIRUNIT", "HERELINK-1.0-CONTROLLER", "HERELINK-1.1-AIRUNIT", "HERELINK-1.1-CONTROLLER"]
    assert {s.url for s in sources} == {HERE4, HERELINK}
    for s in sources:  # the register row's verdicts travel with each source
        assert (s.terms, s.robots, s.access, s.licence, s.publisher_class) == (Terms.SILENT, RobotsState.ALLOWED, AccessRoute.HTTP, Licence.UNKNOWN, PublisherClass.MANUFACTURER)
    by = {c["mpn"]: c for c in comps}
    assert by["HERE-4"]["mass_g"] == 60.0 and by["HERELINK-1.1-AIRUNIT"]["mass_g"] == 98.0 and by["HERELINK-1.0-CONTROLLER"]["protocol"] == "Herelink 1.0"
    assert by["HERELINK-1.0-AIRUNIT"]["provenance"]["band_mhz"]["derivation"] == "parsed_html" and by["HERE-4"]["datasheet_url"] == HERE4
