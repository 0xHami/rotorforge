"""PHY-010: the engine's propeller model against the UIUC wind-tunnel database on small propellers.

The saved subset under fixtures/ingest/uiuc/ (twelve static files and one the page does not link, copied verbatim from the
UIUC-propDB.zip of 2026-11-07, with verbatim-line excerpts of the four volume pages; README there) is read the way the whole
archive was read: the size of each static file from its name checked against the volume page's size line, the blade count
where a name, a page line or a volume introduction states it, ct0 and cp0 as the median over the file's points. Then the
fallback (momentum theory with the policy's figure of merit by diameter) and the coefficient path (PropModel with the file's
ct0 and cp0) against every published point, by diameter class. The subset's report is pinned; the saved report of the whole
archive (catalog_data/reports/validation_uiuc_2026-11-07.json) holds the same per-file results for these files."""
from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from rotorforge_engine import Policy
from rotorforge_engine.catalog.ingest.uiuc_dat import (
    catalogue_readiness,
    page_blades,
    page_files,
    size_line,
    static_blades,
    static_coefficients,
    static_file_name,
    static_records,
    static_size,
)
from rotorforge_engine.physics.prop_validation import DIAMETER_CLASSES, StaticMeasurement, diameter_class, static_points, static_residual_report
from rotorforge_engine.physics.validation import fm_for

REPO = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures" / "ingest" / "uiuc"
REPORT = REPO / "catalog_data" / "reports" / "validation_uiuc_2026-11-07.json"
SQRT_2_PI = math.sqrt(2.0 / math.pi)


@pytest.fixture(scope="module")
def subset() -> tuple[list[dict], list[dict]]:
    return static_records(FIX)


def test_static_file_names_give_what_they_print_and_nothing_more():
    """A static file name gives the propeller (family, size as printed), a blade count when it says '3b', a specimen when it says
    'spec2', and the run. The size stays the printed text: inches, millimetres or inches without the decimal point is the
    volume page's to say. A name without a size gives none; a sweep, geometry or page name is not a static file."""
    assert static_file_name("apcsf_8x3.8_static_2777rd.txt") == {"prop": "apcsf_8x3.8", "key": "apcsf_8x3.8", "family": "apcsf", "size": "8x3.8", "blades": None,
                                                               "specimen": None, "run": "2777rd", "unread": []}
    b3 = static_file_name("da4022_5x3.75_3b_static_0690md.txt")
    assert b3 is not None and (b3["prop"], b3["key"], b3["size"], b3["blades"], b3["specimen"]) == ("da4022_5x3.75_3b", "da4022_5x3.75_3b", "5x3.75", 3, None)
    sp = static_file_name("https://m-selig.ae.illinois.edu/props/volume-2/data/gwsdd_5x4.3_spec2_static_0420rd.txt")
    assert sp is not None and (sp["prop"], sp["key"], sp["size"], sp["specimen"], sp["run"]) == ("gwsdd_5x4.3_spec2", "gwsdd_5x4.3", "5x4.3", 2, "0420rd")  # a specimen is the same propeller
    nr = static_file_name("nr640_5_15deg_3b_static_0696md.txt")
    assert nr is not None and nr["size"] is None and nr["blades"] == 3 and nr["unread"] == ["5", "15deg"]  # '5' alone is not read as inches
    u80 = static_file_name("union_u80_static_0481rd.txt")
    assert u80 is not None and u80["size"] is None and u80["unread"] == ["u80"] and u80["family"] == "union"
    assert static_file_name("ancf_125x6_static_0924od.txt")["size"] == "125x6"  # printed without the decimal point; the page says 12.5 x 6
    for other in ("apcsf_8x3.8_2778rd_4007.txt", "apcsf_9x4.7_geom.txt", "propDB-volume-1.html", "apcsf_8x3.8_static_.txt", "_static_x.txt"):
        assert static_file_name(other) is None, other


def test_volume_page_lines_state_sizes_in_inches_or_millimetres_and_blade_counts():
    """A size or series line of a volume page: D X P in inches (with a qualifier after it), D mm X P mm, a diameter alone
    ('(2.55 in)', '5 in'), a blade count ('(3 blade)', '2-Blade'); a line that states none gives nothing."""
    assert size_line("8 X 3.8") == {"unit": "in", "d": "8", "p": "3.8", "diameter_in": 8.0, "pitch_in": 3.8, "blades": None}
    assert size_line("12.5 x 6")["diameter_in"] == 12.5 and size_line("13 x 6.5")["pitch_in"] == 6.5
    assert size_line("5 X 3.75 (3 blade)") == {"unit": "in", "d": "5", "p": "3.75", "diameter_in": 5.0, "pitch_in": 3.75, "blades": 3}
    assert size_line("2.5 X 0.8 Specimen 2")["diameter_in"] == 2.5 and size_line("5 X 1.58 (-10 deg)")["pitch_in"] == 1.58
    mm = size_line("130 mm X 70 mm")
    assert (mm["unit"], mm["d"], mm["p"]) == ("mm", "130", "70") and mm["diameter_in"] == pytest.approx(130 / 25.4) and mm["pitch_in"] == pytest.approx(70 / 25.4)
    assert size_line("57 mm X 20mm")["diameter_in"] == pytest.approx(57 / 25.4)
    assert size_line("Tri-Turbofan (2.55 in)") == {"unit": "in", "d": "2.55", "p": None, "diameter_in": 2.55, "pitch_in": None, "blades": None}
    assert size_line("5 in")["diameter_in"] == 5.0 and size_line("Tractor (1.85 in)")["diameter_in"] == 1.85
    assert size_line("2-Blade")["blades"] == 2 and size_line("2-Blade")["diameter_in"] is None and size_line("15 deg (4 blade)")["blades"] == 4
    assert size_line("9 X 6 mm")["diameter_in"] is None  # a unit after an inch-style size is not inches
    for none in ("Slow Flyer", "Specimen 1", "15 deg", "Carbon Electric", "", None):
        assert size_line(none)["diameter_in"] is None and size_line(none)["blades"] is None, none


def test_page_files_give_each_link_its_brand_series_and_size_lines():
    """The volume page walker on the saved excerpts: every data link with the brand heading above it, the last line under the
    heading that states no size (series) and the last that states one (size). A series line does not clear the size above it
    (Crazyflie: 'Tractor (1.85 in)' over 'Specimen 1'); a brand heading does. A 'Static' printed without a link links nothing."""
    v2 = page_files((FIX / "volume-2" / "propDB-volume-2.html").read_text())
    assert v2["data/cfnq_45t1_static_1320rd.txt"] == {"brand": "Crazyflie Nano Quadcopter", "series": "Specimen 1", "size": "Tractor (1.85 in)", "label": "Static"}
    assert v2["data/mi_3.2x2.2_static_0519rd.txt"] == {"brand": "Micro Invent", "series": "2-Blade", "size": "3.2 X 2.2", "label": "Static"}
    assert v2["data/kpf_96x70_static_0382rd.txt"]["size"] == "96 mm X 70 mm" and v2["data/da4022_5x3.75_3b_static_0690md.txt"]["size"] == "5 X 3.75 (3 blade)"
    assert v2["data/gwsdd_5x4.3_spec2_static_0420rd.txt"] == {"brand": "GWS", "series": "Direct Drive", "size": "5 X 4.3 Specimen 2", "label": "Static"}
    v1 = page_files((FIX / "volume-1" / "propDB-volume-1.html").read_text())
    assert v1["data/apcsf_8x3.8_static_2777rd.txt"] == {"brand": "APC", "series": "Slow Flyer", "size": "8 X 3.8", "label": "Static"}
    assert "data/magf_10x6_geom.txt" in v1 and "data/magf_10x6_static_pg0728.txt" not in v1  # the page prints 'Static' without a link
    synthetic = ('<h3><span>A</span></h3>\n<font color="#047"><b>9 X 6</b></font>\n<h3><span>B</span></h3>\n'
                 '<b>Data : </b><a href="data/b_9x6_static_1rd.txt">Static</a>\n')
    assert page_files(synthetic)["data/b_9x6_static_1rd.txt"] == {"brand": "B", "series": None, "size": None, "label": "Static"}  # cleared at the heading
    v4 = (FIX / "volume-4" / "propDB-volume-4.html").read_text()
    assert page_blades(v4) == (2, ("This webpage includes wind tunnel measurements for 17 APC Thin Electric 2-bladed, fixed propellers with diameters of 12 to 21 in with "
                                   "various pitch values."))
    assert all(page_blades((FIX / f"volume-{n}" / f"propDB-volume-{n}.html").read_text()) is None for n in (1, 2, 3))  # they state no blade count


def test_static_size_takes_the_size_the_page_confirms_or_leaves_the_file_out():
    """The size of a static file: the name's when the page's line agrees; the page's millimetres converted when the name prints
    them; the page's inches when the name prints them without the decimal point; the page's diameter when the name prints no
    size. Anything else leaves the file out with the reason; nothing is guessed."""
    def size(name: str, line: str | None, linked: bool = True) -> dict:
        info = static_file_name(name)
        assert info is not None
        return static_size(info, {"brand": "X", "series": None, "size": line, "label": "Static"} if linked else None)

    assert size("apcsf_8x3.8_static_2777rd.txt", "8 X 3.8") == {"diameter_in": 8.0, "pitch_in": 3.8, "size_from": "file name 8x3.8 and volume page '8 X 3.8' agree (inches)"}
    kp = size("kpf_96x70_static_0382rd.txt", "96 mm X 70 mm")
    assert kp["diameter_in"] == pytest.approx(96 / 25.4) and kp["pitch_in"] == pytest.approx(70 / 25.4)
    assert kp["size_from"] == "volume page '96 mm X 70 mm' in millimetres, converted at 25.4 mm per inch; the file name prints the millimetres (96x70)"
    assert size("ancf_125x6_static_0924od.txt", "12.5 x 6") == {"diameter_in": 12.5, "pitch_in": 6.0,
                                                                "size_from": "volume page '12.5 x 6' (inches); the file name prints 125x6 without the decimal point"}
    assert size("apce_14x85_static_1014od.txt", "14 x 8.5")[("pitch_in")] == 8.5
    assert size("cfnq_45t1_static_1320rd.txt", "Tractor (1.85 in)") == {"diameter_in": 1.85, "pitch_in": None,
                                                                        "size_from": "volume page 'Tractor (1.85 in)' (inches); the file name prints no size"}
    assert size("magf_10x6_static_pg0728.txt", "10 X 6", linked=False) == {"excluded": "not linked from its volume page"}
    assert size("apcsp_9x6_static_2532rd.txt", "10 X 6") == {"excluded": "the file name's 9x6 and the volume page's '10 X 6' disagree"}
    assert size("kpf_96x70_static_0382rd.txt", "95 mm X 70 mm") == {"excluded": "the file name's 96x70 and the volume page's '95 mm X 70 mm' disagree"}
    assert size("apcsp_9x6_static_2532rd.txt", None) == {"excluded": "the volume page states no D x P above the link to confirm the file name's 9x6"}
    assert size("apcsp_9x6_static_2532rd.txt", "Tractor (9 in)") == {"excluded": "the volume page states no D x P above the link to confirm the file name's 9x6 (size line 'Tractor (9 in)')"}
    assert size("union_u80_static_0481rd.txt", None) == {"excluded": "neither the file name nor the volume page above the link states a diameter"}
    # blades: every statement is kept; statements that disagree leave the count absent
    info = static_file_name("da4022_5x3.75_3b_static_0690md.txt")
    assert info is not None
    page = {"brand": "DA4022", "series": None, "size": "5 X 3.75 (3 blade)", "label": "Static"}
    assert static_blades(info, page, None) == {"blades": 3, "blades_from": "file name infix '3b'; volume page line '5 X 3.75 (3 blade)'"}
    assert static_blades(info, dict(page, size="5 X 3.75 (4 blade)"), None) == {"blades": None, "blades_from": "conflict: 3 (file name infix '3b'); 4 (volume page line '5 X 3.75 (4 blade)')"}
    plain = static_file_name("apcsf_8x3.8_static_2777rd.txt")
    assert plain is not None and static_blades(plain, {"brand": "APC", "series": "Slow Flyer", "size": "8 X 3.8", "label": "Static"}, None) == {"blades": None, "blades_from": None}


def test_static_records_on_the_saved_subset(subset):
    """Twelve static files enter, each with its size, where the size came from, its blade count when stated, and ct0 / cp0 as
    the median over its points (the CAT-030 parser's numbers); the file the page does not link is left out with the reason."""
    records, excluded = subset
    assert excluded == [{"file": "volume-1/data/magf_10x6_static_pg0728.txt", "reason": "not linked from its volume page"}]
    by = {r["file"].rsplit("/", 1)[1]: r for r in records}
    assert len(records) == 12 and sorted(by) == sorted([
        "apccf_7.8x6_static_2825cm.txt", "apcsp_7x6_static_2930cm.txt", "apcsf_8x3.8_static_2777rd.txt", "cfnq_45t1_static_1320rd.txt", "mi_3.2x2.2_static_0519rd.txt",
        "kpf_96x70_static_0382rd.txt", "gwsdd_5x4.3_static_0493rd.txt", "gwsdd_5x4.3_spec2_static_0420rd.txt", "da4022_5x3.75_3b_static_0690md.txt",
        "ancf_9x4_static_0889od.txt", "ancf_125x6_static_0924od.txt", "apce_14x85_static_1014od.txt"])
    for r in records:
        f = FIX / r["file"]
        c = static_coefficients(f.read_text())
        assert (r["ct0"], r["cp0"], r["points"], tuple(r["rpm_range"])) == (c["ct0"], c["cp0"], c["points"], c["rpm_range"]) and len(r["rows"]) == r["points"]
        assert (FIX / r["page"]).is_file() and r["page"] == f"volume-{r['volume']}/propDB-volume-{r['volume']}.html" and r["size_from"]
        assert (r["blades"] is None) == (r["blades_from"] is None)
    sf = by["apcsf_8x3.8_static_2777rd.txt"]
    assert (sf["brand"], sf["series"], sf["size_line"], sf["diameter_in"], sf["pitch_in"], sf["blades"]) == ("APC", "Slow Flyer", "8 X 3.8", 8.0, 3.8, None)
    assert abs(sf["ct0"] - 0.1030) < 1e-9 and abs(sf["cp0"] - 0.0439) < 1e-9 and sf["points"] == 16  # the CAT-030 test's numbers
    assert by["ancf_125x6_static_0924od.txt"]["diameter_in"] == 12.5 and by["apce_14x85_static_1014od.txt"]["pitch_in"] == 8.5
    assert by["kpf_96x70_static_0382rd.txt"]["diameter_in"] == pytest.approx(3.7795, abs=1e-4) and by["cfnq_45t1_static_1320rd.txt"]["pitch_in"] is None
    assert (by["da4022_5x3.75_3b_static_0690md.txt"]["blades"], by["mi_3.2x2.2_static_0519rd.txt"]["blades"], by["apce_14x85_static_1014od.txt"]["blades"]) == (3, 2, 2)
    assert by["mi_3.2x2.2_static_0519rd.txt"]["blades_from"] == "volume page line '2-Blade'"
    assert by["apce_14x85_static_1014od.txt"]["blades_from"].startswith("volume introduction: 'This webpage includes wind tunnel measurements for 17 APC Thin Electric 2-bladed")
    assert sum(r["blades"] is not None for r in records) == 3  # the other nine state no blade count anywhere
    assert by["gwsdd_5x4.3_spec2_static_0420rd.txt"]["key"] == by["gwsdd_5x4.3_static_0493rd.txt"]["key"] == "gwsdd_5x4.3"


def test_the_residuals_are_the_engine_model_against_each_published_point(subset):
    """At every published point the measured thrust and shaft power follow from CT and CP; PropModel predicts the power for that
    thrust. The fallback's error equals FM_point / FM_policy - 1 and the coefficient path's (CT / ct0)^1.5 cp0 / CP - 1, with
    FM = sqrt(2 / pi) CT^1.5 / CP; neither depends on air density. The measured FM of a propeller is PropModel's figure of
    merit with its ct0 and cp0."""
    records, _ = subset
    rec = next(r for r in records if r["file"].endswith("apcsf_8x3.8_static_2777rd.txt"))
    m = StaticMeasurement.from_record(rec)
    pol = Policy()
    fm_pol = fm_for(pol, 8.0)
    assert fm_pol == pytest.approx(float(np.interp(8.0, [3, 5, 7, 10, 15, 21, 30], [0.42, 0.48, 0.55, 0.60, 0.65, 0.70, 0.72]))) and fm_pol == pytest.approx(0.55 + 0.05 / 3)
    pts = static_points(m, pol, 1.225)
    assert len(pts) == 16
    for p in pts:
        fm_point = SQRT_2_PI * p.ct ** 1.5 / p.cp
        assert p.fallback_error == pytest.approx(fm_point / fm_pol - 1.0, abs=1e-12)
        assert p.coefficient_error == pytest.approx((p.ct / m.ct0) ** 1.5 * m.cp0 / p.cp - 1.0, abs=1e-12)
        n, d = p.rpm / 60.0, 8.0 * 0.0254
        assert p.thrust_n == pytest.approx(p.ct * 1.225 * n**2 * d**4) and p.measured_w == pytest.approx(p.cp * 1.225 * n**3 * d**5)
    thin = static_points(m, pol, 0.9)
    assert [round(p.fallback_error, 12) for p in thin] == [round(p.fallback_error, 12) for p in pts]
    assert [round(p.coefficient_error, 12) for p in thin] == [round(p.coefficient_error, 12) for p in pts]
    rep = static_residual_report([m], pol)
    f = rep["files"][0]
    assert f["fm_measured"] == round(SQRT_2_PI * m.ct0 ** 1.5 / m.cp0, 4) == 0.6008 and f["fm_policy"] == round(fm_pol, 4) == 0.5667
    assert f["fallback_error"] == round((SQRT_2_PI * m.ct0 ** 1.5 / m.cp0) / fm_pol - 1.0, 4)
    assert rep["rho"] == pol.air_density_sea_level and rep["fm_table"] == pol.figure_of_merit_by_diameter
    # a point without positive RPM, CT or CP has no power to compare: skipped and counted
    odd = StaticMeasurement("odd", 8.0, 0.1, 0.05, [(3000.0, 0.1, 0.05), (0.0, 0.1, 0.05), (3000.0, -0.01, 0.05)])
    assert len(static_points(odd, pol, 1.225)) == 1 and static_residual_report([odd], pol)["files"][0]["points_skipped"] == 2
    with pytest.raises(ValueError, match="must be above zero"):  # no coefficient, no model: said, not passed
        static_residual_report([StaticMeasurement("bad", 8.0, 0.0, 0.05, [(3000.0, 0.1, 0.05)])], pol)
    assert [diameter_class(d) for d in (1.85, 3.99, 4.0, 5.9, 6.0, 8.0, 9.99, 10.0, 21.0)] == [
        "under 4 in", "under 4 in", "4 to 6 in", "4 to 6 in", "6 to 8 in", "8 to 10 in", "8 to 10 in", "10 in and over", "10 in and over"]
    assert [c[0] for c in DIAMETER_CLASSES] == ["under 4 in", "4 to 6 in", "6 to 8 in", "8 to 10 in", "10 in and over"]


def test_residual_report_on_the_saved_subset_is_pinned(subset):
    """The report on the twelve saved files, nothing tuned: counts, the measured FM and both error distributions per class."""
    records, _ = subset
    rep = static_residual_report([StaticMeasurement.from_record(r) for r in records], Policy())
    assert {k: (v["files"], v["propellers"], v["points"]) for k, v in rep["classes"].items()} == PINNED_COUNTS
    assert {k: v["fm_measured"] for k, v in rep["classes"].items()} == PINNED_FM
    assert {k: v["fallback"] for k, v in rep["classes"].items()} == PINNED_FALLBACK
    assert {k: v["coefficient_points"] for k, v in rep["classes"].items()} == PINNED_COEFFICIENT
    assert rep["overall"]["files"] == 12 and rep["overall"]["propellers"] == 11 and rep["overall"]["fallback"] == PINNED_OVERALL_FALLBACK
    assert rep["measured_fm_by_class"] == PINNED_BY_CLASS
    assert rep["measured_fm_by_pitch_ratio"] == PINNED_BY_PITCH  # cfnq_45t1 states no pitch: eleven files in the bands
    # three of the numbers above, recomputed by hand from the files (median CT and CP, FM = sqrt(2/pi) CT^1.5 / CP, the policy
    # table interpolated): kpf_96x70 (3.78 in) 0.5325 against 0.4434, mi_3.2x2.2 0.5672 against 0.426, apce_14x85 0.7512 against 0.64
    by = {f["file"].rsplit("/", 1)[1]: f for f in rep["files"]}
    assert [(by[n]["fm_measured"], by[n]["fm_policy"], by[n]["fallback_error"]) for n in ("kpf_96x70_static_0382rd.txt", "mi_3.2x2.2_static_0519rd.txt",
                                                                                       "apce_14x85_static_1014od.txt")] == [
        (0.5325, 0.4434, 0.2011), (0.5672, 0.426, 0.3314), (0.7512, 0.64, 0.1738)]


def test_saved_whole_archive_report_holds_these_files_and_adds_up(subset):
    """The saved report of the whole archive names its capture and citation, its counts add up to every static file in the
    archive, its policy table is the policy's, and its per-file results for the twelve saved files are what the code gives."""
    rep = json.loads(REPORT.read_text())
    src = rep["source"]
    assert src["url"] == "https://m-selig.ae.illinois.edu/props/download/UIUC-propDB.zip" and len(src["sha256"]) == 64 and src["retrieved"] == "2026-11-07"
    assert src["citation"].startswith("J.B. Brandt, R.W. Deters, G.K. Ananda, O.D. Dantsker, and M.S. Selig (2026-11-07), UIUC Propeller Database, Vols 1-4")
    assert src["licence"] == "unknown" and "silent" in src["terms"]
    assert rep["files"]["static"] == rep["files"]["used"] + rep["files"]["excluded"] == len(rep["records"]) + len(rep["excluded"])
    assert sum(c["files"] for c in rep["classes"].values()) == rep["overall"]["files"] == rep["files"]["used"]
    assert rep["policy"]["figure_of_merit_by_diameter"] == Policy().figure_of_merit_by_diameter and rep["policy"]["version"] == Policy().version
    records, _ = subset
    mine = static_residual_report([StaticMeasurement.from_record(r) for r in records], Policy())
    saved = {r["file"]: r for r in rep["records"]}
    for f in mine["files"]:
        s = saved[f["file"]]
        for k in ("class", "points", "fm_measured", "fm_policy", "fallback_error", "fallback_points_median", "coefficient_points_median", "coefficient_points_min",
                  "coefficient_points_max"):
            assert s[k] == f[k], (f["file"], k)
    for r in records:
        s = saved[r["file"]]
        assert (s["ct0"], s["cp0"], s["diameter_in"], s["pitch_in"], s["blades"], s["size_from"], s["blades_from"]) == (
            round(r["ct0"], 7), round(r["cp0"], 7), r["diameter_in"], r["pitch_in"], r["blades"], r["size_from"], r["blades_from"])


def test_catalogue_readiness_against_the_required_propeller_fields(subset):
    """Which UIUC records could enter the catalogue: the propeller's required fields (diameter, pitch, blades) as stated, and the
    schema's gate on the record filed as a candidate with every stated field cited to UIUC. A record without a pitch is refused
    by the schema; the rest parse, and none is sourced alone: the pack count is never stated, the blade count mostly not."""
    records, _ = subset
    r = catalogue_readiness(records, date(2026, 11, 7))
    assert r["required"] == ["diameter_in", "pitch_in", "blades"]
    assert r["records"] == 12 and r["stating"] == {"diameter_in": 12, "pitch_in": 11, "blades": 3} and r["stating_all_required"] == 3
    assert r["schema_refuses"] == {"pitch_in": 1} and r["parsed"] == 11
    assert r["sourced"] == 0 and r["unsourced_fields"] == {"units_per_pack": 11, "blades": 8}


# The subset's report (twelve files, policy version 1), computed once by the code above and kept as the expected result.
PINNED_COUNTS = {"under 4 in": (3, 3, 53), "4 to 6 in": (3, 2, 49), "6 to 8 in": (2, 2, 32), "8 to 10 in": (2, 2, 30), "10 in and over": (2, 2, 28)}
PINNED_FM = {"under 4 in": {"median": 0.533, "p10": 0.447, "p90": 0.56}, "4 to 6 in": {"median": 0.572, "p10": 0.506, "p90": 0.59},
             "6 to 8 in": {"median": 0.344, "p10": 0.315, "p90": 0.374}, "8 to 10 in": {"median": 0.587, "p10": 0.576, "p90": 0.598},
             "10 in and over": {"median": 0.733, "p10": 0.719, "p90": 0.748}}
PINNED_FALLBACK = {"under 4 in": {"n": 3, "median": 0.201, "median_abs": 0.201, "p10": 0.052, "p90": 0.305},
                   "4 to 6 in": {"n": 3, "median": 0.191, "median_abs": 0.191, "p10": 0.055, "p90": 0.229},
                   "6 to 8 in": {"n": 2, "median": -0.382, "median_abs": 0.382, "p10": -0.428, "p90": -0.336},
                   "8 to 10 in": {"n": 2, "median": 0.021, "median_abs": 0.039, "p10": -0.01, "p90": 0.052},
                   "10 in and over": {"n": 2, "median": 0.159, "median_abs": 0.159, "p10": 0.147, "p90": 0.171}}
PINNED_COEFFICIENT = {"under 4 in": {"n": 53, "median": -0.008, "median_abs": 0.037, "p10": -0.105, "p90": 0.062},
                      "4 to 6 in": {"n": 49, "median": -0.014, "median_abs": 0.026, "p10": -0.129, "p90": 0.026},
                      "6 to 8 in": {"n": 32, "median": -0.009, "median_abs": 0.034, "p10": -0.086, "p90": 0.087},
                      "8 to 10 in": {"n": 30, "median": 0.0, "median_abs": 0.04, "p10": -0.134, "p90": 0.106},
                      "10 in and over": {"n": 28, "median": 0.017, "median_abs": 0.053, "p10": -0.192, "p90": 0.067}}
PINNED_OVERALL_FALLBACK = {"n": 12, "median": 0.102, "median_abs": 0.183, "p10": -0.293, "p90": 0.234}
PINNED_BY_CLASS = [{"class": "under 4 in", "diameter_in": 3.2, "fm_measured": 0.533, "files": 3, "fm_policy": 0.426, "pitch_ratio": 0.71},
                   {"class": "4 to 6 in", "diameter_in": 5.0, "fm_measured": 0.572, "files": 3, "fm_policy": 0.48, "pitch_ratio": 0.86},
                   {"class": "6 to 8 in", "diameter_in": 7.4, "fm_measured": 0.344, "files": 2, "fm_policy": 0.557, "pitch_ratio": 0.81},
                   {"class": "8 to 10 in", "diameter_in": 8.5, "fm_measured": 0.587, "files": 2, "fm_policy": 0.575, "pitch_ratio": 0.46},
                   {"class": "10 in and over", "diameter_in": 13.25, "fm_measured": 0.733, "files": 2, "fm_policy": 0.633, "pitch_ratio": 0.54}]
PINNED_BY_PITCH = [{"band": "under 0.5", "files": 3, "fm_measured": 0.601, "fallback_median": 0.06},
                   {"band": "0.5 to 0.75", "files": 3, "fm_measured": 0.567, "fallback_median": 0.201},
                   {"band": "0.75 to 1.0", "files": 5, "fm_measured": 0.49, "fallback_median": 0.021},
                   {"band": "1.0 and over", "files": 0, "fm_measured": None, "fallback_median": None}]
