"""The UIUC adapter (CAT-030) on saved pages: the volume 1 page as the seed files every static and sweep data file under the
propeller the page lists it for; the saved static and sweep files of the APC Slow Flyer 8x3.8 become two candidates on one
component id, each citing UIUC as the index page asks. A record carries the size, ct0 and cp0 or the J curves, and nothing UIUC
does not publish, so it never promotes alone. Nothing here opens the network (the conftest blocks sockets)."""
from __future__ import annotations

from datetime import date

import pytest

from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.catalog.ingest.merge import merge_candidates
from rotorforge_engine.catalog.ingest.uiuc_dat import citation, parse_volume_index
from rotorforge_engine.schema.components import parse_component
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import adapter_for_url
from rotorforge_scrape.adapters.databases import UIUC
from rotorforge_scrape.adapters.databases.uiuc import FAMILIES, VOLUME_PAGES
from rotorforge_scrape.frontier import Frontier

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

HOST = "m-selig.ae.illinois.edu"
VOL1 = VOLUME_PAGES[0]
DATA = f"https://{HOST}/props/volume-1/data/"
STATIC = DATA + "apcsf_8x3.8_static_2777rd.txt"
SWEEP = DATA + "apcsf_8x3.8_2778rd_4007.txt"
LAST_MODIFIED = "Sat, 30 May 2015 19:11:12 GMT"  # both saved files, as the server answered on 2026-11-07


def capture(url: str, content_type: str = "text/plain") -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 7), content_type=content_type, sha256="0" * 64, path="/tmp/x.txt")


def test_uiuc_adapter_is_built_with_the_volume_pages_as_seeds_and_names_files_by_propeller():
    """Status built, the four volume pages as seeds, the register row permits them; the MPN is the propeller stem of a data-file name."""
    reg = Register()
    assert UIUC.status == "built" and UIUC.seeds == VOLUME_PAGES and len(VOLUME_PAGES) == 4 and UIUC.kind == "database"
    assert UIUC.publisher_class is PublisherClass.PRO_DATABASE and UIUC.licence is Licence.UNKNOWN and UIUC.route is AccessRoute.HTTP and "silent" in UIUC.note
    assert all(reg.check(u).publisher.startswith("UIUC") for u in (*VOLUME_PAGES, STATIC))
    assert UIUC.extra["bulk_download"].endswith("UIUC-propDB.zip") and UIUC.extra["citation"].startswith("cite as: J.B. Brandt") and "<date downloaded>" in UIUC.extra["citation"]
    # the propeller stem of a data-file name is the MPN, shared by its static, sweep and geometry files; a volume or index page has none
    assert UIUC.category_of() == "propeller" and UIUC.mpn_of(STATIC) == UIUC.mpn_of(SWEEP) == UIUC.mpn_of("apcsf_8x3.8_geom.txt") == "APCSF_8X3.8"
    assert UIUC.mpn_of(None, None, "apccf_7.4x8.25_2884cm_4019.txt") == "APCCF_7.4X8.25"
    assert UIUC.mpn_of("propDB.html") is None and UIUC.mpn_of(VOL1) is None and UIUC.mpn_of("PER3_10x45MR.dat") is None
    assert UIUC.is_product_url(STATIC) and not UIUC.is_product_url(VOL1) and adapter_for_url(STATIC).name == "uiuc"
    assert "parse_many" not in type(UIUC).__dict__  # one file per capture: refresh_specs takes the one-candidate path
    # the brand / series table parse_specs reads agrees with the page for every family code of volume 1 (the excerpt lists all nineteen)
    entries = parse_volume_index(fixture_text(HOST, "propDB-volume-1_excerpt.html"))
    assert {e["family"] for e in entries} == set(FAMILIES) and all(FAMILIES[e["family"]] == (e["brand"], e["series"]) for e in entries)


def test_uiuc_discovers_the_data_files_and_files_cited_candidates_that_do_not_promote_alone(tmp_path):
    """Discovery on the volume 1 excerpt files every static and sweep file with its propeller; refresh parses the saved static and
    sweep files into two candidates on one component id, each with the UIUC citation in its notes and on its source; neither,
    nor both merged, promotes (no blade count, no pack count)."""
    sess = FakeSession()
    sess.add(VOL1, 200, fixture_text(HOST, "propDB-volume-1_excerpt.html"))
    sess.add(STATIC, 200, fixture_bytes(HOST, "apcsf_8x3.8_static_2777rd.txt"), "text/plain", **{"Last-Modified": LAST_MODIFIED})
    sess.add(SWEEP, 200, fixture_bytes(HOST, "apcsf_8x3.8_2778rd_4007.txt"), "text/plain", **{"Last-Modified": LAST_MODIFIED})
    rt = make_runtime(tmp_path, sess)
    rep = jobs.discover("uiuc", rt=rt)
    # the excerpt links 20 static, 111 sweep and 8 geometry files: the geometry files are left out (no schema field); volumes 2 to 4 are not in the fixture set
    assert rep["added"] == 131 and sess.urls() == list(VOLUME_PAGES)
    assert len(rep["errors"]) == 3 and all(e.startswith(u) for e, u in zip(sorted(rep["errors"]), VOLUME_PAGES[1:], strict=True))
    fr = Frontier(rt.settings.frontier_dir, "uiuc")
    rec = fr.records[STATIC]
    assert rec.kind == "product" and rec.parent_url == VOL1
    assert rec.meta == {"category": "propeller", "mpn": "APCSF_8X3.8", "title": "APC Slow Flyer 8x3.8", "brand": "APC", "series": "Slow Flyer", "file": "static", "run": "2777rd",
                        "rpm": None, "volume": "1", "reference": 4, "volume_page": VOL1, "size_line": "8 X 3.8", "volume_blades": None}  # the page's lines: CAT-039
    sw = fr.records[SWEEP].meta
    assert sw["file"] == "sweep" and sw["rpm"] == 4007 and sw["run"] == "2778rd" and sw["mpn"] == "APCSF_8X3.8" and sw["title"] == "APC Slow Flyer 8x3.8"
    assert not any(u.endswith("_geom.txt") for u in fr.records) and VOL1 not in fr.records and all(u.startswith(DATA) for u in fr.records)
    assert all(r.meta["category"] == "propeller" and r.meta["mpn"] and r.meta["title"] for r in fr.records.values())
    assert fr.records[DATA + "ma_9x4_static_rd0894.txt"].meta["title"] == "Master Airscrew 9x4" and fr.records[DATA + "zin_9x6_static_2593rd.txt"].meta["brand"] == "Zingali"
    # refresh: the two saved files are parsed, the other 129 answer 404 and are marked gone; nothing is held, nothing fails
    rep = jobs.refresh_specs("uiuc", rt=rt)
    assert rep["fetched"] == 2 and rep["gone"] == 129 and rep["held"] == [] and rep["errors"] == [] and rep["candidates"] == 2
    sources, comps = read_candidates(rep["candidates_file"])
    src = {s.url: s for s in sources}
    by_url = {c["datasheet_url"]: c for c in comps}
    s, j = by_url[STATIC], by_url[SWEEP]
    for c in (s, j):
        so = src[c["datasheet_url"]]
        assert so.publisher == "UIUC Applied Aerodynamics Group" and so.publisher_class is PublisherClass.PRO_DATABASE and so.terms.value == "silent" and so.cost.value == "free"
        assert so.retrieved_at == date.fromisoformat(c["capture"]["fetched_at"]) and so.title == c["datasheet_url"].rsplit("/", 1)[-1]
        # the citation the index page asks for, dated the day the file was downloaded, on the source and first in the record's notes
        assert so.note == "cite as: " + citation(so.retrieved_at) and c["notes"].startswith(so.note) and "UIUC Propeller Database, Vols 1-4" in c["notes"]
        assert c["brand"] == "APC" and c["mpn"] == "APCSF_8X3.8" and c["name"] == "APC Slow Flyer 8x3.8" and c["diameter_in"] == 8.0 and c["pitch_in"] == 3.8
        assert all(p["derivation"] == "parsed_dat" and p["source_id"] == so.id for p in c["provenance"].values()) and c["capture"]["url"] == c["datasheet_url"]
        assert not {"blades", "mass_g_each", "units_per_pack", "mount", "bore_mm", "material"} & set(c)  # UIUC publishes none of these
        comp = parse_component({k: v for k, v in c.items() if k != "capture"})
        pub = {x.id: x.publisher_class for x in sources}
        assert comp.unsourced_fields(pub) == ["blades", "units_per_pack"] and not comp.is_sourced(pub)  # the schema's defaults have no provenance: never promotes alone
    assert s["id"] == j["id"] and s["id"].startswith("RF-PRP-")  # one component id across a propeller's files
    assert set(s["provenance"]) == {"diameter_in", "pitch_in", "ct0", "cp0"} and abs(s["ct0"] - 0.1030) < 1e-9 and abs(s["cp0"] - 0.0439) < 1e-9
    assert "median of 16 wind-tunnel points from 3030 to 7015 RPM (run 2777rd), spread ct 0.19 cp 0.15" in s["notes"] and '"volume": "1", "file": "static"' in s["notes"]
    assert set(j["provenance"]) == {"diameter_in", "pitch_in", "j_curve", "ct_curve", "cp_curve"} and "ct0" not in j
    assert len(j["j_curve"]) == len(j["ct_curve"]) == len(j["cp_curve"]) == 15 and (j["j_curve"][0], j["ct_curve"][-1], j["cp_curve"][0]) == (0.174, -0.0458, 0.0409)
    assert "advance-ratio sweep at 4007 RPM (run 2778rd): 15 points, J 0.174 to 0.808" in j["notes"] and '"rpm": "4007"' in j["notes"]
    # the two files merged: the static coefficients and the curves on one record, the citation once, and still no blade count
    merged, conflicts = merge_candidates(comps, {x.id: x.publisher_class for x in sources})
    m = merged[0]
    assert len(merged) == 1 and conflicts == [] and m["ct0"] == s["ct0"] and m["j_curve"] == j["j_curve"] and m["notes"].count("cite as:") == 1
    assert "median of 16" in m["notes"] and "sweep at 4007 RPM" in m["notes"] and not parse_component(m).is_sourced({x.id: x.publisher_class for x in sources})


def test_uiuc_parse_specs_reads_every_name_and_only_the_layouts_it_knows():
    """With the volume page's lines for the file (the frontier meta discovery writes): a geometry file and a suffix that names no
    layout give the size only; a static or sweep file without rows files nothing beyond the size; brand and series are the page's.
    Without those lines the record is held: the file name alone never gives the size (CAT-039, test_uiuc_sizes.py). A name that
    is not UIUC's is refused."""
    def page(size: str, brand: str = "APC", series: str | None = "Slow Flyer", volume: int = 1) -> dict:
        return {"volume_page": VOLUME_PAGES[volume - 1], "brand": brand, "series": series, "size_line": size, "volume_blades": None}

    geom = UIUC.parse_specs(capture(DATA + "apcsf_9x4.7_geom.txt"), b"anything at all", "propeller", "APCSF_9X4.7", meta=page("9 X 4.7"))
    assert geom.fields == {"diameter_in": 9.0, "pitch_in": 4.7} and geom.name == "APC Slow Flyer 9x4.7" and geom.brand == "APC" and any("has no field" in n for n in geom.notes)
    assert geom.notes[0] == "cite as: " + citation(date(2026, 11, 7)) and geom.source is not None and geom.source.note == geom.notes[0]
    assert geom.unmapped == {"volume": "1", "file": "geometry", "run": ""} and geom.derivation.value == "parsed_dat"
    odd = UIUC.parse_specs(capture(DATA + "ance_8.5x6_oddsuffix.txt"), b"RPM CT CP\n3000 0.1 0.05\n", "propeller", "ANCE_8.5X6", meta=page("8.5 X 6", "Aeronaut", "Carbon Electric"))
    assert odd.fields == {"diameter_in": 8.5, "pitch_in": 6.0} and odd.brand == "Aeronaut" and any("not recognised" in n for n in odd.notes)  # the body is not read
    newco = f"https://{HOST}/props/volume-2/data/newco_9x6_static_0001xx.txt"
    other = UIUC.parse_specs(capture(newco), b"RPM CT CP\n3000 0.1 0.05\n", "propeller", "NEWCO_9X6", meta=page("9 X 6", "Newco", None, 2))
    assert other.brand == "Newco" and other.name == "Newco 9x6" and other.unmapped["volume"] == "2" and other.fields["ct0"] == 0.1
    alone = UIUC.parse_specs(capture(newco), b"RPM CT CP\n3000 0.1 0.05\n", "propeller", "NEWCO_9X6")  # no page lines: held, the code names it
    assert alone.fields == {} and alone.brand == "NEWCO" and (is_held(alone) or "").startswith("size unsettled: the volume page's line for this file is not known")
    empty = UIUC.parse_specs(capture(STATIC), b"RPM CT CP\n", "propeller", "APCSF_8X3.8", meta=page("8 X 3.8"))
    assert empty.fields == {"diameter_in": 8.0, "pitch_in": 3.8} and any("no coefficients filed" in n for n in empty.notes)  # no rows: no coefficient, no guess
    flat = UIUC.parse_specs(capture(SWEEP), b"J CT CP eta\n", "propeller", "APCSF_8X3.8", "APC Slow Flyer 8x3.8", meta=page("8 X 3.8"))
    assert flat.fields == {"diameter_in": 8.0, "pitch_in": 3.8} and flat.unmapped["rpm"] == "4007" and any("no curves filed" in n for n in flat.notes)
    with pytest.raises(ValueError, match="not a UIUC data file name"):
        UIUC.parse_specs(capture(VOL1, "text/html"), b"<html></html>", "propeller", "X")
