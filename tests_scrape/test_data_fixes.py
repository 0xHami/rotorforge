"""CAT-036, CAT-037, CAT-041, SCR-044 and DAT-028 (docs/TODO.md) on saved inputs.

The KDE Direct product pages are excerpts of captures filed by the acquisition runs (`fixtures/kdedirect.com/`, README there):
KDE500XF-1350-G3 and KDE2306XF-2050 of 2026-11-07, KDE6213XF-108 of 2026-10-10. The iFlight pages are excerpts of captures of
2026-11-07 (`fixtures/shop.iflight.com/`): the eX8108 105KV and the GM5208-12 gimbal motor. T-Motor's MN701 S KV135 store page
is an excerpt of a capture of 2026-11-07 (`fixtures/store.tmotor.com/`). The eCalc side is the calculator records of the
2026-11-07 read (`tests/fixtures/ingest/calc_match/ecalc_motors.json`) and eCalc's own field strings saved from the logged-in
page (`fixtures/ecalc.ch/`), read through the fake calculator page. The KDE and T-Motor records of the 2026-11-07 runs as
committed (`tests/fixtures/ingest/calc_match/kde.json`, an excerpt of `kde_20261107T142616.json`, and
`tests/fixtures/ingest/promote/tmotor_mn701s_kv135_page_20261107.json`, of `tmotor_20261107T182247.json`) hold the misreads
CAT-036 corrects and the one-point tables CAT-040 describes. Nothing here opens the network (the conftest blocks sockets)."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from rotorforge_engine.catalog.access import AccessDenied, check_access, load_register
from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, read_candidates, write_candidates
from rotorforge_engine.catalog.ingest.calc_match import merge_calculator
from rotorforge_engine.catalog.ingest.cli import _load_candidates
from rotorforge_engine.catalog.ingest.cli import main as ingest_main
from rotorforge_engine.catalog.ingest.merge import merge_candidates
from rotorforge_engine.catalog.ingest.normalise import number, numbers
from rotorforge_engine.catalog.ingest.promote import plan_promotion
from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema import Motor
from rotorforge_scrape.adapters.manufacturers.iflight import IFLIGHT
from rotorforge_scrape.adapters.manufacturers.kde import KDE
from rotorforge_scrape.adapters.manufacturers.tmotor import TMOTOR
from rotorforge_scrape.gated import ecalc
from rotorforge_scrape.http import apply_rule

FIX = Path(__file__).parent / "fixtures"
CALC_MATCH = Path(__file__).parents[1] / "tests" / "fixtures" / "ingest" / "calc_match"
PROMOTE = Path(__file__).parents[1] / "tests" / "fixtures" / "ingest" / "promote"
MN701S_PAGE = "https://store.tmotor.com/product/mn701-s-kv135-motor-navigator-type.html"
REPARSED = datetime(2026, 11, 8, 10, 15, tzinfo=UTC)  # constructed: when the re-parse files below are written
_NAME = re.compile(r"name='([^']+)'")


def _capture(path: Path, url: str, fetched: date) -> tuple[RawCapture, bytes]:
    body = path.read_bytes()
    return RawCapture(url=url, fetched_at=fetched, content_type="text/html; charset=utf-8", sha256=hashlib.sha256(body).hexdigest(), path=str(path)), body


def _kde(slug: str, mpn: str, fetched: date):
    """The KDE adapter's parse of a saved product page, with the capture record the acquisition run would hand it."""
    cap, body = _capture(FIX / "kdedirect.com" / f"product_{slug}_excerpt.html", f"https://www.kdedirect.com/products/{slug}", fetched)
    return KDE.parse_specs(cap, body, "motor", mpn, None)


def _iflight(name: str, url: str, mpn: str):
    """The iFlight adapter's parse of a saved product page (fetched 2026-11-07), as a motor."""
    cap, body = _capture(FIX / "shop.iflight.com" / name, url, date(2026, 11, 7))
    return IFLIGHT.parse_specs(cap, body, "motor", mpn, None)


def _motor(rec) -> Motor:
    return Motor.model_validate({k: v for k, v in rec.to_component_dict().items() if k != "capture"})


# --------------------------------------------------------------------------- CAT-036
def test_thousands_separators_read_whole_on_the_saved_kde500xf_page():
    rec = _kde("kde500xf-1350-g3", "KDE500XF-1350-G3", date(2026, 11, 7))
    assert rec.fields["kv"] == 1350 and rec.fields["max_power_w"] == 2485  # "1,350 RPM/V" and "2,485 W (180 s)", once 1.35 and 2.485
    # 'Motor Weight: 300 g (325 g with Wire Leads)': the motor as delivered, with its leads (DECISIONS.md section 6), the 300 g named in the note
    assert rec.fields["max_current_a"] == 112 and rec.fields["rm_ohm"] == 0.006 and rec.fields["mass_g"] == 325
    assert rec.field_note["mass_g"].endswith("weights the page states: 300 g, 325 g")
    assert (rec.fields["cells_min"], rec.fields["cells_max"]) == (4, 7)
    prov = rec.to_component_dict()["provenance"]
    assert prov["kv"] == prov["max_power_w"] == {"source_id": rec.source.id, "derivation": "parsed_html", "retrieved_at": "2026-11-07"}
    assert rec.source.url == "https://www.kdedirect.com/products/kde500xf-1350-g3" and rec.source.publisher == "KDE Direct"
    m = _motor(rec)
    assert m.kv == 1350 and m.max_power_w == 2485 and not validate_all([m]).errors(m.id)  # a plausible motor once read whole
    # the other figures KDE prints with a separator (the KDE2306XF-2050 page's KV, this page's peak current and power, the 2-pole
    # RPM limit on KDE's ESC pages) and a decimal comma, which stays a decimal: iFlight's "1,5 A", eCalc's "1,0", the TODO's "0,386"
    assert number("2,050 RPM/V") == 2050 and number("3,665 W (2 s)") == 3665 and number("11,100 W (2 s)") == 11100
    assert number("360,000 rpm (2-Pole)") == 360000
    assert number("1,0") == 1.0 and number("0,386") == 0.386 and number("1,5 A") == 1.5 and number("24 A (180 s)") == 24
    assert numbers("280 / 370 / 380 motor, RPM < 30,000 @ 7.2V") == [280, 370, 380, 30000, 7.2]  # a brushed-ESC page on chinahobbyline.com


def test_the_kde2306xf_page_reads_2050_and_meets_ecalc_without_a_conflict():
    rec = _kde("kde2306xf-2050", "KDE2306XF-2050", date(2026, 11, 7))
    assert rec.fields["kv"] == 2050 and rec.fields["max_current_a"] == 24 and rec.fields["rm_ohm"] == 0.068
    _sources, calc = read_candidates(CALC_MATCH / "ecalc_motors.json")
    ecalc_rec = next(c for c in calc if c["mpn"] == "KDE2306XF-2050")  # eCalc's entry, read on 2026-11-07: 2050 KV, 0.6 A at 10 V
    merged, joined = merge_calculator(rec.to_component_dict(), ecalc_rec)
    # read as 2.05 the KV disagreed with eCalc's 2050 and set the conflict flag (tests/test_calc_match.py, on the record of that read);
    # read whole, every shared field agrees, and the page states each field eCalc has, so nothing joins and nothing is held back
    assert joined.conflicts == [] and merged["source_conflict"] is False and merged["kv"] == 2050
    assert joined.fields == [] and joined.held_back == []
    # the page's 'Motor Weight: 29 g (42 g with Wires/Bullets)': the motor as delivered is 42 g, and eCalc's 29 g is the weight the page
    # states without the wires, so the two agree (DECISIONS.md section 6); a calculator mass the page states nowhere still conflicts
    assert rec.fields["mass_g"] == 42.0 and ecalc_rec["mass_g"] == 29.0 and rec.field_note["mass_g"].endswith("weights the page states: 29 g, 42 g")
    _, other = merge_calculator(rec.to_component_dict(), {**ecalc_rec, "mass_g": 50.0})  # constructed: a calculator mass of 50 g
    assert [f.detail for f in other.conflicts] == ["mass_g: 42.0 vs 50.0 across 2 sources"]
    assert merged["io_at_v"] == 10.0 and merged["provenance"]["io_at_v"]["source_id"] == rec.source.id  # KDE's own voltage, not eCalc's


# --------------------------------------------------------------------------- CAT-037
def test_the_io_voltage_in_the_key_becomes_io_at_v_on_the_saved_kde6213xf_page():
    rec = _kde("kde6213xf-108", "KDE6213XF-108", date(2026, 10, 10))
    assert (rec.fields["io_a"], rec.fields["io_at_v"]) == (0.6, 10.0)  # "Io (@10V)": "0.6 A"
    prov = rec.to_component_dict()["provenance"]
    assert prov["io_at_v"] == prov["io_a"] == {"source_id": rec.source.id, "derivation": "parsed_html", "retrieved_at": "2026-10-10"}
    assert "Io (@10V)" not in rec.unmapped and _motor(rec).io_at_v == 10.0
    kde500 = _kde("kde500xf-1350-g3", "KDE500XF-1350-G3", date(2026, 11, 7))
    assert (kde500.fields["io_a"], kde500.fields["io_at_v"]) == (4.2, 10.0)


def test_the_io_voltage_in_the_value_or_in_a_key_of_its_own_on_saved_iflight_pages():
    ex = _iflight("product_ex8108-105kv_excerpt.html", "https://shop.iflight.com/ex8108-105kv-brushless-motor-pro959", "eX8108 105KV")
    assert (ex.fields["io_a"], ex.fields["io_at_v"]) == (0.6, 22.2)  # "NO Load Current: 0.6A/22.2V": the voltage in the value
    prov = ex.to_component_dict()["provenance"]
    assert prov["io_at_v"] == prov["io_a"] == {"source_id": ex.source.id, "derivation": "parsed_html", "retrieved_at": "2026-11-07"}
    assert ex.source.url == "https://shop.iflight.com/ex8108-105kv-brushless-motor-pro959" and ex.source.publisher == "iFlight"
    gm = _iflight("product_gm5208-12_excerpt.html", "https://shop.iflight.com/ipower-motor-gm5208-12-brushless-gimbal-motor-pro279", "GM5208-12")
    # "No-load current: 0.09±0.1 A" and, on the next line, "No-load volts: 20V": the page's own voltage for its no-load current
    assert (gm.fields["io_a"], gm.fields["io_at_v"]) == (0.09, 20.0) and "No-load volts" not in gm.unmapped
    assert gm.unmapped["Load volts"] == "20V" and gm.unmapped["No-load Rpm"] == "456~504 RPM"  # the loaded test's figures stay unmapped
    gm_prov = gm.to_component_dict()["provenance"]
    assert gm_prov["io_at_v"] == {"source_id": gm.source.id, "derivation": "parsed_html", "retrieved_at": "2026-11-07"}


# --------------------------------------------------------------------------- CAT-041 in the file promote
def _tmotor_mn701s() -> CandidateRecord:
    """The `tmotor` adapter's parse of the saved MN701 S KV135 store page (fetched 2026-11-07), named as the run named it."""
    cap, body = _capture(FIX / "store.tmotor.com" / "product_mn701-s-kv135_excerpt.html", MN701S_PAGE, date(2026, 11, 7))
    return TMOTOR.parse_specs(cap, body, "motor", "MN701 S KV135", "T-Motor MN701 S KV135")


def test_an_old_file_and_its_reparse_give_the_reparses_tables_and_values_only(tmp_path, capsys):
    """The run files as committed (`kde_20261107T142616.json`: KDE's "2,050" and "1,350" read as 2.05 and 1.35;
    `tmotor_20261107T182247.json`: the MN701 S KV135 page's one performance table filed as 80 one-point tables) and the saved pages
    parsed again into later files, as the reparse job writes them (constructed names; `written_at` 2026-11-08 10:15 UTC). Each
    re-parse supersedes the old read of its page: the promote takes 2050 and 1350 and flags no conflict, and the MN701 S part is
    made of the re-parse alone. The re-parse reads the saved T-Motor page by KV and by throttle sweep (CAT-040): its KV135 record files
    its own table's values and two sweeps, one table each, where the old read filed both windings' points as 80 one-point tables, and
    what keeps the old tables out is that the old read never reaches the merge."""
    cand = tmp_path / "cand"
    cand.mkdir()
    shutil.copy(CALC_MATCH / "kde.json", cand / "kde_20261107T142616.json")  # the committed runs' records under the runs' file names
    shutil.copy(PROMOTE / "tmotor_mn701s_kv135_page_20261107.json", cand / "tmotor_20261107T182247.json")
    shutil.copy(CALC_MATCH / "ecalc_motors.json", cand / "ecalc_motors_2026-11-07.json")
    fixed = [_kde("kde2306xf-2050", "KDE2306XF-2050", date(2026, 11, 7)), _kde("kde500xf-1350-g3", "KDE500XF-1350-G3", date(2026, 11, 7))]
    tmotor = _tmotor_mn701s()
    for rec in [*fixed, tmotor]:
        apply_rule(rec, check_access(rec.source.url))  # the register row, as the reparse job puts it on its candidates
    write_candidates(fixed, cand / "kde_20261108T101500_reparse.json", written_at=REPARSED)
    write_candidates([tmotor], cand / "tmotor_20261108T101500_reparse.json", written_at=REPARSED)
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(tmp_path / "sourced")]) == 0
    out = capsys.readouterr().out
    for cid, name, slug in (("RF-MOT-85C13B52", "KDE2306XF-2050", "kde2306xf-2050"), ("RF-MOT-23744DE3", "KDE500XF-1350-G3", "kde500xf-1350-g3")):
        assert (f"superseded {cid} (KDE Direct {name}) of kde_20261107T142616.json: https://www.kdedirect.com/products/{slug} read again in "
                "kde_20261108T101500_reparse.json, written 2026-11-08T10:15:00+00:00, after kde_20261107T142616.json, written "
                "2026-11-07T14:26:16+00:00") in out
    assert (f"superseded RF-MOT-EEC06EF8 (T-Motor MN701 S KV135) of tmotor_20261107T182247.json: {MN701S_PAGE} read again in "
            "tmotor_20261108T101500_reparse.json, written 2026-11-08T10:15:00+00:00, after tmotor_20261107T182247.json, written "
            "2026-11-07T18:22:47+00:00") in out
    assert "superseded 3 older reads, retired 0" in out
    # the one conflict flagged is KDE7215XF-135 against its eCalc entry, a record the re-parse leaves as the run read it
    assert "conflicts flagged 1," in out and "calculator KDE Direct KDE7215XF-135 -> RF-MOT-976D195E: joined no field; held back io_at_v; conflict" in out
    cat = Catalogue.load_dir(tmp_path / "sourced")
    kde2306, kde500 = cat.get("RF-MOT-85C13B52"), cat.get("RF-MOT-23744DE3")
    assert kde2306.kv == 2050 and kde2306.source_conflict is False  # eCalc's entry (2050 KV) joined without a conflict
    assert kde2306.notes.endswith("calculator entry KDE Direct KDE2306XF-2050 joined: no field")  # KDE states every field eCalc has
    assert kde500.kv == 1350 and kde500.max_power_w == 2485 and (kde500.io_a, kde500.io_at_v) == (4.2, 10.0)
    assert cat.is_sourced(kde2306) and cat.is_sourced(kde500) and not any(c.kv in (2.05, 1.35) for c in cat.components.values())
    assert {cat.get(c).kv for c in ("RF-MOT-19BB52C3", "RF-MOT-976D195E")} == {885, 135}  # the run's other records promote as read
    # the MN701 S part is the re-parse alone: its KV135 sweeps stay under KV x V, so it promotes (the old read's tables of both windings did not)
    recs, origins, _notes = _load_candidates(cand, Catalogue())
    pub = {s.id: s.publisher_class for f in sorted(cand.glob("*.json")) for s in read_candidates(f)[0]}
    plan = plan_promotion(recs, pub, origins=origins)
    (mn701s,) = [o for o in plan.outcomes if o.label == "RF-MOT-EEC06EF8"]
    (reparse,) = [i for i, o in enumerate(origins) if o.label == "tmotor_20261108T101500_reparse.json"]
    old = next(r for r, o in zip(recs, origins, strict=True) if o.label == "tmotor_20261107T182247.json")
    assert mn701s.inputs == [reparse] and mn701s.promoted and mn701s.reasons == []
    assert mn701s.record["thrust_tables"] == tmotor.to_component_dict()["thrust_tables"] and len(mn701s.record["thrust_tables"]) == 2
    assert len(old["thrust_tables"]) == 80 and not mn701s.record.get("notes", "").startswith("merged from")
    # the re-parse's values: the page prints a table per KV, 'Idle Current（20V）: 0.9A' (KV135's) and 'Idle Current（17V）: 2.0A' (the
    # other KV's); the KV135 record reads its own table, 0.9 A at 20 V, where the run's read filed the other variant's 2.0 A
    assert (mn701s.record["io_a"], mn701s.record["io_at_v"]) == (0.9, 20.0) and old["io_a"] == 2.0 and "io_at_v" not in old
    # without the supersession both reads of the page would have reached the merge as two documents of one part
    both, _ = merge_candidates([old, recs[reparse]], pub)
    assert both[0]["notes"].startswith(f"merged from 2 documents: {MN701S_PAGE}")


def test_an_undated_hand_made_file_loses_to_a_dated_one_and_the_report_says_so(tmp_path, capsys):
    """The KDE6213XF-108 page read by the first live ingestion on 2026-10-10, outside the acquisition jobs
    (`kde_6213xf_108_page.json`, written before candidates files stated when they were written: no `written_at`, no timestamp in
    its name), and the saved page of that day parsed again into a file that states it (constructed name `kde6213_reparse.json`,
    which sorts first, so the undated file is the later input). One capture, read twice: the dated file stands and the report
    says why."""
    cand = tmp_path / "cand"
    cand.mkdir()
    shutil.copy(PROMOTE / "kde_6213xf_108_page.json", cand / "kde_6213xf_108_page.json")
    page = _kde("kde6213xf-108", "KDE6213XF-108", date(2026, 10, 10))
    apply_rule(page, check_access(page.source.url))
    write_candidates([page], cand / "kde6213_reparse.json", written_at=REPARSED)
    assert sorted(f.name for f in cand.glob("*.json")) == ["kde6213_reparse.json", "kde_6213xf_108_page.json"]
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(tmp_path / "sourced")]) == 0
    out = capsys.readouterr().out
    assert ("superseded RF-MOT-934037FA (KDE Direct KDE6213XF-108) of kde_6213xf_108_page.json: https://www.kdedirect.com/products/kde6213xf-108 "
            "read again in kde6213_reparse.json, written 2026-11-08T10:15:00+00:00; kde_6213xf_108_page.json states no date (no "
            "written_at, no timestamp in its name), and an undated file loses to a dated one") in out
    assert "superseded 1 older reads, retired 0" in out
    kde = Catalogue.load_dir(tmp_path / "sourced").get("RF-MOT-934037FA")
    assert kde.name == page.name != "KDE6213XF-108" and kde.kv == 108 and (kde.io_a, kde.io_at_v) == (0.6, 10.0)  # the re-parse's record


# --------------------------------------------------------------------------- SCR-044
def _saved_page() -> ecalc.FakeCalculatorPage:
    """The calculator as saved on 2026-11-07: the manufacturer dropdown, the saved motor labels and the field strings of the sample
    entry (EMAX BL2210-25), all eCalc's own (the same page tests_scrape/test_ecalc_port.py builds)."""
    saved = json.loads((FIX / "ecalc.ch" / "options_2026-11-07_excerpt.json").read_text())
    by_name = {name: key for key, sel in ecalc.ECALC_SELECTORS.items() for name in _NAME.findall(sel)}
    db: dict[str, dict[str, dict[str, str]]] = {man: {} for man in saved["manufacturers"] if man != "select..."}
    for man, labels in saved["target_samples"].items():
        db[man] = {label: {} for label in labels if label != "custom"}
    db["EMAX"]["BL2210-25 (1560)"] = {by_name[name]: raw for name, raw in saved["sample_motor"].items()}
    return ecalc.FakeCalculatorPage(db, batteries={"LiPo 1300mAh - 80/120C": {}})


def test_ecalc_records_carry_the_register_row_of_ecalc_ch(tmp_path):
    row = load_register()["ecalc.ch"]
    assert (row.cost.value, row.terms.value, row.access.value, row.licence.value) == ("membership", "api_only", "browser", "private_use")
    rec = ecalc.read_motor_records(_saved_page(), motors=["BL2210-25"], sleep=lambda s: None)[0]
    src = rec.source
    assert (src.cost, src.cost_note, src.terms, src.access, src.robots) == (row.cost, row.cost_note, row.terms, row.access, row.robots)
    assert src.is_paid and src.cost_note == "membership required for the full database; price on ecalc.ch" and src.licence.value == "private_use"
    cell = ecalc.read_battery_records(_saved_page(), types=["LiPo 1300mAh - 80/120C"], sleep=lambda s: None)[0]
    assert (cell.source.cost, cell.source.terms, cell.source.access) == (row.cost, row.terms, row.access) and cell.fields == {"chemistry": "lipo"}
    # the flag travels in the candidates file, so the catalogue's paid-source audit sees the source and every part citing it
    write_candidates([rec], tmp_path / "ecalc.json")
    sources, comps = read_candidates(tmp_path / "ecalc.json")
    cat = Catalogue()
    for s in sources:
        cat.add_source(s)
    assert [s.id for s in cat.paid_sources()] == [src.id] and sources[0].cost.value == "membership" and sources[0].terms.value == "api_only"
    assert comps[0]["provenance"]["rm_ohm"]["source_id"] == src.id


def test_without_its_register_row_the_ecalc_reader_stops():
    with pytest.raises(AccessDenied, match=r"ecalc\.ch: no row"):  # a membership without a row would be an unflagged cost (DECISIONS.md §7)
        ecalc.read_motor_records(_saved_page(), motors=["BL2210-25"], sleep=lambda s: None, register={})
    with pytest.raises(AccessDenied, match=r"ecalc\.ch: no row"):
        ecalc.read_battery_records(_saved_page(), types=["LiPo 1300mAh - 80/120C"], sleep=lambda s: None, register={})
