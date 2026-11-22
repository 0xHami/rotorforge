from datetime import date
from pathlib import Path

from rotorforge_engine.catalog.ingest.apc_dat import NO_BLADES, name_size, parse_per3, per3_header, read_per3
from rotorforge_engine.catalog.ingest.base import CandidateRecord, make_source
from rotorforge_engine.catalog.ingest.html_tables import parse_component_page, spec_pairs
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


def test_a_tables_current_stands_in_for_no_variants_maximum_on_a_kv_list_page():
    """A motor's largest tabulated current stands in for a maximum the page does not state, unless the page lists several KV variants
    (review 3, P5's M21): its tables then name no KV, so no variant's current stands in for the part's. The synthetic page's thrust tables
    beside iFlight's saved XING2 2207 lines ('KV: 1855KV / 2755KV' and 'Peak Current: 35.08A / 40.35A', two variants' figures that state
    no one maximum) give no max_current_a; beside one KV the table's 36 A stands in."""
    html = (FIX / "sample_motor_page.html").read_text()
    listed, _, tables = parse_component_page(html, "motor", "SAMPLE", "2306", pairs={"KV": "1855KV / 2755KV", "Peak Current": "35.08A / 40.35A"})
    assert tables and "max_current_a" not in listed
    one, _, _ = parse_component_page(html, "motor", "SAMPLE", "2306", pairs={"KV": "1855KV", "Peak Current": "35.08A / 40.35A"})
    assert one["max_current_a"] == 36.0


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
    from rotorforge_engine.schema import FieldProvenance, Motor, ThrustPoint, ThrustTable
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
    head = per3_header(text)
    assert head is not None and (head.label, head.file, head.d, head.p) == ("18x6E", "18x6E.dat", "18", "6")
    reading = read_per3(text, "https://www.apcprop.com/files/PER3_18x6E.dat")
    assert reading.held is None and (reading.fields["diameter_in"], reading.fields["pitch_in"]) == (18.0, 6.0) and "blades" not in reading.fields
    assert NO_BLADES in reading.notes


def test_apc_sizes_come_from_the_header_and_a_disagreeing_name_holds():
    """CAT-052: APC's file names drop the decimal points ('PER3_105x45.dat', '1225x375.dat'), so a name gives digits to check the header
    against, never a size; a header that prints its size with the point is read as printed, each figure whole. A name whose digits or
    file disagree with the header holds the record; a header line that states a blade count gives it, and no other line does."""
    assert name_size("PER3_105x45.dat") == ("105", "45") and name_size("PER3_1225x375.dat") == ("1225", "375") and name_size("PER2_MAXPE.DAT") is None
    body = "\n".join(["", "   PROP RPM =   1000", "   V   J   Pe   Ct   Cp", "   0.00   0.0000   0.0000   0.0740   0.0388"])
    big = read_per3("     12.25x3.75        (1225x375.dat)" + body, "https://www.apcprop.com/files/PER3_1225x375.dat")
    assert big.held is None and (big.fields["diameter_in"], big.fields["pitch_in"]) == (12.25, 3.75)
    wrong_digits = read_per3("     10.5x4.5        (10x45.dat)" + body, "https://www.apcprop.com/files/PER3_10x45.dat")
    assert wrong_digits.fields == {} and wrong_digits.held is not None and "10.5x4.5" in wrong_digits.held and "10x45" in wrong_digits.held
    wrong_file = read_per3("     10x4P-LH        (10x4P-LH.dat)" + body, "https://www.apcprop.com/files/PER3_10x4P.dat")
    assert wrong_file.fields == {} and "10x4P-LH.dat" in (wrong_file.held or "") and "PER3_10x4P.dat" in (wrong_file.held or "")
    assert read_per3("no header here" + body, "https://www.apcprop.com/files/PER3_10x45.dat").held is not None
    stated = read_per3("     11x7E-3        (11x7E-3.dat)\n     3 blades" + body, "https://www.apcprop.com/files/PER3_11x7E-3.dat")
    assert stated.fields["blades"] == 3 and stated.field_note["blades"].startswith("blades 3 as printed")
    named_only = read_per3("     11x7E-3        (11x7E-3.dat)" + body, "https://www.apcprop.com/files/PER3_11x7E-3.dat")
    assert "blades" not in named_only.fields and NO_BLADES in named_only.notes  # the '-3' of APC's name states no count


def test_a_record_citing_the_synthetic_fixture_is_never_promoted(cat, tmp_path):
    """CAT-052: the synthetic fixture's source is classed manufacturer, so the class alone would promote its records; the promote plan
    reads the fixture's marker and holds a record citing it with the reason, in the file promote as in the database's. A copy of the same
    motor citing a test-only maker's source promotes."""
    import json

    from rotorforge_engine.catalog.ingest.cli import main as ingest_main
    from rotorforge_engine.catalog.ingest.promote import plan_promotion
    from rotorforge_engine.catalog.store import Catalogue
    from rotorforge_engine.schema import Source

    maker = Source(id="src-maker-test", url="https://example.invalid/maker", publisher="Maker (test)", publisher_class=PublisherClass.MANUFACTURER,
                   retrieved_at=date(2026, 10, 8))
    fixture = cat.get("RF-MOT-S2306").model_dump(mode="json")
    copy = {**fixture, "id": "RF-MOT-MAKER01", "mpn": "MAKER01",
            "provenance": {k: {**v, "source_id": maker.id} for k, v in fixture["provenance"].items()},
            "thrust_tables": [{**t, "provenance": {**t["provenance"], "source_id": maker.id}} for t in fixture["thrust_tables"]]}
    publisher_of = {"src-synthetic-fixture": PublisherClass.MANUFACTURER, maker.id: PublisherClass.MANUFACTURER}
    plan = plan_promotion([fixture, copy], publisher_of)
    held = {o.record["id"]: o.reasons for o in plan.outcomes if not o.promoted}
    assert [o.record["id"] for o in plan.promoted] == ["RF-MOT-MAKER01"]
    assert held == {"RF-MOT-S2306": ["cites the synthetic test fixture's source src-synthetic-fixture: test data is never promoted"]}
    cand = tmp_path / "candidates"
    cand.mkdir()
    sources = [cat.sources["src-synthetic-fixture"].model_dump(mode="json"), maker.model_dump(mode="json")]
    (cand / "mixed_20261120T000000.json").write_text(json.dumps({"written_at": "2026-11-20T00:00:00+00:00", "sources": sources, "components": [fixture, copy]}))
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(tmp_path / "sourced")]) == 0
    assert list(Catalogue.load_dir(tmp_path / "sourced").components) == ["RF-MOT-MAKER01"]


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


def test_ingest_capture_reads_table_pictures_through_an_injected_transcriber(tmp_path):
    """The image route (CAT-012): pictures of a page's tables go through `transcriber(path) -> dict` in the image_table prompt's
    shape; tables and spec fields read that way carry derivation extracted_image; without a transcriber the record is held."""
    from rotorforge_engine.catalog.ingest.base import RawCapture
    from rotorforge_engine.catalog.ingest.fetch import ingest_capture, is_held
    from rotorforge_engine.catalog.ingest.image_table import specs_to_raw, to_schema_tables

    page = tmp_path / "p.html"
    page.write_text("<html><head><title>MN601-S</title></head><body><h1>MN601-S</h1><img src='https://files.invalid/t.jpg'></body></html>")
    cap = RawCapture(url="https://example.invalid/mn601-s", fetched_at=date(2026, 11, 7), content_type="text/html", sha256="0" * 64, path=str(page))
    transcribed = {"tables": [{"motor": "MN601S KV170", "voltage_v": 48, "prop": "P21x6.3",
                               "points": [{"throttle_pct": 40, "voltage_v": 48.0, "thrust_g": 1677, "current_a": 3.1, "power_w": 149, "rpm": 3272, "efficiency_g_w": 11.27},
                                          {"throttle_pct": 100, "voltage_v": 47.21, "thrust_g": 6605, "current_a": 24.7, "power_w": 1166, "rpm": 6482, "efficiency_g_w": 5.66},
                                          {"throttle_pct": 60}]}, {"voltage_v": 48, "prop": "unreadable", "points": []}],
                   "specs": {"kv": 170, "weight_g": 250, "resistance_mohm": 115, "cells": "6-12S", "mount_pattern": "25x25", "colour": "grey"}}
    assert specs_to_raw(transcribed)["internal resistance (mω)"] == "115 mΩ" and specs_to_raw(transcribed)["colour"] == "grey"
    tables = to_schema_tables(transcribed)
    assert len(tables) == 1 and tables[0]["prop_diameter_in"] == 21 and tables[0]["prop_pitch_in"] == 6.3 and len(tables[0]["points"]) == 2 and tables[0]["motor"] == "MN601S KV170"
    rec = ingest_capture(cap, page.read_bytes(), "motor", "T-Motor", "MN601-S", "T-Motor", PublisherClass.MANUFACTURER, table_images=["/x/spec.jpg", "/x/table.jpg"],
                         transcriber=lambda p: transcribed if str(p).endswith("table.jpg") else {"tables": [], "specs": {}})
    assert is_held(rec) is None and rec.derivation == Derivation.PARSED_HTML and rec.field_derivation["thrust_tables"] == Derivation.EXTRACTED_IMAGE
    assert rec.fields["kv"] == 170 and rec.fields["mass_g"] == 250 and rec.fields["rm_ohm"] == 0.115 and rec.fields["cells_min"] == 6 and rec.fields["mount_patterns"] == ["25x25"]
    assert "colour" in rec.unmapped or "colour" not in rec.fields
    d = rec.to_component_dict()
    assert d["provenance"]["kv"]["derivation"] == "extracted_image" and d["thrust_tables"][0]["provenance"]["derivation"] == "extracted_image"
    comp = parse_component(d)
    assert comp.thrust_tables[0].points[1].thrust_g == 6605 and comp.provenance["thrust_tables"].derivation == Derivation.EXTRACTED_IMAGE
    held = ingest_capture(cap, page.read_bytes(), "motor", "T-Motor", "MN601-S", "T-Motor", PublisherClass.MANUFACTURER, table_images=["/x/table.jpg"])
    assert is_held(held) == "1 table images need the gated image transcription (ANTHROPIC_API_KEY, docs/SOURCES.md anthropic_api)" and held.thrust_tables == []


def test_a_plausibility_range_warns_and_never_holds_a_part():
    """ENG-158: the validator holds a part only for a physics bound or a unit mix-up; a figure outside the usual range warns. A motor
    at 25000 KV and one of 6 kg validate with warnings and no error; a KV of 0 is an error."""
    from rotorforge_engine.catalog.validate import validate_all
    from rotorforge_engine.schema import Category, Motor

    def motor(**kw):
        return Motor(id="RF-MOT-TEST25K", category=Category.MOTOR, brand="Test", mpn="25K", name="Test 25000 KV", cells_min=1, cells_max=2, **kw)

    fast = motor(kv=25000.0, mass_g=2.0)
    rep = validate_all([fast])
    assert not rep.errors(fast.id) and "kv_range" in {f.check for f in rep.findings if f.severity == "warn"}
    heavy = motor(kv=60.0, mass_g=6000.0)
    rep = validate_all([heavy])
    assert not rep.errors(heavy.id) and "mass_range" in {f.check for f in rep.findings if f.severity == "warn"}
    zero = motor(kv=0.0, mass_g=50.0)
    assert "kv_range" in {f.check for f in validate_all([zero]).errors(zero.id)}
