from datetime import date
from pathlib import Path

from rotorforge_engine.catalog.ingest.apc_dat import parse_per3, prop_from_filename
from rotorforge_engine.catalog.ingest.base import CandidateRecord, make_source
from rotorforge_engine.catalog.ingest.html_tables import parse_component_page, spec_pairs
from rotorforge_engine.catalog.ingest.merge import merge_candidates
from rotorforge_engine.catalog.ingest.normalise import cells_range, mount_pattern, normalise_record, prop_size, stator_from_code
from rotorforge_engine.catalog.ingest.pdf_tables import spec_pairs_from_text, thrust_tables_from_text
from rotorforge_engine.catalog.ingest.uiuc_dat import citation, parse_uiuc, parse_volume_index, propeller_name, static_coefficients, sweep_curves, volume_of
from rotorforge_engine.catalog.ingest.uiuc_dat import prop_from_filename as uiuc_file
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema import Derivation, PublisherClass, parse_component

FIX = Path(__file__).parent / "fixtures" / "ingest"
UIUC_FIX = Path(__file__).resolve().parents[1] / "tests_scrape" / "fixtures" / "m-selig.ae.illinois.edu"  # the two UIUC captures are kept once, with the acquisition fixtures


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
    assert prop_from_filename("PER3_18x6E.dat") == (18.0, 6.0, "E")
    assert prop_from_filename("PER3_10x45MR.dat") == (10.0, 4.5, "MR")


def test_uiuc_static_file_gives_median_coefficients_with_their_spread():
    """CAT-030: the saved UIUC static file (RPM, CT, CP) → ct0 / cp0 as the median over the RPM points, the spread and the RPM range; the file name names the propeller."""
    text = (UIUC_FIX / "apcsf_8x3.8_static_2777rd.txt").read_text()
    d = parse_uiuc(text)
    assert d["kind"] == "static" and d["columns"] == ["RPM", "CT", "CP"] and len(d["rows"]) == 16 and d["rows"][0] == [3030.0, 0.0951, 0.0415]
    s = static_coefficients(text)
    assert s["points"] == 16 and s["rpm_range"] == (3030.0, 7015.0) and s["rows"][-1] == {"rpm": 7015.0, "ct": 0.1143, "cp": 0.0481}
    assert abs(s["ct0"] - 0.1030) < 1e-9 and abs(s["cp0"] - 0.0439) < 1e-9  # the median of sixteen points is the mean of the eighth and ninth
    assert abs(s["ct_spread"] - (0.1143 - 0.0951) / 0.1030) < 1e-6 and abs(s["cp_spread"] - (0.0481 - 0.0415) / 0.0439) < 1e-6
    assert sweep_curves(text)["points"] == 0  # a static file is not a sweep
    # the file name: family code, size in inches, kind, run; from a URL, a path or a bare name
    assert uiuc_file("apcsf_8x3.8_static_2777rd.txt") == {"stem": "apcsf_8x3.8", "family": "apcsf", "diameter_in": 8.0, "pitch_in": 3.8, "kind": "static", "run": "2777rd", "rpm": None}
    sweep = uiuc_file("https://m-selig.ae.illinois.edu/props/volume-1/data/apcsf_8x3.8_2778rd_4007.txt?x=1")
    assert sweep["kind"] == "sweep" and sweep["run"] == "2778rd" and sweep["rpm"] == 4007 and sweep["stem"] == "apcsf_8x3.8"
    assert uiuc_file("data/apcsf_9x4.7_static_kt1032.txt")["run"] == "kt1032" and uiuc_file("ma_9x4_geom.txt")["kind"] == "geometry" and uiuc_file("zin_11x7_3012TG_5002.txt")["run"] == "3012TG"
    assert uiuc_file("apccf_7.4x8.25_2884cm_4019.txt")["diameter_in"] == 7.4 and uiuc_file("apccf_7.4x8.25_2884cm_4019.txt")["pitch_in"] == 8.25
    assert uiuc_file("apc29ff_9x4_2470jb_5008.txt")["family"] == "apc29ff" and uiuc_file("ance_8.5x6_oddsuffix.txt")["kind"] == "unknown"
    assert uiuc_file("propDB.html") is None and uiuc_file("PER3_10x45MR.dat") is None and uiuc_file("propDB-volume-1.html") is None
    assert volume_of("https://m-selig.ae.illinois.edu/props/volume-2/data/x_9x6_geom.txt") == "2" and volume_of("https://m-selig.ae.illinois.edu/props/propDB.html") is None
    assert propeller_name("APC", "Slow Flyer", "apcsf_8x3.8") == "APC Slow Flyer 8x3.8" and propeller_name("Zingali", None, "zin_9x6") == "Zingali 9x6"
    c = citation(date(2026, 11, 7))
    assert c.startswith("J.B. Brandt, R.W. Deters, G.K. Ananda, O.D. Dantsker, and M.S. Selig (2026-11-07), UIUC Propeller Database, Vols 1-4, University of Illinois")
    assert c.endswith("Department of Aerospace Engineering, retrieved from https://m-selig.ae.illinois.edu/props/propDB.html")


def test_uiuc_sweep_and_geometry_layouts_are_read_from_their_headers():
    """The repository holds one saved static file; a sweep and a geometry file in the same header-and-columns form are built here. Nothing is read without a header."""
    sweep = "J          CT          CP         eta\n0.1930   0.0924   0.0441   0.4043\n0.2490   0.0871   0.0434   0.4998\n0.3060   0.0806   0.0421   0.5858\n"
    assert parse_uiuc(sweep)["kind"] == "sweep"
    c = sweep_curves(sweep)
    assert c["points"] == 3 and c["j_curve"] == [0.193, 0.249, 0.306] and c["ct_curve"] == [0.0924, 0.0871, 0.0806] and c["cp_curve"][-1] == 0.0421
    assert c["eta_curve"] == [0.4043, 0.4998, 0.5858] and c["j_range"] == (0.193, 0.306) and static_coefficients(sweep)["ct0"] is None
    assert sweep_curves("J CT CP\n0.2 0.09 0.04\n")["eta_curve"] is None  # no efficiency column: none reported
    geom = "r/R     c/R     beta\n0.15   0.109   27.5\n0.20   0.132   26.1\n"
    assert parse_uiuc(geom)["kind"] == "geometry" and len(parse_uiuc(geom)["rows"]) == 2 and sweep_curves(geom)["points"] == 0 and static_coefficients(geom)["points"] == 0
    # no header, an empty file, a header the parser does not know: nothing is read, nothing guessed; a short or broken row is skipped, not padded
    assert parse_uiuc("3030 0.0951 0.0415\n")["kind"] == "unknown" and parse_uiuc("")["kind"] == "unknown" and parse_uiuc("RPM CT\n3030 0.0951\n")["kind"] == "unknown"
    assert parse_uiuc("RPM CT CP\n3030 0.0951\n3226 0.0963 0.0415\nend of data\n")["rows"] == [[3226.0, 0.0963, 0.0415]]
    assert static_coefficients("RPM CT CP\n") == {"ct0": None, "cp0": None, "ct_spread": None, "cp_spread": None, "points": 0, "rpm_range": None, "rows": []}


def test_uiuc_volume_page_files_every_data_link_under_brand_series_and_size():
    """The saved volume 1 excerpt (one propeller per series): every data link with the brand heading, series line and size above it."""
    entries = parse_volume_index((UIUC_FIX / "propDB-volume-1_excerpt.html").read_text())
    kinds = [e["kind"] for e in entries]
    assert len(entries) == 139 and kinds.count("static") == 20 and kinds.count("sweep") == 111 and kinds.count("geometry") == 8
    assert entries[0] == {"brand": "Aeronaut", "series": "Carbon Electric", "href": "data/ance_8.5x6_static_2848cm.txt", "label": "Static", "size": "8.5 X 6", "diameter_in": 8.5,
                          "pitch_in": 6.0, "reference": 5, "stem": "ance_8.5x6", "family": "ance", "kind": "static", "run": "2848cm", "rpm": None, "size_matches_name": True}
    sf = [e for e in entries if e["stem"] == "apcsf_8x3.8"]
    assert len(sf) == 6 and sf[0]["brand"] == "APC" and sf[0]["series"] == "Slow Flyer" and sf[0]["reference"] == 4
    assert [e["rpm"] for e in sf] == [None, 4007, 5012, 6018, 7013, 7018] and [e["label"] for e in sf] == ["Static", "4007", "5012", "6018", "7013", "7018"]  # the page: the four-digit numbers are the RPM of each run
    geom = [e for e in entries if e["kind"] == "geometry"]
    assert geom[0]["href"] == "data/apcsf_9x4.7_geom.txt" and geom[0]["label"] == "Geometry" and geom[0]["stem"] == "apcsf_9x4.7" and geom[0]["run"] is None
    assert all(e["size_matches_name"] for e in entries)  # the page's size agrees with every file name
    assert {e["brand"] for e in entries} == {"Aeronaut", "APC", "Graupner", "GWS", "Kavon", "Kyosho", "Master Airscrew", "Rev Up", "Zingali"}  # headings, '_' read as a space
    by_stem = {e["stem"]: e for e in entries}
    assert by_stem["ma_9x4"]["series"] is None and by_stem["zin_9x6"]["series"] is None  # the page leaves these series lines blank
    assert by_stem["apc29ff_9x4"]["series"] == "29 Free Flight" and by_stem["rusp_11x4"]["brand"] == "Rev Up" and by_stem["mae_9x6"]["series"] == "Electric" and by_stem["kyosho_9x6"]["series"] == "Kyosho"
    assert len({e["family"] for e in entries}) == 19
    assert parse_volume_index('<html><body><b>Data : </b><a href="data/x_9x6_geom.txt">Geometry</a></body></html>') == []  # a link before any brand heading is not filed


def test_candidate_notes_reach_the_record_and_survive_a_merge():
    """What a parser says about a record (a citation the publisher asks for, a fallback it named) is written with the record and kept when documents merge."""
    src_a = make_source("https://db.example/p_9x6_static_1rd.txt", "Bench DB", PublisherClass.PRO_DATABASE, retrieved_at=date(2026, 10, 10))
    src_b = make_source("https://maker.example/p-9x6", "Maker", PublisherClass.MANUFACTURER, retrieved_at=date(2026, 10, 10))
    a = CandidateRecord(category="propeller", brand="Maker", mpn="P-9X6", name="Maker P 9x6", fields={"diameter_in": 9.0, "pitch_in": 6.0, "ct0": 0.1, "cp0": 0.05},
                        derivation=Derivation.PARSED_DAT, source=src_a, unmapped={"run": "1rd"})
    a.notes = ["cite as: Bench DB (2026-10-10)", "static CT0 and CP0: median of 3 points"]
    b = CandidateRecord(category="propeller", brand="Maker", mpn="P-9X6", name="Maker P 9x6", fields={"diameter_in": 9.0, "pitch_in": 6.0, "blades": 2, "units_per_pack": 1, "mass_g_each": 12.0},
                        derivation=Derivation.PARSED_HTML, source=src_b)
    da, db = a.to_component_dict(), b.to_component_dict()
    assert da["notes"] == 'cite as: Bench DB (2026-10-10); static CT0 and CP0: median of 3 points; unmapped fields: {"run": "1rd"}' and "notes" not in db
    pub = {src_a.id: src_a.publisher_class, src_b.id: src_b.publisher_class}
    assert parse_component(da).unsourced_fields(pub) == ["blades", "units_per_pack"] and not parse_component(da).is_sourced(pub)  # the schema's defaults have no provenance: the database record alone does not promote
    merged, conflicts = merge_candidates([da, db], pub)
    m = merged[0]
    assert len(merged) == 1 and conflicts == [] and m["ct0"] == 0.1 and m["blades"] == 2 and m["provenance"]["blades"]["source_id"] == src_b.id and m["provenance"]["ct0"]["source_id"] == src_a.id
    assert m["notes"].startswith("merged from 2 documents: https://db.example/p_9x6_static_1rd.txt; https://maker.example/p-9x6") and "cite as: Bench DB (2026-10-10)" in m["notes"]
    assert parse_component(m).is_sourced(pub)  # merged with the maker's record, which states blades and the pack count, it promotes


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
