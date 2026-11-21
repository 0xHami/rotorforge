"""Package html-layouts (CAT-025, CAT-032, the html_tables share of CAT-028, CAT-040) through the adapters on saved pages. HQProp's spec
lines separated by <br> inside a <div>, each typed as the page states it under a propeller field or kept raw, a slash-listed shaft never
one figure, the site header's definition lists and the one-line <div>s of the page's layout (currency pop-up, breadcrumb, rating) no
pairs, a race gate no part; iFlight's question-form help text, stock line, coupon dialog and footer no pairs, and the lines that list a
value per KV kept raw and named; KDE's weight written over two lines, Jumper's specification items written as headings and
Lumenier's key over a nested list of one line read as one statement each; SpeedyBee's versions in a nested table no value, its
unclosed banner no chrome; EMAX's one candidate per KV with its load-test section's facts and propeller-named tables (parse_many, and through
jobs.refresh_specs on the fake session) and its one-record view without the KV sections, the shop's variant picker never read as a
specification line, the product code and stock printed for the variant the page has selected carried by that variant alone (on a
sold-out page too, whose variants only the storefront's analytics line lists), a load-test section tying its tables to its KV on the
bare engine path, and two windings sold on two pages filed as two parts; the PX4 board page whose nested lists give no cell range or
no-load current; and the T-Motor store pages of the 2026-11-07 crawl (CAT-040): one candidate per KV variant with its own rows and sweeps, one table per sweep, the volts the page
prints, every row read as the browser lays the table out, the KV a row or the name states, no KV from a matching guide, no part's
weight as a combo's mass and no line of the store's footer. The pages behind the second review: T-Motor's MN4004 item rows naming each KV by a bare
figure, a key a page states twice with different readings (EMAX's ECO 2207 and ECO II 6218, SpeedyBee's and iFlight's stacks) typed from neither, PX4's
headings over nested lists, ISDT's keys wrapped for a narrow screen, TBS's break before a key, iFlight's Q&A reply, Happymodel's names listing several KVs,
KDE's values of zero-width characters, and EMAX's KV rows on a page that lists no variant. The engine-level cases are in tests/test_html_layouts.py. No test
opens the network (the conftest blocks sockets)."""
from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime

from bs4 import BeautifulSoup

from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.catalog.ingest.html_tables import page_variants, parse_component_page, spec_pairs
from rotorforge_engine.catalog.ingest.normalise import normalise_record
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema import Derivation, PublisherClass, parse_component
from rotorforge_scrape import jobs
from rotorforge_scrape.adapters.databases import PX4
from rotorforge_scrape.adapters.manufacturers.emax import EMAX, io_voltage, shop_page
from rotorforge_scrape.adapters.manufacturers.happymodel import HAPPYMODEL
from rotorforge_scrape.adapters.manufacturers.hqprop import HQPROP
from rotorforge_scrape.adapters.manufacturers.iflight import IFLIGHT
from rotorforge_scrape.adapters.manufacturers.jumper import JUMPER
from rotorforge_scrape.adapters.manufacturers.kde import KDE
from rotorforge_scrape.adapters.manufacturers.lumenier import LUMENIER
from rotorforge_scrape.adapters.manufacturers.speedybee import SPEEDYBEE
from rotorforge_scrape.adapters.manufacturers.tmotor import TMOTOR
from rotorforge_scrape.frontier import Frontier

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 10, 10, 23, 0, tzinfo=UTC)
HQ_ETHIX = "https://hqprop.com/ethix-p2-pickle-prop-2cw2ccw-poly-carbonate-p0459.html"
IFLIGHT_PRODUCT = "https://shop.iflight.com/xing2-2207-4s-6s-fpv-motor-unibell-pro1464"
EMAX_PRODUCT = "https://shop.emaxmodel.com/products/emax-ecoii-3210-800kv-900kv-1050kv-1200kv-brushless-drone-motor-for-8-10inch-fpv-rc-drone"
EMAX_PJ1 = "https://shop.emaxmodel.com/products.json?limit=250&page=1"
EMAX_TITLE = "EMAX ECOII 3210 800KV 900KV 1050KV 1200KV Brushless Drone Motor for 8-"
PX_BOARD = "https://docs.px4.io/main/en/flight_controller/pixhawk6c.html"


def capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 10, 10), content_type="text/html", sha256="0" * 64, path="/tmp/x.html")


# ---------------------------------------------------------------- HQProp (UEESHOP): 'Key: value' lines split at <br> in a <div> (CAT-025)


def stated_or_raw(rec, pairs: dict[str, str], stated: dict[str, tuple[str, object]]) -> None:
    """Each spec line is typed as the page states it under the propeller field for it, or kept raw as printed: exactly one of the two
    (the propeller synonyms that type these lines are CAT-027's)."""
    for line, (field, value) in stated.items():
        assert (rec.fields.get(field) == value) != (rec.unmapped.get(line) == pairs[line]), line
    assert set(rec.fields) <= {f for f, _ in stated.values()} and not {"prop_min_in", "prop_max_in", "shaft_mm", "mass_g"} & set(rec.fields)


def test_hqprop_parse_specs_reads_the_br_separated_spec_lines():
    """CAT-025 on the saved Ethix P2 page: the specification is 'Key: value' lines separated by <br> inside `<div class="desc
    editor_txt">` (UEESHOP). `spec_pairs` reads the eight spec lines and the 'Adaptor Rings' line; the lines without a colon (the pack
    contents) are no pairs. A line never becomes a motor's field or the part's base mass: the normaliser's shared synonyms read
    'Propeller Diameter' as a motor's propeller range, 'Shaft' as a motor's shaft and 'Weight' as the base mass, so without the
    propeller synonyms those lines stay raw and the notes name each one."""
    html = fixture_text("hqprop.com", "product_ethix-p2_excerpt.html")
    assert "Propeller Diameter: 5.1 inch" in html and "Blades : 3" in html and "Weight :3.8g" in html and "EthixP2-PK-PC" in html
    pairs = spec_pairs(html)
    assert pairs == {"Propeller Diameter": "5.1 inch", "Pitch": "2.9", "Blades": "3", "Material": "Poly Carbonate", "Weight": "3.8g", "Hub Diameter": "12.3mm",
                     "Hub Thickness": "6.3mm", "Shaft": "5mm", "Adaptor Rings": "NO"}
    rec = HQPROP.parse_specs(capture(HQ_ETHIX), html.encode(), "propeller", "ETHIX-P2", "Ethix P2 Pickle Prop")
    assert rec.brand == "HQProp" and rec.source.publisher == "HQProp" and rec.mpn == "EthixP2-PK-PC" and rec.derivation.value == "parsed_html"  # the model number
    stated_or_raw(rec, pairs, {"Propeller Diameter": ("diameter_in", 5.1), "Pitch": ("pitch_in", 2.9), "Blades": ("blades", 3),
                               "Material": ("material", "Poly Carbonate"), "Weight": ("mass_g_each", 3.8), "Shaft": ("bore_mm", 5.0)})
    assert {k: rec.unmapped[k] for k in ("Hub Diameter", "Hub Thickness", "Adaptor Rings")} == {"Hub Diameter": "12.3mm", "Hub Thickness": "6.3mm", "Adaptor Rings": "NO"}
    for line in rec.unmapped:  # a line the normaliser would type but the record keeps raw is named in the notes
        assert not normalise_record({line: pairs[line]}, "propeller")[0] or any(n.startswith(f"kept raw: '{line}") for n in rec.notes), line
    assert "read by the engine's spec_pairs" in HQPROP.note and "CAT-027" in HQPROP.note


def test_hqprop_slash_listed_shaft_is_never_one_figure():
    """The saved T3.5X2.2 page (2026-11-07) states 'Shaft :2/1.5/2mm', the bores of the set; the shared synonyms alone read it as a 2 mm
    shaft, a single value the page never states. The record never types a bore or shaft from it and keeps the line raw; when the
    normaliser reads the line as one figure, `typed_fields` refuses it for its alternatives and says so. The site header's definition
    lists, a sign-in link over an empty <dd> and a currency switch with no term over 'USD', are no pairs: a definition needs a term and
    a description (every saved HQProp page carried {'Sign In or Join Free': '', '': 'USD'} in its raw pairs). Nor are the one-line
    <div>s of the page's layout, each standing alone: the currency pop-up ('Choose Currency: USD'), the breadcrumb ('Your position:
    Home / MultiRotor Prop / 3.5"') and the review box ('Average rating: 5.0'), read from every one of the 328 saved pages before."""
    html = fixture_text("hqprop.com", "product_t35x22grey_excerpt.html")
    assert 'class="SignInButton FontColor">Sign In</a>' in html and 'data="USD">USD</a>' in html
    assert '<span class="pop_currency_title">Choose Currency:</span>' in html and '<div id="location" class="themes_subtitle">Your position: <a href="/">Home</a>' in html
    assert '<span class="tit">Average rating:</span>' in html
    pairs = spec_pairs(html)
    assert pairs["Shaft"] == "2/1.5/2mm" and pairs["Propeller Diameter"] == "3.5 inch" and pairs["Weight"] == "1.1g" and len(pairs) == 9
    assert not {"", "Sign In or Join Free", "Choose Currency", "Your position", "Average rating"} & set(pairs) and "USD" not in pairs.values()
    rec = HQPROP.parse_specs(capture("https://hqprop.com/hqprop-t35x22grey-2cw2ccw-poly-carbonate-p0359.html"), html.encode(), "propeller", "T3.5X2.2", "HQProp T3.5X2.2 Grey")
    assert rec.unmapped["Shaft"] == "2/1.5/2mm" and not {"bore_mm", "shaft_mm"} & set(rec.fields) and not {"", "Sign In or Join Free"} & set(rec.unmapped)
    single = normalise_record({"Shaft": pairs["Shaft"]}, "propeller")[0]  # the line read alone; under the shared synonyms a 2 mm shaft
    assert not single or "kept raw: 'Shaft: 2/1.5/2mm' lists alternatives, not one figure" in rec.notes
    stated_or_raw(rec, pairs, {"Propeller Diameter": ("diameter_in", 3.5), "Pitch": ("pitch_in", 2.2), "Blades": ("blades", 2),
                               "Material": ("material", "Poly Carbonate"), "Weight": ("mass_g_each", 1.1)})
    assert HQPROP.mpn_of("HQProp T3.5X2.2 Grey（2CW+2CCW)-Poly Carbonate") == "T3.5X2.2"


def test_hqprop_race_gate_is_no_part():
    """A race gate's '5x5' reads like a propeller size code: the product is no aircraft part and is held for a human, so its 'Size: 5x5
    Opening (152.44*152.44cm)' line is never typed as a propeller's."""
    assert HQPROP.category_of(url="https://hqprop.com/drone-race-gate-5x5-p0387-p0387.html", title="Drone Race Gate 5x5") is None
    assert HQPROP.category_of(url=HQ_ETHIX) == "propeller"


# ---------------------------------------------------------------- iFlight: one page for every KV variant


def test_iflight_question_form_help_and_store_chrome_are_no_specification_lines():
    """The saved XING2 2207 capture (2026-10-10): the Q&A tab's question form, not inside a <form>, holds a help block beside the
    <textarea> a shopper types in ('<div class="help-block"><span class="text-danger">Note:</span> HTML is not translated!</div>', on
    585 of the saved iFlight captures). It is that control's help text, no statement of the part, so neither the engine nor the iFlight
    adapter reads a 'Note' pair from it (both read 'Note: HTML is not translated!' before). The page's other chrome gives no pair
    either: the stock line ('Availability: In Stock', a one-line <div> standing alone), the welcome coupon dialog ('Use: Checkout Page
    → ...') and the footer's contact column ('Email:', 'Tel:', 'Address:'). The Specifications block's seventeen <p> lines are read."""
    html = fixture_text("shop.iflight.com", "product_xing2-2207_qa-form_excerpt.html")
    assert '<div class="help-block"><span class="text-danger">Note:</span> HTML is not translated!</div>' in html and '<textarea name="question_question"' in html
    assert '<span class="new_attribute-icon">Availability:</span>' in html and "Use: Checkout Page" in html and "mailto:support@iflight.com" in html
    chrome = {"Note", "Availability", "Use", "Email", "Tel", "Address"}
    pairs = spec_pairs(html)
    assert len(pairs) == 17 and pairs["KV"] == "1855KV / 2755KV" and pairs["Weight(included wire)"] == "31.6g" and pairs["Winding"] == "Single Strand copper winding"
    assert not chrome & set(pairs) and "HTML is not translated!" not in pairs.values()
    rec = IFLIGHT.parse_specs(capture(IFLIGHT_PRODUCT), html.encode(), "motor", "XING2 2207", "XING2 2207 4S 6S FPV Motor")
    assert rec.fields == {"mass_g": 31.6, "mount_patterns": ["16x16"], "shaft_mm": 5.0} and not chrome & set(rec.unmapped)
    assert "HTML is not translated" not in json.dumps(rec.to_component_dict()) and "Checkout Page" not in json.dumps(rec.to_component_dict())


def test_iflight_lines_listing_a_value_per_kv_stay_raw_and_are_named():
    """The saved XING2 2207 page states 'KV: 1855KV / 2755KV' and 'Peak Current: 35.08A / 40.35A', one value per winding: neither is one
    figure of the one record `parse_specs` gives, so both stay raw with their text and the notes name the variants (the normaliser's
    KV split, `normalise.split_kv_variants`); the lines that state one figure are typed. One candidate per KV is `parse_many`'s (CAT-033),
    each typed through the same gates (`typed_fields`)."""
    html = fixture_text("shop.iflight.com", "product_xing2-2207_excerpt.html")
    rec = IFLIGHT.parse_specs(capture(IFLIGHT_PRODUCT), html.encode(), "motor", "XING2 2207", "XING2 2207 4S 6S FPV Motor")
    assert "kv" not in rec.fields and "max_current_a" not in rec.fields and rec.unmapped["KV"] == "1855KV / 2755KV" and rec.unmapped["Peak Current"] == "35.08A / 40.35A"
    assert any(n.startswith("the page lists 2 KV variants (1855KV, 2755KV): their KV and per-KV values stay raw on this one record") for n in rec.notes)
    assert rec.fields["mass_g"] == 31.6 and rec.fields["mount_patterns"] == ["16x16"] and rec.fields["shaft_mm"] == 5
    recs = IFLIGHT.parse_many(capture(IFLIGHT_PRODUCT), html.encode(), "motor", "XING2 2207", "XING2 2207 4S 6S FPV Motor")
    assert [(r.mpn, r.fields["kv"], r.fields["max_current_a"], r.fields["mass_g"]) for r in recs] == [("XING2 2207 1855KV", 1855.0, 35.08, 31.6),
                                                                                                    ("XING2 2207 2755KV", 2755.0, 40.35, 31.6)]


# ---------------------------------------------------------------- EMAX (Shopify): the per-KV table and a load-test section per KV (CAT-032)


def test_emax_one_record_view_reads_the_page_outside_its_kv_sections():
    """The one-record view (`parse_specs`) of the saved ECO II 3210 page reads the page outside its KV load-test sections. It picks no KV
    (the 'By KV option' rows stay raw), so the 800KV section's tables and facts are not filed on it and give it no maximum current; a
    note names what was left out. 'Prop shaft: M5' stays raw. One candidate per KV is `parse_many`'s (the next test)."""
    html = fixture_text("shop.emaxmodel.com", "product_ecoii-3210_excerpt.html")
    rec = EMAX.parse_specs(capture(EMAX_PRODUCT), html.encode(), "motor", "ECOII-3210")
    assert rec.fields == {"mass_g": 99.0, "mount_patterns": ["19x19"], "mount_screw": "M3"} and rec.thrust_tables == []
    assert rec.notes == ["load-test sections of 800KV not read (2 thrust table(s)): this one record carries no KV to give them; parse_many gives one candidate per KV"]
    assert not any(k.startswith(("Peak current", "Max power")) for k in rec.unmapped) and rec.unmapped["Prop shaft"] == "M5, clockwise thread"


def test_emax_shop_page_gives_one_candidate_per_kv_with_its_own_section():
    """CAT-032 on the saved ECO II 3210 page: the 'Shared mechanical specification' table feeds every variant, each 'By KV option' row
    (its key is the KV) becomes one candidate with its own cells, propeller range, Rm and Io at 10 V, and the KV's <details> load-test
    section adds its stated peak current and max power and its tables, the propeller of each named in the <h3> above it. 'Prop shaft:
    M5' stays raw (a thread, not a propeller size). A section that states no peak current gives its variant the largest current its own
    tables show, filed as computed. A KV or a voltage takes any number of digits."""
    a = EMAX
    html = fixture_text("shop.emaxmodel.com", "product_ecoii-3210_excerpt.html")
    cands = a.parse_many(capture(EMAX_PRODUCT), html.encode(), "motor", "ECOII-3210", EMAX_TITLE)
    assert [c.mpn for c in cands] == ["ECOII-3210-800KV", "ECOII-3210-900KV", "ECOII-3210-1050KV", "ECOII-3210-1200KV"] and len({c.component_id() for c in cands}) == 4
    assert [c.name for c in cands][:2] == ["EMAX ECOII-3210 800KV", "EMAX ECOII-3210 900KV"] and len({c.source.id for c in cands}) == 1
    by_kv = {c.fields["kv"]: c for c in cands}
    assert set(by_kv) == {800, 900, 1050, 1200} and all(c.brand == "EMAX" and c.category == "motor" and c.derivation.value == "parsed_html" for c in cands)
    for c in cands:
        assert c.fields["mass_g"] == 99.0 and c.fields["mount_patterns"] == ["19x19"] and c.fields["mount_screw"] == "M3" and c.fields["io_at_v"] == 10
        assert c.unmapped["Prop shaft"] == "M5, clockwise thread" and c.unmapped["Bearing shaft"] == "6mm" and not any(k.endswith("KV") for k in c.unmapped)
    v800, v900, v1050, v1200 = (by_kv[k] for k in (800, 900, 1050, 1200))

    def envelope(c):
        return c.fields["cells_min"], c.fields["cells_max"], c.fields["prop_min_in"], c.fields["prop_max_in"], round(c.fields["rm_ohm"], 3), c.fields["io_a"]
    assert [envelope(c) for c in (v800, v900, v1050, v1200)] == [(6, 8, 8.0, 10.0, 0.058, 1.5), (6, 8, 8.0, 9.0, 0.052, 1.6), (6, 6, 8.0, 9.0, 0.041, 1.9),
                                                                   (6, 6, 8.0, 8.0, 0.035, 2.4)]
    # the excerpt keeps the 800KV section (its facts and the first two of the page's eighteen tables); the other variants have none on this capture
    assert v800.fields["max_current_a"] == 59.4 and v800.fields["max_power_w"] == 1449.0 and any("added max_current_a, max_power_w" in n for n in v800.notes)
    assert v800.field_derivation == {}  # every value stated on the page: parsed_html throughout
    assert all(c.thrust_tables == [] and "max_current_a" not in c.fields and "max_power_w" not in c.fields for c in (v900, v1050, v1200))
    assert all(any("no load-test section" in n for n in c.notes) for c in (v900, v1050, v1200))
    hq, gf = v800.thrust_tables
    assert (hq["prop_diameter_in"], hq["prop_pitch_in"], hq["prop_blades"], hq["prop_name"]) == (8.0, 4.5, 3, "HQ8045 3-blade propeller")
    assert (gf["prop_diameter_in"], gf["prop_pitch_in"], gf["prop_blades"], gf["prop_name"]) == (8.0, 4.0, 3, "GF8040 3-blade propeller")
    # one sweep each, at the lowest voltage its rows state (the full-throttle row); every point keeps its own voltage
    assert hq["voltage_v"] == 31.4 and [p["voltage_v"] for p in hq["points"]] == [32, 32, 31.9, 31.9, 31.8, 31.7, 31.6, 31.4]
    assert hq["points"][-1] == {"voltage_v": 31.4, "current_a": 56.86, "thrust_g": 3864, "power_w": 1785.4, "efficiency_g_w": 2.16, "rpm": 18452, "throttle_pct": 100}
    assert gf["voltage_v"] == 31.5 and len(gf["points"]) == 8 and (gf["points"][-1]["voltage_v"], gf["points"][-1]["thrust_g"]) == (31.5, 3813)
    comp = parse_component({k: v for k, v in v800.to_component_dict().items() if k != "capture"})
    assert comp.kv == 800 and comp.cells_max == 8 and comp.io_at_v == 10 and comp.max_current_a == 59.4 and [t.prop_name for t in comp.thrust_tables] == [hq["prop_name"], gf["prop_name"]]
    assert set(comp.provenance) == set(v800.fields) | {"thrust_tables"} and comp.is_sourced({v800.source.id: PublisherClass.MANUFACTURER})
    assert not validate_all([comp]).errors(comp.id), [f.detail for f in validate_all([comp]).errors(comp.id)]
    # a section that states no peak current: the variant takes the largest current its own tables show, filed as computed and named in its notes
    plain = a.parse_many(capture(EMAX_PRODUCT), html.replace("Peak current (spec)", "Peak torque").encode(), "motor", "ECOII-3210", EMAX_TITLE)[0]
    assert plain.fields["max_current_a"] == 56.86 and plain.unmapped["Peak torque"] == "59.4A" and plain.field_derivation == {"max_current_a": Derivation.COMPUTED}
    assert "max_current_a 56.86 A computed: the largest current in the 800KV thrust tables (no maximum current stated)" in plain.notes
    prov = plain.to_component_dict()["provenance"]
    assert prov["max_current_a"]["derivation"] == "computed" and prov["max_power_w"]["derivation"] == prov["kv"]["derivation"] == "parsed_html"
    # no figure is too long or too short: a heavy-lift winding below 100 KV is a variant whose <summary> heads its section (the saved page with its
    # 800KV relabelled 90KV), and an idle current stated at 100 V or more keeps its voltage
    low = a.parse_many(capture(EMAX_PRODUCT), html.replace("800KV", "90KV").encode(), "motor", "ECOII-3210", EMAX_TITLE)
    assert [(c.mpn, c.fields["kv"], len(c.thrust_tables)) for c in low] == [("ECOII-3210-90KV", 90, 2), ("ECOII-3210-900KV", 900, 0), ("ECOII-3210-1050KV", 1050, 0),
                                                                             ("ECOII-3210-1200KV", 1200, 0)]
    assert io_voltage({"No Load Current": "0.4A idle at 120V"}) == 120.0 and io_voltage({"No Load Current": "1.5A @ 10V"}) == 10.0
    # a page that is not a motor, or has no 'By KV option' table, is the one record parse_specs gives (its content: the test above)
    assert [c.mpn for c in a.parse_many(capture(EMAX_PRODUCT), html.encode(), "propeller", "X")] == ["X"]
    no_rows = html.replace("KV</th>", "</th>").encode()
    [one] = a.parse_many(capture(EMAX_PRODUCT), no_rows, "motor", "ECOII-3210")
    view = a.parse_specs(capture(EMAX_PRODUCT), no_rows, "motor", "ECOII-3210")
    assert (one.mpn, one.fields, one.unmapped, one.thrust_tables, one.notes) == (view.mpn, view.fields, view.unmapped, view.thrust_tables, view.notes)


def test_emax_kv_candidates_through_refresh_specs(tmp_path):
    """CAT-032 through the job: discovery files the shop page from products.json, refresh_specs takes it through parse_many, and the four
    KV candidates land in one candidates file with one source carrying the register row's terms (the other records answer 404 on the
    fake session)."""
    sess = FakeSession()
    sess.add(EMAX_PJ1, 200, fixture_bytes("shop.emaxmodel.com", "products_limit5.json"), "application/json")
    sess.add("https://emaxmodel.com/sitemap.xml", 200, fixture_bytes("emaxmodel.com", "sitemap_excerpt.xml"), "application/xml")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={h: fixture_text(h, "robots.txt") for h in ("shop.emaxmodel.com", "emaxmodel.com")})
    assert jobs.discover("emax", rt=rt)["added"] == 5 + 21  # five shop products from products.json, 21 directory detail pages from the sitemap excerpt
    sess.add(EMAX_PRODUCT, 200, fixture_bytes("shop.emaxmodel.com", "product_ecoii-3210_excerpt.html"))
    rep = jobs.refresh_specs("emax", rt=rt)
    assert rep["fetched"] == 1 and rep["gone"] == 25 and rep["candidates"] == 4 and rep["held"] == [] and rep["errors"] == []
    sources, comps = read_candidates(rep["candidates_file"])
    assert [c["mpn"] for c in comps] == ["ECOII-3210-800KV", "ECOII-3210-900KV", "ECOII-3210-1050KV", "ECOII-3210-1200KV"] and len({c["id"] for c in comps}) == 4
    assert [c["kv"] for c in comps] == [800, 900, 1050, 1200] and all(c["mass_g"] == 99.0 for c in comps)
    assert len(comps[0]["thrust_tables"]) == 2 and "thrust_tables" not in comps[1] and comps[0]["capture"]["url"] == EMAX_PRODUCT
    assert len(sources) == 1 and sources[0].publisher == "EMAX" and sources[0].terms.value == "silent"
    assert all(c["provenance"]["kv"] == {"source_id": sources[0].id, "derivation": "parsed_html", "retrieved_at": sources[0].retrieved_at.isoformat()} for c in comps)


EMAX_2814 = "https://shop.emaxmodel.com/products/emax-ecoii-2814-3-6s-730kv-830kv-brushless-motor-for-rc-drone-fpv-racing"
EMAX_2814_TITLE = "Emax ECOII 2814 3-6S 730KV 830KV Brushless Motor for RC Drone FPV Racing"


def test_emax_variant_picker_is_never_a_specification_line():
    """The saved ECO II 2814 page (2026-11-09): its product form's variant picker is a <label> 'KV:' showing the shopper's current choice
    (730KV) over a <select> offering 730KV and 830KV; the specification and both load tests are pictures. A form control and its caption
    are no specification text, so `spec_pairs` gives no 'KV' pair, and the EMAX `parse_specs` and `parse_many` give no kv, no 'KV' raw
    pair and no note of it (the picker was read as 'KV: 730KV' and filed kv 730, derivation parsed_html, with no note). The title names
    both windings, so the name states no KV either. The page's 'Product Code' and 'Availability' lines are read by the engine as the page
    prints them, but they state the variant the page has selected (730KV: the products.json of 2026-11-07 gives 0101096040 to 730KV and
    0101096041 to 830KV), so the record of both windings carries neither, and a note names each line it leaves out."""
    html = fixture_text("shop.emaxmodel.com", "product_ecoii-2814_excerpt.html")
    assert '<label  for="single-option-selector-0">KV:<span class="option-select-value"' in html and '<option value="830KV">830KV</option>' in html
    assert spec_pairs(html) == {"Product Code": "0101096040", "Availability": "In stock"}
    one = EMAX.parse_specs(capture(EMAX_2814), html.encode(), "motor", "ECOII-2814", EMAX_2814_TITLE)
    (many,) = EMAX.parse_many(capture(EMAX_2814), html.encode(), "motor", "ECOII-2814", EMAX_2814_TITLE)
    picked = shop_page(html).selected  # the excerpt keeps no storefront line: the variants and the selected one come from the variant select
    assert (picked.variants, picked.title, picked.code) == ([("730KV", None), ("830KV", None)], "730KV", "0101096040")
    left = [f"left out: the '{k}' line states the variant the page has selected (730KV; it sells 730KV, 830KV), not this record" for k in ("Product Code", "Availability")]
    for rec in (one, many):
        assert (rec.mpn, rec.fields, rec.unmapped, rec.notes) == ("ECOII-2814", {}, {}, left)
        assert "0101096040" not in json.dumps(rec.to_component_dict())


def test_emax_selected_variant_lines_belong_to_that_variant_only():
    """The shop prints the product code and stock of the variant the page has selected, and its script rewrites both when a shopper
    picks another: on the saved ECO II 3210 page of 2026-11-09, 'Product Code: 0101096182' and 'Availability: In stock' under a picker
    showing 800KV. The storefront's analytics line on the page lists every variant with its SKU, and so does the saved products.json:
    0101096182 is 800KV's alone (900KV is 0101096183, 1050KV 0101096184, 1200KV 0101096185). So `parse_many` gives both lines to the 800KV
    candidate alone; the 900KV, 1050KV and 1200KV candidates carry neither, anywhere in their records, and a note names each line left
    out (every candidate carried 0101096182 before). The one-record view of the page, which is no one variant, carries neither. A page
    that sells one variant (the E3 0702B pages) keeps its lines, and a sold-out page shows its variants in the storefront line alone: the
    tests below."""
    html = fixture_text("shop.emaxmodel.com", "product_ecoii-3210_2026-11-09_excerpt.html")
    assert '<span class="sku" itemprop="sku">0101096182</span>' in html and '<option  selected="selected"  value="48520907718914">800KV</option>' in html
    listed = json.loads(fixture_bytes("shop.emaxmodel.com", "products_limit5.json"))["products"]
    eco = next(p for p in listed if p["handle"] == EMAX_PRODUCT.rsplit("/", 1)[1])
    skus = {"800KV": "0101096182", "900KV": "0101096183", "1050KV": "0101096184", "1200KV": "0101096185"}
    assert {v["title"]: v["sku"] for v in eco["variants"]} == skus
    picked = shop_page(html).selected
    assert (dict(picked.variants), picked.title, picked.code) == (skus, "800KV", "0101096182")  # the variant whose SKU the page prints
    by_kv = {c.fields["kv"]: c for c in EMAX.parse_many(capture(EMAX_PRODUCT), html.encode(), "motor", "ECOII-3210", EMAX_TITLE)}
    assert {k: by_kv[800].unmapped[k] for k in ("Product Code", "Availability")} == {"Product Code": "0101096182", "Availability": "In stock"}
    assert not any(n.startswith("left out: the '") for n in by_kv[800].notes)
    left = [f"left out: the '{k}' line states the variant the page has selected (800KV; it sells 800KV, 900KV, 1050KV, 1200KV), not this record"
            for k in ("Product Code", "Availability")]
    for kv in (900, 1050, 1200):
        rec = by_kv[kv]
        assert not {"Product Code", "Availability"} & set(rec.unmapped) and [n for n in rec.notes if n.startswith("left out: the '")] == left
        assert "0101096182" not in json.dumps(rec.to_component_dict()), kv
    assert by_kv[900].unmapped["Bearing shaft"] == "6mm" and by_kv[900].fields["mass_g"] == by_kv[800].fields["mass_g"] == 99.0  # the shared table is every variant's
    one = EMAX.parse_specs(capture(EMAX_PRODUCT), html.encode(), "motor", "ECOII-3210", EMAX_TITLE)
    assert not {"Product Code", "Availability"} & set(one.unmapped) and one.notes[-2:] == left and "0101096182" not in json.dumps(one.to_component_dict())


EMAX_3220 = "https://shop.emaxmodel.com/products/emax-ecoii-3220-500kv-700kv-1000kv-brushless-drone-motor-for-8-inch-11-inch-fpv-rc-drone-freestyle-parts"
EMAX_3220_TITLE = "EMAX ECOII 3220 500KV/700KV/1000KV Brushless Drone Motor for 8 Inch-11 Inch FPV RC Drone Freestyle Parts"


def test_emax_sold_out_page_shows_its_variants_in_the_storefront_line():
    """The theme leaves the product form out of a sold-out page, so no variant picker shows what it sells: the saved ECO II 3220 page of
    2026-11-09 prints 'Product Code: 0101096173' and 'Availability: Out of stock' with no <select> (485 of the 1,009 saved shop captures
    carry no form, 55 of them of products with several variants). The storefront's analytics line lists the three variants with their
    SKUs, 500KV 0101096173, 700KV 0101096174 and 1000KV 0101096175: the lines state the 500KV variant, so the one record of the page,
    which names three windings, carries neither and a note names each line (read as a page of one variant, it carried 0101096173). A
    record named by that code (an MPN that is EMAX's product code) is that variant's record and keeps both lines."""
    html = fixture_text("shop.emaxmodel.com", "product_ecoii-3220_soldout_excerpt.html")
    assert "product-form" not in html and "<select" not in html and '<span class="sku" itemprop="sku">0101096173</span>' in html
    picked = shop_page(html).selected
    assert (picked.variants, picked.title, picked.code) == ([("500KV", "0101096173"), ("700KV", "0101096174"), ("1000KV", "0101096175")], "500KV", "0101096173")
    left = [f"left out: the '{k}' line states the variant the page has selected (500KV; it sells 500KV, 700KV, 1000KV), not this record" for k in ("Product Code", "Availability")]
    one = EMAX.parse_specs(capture(EMAX_3220), html.encode(), "motor", "ECOII-3220", EMAX_3220_TITLE)
    (many,) = EMAX.parse_many(capture(EMAX_3220), html.encode(), "motor", "ECOII-3220", EMAX_3220_TITLE)
    for rec in (one, many):
        assert (rec.mpn, rec.fields, rec.unmapped, rec.notes) == ("ECOII-3220", {}, {}, left)
        assert "0101096173" not in json.dumps(rec.to_component_dict())
    named = EMAX.parse_specs(capture(EMAX_3220), html.encode(), "motor", "0101096173", EMAX_3220_TITLE)
    assert (named.unmapped, named.notes) == ({"Product Code": "0101096173", "Availability": "Out of stock"}, [])


def test_emax_kv_sections_tie_their_tables_to_their_kv_on_the_bare_engine_path():
    """The saved ECO II 3210 page of 2026-11-09 carries the same picker ('KV:' showing 800KV over the four KVs) and a load-test <details>
    section per KV whose <summary> names it (the excerpt keeps the 800KV and 900KV sections, one table each). The engine ties a table in
    such a section to that KV, as it does a test-table label. Read without the adapter, a record whose name states no KV is held with the
    KVs listed and carries no kv and no table (it took kv 800 from the picker, both sections' tables and a maximum current computed from
    all of them), and a record named 900KV reads the 900KV table only. The adapter's `parse_many` still gives one candidate per KV with
    its own section, the shared fields taking no KV from the picker; its one-record view files no section."""
    html = fixture_text("shop.emaxmodel.com", "product_ecoii-3210_2026-11-09_excerpt.html")
    assert 'KV:<span class="option-select-value" id="option-select-value-product-template-0">800KV</span>' in html and html.count('<details class="lt-kv">') == 2
    assert "KV" not in spec_pairs(html)
    reading = page_variants(html, "motor")
    assert [(v.kv, v.named_by, [(t["voltage_v"], t["prop_name"], len(t["points"])) for t in v.tables]) for v in reading.variants] == [
        (800.0, "the section '800KV'", [(31.4, "HQ8045 3-blade propeller", 8)]), (900.0, "the section '900KV'", [(24.5, "GF9045 3-blade propeller", 8)])]
    notes: list[str] = []
    fields, _, tables = parse_component_page(html, "motor", "EMAX", "ECOII-3210", "EMAX ECOII 3210", notes=notes)
    assert (fields, tables) == ({"mass_g": 99.0, "mount_patterns": ["19x19"], "mount_screw": "M3"}, [])
    assert notes == ["held: the page lists KV variants 800, 900; the name 'EMAX ECOII 3210' states no KV, so no variant is this record's"]
    notes = []
    fields, _, tables = parse_component_page(html, "motor", "EMAX", "ECOII-3210", "EMAX ECOII 3210 900KV", notes=notes)
    assert (fields["kv"], fields["max_current_a"], [t["prop_name"] for t in tables]) == (900.0, 54.9, ["GF9045 3-blade propeller"])
    assert notes[:2] == ["one of 2 KV variants the page lists (KV 800, 900): this record reads KV 900, named by the section '900KV', its own rows and 1 thrust table(s)",
                         "kv 900 from the section '900KV'"]
    cands = EMAX.parse_many(capture(EMAX_PRODUCT), html.encode(), "motor", "ECOII-3210", EMAX_TITLE)
    assert [(c.mpn, c.fields["kv"], c.fields.get("max_current_a"), c.fields.get("max_power_w"), [t["prop_name"] for t in c.thrust_tables]) for c in cands] == [
        ("ECOII-3210-800KV", 800.0, 59.4, 1449.0, ["HQ8045 3-blade propeller"]), ("ECOII-3210-900KV", 900.0, 70.5, 2208.0, ["GF9045 3-blade propeller"]),
        ("ECOII-3210-1050KV", 1050.0, None, None, []), ("ECOII-3210-1200KV", 1200.0, None, None, [])]
    assert all(c.notes[0].startswith("EMAX shop page: shared mechanical table gave mass_g, mount_patterns, mount_screw;") and c.field_derivation == {} for c in cands)
    one = EMAX.parse_specs(capture(EMAX_PRODUCT), html.encode(), "motor", "ECOII-3210", EMAX_TITLE)
    assert (one.mpn, one.fields, one.thrust_tables) == ("ECOII-3210", {"mass_g": 99.0, "mount_patterns": ["19x19"], "mount_screw": "M3"}, [])


def test_emax_two_windings_on_two_pages_are_two_parts():
    """The shop sells the E3 0702B windings on separate pages ('EMAX E3 Series 0702B-30000KV Brushless Motors' and '-27000KV', saved
    2026-11-09), which `mpn_of` named 'E3-0702B' both: each record took kv from its name (the page states none), so promote would have
    merged two motors under one id with a KV conflict. `mpn_of` keeps the one KV a title names, and a frontier entry named before is
    filed under the MPN with its name's KV: two MPNs, two ids, each with its own kv from its name (derivation parsed_html). A title
    naming several KVs keeps the bare code (`parse_many` names the variants), and EMAX's product code stays as it is. Each page sells one
    variant: its storefront analytics line lists one, untitled, with the SKU the page prints as its product code (0101096167 and
    0101096166), so its record keeps the page's product code and stock lines as printed."""
    ids = set()
    for kv, sku, stock in ((30000, "0101096167", "In stock"), (27000, "0101096166", "Out of stock")):
        title, handle = f"EMAX E3 Series 0702B-{kv}KV Brushless Motors", f"emax-e3-series-0702b-{kv}kv-brushless-motors"
        assert EMAX.mpn_of(title, sku, handle) == EMAX.mpn_of(None, None, handle) == f"E3-0702B-{kv}KV"  # the handle reads as the title does
        html = fixture_text("shop.emaxmodel.com", f"product_e3-0702b-{kv}kv_excerpt.html")
        assert title in html and f'"public_title":null,"sku":"{sku}"' in html
        picked = shop_page(html).selected  # the one variant the storefront line lists, the SKU the page prints
        assert (picked.variants, picked.code) == ([(None, sku)], sku)
        for rec in (EMAX.parse_specs(capture(f"https://shop.emaxmodel.com/products/{handle}"), html.encode(), "motor", "E3-0702B", title),
                    *EMAX.parse_many(capture(f"https://shop.emaxmodel.com/products/{handle}"), html.encode(), "motor", "E3-0702B", title)):
            assert (rec.mpn, rec.fields, is_held(rec)) == (f"E3-0702B-{kv}KV", {"kv": float(kv)}, None)
            assert rec.unmapped == {"Product Code": sku, "Availability": stock}
            assert rec.notes == [f"kv {kv} from the product name '{title}': no row or test-table label on the page states a KV"]
            assert rec.to_component_dict()["provenance"]["kv"]["derivation"] == "parsed_html"
            ids.add(rec.component_id())
    assert len(ids) == 2
    assert EMAX.mpn_of(EMAX_TITLE, "0101096182") == "ECOII-3210" and EMAX.mpn_of("EMAX 1S 270mAh HV EM2.0 LiPo Battery", "0112012047") == "0112012047"
    code = EMAX.parse_specs(capture("https://shop.emaxmodel.com/products/emax-e3-series-0702b-30000kv-brushless-motors"),
                            fixture_bytes("shop.emaxmodel.com", "product_e3-0702b-30000kv_excerpt.html"), "motor", "0101096167", "EMAX E3 Series 0702B-30000KV Brushless Motors")
    assert (code.mpn, code.fields) == ("0101096167", {"kv": 30000.0})  # the page's own product code names one product: it stays as it is


# ---------------------------------------------------------------- PX4 board page: nested lists read item by item (CAT-028, the key/value parser's share)


def test_px4_board_page_nested_lists_are_read_item_by_item():
    """CAT-028, the key/value parser's share, on the saved PX4 Pixhawk 6C page: 'Voltage Ratings:' heads a nested list, so it is no pair
    and its items are read one by one; 'IO Processor: STM32F103' keeps its own value (the nested '32 Bit Arm Cortex-M3' line is its own
    item) and is a chip, not a no-load current. So the board candidate (the test above) gets no cell range or io_a and leaves nothing out,
    and its unmapped block keeps each line's own value."""
    html = fixture_text("docs.px4.io", "pixhawk6c_excerpt.html")
    pairs = spec_pairs(html)
    assert "Voltage Ratings" not in pairs and pairs["Max input voltage"] == "6V" and pairs["USB Power Input"] == "4.75~5.25V" and pairs["Servo Rail Input"] == "0~36V"
    assert pairs["FMU Processor"] == "STM32H743" and pairs["IO Processor"] == "STM32F103" and "On-board sensors Accel/Gyro" not in pairs and pairs["Accel/Gyro"] == "ICM-42688-P"
    fields, _ = normalise_record(pairs, "flight_controller")
    assert not {"cells_min", "cells_max", "io_a"} & set(fields) and fields["mass_g"] == 59.3 and fields["dims"] == {"l_mm": 84.8, "w_mm": 44.0, "h_mm": 12.4}
    cand = PX4.parse_specs(capture(PX_BOARD), html.encode(), "flight_controller", "PIXHAWK6C", "Holybro Pixhawk 6C (FMUv6C)")
    assert cand.unmapped["FMU Processor"] == "STM32H743" and cand.unmapped["IO Processor"] == "STM32F103" and cand.unmapped["Max input voltage"] == "6V"
    assert "Voltage Ratings" not in cand.unmapped


# ---------------------------------------------------------------- statements over two lines, a heading as the item, versions in a nested table (CAT-025)


def test_kde_weight_written_over_two_lines_is_one_statement():
    """The saved KDE-CF275-DP page (2026-11-07) writes '<p><strong>Weight</strong>:<br>43.2 g/blade (...)</p>': the key, a <br>, its
    value. Split at the <br>, neither line was a pair and the weight was lost on 24 saved KDE pages; a paragraph whose lines state no pair
    but open with a key and its colon is one statement. A key over a list of its own ('Compatible Propeller Adapters:' over the adapter
    list) is no pair, and the nested 'Note: ...' line is read on its own, never glued to the item's link text ('KDE-DPAHL-ML Note').
    The weight is a blade's, so it is no propeller's mass and stays raw (the normaliser reads a blade's weight as no part's mass,
    `normalise.component_weight`)."""
    html = fixture_text("kdedirect.com", "product_kde-cf275-dp_excerpt.html")
    assert "<p><strong>Weight</strong>:<br>" in html and "<p><strong>Compatible Propeller Adapters</strong>:</p>" in html
    weight = "43.2 g/blade (design is FEA optimized for maximum strength and minimum weight)"
    assert spec_pairs(html) == {"Material": "Carbon-Fiber, 3K Matrix", "Note": "two adapters required for each set of propeller blades (CW and CCW)", "Weight": weight}
    rec = KDE.parse_specs(capture("https://www.kdedirect.com/products/kde-cf275-dp"), html.encode(), "propeller", "KDE-CF275-DP", "KDE-CF275-DP Propeller Blades")
    assert rec.unmapped["Weight"] == weight and not {"mass_g", "mass_g_each"} & set(rec.fields)


def test_jumper_specification_items_written_as_headings_are_read():
    """The saved T20-2 page (2026-11-09) writes each specification line as a heading inside a list item ('<li><h6>Weight: 443g(battery
    not included)</h6></li>'): the item is its heading, so all eleven lines are read, as main read them (a heading inside an item was
    left out as a picker's caption, so the page gave nothing). The Jumper adapter files the handset's weight from it."""
    html = fixture_text("jumper-rc.com", "product_t20-2_excerpt.html")
    assert "<li>\n<h6>Weight: 443g(battery not included)</h6>\n</li>" in html
    pairs = spec_pairs(html)
    assert len(pairs) == 11 and pairs["Weight"] == "443g(battery not included)" and pairs["MCU"] == "STM32F407ZET6"
    assert pairs["SD card"] == "Chip-based internal (officially recommended by EdgeTX)"
    rec = JUMPER.parse_specs(capture("https://www.jumper-rc.com/transmitters/t20-2/"), html.encode(), "radio", "T20", "T20")
    assert rec.fields["mass_g"] == 443.0 and rec.unmapped["MCU"] == "STM32F407ZET6"


def test_lumenier_key_over_a_nested_list_of_one_line_is_one_statement():
    """The saved Lumenier Nav 6000mAh 6S page (2026-11-09) writes 'Charging:' over a nested list of one line ('Use a 6S LiPo setting to
    charge up to 25.2v'). The nested list states no pair of its own, so the item and its line are one statement, as main read it (read
    item by item, 'Charging:' had no value and the line no key)."""
    html = fixture_text("lumenier.com", "product_nav-6000mah-6s-battery_excerpt.html")
    pairs = spec_pairs(html)
    assert pairs["Charging"] == "Use a 6S LiPo setting to charge up to 25.2v" and pairs["Discharge Connector"] == "XT60" and len(pairs) == 10
    rec = LUMENIER.parse_specs(capture("https://www.lumenier.com/products/lumenier-nav-6000mah-6s-21700-amprius-lithium-ion-battery-xt60"), html.encode(),
                               "battery", "NAV-6000-6S", "Lumenier NAV 6000mAh 6S")
    assert rec.unmapped["Charging"] == pairs["Charging"] and rec.fields["connector"] == "XT60"


def test_speedybee_versions_in_a_nested_table_are_no_value_and_an_unclosed_banner_is_no_chrome():
    """The saved Bee25 page (2026-11-09): its Specifications table writes the Model, Receiver and Weight of three versions as a nested
    table in the value cell ('Weight | 122g±2g 124g±2g 124g±2g'). That cell is a grid of its own, so the row is no pair (read whole,
    it typed a weight of 122 g for a page of three versions); the plain rows beside it are read. The theme's banner opens a <div> it
    never closes (line 258), so the parsed banner holds the whole page, the description <article> and the page's footer with it: a
    banner that holds the page's footer is no banner, and the description and the SKU line are read."""
    html = fixture_text("speedybee.com", "product_bee25_excerpt.html")
    assert '<header class="header" role="banner">' in html and '<footer class="footer" role="contentinfo">' in html and "<td>Weight</td>" in html
    soup = BeautifulSoup(html, "lxml")
    assert soup.find("article").find_parent("header") is not None and soup.find("footer").find_parent("header") is not None  # as the saved page parses
    pairs = spec_pairs(html)
    assert not {"Model", "Receiver", "Weight"} & set(pairs) and "122g±2g" not in " ".join(pairs.values())
    assert pairs["Wheelbase"] == "120mm" and pairs["Main Control"] == "STM32F405" and pairs["SKU:"] == "SB-BEE25-O4P-ELRS-V1-N" and len(pairs) == 17
    fields, _, _ = parse_component_page(html, "frame", "SpeedyBee", "BEE25")
    assert "mass_g" not in fields and fields["wheelbase_mm"] == 120.0


# ---------------------------------------------------------------- T-Motor store, the 2026-11-07 crawl (CAT-040)

STORE = "https://store.tmotor.com/product/"


class NoNetwork:
    """A session that fails the test on any use: a reparse reads the capture store and nothing else."""

    def get(self, url, headers=None, timeout=None):
        raise AssertionError(f"a reparse must not request anything; it asked for {url}")


def tmotor(page: str, slug: str, category: str, mpn: str, name: str | None = None) -> list:
    """The T-Motor store adapter's candidates for a saved store page: one per KV variant the page lists (`parse_many`)."""
    return TMOTOR.parse_many(capture(STORE + slug), fixture_bytes("store.tmotor.com", page), category, mpn, name)


def tables_of(rec) -> list[tuple]:
    return [(t["voltage_v"], t["prop_diameter_in"], t["prop_pitch_in"], len(t["points"])) for t in rec.thrust_tables]


def test_tmotor_mn805s_files_one_record_per_kv_each_with_its_one_sweep():
    """CAT-040 on the saved MN805-S KV120 page: it lists KV 120, 150 and 170, each with its own specification table and its own 20-row
    throttle sweep, the row-spanned 'Type' cell naming the variant ('MN805S KV150'). One candidate per variant, named by the page's MPN
    with the variant's KV, each with its own figures and its one sweep as one table at the lowest voltage its rows state, although the
    measured voltage wobbles by hundredths of a volt along the sweep (47.99, 47.98, 48.00 V at 40 to 44 %): the rule that a voltage above
    the row before starts a new sweep split the KV120 sweep into tables of 2, 4, 6, 1 and 7 points. No variant carries another's
    tables (the live run filed the 28 and 26 in sweeps of KV150 and KV170 on the KV120 record). The one-record view reads the variant
    its name states. The store's footer, a contact list on every one of the 235 saved store pages ('Mob: +86-18679051337', 'E-mail:
    onlinesales@tmotor.com', 'Working Time : Mon - Fri 9:00-18:00 UTC+8'), is the page's footer, and the purchase form, which holds the
    quantity a shopper types in, is the shopper's form ('Available points: 270 Points Points reward: 269 Points'): neither is a
    statement of the part, and no record carries their lines (every T-Motor record carried all four before)."""
    html = fixture_text("store.tmotor.com", "product_mn805-s-kv120_excerpt.html")
    assert "<li>E-mail: onlinesales@tmotor.com</li>" in html and "<span>Available points: <em" in html and 'type="number"' in html
    recs = tmotor("product_mn805-s-kv120_excerpt.html", "mn805-s-kv120-motor-navigator-type.html", "motor", "MN805 S KV120")
    assert all(not {"Mob", "E-mail", "Working Time", "Available points"} & set(r.unmapped) for r in recs)
    assert [(r.mpn, r.name, r.fields["kv"], r.fields["mass_g"], r.fields["rm_ohm"], r.fields["io_a"], r.fields["max_current_a"], tables_of(r)) for r in recs] == [
        ("MN805 S KV120", "T-Motor MN805 S KV120", 120.0, 620.0, 0.048, 1.6, 65.0, [(47.89, 30.0, 10.5, 20)]),
        ("MN805 S KV150", "T-Motor MN805 S KV150", 150.0, 625.0, 0.032, 2.2, 75.0, [(47.8, 28.0, 9.2, 20)]),
        ("MN805 S KV170", "T-Motor MN805 S KV170", 170.0, 625.0, 0.028, 2.6, 83.0, [(47.84, 26.0, 8.5, 20)])]
    sweep = recs[0].thrust_tables[0]["points"]
    assert [p["voltage_v"] for p in sweep[:5]] == [47.99, 47.98, 48.0, 47.97, 47.98] and [p["throttle_pct"] for p in sweep[::5]] == [40.0, 50.0, 60.0, 70.0]
    assert sweep[-1] == {"throttle_pct": 100.0, "voltage_v": 47.89, "thrust_g": 14300.0, "current_a": 64.69, "rpm": 4070.0, "power_w": 3098.0}  # 'Effciency (g / W)' as printed: no column read
    assert all((r.fields["cells_min"], r.fields["cells_max"], is_held(r)) == (6, 12, None) for r in recs) and len({r.component_id() for r in recs}) == 3
    assert recs[1].notes[0] == "one of 3 KV variants the page lists (KV 120, 150, 170): this record is KV 150, named by the row 'KV: 150', with its own rows and 1 thrust table(s)"
    one = TMOTOR.parse_specs(capture(STORE + "mn805-s-kv120-motor-navigator-type.html"), fixture_bytes("store.tmotor.com", "product_mn805-s-kv120_excerpt.html"), "motor", "MN805 S KV120")
    assert one.fields["kv"] == 120 and one.fields["mass_g"] == 620 and tables_of(one) == [(47.89, 30.0, 10.5, 20)] and not is_held(one)


def test_tmotor_u8_lite_files_each_kv_and_the_volts_the_page_prints():
    """CAT-040 on the saved U8 Lite KV100 page: four KV variants (85, 100, 150, 190). The record the page is named for files KV 100 with
    the KV100 block (238 g, 170 mΩ, 0.7 A idle, 29.3 A peak, 370 W) and the two sweeps labelled 'U8lite KV100', not the first block's
    KV 85 (the live run filed kv 85 here). Every table sits at the volts its row-spanned voltage cell prints, '12S (48V)' 48 V and
    '6S (24V)' 24 V, never the cell count read as 12 or 6 V."""
    recs = tmotor("product_u8-lite-kv100_excerpt.html", "u8-lite-kv100-u-efficiency.html", "motor", "U8 LITE KV100")
    by_kv = {r.fields["kv"]: r for r in recs}
    assert [r.mpn for r in recs] == ["U8 LITE KV85", "U8 LITE KV100", "U8 LITE KV150", "U8 LITE KV190"] and not any(is_held(r) for r in recs)
    kv100 = by_kv[100.0]
    assert [kv100.fields[f] for f in ("mass_g", "rm_ohm", "io_a", "max_current_a", "max_power_w", "cells_min", "cells_max")] == [238.0, 0.17, 0.7, 29.3, 370.0, 12, 12]
    assert tables_of(kv100) == [(48.0, 27.0, 8.8, 20), (48.0, 28.0, 9.2, 20)] and tables_of(by_kv[85.0]) == [(48.0, 28.0, 9.2, 20), (48.0, 29.0, 9.5, 20)]
    assert tables_of(by_kv[150.0]) == [(24.0, 28.0, 9.2, 20), (24.0, 29.0, 9.5, 20), (24.0, 30.0, 10.5, 20), (48.0, 22.0, 6.6, 20)]
    assert tables_of(by_kv[190.0]) == [(24.0, 28.0, 9.2, 20), (24.0, 29.0, 9.5, 20)]
    assert {p["voltage_v"] for r in recs for t in r.thrust_tables for p in t["points"]} == {48.0, 24.0}
    one = TMOTOR.parse_specs(capture(STORE + "u8-lite-kv100-u-efficiency.html"), fixture_bytes("store.tmotor.com", "product_u8-lite-kv100_excerpt.html"), "motor", "U8 LITE KV100")
    assert one.fields["kv"] == 100 and one.fields["mass_g"] == 238 and tables_of(one) == tables_of(kv100) and not is_held(one)


def test_tmotor_u8_lite_l_kv110_is_kv110():
    """CAT-040 on the saved U8 Lite L KV110 page: it lists KV 95 first, then KV 110. The KV110 record files 110 (the live run filed 95),
    its own block (282 g, 105 mΩ, 0.9 A idle, 45.8 A peak) and the three sweeps labelled 'U8lite L- KV110' at 47 V, their lowest; the
    KV95 record files its own block and its own three sweeps."""
    recs = tmotor("product_u8lite-l-kv110_excerpt.html", "u8lite-l-kv110-u-efficiency.html", "motor", "U8LITE L KV110")
    assert [(r.mpn, r.fields["kv"], r.fields["mass_g"], r.fields["rm_ohm"], r.fields["io_a"], r.fields["max_current_a"], tables_of(r)) for r in recs] == [
        ("U8LITE L KV95", 95.0, 280.0, 0.146, 0.7, 38.0, [(47.0, 29.0, 9.5, 11), (47.0, 30.0, 10.5, 11), (47.0, 32.0, 11.0, 11)]),
        ("U8LITE L KV110", 110.0, 282.0, 0.105, 0.9, 45.8, [(47.0, 28.0, 9.2, 11), (47.0, 29.0, 9.5, 11), (47.0, 30.0, 10.5, 11)])]
    assert [p["voltage_v"] for p in recs[1].thrust_tables[0]["points"]] == [48.0] * 7 + [47.0] * 4


def test_tmotor_u15_ii_reads_every_row_and_files_no_misread_propeller():
    """CAT-040 on the saved U15 II KV80 page: a row-spanned item and propeller hold over 14 rows while the voltage cell opens a new span
    at the eighth (50 V, then 60 V). Read as the browser lays the table out, each of those rows is a data row: the KV80 record files the
    G40x13.1 sweeps at 50 V and 60 V, the KV100 record its G36x11.5 sweep at 60 V and its G40x13.1 sweep at 50 V. The eighth row was
    read as a section row before, its power '1494' as a 1.4 x 9.4 propeller (filed by the live run beside 40 x 13.1 and 36 x 11.5)."""
    recs = tmotor("product_u15-v2-kv80_excerpt.html", "u15-v2-motor-u-power-kv80.html", "motor", "U15 V2 MOTOR U POWER KV80")
    assert [(r.mpn, r.fields["kv"], r.fields["rm_ohm"], r.fields["io_a"], tables_of(r)) for r in recs] == [
        ("U15 V2 MOTOR U POWER KV80", 80.0, 0.017, 3.8, [(50.0, 40.0, 13.1, 7), (60.0, 40.0, 13.1, 7)]),
        ("U15 V2 MOTOR U POWER KV100", 100.0, 0.012, 4.5, [(60.0, 36.0, 11.5, 7), (50.0, 40.0, 13.1, 7)])]
    assert [p["power_w"] for p in recs[0].thrust_tables[1]["points"]] == [1494.0, 1932.0, 2382.0, 2874.0, 4452.0, 5898.0, 8580.0]
    assert min(t["prop_diameter_in"] for r in recs for t in r.thrust_tables) == 36.0
    assert "kv 80 from the row 'Test Item: U15 Ⅱ KV80'" in recs[0].notes


def test_tmotor_kv_from_the_row_naming_the_item_and_the_u15_motor_pages_hold_no_test_table():
    """CAT-040 on the saved P80 III Pin KV100 and U15 L, XL and XXL motor pages, whose KV the normaliser's KV synonyms never read: the
    P80 page states it as 'Test Item: KV100' and 'Test Item: KV120' (two variants, each with its own block and sweeps), the U15 pages as
    'Motor Item: U15L KV43'. A row naming the item by its KV states the KV (derivation parsed_html, the notes name the row), and it
    agrees with the name. Each P80 block prints its resistance as a range ('45-51mΩ'), no one value, so neither record files one and
    the notes say so. The P80 rows on the T-MOTOR MF3016 and MF3218 propellers name no size the page prints, so they are not filed.
    Each U15 motor page holds one specification table and no test table (the tests ran on the combo pages, the powertrain records):
    the records carry no thrust table."""
    recs = tmotor("product_p80-v3-pin-kv100_excerpt.html", "P80-v3-pin-kv100-p-type.html", "motor", "P80 V3 PIN KV100")
    assert [(r.mpn, r.fields["kv"], r.fields["mass_g"], r.fields.get("rm_ohm"), r.fields["max_current_a"], tables_of(r)) for r in recs] == [
        ("P80 V3 PIN KV100", 100.0, 649.0, None, 60.0, [(47.15, 30.0, 10.5, 21), (46.96, 32.0, 11.0, 21)]),
        ("P80 V3 PIN KV120", 120.0, 649.0, None, 70.0, [(46.66, 30.0, 10.5, 21), (46.82, 29.0, 9.5, 21)])]
    assert "kv 100 from the row 'Test Item: KV100'" in recs[0].notes and "kv 120 from the row 'Test Item: KV120'" in recs[1].notes
    assert recs[0].unmapped["Internal Resistance"].startswith("45-51m")
    assert f"rm_ohm left out: the page's line 'Internal Resistance: {recs[0].unmapped['Internal Resistance']}' prints a range, no one value" in recs[0].notes
    assert not any("MF" in (t.get("prop_name") or "") for r in recs for t in r.thrust_tables)
    for page, slug, mpn, name, kv, mass in (
            ("product_u15l-kv43_excerpt.html", "u15l-manned-aircraft-uav-motor.html", "U15L KV43", "U15L KV43 Manned Drone Motor - 63kg Max.Thrust", 43.0, 3600.0),
            ("product_u15xl-kv38_excerpt.html", "u15xl-manned-aircraft-uav-motor.html", "U15XL KV38", "U15XL KV38 Manned Aircraft / UAV Motor - 81kg Max.Thrust", 38.0, 4408.0),
            ("product_u15xxl-kv29_excerpt.html", "u15xxl-manned-aircraft-uav-motor.html", "U15XXL KV29", "U15XXL KV29 Motor for Manned Aircraft & 100kg Heavy-Lift Drone", 29.0, 5130.0)):
        html = fixture_text("store.tmotor.com", page)
        assert html.count("<table") == 1 and "Throttle" not in html and "Motor Item" in html
        (rec,) = tmotor(page, slug, "motor", mpn, name)
        assert (rec.mpn, rec.fields["kv"], rec.fields["mass_g"], rec.fields["cells_max"], rec.thrust_tables, is_held(rec)) == (mpn, kv, mass, 24, [], None)
        assert f"kv {kv:g} from the row 'Motor Item: {mpn}'" in rec.notes and rec.to_component_dict()["provenance"]["kv"]["derivation"] == "parsed_html"


def test_tmotor_matching_guide_names_no_kv_and_the_arm_sets_are_the_variants():
    """CAT-040 on the saved P80-X propulsion page: the matching guide's rows under row-spanned arm-set cells ('KV320 | ALPHA 60A 6S') are
    a grid's rows, never key/value pairs, so no record reads KV 60 from 'ALPHA 60A 6S' (the live run filed kv 60 on this page and on the
    501-X page). The two arm sets the page lists, 'Product Model: P80-XKV100' and 'P80-XKV120', are its variants, each with its own
    figures; a powertrain files no thrust table (the engine reads them for motors)."""
    html = fixture_text("store.tmotor.com", "product_p80-x_excerpt.html")
    assert "ALPHA 60A 6S" in html and not {"KV320", "KV150", "KV100", "KV190"} & set(spec_pairs(html))
    recs = tmotor("product_p80-x_excerpt.html", "p80-x-standard-integrated-propulsion.html", "powertrain", "T-MOTOR000805", "P80-X Professional Agricultural UAV Propulsion Kit")
    assert [(r.mpn, r.name, r.fields["kv"], r.fields["rm_ohm"], r.fields["io_a"], r.fields["max_power_w"], r.thrust_tables) for r in recs] == [
        ("T-MOTOR000805 KV100", "P80-X Professional Agricultural UAV Propulsion Kit KV100", 100.0, 0.051, 1.6, 2200.0, []),
        ("T-MOTOR000805 KV120", "P80-X Professional Agricultural UAV Propulsion Kit KV120", 120.0, 0.041, 2.0, 2800.0, [])]
    assert recs[0].notes[0].endswith("named by the row 'Product Model: P80-XKV100', with its own rows and 0 thrust table(s)")


def test_tmotor_combo_page_files_no_part_weight_as_its_mass():
    """The saved Air Gear 355 combo page: its table states the motor's weight (52±2g) under 'AIR2213-Specifications', the ESC's (21g)
    under 'AIR 20A-Specifications' and one propeller's (3.36g) under 'MF9545-Specifications'. Each is a part's (CAT-056), and a combo's
    own mass is never one part's, so mass_g stays absent with the lines raw and named, where the live crawl's page filed the propeller's
    3.36 g as the combo's mass; the motor's KV stands and the cells are those both parts take (3S-4S and 3-4s, CAT-057)."""
    (rec,) = tmotor("product_air-gear-355_excerpt.html", "air-gear-355-combo-set.html", "powertrain", "AWD11010040", "Air Gear 355 UAV Power Combo Set")
    assert "mass_g" not in rec.fields and (rec.fields["kv"], rec.fields["cells_min"], rec.fields["cells_max"]) == (1000.0, 3, 4)
    assert rec.unmapped["Weight (Incl. Cable)"] == "52±2g" and rec.unmapped["Weight (Single Propeller)"] == "3.36g"
    assert "kept raw: 'Weight (Incl. Cable): 52±2g' is the motor's, in the 'AIR2213-Specifications' block: a powertrain's own mass_g is never one part's" in rec.notes
    assert rec.unmapped["Weight (Incl. Cable) (AIR 20A-Specifications)"] == "21g" and rec.field_derivation["cells_min"].value == "computed"


def test_tmotor_a_name_and_a_page_that_disagree_hold_the_record():
    """CAT-040: a KV the record's name states that the page does not list holds the record with both sides named, never a silent pick:
    the saved U8 Lite page named KV120 (it lists 85, 100, 150, 190), and the saved U8II Pro page (one variant, KV 100) named KV120, held
    at ingest (`normalise.kv_name_conflict`)."""
    (held,) = tmotor("product_u8-lite-kv100_excerpt.html", "u8-lite-kv100-u-efficiency.html", "motor", "U8 LITE KV120")
    assert is_held(held) == "the page lists KV variants 85, 100, 150, 190; the name 'U8 LITE KV120' states KV 120, which none of them is"
    assert held.thrust_tables == [] and "kv" not in held.fields
    one = TMOTOR.parse_specs(capture("https://store.tmotor.com/goods.php?id=1197"), fixture_bytes("store.tmotor.com", "product_u8ii_pro_excerpt.html"), "motor", "U8II Pro KV120")
    assert is_held(one) == ("the name 'T-Motor U8II Pro KV120' names 120KV and the page states KV 100: the record names one motor, and which one the two "
                            "figures describe is not told")


def test_tmotor_reparse_of_a_saved_capture_files_one_candidate_per_variant(tmp_path):
    """CAT-040 through the acquisition job the live run used: `jobs.reparse` reads the saved MN805-S capture from the capture store,
    names it from the frontier entry and files the three KV candidates through the adapter's parse_many, without a request."""
    url = STORE + "mn805-s-kv120-motor-navigator-type.html"
    rt = make_runtime(tmp_path, NoNetwork(), NOW)
    rt.store.save(url, fixture_bytes("store.tmotor.com", "product_mn805-s-kv120_excerpt.html"), "text/html; charset=utf-8", 200, {}, fetched_at=NOW)
    fr = Frontier(rt.settings.frontier_dir, "tmotor")
    fr.add(url, "product", meta={"category": "motor", "mpn": "MN805 S KV120"})
    fr.save()
    rep = jobs.reparse("tmotor", rt=rt)
    assert rep["reparsed"] == 1 and rep["candidates"] == 3 and rep["held"] == [] and rep["errors"] == []
    _, comps = read_candidates(rep["candidates_file"])
    assert [(c["mpn"], c["kv"], [(t["voltage_v"], len(t["points"])) for t in c["thrust_tables"]]) for c in comps] == [
        ("MN805 S KV120", 120, [(47.89, 20)]), ("MN805 S KV150", 150, [(47.8, 20)]), ("MN805 S KV170", 170, [(47.84, 20)])]
    assert all(c["provenance"]["kv"]["derivation"] == "parsed_html" and c["capture"]["url"] == url for c in comps)


# ---------------------------------------------------------------- the saved pages behind the second review's problems (CAT-025, CAT-032, CAT-040)


def test_tmotor_mn4004_item_rows_name_each_kv_by_a_bare_figure():
    """CAT-040 on the saved MN4004 page (2026-11-07): its two spec tables open with 'Test Item | 300' and 'Test Item | 400', bare
    figures, while its test table's labels name 'MN4004 KV300' and 'MN4004 KV400'. Each item row opens the block of the KV a label names,
    so each variant reads its own table: KV300 452 mΩ, 9 A and 216 W, KV400 359 mΩ, 12 A and 300 W (KV400 carried KV300's figures
    before, the two tables falling into the shared rows), each with its own sweeps."""
    html = fixture_text("store.tmotor.com", "product_mn4004-kv300_excerpt.html")
    assert "<td>Test Item</td><td>300</td>" in html and "<td>Test Item</td><td>400</td>" in html and "<p>MN4004</p><p>KV400</p>" in html
    recs = tmotor("product_mn4004-kv300_excerpt.html", "mn4004-kv300-motor-antigravity-type.html", "motor", "MN4004 KV300", "Antigravity MN4004 KV300 UAV Motor")
    got = [(r.mpn, r.fields["kv"], r.fields["rm_ohm"], r.fields["max_current_a"], r.fields["max_power_w"], len(r.thrust_tables)) for r in recs]
    assert got == [("MN4004 KV300", 300.0, 0.452, 9.0, 216.0, 5), ("MN4004 KV400", 400.0, 0.359, 12.0, 300.0, 2)]
    assert recs[1].notes[1] == "kv 400 from the row 'Test Item: 400', a figure a test-table label or section names as KV 400"


def test_emax_a_key_stated_twice_with_different_readings_is_typed_from_neither():
    """The saved ECO 2207 page (2026-11-09) states 'No. of cells: 3-4s 2400KV' and then 'No. of cells: 3-6s 1700KV 1900kv': one line
    per winding of a record that carries no KV, so no cell range is typed (the first was, before) and both are named. The saved
    ECO II 6218 page states each of its two windings' peak current, power, resistance and idle current on a card of its own: none is
    the record's (it carried the 180KV card's)."""
    eco = fixture_text("shop.emaxmodel.com", "product_eco-2207_excerpt.html")
    assert "No. of cells: 3-4s 2400KV</span>" in eco and "No. of cells: 3-6s 1700KV 1900kv\xa0</span>" in eco
    (rec,) = EMAX.parse_many(capture(EMAX_PRODUCT), eco.encode(), "motor", "ECO-2207", "Emax ECO Series 2207 3-6S 1700KV 1900KV 2400KV Brushless Motor for RC Drone FPV Racing")
    assert not {"cells_min", "cells_max", "kv"} & set(rec.fields) and rec.unmapped["No. of cells"] == "3-4s 2400KV"
    assert "kept raw: 'No. of cells: 3-4s 2400KV' and 'No. of cells: 3-6s 1700KV 1900kv' read as cells_max with different values, so none is typed" in rec.notes
    card = fixture_text("shop.emaxmodel.com", "product_ecoii-6218_excerpt.html")
    (six,) = EMAX.parse_many(capture(EMAX_PRODUCT), card.encode(), "motor", "ECOII-6218", "EMAX ECOII 6218 12S 180KV/200KV High Performance Brushless Drone Motor")
    assert not {"max_current_a", "max_power_w", "rm_ohm", "io_a"} & set(six.fields)
    for key, a, b in (("Peak current", "73.7A", "79A"), ("Max power", "3510W", "3765W"), ("Resistance", "42mΩ", "39mΩ"), ("Idle current", "1.3A @ 10V", "1.5A @ 10V")):
        assert any(n.startswith(f"kept raw: '{key}: {a}' and '{key}: {b}' read as ") for n in six.notes), key


def test_stack_pages_file_neither_board_weight_as_the_stack_mass():
    """A stack page states its flight controller's and its ESC's specifications in two blocks, each with its own weight and size: the
    saved SpeedyBee F405 V4 60A stack (2026-11-09) 10.5 g and 23.5 g, the saved iFlight BLITZ F7 stack (2026-11-07) 7.8 g and 15.3 g.
    Neither is the stack's mass, so mass_g and dims stay absent with the lines named (the flight controller's weight was the stack's
    mass before, on a record complete enough to reach a build); the lines the two blocks do not repeat are read. SpeedyBee's tables
    carry no block titles, so the two statements of one key decide; iFlight's titles name each block's part (CAT-056)."""
    spb = SPEEDYBEE.parse_specs(capture("https://www.speedybee.com/speedybee-f405-v4-bls-60a-30x30-fc-esc-stack/"),
                                fixture_bytes("speedybee.com", "product_f405-v4-60a-stack_excerpt.html"), "stack", "F405-V4-BLS-60A-30X30-FC-ESC-STACK")
    assert not {"mass_g", "dims"} & set(spb.fields) and spb.fields["mcu"] == "STM32F405" and spb.fields["cont_current_a"] == 60.0
    assert "kept raw: 'Weight: 10.5g' and 'Weight: 23.5g' read as mass_g with different values, so none is typed" in spb.notes
    assert ("kept raw: 'Dimension: 41.6(L) x 39.4(W) x 7.8(H)mm' and 'Dimension: 45.6(L) * 44(W) *8mm(H)' read as dims with different values, "
            "so none is typed") in spb.notes
    ifl = IFLIGHT.parse_specs(capture("https://shop.iflight.com/BLITZ-F7-Stack-E55-4-IN-1-ESC-Pro1695"), fixture_bytes("shop.iflight.com", "product_blitz-f7-stack_excerpt.html"),
                              "stack", "202010013104", "BLITZ F7 Stack (E55 4-IN-1 ESC)")
    assert not {"mass_g", "dims"} & set(ifl.fields)  # the titled blocks ('FC Specifications', 'ESC Specifications') say whose each weight is (CAT-056)
    assert "kept raw: 'Weight: 7.8g' is the flight controller's, in the 'FC Specifications' block: a stack's own mass_g is never one part's" in ifl.notes
    assert ifl.fields["burst_current_a"] == 65.0 and ifl.fields["mount_mm"] == "30.5x30.5"


def test_px4_a_heading_over_a_nested_list_names_the_weight_of_its_items():
    """P1 on the saved PX4 board pages (2026-11-07): the CUAV X25 EVO page writes '<li><p>Weight</p><ul><li>Flight Controller Module:
    110g</li></ul></li>'; the heading names the quantity the item's key leaves out, so the item reads again as 'Weight Flight Controller
    Module: 110g' and the board's mass is 110 g, as main read it from the item's whole text. The Pixhawk 6X page weighs the module
    (23g) and each baseboard (51g, 26.5g) under one heading and sizes them under another: the readings differ, so neither mass nor
    dimensions is typed, the lines are kept and the notes name them. The Pixhawk 6C excerpt reads as before (tests_scrape/test_databases.py)."""
    x25 = fixture_text("docs.px4.io", "cuav_x25-evo_mechanical_excerpt.html")
    assert "<li><p>Weight</p><ul><li>Flight Controller Module: 110g</li></ul></li>" in x25
    rec = PX4.parse_specs(capture("https://docs.px4.io/main/en/flight_controller/cuav_x25-evo.html"), x25.encode(), "flight_controller", "CUAV_X25-EVO", "CUAV X25 EVO")
    assert rec.fields["mass_g"] == 110.0 and "dims" not in rec.fields
    stripped = x25.replace("Flight Controller Module: 110g", "Flight Controller Module: 110g without cables")  # a weight without the board's cables
    rec = PX4.parse_specs(capture("https://docs.px4.io/main/en/flight_controller/cuav_x25-evo.html"), stripped.encode(), "flight_controller", "CUAV_X25-EVO", "CUAV X25 EVO")
    assert "mass_g" not in rec.fields and ("mass_g left out: the page weighs the part only without its cables ('Weight Flight Controller Module: 110g "
                                           "without cables'), which is no part's mass") in rec.notes
    six = PX4.parse_specs(capture("https://docs.px4.io/main/en/flight_controller/pixhawk6x.html"), fixture_bytes("docs.px4.io", "pixhawk6x_mechanical_excerpt.html"),
                          "flight_controller", "PIXHAWK6X", "Holybro Pixhawk 6X")
    assert not {"mass_g", "dims"} & set(six.fields)
    assert six.unmapped["Weight Flight Controller Module"] == "23g" and six.unmapped["Weight Standard Baseboard"] == "51g"
    assert ("kept raw: 'Weight Flight Controller Module: 23g' and 'Weight Standard Baseboard: 51g' and 'Weight Mini Baseboard: 26.5g' read as mass_g "
            "with different values, so none is typed") in six.notes
    # the CUAV V6X page lists its flight controller module (99g), core module (43g) and baseboard (56g): the parts add up to the module,
    # so the module is the whole and its weight the board's mass, as main read it
    v6x = PX4.parse_specs(capture("https://docs.px4.io/main/en/flight_controller/cuav_pixhawk_v6x.html"), fixture_bytes("docs.px4.io", "cuav_pixhawk_v6x_mechanical_excerpt.html"),
                          "flight_controller", "CUAV_PIXHAWK_V6X", "CUAV Pixhawk V6X")
    assert v6x.fields["mass_g"] == 99.0


def test_a_break_inside_a_key_and_a_reply_to_a_customer():
    """The saved ISDT BL8 page (2026-11-09) wraps five keys for a narrow screen ('<span>Supported <br class="visible-xs"> Battery
    Series:</span>'): each key is read whole, as main read it. The saved TBS 2.4GHz whip page opens a key's <strong> with the <br> that
    ends the line before ('Linear<strong><br />Working Frequency: </strong>'): the line still breaks there. The saved iFlight Commando 8
    Lite page's Q&A item ('<span>Answer: </span><span>Changes between Commando 8 Lite and Commando8<table ...>1. ...') is a customer's
    reply, no specification line: it gives no pair."""
    bl8 = spec_pairs(fixture_text("isdt.co", "product_bl8_excerpt.html"))
    assert {k: bl8[k] for k in ("Supported Battery Series", "Voltage Measurement Range", "Voltage Measurement Accuracy", "Maximum Balancing Current",
                                "Product Dimensions")} == {"Supported Battery Series": "2S-8S", "Voltage Measurement Range": "0.8V-5V⎓", "Voltage Measurement Accuracy": "±5mV",
                                                           "Maximum Balancing Current": "3A", "Product Dimensions": "66.13×42.77×13mm"}
    assert not {"Battery Series", "Measurement Range", "Balancing Current", "Dimensions"} & set(bl8)
    whip = spec_pairs(fixture_text("team-blacksheep.com", "product_2g4-whip_excerpt.html"))
    assert whip == {"Gain": "2.5 - 3dBi", "Polarization": "Linear", "Working Frequency": "2370MHz - 2510MHz", "Antenna Length": "11cm", "Connector": "SMA"}
    qa = fixture_text("shop.iflight.com", "product_commando-8-lite_qa_excerpt.html")
    assert "<span>Answer: </span>" in qa and "Changes between Commando 8 Lite and Commando8" in qa
    assert spec_pairs(qa) == {}


def test_happymodel_names_listing_several_kvs_give_no_kv():
    """The saved Happymodel posts name several windings in their titles ('EX1102 ... 8500/9000/10000/13500KV', 'EX1103 KV6000 7000 8000
    12000', 'SE0603 KV16000 19000') and list them on a KV line that stays raw (the normaliser's KV split, and the notes name the
    variants): no KV is taken from the name (the last or the first figure was, before, beside a note that no row states a KV), and the
    records stay held for their several windings."""
    for page, url, mpn, title in (
            ("product_ex1102_excerpt.html", "https://www.happymodel.cn/index.php/2019/03/02/happymodel-ex1102-2-3s-brushless-motor-for-mobula7-hd/", "EX1102",
             "Happymodel EX1102 2-3S Brushless motor for Sailfly-X and Mobula7 HD 8500/9000/10000/13500KV"),
            ("product_ex1103-kv6000-12000_excerpt.html", "https://www.happymodel.cn/index.php/2019/06/04/happymodel-ex1103-kv6000-8000-12000-2-4s-brushless-motor/",
             "EX1103", "Happymodel EX1103 KV6000 7000 8000 12000 2-4S brushless motor"),
            ("product_se0603_excerpt.html", "https://www.happymodel.cn/index.php/2018/07/31/happymodel-se0603-kv16000-19000-brushless-motor-1s-power-mini-fpv-traversing/",
             "SE0603", "Happymodel SE0603 KV16000 19000 brushless motor 1S POWER")):
        rec = HAPPYMODEL.parse_specs(capture(url), fixture_bytes("happymodel.cn", page), "motor", mpn, title)
        assert "kv" not in rec.fields and is_held(rec), mpn
        assert any(n.startswith("the page lists ") and "KV variants" in n and "stay raw on this one record" in n for n in rec.notes), mpn
        assert not any("not taken from the product name" not in n and "kv " in n and "from the product name" in n for n in rec.notes), mpn


def test_kde_a_value_of_zero_width_characters_is_no_value():
    """The saved KDE-CF215-TP page (2026-11-07) follows 'Compatible Brushless Motors:' with links whose text is zero-width spaces
    only: that is no value, so no pair (three KDE pages gave a 'Compatible Brushless Motors' pair of U+200B characters). Its weight
    is a blade's ('25.8 g/blade'), no propeller's mass, so it stays raw (`normalise.component_weight`)."""
    html = fixture_text("kdedirect.com", "product_kde-cf215-tp_excerpt.html")
    assert '<strong>Compatible Brushless Motors</strong>:<a href="http://www.kdedirect.com/collections/xf-multi-rotor-brushless-motors/products/kde2814xf-515" target="_blank">&ZeroWidthSpace;</a>' in html
    assert "Compatible Brushless Motors" not in spec_pairs(html)
    rec = KDE.parse_specs(capture("https://www.kdedirect.com/products/kde-cf215-tp"), html.encode(), "propeller", "KDE-CF215-TP-M4", "KDE-CF215-TP-M4 Propeller Blades")
    assert not {"mass_g", "mass_g_each"} & set(rec.fields) and "Compatible Brushless Motors" not in rec.unmapped and rec.unmapped["Weight"].startswith("25.8 g/blade")


def test_emax_kv_rows_without_a_variant_list_give_the_product_code_to_no_record():
    """The product code and stock lines state one variant of the page. With the storefront's analytics line and the variant select taken
    out of the saved ECO II 3210 page, the page names none of its variants: its four KV rows still give four candidates, and none takes
    the lines, since none is shown to be the variant they state (a page that sells one variant gives them to its one record)."""
    html = fixture_text("shop.emaxmodel.com", "product_ecoii-3210_2026-11-09_excerpt.html")
    bare = re.sub(r'<select name="id".*?</select>', "", re.sub(r"(?m)^\s*var meta = .*$", "", html), flags=re.S)
    assert "var meta" not in bare and '<select name="id"' not in bare and '<span class="sku" itemprop="sku">0101096182</span>' in bare
    assert shop_page(bare).selected.variants == []
    recs = EMAX.parse_many(capture(EMAX_PRODUCT), bare.encode(), "motor", "ECOII-3210", EMAX_TITLE)
    assert sorted(r.fields["kv"] for r in recs) == [800.0, 900.0, 1050.0, 1200.0]
    for r in recs:
        assert not {"Product Code", "Availability"} & set(r.unmapped) and "0101096182" not in json.dumps(r.to_component_dict()), r.mpn


# ---------------------------------------------------------------- CAT-056, CAT-057: the part each block of a stack, AIO or combo page names

FC_PAGES = [  # (fixture, url slug, category, MPN, the flight controller's MCU, what another part's block states for 'MCU' or 'Processor')
    ("shop.iflight.com", "product_blitz-f7-stack_excerpt.html", "BLITZ-F7-Stack-E55-4-IN-1-ESC-Pro1695", "stack", "202010013104", "STM32 F722", {"MCU (ESC Specifications)": "G071"}),
    ("shop.iflight.com", "product_blitz-atf435-stack_excerpt.html", "BLITZ-ATF435-Stack-E55S-4-IN-1-ESC-Pro2054", "stack", "202010010101", "AT32F435RGT7", {"MCU (ESC Specifications)": "BB21"}),
    ("shop.iflight.com", "product_blitz-f7-stack-e55s_excerpt.html", "BLITZ-F7-Stack-E55S-4-IN-1-ESC-Pro2148", "stack", "202010015835", "STM32F722", {"MCU (ESC Specifications)": "BB21"}),
    ("shop.iflight.com", "product_blitz-mini-atf435-stack_excerpt.html", "BLITZ-Mini-ATF435-Stack-E55S-Mini-4-IN-1-ESC-Pro2063", "stack", "202010018671", "AT32F435RGT7",
     {"MCU (ESC Specifications)": "BB21"}),
    ("shop.iflight.com", "product_blitz-mini-f7-stack-e55r_excerpt.html", "BLITZ-Mini-F7-Stack-E55R-4-IN-1-ESC-Pro2149", "stack", "202010012866", "STM32 F722",
     {"MCU (ESC Specifications)": "BB21"}),
    ("shop.iflight.com", "product_blitz-mini-f7-stack-e55s_excerpt.html", "BLITZ-Mini-F7-Stack-E55S-4-IN-1-ESC-Pro2150", "stack", "202010012274", "STM32 F722",
     {"MCU (ESC Specifications)": "BB21"}),
    ("shop.iflight.com", "product_blitz-mini-f7-stack-55a_excerpt.html", "BLITZ-Mini-F7-Stack-Mini-F7-55A-ESC-4-in-1-Pro1671", "stack", "202010012218", "STM32 F722",
     {"MCU (ESC Specifications)": "G071"}),
    ("shop.iflight.com", "product_borg-5s-rx-stack-60r_excerpt.html", "Borg-5S-RX-Stack-60R-ESC-Pro2270", "stack", "202010011428", "AT32F435RGT7",
     {"MCU (ESC Specifications)": "STM32G071N"}),
    ("shop.iflight.com", "product_borg-f7-mini-stack-60_excerpt.html", "Borg-F7-Mini-Stack-60-Mini-ESC-Pro2323", "stack", "202010012313", "STM32F722RET6",
     {"MCU (ESC Specifications)": "STM32G071N"}),
    ("shop.iflight.com", "product_borg-f7-stack-60_excerpt.html", "Borg-F7-Stack-60-4-IN-1-ESC-Pro3804", "stack", "202010019998", "STM32F722RET6",
     {"MCU (ESC Specifications)": "STM32G071N"}),
    ("shop.iflight.com", "product_borg-h7-stack-60_excerpt.html", "Borg-H7-Stack-60-ESC-Pro3833", "stack", "BORG H7 STACK 60", "STM32H743VIH6",
     {"MCU (ESC Specifications)": "STM32G071N"}),
    ("shop.iflight.com", "product_borg-mini-h7-stack-60r_excerpt.html", "Borg-MINI-H7-Stack-60R-ESC-Pro3827", "stack", "BORG MINI H7 STACK 60R", "STM32H743VIH6",
     {"MCU (SMD Receiver Specifications)": "ESP8285", "MCU (ESC Specifications)": "STM32G071N"}),
    ("shop.iflight.com", "product_borg-mini-h7-stack-60rs_excerpt.html", "Borg-Mini-H7-Stack-60RS-ESC-Pro3828", "stack", "BORG MINI H7 STACK 60RS", "STM32H743VIH6",
     {"MCU (SMD Receiver Specifications)": "ESP8285", "MCU (ESC Specifications)": "STM32G071N"}),
    ("shop.iflight.com", "product_borg-mini-f7-fc-rx_excerpt.html", "Borg-Mini-F7-Flight-Controller-Rx-Pro3829", "flight_controller", "202010036140", "STM32F722RET6",
     {"MCU (SMD Receiver Specifications)": "ESP8285"}),
    ("shop.iflight.com", "product_borg-mini-h7-fc_excerpt.html", "Borg-Mini-H7-Flight-Controller-Pro3826", "flight_controller", "BORG MINI H7", "STM32H743VIH6",
     {"MCU (SMD Receiver Specifications)": "ESP8285"}),
    ("happymodel.cn", "product_teenyf3-pro_excerpt.html", "16x16mm-teenyf3-pro-flytower-f3-osd-flight-controller-w-buck-boost-converter-5a-bl_s-dshot600-esc/", "stack",
     "TEENYF3 PRO", "STM32F303CCT6 (72MHZ, 256K FLASH)", {"Processor (ESC)": "SILABS EFM8BB21F16G"}),
    ("happymodel.cn", "product_teenyf4-pro_excerpt.html", "16x16mm-teenyf4-pro-1-2s-flytower-f4-osd-fc-w-buck-boost-converter-5a-bl_s-dshot600-4in1-esc/", "stack",
     "TEENYF4 PRO", "STM32F405RGT6", {"Processor (ESC)": "SILABS EFM8BB21F16G"}),
]


def test_each_flight_controller_record_takes_its_own_mcu_from_its_own_block():
    """CAT-056 on the saved iFlight stack and board pages (2026-11-07) and Happymodel's TeenyF3 and TeenyF4 Pro posts (2026-11-09): each
    states its flight controller's specifications and its ESC's (and the Borg boards their receiver's) in blocks titled 'FC
    Specifications', 'Flight Controller Specifications', 'ESC Specifications', 'SMD Receiver Specifications', or, on Happymodel's posts,
    the lines 'Flight controller' and 'ESC'. Every record takes the flight controller's MCU from its own block (main read it as the
    first of two 'MCU' lines; the second review's branch filed none); the ESC's and the receiver's MCU are never filed on it and stay
    raw beside it, named by their blocks; a stack files no mass or dimensions from one part's block."""
    for host, page, slug, category, mpn, mcu, others in FC_PAGES:
        base = "https://shop.iflight.com/" if host == "shop.iflight.com" else "https://www.happymodel.cn/index.php/2018/08/30/"
        adapter = IFLIGHT if host == "shop.iflight.com" else HAPPYMODEL
        rec = adapter.parse_specs(capture(base + slug), fixture_bytes(host, page), category, mpn, None)
        assert rec.fields["mcu"] == mcu, page
        assert {k: rec.unmapped.get(k) for k in others} == others, page
        assert not any(v in str(rec.fields) for v in others.values()), page  # the ESC's or the receiver's MCU is on no field
        if category == "stack":
            assert not {"mass_g", "dims"} & set(rec.fields), page
        assert any(n.startswith("kept raw: '") and ("carries no mcu" in n or "not this flight_controller's mcu" in n) for n in rec.notes), page


def test_a_combo_files_the_cells_both_its_parts_take():
    """CAT-057 on the saved Air Gear combo pages (2026-11-07): the 450II page states its motor's 'Rated Voltage(Lipo): 4S(4.2V/PC) /
    16V' under 'AIR2216II-Specifications' and its ESC's '3-4s' under 'AIR 20A-Specifications'; the Quick-Release page states the motor's
    '3~4S' in a table of no title, which holds the ESC's 'AIR 20A 4IN1-Specifications' table ('2~4S'). Each combo runs on the cells both
    parts take, 4S and 3S-4S, filed as computed with both statements and a note (the second review's branch filed none); its mass is
    neither part's, and its burst current is the ESC's 10 s rating, the motor block's 180 s rating being no ESC's."""
    for page, slug, mpn, cells, motor_says, esc_says in (
            ("product_air-gear-450ii_excerpt.html", "air-gear-450II-combo-set.html", "AWD11010029", (4, 4),
             "'Rated Voltage(Lipo): 4S(4.2V/PC) / 16V' (the motor's, in the 'AIR2216II-Specifications' block)",
             "'Rated Voltage(Lipo): 3-4s' (the ESC's, in the 'AIR 20A-Specifications' block)"),
            ("product_air-gear-355-quick-release_excerpt.html", "air-gear-355-quick-release-version.html", "AWD11010056", (3, 4),
             "'Rated Voltage (LiPo): 3~4S (4.2V/PC)/12.6V-16V' (the motor's)", "'Rated Voltage (LiPo): 2~4S' (the ESC's, in the 'AIR 20A 4IN1-Specifications' block)")):
        (rec,) = tmotor(page, slug, "powertrain", mpn, "Air Gear combo set")
        assert (rec.fields["cells_min"], rec.fields["cells_max"]) == cells, page
        assert rec.field_derivation["cells_min"].value == rec.field_derivation["cells_max"].value == "computed", page
        assert rec.field_derived_from["cells_min"] == [motor_says, esc_says], page
        assert rec.field_note["cells_min"] == f"the cells all the powertrain's parts take: {motor_says} and {esc_says}", page
        assert f"cells {cells[0]} to {cells[1]} computed, the cells all the powertrain's parts take: {motor_says} and {esc_says}" in rec.notes, page
        assert "mass_g" not in rec.fields and rec.fields["burst_current_a"] == 30.0, page
        prov = rec.to_component_dict()["provenance"]["cells_min"]
        assert prov["derivation"] == "computed" and prov["derived_from"] == [motor_says, esc_says], page


def test_a_row_of_one_cell_across_a_combo_table_heads_its_parts_blocks():
    """CAT-056 on the saved U15L combo page (2026-11-07): its one specification table heads the motor's, the ESC's and the propeller's
    rows with rows of one cell across the table ('U15L KV43', 'Thunder 300A 24S', 'NS47*18 Inch Propeller'). Each such row heads a block,
    its part the one its words name or, failing that, the one its statements show (a KV row and an internal resistance are a motor's, a
    10 s peak current an ESC's). The combo's burst current is the ESC's 300 A (main read it; the motor's 135 A over 120 s is no ESC's
    rating, and the second review's branch filed none) and its maximum current the motor's 135 A, a rating over 120 s; its mass is no
    part's: the motor's 3600 g and the ESC's 870 g stay raw, named, and one blade's 320 g is no part's mass (`normalise.component_weight`)."""
    (rec,) = tmotor("product_u15l-combo_excerpt.html", "u15l-manned-aircraft-combo.html", "powertrain", "U15L KV43", "U15L Manned Aircraft Combo")
    assert (rec.fields["kv"], rec.fields["burst_current_a"], rec.fields["max_current_a"], rec.fields["cells_min"], rec.fields["cells_max"]) == (43.0, 300.0, 135.0, 24, 24)
    assert "mass_g" not in rec.fields and rec.unmapped["Weight(Single Blade)"] == "320±20g"
    assert "kept raw: 'Weight (Incl. Cable): 3600g' is the motor's, in the 'U15L KV43' block: a powertrain's own mass_g is never one part's" in rec.notes
