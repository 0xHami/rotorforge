"""SCR-017 / CAT-013 / CAT-035: the eCalc reader on the calculator-page and login-page interfaces. The loops run here on fake
pages holding a saved database and a saved login flow; the real page is the headless UC session on the KRC machine behind the
owner's membership (live, gated), never in a test. The targeted-list tests (CAT-035) run on eCalc's own strings as saved from
the logged-in page on 2026-11-07 (`fixtures/ecalc.ch/options_2026-11-07_excerpt.json`) against the manufacturer motors of the
engine suite's excerpts of real candidates (`tests/fixtures/ingest/calc_match/`)."""
from __future__ import annotations

import importlib
import json
import re
from pathlib import Path

import pytest

from rotorforge_engine.catalog.ingest.base import CandidateRecord, make_source, read_candidates
from rotorforge_engine.catalog.ingest.calc_match import manufacturer_motors, targets_for_calculator
from rotorforge_engine.catalog.ingest.merge import merge_candidates
from rotorforge_engine.schema.components import Motor
from rotorforge_engine.schema.provenance import PublisherClass
from rotorforge_scrape.browser import Blocked
from rotorforge_scrape.gated import GatedSourceError, ecalc

# raw inM* strings as the page shows them (limit is one field with a unit dropdown; Rm in ohm; case length and poles unmapped)
DB = {
    "KDEDirect": {"KDE6213XF-108 (108)": {"kv": "108", "io_a": "0.9", "io_at_v": "22", "rm_ohm": "0.048", "mass_g": "338", "limit": "40", "limit_type": "A",
                                          "case_length_mm": "35", "poles": "28"},
                  "KDE4215XF-465 (465) ²": {"kv": "465", "io_a": "1.1", "rm_ohm": "45", "mass_g": "155", "limit": "0", "limit_type": "W"}},
    "T-Motor": {"U8II KV100 (100)": {"kv": "100", "io_a": "1,0", "rm_ohm": "0.137", "mass_g": "287", "limit": "1950", "limit_type": "W"}},
    "EMAX": {"BL2210-25 (1560)": {"kv": "1560", "io_a": "1.8", "io_at_v": "10", "limit": "227", "limit_type": "W", "rm_ohm": "0.08", "mass_g": "45"},
             "BL2210-30 (1300)": {"kv": "1300", "mass_g": "45"}, "BL2215-20 (1200)": {"kv": "1200", "mass_g": "60"}},
}
CELLS = {
    "LiPo 150mAh - 80/120C": {"cell_capacity_mah": "150", "ir_ohm": "0.0867", "v_cell": "3.7", "c_cont": "80", "c_max": "120", "mass_g": "5"},
    "Samsung INR18650-20S - 15C/20C": {"cell_capacity_mah": "2000", "ir_ohm": "0.012", "v_cell": "3.6", "c_cont": "15", "c_max": "20", "mass_g": "46"},
    "Molicel INR21700-P42A - 7C/10C": {"cell_capacity_mah": "4200", "ir_ohm": "0.016", "v_cell": "3.6", "c_cont": "7", "c_max": "10", "mass_g": "70"},
    "A123 2300 - 30/50C": {"cell_capacity_mah": "2300", "ir_ohm": "0.008", "v_cell": "3.3", "c_cont": "30", "c_max": "50", "mass_g": "76"},
}


def test_motor_fields_convert_limit_unit_and_skip_blanks():
    f = ecalc.motor_fields(DB["KDEDirect"]["KDE6213XF-108 (108)"])
    assert f == {"kv": 108.0, "io_a": 0.9, "io_at_v": 22.0, "rm_ohm": 0.048, "mass_g": 338.0, "max_current_a": 40.0}
    g = ecalc.motor_fields(DB["KDEDirect"]["KDE4215XF-465 (465) ²"])
    assert g["rm_ohm"] == 0.045 and "max_current_a" not in g and "max_power_w" not in g  # a zero limit is absent, never zero
    assert ecalc.motor_fields(DB["T-Motor"]["U8II KV100 (100)"]) == {"kv": 100.0, "io_a": 1.0, "rm_ohm": 0.137, "mass_g": 287.0, "max_power_w": 1950.0}
    assert ecalc.motor_fields({"kv": "abc", "io_a": ""}) == {} and ecalc.motor_fields({"max_current_a": "30"}) == {"max_current_a": 30.0}
    assert ecalc.split_motor_label("Air 2213-920 (Air Gear 350) (920)") == ("Air 2213-920 (Air Gear 350)", 920.0, False)
    assert ecalc.split_motor_label("KDE4215XF-465 (465) ²") == ("KDE4215XF-465", 465.0, True) and ecalc.split_motor_label("custom") == ("custom", None, False)
    assert ecalc.catalogue_brand("KDEDirect") == "KDE Direct" and ecalc.catalogue_brand("HobbyWing") == "Hobbywing" and ecalc.catalogue_brand("iFlight") == "iFlight"


def test_selectors_are_the_verified_page_names():
    assert set(ecalc.FIELD_KEYS) <= set(ecalc.ECALC_SELECTORS) and set(ecalc.BATTERY_FIELD_KEYS) <= set(ecalc.ECALC_BATTERY_SELECTORS)
    assert ecalc.ECALC_SELECTORS["manufacturer_select"] == "select[name='inMManufacturer']" and ecalc.ECALC_SELECTORS["rm_ohm"] == "input[name='inMRi']"
    assert ecalc.ECALC_SELECTORS["limit_type"] == "select[name='inMLimitType']" and ecalc.ECALC_BATTERY_SELECTORS["type_select"] == "select[name='inBCell']"
    assert ecalc.ECALC_LOGIN_SELECTORS["form"] == "form[name='siteloklogin']" and "sitelokaction=logout" in ecalc.ECALC_LOGIN_SELECTORS["logged_in"]
    assert ecalc.ECALC_LOGIN_URL.endswith("login.php?" + ecalc.ECALC_URL)


def test_reader_is_targeted_paced_and_records_private_use(tmp_path):
    page = ecalc.FakeCalculatorPage(DB)
    with pytest.raises(ValueError, match="extensive use"):
        ecalc.read_motor_records(page)  # a sweep of the whole database is refused
    slept: list[float] = []
    recs = ecalc.read_motor_records(page, delay_s=2.0, manufacturers=["kde direct"], sleep=slept.append, screenshot_dir=tmp_path / "shots")
    assert [r.mpn for r in recs] == ["KDE6213XF-108", "KDE4215XF-465"] and all(r.brand == "KDE Direct" and r.category == "motor" for r in recs)
    assert recs[0].fields["kv"] == 108.0 and recs[0].fields["rm_ohm"] == 0.048 and recs[0].derivation.value == "read_calculator"
    assert recs[0].unmapped == {"case_length_mm": "35", "poles": "28"} and any("eCalc label: KDEDirect / KDE6213XF-108 (108)" in n for n in recs[0].notes)
    assert any("discontinued" in n for n in recs[1].notes) and not any("discontinued" in n for n in recs[0].notes)
    assert recs[0].source.licence.value == "private_use" and recs[0].source.publisher_class.value == "professional_database" and recs[0].source.url == ecalc.ECALC_URL
    assert slept == [2.0, 2.0, 2.0] and len(list((tmp_path / "shots").glob("*.png"))) == 2 and any("screenshot" in n for n in recs[0].notes)
    assert page.selections[0] == (ecalc.ECALC_SELECTORS["manufacturer_select"], "KDEDirect") and not any(label == "T-Motor" for _s, label in page.selections)
    one = ecalc.read_motor_records(ecalc.FakeCalculatorPage(DB), motors=["U8II KV100"], sleep=lambda s: None)
    assert [r.name for r in one] == ["T-Motor U8II KV100"] and one[0].fields["rm_ohm"] == 0.137 and one[0].fields["max_power_w"] == 1950.0
    assert len(ecalc.read_motor_records(ecalc.FakeCalculatorPage(DB), limit=1, sleep=lambda s: None)) == 1
    # a shared limit with a per-manufacturer cap reaches every manufacturer instead of filling up on the first
    capped = ecalc.read_motor_records(ecalc.FakeCalculatorPage(DB), manufacturers=["KDEDirect", "T-Motor", "EMAX"], limit=4, per_manufacturer=2, sleep=lambda s: None)
    assert [(r.brand, r.mpn) for r in capped] == [("KDE Direct", "KDE6213XF-108"), ("KDE Direct", "KDE4215XF-465"), ("T-Motor", "U8II KV100"), ("EMAX", "BL2210-25")]


def test_battery_reader_reads_cell_types_per_cell(tmp_path):
    assert ecalc.split_battery_label("Samsung INR18650-20S - 15C/20C") == ("Samsung", "INR18650-20S", "liion")
    assert ecalc.split_battery_label("EVE Energy INR21700-40PL - 17C/30C") == ("EVE Energy", "INR21700-40PL", "liion")
    assert ecalc.split_battery_label("Sony US18650VTC6 - 5C/10C")[2] == "liion" and ecalc.split_battery_label("Sanyo NCR20700B - 4C/6C")[2] == "liion"
    assert ecalc.split_battery_label("LiPo 1300mAh - 80/120C") == (None, "LiPo 1300mAh - 80/120C", "lipo")
    assert ecalc.split_battery_label("HV-LiPo 450mAh - 45/60C")[2] == "lihv" and ecalc.split_battery_label("A123 2300 - 30/50C") == ("A123", "2300", None)
    assert ecalc.split_battery_label("NiMH 3800 - 50/65C") == (None, "NiMH 3800 - 50/65C", None) and ecalc.split_battery_label("Konion - 13/20C")[0] == "Konion"
    page = ecalc.FakeCalculatorPage(DB, CELLS)
    with pytest.raises(ValueError, match="extensive use"):
        ecalc.read_battery_records(page)
    slept: list[float] = []
    recs = ecalc.read_battery_records(page, delay_s=1.5, brands=["samsung", "molicel", "CNHL"], sleep=slept.append, screenshot_dir=tmp_path / "b")
    assert [(r.brand, r.mpn, r.category) for r in recs] == [("Samsung", "INR18650-20S", "battery"), ("Molicel", "INR21700-P42A", "battery")]
    assert recs[0].fields == {"capacity_mah": 2000.0, "ir_mohm_per_cell": 12.0, "v_nom_per_cell": 3.6, "c_rating_cont": 15.0, "c_rating_burst": 20.0,
                              "mass_g": 46.0, "chemistry": "liion"}
    assert "cells" not in recs[0].fields and slept == [1.5, 1.5] and len(list((tmp_path / "b").glob("*.png"))) == 2
    assert recs[0].derivation.value == "read_calculator" and recs[0].source.licence.value == "private_use"
    generic = ecalc.read_battery_records(ecalc.FakeCalculatorPage(DB, CELLS), types=["LiPo 150mAh - 80/120C"], sleep=lambda s: None)
    assert generic[0].brand == "generic" and generic[0].fields["chemistry"] == "lipo" and generic[0].fields["capacity_mah"] == 150.0
    assert any("not a product" in n for n in generic[0].notes)
    assert len(ecalc.read_battery_records(ecalc.FakeCalculatorPage(DB, CELLS), limit=3, sleep=lambda s: None)) == 3
    out = ecalc.read_battery_database(tmp_path / "cells.json", page=ecalc.FakeCalculatorPage(DB, CELLS), brands=["A123"], delay_s=0)
    sources, comps = read_candidates(out)
    assert len(comps) == 1 and comps[0]["mpn"] == "2300" and "chemistry" not in comps[0] and sources[0].licence.value == "private_use"
    assert comps[0]["provenance"]["capacity_mah"]["derivation"] == "read_calculator"


def test_login_fills_the_member_form_accepts_the_alert_and_verifies_the_logout_link(tmp_path):
    page = ecalc.FakeLoginPage(user="member", password="secret")
    slept: list[float] = []
    assert ecalc.login(page, "member", "secret", sleep=slept.append) is False
    assert page.submits == 1 and page.alerts_accepted == 1 and page.logged_in and page.current_url() == ecalc.ECALC_URL and slept == [1.5]
    assert page.visited[0] == ecalc.ECALC_URL and page.visited[1] == ecalc.ECALC_HOME_URL and page.visited[2] == ecalc.ECALC_LOGIN_URL
    assert page.exists(ecalc.ECALC_LOGIN_SELECTORS["logged_in"])
    # the persistent profile still logged in: no form submitted
    again = ecalc.FakeLoginPage(logged_in=True)
    assert ecalc.login(again, "member", "secret", sleep=lambda s: None) is True and again.submits == 0


def test_login_stops_after_two_failures_and_on_a_captcha_or_challenge(tmp_path):
    page = ecalc.FakeLoginPage(user="member", password="secret")
    with pytest.raises(ecalc.LoginError, match="failed 2 times"):
        ecalc.login(page, "member", "wrong", sleep=lambda s: None, screenshot_dir=tmp_path / "shots")
    assert page.submits == 2 and not page.logged_in and sorted(p.name for p in (tmp_path / "shots").glob("*.png")) == ["login_failed_attempt1.png", "login_failed_attempt2.png"]
    captcha = ecalc.FakeLoginPage(captcha=True)
    with pytest.raises(Blocked, match="CAPTCHA"):
        ecalc.login(captcha, "member", "secret", sleep=lambda s: None)
    assert captcha.submits == 0
    challenge = ecalc.FakeLoginPage(challenge=True)
    with pytest.raises(Blocked, match="challenge interstitial"):
        ecalc.login(challenge, "member", "secret", sleep=lambda s: None)
    assert challenge.submits == 0


def test_open_calculator_is_headless_and_automated_behind_the_gate(tmp_path):
    with pytest.raises(GatedSourceError):  # gate closed: the owner's to-do list, no browser
        ecalc.open_calculator(env={})
    env = {"ECALC_USER": "member", "ECALC_PASSWORD": "secret", "RAW_DIR": str(tmp_path / "raw"), "UC_PROFILE_DIR": str(tmp_path / "profile")}
    pages: list[ecalc.FakeLoginPage] = []

    def factory() -> ecalc.FakeLoginPage:
        pages.append(ecalc.FakeLoginPage(user="member", password="secret", database=DB))
        return pages[-1]

    page = ecalc.open_calculator(env=env, page_factory=factory)
    assert page is pages[0] and page.logged_in and page.current_url() == ecalc.ECALC_URL and page.submits == 1
    recs = ecalc.read_motor_records(page, manufacturers=["EMAX"], limit=2, sleep=lambda s: None)
    assert [r.mpn for r in recs] == ["BL2210-25", "BL2210-30"]
    bad = {**env, "ECALC_PASSWORD": "wrong"}
    with pytest.raises(ecalc.LoginError):
        ecalc.open_calculator(env=bad, page_factory=factory)
    assert pages[-1].submits == 2 and (tmp_path / "raw" / "ecalc" / "login_failed_attempt2.png").exists()


def test_read_motor_database_writes_candidates_and_the_gate_still_guards_the_live_path(tmp_path):
    out = ecalc.read_motor_database(tmp_path / "ecalc.json", page=ecalc.FakeCalculatorPage(DB), manufacturers=["KDE Direct"], delay_s=0)
    sources, comps = read_candidates(out)
    assert len(comps) == 2 and sources[0].licence.value == "private_use" and comps[0]["mpn"] == "KDE6213XF-108" and comps[0]["brand"] == "KDE Direct"
    assert comps[0]["provenance"]["rm_ohm"]["derivation"] == "read_calculator" and comps[0]["max_current_a"] == 40.0
    with pytest.raises(GatedSourceError):  # no page, gate closed: the owner's to-do list
        ecalc.read_motor_database(tmp_path / "x.json", manufacturers=["KDE Direct"])
    with pytest.raises(GatedSourceError):
        ecalc.read_battery_database(tmp_path / "y.json", brands=["Samsung"])


def test_ecalc_rm_and_io_merge_into_the_manufacturer_record_with_their_own_provenance():
    # CAT-013: the manufacturer's page gives KV and mass; eCalc's read-out supplies Rm and Io, each field pointing at its own source
    kde = make_source("https://www.kdedirect.com/products/kde6213xf-108", "KDE Direct", PublisherClass.MANUFACTURER)
    page_rec = CandidateRecord(category="motor", brand="KDE Direct", mpn="KDE6213XF-108", name="KDE Direct KDE6213XF-108", fields={"kv": 108.0, "mass_g": 338.0}, source=kde)
    ecalc_rec = ecalc.read_motor_records(ecalc.FakeCalculatorPage(DB), motors=["KDE6213XF-108"], sleep=lambda s: None)[0]
    pub = {kde.id: PublisherClass.MANUFACTURER, ecalc_rec.source.id: PublisherClass.PRO_DATABASE}
    merged, conflicts = merge_candidates([page_rec.to_component_dict(), ecalc_rec.to_component_dict()], pub)
    assert len(merged) == 1 and conflicts == [] and merged[0]["id"] == page_rec.component_id() == ecalc_rec.component_id()
    m = merged[0]
    assert m["rm_ohm"] == 0.048 and m["io_a"] == 0.9 and m["io_at_v"] == 22.0 and m["max_current_a"] == 40.0
    assert m["provenance"]["rm_ohm"] == {"source_id": ecalc_rec.source.id, "derivation": "read_calculator", "retrieved_at": ecalc_rec.source.retrieved_at.isoformat()}
    assert m["provenance"]["io_a"]["derivation"] == "read_calculator" and ecalc_rec.source.licence.value == "private_use"
    assert Motor.model_validate(m).rm_ohm == 0.048  # the merged record is a valid Motor


def test_playwright_sketch_is_retired():
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("rotorforge_engine.catalog.ingest.ecalc_playwright")


# ---------------------------------------------------------------- the targeted list from the motors held (CAT-035)
SAVED = json.loads((Path(__file__).parent / "fixtures" / "ecalc.ch" / "options_2026-11-07_excerpt.json").read_text())
HELD_DIR = Path(__file__).parents[1] / "tests" / "fixtures" / "ingest" / "calc_match"
_NAME = re.compile(r"name='([^']+)'")


def _saved_page() -> ecalc.FakeCalculatorPage:
    """The calculator as saved: every manufacturer of the dropdown in its order, the motor labels saved for six of them, and the
    field strings saved for the sample entry, EMAX's BL2210-25 (1560). Labels and strings are eCalc's own; none is rebuilt."""
    by_name = {name: key for key, sel in ecalc.ECALC_SELECTORS.items() for name in _NAME.findall(sel)}  # inMKv -> kv
    db: dict[str, dict[str, dict[str, str]]] = {man: {} for man in SAVED["manufacturers"] if man != "select..."}
    for man, labels in SAVED["target_samples"].items():
        db[man] = {label: {} for label in labels if label != "custom"}
    db["EMAX"]["BL2210-25 (1560)"] = {by_name[name]: raw for name, raw in SAVED["sample_motor"].items()}
    return ecalc.FakeCalculatorPage(db)


def _targets():
    return ecalc.targets_from_candidates(HELD_DIR)


def test_targets_select_the_saved_labels_of_the_motors_held_and_stay_paced():
    page = _saved_page()
    slept: list[float] = []
    recs = ecalc.read_motor_records(page, delay_s=2.0, targets=_targets(), sleep=slept.append)
    # KDE holds KDE500XF-1350-G3 (its page's "1,350" read as 1.35 KV; the part number states 1350) and KDE600XF-530-G3: those two
    # labels are read. Not KDE500XF-925-G3 or KDE600XF-1100-G3 (another KV on a held size), not the KDE550XF and KDE700XF entries
    # (no motor of that size held), not iFlight's XING Camo X2207-1800KV (the XING E PRO 2207 held at 1800 KV has other series
    # words), not T-Motor's Air and Antigravity entries (only the U8II Pro KV100 is held)
    assert [(r.brand, r.mpn) for r in recs] == [("KDE Direct", "KDE500XF-1350-G3"), ("KDE Direct", "KDE600XF-530-G3")]
    assert [n for n in recs[0].notes if n.startswith("eCalc label")] == ["eCalc label: KDEDirect / KDE500XF-1350-G3 (1350)"]
    opened = [label for sel, label in page.selections if sel == ecalc.ECALC_SELECTORS["manufacturer_select"]]
    assert len(SAVED["manufacturers"]) - 1 == 171 and opened == ["iFlight", "KDEDirect", "T-Motor"]  # EMAX, HobbyWing, SunnySky: none held
    assert slept == [2.0] * len(page.selections) == [2.0] * 5
    assert all(r.derivation.value == "read_calculator" and r.source is not None and r.source.licence.value == "private_use" for r in recs)


def test_targets_combine_with_the_other_filters_and_an_empty_list_reads_nothing():
    only_kde = ecalc.read_motor_records(_saved_page(), targets=_targets(), manufacturers=["KDE Direct"], sleep=lambda s: None)
    assert [r.mpn for r in only_kde] == ["KDE500XF-1350-G3", "KDE600XF-530-G3"]
    one = ecalc.read_motor_records(_saved_page(), targets=_targets(), motors=["KDE600XF-530-G3"], sleep=lambda s: None)
    assert [r.mpn for r in one] == ["KDE600XF-530-G3"]
    page = _saved_page()
    assert ecalc.read_motor_records(page, targets=[], sleep=lambda s: None) == [] and page.selections == []
    with pytest.raises(ValueError, match="extensive use"):
        ecalc.read_motor_records(_saved_page())


def test_targets_from_candidates_are_the_manufacturer_motors_held(tmp_path):
    pub: dict[str, PublisherClass] = {}
    recs: list[dict] = []
    for f in sorted(HELD_DIR.glob("*.json")):
        sources, comps = read_candidates(f)
        pub.update({s.id: s.publisher_class for s in sources})
        recs.extend(comps)
    held = manufacturer_motors(recs, pub)  # the eCalc files in the same directory are no target source
    assert _targets() == targets_for_calculator(held) and len(held) == 11
    out = ecalc.read_motor_database(tmp_path / "ecalc.json", page=_saved_page(), targets=_targets(), delay_s=0)
    sources, comps = read_candidates(out)
    assert [c["mpn"] for c in comps] == ["KDE500XF-1350-G3", "KDE600XF-530-G3"] and sources[0].licence.value == "private_use"


def test_the_saved_field_strings_read_to_the_values_the_motor_read_wrote():
    recs = ecalc.read_motor_records(_saved_page(), motors=["BL2210-25"], sleep=lambda s: None)
    _sources, comps = read_candidates(HELD_DIR / "ecalc_motors.json")
    wrote = next(c for c in comps if c["mpn"] == "BL2210-25")  # the record of the 2026-11-07 read, verbatim
    assert [(r.brand, r.mpn) for r in recs] == [("EMAX", "BL2210-25")]
    assert recs[0].fields == {k: wrote[k] for k in wrote["provenance"]}  # kv, Io and its voltage, Rm, mass, the limit in W
    notes = recs[0].to_component_dict()["notes"]
    assert notes.endswith(wrote["notes"])  # case length and pole count kept unmapped, as the read wrote them
    # the parser's own notes now reach the record (CAT-030's to_component_dict), so the private-use note travels with it
    assert "private-use membership" in notes
