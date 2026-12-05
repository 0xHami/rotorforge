"""Package normalise on saved pages, as the pipeline runs them (CAT-026, CAT-027, CAT-028, CAT-033): the CNHL Speedy Pizza page through
`CNHL.parse_specs` with the products.json title discovery files (battery synonyms, its column tables kept away from the pair reader, the
chemistry from the title, filed as stated); the iFlight XING2 2207 page through `parse_specs`, `parse_many` and, from its sitemap entry,
`jobs.discover` and `jobs.refresh_specs` (iFlight's synonyms, one candidate per KV; 'Input Volts: 24V / 16V' names no cell count); the
iFlight XING-E 5215 page, whose 'Input Volts: 12S / 8S' gives each KV variant its cells, through the jobs and the promote command; the
HQProp Ethix P2 page, also from its sitemap entry (sitemap discovery files no title, so the adapter takes the product name from the
page, and the name counts the pack); the SpeedyBee F7 V3 page's 'Power Input'; voltages that name no cell count and counts stated beside
them on iFlight, CNHL, PX4 and KDE pages; a blade's weight that is no propeller's mass on T-Motor's and KDE's pages, an EMAX name that
prints three sizes, a cell's weight and currents that are no pack's on Lumenier's NAV page, a pitch the title contradicts that is filed
from neither on Lumenier's Master Airscrew 10x9 and iFlight's HQ 11X7.5X3 pages (the latter through the jobs and promote), and HQProp's
race gate, which a stale frontier entry files as a propeller, held. The pages are the excerpts listed in fixtures/README.md; no test
opens the network (the conftest blocks sockets)."""
from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

from rotorforge_engine import Catalogue
from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.cli import main as ingest_main
from rotorforge_engine.catalog.ingest.fetch import ingest_capture_variants, is_held
from rotorforge_engine.catalog.ingest.html_tables import spec_pairs
from rotorforge_engine.catalog.ingest.kde_pdf import CELLS, VOLT, parse_kde_performance
from rotorforge_engine.catalog.ingest.mqtb_html import motor_identity
from rotorforge_engine.catalog.ingest.normalise import derive_fields, kv_name_conflict, normalise_record
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema import Derivation, PublisherClass, parse_component
from rotorforge_engine.schema.components import REQUIRED_FIELDS
from rotorforge_scrape import jobs
from rotorforge_scrape.adapters.databases.px4 import PX4
from rotorforge_scrape.adapters.manufacturers.cnhl import CNHL, without_column_tables
from rotorforge_scrape.adapters.manufacturers.emax import EMAX
from rotorforge_scrape.adapters.manufacturers.happymodel import title_kvs
from rotorforge_scrape.adapters.manufacturers.hqprop import HQPROP, product_name
from rotorforge_scrape.adapters.manufacturers.iflight import IFLIGHT
from rotorforge_scrape.adapters.manufacturers.isdt import channels_of, lipo_cells_max
from rotorforge_scrape.adapters.manufacturers.kde import KDE
from rotorforge_scrape.adapters.manufacturers.lumenier import LUMENIER
from rotorforge_scrape.adapters.manufacturers.matek import MATEK
from rotorforge_scrape.adapters.manufacturers.speedybee import SPEEDYBEE
from rotorforge_scrape.adapters.manufacturers.tmotor import TMOTOR
from rotorforge_scrape.frontier import Frontier

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

# synthetic forms no saved page prints (tests/fixtures/ingest/normaliser_forms.json says so)
FORMS = json.loads((Path(__file__).parents[1] / "tests" / "fixtures" / "ingest" / "normaliser_forms.json").read_text())

NOW = datetime(2026, 10, 10, 23, 0, tzinfo=UTC)
CNHL_6S = "https://chinahobbyline.com/products/cnhl-speedy-pizza-2200mah-6s-120c-lipo-battery"
CNHL_TITLE = "CNHL Speedy Pizza Series 2200mAh 22.2V 6S 120C LiPo Battery with XT60 Plug"  # the products.json title discovery files as the name
IFLIGHT_SITEMAP = "https://shop.iflight.com/sitemap.xml"
XING = "https://shop.iflight.com/xing2-2207-4s-6s-fpv-motor-unibell-pro1464"
XING_TITLE = "XING2 2207 4S 6S FPV Motor"  # the page's <title> and product name
XING_E = "https://shop.iflight.com/XING-E-5215-FPV-Motor-Pro2408"  # a <loc> of the whole sitemap saved 2026-10-10; the page saved 2026-11-07
SB_FC = "https://www.speedybee.com/speedybee-f7-v3-flight-controller/"
HQ_SITEMAP = "https://hqprop.com/sitemap.xml"
HQ_ETHIX = "https://hqprop.com/ethix-p2-pickle-prop-2cw2ccw-poly-carbonate-p0459.html"
ETHIX_NAME = "Ethix P2 Pickle Prop (2CW+2CCW)-Poly Carbonate"  # the page's JSON-LD Product name and h1
IFLIGHT_VTX = "https://shop.iflight.com/BLITZ-1.6W-VTX-Adjustable-Pro1703"
IFLIGHT_FC = "https://shop.iflight.com/BLITZ-H7-Pro-Flight-Controller-Pro2203"
CNHL_CARD = "https://chinahobbyline.com/products/hobbywing-esc-led-program-card"
CNHL_ESC = "https://chinahobbyline.com/products/hobbywing-skywalker-20a-4s-v2-mini-esc"
PX_BOARD = "https://docs.px4.io/main/en/flight_controller/pixhawk6c.html"
KDE_MOTOR = "https://www.kdedirect.com/products/kde6213xf-108"
TM_FA15 = "https://store.tmotor.com/product/folding-carbon-fiber-15_2x5-prop.html"
TM_FA15_NAME = "FA15.2*5 Prop-2PCS/PAIR"  # the page's product heading
KDE_CF125 = "https://www.kdedirect.com/products/kde-cf125-dp"
KDE_CF125_NAME = 'KDE-CF125-DP Propeller Blades, 12.5" x 4.3, Dual-Edition Series (CW/CCW Pair)'  # the name the live run filed from products.json
EMAX_18 = "https://shop.emaxmodel.com/products/18inch-1806-1808-1810-18x6-18x8-18x10-wooden-electric-propeller-blade-gasoline-propeller-for-rc-airplane"
EMAX_18_NAME = "★18inch 1806 1808 1810 18x6 18x8 18x10 Wooden Electric Propeller Blade Gasoline Propeller For RC Airplane"  # the page's product name
LUM_NAV = "https://www.lumenier.com/products/lumenier-nav-3000mah-4s-lithium-ion-battery-xt60"
LUM_NAV_NAME = "Lumenier NAV 3000mAh 4S Lithium-Ion Battery - XT60"  # the page's JSON-LD Product name and h1
LUM_MA = "https://www.lumenier.com/products/master-airscrew-3x-power-10x9-3-blade-propeller"
LUM_MA_NAME = "Master Airscrew 3X Power 10x9 3-Blade Propeller"  # the collection card's title, the page's JSON-LD Product name and h1
HQ_MACRO = "https://shop.iflight.com/HQ-11X7.5X3-Macroquad-Prop-Pro2219"  # a <loc> of the whole sitemap saved 2026-10-10; the page saved 2026-11-07
HQ_MACRO_NAME = "HQ 11X7.5X3 Macroquad Prop"  # the page's <title> and JSON-LD Product name
LUM_ZIP = "https://www.lumenier.com/products/lumenier-zip-v2-3115-cinematic-motor-900kv-1050kv"
LUM_ZIP_NAME = "Lumenier ZIP V2 3115 Cinematic Motor - 900KV/1050KV"  # the page's JSON-LD Product name and h1
EMAX_E3 = "https://emaxmodel.com/motor-detail-dark.html?motor=e3-1303"
TM_MN1118 = "https://store.tmotor.com/product/mn1118-multirotor-uav-motor.html"
TM_MN1118_NAME = "MN1118 70kg MTOW Industrial Heavy Duty Multirotor UAV Motor"  # the page's <title>
CNHL_FLYFUN = "https://chinahobbyline.com/products/hobbywing-flyfun-110a-hv-opto-v5-esc"
CNHL_QUICRUN = "https://chinahobbyline.com/products/products-hobbywing-quicrun-10bl120-sensored-g2-esc"
TM_U3 = "https://store.tmotor.com/product/u3-motor-u-power.html"
TM_U3_NAME = "U3 KV700 Industrial UAV / Drone Motor (Max.Thrust:1.8kg)"  # the page's <title>
LUM_NAV6 = "https://www.lumenier.com/products/lumenier-nav-6000mah-6s-21700-amprius-lithium-ion-battery-xt60"
LUM_NAV6_NAME = "Lumenier NAV 6000mAh 6S 21700 Amprius Lithium-Ion Battery - XT60"  # the page's JSON-LD Product name and h1
TM_MN505 = "https://store.tmotor.com/product/mn505-s-kv320-motor-navigator-type.html"
TM_MN505_NAME = "MN505-S KV320 UAV / Drone Motor - IP45 & Overload Protection"  # the page's <title>
TM_AIRGEAR = "https://store.tmotor.com/product/air-gear-355-combo-set.html"
TM_AIRGEAR_NAME = "Air Gear 355 UAV Power Combo Set for Training & DIY Drones"  # the page's <title>
SB_F405_STACK = "https://www.speedybee.com/speedybee-f405-v5-55a-stack/"
SB_F405_STACK_NAME = "SpeedyBee F405 V5 OX32 55A 30x30 Model Aircraft FC&ESC Stack"  # the page's <h1>
TM_MN4112 = "https://store.tmotor.com/product/mn4112-motor-navigator-type.html"
TM_MN4112_NAME = "MN4112 UAV / Drone Motor for Multirotor & Fixed Wing"  # the page's <title>
TM_U8LITE_L = "https://store.tmotor.com/product/u8lite-l-kv110-u-efficiency.html"
TM_U7 = "https://store.tmotor.com/product/tmotor-u7-v2-motor-u-power.html"


def capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 10, 10), content_type="text/html", sha256="0" * 64, path="/tmp/x.html")


def promotable(rec: CandidateRecord) -> bool:
    """What `promote` checks: the schema holds the record, every required field is present and reliably sourced, no validator error."""
    try:
        comp = parse_component(rec.to_component_dict())
    except ValueError:  # pydantic's ValidationError: a pack without its chemistry is no battery record
        return False
    assert rec.source is not None
    return comp.is_sourced({rec.source.id: PublisherClass.MANUFACTURER}) and not validate_all([comp]).errors(comp.id)


def only(fr: Frontier, url: str) -> None:
    """Keep the one discovered record a test fetches; the other sitemap entries would each be one more request to the fake session."""
    for other in [u for u in fr.records if u != url]:
        del fr.records[other]
    fr.save()


def test_cnhl_pack_page_gives_a_promotable_battery():
    """CAT-026 on the saved Speedy Pizza 6S page: Cell Count, Discharge Rating, Output Connector and Approx. Weight are read from the
    two-column table; the column tables (a first row of column names, 'Version | Nominal Energy | Dimensions | Approx. Weight') are
    not read as pairs; the chemistry comes from the title. Without the title nothing names the chemistry and the pack is held."""
    page = fixture_bytes("chinahobbyline.com", "product_speedy-pizza-2200mah-6s_excerpt.html")
    rec = CNHL.parse_specs(capture(CNHL_6S), page, "battery", "2201206PZ", CNHL_TITLE)
    assert rec.fields == {"capacity_mah": 2200.0, "cells": 6, "c_rating_cont": 120.0, "connector": "XT60", "dims": {"l_mm": 117.0, "w_mm": 38.0, "h_mm": 36.0},
                          "mass_g": 315.0, "chemistry": "lipo"}
    # nothing from the column tables; the nominal voltage stays raw beside the stated 6S
    assert set(rec.unmapped) == {"Series", "Nominal Voltage", "Nominal Energy", "Fully Charged Voltage", "Main Wire", "Stock Number"}
    assert rec.field_derivation == {"chemistry": Derivation.STATED} and rec.field_note["chemistry"] == f"chemistry lipo as named in the manufacturer's title '{CNHL_TITLE}'"
    assert any("3 column tables" in n for n in rec.notes) and rec.field_note["chemistry"] in rec.notes
    assert rec.to_component_dict()["provenance"]["chemistry"]["note"] == rec.field_note["chemistry"]
    assert promotable(rec) and "capacity_mah, cells, c_rating_cont, connector, dims, mass_g" in CNHL.note
    untitled = CNHL.parse_specs(capture(CNHL_6S), page, "battery", "2201206PZ")
    assert "chemistry" not in untitled.fields and untitled.fields["cells"] == 6 and not promotable(untitled)


def test_without_column_tables_keeps_the_pair_tables():
    """A four-cell header row of column names heads records: the table goes. A header that repeats a pair of columns heads pair rows:
    only that row goes. A two-column table stays as it is."""
    html = ("<table><thead><tr><th>Version</th><th>SKU</th><th>Dimensions</th><th>Weight</th></tr></thead>"
            "<tr><td>2200mAh 3S</td><td>2201203PZ</td><td>117 × 38 × 20mm</td><td>176g</td></tr></table>"
            "<table><tr><th>Item</th><th>Value</th><th>Item</th><th>Value</th></tr><tr><td>Capacity</td><td>1500mAh</td><td>Weight</td><td>250g</td></tr></table>"
            "<table><thead><tr><th>Specification</th><th>Value</th></tr></thead><tr><td>Cell Count</td><td>4S</td></tr></table>")
    out, dropped = without_column_tables(html)
    pairs = spec_pairs(out)
    assert dropped == 1 and "2201203PZ" not in out and "Version" not in pairs and "Item" not in pairs
    assert pairs["Capacity"] == "1500mAh" and pairs["Weight"] == "250g" and pairs["Cell Count"] == "4S"


def test_iflight_xing2_page_gives_one_candidate_per_kv_and_no_cells_from_its_voltages():
    """CAT-033 on the saved XING2 2207 page: 'Interphase Resistance' is Rm, 'Max Watt' the power, each per KV; `parse_many` gives the two
    variants and `parse_specs` (one record) keeps the per-KV values raw. 'Input Volts: 24V / 16V' states voltages, not cell counts: each
    variant keeps its own raw and carries no cells, title or no title (the title's '4S 6S' does not say which KV is which pack), so
    promote holds both for the missing cells."""
    page = fixture_bytes("shop.iflight.com", "product_xing2-2207_excerpt.html")
    one = IFLIGHT.parse_specs(capture(XING), page, "motor", "XING2 2207")
    assert one.fields == {"mass_g": 31.6, "mount_patterns": ["16x16"], "shaft_mm": 5.0} and one.unmapped["Input Volts"] == "24V / 16V"
    recs = IFLIGHT.parse_many(capture(XING), page, "motor", "XING2 2207")  # as the pipeline calls it: sitemap discovery files no title
    assert [r.mpn for r in recs] == ["XING2 2207 1855KV", "XING2 2207 2755KV"]
    shared = {"mass_g": 31.6, "mount_patterns": ["16x16"], "shaft_mm": 5.0}
    assert recs[0].fields == {**shared, "kv": 1855.0, "rm_ohm": 0.05, "max_current_a": 35.08, "max_power_w": 841.9}
    assert recs[1].fields == {**shared, "kv": 2755.0, "rm_ohm": 0.0415, "max_current_a": 40.35, "max_power_w": 645.6}
    assert [r.unmapped["Input Volts"] for r in recs] == ["24V", "16V"] and all(r.field_derivation == {} and r.unmapped["Configuration"] == "12N14P" for r in recs)
    for r in recs:
        comp = parse_component(r.to_component_dict())
        assert [f for f in REQUIRED_FIELDS[comp.category] if f not in comp.spec_fields()] == ["cells_min", "cells_max"] and not promotable(r)
        assert comp.provenance["rm_ohm"].derivation is Derivation.PARSED_HTML
    titled = IFLIGHT.parse_many(capture(XING), page, "motor", "XING2 2207", XING_TITLE)
    assert [r.fields for r in titled] == [r.fields for r in recs] and [r.unmapped for r in titled] == [r.unmapped for r in recs]
    assert "Interphase Resistance" in IFLIGHT.note and "one candidate per KV" in IFLIGHT.note and "names no count" in IFLIGHT.note


def test_iflight_sitemap_entry_through_the_jobs_files_one_candidate_per_kv(tmp_path):
    """The pipeline as it runs: sitemap discovery files the XING2 2207 page with the category and MPN its URL gives and no title; one fetch
    of the page then writes two candidates, one per KV, both citing the page, each with its 'Input Volts' raw and no cell count."""
    sess = FakeSession()
    sess.add(IFLIGHT_SITEMAP, 200, fixture_bytes("shop.iflight.com", "sitemap_excerpt.xml"), "application/xml")
    sess.add(XING, 200, fixture_bytes("shop.iflight.com", "product_xing2-2207_excerpt.html"))
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"shop.iflight.com": fixture_text("shop.iflight.com", "robots.txt")})
    assert jobs.discover("iflight", rt=rt)["errors"] == []
    fr = Frontier(rt.settings.frontier_dir, "iflight")
    assert fr.records[XING].meta == {"category": "motor", "mpn": "XING2 2207"}  # what sitemap discovery files: no title
    only(fr, XING)
    rep = jobs.refresh_specs("iflight", rt=rt)
    assert rep["fetched"] == 1 and rep["candidates"] == 2 and rep["held"] == [] and rep["errors"] == [] and sess.urls() == [IFLIGHT_SITEMAP, XING]
    _sources, comps = read_candidates(rep["candidates_file"])
    assert [c["mpn"] for c in comps] == ["XING2 2207 1855KV", "XING2 2207 2755KV"] and [c["kv"] for c in comps] == [1855.0, 2755.0]
    assert all(c["datasheet_url"] == XING and c["provenance"]["rm_ohm"]["derivation"] == "parsed_html" for c in comps)
    assert all("cells_min" not in c and "cells_max" not in c for c in comps)
    assert '"Input Volts": "24V"' in comps[0]["notes"] and '"Input Volts": "16V"' in comps[1]["notes"]


def test_iflight_xing_e_5215_page_gives_each_kv_its_cells_from_input_volts():
    """CAT-033 on the saved XING-E 5215 page, whose 'Input Volts' states a cell count per KV ('12S / 8S' beside 'KV: 300KV / 500KV'):
    `parse_many`, handed no title as sitemap discovery leaves it, gives each variant its own cells, Rm ('Interphase Resistance'), peak
    current and power ('Max Watt'), each parsed from the page, and both variants promote. `parse_specs`, the one-record view, keeps the
    per-KV values raw. 'Dimension: φ60.2*65mm' prints two figures, no box size, and stays raw."""
    page = fixture_bytes("shop.iflight.com", "product_xing-e-5215_excerpt.html")
    assert "<p>Input Volts: 12S / 8S</p>" in page.decode() and "<p>KV: 300KV / 500KV</p>" in page.decode()
    mpn = IFLIGHT.mpn_of(None, None, XING_E.rsplit("/", 1)[-1])
    recs = IFLIGHT.parse_many(capture(XING_E), page, "motor", mpn)
    assert mpn == "XING E 5215" and [r.mpn for r in recs] == ["XING E 5215 300KV", "XING E 5215 500KV"]
    shared = {"mass_g": 344.5, "shaft_mm": 6.0, "mount_patterns": ["30x30"]}
    assert recs[0].fields == {**shared, "kv": 300.0, "rm_ohm": 0.04957, "cells_min": 12, "cells_max": 12, "max_current_a": 71.07, "max_power_w": 3361.83}
    assert recs[1].fields == {**shared, "kv": 500.0, "rm_ohm": 0.02558, "cells_min": 8, "cells_max": 8, "max_current_a": 106.49, "max_power_w": 3294.62}
    for r in recs:
        assert "Input Volts" not in r.unmapped and r.unmapped["Dimension"] == "φ60.2*65mm" and r.field_derivation == {} and promotable(r)
        assert r.to_component_dict()["provenance"]["cells_min"]["derivation"] == "parsed_html"
    one = IFLIGHT.parse_specs(capture(XING_E), page, "motor", mpn)
    assert "kv" not in one.fields and "cells_min" not in one.fields and one.unmapped["Input Volts"] == "12S / 8S" and one.fields["mass_g"] == 344.5


def test_iflight_xing_e_5215_through_the_jobs_and_promote(tmp_path, capsys):
    """The pipeline as it runs on the saved XING-E 5215 page: discovery files its sitemap entry with the category and MPN the adapter reads
    off the URL and no title (the sitemap here holds only that entry, a <loc> of the whole sitemap saved 2026-10-10); one fetch writes two
    candidates, and the promote command takes both, each a sourced motor with its own KV, cells and Rm."""
    sess = FakeSession()
    sess.add(IFLIGHT_SITEMAP, 200, f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{XING_E}</loc></url></urlset>'.encode(), "application/xml")
    sess.add(XING_E, 200, fixture_bytes("shop.iflight.com", "product_xing-e-5215_excerpt.html"))
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"shop.iflight.com": fixture_text("shop.iflight.com", "robots.txt")})
    assert jobs.discover("iflight", rt=rt)["errors"] == []
    assert Frontier(rt.settings.frontier_dir, "iflight").records[XING_E].meta == {"category": "motor", "mpn": "XING E 5215"}
    rep = jobs.refresh_specs("iflight", rt=rt)
    assert rep["fetched"] == 1 and rep["candidates"] == 2 and rep["held"] == [] and rep["errors"] == [] and sess.urls() == [IFLIGHT_SITEMAP, XING_E]
    out = tmp_path / "sourced"
    assert ingest_main(["promote", "--candidates", str(rt.settings.candidates_dir), "--out", str(out)]) == 0
    assert "promoted 2, held 0" in capsys.readouterr().out
    cat = Catalogue.load_dir(out)
    motors = sorted(cat.components.values(), key=lambda c: getattr(c, "kv", 0.0))
    assert [(m.mpn, m.kv, m.cells_min, m.cells_max, m.rm_ohm) for m in motors] == [("XING E 5215 300KV", 300.0, 12, 12, 0.04957),
                                                                                  ("XING E 5215 500KV", 500.0, 8, 8, 0.02558)]
    assert all(cat.is_sourced(m) and m.provenance["cells_max"].derivation is Derivation.PARSED_HTML and m.datasheet_url == XING_E for m in motors)


def test_hqprop_parse_specs_takes_the_product_name_from_the_page():
    """CAT-027 on the saved Ethix P2 page: with no title handed over, as sitemap discovery leaves it, `parse_specs` takes the product name
    the page prints (its JSON-LD Product name, the h1 where the page carries no JSON-LD): '(2CW+2CCW)' is four propellers per pack, filed
    as computed with the name in the note; the name states no size, so the size is the spec lines' alone (the page's <br>-separated
    'Key: value' lines, CAT-025, typed with the propeller synonyms). A title handed over is used as it is."""
    page = fixture_bytes("hqprop.com", "product_ethix-p2_excerpt.html")
    assert f">{ETHIX_NAME}</h1>" in page.decode() and f'"name": "{ETHIX_NAME}"' in page.decode()
    assert product_name(page.decode(), HQ_ETHIX) == ETHIX_NAME and product_name(f"<h1 class='t'> {ETHIX_NAME} </h1>", HQ_ETHIX) == ETHIX_NAME
    assert product_name("<html><body><p>Blades : 3</p></body></html>", HQ_ETHIX) is None
    rec = HQPROP.parse_specs(capture(HQ_ETHIX), page, "propeller", "ETHIX-P2")
    lines = {"diameter_in": 5.1, "pitch_in": 2.9, "blades": 3, "material": "Poly Carbonate", "bore_mm": 5.0, "mass_g_each": 3.8}  # the spec lines
    assert rec.name == ETHIX_NAME and rec.fields == {**lines, "units_per_pack": 4} and rec.field_derivation == {"units_per_pack": Derivation.COMPUTED}
    assert rec.field_note["units_per_pack"] == f"units_per_pack 4: the propellers the manufacturer's title '{ETHIX_NAME}' counts, added"
    assert rec.to_component_dict()["provenance"]["units_per_pack"]["note"] == rec.field_note["units_per_pack"]
    handed = HQPROP.parse_specs(capture(HQ_ETHIX), page, "propeller", "ETHIX-P2", "Ethix P2 Pickle Prop")
    assert handed.name == "Ethix P2 Pickle Prop" and handed.fields == lines
    assert "units_per_pack" in HQPROP.note and "JSON-LD" in HQPROP.note
    # HQProp's race gate (a URL of the saved crawl, product name 'Drone Race Gate 5X5'): its 5x5 is no propeller size, so it names no part
    gate = "https://hqprop.com/drone-race-gate-5x5-p0387-p0387.html"
    assert HQPROP.category_of(gate) is None and HQPROP.category_of(None, None, "Drone Race Gate 5X5") is None and HQPROP.category_of(HQ_ETHIX) == "propeller"


def test_a_race_gate_filed_as_a_propeller_is_held_on_the_saved_hqprop_page():
    """CAT-027 on the saved HQProp race gate page: the saved frontier still files it as a propeller with the MPN 5X5 (from before its
    name was checked), and its 'Size: 5x5 Opening（152.44*152.44cm）' line and its name 'Drone Race Gate 5X5' would read as a 5 x 5
    propeller. The product name names no aircraft part, so `parse_specs` holds the record whatever category it is handed; the jobs
    write no candidate for a held record."""
    page = fixture_bytes("hqprop.com", "product_drone-race-gate-5x5_excerpt.html")
    assert "<p>Size: 5x5 Opening（152.44*152.44cm）</p>" in page.decode() and ">Drone Race Gate 5X5</h1>" in page.decode()
    rec = HQPROP.parse_specs(capture("https://hqprop.com/drone-race-gate-5x5-p0387-p0387.html"), page, "propeller", "5X5")
    assert rec.name == "Drone Race Gate 5X5" and is_held(rec) == ("the product name 'Drone Race Gate 5X5' names no aircraft part ('race gate'), whatever the "
                                                                  "category it was filed under (propeller); capture saved, a human names the part")
    ethix = HQPROP.parse_specs(capture(HQ_ETHIX), fixture_bytes("hqprop.com", "product_ethix-p2_excerpt.html"), "propeller", "ETHIX-P2")
    assert is_held(ethix) is None  # a propeller's name holds nothing


def test_hqprop_sitemap_entry_through_the_jobs_states_its_pack_count(tmp_path):
    """The pipeline as it runs: sitemap discovery files the Ethix P2 page with its category and the MPN its slug carries and no title;
    the adapter takes the product name and HQProp's model number from the fetched page, so the candidate carries that name, the model
    number EthixP2-PK-PC as its MPN and four propellers per pack, computed, the name in the note."""
    sess = FakeSession()
    sess.add(HQ_SITEMAP, 200, fixture_bytes("hqprop.com", "sitemap_excerpt.xml"), "text/xml")
    sess.add(HQ_ETHIX, 200, fixture_bytes("hqprop.com", "product_ethix-p2_excerpt.html"))
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"hqprop.com": fixture_text("hqprop.com", "robots.txt")})
    assert jobs.discover("hqprop", rt=rt)["errors"] == []
    fr = Frontier(rt.settings.frontier_dir, "hqprop")
    assert fr.records[HQ_ETHIX].meta == {"category": "propeller", "mpn": "ETHIX-P2"}  # no title
    only(fr, HQ_ETHIX)
    rep = jobs.refresh_specs("hqprop", rt=rt)
    assert rep["fetched"] == 1 and rep["candidates"] == 1 and rep["held"] == [] and rep["errors"] == [] and sess.urls() == [HQ_SITEMAP, HQ_ETHIX]
    _sources, (comp,) = read_candidates(rep["candidates_file"])
    assert comp["name"] == ETHIX_NAME and comp["mpn"] == "EthixP2-PK-PC" and comp["units_per_pack"] == 4
    assert comp["provenance"]["units_per_pack"]["derivation"] == "computed" and ETHIX_NAME in comp["provenance"]["units_per_pack"]["note"]


def test_a_voltage_names_no_cell_count_on_the_saved_pages():
    """CAT-028 and CAT-033, the normaliser's share, on saved pages through their adapters: a voltage under a key that may state cells names
    no count and stays raw (iFlight's BLITZ 1.6W VTX, 'Input voltage: 7V～34V'; CNHL's Hobbywing LED program card, 'Input Voltage:
    4.8V–8.4V'; the Pixhawk 6C's 'Voltage Ratings' on the PX4 docs), where volts / 3.7 read them as 2 to 9, 1 to 2 and 1 to 10 cells. A
    count stated beside a voltage is read: '14.8V-50.4V (4S-12S LIPO)' on the BLITZ H7 Pro, '2-4S LiPo' on CNHL's SkyWalker 20A V2 Mini,
    '25.2 V (6S LiPo) - 58.8 V (14S)' on the KDE6213XF-108. The SkyWalker's 'Motor Output Wires: 3 × 18AWG × 100mm' names three wires and no
    motor output."""
    assert IFLIGHT.category_of(IFLIGHT_VTX) == "vtx" and CNHL.category_of(CNHL_CARD) == "esc"  # the parts the adapters name these pages
    vtx = IFLIGHT.parse_specs(capture(IFLIGHT_VTX), fixture_bytes("shop.iflight.com", "product_blitz-1.6w-vtx_excerpt.html"), "vtx", "BLITZ 1.6W VTX")
    assert "cells_min" not in vtx.fields and "cells_max" not in vtx.fields and vtx.unmapped["Input voltage"] == "7V～34V"
    fc = IFLIGHT.parse_specs(capture(IFLIGHT_FC), fixture_bytes("shop.iflight.com", "product_blitz-h7-pro-fc_excerpt.html"), "flight_controller", "BLITZ H7 PRO")
    assert (fc.fields["cells_min"], fc.fields["cells_max"]) == (4, 12) and "Input Voltage" not in fc.unmapped
    assert fc.to_component_dict()["provenance"]["cells_max"]["derivation"] == "parsed_html"
    card = CNHL.parse_specs(capture(CNHL_CARD), fixture_bytes("chinahobbyline.com", "product_hobbywing-esc-led-program-card_excerpt.html"), "esc", "30501003")
    assert "cells_min" not in card.fields and card.unmapped["Input Voltage"] == "4.8V–8.4V" and card.fields["mass_g"] == 40.0
    esc = CNHL.parse_specs(capture(CNHL_ESC), fixture_bytes("chinahobbyline.com", "product_hobbywing-skywalker-20a-v2-mini_excerpt.html"), "esc", "30205201")
    assert (esc.fields["cells_min"], esc.fields["cells_max"]) == (2, 4) and esc.fields["cont_current_a"] == 20.0 and esc.fields["burst_current_a"] == 40.0
    assert "motor_outputs" not in esc.fields and esc.unmapped["Motor Output Wires"] == "3 × 18AWG × 100mm"
    px = fixture_text("docs.px4.io", "pixhawk6c_excerpt.html")
    ratings = {k: v for k, v in spec_pairs(px).items() if k in ("Max input voltage", "USB Power Input", "Servo Rail Input")}  # the list read item by item
    assert ratings == {"Max input voltage": "6V", "USB Power Input": "4.75~5.25V", "Servo Rail Input": "0~36V"}
    assert all(normalise_record({k: v}, "flight_controller") == ({}, {k: v}) for k, v in ratings.items())
    board = PX4.parse_specs(capture(PX_BOARD), px.encode(), "flight_controller", "PIXHAWK6C", "Holybro Pixhawk 6C (FMUv6C)")
    assert "cells_min" not in board.fields and all(board.unmapped[k] == v for k, v in ratings.items())
    kde = KDE.parse_specs(capture(KDE_MOTOR), fixture_bytes("kdedirect.com", "product_kde6213xf-108_excerpt.html"), "motor", "KDE6213XF-108")
    assert (kde.fields["cells_min"], kde.fields["cells_max"]) == (6, 14) and kde.to_component_dict()["provenance"]["cells_min"]["derivation"] == "parsed_html"


def test_speedybee_power_input_gives_the_cell_range():
    """CAT-028, the normaliser's share, on the saved F7 V3 page: 'Power Input: 3S - 6S Lipo' is cells 3 to 6."""
    rec = SPEEDYBEE.parse_specs(capture(SB_FC), fixture_bytes("speedybee.com", "product_f7-v3-flight-controller_excerpt.html"), "flight_controller",
                                "F7-V3-FLIGHT-CONTROLLER", "SpeedyBee F7 V3 Flight Controller")
    assert rec.fields["cells_min"] == 3 and rec.fields["cells_max"] == 6 and "Power Input" not in rec.unmapped and "'Power Input'" in SPEEDYBEE.note


def test_a_blades_weight_is_no_propellers_mass_on_the_saved_pages():
    """CAT-027 on saved pages through their adapters: T-Motor's folding FA15.2*5 prints 'Weight(Single Blade): 27.5g' and KDE's CF125-DP
    'Weight: 10.1 g/blade (...)'. Each weighs one blade of a propeller with two (KDE's pack holds two matched pairs of blades, mounted on
    adapters sold apart), so the line stays raw and no mass_g_each is filed, titled or not; nothing multiplies it by a blade count.
    T-Motor's heading 'FA15.2*5 Prop-2PCS/PAIR' still gives 15.2 x 5 as printed, and no pack count: beside a blade's weight its two
    pieces may be blades; without a title the size is the page's 'Model No.' line (CAT-069). KDE's blades, pack and size come from its 'Includes:' statement ('Two (2) ... (CW Matched Pair)' and its CCW
    twin), never from the weight."""
    page = fixture_bytes("store.tmotor.com", "product_folding-carbon-fiber-15_2x5-prop_excerpt.html")
    assert "<td>Weight(Single Blade)</td><td>27.5g</td>" in page.decode() and f'<h1 class="title">{TM_FA15_NAME} ' in page.decode()
    titled = TMOTOR.parse_specs(capture(TM_FA15), page, "propeller", "15.2X5", TM_FA15_NAME)
    assert titled.fields == {"material": "CF+Epoxy", "diameter_in": 15.2, "pitch_in": 5.0} and titled.unmapped["Weight(Single Blade)"] == "27.5g"
    assert titled.field_derivation == {"diameter_in": Derivation.STATED, "pitch_in": Derivation.STATED}  # no mass, no units_per_pack
    untitled = TMOTOR.parse_specs(capture(TM_FA15), page, "propeller", "15.2X5")  # as the live run named it: discovery filed no title
    # the size from the page's own 'Model No.' line (CAT-069); the folding propeller's series word joins its bare size code
    assert untitled.fields == {"material": "CF+Epoxy", "diameter_in": 15.2, "pitch_in": 5.0} and untitled.unmapped["Weight(Single Blade)"] == "27.5g"
    assert untitled.field_note["diameter_in"] == "diameter_in 15.2, pitch_in 5 as printed in the page's line 'Model No.: 15.2*5(386.1*127mm)'"
    assert untitled.mpn == "15.2X5 (Foldable)" and "mass_g_each" not in untitled.fields
    kde_page = fixture_bytes("kdedirect.com", "product_kde-cf125-dp_excerpt.html")
    assert "10.1 g/blade (design is FEA optimized" in kde_page.decode() and kde_page.decode().count("<li>Two (2) KDE Direct Propeller Blades") == 2
    for name in (KDE_CF125_NAME, None):
        kde = KDE.parse_specs(capture(KDE_CF125), kde_page, "propeller", "KDE-CF125-DP", name)
        assert kde.fields == {"material": "Carbon-Fiber, 3K Matrix", "blades": 2, "units_per_pack": 2, "diameter_in": 12.5, "pitch_in": 4.3}, name
        assert kde.unmapped["Weight"].startswith("10.1 g/blade") and "mass_g_each" not in kde.fields and "mass_g" not in kde.fields, name


def test_a_name_that_prints_three_sizes_gives_none_on_the_saved_emax_page():
    """CAT-027 on the saved EMAX 18-inch page: one listing for three propellers, whose name prints '18x6 18x8 18x10' and whose 'Prop Size'
    selector offers the three. Handed that name as discovery files it, `parse_specs` reads no size: two sizes name no single part, and
    none is picked (it read 18 x 6, the first, before)."""
    page = fixture_bytes("shop.emaxmodel.com", "product_18inch-wooden-propeller_excerpt.html")
    assert f">{EMAX_18_NAME}</h2>" in page.decode() and all(f'<option value="{s}"' in page.decode() for s in ("18x6", "18x8", "18x10"))
    assert EMAX.category_of(EMAX_18, None, EMAX_18_NAME) == "propeller"
    rec = EMAX.parse_specs(capture(EMAX_18), page, "propeller", "1302008028", EMAX_18_NAME)
    assert rec.fields == {} and rec.field_derivation == {} and rec.unmapped == {"Product Code": "1302008028", "Availability": "In stock"}


def test_a_pitch_the_title_contradicts_is_not_filed_on_the_saved_lumenier_page():
    """CAT-027 on the saved Lumenier Master Airscrew page through the Lumenier adapter: its lines print 'Pitch: 10"' and 'Size: 9"', its
    title '... 10x9 3-Blade ...' (diameter 10, pitch 9). The line's pitch 10 and the title's 9 disagree beyond the rounding of their
    printed figures, so no pitch is filed: the line stays among the raw pairs and a note names both texts. The diameter 10 and the 3
    blades, which nothing contradicts, come from the title (stated). 'Size: 9"' prints one length and names no dimension: it stays raw.
    Handed no title, the adapter hands the engine the page's JSON-LD name, so the record is the same. The JSON-LD brand 'Master Airscrew'
    holds the page, a reseller's copy."""
    page = fixture_bytes("lumenier.com", "product_master-airscrew-3x-power-10x9-3-blade-propeller_excerpt.html")
    assert '<li>Pitch: 10"</li>' in page.decode() and '<li>Size: 9"</li>' in page.decode() and f'"name":"{LUM_MA_NAME}"' in page.decode()
    for name in (LUM_MA_NAME, None):
        rec = LUMENIER.parse_specs(capture(LUM_MA), page, "propeller", "20250", name)
        assert "pitch_in" not in rec.fields and rec.unmapped["Pitch"] == '10"' and rec.unmapped["Size"] == '9"', name
        assert {k: rec.fields[k] for k in ("diameter_in", "blades")} == {"diameter_in": 10.0, "blades": 3} and rec.name == LUM_MA_NAME
        assert rec.field_derivation == {"diameter_in": Derivation.STATED, "blades": Derivation.STATED}
        assert rec.field_note["diameter_in"] == f"diameter_in 10, blades 3 as printed in the manufacturer's title '{LUM_MA_NAME}'"
        assert (f"pitch_in left out: the page's line 'Pitch: 10\"' gives 10 in and the manufacturer's title '{LUM_MA_NAME}' gives 9 in, which disagree "
                "beyond the rounding of their printed figures; none is picked") in rec.notes
        assert "Master Airscrew" in (is_held(rec) or "")


def test_a_pitch_the_title_contradicts_is_not_filed_on_the_saved_iflight_page(tmp_path, capsys):
    """CAT-027 on the saved iFlight HQ 11X7.5X3 page, as the pipeline runs it: sitemap discovery files the URL with its category and no
    MPN, the page names the part (its JSON-LD Product name is the title), and one fetch writes one candidate. Its lines print 'Propeller
    Diameter: 11 inch', 'Pitch: 7.5mm' and 'Blades : 3'; the title prints 11X7.5X3. The line's 7.5 mm (0.2933 to 0.2972 in) and the
    title's 7.5 in disagree, so no pitch is filed (it was 0.3, which promote refused by the pitch ratio): the line stays among the raw
    pairs and a note names both texts. The diameter 11 and the 3 blades agree with the title and are filed as typed. Promote holds the
    record for the pitch it lacks, with the schema's reason (CAT-038)."""
    page = fixture_bytes("shop.iflight.com", "product_hq-11x7.5x3-macroquad-prop_excerpt.html")
    assert "<p>Pitch: 7.5mm</p>" in page.decode() and f"<title>{HQ_MACRO_NAME}</title>" in page.decode()
    sess = FakeSession()
    sess.add(IFLIGHT_SITEMAP, 200, f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{HQ_MACRO}</loc></url></urlset>'.encode(), "application/xml")
    sess.add(HQ_MACRO, 200, page)
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"shop.iflight.com": fixture_text("shop.iflight.com", "robots.txt")})
    assert jobs.discover("iflight", rt=rt)["errors"] == []
    assert Frontier(rt.settings.frontier_dir, "iflight").records[HQ_MACRO].meta == {"category": "propeller", "mpn": None}
    rep = jobs.refresh_specs("iflight", rt=rt)
    assert rep["fetched"] == 1 and rep["candidates"] == 1 and rep["held"] == [] and rep["errors"] == [] and sess.urls() == [IFLIGHT_SITEMAP, HQ_MACRO]
    _sources, (comp,) = read_candidates(rep["candidates_file"])
    assert comp["name"] == HQ_MACRO_NAME and "pitch_in" not in comp and "pitch_in" not in comp["provenance"]
    assert (comp["diameter_in"], comp["blades"]) == (11.0, 3) and comp["provenance"]["diameter_in"]["derivation"] == "parsed_html"
    assert (f"pitch_in left out: the page's line 'Pitch: 7.5mm' gives 0.3 in and the manufacturer's title '{HQ_MACRO_NAME}' gives 7.5 in, which disagree "
            "beyond the rounding of their printed figures; none is picked") in comp["notes"] and '"Pitch": "7.5mm"' in comp["notes"]
    assert ingest_main(["promote", "--candidates", str(rt.settings.candidates_dir), "--out", str(tmp_path / "sourced")]) == 0
    printed = capsys.readouterr().out
    assert f"held {comp['id']}: parse error: Propeller: pitch_in: Field required" in printed and "promoted 0, held 1" in printed and "pitch_ratio" not in printed


def test_a_cells_weight_and_current_are_no_packs_on_the_saved_lumenier_nav_page():
    """CAT-026 on the saved Lumenier NAV 3000mAh 4S page through the Lumenier adapter: the pack's table prints 'WEIGHT: 205g' and its 'Cell
    Specifications' list prints one cell's 'Weight: 45g (Per Cell)', 'Discharge Rate: 10C', 'Continuous Discharge Current: 30A' and
    'Burst Discharge Current: 50A'. The pack's mass is 205 g: the cell's weight stays raw, and the adapter's unit check passes over it.
    The C rating is 10 C; the cell's currents name no C rating and stay raw (main's normaliser filed 45 g, 30 C and 50 C)."""
    page = fixture_bytes("lumenier.com", "product_lumenier-nav-3000mah-4s-lithium-ion-battery-xt60_excerpt.html")
    assert "<li>Weight: 45g (Per Cell)</li>" in page.decode() and "<td>205g</td>" in page.decode() and "<li>Continuous Discharge Current: 30A</li>" in page.decode()
    rec = LUMENIER.parse_specs(capture(LUM_NAV), page, "battery", "21164", LUM_NAV_NAME)
    assert {k: rec.fields[k] for k in ("mass_g", "capacity_mah", "c_rating_cont", "connector", "chemistry")} == \
        {"mass_g": 205.0, "capacity_mah": 3000.0, "c_rating_cont": 10.0, "connector": "XT60", "chemistry": "liion"}
    assert "c_rating_burst" not in rec.fields and not any("converted by its unit" in n for n in rec.notes)
    assert rec.unmapped["Weight"] == "45g (Per Cell)" and rec.unmapped["Continuous Discharge Current"] == "30A" and rec.unmapped["Burst Discharge Current"] == "50A"
    assert rec.to_component_dict()["provenance"]["mass_g"]["derivation"] == "parsed_html"


def test_a_kv_list_names_no_one_kv_on_the_saved_lumenier_zip_page():
    """CAT-033 (the review's problem 1) on the saved Lumenier ZIP V2 3115 page through the Lumenier adapter: 'KV: 900KV or 1050KV' lists
    two variants, so read as one record the page files no KV (it filed 900 under SKU 16988 and GTIN 764613349788, which the page's own
    variant data names the 1050KV variant's); the line stays raw and the record is held for the KV it lacks. 'Prop Shaft: 5mm' is a
    shaft, no 5-inch propeller."""
    page = fixture_bytes("lumenier.com", "product_lumenier-zip-v2-3115-cinematic-motor-900kv-1050kv_excerpt.html")
    assert "<li>KV: 900KV or 1050KV</li>" in page.decode() and "&quot;sku&quot;:&quot;16988&quot;,&quot;title&quot;:&quot;1050KV&quot;" in page.decode()
    rec = LUMENIER.parse_specs(capture(LUM_ZIP), page, "motor", "16988")
    assert rec.name == LUM_ZIP_NAME and "kv" not in rec.fields and rec.unmapped["KV"] == "900KV or 1050KV" and rec.fields["gtin"] == "764613349788"
    assert {"cells_min": 4, "cells_max": 6, "mass_g": 98.0}.items() <= rec.fields.items()  # 'No.of Cells(Lipo): 4-6S' and 'Weight: 98g' hold for both
    assert "prop_min_in" not in rec.fields and "prop_max_in" not in rec.fields and rec.unmapped["Prop Shaft"] == "5mm"
    assert any(n.startswith("the page lists 2 KV variants (900KV, 1050KV)") for n in rec.notes) and "needs kv" in (is_held(rec) or "")


def test_keys_that_name_a_kv_belong_to_their_variant_on_the_saved_emax_page():
    """CAT-033 (the review's problem 1) on the saved EMAX E3-1303 directory page: 'KV Options: 5000KV, 8000KV, 11000KV' lists three
    variants, and the keys 'Battery cells - 5000KV: 2-4S', '... - 8000KV: 2-3S', '... - 11000KV: 1-2S' and 'Recommended propeller - 8000KV /
    11000KV: 2-3 inch' name theirs. Read as one record through the EMAX adapter the page files no KV and no cell count (it filed KV 5000
    with the 11000KV variant's 1-2S) and no propeller range ('Prop adapter shaft: 1.5 mm' is a shaft); one record per KV gives each variant
    its own cells and range only, and the lines the page says depend on the KV ('Battery: 1-4S, KV dependent') stay raw on every one."""
    page = fixture_bytes("emaxmodel.com", "motor-detail_e3-1303_excerpt.html")
    assert "<dt>KV Options</dt><dd>5000KV, 8000KV, 11000KV</dd>" in page.decode() and '<th scope="row">Battery cells - 11000KV</th>' in page.decode()
    rec = EMAX.parse_specs(capture(EMAX_E3), page, "motor", "E3-1303")
    assert rec.fields == {"mass_g": 6.6, "stator_dia_mm": 13.0, "stator_len_mm": 3.0, "mount_patterns": ["9x9"], "mount_screw": "M2"}
    assert {"KV Options", "Battery cells - 5000KV", "Battery cells - 11000KV", "Recommended propeller - 8000KV / 11000KV", "Prop adapter shaft"} <= set(rec.unmapped)
    recs = ingest_capture_variants(capture(EMAX_E3), page, "motor", "EMAX", "E3-1303", "EMAX", PublisherClass.MANUFACTURER)
    assert [r.mpn for r in recs] == ["E3-1303 5000KV", "E3-1303 8000KV", "E3-1303 11000KV"]
    assert [(r.fields["kv"], r.fields["cells_min"], r.fields["cells_max"], r.fields.get("prop_min_in"), r.fields.get("prop_max_in")) for r in recs] == \
        [(5000.0, 2, 4, 2.0, 3.5), (8000.0, 2, 3, 2.0, 3.0), (11000.0, 1, 2, 2.0, 3.0)]
    assert all(r.unmapped["Battery"] == "1-4S, KV dependent" and r.unmapped["Propeller"] == "2-3.5 inch, KV dependent" for r in recs)


def test_two_kv_tables_give_no_mixed_figure_on_the_saved_tmotor_page():
    """CAT-033 (the review's problem 1) on the saved T-Motor MN1118 page through the T-Motor adapter: its 'KV: 90/108' line lists two
    variants and each has its own winding table ('KV Value: 90' with 18 mΩ, 14S, 163 A, 2281 W, 1170 g; 'KV Value: 108' with 13 mΩ, 12S,
    192 A, 2230 W, 1186 g). The table reader kept the first table's lines and the second's 'Max Power (180s): 2230W' (spelled with a
    space), so the record filed KV 90 with the 108 KV variant's power. Each 'KV Value' row opens its winding table's block now (CAT-040):
    `parse_many` gives one record per KV with its own winding figures and the 40 x 16.1 propeller both tables recommend, the page's
    'KV: 90/108' kept raw beside each, so no figure of one winding stands on the other's record; the one record `parse_specs` gives, whose
    name states no KV, is held and carries the shared lines only, none of them a figure, and no thrust table's current stands in for
    the maximum."""
    page = fixture_bytes("store.tmotor.com", "product_mn1118-multirotor-uav-motor_excerpt.html")
    assert "<dt>KV</dt><dd>90/108</dd>" in page.decode() and "<td>KV Value</td><td>108</td>" in page.decode()
    rec = TMOTOR.parse_specs(capture(TM_MN1118), page, "motor", "T-MOTOR001530", TM_MN1118_NAME)
    assert rec.fields == {} and is_held(rec) == f"the page lists KV variants 90, 108; the name '{TM_MN1118_NAME}' states no KV, so no variant is this record's"
    assert rec.unmapped["KV"] == "90/108" and "Max Power (180s)" not in rec.unmapped
    recs = TMOTOR.parse_many(capture(TM_MN1118), page, "motor", "T-MOTOR001530", TM_MN1118_NAME)
    assert [(r.mpn, r.fields["kv"], r.fields["rm_ohm"], r.fields["cells_max"], r.fields["max_current_a"], r.fields["max_power_w"], r.fields["mass_g"],
             r.fields["prop_min_in"], r.fields["prop_max_in"]) for r in recs] == [
        ("T-MOTOR001530 KV90", 90.0, 0.018, 14, 163.0, 2281.0, 1170.0, 40.0, 40.0), ("T-MOTOR001530 KV108", 108.0, 0.013, 12, 192.0, 2230.0, 1186.0, 40.0, 40.0)]
    assert all(r.unmapped["KV"] == "90/108" and not is_held(r) for r in recs)


def test_no_connector_names_none_on_the_saved_cnhl_pages():
    """The review's problem 4 on two saved CNHL ESC pages through the CNHL adapter: the Hobbywing FlyFun 110A HV OPTO V5 page prints
    'Output Connector: No connector' (a connector key: it filed connector 'NO CONNECTOR') and the QuicRun 10BL120 page 'Connectors:
    Battery and motor connectors are not pre-installed.' (filed as that sentence in capitals). Neither names a connector: no connector
    field, the lines raw."""
    flyfun = CNHL.parse_specs(capture(CNHL_FLYFUN), fixture_bytes("chinahobbyline.com", "product_hobbywing-flyfun-110a-hv-opto-v5-esc_excerpt.html"), "esc", "30201701")
    assert "connector" not in flyfun.fields and flyfun.unmapped["Output Connector"] == "No connector" and flyfun.unmapped["Input Connector"] == "No connector"
    assert flyfun.fields["cont_current_a"] == 110.0 and flyfun.fields["burst_current_a"] == 140.0
    quicrun = CNHL.parse_specs(capture(CNHL_QUICRUN), fixture_bytes("chinahobbyline.com", "product_hobbywing-quicrun-10bl120-sensored-g2-esc_excerpt.html"), "esc", "30125002")
    assert "connector" not in quicrun.fields and quicrun.unmapped["Connectors"] == "Battery and motor connectors are not pre-installed."


def test_the_weight_with_its_cables_is_the_mass_on_the_saved_tmotor_u3_page():
    """E1 on the saved T-Motor U3 store page through the T-Motor adapter: its Specification table prints 'Weight Including Cables: 128g'
    and 'Weight Excluding Cables: 97g', and the record filed the last line read, 97 g. The weight without the cables is no part's
    mass: the record files 128 g, and the 97 g line stays raw, named in the mass's note."""
    page = fixture_bytes("store.tmotor.com", "product_u3-motor-u-power_excerpt.html")
    assert "<td>Weight Including Cables</td><td>128g</td><td>Weight Excluding Cables</td><td>97g</td>" in page.decode()
    rec = TMOTOR.parse_specs(capture(TM_U3), page, "motor", "U3 KV700", TM_U3_NAME)
    assert rec.fields["mass_g"] == 128.0 and rec.unmapped["Weight Excluding Cables"] == "97g"
    note = ("mass_g 128 as printed in 'Weight Including Cables: 128g', the part's weight with its cables; 'Weight Excluding Cables: 97g' weighs "
            "the part without its cables, no part's mass, and stays raw; weights the page states: 97 g, 128 g")
    assert rec.field_note["mass_g"] == note and note in rec.notes
    assert rec.to_component_dict()["provenance"]["mass_g"] == {"source_id": rec.source.id, "derivation": "parsed_html", "retrieved_at": "2026-10-10", "note": note}


def test_a_capacity_reads_in_its_printed_unit_on_the_saved_lumenier_nav_amprius_page():
    """E2 on the saved Lumenier NAV 6000mAh 6S 21700 Amprius page through the Lumenier adapter: its list prints 'Capacity: 6.0Ah
    (6,000mAh) / 133Wh' and main's normaliser filed 6.0 mAh. Read in its printed unit, 6.0 Ah is 6000 mAh, and the page's 6,000 mAh
    agrees with it; the 133 Wh is an energy, no charge."""
    page = fixture_bytes("lumenier.com", "product_lumenier-nav-6000mah-6s-21700-amprius-lithium-ion-battery-xt60_excerpt.html")
    assert "<li>Capacity: 6.0Ah (6,000mAh)\u00a0 / 133Wh</li>" in page.decode()  # a no-break space after the bracket, as printed
    rec = LUMENIER.parse_specs(capture(LUM_NAV6), page, "battery", "23312", LUM_NAV6_NAME)
    assert {k: rec.fields[k] for k in ("capacity_mah", "cells", "mass_g", "connector", "chemistry")} == \
        {"capacity_mah": 6000.0, "cells": 6, "mass_g": 465.0, "connector": "XT60", "chemistry": "liion"}
    assert rec.to_component_dict()["provenance"]["capacity_mah"]["derivation"] == "parsed_html"


def test_a_propeller_size_in_mm_is_converted_on_the_saved_happymodel_bwhoop65_page():
    """The saved Happymodel BWHOOP65 frame post prints 'Propellers: 31mm 3blades or 4blades' among its recommended parts: a frame's
    largest propeller, which the normaliser read as 31 in (`number`, the millimetres taken for inches). Read in its printed unit it is
    1.22 in, and the post's 'Wheelbase: 65mm' and 'Weight: 3g' read as printed. The post's `<div>` lines are read here line by line, as
    a layout reader hands them to the normaliser."""
    page = fixture_text("happymodel.cn", "product_bwhoop65_excerpt.html")
    assert "<div>Propellers: 31mm 3blades or 4blades</div>" in page
    pairs = {k.strip(): v.strip() for k, v in re.findall(r"<div>([^<:]+):([^<]+)</div>", page)}
    typed, raw = normalise_record(pairs, "frame")
    assert typed == {"wheelbase_mm": 65.0, "max_prop_in": 1.22, "mass_g": 3.0}
    assert raw == {"Color option": "White, Blue, Lemon Green", "Motors": "0603 Brushless motor", "Flight Controller": "Crazybee F3, Beecore BL, Beecore omnibus"}


def test_one_fields_lines_that_disagree_file_none_on_the_saved_mn505_s_page():
    """Review 3, P4 on the saved T-Motor MN505 S KV320 page through the T-Motor adapter: the page prints a table for each KV, and the
    table reader kept the first table's lines and the second's no-load current, whose key prints another voltage: 'Idle Current（18V）:
    1.8A' (KV320's) and 'Idle Current（15V）: 2.0A' (KV380's), filing the KV380 table's 2.0 A at 15 V, the last line read. Each KV row
    opens its table's block now (CAT-040), so the KV320 record files its own table's 1.8 A at 18 V and none of the KV380 table's lines.
    Read as one record, the page's lines are read together: these two disagree, so they file no io_a and no io_at_v, both stay raw and
    the note names them."""
    page = fixture_bytes("store.tmotor.com", "product_mn505-s-kv320_excerpt.html")
    rec = TMOTOR.parse_specs(capture(TM_MN505), page, "motor", "MN505-S KV320", TM_MN505_NAME)
    assert (rec.fields["kv"], rec.fields["io_a"], rec.fields["io_at_v"]) == (320.0, 1.8, 18.0) and "Idle Current（15V）" not in rec.unmapped
    pairs = spec_pairs(page.decode())
    fields, raw = normalise_record(pairs, "motor")
    assert "io_a" not in fields and "io_at_v" not in fields and (raw["Idle Current（18V）"], raw["Idle Current（15V）"]) == ("1.8A", "2.0A")
    assert derive_fields("motor", fields, raw, None, pairs).left_out["io_a"] == (
        "io_a left out: the page's line 'Idle Current（18V）: 1.8A' gives io_a 1.8, the page's line 'Idle Current（15V）: 2.0A' gives io_a 2, which "
        "disagree; none is picked")


def test_a_combo_sets_currents_are_read_for_their_windows_on_the_saved_air_gear_355_page():
    """E3 on the saved T-Motor Air Gear 355 combo set through the T-Motor adapter: the motor's table prints 'Peak Current(180s): 15A',
    a sustained rating, and the ESC's 'Peak Current(10s): 30A', a burst. The 180 s figure is the motor's rated maximum and never the
    burst (it filled burst_current_a, which the last line read then overwrote); the 10 s figure is the burst. The propeller's 'Weight
    (Single Propeller): 3.36g' is no weight of the combo (the record filed 3.36 g as its mass) and stays raw (review 3, P5's M19)."""
    page = fixture_bytes("store.tmotor.com", "product_air-gear-355-combo-set_excerpt.html")
    assert "<td>Peak Current(180s)</td><td>15A</td>" in page.decode() and "<td>Peak Current(10s)</td><td>30A</td>" in page.decode()
    rec = TMOTOR.parse_specs(capture(TM_AIRGEAR), page, "powertrain", "AWD11010040", TM_AIRGEAR_NAME)
    assert (rec.fields["max_current_a"], rec.fields["burst_current_a"]) == (15.0, 30.0)
    assert rec.unmapped["Weight (Single Propeller)"] == "3.36g" and rec.fields.get("mass_g") != 3.36
    assert normalise_record({"Weight (Single Propeller)": "3.36g"}, "powertrain") == ({}, {"Weight (Single Propeller)": "3.36g"})


def test_the_processor_is_the_mcu_line_on_the_saved_speedybee_f405_v5_stack_page():
    """E2 on the saved SpeedyBee F405 V5 stack through the SpeedyBee adapter: the flight controller's table prints 'MCU: STM32F405' and,
    further down, 'MCU & Gyro Power: Independent LDO', the supply of the processor and the gyro. The processor is STM32F405 (the record
    filed 'Independent LDO', the last line read) and the supply line stays raw. The same table names its six UARTs ('UART1 (Bluetooth);
    ... UART6 (receiver pads + rear SH1.0-4-pin)', read as 1 before), and the ESC's table prints 'Continuous Current: 55A (per channel) /
    220A (4-in-1)', a channel's 55 A."""
    page = fixture_bytes("speedybee.com", "product_speedybee-f405-v5-55a-stack_excerpt.html")
    assert "<td>MCU &amp; Gyro Power</td>" in page.decode()
    rec = SPEEDYBEE.parse_specs(capture(SB_F405_STACK), page, "stack", "F405-V5-55A-STACK", SB_F405_STACK_NAME)
    assert rec.fields["mcu"] == "STM32F405" and rec.unmapped["MCU & Gyro Power"] == "Independent LDO"
    assert rec.fields["uarts"] == 6 and rec.fields["cont_current_a"] == 55.0


def test_no_adapter_or_sheet_reader_caps_a_figure_at_a_number_of_digits():
    """E1 (CLAUDE.md section 2: no caps on anything): the adapters' and the sheet readers' own patterns read each figure whole, as the
    shared normaliser does (CAT-047): an HQProp size code ('120X40X3' names a propeller and is its MPN), Matek's line counts ('100 x
    UARTs', '128 x PWM outputs', '100 x CAN') and cell range ('2~100S LiPo'), ISDT's LiPo range and channel multiplier, T-Motor's KV and
    propeller names, KDE's performance sheet ('120.5" x 40' was read as 20.5 in; a voltage and a cell count of three digits) and
    MotoCalc's cell count. The inputs are synthetic (tests/fixtures/ingest/normaliser_forms.json); the saved pages read as before (each
    adapter's suite)."""
    u = FORMS["uncapped_reader_inputs"]
    assert HQPROP.mpn_of(u["hqprop_title"]) == "120X40X3" and HQPROP.category_of(title=u["hqprop_title"]) == "propeller"
    rec = CandidateRecord("flight_controller", "Matek", "SAMPLE", "SAMPLE")
    MATEK._flight_controller(rec, u["matek_lines"])
    assert {k: rec.fields[k] for k in ("uarts", "motor_outputs", "can_ports")} == {"uarts": 100, "motor_outputs": 128, "can_ports": 100}
    cells = CandidateRecord("flight_controller", "Matek", "SAMPLE", "SAMPLE")
    MATEK._cells(cells, dict([u["matek_cells"]]), "flight_controller")
    assert (cells.fields["cells_min"], cells.fields["cells_max"]) == (2, 100)
    assert lipo_cells_max(u["isdt_cells"]) == 100 and channels_of(u["isdt_channels"]) == 100
    assert [TMOTOR.mpn_of(t) for t in u["tmotor_titles"]] == ["MN1005 KV11000", "120x40"]
    tables, _ = parse_kde_performance("\n".join(u["kde_sheet"]))
    assert [(t["prop_diameter_in"], t["prop_pitch_in"], t["voltage_v"]) for t in tables] == [(120.5, 40.0, 100.8)]
    assert VOLT.search("SAMPLE- 100.8V [24S]").group(1) == "100.8" and CELLS.search("SAMPLE- 100.8V [24S]").group(1) == "24"
    assert motor_identity(u["mqtb_name"], ("T-Motor",))["cells"] == 100
    # round 4's E2: Happymodel's title KVs, T-Motor's ESC names and HQProp's Ethix codes, each figure whole
    assert title_kvs(u["happymodel_title"]) == [19000, 25000, 100000] and title_kvs("Happymodel EX1103 KV6000 7000 8000 12000 2-4S") == [6000, 7000, 8000, 12000]
    assert TMOTOR.mpn_of(u["tmotor_esc_title"]) == "AT 1000A 6S" and TMOTOR.mpn_of("mn1005-v2-motor-antigravity-type.html") is None  # a version mark is no ESC
    assert HQPROP.mpn_of(u["hqprop_ethix_title"]) == "ETHIX-P123"


def test_an_unread_propeller_line_leaves_no_range_on_the_saved_mn4112_page():
    """Review 4, P1 on the saved T-Motor MN4112 page through the T-Motor adapter: 'Propeller Recommendation: P15 17"/T16*8"' prints
    propeller sizes the reader cannot read whole, so the fixed-wing table's 'Propeller: T16*8"' states no range alone (the record filed
    16 to 16 in, which would refuse the P15 and P17 the page recommends). Each KV row opens its block (CAT-040): the KV320 record, from
    `parse_many`, files neither prop_min_in nor prop_max_in, keeps both lines raw and names them: the recommendation it cannot read whole,
    and the KV320 recommendation tables' four 'Propeller' lines (T16*8", P15*5", P16*5.4", P17*5.8"), which read differently. The one
    record `parse_specs` gives, whose name states no KV, is held."""
    page = fixture_bytes("store.tmotor.com", "product_mn4112-motor-navigator-type_excerpt.html")
    assert is_held(TMOTOR.parse_specs(capture(TM_MN4112), page, "motor", "T-MOTOR001204", TM_MN4112_NAME)).startswith("the page lists KV variants 320, 420")
    rec = TMOTOR.parse_many(capture(TM_MN4112), page, "motor", "T-MOTOR001204", TM_MN4112_NAME)[0]
    assert "prop_min_in" not in rec.fields and "prop_max_in" not in rec.fields and rec.fields["kv"] == 320.0
    assert (rec.unmapped["Propeller Recommendation"], rec.unmapped["Propeller"]) == ('P15 17"/T16*8"', 'T16*8"')
    assert "prop_range left out: 'Propeller Recommendation: P15 17\"/T16*8\"' prints propeller sizes the reader cannot read whole" in rec.notes
    assert ("kept raw: 'Propeller: T16*8\"' and 'Propeller: P15*5\"' and 'Propeller: P16*5.4\"' and 'Propeller: P17*5.8\"' read as prop_min_in with "
            "different values, so none is typed") in rec.notes


def test_a_name_that_names_another_kv_than_the_page_holds_the_record_on_the_saved_u8_lite_l_page():
    """The saved T-Motor U8 Lite L KV110 page: its title and heading name KV110 and its specification table prints a KV 95 table, then a
    KV 110 table (it filed KV 95 under the name 'U8LITE L KV110'). Each KV row opens its table's block (CAT-040): the record the name
    files reads the KV 110 table and is not held, and a name naming KV95 reads the other. A name naming a KV the page does not list holds
    the record with both sides named; on a page of one KV, a name naming another holds it with both figures (`kv_name_conflict`: the
    saved U8II Pro page, KV 100, under a constructed name naming KV120)."""
    page = fixture_bytes("store.tmotor.com", "product_u8lite-l-kv110-u-efficiency_excerpt.html")
    rec = TMOTOR.parse_specs(capture(TM_U8LITE_L), page, "motor", "U8LITE L KV110", None)
    assert rec.fields["kv"] == 110.0 and not is_held(rec)
    agreed = TMOTOR.parse_specs(capture(TM_U8LITE_L), page, "motor", "U8LITE L KV95", None)  # constructed: a name that names the other table's KV
    assert agreed.fields["kv"] == 95.0 and not is_held(agreed)
    other = TMOTOR.parse_specs(capture(TM_U8LITE_L), page, "motor", "U8LITE L KV100", None)  # constructed: a KV the page does not list
    assert is_held(other) == "the page lists KV variants 95, 110; the name 'U8LITE L KV100' states KV 100, which none of them is"
    one = TMOTOR.parse_specs(capture("https://store.tmotor.com/goods.php?id=1197"), fixture_bytes("store.tmotor.com", "product_u8ii_pro_excerpt.html"), "motor",
                             "U8II Pro KV120")
    assert one.fields["kv"] == 100.0 and is_held(one) == (
        "the name 'T-Motor U8II Pro KV120' names 120KV and the page states KV 100: the record names one motor, and which one the two figures "
        "describe is not told")


def test_a_name_that_names_several_kvs_holds_no_record_on_the_saved_u7_page():
    """Review 5, P4: the saved T-Motor U7 page's title names two KVs, 'U7  High-Thrust Industrial UAV / Drone Motor | KV280-KV490', and
    its specification lists KV 280, 420 and 490, each in its own block. A name that names several KVs names no one motor to set against
    the page's (`kv_name_conflict`), so the page gives one record per KV variant (CAT-040), none held; one record under that name
    alone reads no variant and is held."""
    page = fixture_bytes("store.tmotor.com", "product_tmotor-u7-v2-motor-u-power_excerpt.html")
    named = TMOTOR.name_from_page(page.decode("utf-8"), TM_U7)
    assert (named["mpn"], named["title"]) == ("U7 High-Thrust Industrial UAV / Drone Motor | KV280", "U7 High-Thrust Industrial UAV / Drone Motor | KV280-KV490")
    recs = TMOTOR.parse_many(capture(TM_U7), page, "motor", named["mpn"], named["title"])
    assert [(r.fields["kv"], is_held(r)) for r in recs] == [(280.0, None), (420.0, None), (490.0, None)]
    alone = TMOTOR.parse_specs(capture(TM_U7), page, "motor", named["mpn"], named["title"])
    assert is_held(alone).startswith("the page lists KV variants 280, 420, 490; the name ")
    assert kv_name_conflict(280.0, named["title"]) is None and kv_name_conflict(280.0, "U7   Power Type UAV Motor KV490") is not None  # its heading names one


def test_a_kv_variant_is_checked_by_its_own_name_never_the_title_it_was_cut_from():
    """Review 5 (latent): on the saved XING2 2207 page under a title that names one of its two KVs ('iFlight XING2 2207 1855KV FPV
    Motor', synthetic: the page's own title names none), the 2755KV variant was held as naming another motor, its name check read the
    page's title. Each variant is checked by its own name, which names its own KV, and neither is held."""
    page = fixture_bytes("shop.iflight.com", "product_xing2-2207_excerpt.html")
    title = FORMS["kv_variant_title"]
    recs = IFLIGHT.parse_many(capture(XING), page, "motor", "XING2 2207", title)
    assert [(r.mpn, r.fields["kv"]) for r in recs] == [("XING2 2207 1855KV", 1855.0), ("XING2 2207 2755KV", 2755.0)]
    assert [r.name for r in recs] == [f"{title} 1855KV", f"{title} 2755KV"] and [is_held(r) for r in recs] == [None, None]
