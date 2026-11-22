"""PHY-010, PHY-011: the engine's propeller model against the UIUC wind-tunnel database on small propellers.

The saved subset under fixtures/ingest/uiuc/ (twelve static files and one the page does not link, copied verbatim from the
UIUC-propDB.zip of 2026-11-07, with verbatim-line excerpts of the four volume pages; README there) is read the way the whole
archive was read: the size of each static file from its name checked against the volume page's size line, the blade count
where a name, a page line or a volume introduction states it, ct0 and cp0 as the median over the file's points. Then the
fallback (momentum theory with the policy's figure of merit by diameter, times its factor by diameter and pitch ratio when the
file states a pitch, PHY-011), the fallback by diameter alone (PHY-010's) and the coefficient path (PropModel with the file's
ct0 and cp0) against every published point, by diameter class and by pitch-ratio class. The subset's report is pinned.

The saved report of the whole archive (catalog_data/reports/validation_uiuc_2026-11-07.json) names the capture the README
names, with the sha256 pinned here. Every number in it is computed again from its own 262 records, whose points (rows) are the
published ones: by the engine's report code for every block (the pitch-factor fit included), and by the formulas alone for the
headline numbers of both fallbacks. Every record's size, blade count, propeller, key and run, and where each came from, are
computed again from its file name and its page lines by the code that read the archive. Its results are pinned, and every value is held by the sha256 of its block, the file being
the script's own serialisation of them. Where the capture itself is at hand (RAW_DIR, a KRC machine), the script rebuilds
the saved report byte for byte from the zip, and the data files and the page excerpts are checked against it. The script itself
is run on a zip of the saved subset, and it stops when the zip is not the one its capture row records."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import math
import os
import re
import shutil
import zipfile
from datetime import date
from pathlib import Path
from statistics import median
from types import ModuleType

import numpy as np
import pytest
from scipy.stats import spearmanr

from rotorforge_engine import Policy
from rotorforge_engine.catalog.ingest.uiuc_dat import (
    ARCHIVE_URL,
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
from rotorforge_engine.physics.prop_validation import (
    DIAMETER_CLASSES,
    PITCH_RATIO_BANDS,
    StaticMeasurement,
    diameter_class,
    fit_pitch_factor,
    static_points,
    static_residual_report,
)
from rotorforge_engine.physics.validation import fm_for

REPO = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures" / "ingest" / "uiuc"
REPORT = REPO / "catalog_data" / "reports" / "validation_uiuc_2026-11-07.json"
SAVED_POLICY = REPO / "catalog_data" / "policy" / "default.json"
SCRIPT = REPO / "scripts" / "uiuc_sweep.py"
HOST = "m-selig.ae.illinois.edu"
SQRT_2_PI = math.sqrt(2.0 / math.pi)
ARCHIVE_SHA256 = "089b66db10391b9a3ad53aac1b95fa63d24bb7130f0dc1e6a4e7d971c5645995"  # the capture of 2026-11-07 that the README names
EXCERPT_LINES = {1: (78, 935), 2: (79, 614), 3: (64, 375), 4: (45, 221)}  # volume: (lines of the excerpt, lines of the whole page), as the README states
MEMBER = re.compile(r"UIUC-propDB/volume-[^/]+/(?:data/[^/]*_static_[^/]*\.txt|propDB-volume-[^/]+\.html)")  # the members the sweep reads and verifies
PER_FILE = ("class", "pitch_ratio", "pitch_class", "points", "points_skipped", "fm_measured", "fm_policy", "fm_by_diameter", "pitch_factor", "fallback_error",
            "fallback_error_diameter_only", "fallback_points_median", "fallback_points_median_diameter_only", "coefficient_points_median",
            "coefficient_points_min", "coefficient_points_max")
AS_READ = ("page", "volume", "brand", "series", "size_line", "prop", "key", "run", "diameter_in", "pitch_in", "size_from", "blades", "blades_from", "rpm_range", "rows")


@pytest.fixture(scope="module")
def subset() -> tuple[list[dict], list[dict]]:
    return static_records(FIX)


@pytest.fixture(scope="module")
def sweep() -> ModuleType:
    """scripts/uiuc_sweep.py, the command line that wrote the saved report, loaded as a module (scripts/ is not a package)."""
    spec = importlib.util.spec_from_file_location("uiuc_sweep", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _saved() -> dict:
    return json.loads(REPORT.read_text())


def _digest(value: object) -> str:
    """The sha256 of a value as compact JSON (no spaces) in its own key order, so a reordered key changes it too."""
    return hashlib.sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()


def _capture() -> tuple[Path, dict] | None:
    """The captured archive under RAW_DIR (default catalog_data/raw) and its row in the host's capture index (the fetch that
    saved it: the earliest 200 row of the archive URL with its sha256), when this machine holds both."""
    host = Path(os.environ.get("RAW_DIR") or REPO / "catalog_data" / "raw") / HOST
    z, idx = host / f"{ARCHIVE_SHA256}.zip", host / "index.jsonl"
    if not (z.is_file() and idx.is_file()):
        return None
    rows = [r for r in (json.loads(line) for line in idx.read_text().splitlines() if line.strip())
            if (r.get("url"), r.get("sha256"), r.get("status")) == (ARCHIVE_URL, ARCHIVE_SHA256, 200)]
    return (z, min(rows, key=lambda r: r["fetched_at"])) if rows else None


def _subset_members() -> dict[str, bytes]:
    """The saved subset as members of the archive's layout: its 13 static data files and 4 page excerpts under UIUC-propDB/."""
    files = sorted([*FIX.glob("volume-*/data/*_static_*.txt"), *FIX.glob("volume-*/propDB-volume-*.html")])
    return {f"UIUC-propDB/{f.relative_to(FIX).as_posix()}": f.read_bytes() for f in files}


def _zip(members: dict[str, bytes]) -> bytes:
    """A zip of the members, each dated as the archive's Last-Modified, so the same members give the same bytes."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in members.items():
            zf.writestr(zipfile.ZipInfo(name, date_time=(2022, 6, 27, 21, 31, 48)), data)
    return buf.getvalue()


def _raw_dir(base: Path, archive: bytes, **row: object) -> tuple[Path, Path]:
    """A RAW_DIR under base laid out as the capture store writes one: the archive saved as <host>/<sha256>.zip and its row in the
    host's index.jsonl, the row's path naming the file under another RAW_DIR (another machine's); row overrides any field.
    -> (the RAW_DIR, the zip)."""
    sha = hashlib.sha256(archive).hexdigest()
    host = base / "raw" / HOST
    host.mkdir(parents=True)
    z = host / f"{sha}.zip"
    z.write_bytes(archive)
    rec = {"sha256": sha, "path": f"/another/machine/catalog_data/raw/{HOST}/{sha}.zip", "url": ARCHIVE_URL, "host": HOST, "fetched_at": "2026-11-07T17:42:19+00:00",
           "status": 200, "content_type": "application/zip", "headers": {"last-modified": "Mon, 27 Jun 2022 21:31:48 GMT"}, "size": len(archive), **row}
    (host / "index.jsonl").write_text(json.dumps(rec) + "\n")
    return base / "raw", z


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
    thrust. A fallback's error equals FM_point / FM_fallback - 1 (FM_fallback the diameter table's value times the pitch factor
    at the file's diameter and pitch ratio, or the diameter table's alone) and the coefficient path's (CT / ct0)^1.5 cp0 / CP - 1,
    with FM = sqrt(2 / pi) CT^1.5 / CP; none depends on air density. The measured FM of a propeller is PropModel's figure of
    merit with its ct0 and cp0."""
    records, _ = subset
    rec = next(r for r in records if r["file"].endswith("apcsf_8x3.8_static_2777rd.txt"))
    m = StaticMeasurement.from_record(rec)
    pol = Policy()
    fm_pol = fm_for(pol, 8.0)
    assert fm_pol == pytest.approx(float(np.interp(8.0, [3, 5, 7, 10, 15, 21, 30], [0.42, 0.48, 0.55, 0.60, 0.65, 0.70, 0.72]))) and fm_pol == pytest.approx(0.55 + 0.05 / 3)
    k = 1.0 + (3.8 / 8.0 - 0.4) / (0.6 - 0.4) * (1.03 - 1.0)  # 8 in is above the 7 in row, which holds: pitch ratio 0.475 between its nodes [0.4, 1.0] and [0.6, 1.03]
    pts = static_points(m, pol, 1.225)
    assert len(pts) == 16
    for p in pts:
        fm_point = SQRT_2_PI * p.ct ** 1.5 / p.cp
        assert p.fallback_error == pytest.approx(fm_point / (fm_pol * k) - 1.0, abs=1e-12)
        assert p.fallback_error_diameter_only == pytest.approx(fm_point / fm_pol - 1.0, abs=1e-12)
        assert p.coefficient_error == pytest.approx((p.ct / m.ct0) ** 1.5 * m.cp0 / p.cp - 1.0, abs=1e-12)
        n, d = p.rpm / 60.0, 8.0 * 0.0254
        assert p.thrust_n == pytest.approx(p.ct * 1.225 * n**2 * d**4) and p.measured_w == pytest.approx(p.cp * 1.225 * n**3 * d**5)
    thin = static_points(m, pol, 0.9)
    assert [round(p.fallback_error, 12) for p in thin] == [round(p.fallback_error, 12) for p in pts]
    assert [round(p.fallback_error_diameter_only, 12) for p in thin] == [round(p.fallback_error_diameter_only, 12) for p in pts]
    assert [round(p.coefficient_error, 12) for p in thin] == [round(p.coefficient_error, 12) for p in pts]
    rep = static_residual_report([m], pol)
    f = rep["files"][0]
    assert f["fm_measured"] == round(SQRT_2_PI * m.ct0 ** 1.5 / m.cp0, 4) == 0.6008 and f["fm_by_diameter"] == round(fm_pol, 4) == 0.5667
    assert f["pitch_ratio"] == 0.475 and f["pitch_class"] == "under 0.5" and f["pitch_factor"] == round(k, 4) == 1.0112 and f["fm_policy"] == round(fm_pol * k, 4) == 0.5730
    assert f["fallback_error"] == round((SQRT_2_PI * m.ct0 ** 1.5 / m.cp0) / (fm_pol * k) - 1.0, 4)
    assert f["fallback_error_diameter_only"] == round((SQRT_2_PI * m.ct0 ** 1.5 / m.cp0) / fm_pol - 1.0, 4)
    assert rep["rho"] == pol.air_density_sea_level and rep["fm_table"] == pol.figure_of_merit_by_diameter and rep["pitch_factor"] == pol.figure_of_merit_pitch_factor
    # a point without positive RPM, CT or CP has no power to compare: skipped and counted
    odd = StaticMeasurement("odd", 8.0, 0.1, 0.05, [(3000.0, 0.1, 0.05), (0.0, 0.1, 0.05), (3000.0, -0.01, 0.05)])
    assert len(static_points(odd, pol, 1.225)) == 1 and static_residual_report([odd], pol)["files"][0]["points_skipped"] == 2
    with pytest.raises(ValueError, match="must be above zero"):  # no coefficient, no model: said, not passed
        static_residual_report([StaticMeasurement("bad", 8.0, 0.0, 0.05, [(3000.0, 0.1, 0.05)])], pol)
    assert [diameter_class(d) for d in (1.85, 3.99, 4.0, 5.9, 6.0, 8.0, 9.99, 10.0, 21.0)] == [
        "under 4 in", "under 4 in", "4 to 6 in", "4 to 6 in", "6 to 8 in", "8 to 10 in", "8 to 10 in", "10 in and over", "10 in and over"]
    assert [c[0] for c in DIAMETER_CLASSES] == ["under 4 in", "4 to 6 in", "6 to 8 in", "8 to 10 in", "10 in and over"]


def test_residual_report_on_the_saved_subset_is_pinned(subset):
    """The report on the twelve saved files, nothing tuned: counts, the measured FM and the error distributions per class, the
    fallback with the pitch factor and by diameter alone (the latter PHY-010's numbers, unchanged)."""
    records, _ = subset
    rep = static_residual_report([StaticMeasurement.from_record(r) for r in records], Policy())
    assert {k: (v["files"], v["propellers"], v["points"]) for k, v in rep["classes"].items()} == PINNED_COUNTS
    assert {k: v["fm_measured"] for k, v in rep["classes"].items()} == PINNED_FM
    assert {k: v["fallback"] for k, v in rep["classes"].items()} == PINNED_FALLBACK
    assert {k: v["fallback_diameter_only"] for k, v in rep["classes"].items()} == PINNED_FALLBACK_DIAMETER_ONLY
    assert {k: v["coefficient_points"] for k, v in rep["classes"].items()} == PINNED_COEFFICIENT
    assert rep["overall"]["files"] == 12 and rep["overall"]["propellers"] == 11 and rep["overall"]["fallback"] == PINNED_OVERALL_FALLBACK
    assert rep["overall"]["fallback_diameter_only"] == PINNED_OVERALL_FALLBACK_DIAMETER_ONLY
    assert rep["measured_fm_by_class"] == PINNED_BY_CLASS
    assert rep["measured_fm_by_pitch_ratio"] == PINNED_BY_PITCH  # cfnq_45t1 states no pitch: eleven files in the bands
    assert {k: (v["files"], v["fallback"]["median"], v["fallback_diameter_only"]["median"]) for k, v in rep["pitch_classes"].items()} == PINNED_PITCH_CLASSES
    # three of the numbers above, recomputed by hand from the files (median CT and CP, FM = sqrt(2/pi) CT^1.5 / CP, the policy tables
    # interpolated): kpf_96x70 (3.78 in, pitch ratio 0.729) 0.5325 against 0.4434 x 1.197, mi_3.2x2.2 (3.2 in, 0.688) 0.5672 against
    # 0.426 x 1.255, apce_14x85 (14 in, 0.607) 0.7512 against 0.64 x 1.023
    by = {f["file"].rsplit("/", 1)[1]: f for f in rep["files"]}
    assert [(by[n]["fm_measured"], by[n]["fm_by_diameter"], by[n]["pitch_factor"], by[n]["fm_policy"], by[n]["fallback_error"], by[n]["fallback_error_diameter_only"])
            for n in ("kpf_96x70_static_0382rd.txt", "mi_3.2x2.2_static_0519rd.txt", "apce_14x85_static_1014od.txt")] == [
        (0.5325, 0.4434, 1.197, 0.5307, 0.0034, 0.2011), (0.5672, 0.426, 1.255, 0.5346, 0.0608, 0.3314), (0.7512, 0.64, 1.0232, 0.6549, 0.1472, 0.1738)]
    x, d = 70 / 96, 96 / 25.4  # kpf_96x70: the page's 96 mm x 70 mm
    k3, k7 = 1.28 + (x - 0.6) / 0.2 * (1.26 - 1.28), 1.03 + (x - 0.6) / 0.2 * (0.84 - 1.03)  # the 3 in and 7 in rows at pitch ratio 0.729
    assert by["kpf_96x70_static_0382rd.txt"]["pitch_factor"] == round(k3 + (d - 3.0) / (7.0 - 3.0) * (k7 - k3), 4)  # 3.78 in, between the rows


def test_saved_whole_archive_report_names_its_capture_and_holds_these_files(subset):
    """The saved report of the whole archive names the capture the README names (the sha256 pinned here, its size and
    Last-Modified date, the 268 members verified against it) and its citation; its counts add up to every static file in the
    archive; its policy tables, version and hash are the saved policy's; and for the twelve saved files its records hold what
    the code reads from them (the points as published, size, blade count and where they came from) and the per-file results the
    code gives."""
    rep = _saved()
    src = rep["source"]
    assert src["url"] == ARCHIVE_URL == "https://m-selig.ae.illinois.edu/props/download/UIUC-propDB.zip" and src["retrieved"] == "2026-11-07"
    assert src["sha256"] == ARCHIVE_SHA256 and src["capture"] == f"catalog_data/raw/m-selig.ae.illinois.edu/{ARCHIVE_SHA256}.zip"
    assert (src["bytes"], src["last_modified"], src["verified_members"]) == (90906721, "Mon, 27 Jun 2022 21:31:48 GMT", 268)
    assert src["citation"].startswith("J.B. Brandt, R.W. Deters, G.K. Ananda, O.D. Dantsker, and M.S. Selig (2026-11-07), UIUC Propeller Database, Vols 1-4")
    assert src["licence"] == "unknown" and "silent" in src["terms"]
    assert rep["files"]["static"] == rep["files"]["used"] + rep["files"]["excluded"] == len(rep["records"]) + len(rep["excluded"])
    assert sum(c["files"] for c in rep["classes"].values()) == sum(c["files"] for c in rep["pitch_classes"].values()) == rep["overall"]["files"] == rep["files"]["used"]
    saved_policy = Policy.load(SAVED_POLICY)
    assert rep["policy"]["figure_of_merit_by_diameter"] == Policy().figure_of_merit_by_diameter and rep["policy"]["figure_of_merit_pitch_factor"] == Policy().figure_of_merit_pitch_factor
    # version 15: reserve_pct_default and mission_minutes_default (ENG-158), on top of version 14 (pdb_cont_margin, ENG-150), version 13 (angle_max_tilt_fraction, OUT-025), version 12 (monte_carlo_seed, one seed for every request, ENG-145), version 11
    # (score_tie_z, the near tie's band), version 10
    # (esc_resistance_by_class's machine-readable source and two meanings, PHY-012 review), version 9 (the sea-level density the atmosphere model computes, the method's rho, which no residual
    # depends on, and the fallback efficiency's meaning), PHY-012's version 8 and PHY-011's version 7; the report was written again under
    # it, its policy version and hash the only values that changed (REPORT_SHA256)
    assert rep["policy"]["version"] == saved_policy.version == 15 and rep["policy"]["hash"] == saved_policy.hash() == Policy().hash()
    assert rep["method"]["rho"] == saved_policy.air_density_sea_level == Policy().air_density_sea_level
    records, _ = subset
    mine = static_residual_report([StaticMeasurement.from_record(r) for r in records], Policy())
    saved = {r["file"]: r for r in rep["records"]}
    for f in mine["files"]:
        s = saved[f["file"]]
        for k in PER_FILE:
            assert s[k] == f[k], (f["file"], k)
    for r in records:
        s = saved[r["file"]]
        assert {k: s[k] for k in AS_READ} == {k: r[k] for k in AS_READ}, r["file"]
        assert (s["ct0"], s["cp0"]) == (round(r["ct0"], 7), round(r["cp0"], 7))


def test_saved_whole_archive_report_rebuilds_from_its_own_records():
    """Every number of the saved whole-archive report follows from its own 262 records. Each record's ct0, cp0, spreads and RPM
    range are those of its published points (rows); the engine's residual report on the records gives the saved classes, pitch
    classes, overall, measured FM by class and by pitch-ratio band, and every record's per-file results; fit_pitch_factor on them
    gives the saved fit (its table the policy's); catalogue_readiness gives the saved catalogue block; the method's bins are the
    code's. A hand edit to any of these numbers fails here."""
    rep = _saved()
    ms = []
    for r in rep["records"]:
        rpms, cts, cps = ([row[i] for row in r["rows"]] for i in range(3))
        ct0, cp0 = median(cts), median(cps)
        assert (r["ct0"], r["cp0"], r["ct_spread"], r["cp_spread"], r["rpm_range"]) == (
            round(ct0, 7), round(cp0, 7), round((max(cts) - min(cts)) / ct0, 4), round((max(cps) - min(cps)) / cp0, 4), [min(rpms), max(rpms)]), r["file"]
        assert len(r["rows"]) == r["points"] + r["points_skipped"], r["file"]
        ms.append(StaticMeasurement.from_record(dict(r, ct0=ct0, cp0=cp0)))
    mine = static_residual_report(ms, Policy())
    assert (mine["rho"], mine["fm_table"], mine["pitch_factor"]) == (rep["method"]["rho"], rep["policy"]["figure_of_merit_by_diameter"],
                                                                    rep["policy"]["figure_of_merit_pitch_factor"])
    for block in ("classes", "pitch_classes", "overall", "measured_fm_by_class", "measured_fm_by_pitch_ratio"):
        assert mine[block] == rep[block], block
    assert fit_pitch_factor(ms, Policy()) == rep["pitch_factor_fit"] and rep["pitch_factor_fit"]["table"] == Policy().figure_of_merit_pitch_factor
    for f, s in zip(mine["files"], rep["records"], strict=True):
        assert f["file"] == s["file"] and {k: f[k] for k in PER_FILE} == {k: s[k] for k in PER_FILE}, s["file"]
    assert catalogue_readiness(rep["records"], date.fromisoformat(rep["source"]["retrieved"])) == rep["catalogue"]
    assert rep["method"]["classes"] == [[n, lo, None if hi == math.inf else hi] for n, lo, hi in DIAMETER_CLASSES]
    assert rep["method"]["pitch_ratio_bands"] == [[n, lo, None if hi == math.inf else hi] for n, lo, hi in PITCH_RATIO_BANDS]


def test_whole_archive_headline_numbers_follow_from_the_points_by_formula():
    """The headline numbers again from the saved points with no report code: per file, ct0 and cp0 the median of its points,
    FM = sqrt(2 / pi) ct0^1.5 / cp0 against the report's diameter table interpolated linearly (held at its ends), alone (the
    fallback by diameter) and times the report's pitch factor (each row interpolated in pitch ratio, then the rows in diameter,
    all held at their ends), each fallback error FM / FM_fallback - 1; per point, the coefficient path's (CT / ct0)^1.5 cp0 / CP
    - 1; then medians and p10 / p90 by linear interpolation. Overall, in each diameter class and in each pitch-ratio band they
    are the saved report's numbers."""
    rep = _saved()
    xs, ys = zip(*rep["policy"]["figure_of_merit_by_diameter"], strict=True)
    rows_d = sorted({e[0] for e in rep["policy"]["figure_of_merit_pitch_factor"]})
    table = {d: sorted((e[1], e[2]) for e in rep["policy"]["figure_of_merit_pitch_factor"] if e[0] == d) for d in rows_d}

    def factor(d: float, x: float) -> float:
        return float(np.interp(d, rows_d, [np.interp(x, [n[0] for n in table[r]], [n[1] for n in table[r]]) for r in rows_d]))

    files = []  # (diameter, pitch ratio or None, measured FM, fallback error by diameter alone, with the factor, coefficient-path errors at its points)
    for r in rep["records"]:
        rows = np.array(r["rows"])
        ct0, cp0 = float(np.median(rows[:, 1])), float(np.median(rows[:, 2]))
        pos = rows[(rows > 0).all(axis=1)]
        fm, fm_d = SQRT_2_PI * ct0**1.5 / cp0, float(np.interp(r["diameter_in"], xs, ys))
        x = r["pitch_in"] / r["diameter_in"] if r["pitch_in"] is not None else None
        files.append((r["diameter_in"], x, fm, fm / fm_d - 1.0, fm / (fm_d * (factor(r["diameter_in"], x) if x is not None else 1.0)) - 1.0,
                      (pos[:, 1] / ct0) ** 1.5 * cp0 / pos[:, 2] - 1.0))

    def q(v) -> list[float]:
        return [round(float(np.median(v)), 3), round(float(np.percentile(v, 10)), 3), round(float(np.percentile(v, 90)), 3)]

    def saved(s: dict) -> list[float]:
        return [s["median"], s["p10"], s["p90"]]

    assert q([f[3] for f in files]) == saved(rep["overall"]["fallback_diameter_only"]) == [-0.016, -0.335, 0.174]  # PHY-010's numbers
    assert q([f[4] for f in files]) == saved(rep["overall"]["fallback"]) == [0.023, -0.179, 0.167]
    assert q(np.concatenate([f[5] for f in files])) == saved(rep["overall"]["coefficient_points"]) == [0.002, -0.146, 0.082]
    for name, lo, hi in DIAMETER_CLASSES:
        fs = [f for f in files if lo <= f[0] < hi]
        c = rep["classes"][name]
        assert (len(fs), round(float(np.median([f[2] for f in fs])), 3), q([f[3] for f in fs]), q([f[4] for f in fs]), q(np.concatenate([f[5] for f in fs]))) == (
            c["files"], c["fm_measured"]["median"], saved(c["fallback_diameter_only"]), saved(c["fallback"]), saved(c["coefficient_points"])), name
    for band, (name, lo, hi) in zip(rep["measured_fm_by_pitch_ratio"], PITCH_RATIO_BANDS, strict=True):
        fs = [f for f in files if f[1] is not None and lo <= f[1] < hi]
        assert (band["band"], band["files"], band["fm_measured"], band["fallback_median_diameter_only"], band["fallback_median"]) == (
            name, len(fs), round(float(np.median([f[2] for f in fs])), 3), round(float(np.median([f[3] for f in fs])), 3), round(float(np.median([f[4] for f in fs])), 3))


def test_whole_archive_results_are_pinned():
    """The PHY-010 and PHY-011 results as the saved report states them, held here so that a changed number is a visible change:
    264 static files, 262 used and the two the page does not link left out; each diameter class, each pitch-ratio class and the
    whole set (counts, measured FM, both fallbacks over files and over points, the coefficient path over points), the fallback
    by diameter alone being PHY-010's numbers; the measured FM by class beside the diameter table; the measured FM and both
    fallback errors by pitch-ratio band; the catalogue readiness; where every size and blade count came from; and the rank
    correlation of measured FM with pitch ratio over the files that state a pitch."""
    rep = _saved()
    assert rep["files"] == {"static": 264, "used": 262, "excluded": 2} and rep["excluded"] == WHOLE_EXCLUDED
    assert rep["classes"] == WHOLE_CLASSES and rep["overall"] == WHOLE_OVERALL and rep["pitch_classes"] == WHOLE_PITCH_CLASSES
    assert rep["measured_fm_by_class"] == WHOLE_BY_CLASS and rep["measured_fm_by_pitch_ratio"] == WHOLE_BY_PITCH
    assert rep["catalogue"] == WHOLE_CATALOGUE
    sizes = {"name and page agree (inches)": 0, "page millimetres (the name prints them)": 0, "page inches (the name drops the decimal point)": 0,
             "page diameter (the name prints no size)": 0}
    blades = {"none stated": 0, "name infix and page line": 0, "page series line": 0, "volume introduction": 0}
    for r in rep["records"]:
        s, b = r["size_from"], r["blades_from"]
        sizes[next(k for k, hit in zip(sizes, (s.endswith(" agree (inches)"), "the file name prints the millimetres" in s, s.endswith("without the decimal point"),
                                               s.endswith("the file name prints no size")), strict=True) if hit)] += 1
        blades[next(k for k, hit in zip(blades, (b is None, b is not None and b.startswith("file name infix") and "; volume page line" in b,
                                                 b is not None and b.startswith("volume page line"), b is not None and b.startswith("volume introduction: ")),
                                        strict=True) if hit)] += 1
    assert sizes == {"name and page agree (inches)": 236, "page millimetres (the name prints them)": 5, "page inches (the name drops the decimal point)": 7,
                     "page diameter (the name prints no size)": 14}
    assert blades == {"none stated": 229, "name infix and page line": 11, "page series line": 5, "volume introduction": 17}  # no conflict among the 33
    assert sorted({r["brand"] for r in rep["records"] if r["blades_from"] and r["blades_from"].startswith("volume page line")}) == ["Micro Invent"]
    pitched = [r for r in rep["records"] if r["pitch_in"] is not None]
    rank = spearmanr([r["pitch_in"] / r["diameter_in"] for r in pitched], [r["fm_measured"] for r in pitched])
    assert len(pitched) == 248 and round(float(rank.statistic), 3) == -0.489 and float(rank.pvalue) == pytest.approx(2.69e-16, rel=0.01)


def test_every_saved_record_states_what_the_code_reads_from_its_name_and_page_lines():
    """All 262 records of the saved report, not only the twelve saved files: the propeller, key and run are what
    static_file_name reads from the file name; the page and volume are the file's own; the diameter, pitch and size_from are what
    static_size gives for the name and the record's size line; the blade count and blades_from are what static_blades gives for
    the name, the record's size and series lines and the volume introduction, read from the saved page excerpt, which keeps the
    introduction whole (the capture test checks it against each whole page). The page lines and the points themselves are held
    by the next test and, where the capture is at hand, read again from the zip."""
    intro = {str(vol): page_blades((FIX / f"volume-{vol}" / f"propDB-volume-{vol}.html").read_text()) for vol in EXCERPT_LINES}
    records = _saved()["records"]
    for r in records:
        folder, data, base = r["file"].split("/")
        name = static_file_name(base)
        assert name is not None and isinstance(r["brand"], str) and r["brand"], r["file"]
        lines = {"brand": r["brand"], "series": r["series"], "size": r["size_line"], "label": "Static"}
        assert (folder, data, r["page"]) == (f"volume-{r['volume']}", "data", f"volume-{r['volume']}/propDB-volume-{r['volume']}.html"), r["file"]
        assert (r["prop"], r["key"], r["run"]) == (name["prop"], name["key"], name["run"]), r["file"]
        assert {k: r[k] for k in ("diameter_in", "pitch_in", "size_from")} == static_size(name, lines), r["file"]
        assert {k: r[k] for k in ("blades", "blades_from")} == static_blades(name, lines, intro[r["volume"]]), r["file"]
    assert len(records) == 262 and len({r["file"] for r in records}) == 262


def test_every_value_of_the_saved_report_is_held(sweep):
    """Every value of the saved whole-archive report is held, the ones the tests above cannot compute again in CI included: each
    record's page lines (brand, series, size line) and its published points, and the text of the source, method and policy
    blocks. The sha256 of each top-level block as compact JSON in the report's key order is pinned, so a changed value or a
    reordered key anywhere fails with the name of its block (each record is a line of its own, so the report's diff shows
    which), and the file is the script's own serialisation of those values byte for byte, so a changed byte fails too. The
    digests are those of the report the script builds from the capture: test_saved_report_and_fixtures_are_the_capture
    rebuilds it byte for byte where the capture is at hand."""
    rep = _saved()
    assert {k: _digest(v) for k, v in rep.items()} == REPORT_SHA256 and list(rep) == list(REPORT_SHA256)
    assert REPORT.read_text() == sweep.dumps(rep)


def test_fixture_readme_names_the_capture_and_counts_the_excerpt_lines():
    """The README under fixtures/ingest/uiuc names the capture the saved report names (sha256, size, Last-Modified) and the line
    counts of the page excerpts, which are the saved excerpts' counts (the whole pages' counts are checked against the capture
    where it is at hand)."""
    readme = (FIX / "README.md").read_text()
    src = _saved()["source"]
    assert f"sha256 `{ARCHIVE_SHA256}`" in readme and f"{src['bytes']:,} bytes" in readme and f"`Last-Modified` {src['last_modified']}" in readme
    assert "volume 1: {} of {} lines; 2: {} of {}; 3: {} of {}; 4: {} of {}".format(*(n for v in EXCERPT_LINES.values() for n in v)) in readme
    for vol, (excerpt, _page) in EXCERPT_LINES.items():
        assert len((FIX / f"volume-{vol}" / f"propDB-volume-{vol}.html").read_bytes().splitlines()) == excerpt, vol


@pytest.mark.skipif(_capture() is None, reason="the capture of UIUC-propDB.zip (the zip and its capture index row) is not under RAW_DIR on this machine "
                    "(catalog_data/raw is git-ignored; KRC machines hold it)")
def test_saved_report_and_fixtures_are_the_capture(tmp_path, sweep):
    """Where the capture is at hand: the zip's sha256 is the one the report and the README name, and the script's hash_capture
    takes it and the size from the file and finds them as the capture row records them; the zip holds the 264 static files and
    four volume pages the report counts; every saved data file is its archive member byte for byte; every page excerpt is whole
    lines of its member page in page order (nothing added or edited) with the line counts the README states, and keeps the
    whole page's volume introduction; the whole archive read again from the zip gives the saved report's records (points,
    sizes, blade counts and where they came from) and its two exclusions; and the script, run on the members it verifies,
    rebuilds the saved report byte for byte, so the block digests pinned in CI are those of the report the zip gives."""
    cap = _capture()
    assert cap is not None
    z, row = cap
    rep = _saved()
    taken = sweep.hash_capture(z, row)
    assert hashlib.sha256(z.read_bytes()).hexdigest() == ARCHIVE_SHA256 and taken == (ARCHIVE_SHA256, rep["source"]["bytes"])
    root = tmp_path / "UIUC-propDB"
    with zipfile.ZipFile(z) as zf:
        members = [n for n in zf.namelist() if MEMBER.fullmatch(n)]
        assert len(members) == rep["source"]["verified_members"] == rep["files"]["static"] + 4
        for f in sorted(FIX.glob("volume-*/data/*.txt")):
            assert zf.read(f"UIUC-propDB/{f.relative_to(FIX).as_posix()}") == f.read_bytes(), f.name
        for vol, lines in EXCERPT_LINES.items():
            whole = zf.read(f"UIUC-propDB/volume-{vol}/propDB-volume-{vol}.html")
            cut = (FIX / f"volume-{vol}" / f"propDB-volume-{vol}.html").read_bytes()
            page, excerpt = whole.splitlines(keepends=True), cut.splitlines(keepends=True)
            rest = iter(page)
            assert all(line in rest for line in excerpt), vol  # each excerpt line is a whole page line, in page order
            assert (len(excerpt), len(page)) == lines, vol
            assert page_blades(cut.decode("utf-8", errors="replace")) == page_blades(whole.decode("utf-8", errors="replace")), vol
        for name in members:  # the names match MEMBER, so every path stays under tmp_path
            out = tmp_path.joinpath(*name.split("/"))
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(zf.read(name))
    records, excluded = static_records(root)
    assert excluded == rep["excluded"] and [r["file"] for r in records] == [s["file"] for s in rep["records"]]
    for r, s in zip(records, rep["records"], strict=True):
        assert {k: s[k] for k in AS_READ} == {k: r[k] for k in AS_READ}, r["file"]
        assert (s["ct0"], s["cp0"], s["ct_spread"], s["cp_spread"]) == (round(r["ct0"], 7), round(r["cp0"], 7), round(r["ct_spread"], 4), round(r["cp_spread"], 4))
    rebuilt = sweep.build_report(root, row, *taken, date.fromisoformat(row["fetched_at"][:10]), sweep.verify_against_zip(z, root))
    # the report names the policy it was written under (version, hash); a policy change elsewhere (a new margin) leaves it valid as long as
    # the values the sweep reads are today's, so those are compared and the name is kept; a change to them (the diameter table, the pitch
    # factor every fallback error and the fit's input depend on, the uncertainty) fails here and the report is rebuilt. The compared values
    # are every value the policy block holds, so a value the sweep comes to read and write there is compared too
    used = ("figure_of_merit_by_diameter", "figure_of_merit_pitch_factor", "fallback_uncertainty")
    assert set(rebuilt["policy"]) == {"version", "hash", *used}
    assert {k: rebuilt["policy"][k] for k in used} == {k: rep["policy"][k] for k in used}
    rebuilt["policy"] = {**rebuilt["policy"], "version": rep["policy"]["version"], "hash": rep["policy"]["hash"]}
    assert {k: _digest(v) for k, v in rebuilt.items()} == REPORT_SHA256
    assert sweep.dumps(rebuilt) == REPORT.read_text()


def test_sweep_script_reports_a_capture_it_hashed(tmp_path, monkeypatch, capsys, sweep, subset):
    """The command line end to end on a zip of the saved subset, saved as the capture store saves one, its row naming the file
    under another machine's RAW_DIR: the script finds the file in this RAW_DIR's host folder, takes its sha256 and size, checks
    the 17 members (13 data files, 4 page excerpts) against the extracted folder and writes the report, in its own
    serialisation, with the sha256 and size it took, the subset's records as read and the subset's pinned results."""
    archive = _zip(_subset_members())
    sha = hashlib.sha256(archive).hexdigest()
    raw, z = _raw_dir(tmp_path, archive)
    monkeypatch.setenv("RAW_DIR", str(raw))
    out = tmp_path / "report.json"
    assert sweep.main(["--root", str(FIX), "--out", str(out)]) == 0
    text = out.read_text()
    rep = json.loads(text)
    assert text == sweep.dumps(rep) and rep["run_at"] == "2026-11-07"
    src = rep["source"]
    assert (src["sha256"], src["bytes"], src["capture"], src["verified_members"]) == (sha, len(archive), f"catalog_data/raw/{HOST}/{z.name}", 17)
    records, excluded = subset
    assert rep["files"] == {"static": 13, "used": 12, "excluded": 1} and rep["excluded"] == excluded
    assert [{k: s[k] for k in AS_READ} for s in rep["records"]] == [{k: r[k] for k in AS_READ} for r in records]
    assert {k: (v["files"], v["propellers"], v["points"]) for k, v in rep["classes"].items()} == PINNED_COUNTS
    assert rep["overall"]["fallback"] == PINNED_OVERALL_FALLBACK and rep["measured_fm_by_class"] == PINNED_BY_CLASS
    assert f"12 of 13 static files, 17 members verified against {sha[:16]}" in capsys.readouterr().out


def test_sweep_script_stops_when_the_capture_is_not_what_its_row_records(tmp_path, monkeypatch, sweep):
    """The run stops with the reason and writes nothing when the captured file's sha256 is not the one its row records (another
    archive saved under the row's name after the fetch), when its size is not the row's, when the file the row names is not
    there, and when an extracted file is not its member of the zip."""
    members = _subset_members()
    archive = _zip(members)
    sha = hashlib.sha256(archive).hexdigest()
    out = tmp_path / "report.json"

    def run(raw: Path, root: Path = FIX) -> None:
        monkeypatch.setenv("RAW_DIR", str(raw))
        sweep.main(["--root", str(root), "--out", str(out)])

    page = "UIUC-propDB/volume-1/propDB-volume-1.html"
    other = _zip({**members, page: members[page] + b"\r\n"})
    raw, z = _raw_dir(tmp_path / "replaced", archive)
    z.write_bytes(other)
    with pytest.raises(SystemExit, match=re.escape(f"is {len(other)} bytes with sha256 {hashlib.sha256(other).hexdigest()}, but its capture row records "
                                                   f"{len(archive)} bytes and sha256 {sha}: the file changed after the fetch")):
        run(raw)
    raw, _ = _raw_dir(tmp_path / "size", archive, size=len(archive) + 1)
    with pytest.raises(SystemExit, match=re.escape(f"is {len(archive)} bytes with sha256 {sha}, but its capture row records {len(archive) + 1} bytes")):
        run(raw)
    raw, z = _raw_dir(tmp_path / "gone", archive)
    z.unlink()
    with pytest.raises(SystemExit, match=re.escape(f"{z} is not in this RAW_DIR, though its capture row names it")):
        run(raw)
    extracted = tmp_path / "extracted"
    shutil.copytree(FIX, extracted)
    data = extracted / "volume-1" / "data" / "apcsf_8x3.8_static_2777rd.txt"
    data.write_bytes(data.read_bytes() + b"\r\n")
    raw, _ = _raw_dir(tmp_path / "member", archive)
    with pytest.raises(SystemExit, match=re.escape("apcsf_8x3.8_static_2777rd.txt is not the archive's UIUC-propDB/volume-1/data/apcsf_8x3.8_static_2777rd.txt")):
        run(raw, extracted)
    assert not out.exists()


def test_catalogue_readiness_against_the_required_propeller_fields(subset):
    """Which UIUC records could enter the catalogue: the propeller's required fields (diameter, pitch, blades) and its mass
    (`mass_g_each` or `mass_g`, ENG-146) as stated, and the schema's gate on the record filed as a candidate with every stated field
    cited to UIUC. A record without a pitch is refused by the schema; the rest parse, and none is sourced alone: a wind-tunnel file
    states no propeller's mass, so its figures enter a build only joined to the maker's propeller (CAT-043). No pack count is assumed
    (DECISIONS.md section 6), and the blade count is mostly not stated."""
    records, _ = subset
    r = catalogue_readiness(records, date(2026, 11, 7))
    assert r["required"] == ["diameter_in", "pitch_in", "blades"] and r["required_one_of"] == [["mass_g_each", "mass_g"]]
    assert r["records"] == 12 and r["stating"] == {"diameter_in": 12, "pitch_in": 11, "blades": 3} and r["stating_one_of"] == {"mass_g_each or mass_g": 0}
    assert r["stating_all_required"] == 0 and r["schema_refuses"] == {"pitch_in": 1} and r["parsed"] == 11
    assert r["sourced"] == 0 and r["unsourced_fields"] == {"blades": 8}


# The subset's report (twelve files, policy version 7), computed once by the code above and kept as the expected result. The
# fallback by diameter alone is the fallback of policy versions 1 to 6: its numbers are the ones pinned before PHY-011.
PINNED_COUNTS = {"under 4 in": (3, 3, 53), "4 to 6 in": (3, 2, 49), "6 to 8 in": (2, 2, 32), "8 to 10 in": (2, 2, 30), "10 in and over": (2, 2, 28)}
PINNED_FM = {"under 4 in": {"median": 0.533, "p10": 0.447, "p90": 0.56}, "4 to 6 in": {"median": 0.572, "p10": 0.506, "p90": 0.59},
             "6 to 8 in": {"median": 0.344, "p10": 0.315, "p90": 0.374}, "8 to 10 in": {"median": 0.587, "p10": 0.576, "p90": 0.598},
             "10 in and over": {"median": 0.733, "p10": 0.719, "p90": 0.748}}
PINNED_FALLBACK = {
    "under 4 in": {"n": 3, "median": 0.014, "median_abs": 0.014, "p10": 0.006, "p90": 0.052},
    "4 to 6 in": {"n": 3, "median": 0.107, "median_abs": 0.107, "p10": 0.064, "p90": 0.243},
    "6 to 8 in": {"n": 2, "median": -0.24, "median_abs": 0.24, "p10": -0.254, "p90": -0.226},
    "8 to 10 in": {"n": 2, "median": 0.012, "median_abs": 0.036, "p10": -0.017, "p90": 0.041},
    "10 in and over": {"n": 2, "median": 0.139, "median_abs": 0.139, "p10": 0.133, "p90": 0.146}}
PINNED_FALLBACK_DIAMETER_ONLY = {
    "under 4 in": {"n": 3, "median": 0.201, "median_abs": 0.201, "p10": 0.052, "p90": 0.305},
    "4 to 6 in": {"n": 3, "median": 0.191, "median_abs": 0.191, "p10": 0.055, "p90": 0.229},
    "6 to 8 in": {"n": 2, "median": -0.382, "median_abs": 0.382, "p10": -0.428, "p90": -0.336},
    "8 to 10 in": {"n": 2, "median": 0.021, "median_abs": 0.039, "p10": -0.01, "p90": 0.052},
    "10 in and over": {"n": 2, "median": 0.159, "median_abs": 0.159, "p10": 0.147, "p90": 0.171}}
PINNED_COEFFICIENT = {
    "under 4 in": {"n": 53, "median": -0.008, "median_abs": 0.037, "p10": -0.105, "p90": 0.062},
    "4 to 6 in": {"n": 49, "median": -0.014, "median_abs": 0.026, "p10": -0.129, "p90": 0.026},
    "6 to 8 in": {"n": 32, "median": -0.009, "median_abs": 0.034, "p10": -0.086, "p90": 0.087},
    "8 to 10 in": {"n": 30, "median": 0.0, "median_abs": 0.04, "p10": -0.134, "p90": 0.106},
    "10 in and over": {"n": 28, "median": 0.017, "median_abs": 0.053, "p10": -0.192, "p90": 0.067}}
PINNED_OVERALL_FALLBACK = {"n": 12, "median": 0.051, "median_abs": 0.084, "p10": -0.202, "p90": 0.146}
PINNED_OVERALL_FALLBACK_DIAMETER_ONLY = {"n": 12, "median": 0.102, "median_abs": 0.183, "p10": -0.293, "p90": 0.234}
PINNED_BY_CLASS = [{"class": "under 4 in", "diameter_in": 3.2, "fm_measured": 0.533, "files": 3, "fm_by_diameter": 0.426, "pitch_ratio": 0.71},
                   {"class": "4 to 6 in", "diameter_in": 5.0, "fm_measured": 0.572, "files": 3, "fm_by_diameter": 0.48, "pitch_ratio": 0.86},
                   {"class": "6 to 8 in", "diameter_in": 7.4, "fm_measured": 0.344, "files": 2, "fm_by_diameter": 0.557, "pitch_ratio": 0.81},
                   {"class": "8 to 10 in", "diameter_in": 8.5, "fm_measured": 0.587, "files": 2, "fm_by_diameter": 0.575, "pitch_ratio": 0.46},
                   {"class": "10 in and over", "diameter_in": 13.25, "fm_measured": 0.733, "files": 2, "fm_by_diameter": 0.633, "pitch_ratio": 0.54}]
PINNED_BY_PITCH = [{"band": "under 0.5", "files": 3, "fm_measured": 0.601, "fallback_median": 0.048, "fallback_median_diameter_only": 0.06},
                   {"band": "0.5 to 0.75", "files": 3, "fm_measured": 0.567, "fallback_median": 0.061, "fallback_median_diameter_only": 0.201},
                   {"band": "0.75 to 1.0", "files": 5, "fm_measured": 0.49, "fallback_median": 0.054, "fallback_median_diameter_only": 0.021},
                   {"band": "1.0 and over", "files": 0, "fm_measured": None, "fallback_median": None, "fallback_median_diameter_only": None}]
PINNED_PITCH_CLASSES = {"under 0.5": (3, 0.048, 0.06), "0.5 to 0.75": (3, 0.061, 0.201), "0.75 to 1.0": (5, 0.054, 0.021), "1.0 and over": (0, None, None), "no pitch stated": (1, 0.014, 0.014)}

# The whole archive's report (262 static files, policy version 7) as saved: the fallback by diameter alone (fallback_diameter_only,
# fallback_points_diameter_only) holds the numbers PHY-010 reported, the fallback with the pitch factor PHY-011's.
WHOLE_EXCLUDED = [{"file": "volume-1/data/magf_10x6_static_pg0728.txt", "reason": "not linked from its volume page"},
                  {"file": "volume-1/data/mas_11x6_static_kt0696.txt", "reason": "not linked from its volume page"}]
WHOLE_CLASSES = {
    "under 4 in": {"files": 16, "propellers": 14, "points": 309, "diameter_in": [1.85, 3.94], "fm_measured": {"median": 0.478, "p10": 0.401, "p90": 0.565}, "fm_policy": [0.42, 0.535],
                   "fallback": {"n": 16, "median": 0.061, "median_abs": 0.102, "p10": -0.093, "p90": 0.249},
                   "fallback_diameter_only": {"n": 16, "median": 0.139, "median_abs": 0.139, "p10": -0.067, "p90": 0.337},
                   "fallback_points": {"n": 309, "median": 0.045, "median_abs": 0.123, "p10": -0.208, "p90": 0.277},
                   "fallback_points_diameter_only": {"n": 309, "median": 0.112, "median_abs": 0.153, "p10": -0.187, "p90": 0.35},
                   "coefficient_points": {"n": 309, "median": 0.008, "median_abs": 0.046, "p10": -0.185, "p90": 0.093}},
    "4 to 6 in": {"files": 33, "propellers": 31, "points": 533, "diameter_in": [4.0, 5.51], "fm_measured": {"median": 0.49, "p10": 0.381, "p90": 0.591}, "fm_policy": [0.385, 0.554],
                  "fallback": {"n": 33, "median": -0.017, "median_abs": 0.107, "p10": -0.219, "p90": 0.15},
                  "fallback_diameter_only": {"n": 33, "median": 0.021, "median_abs": 0.134, "p10": -0.206, "p90": 0.256},
                  "fallback_points": {"n": 533, "median": -0.012, "median_abs": 0.119, "p10": -0.261, "p90": 0.155},
                  "fallback_points_diameter_only": {"n": 533, "median": 0.009, "median_abs": 0.154, "p10": -0.285, "p90": 0.257},
                  "coefficient_points": {"n": 533, "median": 0.003, "median_abs": 0.044, "p10": -0.158, "p90": 0.084}},
    "6 to 8 in": {"files": 6, "propellers": 6, "points": 96, "diameter_in": [7.0, 7.8], "fm_measured": {"median": 0.345, "p10": 0.266, "p90": 0.422}, "fm_policy": [0.237, 0.564],
                  "fallback": {"n": 6, "median": -0.185, "median_abs": 0.206, "p10": -0.24, "p90": 0.175},
                  "fallback_diameter_only": {"n": 6, "median": -0.384, "median_abs": 0.384, "p10": -0.517, "p90": -0.241},
                  "fallback_points": {"n": 96, "median": -0.176, "median_abs": 0.228, "p10": -0.276, "p90": 0.369},
                  "fallback_points_diameter_only": {"n": 96, "median": -0.403, "median_abs": 0.403, "p10": -0.591, "p90": -0.168},
                  "coefficient_points": {"n": 96, "median": -0.009, "median_abs": 0.049, "p10": -0.109, "p90": 0.109}},
    "8 to 10 in": {"files": 80, "propellers": 78, "points": 1334, "diameter_in": [8.0, 9.0], "fm_measured": {"median": 0.545, "p10": 0.353, "p90": 0.63}, "fm_policy": [0.244, 0.597],
                   "fallback": {"n": 80, "median": -0.009, "median_abs": 0.098, "p10": -0.176, "p90": 0.142},
                   "fallback_diameter_only": {"n": 80, "median": -0.061, "median_abs": 0.103, "p10": -0.39, "p90": 0.092},
                   "fallback_points": {"n": 1334, "median": -0.016, "median_abs": 0.106, "p10": -0.24, "p90": 0.167},
                   "fallback_points_diameter_only": {"n": 1334, "median": -0.086, "median_abs": 0.12, "p10": -0.398, "p90": 0.087},
                   "coefficient_points": {"n": 1334, "median": -0.001, "median_abs": 0.042, "p10": -0.121, "p90": 0.079}},
    "10 in and over": {"files": 127, "propellers": 127, "points": 1873, "diameter_in": [10.0, 21.0], "fm_measured": {"median": 0.613, "p10": 0.433, "p90": 0.737}, "fm_policy": [0.258, 0.708],
                       "fallback": {"n": 127, "median": 0.059, "median_abs": 0.121, "p10": -0.151, "p90": 0.17},
                       "fallback_diameter_only": {"n": 127, "median": 0.01, "median_abs": 0.125, "p10": -0.303, "p90": 0.167},
                       "fallback_points": {"n": 1873, "median": 0.023, "median_abs": 0.124, "p10": -0.226, "p90": 0.198},
                       "fallback_points_diameter_only": {"n": 1873, "median": -0.014, "median_abs": 0.128, "p10": -0.358, "p90": 0.172},
                       "coefficient_points": {"n": 1873, "median": 0.003, "median_abs": 0.039, "p10": -0.164, "p90": 0.078}}}
WHOLE_PITCH_CLASSES = {
    "under 0.5": {"files": 45, "propellers": 43, "points": 756, "diameter_in": [2.24, 18.0], "fm_measured": {"median": 0.569, "p10": 0.429, "p90": 0.713}, "fm_policy": [0.428, 0.679],
                  "fallback": {"n": 45, "median": -0.009, "median_abs": 0.099, "p10": -0.136, "p90": 0.137},
                  "fallback_diameter_only": {"n": 45, "median": 0.001, "median_abs": 0.092, "p10": -0.132, "p90": 0.144},
                  "fallback_points": {"n": 756, "median": -0.007, "median_abs": 0.112, "p10": -0.256, "p90": 0.167},
                  "fallback_points_diameter_only": {"n": 756, "median": 0.0, "median_abs": 0.112, "p10": -0.25, "p90": 0.174},
                  "coefficient_points": {"n": 756, "median": 0.003, "median_abs": 0.063, "p10": -0.188, "p90": 0.099}},
    "0.5 to 0.75": {"files": 119, "propellers": 117, "points": 1828, "diameter_in": [3.0, 21.0], "fm_measured": {"median": 0.607, "p10": 0.481, "p90": 0.731}, "fm_policy": [0.529, 0.708],
                    "fallback": {"n": 119, "median": 0.043, "median_abs": 0.098, "p10": -0.165, "p90": 0.152},
                    "fallback_diameter_only": {"n": 119, "median": 0.035, "median_abs": 0.116, "p10": -0.17, "p90": 0.193},
                    "fallback_points": {"n": 1828, "median": 0.018, "median_abs": 0.104, "p10": -0.23, "p90": 0.165},
                    "fallback_points_diameter_only": {"n": 1828, "median": 0.018, "median_abs": 0.11, "p10": -0.243, "p90": 0.206},
                    "coefficient_points": {"n": 1828, "median": 0.003, "median_abs": 0.04, "p10": -0.146, "p90": 0.078}},
    "0.75 to 1.0": {"files": 69, "propellers": 67, "points": 1077, "diameter_in": [3.94, 16.0], "fm_measured": {"median": 0.49, "p10": 0.342, "p90": 0.609}, "fm_policy": [0.32, 0.584],
                    "fallback": {"n": 69, "median": 0.03, "median_abs": 0.159, "p10": -0.205, "p90": 0.232},
                    "fallback_diameter_only": {"n": 69, "median": -0.128, "median_abs": 0.175, "p10": -0.394, "p90": 0.102},
                    "fallback_points": {"n": 1077, "median": -0.006, "median_abs": 0.153, "p10": -0.236, "p90": 0.236},
                    "fallback_points_diameter_only": {"n": 1077, "median": -0.137, "median_abs": 0.175, "p10": -0.417, "p90": 0.109},
                    "coefficient_points": {"n": 1077, "median": 0.001, "median_abs": 0.031, "p10": -0.108, "p90": 0.06}},
    "1.0 and over": {"files": 15, "propellers": 15, "points": 232, "diameter_in": [3.0, 12.0], "fm_measured": {"median": 0.285, "p10": 0.226, "p90": 0.409}, "fm_policy": [0.237, 0.428],
                     "fallback": {"n": 15, "median": -0.045, "median_abs": 0.091, "p10": -0.101, "p90": 0.186},
                     "fallback_diameter_only": {"n": 15, "median": -0.509, "median_abs": 0.509, "p10": -0.594, "p90": -0.155},
                     "fallback_points": {"n": 232, "median": -0.019, "median_abs": 0.09, "p10": -0.15, "p90": 0.264},
                     "fallback_points_diameter_only": {"n": 232, "median": -0.509, "median_abs": 0.509, "p10": -0.608, "p90": -0.036},
                     "coefficient_points": {"n": 232, "median": -0.002, "median_abs": 0.037, "p10": -0.09, "p90": 0.078}},
    "no pitch stated": {"files": 14, "propellers": 14, "points": 252, "diameter_in": [1.85, 9.0], "fm_measured": {"median": 0.469, "p10": 0.365, "p90": 0.555}, "fm_policy": [0.42, 0.583],
                        "fallback": {"n": 14, "median": -0.028, "median_abs": 0.107, "p10": -0.278, "p90": 0.222},
                        "fallback_diameter_only": {"n": 14, "median": -0.028, "median_abs": 0.107, "p10": -0.278, "p90": 0.222},
                        "fallback_points": {"n": 252, "median": -0.038, "median_abs": 0.146, "p10": -0.368, "p90": 0.238},
                        "fallback_points_diameter_only": {"n": 252, "median": -0.038, "median_abs": 0.146, "p10": -0.368, "p90": 0.238},
                        "coefficient_points": {"n": 252, "median": 0.008, "median_abs": 0.052, "p10": -0.204, "p90": 0.096}}}
WHOLE_OVERALL = {"files": 262, "propellers": 256, "points": 4145, "diameter_in": [1.85, 21.0], "fm_measured": {"median": 0.562, "p10": 0.379, "p90": 0.704}, "fm_policy": [0.237, 0.708],
                 "fallback": {"n": 262, "median": 0.023, "median_abs": 0.114, "p10": -0.179, "p90": 0.167},
                 "fallback_diameter_only": {"n": 262, "median": -0.016, "median_abs": 0.127, "p10": -0.335, "p90": 0.174},
                 "fallback_points": {"n": 4145, "median": 0.003, "median_abs": 0.12, "p10": -0.241, "p90": 0.191},
                 "fallback_points_diameter_only": {"n": 4145, "median": -0.034, "median_abs": 0.134, "p10": -0.376, "p90": 0.179},
                 "coefficient_points": {"n": 4145, "median": 0.002, "median_abs": 0.042, "p10": -0.146, "p90": 0.082}}
WHOLE_BY_CLASS = [{"class": "under 4 in", "diameter_in": 2.5, "fm_measured": 0.478, "files": 16, "fm_by_diameter": 0.42, "pitch_ratio": 0.53},
                  {"class": "4 to 6 in", "diameter_in": 5.0, "fm_measured": 0.49, "files": 33, "fm_by_diameter": 0.48, "pitch_ratio": 0.75},
                  {"class": "6 to 8 in", "diameter_in": 7.2, "fm_measured": 0.345, "files": 6, "fm_by_diameter": 0.553, "pitch_ratio": 0.88},
                  {"class": "8 to 10 in", "diameter_in": 9.0, "fm_measured": 0.545, "files": 80, "fm_by_diameter": 0.583, "pitch_ratio": 0.67},
                  {"class": "10 in and over", "diameter_in": 11.0, "fm_measured": 0.613, "files": 127, "fm_by_diameter": 0.61, "pitch_ratio": 0.64}]
WHOLE_BY_PITCH = [{"band": "under 0.5", "files": 45, "fm_measured": 0.569, "fallback_median": -0.009, "fallback_median_diameter_only": 0.001},
                  {"band": "0.5 to 0.75", "files": 119, "fm_measured": 0.607, "fallback_median": 0.043, "fallback_median_diameter_only": 0.035},
                  {"band": "0.75 to 1.0", "files": 69, "fm_measured": 0.49, "fallback_median": 0.03, "fallback_median_diameter_only": -0.128},
                  {"band": "1.0 and over", "files": 15, "fm_measured": 0.285, "fallback_median": -0.045, "fallback_median_diameter_only": -0.509}]
WHOLE_CATALOGUE = {"required": ["diameter_in", "pitch_in", "blades"], "required_one_of": [["mass_g_each", "mass_g"]], "records": 262, "stating": {"diameter_in": 262, "pitch_in": 248, "blades": 33}, "stating_one_of": {"mass_g_each or mass_g": 0}, "stating_all_required": 0, "schema_refuses": {"pitch_in": 14}, "parsed": 248, "sourced": 0, "unsourced_fields": {"blades": 219}}
# Every value of the saved report: the sha256 of each top-level block as compact JSON in the report's key order (_digest), taken
# from the report scripts/uiuc_sweep.py builds byte for byte from the capture of 2026-11-07 (sha256 ARCHIVE_SHA256).
REPORT_SHA256 = {
    "item": "57a9ad426bab73a09337d3f93c5013a7151937c60c62f64af9c23b87324b9d70",
    "run_at": "f528027a3840eeb8e5a67bd8b2f9d8b99c9e6bd4a435112b045cef46a5b252b5",
    "source": "8177d15ea59b9a846c85e06f63ac43e5d52277d40e2a59162d20b0ed6fea3110",
    "method": "982c36707d988608b27766380467f625c62a3c64ead861f69a62de2dd471d904",  # its rho: the policy's sea-level density, 1.2250122659906946
    "policy": "2fa820751d5741a0c593fc0f0587918c4f89931353bc6e1d8f4796c744169c7f",  # the policy it names: version 12, hash a372e1c65df5b85f (PHY-012, ENG-145)
    "files": "0004873c36fa08d5b45c7ff125a5a8b0e4b2daff20b09cb6e0546eaf5d2f41cc",
    "classes": "6922e15710e72d1f37924d7cd19917688d8c35dd79aeb02fcc70f61629f87fd7",
    "pitch_classes": "94e6f8e98d51b4b4ada34095f1608aae08a286602896243458c481ec71f9df09",
    "overall": "aaab77c6c7f15d9f950ee746f87f815b47cc2e659e64ce4315e08141dd9ea9ea",
    "measured_fm_by_class": "b17afe5ef08bed9bfc56022b1132251fed65e7ef17f259664a6fee7e8a533c1b",
    "measured_fm_by_pitch_ratio": "156a5c7543133ccefb2a312072432f6e2f9ef781ca5afe47e920bafdbda6c1ca",
    "pitch_factor_fit": "49afe597167cb16673156dda1b18f3103569c8614cdb7fd1e9171ace161d9157",
    "catalogue": "e9b2e6ab82297f13036142a1e52281a3f532b25d551815f3956641c987c76324",
    "records": "17a23672fb7b4ee7c5242eceb15d83e0e3cd11d65887fcf672174b2fe7af7665",
    "excluded": "3832b55dd3165749b352831f2aea1afb7e67fc539fa26e1fbf2a66c70831612c",
}
