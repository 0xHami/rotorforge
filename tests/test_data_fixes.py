"""CAT-036, CAT-037, CAT-038, CAT-041 and DAT-028 (docs/TODO.md) in the engine, on excerpts of real documents and real candidates.

`fixtures/ingest/promote/` holds verbatim excerpts of the committed candidates files (README there): a CNHL battery the schema
refuses, the contractor's listing seeds and workshop list (no brand, no MPN), three documents of the KDE6213XF-108 (its product
page read by the first live ingestion on 2026-10-10 and again by the acquisition run on 2026-11-07, and its performance sheet),
and T-Motor's MN701 S KV135 as the run filed it. `fixtures/ingest/calc_match/` holds the manufacturer and eCalc records
`tests/test_calc_match.py` matches. The KDE2306XF-2050 page parsed again is the KDE adapter's parse of the saved page the run read
(`tests_scrape/fixtures/kdedirect.com/`, fetched 2026-11-07). A test that copies an excerpt into a candidates directory gives it
the name of the file it was copied from, so the promote dates it as it dates the original. Strings quoted from a page name the
page; a record, file or string built inside a test is marked constructed."""
from __future__ import annotations

import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from rotorforge_engine import Catalogue
from rotorforge_engine.catalog.access import check_access
from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, read_candidates, read_candidates_file, write_candidates
from rotorforge_engine.catalog.ingest.calc_match import is_calculator_record, merge_calculator
from rotorforge_engine.catalog.ingest.cli import _load_candidates
from rotorforge_engine.catalog.ingest.cli import main as ingest_main
from rotorforge_engine.catalog.ingest.html_tables import parse_component_page
from rotorforge_engine.catalog.ingest.normalise import normalise_record, number, numbers
from rotorforge_engine.catalog.ingest.promote import (
    Origin,
    captured_urls,
    document_key,
    evidence,
    file_dating,
    plan_promotion,
    plan_scope,
    stale_values,
    statements,
    strip_ingest_keys,
)
from rotorforge_engine.schema import PublisherClass, parse_component
from rotorforge_scrape.adapters.manufacturers.kde import KDE
from rotorforge_scrape.http import apply_rule

FIX = Path(__file__).parent / "fixtures" / "ingest"
CALC_MATCH = FIX / "calc_match"
PROMOTE = FIX / "promote"
KDE_PAGES = Path(__file__).parents[1] / "tests_scrape" / "fixtures" / "kdedirect.com"
UNREADABLE = ("cnhl_battery.json", "contractor_v9_seller_seeds.json", "contractor_v9_workshop_seed.json")
KDE6213 = "RF-MOT-934037FA"  # KDE Direct KDE6213XF-108
KDE6213_PAGE = "https://www.kdedirect.com/products/kde6213xf-108"
KDE2306 = "RF-MOT-85C13B52"  # KDE Direct KDE2306XF-2050
KDE2306_PAGE = "https://www.kdedirect.com/products/kde2306xf-2050"
ECALC = "https://www.ecalc.ch/xcoptercalc.php"
RUN = "kde_20261107T142616.json"  # the committed KDE run's candidates file, which `calc_match/kde.json` is an excerpt of
REPARSE = "kde_20261108T101500_reparse.json"  # constructed: the file a reparse at 2026-11-08 10:15 UTC writes
REPARSED = datetime(2026, 11, 8, 10, 15, tzinfo=UTC)


def _copy(dest: Path, *files: Path | tuple[Path, str]) -> Path:
    """Copy each file into `dest`, under its own name or the name given with it."""
    dest.mkdir()
    for f in files:
        src, name = f if isinstance(f, tuple) else (f, f.name)
        shutil.copy(src, dest / name)
    return dest


def _records(*files: Path) -> tuple[list[dict], dict[str, PublisherClass]]:
    recs: list[dict] = []
    pub: dict[str, PublisherClass] = {}
    for f in files:
        sources, items = read_candidates(f)
        pub.update({s.id: s.publisher_class for s in sources})
        recs.extend(items)
    return recs, pub


def _every_fixture() -> tuple[list[dict], dict[str, PublisherClass]]:
    return _records(*sorted(CALC_MATCH.glob("*.json")), *sorted(PROMOTE.glob("*.json")))


def _verdicts(plan) -> dict[str, tuple]:
    """Each part's verdict as the plan leaves it: the component (or the merged record), the reasons, the warnings; each calculator
    entry not promoted with its reason."""
    out: dict[str, tuple] = {}
    for o in plan.outcomes:
        out[o.label] = (o.component.model_dump(mode="json") if o.component is not None else o.record, o.reasons, o.warnings)
    for n in plan.not_promoted:
        out[f"calculator {n.unmatched.label}"] = (n.reason,)
    return out


# --------------------------------------------------------------------------- CAT-036
def test_a_comma_before_three_digits_groups_thousands_and_any_other_comma_is_a_decimal():
    assert number("1,350 RPM/V") == 1350 and number("2,485 W (180 s)") == 2485 and number("2,050 RPM/V") == 2050  # KDE Direct
    assert number("12,875 W (2 s)") == 12875 and number("360,000 rpm (2-Pole)") == 360000  # KDE Direct: peak power, ESC RPM limit
    assert number("1,0") == 1.0 and number("0,386") == 0.386 and number("1,5 A") == 1.5  # a leading 0 or fewer than three digits: a decimal
    assert number("0.202 Ω") == 0.202 and number("ф4 mm") == 4 and number("") is None  # figures without a comma read as before
    assert numbers("25,26,28,30,32,35mm") == [25.26, 28.3, 32.35]  # iFlight's list of sizes: no group of three, read as before
    assert numbers("Approx. 2.4-inch 320 × 240, 260,000-color IPS LCD") == [2.4, 320, 240, 260000]  # chinahobbyline.com, ISDT BG-8S checker


def test_a_comma_followed_by_a_space_separates_a_list_and_never_joins_two_figures():
    # chinahobbyline.com, 2026-11-07: the Hobbywing QuicRun WP 10BL80 page (once read 540.555, then 540555), the QuicRun 1625 page
    assert number("Supports 540, 555 and other compatible brushed motors.") == 540
    assert number("280, 370 and 380-size brushed motors") == 280
    assert number("KV ≤ 4000, 3665-size motor") == 4000  # the EzRun MAX10 G2S page (once read 4000.3665)
    assert number("M3, 39 × 98mm") == 3  # the Platinum 260A HV page (once read 3.39)
    assert number("1 350 RPM/V") == 1350 and number("2,050 RPM/V") == 2050  # constructed: a space or a comma between digits still groups


# --------------------------------------------------------------------------- CAT-037
def test_the_io_voltage_reads_from_the_same_page_and_is_never_assumed():
    html = (FIX / "tmotor_u8ii_pro_tables.html").read_text()
    fields, _unmapped, _tables = parse_component_page(html, "motor", "T-Motor", "U8II Pro KV100")
    assert (fields["io_a"], fields["io_at_v"]) == (1.0, 24.0)  # the T-Motor store page: "Idle Current(24V)": "1.0A"
    f, _ = normalise_record({"NO Load Current": "0.6A/22.2V"}, "motor")  # shop.iflight.com, eX8108 105KV, 2026-11-07: the voltage in the value
    assert (f["io_a"], f["io_at_v"]) == (0.6, 22.2)
    # shop.iflight.com, GM5208-12 gimbal motor, 2026-11-07: the voltage is a key of its own on the next line
    f, u = normalise_record({"No-load current": "0.09±0.1 A", "No-load volts": "20V", "Load volts": "20V"}, "motor")
    assert (f["io_a"], f["io_at_v"]) == (0.09, 20.0) and u == {"Load volts": "20V"}  # the loaded test's voltage is not the no-load one
    f, u = normalise_record({"No load current": "0.5 A"}, "motor")  # constructed: no voltage anywhere on the page, none assumed
    assert f == {"io_a": 0.5} and u == {}
    f, u = normalise_record({"Io (@10V)": "0.6 A", "No-load volts": "20V"}, "motor")  # constructed: the page names two voltages
    assert f == {"io_a": 0.6} and u == {"No-load volts": "20V"}  # neither is chosen, and the string is kept
    f, u = normalise_record({"No-load volts": "20V"}, "motor")  # constructed: a voltage without the current it belongs to
    assert f == {} and u == {"No-load volts": "20V"}
    f, _ = normalise_record({"Io (@10V)": "0.6 A @ 24 V"}, "motor")  # constructed: two voltages for one current, neither is taken
    assert f["io_a"] == 0.6 and "io_at_v" not in f
    f, u = normalise_record({"Io (@10V)": "0.6 A", "No load current": "0.5 A"}, "motor")  # constructed: two lines that disagree
    assert f == {} and u == {"Io (@10V)": "0.6 A", "No load current": "0.5 A"}  # file none, never the last one read, and both stay raw
    f, _ = normalise_record({"Io (@10V)": "0.5 A", "No load current": "0.5 A"}, "motor")  # constructed: two lines that agree
    assert (f["io_a"], f["io_at_v"]) == (0.5, 10.0)  # the pair is the stating line's: its voltage travels with the current
    f, u = normalise_record({"IO Processor": "STM32F100: 32 Bit Arm Cortex-M3, 24MHz"}, "flight_controller")  # ArduPilot board page
    assert "io_at_v" not in f  # a no-load voltage is a motor figure
    f, u = normalise_record({"No-load volts": "20V"}, "esc")  # constructed
    assert "io_at_v" not in f and u == {"No-load volts": "20V"}


# --------------------------------------------------------------------------- CAT-038
def test_promote_finishes_on_records_it_cannot_read_and_promotes_the_rest(tmp_path, capsys):
    readable = [*sorted(CALC_MATCH.glob("*.json")), PROMOTE / "kde_6213xf_108_page.json", PROMOTE / "kde_6213xf_108_KDE6213-108kV.json"]
    cand = _copy(tmp_path / "cand", *readable, *(PROMOTE / n for n in UNREADABLE))
    ref = _copy(tmp_path / "ref", *readable)
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(tmp_path / "sourced")]) == 0
    out = capsys.readouterr().out
    # the battery the schema refuses is held with the parse error; the files that name no part get one line each
    assert "held RF-BAT-A71B3952: parse error: Battery: chemistry: Field required; cells: Field required" in out
    assert "skipped 2 records of contractor_v9_seller_seeds.json: no brand or MPN" in out
    assert "skipped 2 records of contractor_v9_workshop_seed.json: no brand or MPN" in out
    assert "calculator records matched 4 (fields added to 1), not promoted 13" in out and "skipped 4 without brand or MPN" in out
    assert "superseded 0 older reads, retired 0" in out
    # the rest promotes exactly as it does without them
    assert ingest_main(["promote", "--candidates", str(ref), "--out", str(tmp_path / "ref_sourced")]) == 0
    got, want = Catalogue.load_dir(tmp_path / "sourced"), Catalogue.load_dir(tmp_path / "ref_sourced")
    assert set(got.components) == set(want.components) and "RF-BAT-A71B3952" not in got.components
    assert all(got.get(cid).model_dump() == want.get(cid).model_dump() for cid in got.components)
    kde = got.get(KDE6213)  # the page and the performance sheet of the KDE6213XF-108, one part
    assert got.is_sourced(kde) and kde.kv == 108 and len(kde.thrust_tables) == 16


def test_the_plan_accounts_for_every_input_record_once():
    recs, pub = _every_fixture()
    plan = plan_promotion(recs, pub)
    seen = ([i for o in plan.outcomes for i in o.inputs] + [s.index for s in plan.skipped] + [i for n in plan.not_promoted for i in n.inputs]
            + [s.index for s in plan.superseded])
    assert sorted(seen) == list(range(len(recs)))
    by_id = {o.record["id"]: o for o in plan.outcomes}
    kde = by_id[KDE6213]  # the page read of 2026-11-07 and the performance sheet; the page read of 2026-10-10 is superseded
    (old,) = [s for s in plan.superseded if recs[s.index]["id"] == KDE6213]
    assert recs[old.index]["provenance"]["kv"]["retrieved_at"] == "2026-10-10" and recs[old.by]["provenance"]["kv"]["retrieved_at"] == "2026-11-07"
    assert kde.promoted and sorted(kde.inputs) == sorted(i for i, r in enumerate(recs) if r.get("id") == KDE6213 and i != old.index)
    xing = by_id["RF-MOT-85667943"]  # iFlight's XING 1303 and eCalc's XING X1303-5000KV joined under the manufacturer id
    assert xing.promoted and sorted(recs[i]["mpn"] for i in xing.inputs) == ["XING 1303", "XING X1303-5000KV"] and xing.component.rm_ohm == 0.386
    battery = by_id["RF-BAT-A71B3952"]
    assert battery.component is None and not battery.promoted and battery.reasons[0].startswith("parse error: Battery: chemistry")
    assert {recs[s.index].get("store") or recs[s.index].get("name") for s in plan.skipped} >= {"Rotor Village", "Weller WE1010NA 70 W digital soldering station"}
    assert all(s.reason == "no brand or MPN" for s in plan.skipped) and len(plan.skipped) == 4
    lone = next(n for n in plan.not_promoted if recs[n.inputs[0]]["mpn"] == "BL2210-25")
    assert lone.reason == "calculator record not promoted: no candidate: no EMAX motor held"


# --------------------------------------------------------------------------- CAT-041: each document's newest parse
def test_a_file_is_dated_by_its_written_at_else_by_its_jobs_name_else_not_at_all(tmp_path):
    run = datetime(2026, 11, 7, 14, 26, 16, tzinfo=UTC)
    later = datetime(2026, 11, 8, 10, 15, tzinfo=UTC)
    assert file_dating("kde_20261107T142616.json", None) == run  # the name the acquisition run gave its candidates file
    assert file_dating("tmotor_20261108T101500_reparse.json", None) == later  # constructed name: the file a reparse at 10:15 writes
    assert file_dating("kde_20261107T142616.json", later) == later  # the file's own written_at comes first
    for name in ("kde_6213xf_108_page.json", "ecalc_motors_2026-11-07.json", "contractor_v9_seller_seeds.json"):
        assert file_dating(name, None) is None  # the files of 2026-10-10 and the eCalc read's names: undated
    assert file_dating("kde_20261399T999999.json", None) is None  # constructed: digits in the shape of a stamp that are no time
    write_candidates([], tmp_path / "stated.json", written_at=later)
    assert json.loads((tmp_path / "stated.json").read_text())["written_at"] == "2026-11-08T10:15:00+00:00"
    assert read_candidates_file(tmp_path / "stated.json").written_at == later
    before = datetime.now(UTC).replace(microsecond=0)
    write_candidates([], tmp_path / "now.json")  # unless told otherwise, the time of writing
    stamped = read_candidates_file(tmp_path / "now.json").written_at
    assert stamped is not None and before <= stamped <= datetime.now(UTC) + timedelta(seconds=1)
    assert read_candidates_file(PROMOTE / "kde_6213xf_108_page.json").written_at is None  # a file written before CAT-041 states none
    assert read_candidates_file(PROMOTE / "contractor_v9_seller_seeds.json").written_at is None  # nor does the older bare list
    # a written_at that is no time dates nothing: the file promote says so and dates the file by its name (constructed file)
    bad = tmp_path / "bad"
    bad.mkdir()
    page = json.loads((PROMOTE / "kde_6213xf_108_page_20261107.json").read_text())
    (bad / "kde_20261107T142616.json").write_text(json.dumps({**page, "written_at": "yesterday"}))
    recs, origins, notes = _load_candidates(bad, Catalogue())
    assert len(recs) == 1 and origins[0].written_at == run
    assert notes == ["written_at of kde_20261107T142616.json is no ISO 8601 time ('yesterday'); the file is dated by its name or undated"]


def test_a_store_page_and_a_pdf_of_one_motor_still_merge(tmp_path, capsys):
    """The KDE6213XF-108's page and performance PDF read by the first live ingestion on 2026-10-10 (two undated files), and the page as the acquisition
    run read it on 2026-11-07 (record 92 of `kde_20261107T142616.json`): the newer capture of the page supersedes the older one,
    and the PDF, a document of its own, still merges with the page that stands."""
    cand = _copy(tmp_path / "cand", PROMOTE / "kde_6213xf_108_page.json", PROMOTE / "kde_6213xf_108_KDE6213-108kV.json",
                 (PROMOTE / "kde_6213xf_108_page_20261107.json", "kde_20261107T142616.json"))
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(tmp_path / "sourced")]) == 0
    out = capsys.readouterr().out
    assert (f"superseded {KDE6213} (KDE Direct KDE6213XF-108) of kde_6213xf_108_page.json: {KDE6213_PAGE} fetched again on 2026-11-07 "
            "and read in kde_20261107T142616.json; this read is of the capture of 2026-10-10") in out
    assert out.count("superseded RF-") == 1 and "superseded 1 older reads, retired 0" in out  # the PDF is not a read of the page
    kde = Catalogue.load_dir(tmp_path / "sourced").get(KDE6213)
    assert kde.kv == 108 and kde.provenance["kv"].retrieved_at.isoformat() == "2026-11-07"  # the page read of 2026-11-07
    assert len(kde.thrust_tables) == 16 and kde.provenance["thrust_tables"].derivation.value == "parsed_pdf"  # the PDF's tables
    assert kde.notes.startswith("merged from 2 documents: ") and "KDE6213-108kV.pdf" in kde.notes.split("; ")[0] + kde.notes.split("; ")[1]


def test_a_record_without_a_capture_is_one_document_per_part():
    """eCalc's records carry no capture and cite one URL for every motor and battery entry (`ecalc_motors.json`,
    `ecalc_batteries.json`, both of the read of 2026-11-07): each entry is a document of its own, so the two files supersede
    nothing, and a newer read of the motor entries supersedes those entries and never the battery."""
    battery, pub_b = _records(CALC_MATCH / "ecalc_batteries.json")
    motors, pub_m = _records(CALC_MATCH / "ecalc_motors.json")
    pub = {**pub_b, **pub_m}
    keys = {document_key(r) for r in battery + motors}
    assert len(keys) == 17 and all(k[:2] == ("page", ECALC) for k in keys if k is not None)  # one URL, seventeen documents
    undated = [Origin("ecalc_batteries_2026-11-07.json", None, 0)] * len(battery) + [Origin("ecalc_motors_2026-11-07.json", None, 1)] * len(motors)
    assert plan_promotion(battery + motors, pub, origins=undated).superseded == []
    # beside reads that were saved (the run's KDE records, each with its capture), still: no capture names eCalc's URL
    kde, pub_k = _records(CALC_MATCH / "kde.json")
    assert all(document_key(r, captured_urls(kde))[:2] == ("page", ECALC) for r in battery + motors)
    beside = plan_promotion(battery + motors + kde, {**pub, **pub_k}, origins=undated + [Origin(RUN, file_dating(RUN, None), 2)] * len(kde))
    assert beside.superseded == [] and len(beside.promoted) == 6
    # constructed: the motor entries filed again by a later read, in a file that states when it was written
    reread = Origin("ecalc_motors_20261108T101500.json", datetime(2026, 11, 8, 10, 15, tzinfo=UTC), 2)
    plan = plan_promotion(battery + motors + motors, pub, origins=undated + [reread] * len(motors))
    first = range(len(battery), len(battery) + len(motors))
    assert sorted(s.index for s in plan.superseded) == list(first) and all(s.by >= len(battery) + len(motors) for s in plan.superseded)
    assert plan.superseded[0].reason == (f"{ECALC} read again in ecalc_motors_20261108T101500.json, written 2026-11-08T10:15:00+00:00; "
                                         "ecalc_motors_2026-11-07.json states no date (no written_at, no timestamp in its name), and an "
                                         "undated file loses to a dated one")
    assert plan.orphaned == []  # every entry is read again under its own part


def test_the_newest_read_is_the_newer_capture_then_the_dated_and_later_file_then_the_later_input():
    """The KDE6213XF-108 page read from its capture of 2026-10-10 (`kde_6213xf_108_page.json`) and of 2026-11-07 (record 92 of
    `kde_20261107T142616.json`), filed under constructed origins."""
    old, pub_old = _records(PROMOTE / "kde_6213xf_108_page.json")
    new, pub_new = _records(PROMOTE / "kde_6213xf_108_page_20261107.json")
    pub = {**pub_old, **pub_new}

    def at(*a: int) -> datetime:
        return datetime(*a, tzinfo=UTC)

    def stands(records: list[dict], origins: list[Origin]) -> tuple[list[int], list[str]]:
        plan = plan_promotion(records, pub, origins=origins)
        gone = {s.index for s in plan.superseded}
        return [i for i in range(len(records)) if i not in gone], [s.reason for s in plan.superseded]

    # a capture fetched again beats the older capture, even when the older one was parsed again in a later file
    keep, why = stands(old + new, [Origin("constructed_reparse.json", at(2026, 11, 9), 1), Origin("kde_20261107T142616.json", at(2026, 11, 7, 14, 26, 16), 0)])
    assert keep == [1] and why == [f"{KDE6213_PAGE} fetched again on 2026-11-07 and read in kde_20261107T142616.json; this read is of the capture of 2026-10-10"]
    # one capture parsed twice: the dated file beats the undated one, the later date the earlier one, the later input a tie
    keep, why = stands(old + old, [Origin("a.json", at(2026, 11, 8), 0), Origin("b.json", None, 1)])
    assert keep == [0] and "b.json states no date" in why[0]
    keep, why = stands(old + old, [Origin("a.json", at(2026, 11, 9), 0), Origin("b.json", at(2026, 11, 8), 1)])
    assert keep == [0] and why == [f"{KDE6213_PAGE} read again in a.json, written 2026-11-09T00:00:00+00:00, after b.json, written 2026-11-08T00:00:00+00:00"]
    keep, why = stands(old + old, [Origin("a.json", None, 0), Origin("b.json", None, 1)])
    assert keep == [1] and why == [f"{KDE6213_PAGE} read again in b.json, the later of the two in the input (neither file states a date)"]


def test_a_component_whose_every_read_now_files_another_part_leaves_the_output(tmp_path, capsys):
    """The run's KDE2306XF-2050 record (`calc_match/kde.json`, an excerpt of `kde_20261107T142616.json`) promotes. Its page is
    then read again into a later file under another MPN (constructed: the same record with its MPN and id changed, as a naming
    fix would file it). The newest read of the page names another part, so no document of RF-MOT-85C13B52 is left: the report
    says so and the promote takes it out of the output, and the part the newer read names promotes in its place."""
    cand = _copy(tmp_path / "cand", (CALC_MATCH / "kde.json", "kde_20261107T142616.json"))
    sourced = tmp_path / "sourced"
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(sourced)]) == 0
    assert "RF-MOT-85C13B52" in Catalogue.load_dir(sourced).components
    data = json.loads((CALC_MATCH / "kde.json").read_text())
    old = next(r for r in data["components"] if r["mpn"] == "KDE2306XF-2050")
    renamed = dict(old, mpn="KDE2306XF", id=CandidateRecord("motor", "KDE Direct", "KDE2306XF", "").component_id())  # constructed
    (cand / "kde_20261108T101500_reparse.json").write_text(json.dumps({"written_at": "2026-11-08T10:15:00+00:00", "sources": data["sources"],
                                                                        "components": [renamed]}))  # constructed file
    capsys.readouterr()
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(sourced)]) == 0
    out = capsys.readouterr().out
    assert ("superseded RF-MOT-85C13B52 (KDE Direct KDE2306XF-2050) of kde_20261107T142616.json: https://www.kdedirect.com/products/kde2306xf-2050 "
            "read again in kde_20261108T101500_reparse.json, written 2026-11-08T10:15:00+00:00, after kde_20261107T142616.json, written "
            "2026-11-07T14:26:16+00:00") in out
    assert ("no document left for RF-MOT-85C13B52: every read of it was superseded by reads that name other parts "
            "(kde_20261108T101500_reparse.json); retired from the output") in out and "superseded 1 older reads, retired 1" in out
    cat = Catalogue.load_dir(sourced)
    assert "RF-MOT-85C13B52" not in cat.components and renamed["id"] in cat.components and len(cat.components) == 6


# --------------------------------------------------------------------------- CAT-041: a read filed without its capture
def _kde_reparse(slug: str, mpn: str, drop: tuple[str, ...] = ()) -> CandidateRecord:
    """The KDE adapter's parse of a saved KDE product page (the capture the run read, fetched 2026-11-07) with the register row on
    its source, as the reparse job files it, under `mpn`; `drop` takes fields out of the parse (constructed: a parse that lost
    them)."""
    path = KDE_PAGES / f"product_{slug}_excerpt.html"
    body = path.read_bytes()
    url = f"https://www.kdedirect.com/products/{slug}"
    cap = RawCapture(url=url, fetched_at=date(2026, 11, 7), content_type="text/html; charset=utf-8", sha256=hashlib.sha256(body).hexdigest(),
                     path=str(path))
    rec = KDE.parse_specs(cap, body, "motor", mpn, None)
    apply_rule(rec, check_access(url))
    for name in drop:
        del rec.fields[name]
    return rec


def _kde2306_reparse(mpn: str = "KDE2306XF-2050", drop: tuple[str, ...] = ()) -> CandidateRecord:
    """`_kde_reparse` of the KDE2306XF-2050 page; another `mpn` files it as a naming fix would (constructed)."""
    return _kde_reparse("kde2306xf-2050", mpn, drop)


def _without_capture(data: dict, mpn: str) -> dict:
    """A candidates file's dict with the record of `mpn` stripped of its capture, as the database's earlier upload route stored
    every record and as a hand-made file holds one (constructed); every other record and value as it was."""
    return {**data, "components": [{k: v for k, v in r.items() if k != "capture"} if r["mpn"] == mpn else r for r in data["components"]]}


def test_a_read_filed_without_its_capture_is_superseded_by_the_saved_page_read_again(tmp_path, capsys):
    """The run's KDE2306XF-2050 record (`calc_match/kde.json`, the misread KV of 2.05) without its capture cites its page only as
    its `datasheet_url`: in the run's own file (dated by its name), and alone in a hand-made file that states no date
    (constructed name). The saved page parsed again, in a file that states when it was written, is a read of that page with its
    capture: it supersedes the record filed without one in both, so 2.05 neither merges with 2050 nor sets a conflict."""
    run = json.loads((CALC_MATCH / "kde.json").read_text())
    by_hand = {"sources": run["sources"], "components": [r for r in _without_capture(run, "KDE2306XF-2050")["components"]
                                                         if r["mpn"] == "KDE2306XF-2050"]}
    for label, name, data in (("dated", RUN, _without_capture(run, "KDE2306XF-2050")), ("undated", "kde2306xf_2050_by_hand.json", by_hand)):
        cand = tmp_path / label
        cand.mkdir()
        (cand / name).write_text(json.dumps(data))
        write_candidates([_kde2306_reparse()], cand / REPARSE, written_at=REPARSED)
        recs, origins, _notes = _load_candidates(cand, Catalogue())
        assert sum(1 for r in recs if r["mpn"] == "KDE2306XF-2050" and not r.get("capture")) == 1
        capsys.readouterr()
        assert ingest_main(["promote", "--candidates", str(cand), "--out", str(tmp_path / f"{label}_sourced")]) == 0
        out = capsys.readouterr().out
        assert (f"superseded {KDE2306} (KDE Direct KDE2306XF-2050) of {name}: {KDE2306_PAGE} read from its capture of 2026-11-07 in "
                f"{REPARSE}; this read cites the page without a capture, and a read of the saved page stands before it") in out
        assert out.count("superseded RF-") == 1 and "conflicts flagged 0," in out and "superseded 1 older reads, retired 0, withdrawn 0" in out
        kde = Catalogue.load_dir(tmp_path / f"{label}_sourced").get(KDE2306)
        assert kde.kv == 2050 and kde.source_conflict is False and not kde.notes.startswith("merged from")
        pub = {s.id: s.publisher_class for f in cand.glob("*.json") for s in read_candidates(f)[0]}
        plan = plan_promotion(recs, pub, origins=origins)
        (part,) = [o for o in plan.outcomes if o.label == KDE2306]
        assert len(plan.superseded) == 1 and part.record["kv"] == 2050 and not part.record.get("source_conflict")


def test_a_read_filed_without_its_capture_leaves_the_output_when_its_page_now_names_another_part(tmp_path, capsys):
    """The run's file with the KDE2306XF-2050 record stripped of its capture promotes as read. The saved page parsed again into a
    later file names another part (constructed: filed under 'KDE2306XF', as a naming fix would file it): the newest read of the
    page no longer names RF-MOT-85C13B52, whose only read was filed without its capture, so it is retired as a captured read would
    be, and the part the newer read names promotes."""
    cand = tmp_path / "cand"
    cand.mkdir()
    (cand / RUN).write_text(json.dumps(_without_capture(json.loads((CALC_MATCH / "kde.json").read_text()), "KDE2306XF-2050")))
    sourced = tmp_path / "sourced"
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(sourced)]) == 0
    assert Catalogue.load_dir(sourced).get(KDE2306).kv == 2.05
    renamed = _kde2306_reparse(mpn="KDE2306XF")
    write_candidates([renamed], cand / REPARSE, written_at=REPARSED)
    capsys.readouterr()
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(sourced)]) == 0
    out = capsys.readouterr().out
    assert (f"no document left for {KDE2306}: every read of it was superseded by reads that name other parts ({REPARSE}); retired from "
            "the output") in out and "superseded 1 older reads, retired 1, withdrawn 0" in out
    cat = Catalogue.load_dir(sourced)
    assert KDE2306 not in cat.components and cat.get(renamed.component_id()).kv == 2050 and len(cat.components) == 6


# --------------------------------------------------------------------------- CAT-041: a part whose newest read is held
def test_a_part_whose_newest_read_is_held_is_withdrawn_from_the_output(tmp_path, capsys):
    """The run's records promote, KDE2306XF-2050 with the misread KV of 2.05. The saved page is then parsed again into a later
    file by a parse that lost the weight (constructed: the adapter's parse without `mass_g`): it supersedes the run's read and
    leaves the part held. The component the first run wrote holds the superseded read's values, so the promote takes it out of
    the output and says why; a later parse that reads the weight again (constructed name and time) brings the part back with
    the page's values."""
    cand = _copy(tmp_path / "cand", (CALC_MATCH / "kde.json", RUN))
    sourced = tmp_path / "sourced"
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(sourced)]) == 0
    assert Catalogue.load_dir(sourced).get(KDE2306).kv == 2.05
    write_candidates([_kde2306_reparse(drop=("mass_g",))], cand / REPARSE, written_at=REPARSED)
    capsys.readouterr()
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(sourced)]) == 0
    out = capsys.readouterr().out
    assert f"superseded {KDE2306} (KDE Direct KDE2306XF-2050) of {RUN}: " in out and f"held {KDE2306}: missing required field 'mass_g'" in out
    # the run's read and the re-parse read one capture: they differ in the misread KV, the weight the re-parse lost and the smallest
    # propeller the run read from the 6S bound of 'Up to 8" (5" Maximum on 6S)', which states no smallest size; the component the
    # first run wrote holds all three as the run's read stated them
    assert (f"withdrawn {KDE2306} from the output: its standing reads are held (missing required field 'mass_g'), and the component "
            f"an earlier run wrote holds kv, mass_g, prop_min_in as a superseded read stated them ({RUN}), which no read that stands "
            "states") in out
    assert "promoted 5, held 1," in out and "superseded 1 older reads, retired 0, withdrawn 1" in out
    cat = Catalogue.load_dir(sourced)
    assert KDE2306 not in cat.components and len(cat.components) == 5 and not any(c.kv == 2.05 for c in cat.components.values())
    whole = _kde2306_reparse()
    write_candidates([whole], cand / "kde_20261109T080000_reparse.json", written_at=datetime(2026, 11, 9, 8, tzinfo=UTC))
    capsys.readouterr()
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(sourced)]) == 0
    assert "superseded 2 older reads, retired 0, withdrawn 0" in capsys.readouterr().out
    back = Catalogue.load_dir(sourced).get(KDE2306)
    assert back.kv == 2050 and back.mass_g == whole.fields["mass_g"] and back.provenance["mass_g"].retrieved_at.isoformat() == "2026-11-07"


def test_a_held_part_no_read_of_which_was_superseded_keeps_the_component_an_earlier_run_wrote(tmp_path, capsys):
    """The KDE6213XF-108's page and performance sheet (both of 2026-10-10) promote together. A later run over a directory that
    holds the sheet alone holds the part, since the sheet states no KV; no read of it was superseded, so nothing says the page's
    values are stale, and the component the first run wrote stays in the output as it was."""
    sourced = tmp_path / "sourced"
    both = _copy(tmp_path / "both", PROMOTE / "kde_6213xf_108_page.json", PROMOTE / "kde_6213xf_108_KDE6213-108kV.json")
    assert ingest_main(["promote", "--candidates", str(both), "--out", str(sourced)]) == 0
    before = Catalogue.load_dir(sourced).get(KDE6213).model_dump()
    sheet = _copy(tmp_path / "sheet", PROMOTE / "kde_6213xf_108_KDE6213-108kV.json")
    capsys.readouterr()
    assert ingest_main(["promote", "--candidates", str(sheet), "--out", str(sourced)]) == 0
    out = capsys.readouterr().out
    assert f"held {KDE6213}: parse error: Motor: kv: Field required" in out and "superseded 0 older reads, retired 0, withdrawn 0" in out
    assert Catalogue.load_dir(sourced).get(KDE6213).model_dump() == before


# --------------------------------------------------------------------------- CAT-041: what a superseded read leaves stale
PAGE_OLD, PAGE_NEW = PROMOTE / "kde_6213xf_108_page.json", PROMOTE / "kde_6213xf_108_page_20261107.json"
SHEET = PROMOTE / "kde_6213xf_108_KDE6213-108kV.json"
PAGE_FIELDS = ["cells_max", "cells_min", "io_a", "kv", "mass_g", "max_current_a", "max_power_w", "mount_screw", "prop_max_in",
               "prop_min_in", "rm_ohm", "shaft_mm", "stator_dia_mm", "stator_len_mm"]  # every value the KDE6213XF-108 page states
FETCHED_AGAIN = "kde_20261109T041129.json"  # the name of the KDE PDF run's file of 2026-11-09, for a constructed read of that day


def _dropped(path: Path, name: str) -> dict:
    """A candidates file's dict with the field `name` and its provenance taken out of every record (constructed: a parse that
    lost it); every other value as it was."""
    data = json.loads(path.read_text())
    return {**data, "components": [{**{k: v for k, v in r.items() if k != name}, "provenance": {k: v for k, v in r["provenance"].items() if k != name}}
                                   for r in data["components"]]}


def _renamed(path: Path, mpn: str) -> dict:
    """A candidates file's dict with every record filed under `mpn` and the id it gives (constructed: a naming fix)."""
    data = json.loads(path.read_text())
    return {**data, "components": [dict(r, mpn=mpn, id=CandidateRecord(r["category"], r["brand"], mpn, "").component_id()) for r in data["components"]]}


def _fetched_again(path: Path, on: str) -> dict:
    """A candidates file's dict with every record's capture fetched again on `on` and every read date (`retrieved_at` of each
    field and each thrust table) moved to that day (constructed: the same document fetched again unchanged, as KDE fetches its
    PDFs again); every value, source and derivation as it was."""
    data = json.loads(path.read_text())

    def redated(r: dict) -> dict:
        tables = [dict(t, provenance={**t["provenance"], "retrieved_at": on}) for t in r.get("thrust_tables") or []]
        return {**r, "capture": {**r["capture"], "fetched_at": on}, "provenance": {k: {**v, "retrieved_at": on} for k, v in r["provenance"].items()},
                **({"thrust_tables": tables} if tables else {})}

    return {**data, "components": [redated(r) for r in data["components"]]}


def test_a_read_states_its_values_with_their_provenance_as_the_component_built_from_it():
    """`statements`: the values a record states, each with its source and derivation, read through the category's model; the read
    date and the note are no part of a value. A record and the component parsed from it state the same values, a part merged
    from two documents states what both documents state, and a field the calculator join adds (its provenance noting the entry)
    is stated as the eCalc record states it. `stale_values` keeps what superseded records state and no standing record states:
    the KDE6213XF-108 page read on 2026-10-10 and again on 2026-11-07 states the same 14 values from the same source, so the
    older read leaves nothing stale, as the performance sheet fetched again unchanged leaves nothing stale."""
    page, pub_page = _records(PAGE_OLD)
    new, _ = _records(PAGE_NEW)
    sheet, pub_sheet = _records(SHEET)
    assert statements(page[0]) == statements(parse_component(strip_ingest_keys(page[0]))) and len(statements(page[0])) == 14
    assert page[0]["provenance"]["kv"]["retrieved_at"] == "2026-10-10" and new[0]["provenance"]["kv"]["retrieved_at"] == "2026-11-07"
    assert statements(page[0]) == statements(new[0])  # read on two dates, one source, one derivation: the same values
    (kde,) = plan_promotion(page + sheet, {**pub_page, **pub_sheet}).outcomes
    assert kde.promoted and statements(kde.component) == statements(page[0]) | statements(sheet[0])  # 14 page values, 16 tables
    assert len(statements(sheet[0])) == 16
    noted = {**sheet[0], "thrust_tables": [dict(t, provenance={**t["provenance"], "note": "a note"}) for t in sheet[0]["thrust_tables"]]}
    assert statements(noted) == statements(sheet[0])  # constructed: a note on each table's provenance states no other table
    makers, pub_m = _records(CALC_MATCH / "iflight.json")
    calc, pub_c = _records(CALC_MATCH / "ecalc_motors.json")
    xing, entry = next(r for r in makers if r["mpn"] == "XING 1303"), next(r for r in calc if r["mpn"] == "XING X1303-5000KV")
    joined = next(o for o in plan_promotion([xing, entry], {**pub_m, **pub_c}).outcomes if o.promoted).component
    assert joined is not None and joined.provenance["rm_ohm"].note == "calculator entry iFlight XING X1303-5000KV"
    assert sorted({s[0] for s in statements(joined) & statements(entry)}) == ["io_a", "io_at_v", "max_power_w", "rm_ohm"]
    # eCalc's KV and weight do not join: the component keeps iFlight's
    assert statements(joined) <= statements(xing) | statements(entry) and {s[0] for s in statements(entry) - statements(joined)} == {"kv", "mass_g"}
    assert not stale_values(sheet, sheet)  # the same file read twice leaves nothing stale
    assert not stale_values(page, new)  # the same values from a newer capture of the page
    again = _fetched_again(SHEET, "2026-11-09")["components"]
    assert again[0]["thrust_tables"][0]["provenance"]["retrieved_at"] == "2026-11-09" and not stale_values(sheet, again)
    # the source and the derivation still count (constructed: the newer page read citing another source, or read another way)
    other = {**new[0], "provenance": {k: {**v, "source_id": "src-another"} for k, v in new[0]["provenance"].items()}}
    typed = {**new[0], "provenance": {k: {**v, "derivation": "stated"} for k, v in new[0]["provenance"].items()}}
    assert sorted({s[0] for s in stale_values(page, [other]).statements}) == sorted({s[0] for s in stale_values(page, [typed]).statements}) == PAGE_FIELDS
    run = next(r for r in _records(CALC_MATCH / "kde.json")[0] if r["mpn"] == "KDE2306XF-2050")
    # 2.05, read again as 2050; 29 g, the run's first figure of the page's 'Motor Weight: 29 g (42 g with Wires/Bullets)', read again
    # as the motor's weight as delivered, 42 g with its wires (DECISIONS.md section 6); 5", the run's smallest propeller from the 6S
    # bound of 'Propeller Size: Up to 8" (5" Maximum on 6S)', which the page read again leaves unstated (a bound sets the largest alone)
    assert {s[0] for s in stale_values([run], [_kde2306_reparse().to_component_dict()]).statements} == {"kv", "mass_g", "prop_min_in"}
    assert {s[0] for s in stale_values([run], [_kde2306_reparse(drop=("rm_ohm",)).to_component_dict()]).statements} == \
        {"kv", "mass_g", "prop_min_in", "rm_ohm"}


def test_a_held_part_whose_superseded_read_is_read_again_unchanged_is_not_withdrawn():
    """The KDE6213XF-108's sheet filed twice (two undated files: the later one stands), or fetched again unchanged on 2026-11-09
    (constructed: the capture and every read date moved, in a file named as the KDE PDF run of that day names its file; that run
    fetched this PDF again with the same bytes), is held, since it states no KV. The read that stands states its superseded read
    again value for value, from the same source by the same derivation: nothing is stale, nothing withdrawn."""
    sheet, pub_sheet = _records(SHEET)
    twice = plan_promotion(sheet + sheet, pub_sheet, origins=[Origin("a.json", None, 0), Origin("b.json", None, 1)])
    assert [(s.index, s.by) for s in twice.superseded] == [(0, 1)] and len(twice.held) == 1 and twice.withdrawn == []
    again = plan_promotion(sheet + _fetched_again(SHEET, "2026-11-09")["components"], pub_sheet,
                           origins=[Origin(SHEET.name, None, 0), Origin(FETCHED_AGAIN, file_dating(FETCHED_AGAIN, None), 1)])
    assert [(s.index, s.by) for s in again.superseded] == [(0, 1)] and "fetched again on 2026-11-09" in again.superseded[0].reason
    assert len(again.held) == 1 and again.withdrawn == [] and again.orphaned == []


def test_a_withdrawn_part_names_only_the_values_its_superseded_read_alone_states(tmp_path):
    """A part held now while a read of it was superseded is withdrawn with the values only that read states, from its source by
    its derivation, whatever day each was read on. The KDE6213XF-108's page read from its capture of 2026-10-10 and again from
    that of 2026-11-07 by a parse that lost the weight (constructed): the newer read states 13 of the older read's 14 values
    again, so the weight alone is stale, and the component built from either read of the page with the sheet holds it. The
    KDE2306XF-2050's run read (the KV misread as 2.05, and 29 g, the first figure of 'Motor Weight: 29 g (42 g with Wires/Bullets)')
    and its saved page parsed again by a parse that lost the KV (constructed), which reads the weight as delivered, 42 g with the
    wires: the misread KV and the run's weight are stale; the component built from the run's read holds them, and the one built from
    the page read whole (KV 2050, 42 g) holds none."""
    sheet, pub_sheet = _records(SHEET)
    page, pub_page = _records(PAGE_OLD)
    new, pub_new = _records(PAGE_NEW)
    pub = {**pub_page, **pub_new, **pub_sheet}
    plan = plan_promotion(page + _dropped(PAGE_NEW, "mass_g")["components"], pub,
                          origins=[Origin(PAGE_OLD.name, None, 0), Origin(RUN, file_dating(RUN, None), 1)])
    (w,) = plan.withdrawn
    assert w.outcome.reasons == ["missing required field 'mass_g'"] and w.superseded == [0]
    assert sorted({s[0] for s in w.stale.statements}) == ["mass_g"]
    (old,) = plan_promotion(page + sheet, pub).outcomes
    (current,) = plan_promotion(new + sheet, pub).outcomes
    assert old.component is not None and current.component is not None
    assert w.stale.fields_in(old.component) == w.stale.fields_in(current.component) == ["mass_g"]
    assert w.stale.fields_in(old.component.model_dump(mode="json")) == ["mass_g"]  # the dict the database stores

    run, pub_run = _records(CALC_MATCH / "kde.json")
    misread = next(r for r in run if r["mpn"] == "KDE2306XF-2050")
    write_candidates([_kde2306_reparse(drop=("kv",))], tmp_path / REPARSE, written_at=REPARSED)
    write_candidates([_kde2306_reparse()], tmp_path / "kde_20261108T101500_whole.json", written_at=REPARSED)  # constructed name
    lost, pub_lost = _records(tmp_path / REPARSE)
    whole, _ = _records(tmp_path / "kde_20261108T101500_whole.json")
    pub = {**pub_run, **pub_lost}
    plan = plan_promotion([misread, *lost], pub, origins=[Origin(RUN, file_dating(RUN, None), 0), Origin(REPARSE, REPARSED, 1)])
    (w,) = plan.withdrawn
    assert w.outcome.reasons == ["parse error: Motor: kv: Field required"]
    assert sorted({s[0] for s in w.stale.statements}) == ["kv", "mass_g", "prop_min_in"]
    (wrong,) = plan_promotion([misread], pub).outcomes
    (right,) = plan_promotion(whole, pub).outcomes
    assert wrong.component is not None and right.component is not None and (wrong.component.kv, right.component.kv) == (2.05, 2050)
    assert (wrong.component.mass_g, right.component.mass_g) == (29, 42)
    assert w.stale.fields_in(wrong.component) == ["kv", "mass_g", "prop_min_in"] and w.stale.fields_in(right.component) == []


def test_a_served_component_is_replaced_only_on_the_evidence_of_the_reads_a_plan_read():
    """`Evidence.replaces`: whether the component a plan writes for a part replaces one served for that id from elsewhere. The
    KDE6213XF-108's page read on 2026-10-10 superseded by its read of 2026-11-07 (the database holds both, not the sheet): a
    component served from the older page alone states nothing those reads do not state and is replaced; one served from either
    read of the page with the sheet states 16 thrust tables no read states, carries no stale value, and is kept. With the newer
    read made by a parse that lost the winding resistance (constructed) the older read's `rm_ohm` is stale, and a component
    served from the older page and the sheet, which carries it, is replaced although it states the tables."""
    page, pub_page = _records(PAGE_OLD)
    new, pub_new = _records(PAGE_NEW)
    sheet, pub_sheet = _records(SHEET)
    pub = {**pub_page, **pub_new, **pub_sheet}
    plan = plan_promotion(page + new, pub, origins=[Origin(PAGE_OLD.name, None, 0), Origin(RUN, file_dating(RUN, None), 1)])
    (part,) = plan.outcomes
    assert part.promoted and part.component is not None and part.component.thrust_tables == []
    ev = evidence(part, page + new, [page[0]])
    assert ev.standing == (new[0],) and ev.superseded == (page[0],) and not ev.stale
    served = {label: plan_promotion(recs, pub).outcomes[0].component for label, recs in
              (("older page", page), ("older page and sheet", page + sheet), ("newer page and sheet", new + sheet))}
    assert {label: ev.replaces(c) for label, c in served.items() if c is not None} == {
        "older page": True, "older page and sheet": False, "newer page and sheet": False}
    lost = _dropped(PAGE_NEW, "rm_ohm")["components"]
    plan = plan_promotion(page + lost, pub, origins=[Origin(PAGE_OLD.name, None, 0), Origin(RUN, file_dating(RUN, None), 1)])
    (part,) = plan.outcomes
    assert part.promoted and part.component is not None and part.component.rm_ohm is None
    ev = evidence(part, page + lost, [page[0]])
    assert sorted({s[0] for s in ev.stale.statements}) == ["rm_ohm"] and ev.replaces(served["older page and sheet"])


def test_the_same_read_filed_twice_withdraws_nothing_from_the_output(tmp_path, capsys):
    """The KDE6213XF-108's page and sheet promote together. A later run over the sheet alone, filed twice under two names (the
    later name stands), holds the part: the read that stands states the superseded read again, so nothing is stale and the
    component the first run wrote stays as it was, as with the sheet filed once."""
    sourced = tmp_path / "sourced"
    assert ingest_main(["promote", "--candidates", str(_copy(tmp_path / "both", PAGE_OLD, SHEET)), "--out", str(sourced)]) == 0
    before = Catalogue.load_dir(sourced).get(KDE6213).model_dump()
    twice = _copy(tmp_path / "twice", SHEET, (SHEET, "kde_6213xf_108_KDE6213-108kV_again.json"))  # constructed name
    capsys.readouterr()
    assert ingest_main(["promote", "--candidates", str(twice), "--out", str(sourced)]) == 0
    out = capsys.readouterr().out
    assert f"superseded {KDE6213} (KDE Direct KDE6213XF-108) of {SHEET.name}: " in out
    assert f"held {KDE6213}: parse error: Motor: kv: Field required" in out and "superseded 1 older reads, retired 0, withdrawn 0" in out
    assert f"{KDE6213} in the output" not in out and Catalogue.load_dir(sourced).get(KDE6213).model_dump() == before


def test_a_component_leaves_the_output_only_when_it_holds_a_stale_value(tmp_path, capsys):
    """A run reads the KDE6213XF-108's page from its capture of 2026-10-10 and again from that of 2026-11-07, by a parse that lost
    the weight (the part is held, and the weight alone is stale) or one that files the page under another MPN (no document of the
    part is left, so every value of the older read is stale; both constructed). A component an earlier run wrote from the sheet
    and either read of the page holds those values from the same source by the same derivation, whatever day the page was read
    on, and leaves the output. The KDE2306XF-2050's run read and its page parsed again by a parse that lost the KV (constructed):
    the misread KV of 2.05 and the run's 29 g (the page read again gives the motor's weight as delivered, 42 g with its wires) are
    stale; a component an earlier run wrote from the run's file holds them and leaves, and one written from the page read whole (KV
    2050, 42 g) holds none and stays as it was."""
    for edit, data in (("lost", _dropped(PAGE_NEW, "mass_g")), ("renamed", _renamed(PAGE_NEW, "KDE6213XF"))):
        reads = _copy(tmp_path / f"{edit}_reads", PAGE_OLD)
        (reads / RUN).write_text(json.dumps(data))
        for label, page_file in (("newer", (PAGE_NEW, RUN)), ("older", PAGE_OLD)):
            sourced = tmp_path / f"{edit}_{label}_sourced"
            assert ingest_main(["promote", "--candidates", str(_copy(tmp_path / f"{edit}_{label}", page_file, SHEET)), "--out", str(sourced)]) == 0
            assert KDE6213 in Catalogue.load_dir(sourced).components
            capsys.readouterr()
            assert ingest_main(["promote", "--candidates", str(reads), "--out", str(sourced)]) == 0
            out = capsys.readouterr().out
            if edit == "lost":
                assert (f"withdrawn {KDE6213} from the output: its standing reads are held (missing required field 'mass_g'), and the "
                        f"component an earlier run wrote holds mass_g as a superseded read stated it ({PAGE_OLD.name}), which no read that "
                        "stands states") in out
            else:
                assert (f"no document left for {KDE6213}: every read of it was superseded by reads that name other parts ({RUN}); retired "
                        "from the output") in out
            assert KDE6213 not in Catalogue.load_dir(sourced).components

    reads = _copy(tmp_path / "kv_reads", (CALC_MATCH / "kde.json", RUN))
    write_candidates([_kde2306_reparse(drop=("kv",))], reads / REPARSE, written_at=REPARSED)
    for label in ("run", "whole"):
        earlier = tmp_path / f"kv_{label}"
        if label == "run":
            _copy(earlier, (CALC_MATCH / "kde.json", RUN))
        else:
            earlier.mkdir()
            write_candidates([_kde2306_reparse()], earlier / REPARSE, written_at=REPARSED)
        sourced = tmp_path / f"kv_{label}_sourced"
        assert ingest_main(["promote", "--candidates", str(earlier), "--out", str(sourced)]) == 0
        before = Catalogue.load_dir(sourced).get(KDE2306)
        assert before.kv == (2.05 if label == "run" else 2050)
        capsys.readouterr()
        assert ingest_main(["promote", "--candidates", str(reads), "--out", str(sourced)]) == 0
        out = capsys.readouterr().out
        assert f"held {KDE2306}: parse error: Motor: kv: Field required" in out
        after = Catalogue.load_dir(sourced).components.get(KDE2306)
        if label == "run":
            assert (f"withdrawn {KDE2306} from the output: its standing reads are held (parse error: Motor: kv: Field required), and the "
                    f"component an earlier run wrote holds kv, mass_g, prop_min_in as a superseded read stated them ({RUN}), which no read "
                    "that stands states") in out
            assert after is None and "withdrawn 1 ->" in out
        else:
            assert (f"kept {KDE2306} in the output as an earlier run wrote it: its standing reads are held (parse error: Motor: kv: Field "
                    f"required), and it holds none of the values only a superseded read stated ({RUN})") in out
            assert after is not None and after.model_dump() == before.model_dump() and "withdrawn 0 ->" in out


# --------------------------------------------------------------------------- CAT-041 on the candidates files of 2026-11-09
def test_the_kde_pdf_run_meets_the_older_reads_of_its_documents(tmp_path, capsys):
    """The KDE PDF run of 2026-11-09 (`kde_pdf_run/kde_20261109T041129.json`, an excerpt) states no `written_at`, as every
    candidates file the jobs wrote before CAT-041; its name dates it. It read the KDE6213XF-108's performance PDF under the URL its
    page now links, with a version query: the same bytes as the hand-made read of 2026-10-10, which cites the bare URL. Two capture
    URLs are two documents, so neither read supersedes the other: both merge with the page read that stands and the part keeps 16
    thrust tables, the newest read's, not 32. The run filed KDE's 23XX mount schematic once for each of two parts, under two
    version tokens of one PDF: two documents, each its own part's, and nothing is superseded or retired. Only the page read of
    2026-10-10 is superseded, by the run's capture of 2026-11-07."""
    run = Path(__file__).parent / "fixtures" / "ingest" / "kde_pdf_run" / "kde_20261109T041129.json"
    assert file_dating(run.name, read_candidates_file(run).written_at) == datetime(2026, 11, 9, 4, 11, 29, tzinfo=UTC)
    cand = _copy(tmp_path / "cand", PAGE_OLD, SHEET, (PAGE_NEW, RUN), run)
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(tmp_path / "sourced")]) == 0
    out = capsys.readouterr().out
    assert out.count("superseded RF-") == 1 and f"superseded {KDE6213} (KDE Direct KDE6213XF-108) of {PAGE_OLD.name}: " in out
    assert "superseded 1 older reads, retired 0, withdrawn 0" in out
    kde = Catalogue.load_dir(tmp_path / "sourced").get(KDE6213)
    assert kde.kv == 108 and kde.provenance["kv"].retrieved_at.isoformat() == "2026-11-07" and kde.notes.startswith("merged from 3 documents: ")
    assert len(kde.thrust_tables) == 16 and {(t.provenance.source_id, t.provenance.retrieved_at.isoformat()) for t in kde.thrust_tables} == {
        ("src-baa796bc07", "2026-11-09")}  # the read of …/KDE6213-108kV.pdf?v=1751908581
    sources = Catalogue()
    recs, origins, _notes = _load_candidates(cand, sources)  # as the file promote reads them, in name order
    sheets = [r for r in recs if r["mpn"] == "KDE6213XF-108" and r.get("thrust_tables")]
    assert len({r["capture"]["sha256"] for r in sheets}) == 1 and len({document_key(r) for r in sheets}) == 2
    plates = [r for r in recs if r["mpn"] in ("KDE2306XF-2050", "KDE2304XF-2350")]
    assert len({r["capture"]["sha256"] for r in plates}) == 1 and len({document_key(r) for r in plates}) == 2
    plan = plan_promotion(recs, sources.publisher_of, origins=origins)
    assert [recs[s.index]["capture"]["fetched_at"] for s in plan.superseded] == ["2026-10-10"] and plan.orphaned == [] and plan.withdrawn == []
    assert {o.label: o.reasons for o in plan.held} == {"RF-MOT-85C13B52": ["parse error: Motor: kv: Field required"],
                                                       "RF-MOT-86A33155": ["parse error: Motor: kv: Field required"]}  # the plates state no value


# --------------------------------------------------------------------------- the promote report reads the same on every run
def test_conflicting_fields_are_named_in_field_order_whatever_the_hash_seed(tmp_path):
    """The run's KDE500XF-1350-G3 record (`calc_match/kde.json`: KV and peak power read as 1.35 and 2.485, the weight as 300 g)
    beside the saved page parsed again (1350 and 2485, and 325 g, the motor as delivered from 'Motor Weight: 300 g (325 g with Wire
    Leads)', DECISIONS.md section 6): the three fields disagree, the weight too, since neither record is a calculator's. The
    conflict check took the field names from a set, so the order of the findings, and of the details in the promote report's
    calculator lines and the nightly report, followed the interpreter's hash seed (seeds 0 and 4 gave the two orders); it names
    them in field order in every process."""
    old = next(r for r in _records(CALC_MATCH / "kde.json")[0] if r["mpn"] == "KDE500XF-1350-G3")
    pair = tmp_path / "pair.json"
    pair.write_text(json.dumps([old, _kde_reparse("kde500xf-1350-g3", "KDE500XF-1350-G3").to_component_dict()]))
    code = ("import json, sys; from rotorforge_engine.catalog.validate import cross_source_conflicts; "
            "print(json.dumps([f.detail for f in cross_source_conflicts(json.load(open(sys.argv[1])))]))")
    root = Path(__file__).parents[1]
    seen = {seed: json.loads(subprocess.run([sys.executable, "-c", code, str(pair)], cwd=root, env={**os.environ, "PYTHONHASHSEED": seed},
                                            capture_output=True, text=True, check=True).stdout) for seed in ("0", "4")}
    assert seen["0"] == seen["4"] == ["kv: 1.35 vs 1350.0 across 2 sources", "mass_g: 300.0 vs 325.0 across 2 sources",
                                      "max_power_w: 2.485 vs 2485.0 across 2 sources"]


# --------------------------------------------------------------------------- DAT-028: one plan whatever the arrival order
def test_the_newer_capture_of_one_document_stands_whatever_order_the_reads_arrive_in():
    """The KDE6213XF-108 page read on 2026-10-10 (`kde_6213xf_108_page.json`) and on 2026-11-07 (`kde_20261107T142616.json`): the
    newer capture stands, uploaded first or last; it differs in the name the page gave (the bare part number, then the product
    title)."""
    page_old, pub_old = _records(PROMOTE / "kde_6213xf_108_page.json")
    page_new, pub_new = _records(PROMOTE / "kde_6213xf_108_page_20261107.json")
    sheet, pub_sheet = _records(PROMOTE / "kde_6213xf_108_KDE6213-108kV.json")
    pub = {**pub_old, **pub_new, **pub_sheet}
    first = plan_promotion(page_new + page_old + sheet, pub)  # the newer read first
    last = plan_promotion(page_old + sheet + page_new, pub)  # the newer read last
    for plan, old_at, new_at in ((first, 1, 0), (last, 0, 2)):
        assert [(s.index, s.by) for s in plan.superseded] == [(old_at, new_at)] and plan.merged_from == 2
        (kde,) = plan.outcomes
        assert kde.promoted and kde.component.name == "KDE6213XF-108 Brushless Motor for Heavy-Lift Electric Multi-Rotor (UAS) Series"
        assert kde.component.provenance["kv"].retrieved_at.isoformat() == "2026-11-07" and len(kde.component.thrust_tables) == 16
    assert first.outcomes[0].component.model_dump() == last.outcomes[0].component.model_dump()


def test_the_merged_records_do_not_depend_on_the_order_the_records_arrive_in():
    recs, pub = _every_fixture()
    want = _verdicts(plan_promotion(recs, pub))
    for seed in (1, 2, 3):
        shuffled = list(recs)
        random.Random(seed).shuffle(shuffled)
        assert _verdicts(plan_promotion(shuffled, pub)) == want
    assert _verdicts(plan_promotion(list(reversed(recs)), pub)) == want


def test_the_merged_records_do_not_depend_on_the_keys_the_database_adds_to_a_row():
    """The database keeps each row with the candidates file it was uploaded from (`candidates_file`, which `CandidateRepo.add_many`
    adds when the upload names its file) and a row of an upload that named none without it. Over every saved record, the plan gives
    each part the same verdict, notes included, whichever records carry that key: none, the calculator records alone (eCalc's file
    uploaded by name beside the KDE run's uploaded without one: the eCalc entries joined to KDE2306XF-2050, KDE2315XF-885 and
    KDE7215XF-135 join no field, and the key is no field to join), or every record."""
    recs, pub = _every_fixture()
    plain = plan_promotion(recs, pub)
    want = _verdicts(plain)
    joins = [(j.calculator, j.manufacturer_id, j.fields, j.held_back) for j in plain.calculator.joined]
    assert sorted((c, f) for c, _, f, _ in joins if c.startswith("KDE Direct")) == [
        ("KDE Direct KDE2306XF-2050", []), ("KDE Direct KDE2315XF-885", []), ("KDE Direct KDE7215XF-135", [])]
    stamp = {"candidates_file": {"name": "ecalc_motors.json", "written_at": None}}  # constructed: the key as `add_many` writes it
    for variant in ([{**r, **stamp} if is_calculator_record(r) else r for r in recs], [{**r, **stamp} for r in recs]):
        plan = plan_promotion(variant, pub)
        assert _verdicts(plan) == want
        assert [(j.calculator, j.manufacturer_id, j.fields, j.held_back) for j in plan.calculator.joined] == joins
    # the join itself never takes the key as a field, whoever calls it
    kde = next(r for r in recs if r.get("mpn") == "KDE2306XF-2050" and not is_calculator_record(r))
    entry = next(r for r in recs if r.get("mpn") == "KDE2306XF-2050" and is_calculator_record(r))
    assert merge_calculator(kde, {**entry, **stamp}) == merge_calculator(kde, entry)


def test_the_scope_of_new_records_gives_their_parts_the_verdict_of_a_plan_over_every_record():
    """`plan_scope` (what the database plans when records arrive): the arrival's part, the other reads of its document, every motor
    of its brand (a calculator record is matched, and its reason for no match given, among them) and nothing else; a plan over the
    scope gives each part in it the verdict, reasons included, that a plan over every record gives."""
    recs, pub = _every_fixture()
    full = _verdicts(plan_promotion(recs, pub))

    def idx(mpn: str) -> int:
        return next(i for i, r in enumerate(recs) if r.get("mpn") == mpn)

    kde_brand = {i for i, r in enumerate(recs) if r.get("category") == "motor" and str(r.get("brand")).replace(" ", "").lower() in ("kdedirect", "kde")}
    scope = plan_scope(recs, [idx("KDE2306XF-2050")])  # an eCalc entry and KDE's own record share the part number
    assert set(scope) == kde_brand and len(scope) == 15  # 6 KDE records, 6 eCalc KDE entries, the KDE6213XF-108's three documents
    assert plan_scope(recs, [next(i for i, r in enumerate(recs) if r.get("store") == "Rotor Village")]) == [
        next(i for i, r in enumerate(recs) if r.get("store") == "Rotor Village")]  # a record that names no part touches nothing
    assert plan_scope(recs, [idx("HV50751C4 UK")]) == [idx("HV50751C4 UK")]  # a battery: its own part only
    for arrivals in ([idx("KDE2306XF-2050")], [idx("XING X1303-5000KV")], [idx("U8II Pro KV100")], [idx("BL2210-25"), idx("HV50751C4 UK")]):
        scope = plan_scope(recs, arrivals)
        part = _verdicts(plan_promotion([recs[i] for i in scope], pub))
        assert part and all(full[label] == verdict for label, verdict in part.items())
    # a read that files another part from a page already read reaches the old reads through the page, and through their part
    # the part's other document (constructed: the run's KDE6213XF-108 page record filed under another MPN)
    page = next(i for i, r in enumerate(recs) if r.get("mpn") == "KDE6213XF-108" and (r.get("capture") or {}).get("fetched_at") == "2026-11-07")
    renamed = dict(recs[page], mpn="KDE6213XF", id=CandidateRecord("motor", "KDE Direct", "KDE6213XF", "").component_id())
    scope = plan_scope([*recs, renamed], [len(recs)])
    assert {i for i, r in enumerate(recs) if r.get("id") == KDE6213} <= set(scope)  # both reads of the page and the PDF
    # a read of a page filed without its capture is reached the same way, through the page its URL names, though it names another
    # part and is no motor of the brand's (constructed: the KDE6213XF-108 page record without its capture, filed as a battery)
    bare = {k: v for k, v in recs[page].items() if k != "capture"} | {
        "category": "battery", "mpn": "KDE6213XF-108 bare", "id": CandidateRecord("battery", "KDE Direct", "KDE6213XF-108 bare", "").component_id()}
    every = [*recs, bare, renamed]
    scope = plan_scope(every, [len(every) - 1])
    assert len(recs) in scope and plan_scope(every, [len(recs)]) != [len(recs)]
    part = _verdicts(plan_promotion([every[i] for i in scope], pub))
    assert part == {label: verdict for label, verdict in _verdicts(plan_promotion(every, pub)).items() if label in part}
