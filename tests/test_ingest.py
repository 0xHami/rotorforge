from pathlib import Path

from rotorforge_engine.catalog.ingest.apc_dat import parse_per3, prop_from_filename
from rotorforge_engine.catalog.ingest.base import CandidateRecord, make_source
from rotorforge_engine.catalog.ingest.html_tables import parse_component_page, spec_pairs, thrust_tables
from rotorforge_engine.catalog.ingest.normalise import cells_range, mount_pattern, normalise_record, prop_size, stator_from_code
from rotorforge_engine.catalog.ingest.pdf_tables import spec_pairs_from_text, thrust_tables_from_text
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema import Derivation, PublisherClass, parse_component

FIX = Path(__file__).parent / "fixtures" / "ingest"


def test_normalise_units_and_codes():
    assert cells_range("4-6S") == (4, 6)
    assert cells_range("12S only") == (12, 12)
    assert cells_range("22.2V (6S)") == (6, 6)
    assert stator_from_code("2306.5") == (23.0, 6.5)
    assert stator_from_code("22x06") == (22.0, 6.0)
    assert mount_pattern("16x16mm, M3") == ["16x16"]
    assert prop_size("5.1x4.6x3") == (5.1, 4.6, 3)
    assert prop_size("P21*6.3") == (21.0, 6.3, 2)
    assert prop_size("HQ 7040 3-blade (7x4x3)") == (7.0, 4.0, 3)
    f, un = normalise_record({"KV": "1755KV", "Weight": "34g", "Internal Resistance": "98mΩ", "Lipo Cells": "4-6S", "Unknown Thing": "x"})
    assert f["kv"] == 1755 and f["mass_g"] == 34 and abs(f["rm_ohm"] - 0.098) < 1e-9 and f["cells_min"] == 4 and f["cells_max"] == 6
    assert "Unknown Thing" in un


def test_html_motor_page_parses_specs_and_tables():
    html = (FIX / "sample_motor_page.html").read_text()
    pairs = spec_pairs(html)
    assert "KV" in pairs and "Mounting Holes" in pairs
    fields, unmapped, tables = parse_component_page(html, "motor", "SAMPLE", "2306 1755KV")
    assert fields["kv"] == 1755 and fields["mass_g"] == 34 and fields["max_current_a"] == 36
    assert fields["mount_patterns"] == ["16x16"] and fields["mount_screw"] == "M3"
    assert fields["prop_min_in"] == 5.0 and fields["prop_max_in"] == 5.1
    assert fields["stator_dia_mm"] == 22.0
    assert len(tables) == 2  # one per voltage
    t22 = [t for t in tables if t["voltage_v"] == 22.2][0]
    assert t22["prop_diameter_in"] == 5.1 and t22["prop_blades"] == 3 and len(t22["points"]) == 3
    assert t22["points"][-1]["thrust_g"] == 2000 and t22["points"][-1]["rpm"] == 28614


def test_candidate_record_becomes_a_sourced_component():
    html = (FIX / "sample_motor_page.html").read_text()
    fields, unmapped, tables = parse_component_page(html, "motor", "SAMPLE", "2306 1755KV")
    src = make_source("https://example.invalid/sample-2306", "SAMPLE Maker", PublisherClass.MANUFACTURER)
    rec = CandidateRecord(category="motor", brand="SAMPLE", mpn="2306 1755KV", name="SAMPLE 2306 1755KV", fields=fields,
                          derivation=Derivation.PARSED_HTML, thrust_tables=tables, unmapped=unmapped, source=src)
    d = rec.to_component_dict()
    comp = parse_component(d)
    assert comp.is_sourced({src.id: src.publisher_class})
    assert comp.id.startswith("RF-MOT-")
    assert comp.provenance["kv"].derivation == Derivation.PARSED_HTML
    rep = validate_all([comp])
    assert not rep.errors(comp.id)
    # an impossible published figure (more thrust per watt than momentum theory allows) is flagged
    from rotorforge_engine.schema import Motor, ThrustTable, ThrustPoint, FieldProvenance
    too_good = Motor(id="RF-MOT-TOOGOOD", category="motor", brand="x", mpn="y", name="too good", kv=1755, mass_g=34, cells_min=4, cells_max=6,
                     thrust_tables=[ThrustTable(voltage_v=22.2, prop_diameter_in=5.1, prop_blades=3, points=[ThrustPoint(thrust_g=1000, current_a=4.0, power_w=88.8), ThrustPoint(thrust_g=2000, current_a=9.0, power_w=200)],
                                                provenance=FieldProvenance(source_id=src.id, derivation=Derivation.STATED))])
    rep2 = validate_all([too_good])
    assert any(f.check == "optimistic_table" for f in rep2.findings)


def test_apc_dat_static_coefficients():
    text = (FIX / "PER3_SAMPLE_18x6E.dat").read_text()
    d = parse_per3(text)
    assert d["blocks"] == 2
    assert abs(d["ct0"] - 0.10565) < 1e-3 and abs(d["cp0"] - 0.0415) < 1e-3
    assert prop_from_filename("PER3_18x6E.dat") == (18.0, 6.0, "E")
    assert prop_from_filename("PER3_10x45MR.dat") == (10.0, 4.5, "MR")


def test_pdf_layout_text_parsing():
    text = """SAMPLE DATASHEET
Weight            128g
KV                170
Max Current       15A
Lipo Cells        6-12S
Throttle   Thrust (g)   Current (A)   Power (W)   RPM
22.2V  P17x5.8
50%        1180         4.1           91          3900
75%        2200         8.9           198         5100
100%       3449         15.0          333         6200
"""
    pairs = spec_pairs_from_text(text)
    assert pairs["Weight"] == "128g" and pairs["KV"] == "170"
    tables = thrust_tables_from_text(text)
    assert len(tables) == 1 and tables[0]["voltage_v"] == 22.2 and tables[0]["prop_diameter_in"] == 17.0
    assert tables[0]["points"][-1]["thrust_g"] == 3449


def test_validator_catches_bad_battery_and_frame(cat):
    from rotorforge_engine.schema import Battery, Category, Frame

    b = Battery(id="RF-BAT-BAD", category=Category.BATTERY, brand="x", mpn="b", name="bad", chemistry="lipo", cells=6, capacity_mah=16000, mass_g=400)
    f = Frame(id="RF-FRM-BAD", category=Category.FRAME, brand="x", mpn="f", name="bad", arms=4, wheelbase_mm=200, max_prop_in=7, mass_g=100)
    rep = validate_all([b, f])
    assert any(x.check == "energy_density" for x in rep.errors("RF-BAT-BAD"))
    assert any(x.check == "prop_overlap" for x in rep.errors("RF-FRM-BAD"))
    # the synthetic catalogue itself has no errors
    rep2 = validate_all(list(cat.components.values()))
    assert rep2.summary()["errors"] == 0
