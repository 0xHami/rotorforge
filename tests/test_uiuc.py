"""UIUC propeller data parser (CAT-030) on saved UIUC files: a static file (RPM, CT, CP) to ct0 and cp0, a sweep file (J, CT, CP,
eta) to the J curves at its RPM, the volume 1 page to brand, series and size per data file. And what the parser says about a
record (the citation UIUC asks for) reaching the written record and surviving a merge. The UIUC captures are kept once, with
the acquisition fixtures (tests_scrape/fixtures/m-selig.ae.illinois.edu, README there)."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from rotorforge_engine.catalog.ingest.base import CandidateRecord, make_source
from rotorforge_engine.catalog.ingest.merge import merge_candidates
from rotorforge_engine.catalog.ingest.uiuc_dat import citation, parse_uiuc, parse_volume_index, prop_from_filename, propeller_name, static_coefficients, sweep_curves, volume_of
from rotorforge_engine.schema import Derivation, PublisherClass, parse_component

UIUC_FIX = Path(__file__).resolve().parents[1] / "tests_scrape" / "fixtures" / "m-selig.ae.illinois.edu"


def _half_unit(token: str) -> float:
    """Half a unit in the last published digit: the rounding of a figure printed as `token`."""
    return 0.5 * 10 ** -len(token.split(".")[1]) if "." in token else 0.5


def test_uiuc_static_file_gives_median_coefficients_with_their_spread():
    """The saved static file (RPM, CT, CP): ct0 and cp0 as the median over its 16 RPM points, the spread and the RPM range; the
    file name names the propeller."""
    text = (UIUC_FIX / "apcsf_8x3.8_static_2777rd.txt").read_text()
    d = parse_uiuc(text)
    assert d["kind"] == "static" and d["columns"] == ["RPM", "CT", "CP"] and len(d["rows"]) == 16 and d["rows"][0] == [3030.0, 0.0951, 0.0415]
    s = static_coefficients(text)
    assert s["points"] == 16 and s["rpm_range"] == (3030.0, 7015.0) and s["rows"][-1] == {"rpm": 7015.0, "ct": 0.1143, "cp": 0.0481}
    assert abs(s["ct0"] - 0.1030) < 1e-9 and abs(s["cp0"] - 0.0439) < 1e-9  # sixteen points: the median is the mean of the eighth and ninth
    assert abs(s["ct_spread"] - (0.1143 - 0.0951) / 0.1030) < 1e-6 and abs(s["cp_spread"] - (0.0481 - 0.0415) / 0.0439) < 1e-6
    assert sweep_curves(text)["points"] == 0  # a static file is not a sweep
    # the file name: family code, size in inches, kind, run; from a URL, a path or a bare name
    assert prop_from_filename("apcsf_8x3.8_static_2777rd.txt") == {"stem": "apcsf_8x3.8", "family": "apcsf", "diameter_in": 8.0, "pitch_in": 3.8, "kind": "static",
                                                                    "run": "2777rd", "rpm": None}
    sweep = prop_from_filename("https://m-selig.ae.illinois.edu/props/volume-1/data/apcsf_8x3.8_2778rd_4007.txt?x=1")
    assert sweep is not None and sweep["kind"] == "sweep" and sweep["run"] == "2778rd" and sweep["rpm"] == 4007 and sweep["stem"] == "apcsf_8x3.8"
    kt, geom, tg = prop_from_filename("data/apcsf_9x4.7_static_kt1032.txt"), prop_from_filename("ma_9x4_geom.txt"), prop_from_filename("zin_11x7_3012TG_5002.txt")
    assert kt is not None and kt["run"] == "kt1032" and geom is not None and geom["kind"] == "geometry" and geom["run"] is None and tg is not None and tg["run"] == "3012TG"
    cf, ff, odd = prop_from_filename("apccf_7.4x8.25_2884cm_4019.txt"), prop_from_filename("apc29ff_9x4_2470jb_5008.txt"), prop_from_filename("ance_8.5x6_oddsuffix.txt")
    assert cf is not None and (cf["diameter_in"], cf["pitch_in"]) == (7.4, 8.25) and ff is not None and ff["family"] == "apc29ff"
    assert odd is not None and odd["kind"] == "unknown" and odd["run"] == "oddsuffix"
    assert prop_from_filename("propDB.html") is None and prop_from_filename("PER3_10x45MR.dat") is None and prop_from_filename("propDB-volume-1.html") is None
    assert volume_of("https://m-selig.ae.illinois.edu/props/volume-2/data/x_9x6_geom.txt") == "2" and volume_of("https://m-selig.ae.illinois.edu/props/propDB.html") is None
    assert propeller_name("APC", "Slow Flyer", "apcsf_8x3.8") == "APC Slow Flyer 8x3.8" and propeller_name("Zingali", None, "zin_9x6") == "Zingali 9x6"
    c = citation(date(2026, 11, 7))
    assert c.startswith("J.B. Brandt, R.W. Deters, G.K. Ananda, O.D. Dantsker, and M.S. Selig (2026-11-07), UIUC Propeller Database, Vols 1-4, University of Illinois")
    assert c.endswith("Department of Aerospace Engineering, retrieved from https://m-selig.ae.illinois.edu/props/propDB.html")


def test_uiuc_sweep_file_gives_the_j_curves_at_its_rpm_as_published():
    """The saved sweep file (J, CT, CP, eta at 4007 RPM): every row in the parallel curves, negative thrust past the windmill point
    kept; its eta column equals J CT / CP within the rounding of the printed figures, the standard coefficients' relation."""
    text = (UIUC_FIX / "apcsf_8x3.8_2778rd_4007.txt").read_text()
    d = parse_uiuc(text)
    assert d["kind"] == "sweep" and d["columns"] == ["J", "CT", "CP", "eta"] and len(d["rows"]) == 15
    c = sweep_curves(text)
    assert c["points"] == 15 and c["j_range"] == (0.174, 0.808) and c["j_curve"][:3] == [0.174, 0.218, 0.263]
    assert c["ct_curve"] is not None and c["cp_curve"] is not None and c["eta_curve"] is not None
    assert (c["ct_curve"][0], c["cp_curve"][0], c["eta_curve"][0]) == (0.0828, 0.0409, 0.352) and (c["ct_curve"][-1], c["eta_curve"][-1]) == (-0.0458, -6.085)
    assert sum(1 for ct in c["ct_curve"] if ct < 0) == 4  # the last four rows windmill: published, so kept
    assert static_coefficients(text)["ct0"] is None  # a sweep is not a static file
    for line in text.splitlines()[1:]:
        tj, tct, tcp, teta = line.split()
        j, ct, cp, eta = map(float, (tj, tct, tcp, teta))
        bound = abs(j * ct / cp) * (_half_unit(tj) / j + _half_unit(tct) / abs(ct) + _half_unit(tcp) / cp) + _half_unit(teta)
        assert abs(eta - j * ct / cp) <= bound, line
    # no header, an empty file, a header naming neither layout: kind unknown, no rows; a short or broken row is skipped, not padded
    assert parse_uiuc("3030 0.0951 0.0415\n") == {"kind": "unknown", "columns": [], "rows": []} and parse_uiuc("")["kind"] == "unknown"
    assert parse_uiuc("RPM CT\n3030 0.0951\n") == {"kind": "unknown", "columns": ["RPM", "CT"], "rows": []}
    assert parse_uiuc("X Y Z\n0.15 0.109 27.5\n") == {"kind": "unknown", "columns": ["X", "Y", "Z"], "rows": []}
    assert parse_uiuc("RPM CT CP\n3030 0.0951\n3226 0.0963 0.0415\nend of data\n")["rows"] == [[3226.0, 0.0963, 0.0415]]
    assert static_coefficients("RPM CT CP\n") == {"ct0": None, "cp0": None, "ct_spread": None, "cp_spread": None, "points": 0, "rpm_range": None, "rows": []}
    assert sweep_curves("J CT CP\n0.2 0.09 0.04\n")["eta_curve"] is None  # no efficiency column: none reported


def test_uiuc_volume_page_files_every_data_link_under_brand_series_and_size():
    """The saved volume 1 excerpt (20 propellers, one per series): every data link with the brand heading, series line and size above it."""
    entries = parse_volume_index((UIUC_FIX / "propDB-volume-1_excerpt.html").read_text())
    kinds = [e["kind"] for e in entries]
    # 139 links in the excerpt (20 static, 111 sweep, 8 geometry); the whole page lists 139 propellers, an unrelated count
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
    assert by_stem["apc29ff_9x4"]["series"] == "29 Free Flight" and by_stem["rusp_11x4"]["brand"] == "Rev Up" and by_stem["mae_9x6"]["series"] == "Electric"
    assert by_stem["kyosho_9x6"]["series"] == "Kyosho" and len({e["family"] for e in entries}) == 19
    assert [e["rpm"] for e in entries if e["stem"] == "kyosho_9x6"].count(5002) == 2  # two runs at one RPM: both filed
    assert parse_volume_index('<html><body><b>Data : </b><a href="data/x_9x6_geom.txt">Geometry</a></body></html>') == []  # a link before any brand heading is not filed


def test_candidate_notes_reach_the_record_and_survive_a_merge_once():
    """What a parser says about a record (a citation the publisher asks for, a fallback it named) is written with the record; a merge
    keeps each document's notes, a note two documents share once. A database record states no blade count: it promotes only merged
    with the maker's record of the same brand and MPN."""
    src_s = make_source("https://db.example/p_9x6_static_1rd.txt", "Bench DB", PublisherClass.PRO_DATABASE, retrieved_at=date(2026, 10, 10))
    src_j = make_source("https://db.example/p_9x6_2rd_5000.txt", "Bench DB", PublisherClass.PRO_DATABASE, retrieved_at=date(2026, 10, 10))
    src_m = make_source("https://maker.example/p-9x6", "Maker", PublisherClass.MANUFACTURER, retrieved_at=date(2026, 10, 10))
    cite = "cite as: Bench DB (2026-10-10)"
    static = CandidateRecord(category="propeller", brand="Maker", mpn="P-9X6", name="Maker P 9x6", fields={"diameter_in": 9.0, "pitch_in": 6.0, "ct0": 0.1, "cp0": 0.05},
                             derivation=Derivation.PARSED_DAT, source=src_s, unmapped={"run": "1rd"}, notes=[cite, "static CT0 and CP0: median of 3 points"])
    sweep = CandidateRecord(category="propeller", brand="Maker", mpn="P-9X6", name="Maker P 9x6",
                            fields={"diameter_in": 9.0, "pitch_in": 6.0, "j_curve": [0.2, 0.4], "ct_curve": [0.09, 0.06], "cp_curve": [0.045, 0.04]},
                            derivation=Derivation.PARSED_DAT, source=src_j, notes=[cite, "advance-ratio sweep at 5000 RPM"])
    maker = CandidateRecord(category="propeller", brand="Maker", mpn="P-9X6", name="Maker P 9x6",
                            fields={"diameter_in": 9.0, "pitch_in": 6.0, "blades": 2, "units_per_pack": 1, "mass_g_each": 12.0}, derivation=Derivation.PARSED_HTML, source=src_m)
    ds, dj, dm = static.to_component_dict(), sweep.to_component_dict(), maker.to_component_dict()
    assert ds["notes"] == 'cite as: Bench DB (2026-10-10); static CT0 and CP0: median of 3 points; unmapped fields: {"run": "1rd"}' and "notes" not in dm
    pub = {s.id: s.publisher_class for s in (src_s, src_j, src_m)}
    assert parse_component(ds).unsourced_fields(pub) == ["blades"] and not parse_component(ds).is_sourced(pub)  # the blade default has no provenance; no pack size is assumed
    alone, _ = merge_candidates([ds, dj], pub)
    assert len(alone) == 1 and not parse_component(alone[0]).is_sourced(pub)  # the database's own files together still state no blade count
    merged, conflicts = merge_candidates([ds, dj, dm], pub)
    m = merged[0]
    assert len(merged) == 1 and conflicts == [] and m["ct0"] == 0.1 and m["j_curve"] == [0.2, 0.4] and m["blades"] == 2
    assert m["provenance"]["blades"]["source_id"] == src_m.id and m["provenance"]["ct0"]["source_id"] == src_s.id and m["provenance"]["j_curve"]["source_id"] == src_j.id
    assert m["notes"] == ("merged from 3 documents: https://db.example/p_9x6_static_1rd.txt; https://db.example/p_9x6_2rd_5000.txt; https://maker.example/p-9x6; "
                          'cite as: Bench DB (2026-10-10); static CT0 and CP0: median of 3 points; unmapped fields: {"run": "1rd"}; advance-ratio sweep at 5000 RPM')
    assert parse_component(m).is_sourced(pub)  # merged with the maker's record, which states blades and the pack count, it promotes
