"""PHY-004: eCalc's xcopterCalc driven as a calculator. `run_calculation` fills the calculator's inputs for one `CalculatorSetup`,
presses calculate and reads every result field with its label and unit as printed; `ecalc_check.run_setups` paces a list of setups
through the acquisition layer's own `Pacer` (eCalc's host is a database: 5 to 10 s between requests and a daily budget of 200,
docs/ACQUISITION.md; the membership forbids extensive use) and saves each result as numbers; the comparison with the engine runs on
what was saved. Everything here runs on a fake calculator page (no network, no browser); the real page is
the headless UC session behind the owner's membership on the KRC machine. The motor, cell and controller strings of the fake are
eCalc's own field formats; the result numbers are test-only."""
from __future__ import annotations

import json
import random
from datetime import date
from pathlib import Path

import pytest

from rotorforge_engine import Policy
from rotorforge_engine.calculator_check import RESULT_FORMAT, PublishedMotor
from rotorforge_scrape.browser import Blocked
from rotorforge_scrape.gated import ecalc, ecalc_check
from rotorforge_scrape.pacing import BudgetExhausted, HostBlocked, Pacer
from rotorforge_scrape.settings import ScrapeSettings

ROOT = Path(__file__).resolve().parents[1]

MOTORS = {"iFlight": {"XING X2207-1800KV (1800)": {"inMKv": "1800", "inMIo": "1.2", "inMVIo": "10", "inMLimit": "845", "inMLimitType": "W", "inMRi": "0.0815",
                                                  "inMLength": "", "inMPoles": "14", "inMWeight": "34"}},
          "KDEDirect": {"KDE2306XF-2050 (2050)": {"inMKv": "2050", "inMIo": "0.6", "inMVIo": "10", "inMLimit": "24", "inMLimitType": "A", "inMRi": "0.068",
                                                 "inMLength": "", "inMPoles": "", "inMWeight": "29"}}}
CELLS = {"LiPo 1600mAh - 80/120C": {"inBCellCap": "1600", "inBRi": "0.0058", "inBVcell": "3.7", "inBCcont": "80", "inBCmax": "120", "inBWeight": "34"}}
ESCS = {"max 40A": {"inEContCurrent": "40", "inEMaxCurrent": "50", "inERi": "0.004", "inEWeight": "30"}}
PROPS = {"GemFan": {"inPConst": "1.31", "inTConst": "1.0"}, "APC SlowFly SF": {"inPConst": "1.11", "inTConst": "1.0"}}
PRINTED = {"outTotHoverI": ("Current @ Hover:", "21.30", "A"), "outTotHoverPin": ("P(in) @ Hover:", "473", "W"), "outHoverThrottle": ("Throttle (linear):", "41", "%"),
           "outBHoverFlightTime": ("Hover Flight Time:", "3.8", "min"), "outTotThrustWeight": ("Thrust-Weight:", "4.6", ": 1"), "outTotAUW": ("All-up Weight:", "650", "g"),
           "outHoverRpm": ("Revolutions*:", "17123", "rpm"), "outMaxTemp": ("est. Temperature:", "-", "°C"), "outBWeightOz": (None, "1.2", "oz")}


def _setup(**kw) -> ecalc.CalculatorSetup:
    base = {"key": "s05_xing-x2207-1800_gemfan-5.1x4.6x3_6s-1600", "motor_manufacturer": "iFlight", "motor_type": "XING X2207-1800KV (1800)", "prop_type": "GemFan",
            "prop_diameter_in": 5.1, "prop_pitch_in": 4.6, "prop_blades": 3, "battery_cell": "LiPo 1600mAh - 80/120C", "cells_s": 6, "esc_type": "max 40A",
            "weight_g": 650.0, "frame_mm": 220.0, "purpose": "test"}
    return ecalc.CalculatorSetup(**(base | kw))


def _page(**kw) -> ecalc.FakeXcopterPage:
    return ecalc.FakeXcopterPage(MOTORS, CELLS, ESCS, PROPS, compute=lambda state: PRINTED, **kw)


def test_the_discontinued_mark_sits_before_the_kv_on_the_live_page():
    """eCalc's labels as read on 2026-11-07 (catalog_data/raw/ecalc/motor_types_2026-11-07.json) put the mark on the type, before the KV
    bracket; the reader's older form (after it) still reads."""
    assert ecalc.split_motor_label("U8II Pro-100² (100)") == ("U8II Pro-100", 100.0, True)
    assert ecalc.split_motor_label("KDE700XF-395-G2² (395)") == ("KDE700XF-395-G2", 395.0, True)
    assert ecalc.split_motor_label("U8II-190 ² (190)") == ("U8II-190", 190.0, True)
    assert ecalc.split_motor_label("KDE4215XF-465 (465) ²") == ("KDE4215XF-465", 465.0, True)
    assert ecalc.split_motor_label("AT2308-2600 (Long Shaft) (2600)") == ("AT2308-2600 (Long Shaft)", 2600.0, False)


def test_every_name_the_run_uses_is_on_the_live_page(fixtures):
    """The structure of the logged-in calculator as inventoried on 2026-11-07 (fixtures/ecalc.ch/calculator_structure_2026-11-07_excerpt.json):
    every input, dropdown and button the run fills or reads exists with the right element type, and every result field the engine
    compares is a result span carrying eCalc's label and unit."""
    import re

    from rotorforge_engine.calculator_check import CALCULATOR_FIELDS

    page = json.loads((fixtures / "ecalc.ch" / "calculator_structure_2026-11-07_excerpt.json").read_text())
    tags = {i["name"]: i["tag"].lower() for i in page["inputs"]}
    for sel in ecalc.ECALC_CALC_SELECTORS.values():
        tag, name = re.match(r"(\w+)\[name='([^']+)'\]", sel).groups()
        assert tags.get(name) == tag, sel
    for section in (ecalc.ECALC_READBACK, ecalc.ECALC_READBACK_LABELS):
        for names in section.values():
            assert set(names.values()) <= set(tags), names
    spans = {s["id"]: s for s in page["result_spans"]}
    for field_id in CALCULATOR_FIELDS.values():
        assert spans[field_id]["label"] and spans[field_id]["unit"], field_id
    assert spans["outTotHoverI"]["label"] == "Current @ Hover:" and spans["outTotHoverI"]["unit"] == "A" and spans["outTotThrustWeight"]["unit"] == ": 1"
    assert "user" not in tags and not any("value" in i for i in page["inputs"])  # structure only, nothing of the member's


def test_the_calculator_states_its_own_accuracy_on_the_page(fixtures):
    """The `td.accuracy` cell of the logged-in page saved on 2026-11-07, committed byte for byte
    (fixtures/ecalc.ch/xcoptercalc_accuracy_2026-11-07_excerpt.html, from catalog_data/raw/ecalc/xcoptercalc.html): the tolerance the
    PHY-004 report judges agreement by, and the figure the report records."""
    raw = (fixtures / "ecalc.ch" / "xcoptercalc_accuracy_2026-11-07_excerpt.html").read_bytes()
    assert raw.count(b"<td") == 1 and raw.strip().startswith(b'<td class="accuracy">') and raw.strip().endswith(b"</td>")
    assert b"Welcome" not in raw and b"Logout" not in raw  # the cell only, nothing of the member's
    assert ecalc.stated_accuracy(raw.decode("utf-8")) == 0.15
    assert ecalc.stated_accuracy("<td class='accuracy'>no figure</td>") is None and ecalc.stated_accuracy("") is None
    report = json.loads((ROOT / "catalog_data" / "reports" / "validation_ecalc_2026-11-07.json").read_text(encoding="utf-8"))
    assert report["calculator"]["stated_accuracy"] == ecalc.stated_accuracy(raw.decode("utf-8"))
    assert report["calculator"]["stated_accuracy_source"] == ecalc_check.accuracy_source("tests_scrape/fixtures/ecalc.ch/xcoptercalc_accuracy_2026-11-07_excerpt.html", 0.15)


def test_setup_names_the_motor_as_ecalc_does_and_round_trips():
    s = _setup(motor_manufacturer="KDEDirect", motor_type="KDE2306XF-2050 (2050)")
    assert (s.motor_brand, s.motor_mpn, s.motor_kv) == ("KDE Direct", "KDE2306XF-2050", 2050.0)
    d = s.to_dict()
    assert d["motor_brand"] == "KDE Direct" and d["max_discharge"] == 0.85 and ecalc.CalculatorSetup.from_dict(d) == s
    assert s.discharge_label == "85%" and _setup(max_discharge=1.0).discharge_label == "100%"
    with pytest.raises(ValueError):
        _setup(key="")
    with pytest.raises(ValueError):
        _setup(max_discharge=85)  # a fraction, not a percentage


def test_run_fills_every_input_reads_back_what_ecalc_filled_and_reads_every_result():
    page, slept = _page(), []
    r = ecalc.run_calculation(page, _setup(), delay_s=1.5, sleep=slept.append)
    order = [sel for sel, _label in page.selections]
    assert order.index(ecalc.ECALC_CALC_SELECTORS["motor_manufacturer"]) < order.index(ecalc.ECALC_CALC_SELECTORS["motor_type"])  # the type list fills after
    assert page.calculations == 1 and slept and all(s == 1.5 for s in slept)
    assert r["format"] == RESULT_FORMAT and r["key"] == _setup().key and r["date"] and r["setup"]["motor_mpn"] == "XING X2207-1800KV"
    assert r["source"]["licence"] == "private_use" and r["source"]["derivation"] == "read_calculator" and r["source"]["url"] == ecalc.ECALC_URL
    i = r["inputs"]
    assert (i["motor"]["kv"], i["motor"]["io_a"], i["motor"]["io_at_v"], i["motor"]["rm_ohm"], i["motor"]["mass_g"]) == (1800.0, 1.2, 10.0, 0.0815, 34.0)
    assert i["motor"]["max_power_w"] == 845.0 and i["motor"]["poles"] == 14.0 and "case_length_mm" not in i["motor"]  # a blank field is absent, never zero
    assert (i["battery"]["cell_capacity_mah"], i["battery"]["ir_ohm"], i["battery"]["v_cell"], i["battery"]["cells_s"], i["battery"]["max_discharge"]) == (1600.0, 0.0058, 3.7, 6.0, 0.85)
    assert i["battery"]["cell"] == "LiPo 1600mAh - 80/120C" and i["battery"]["charge_state"] == "normal"
    assert (i["esc"]["cont_current_a"], i["esc"]["ri_ohm"]) == (40.0, 0.004) and (i["propeller"]["pconst"], i["propeller"]["tconst"]) == (1.31, 1.0)
    assert (i["propeller"]["diameter_in"], i["propeller"]["pitch_in"], i["propeller"]["blades"], i["propeller"]["type"]) == (5.1, 4.6, 3.0, "GemFan")
    assert (i["general"]["weight_g"], i["general"]["weight_mode"], i["general"]["elevation_m"], i["general"]["temperature_c"], i["general"]["pressure_hpa"]) == (650.0, "incl. Drive", 0.0, 25.0, 1013.0)
    assert r["inputs_raw"]["inMRi"] == "0.0815" and r["inputs_raw"]["inBDisc"] == "0.85"
    res = r["results"]
    assert res["outTotHoverI"] == {"label": "Current @ Hover:", "value": "21.30", "unit": "A", "number": 21.3}
    assert res["outTotThrustWeight"]["unit"] == ": 1" and res["outTotThrustWeight"]["number"] == 4.6
    assert res["outMaxTemp"]["number"] is None and res["outMaxTemp"]["value"] == "-"  # a dash is no number
    assert res["outBWeightOz"]["label"] is None and res["outBWeightOz"]["number"] == 1.2
    json.dumps(r)  # the saved form is plain JSON


def test_an_input_ecalc_refuses_or_a_label_it_lacks_stops_before_calculating():
    page = _page(refuse={ecalc.ECALC_CALC_SELECTORS["weight"]: "850"})  # the page's own check put its old value back
    with pytest.raises(ecalc.CalculatorInputError, match="inGWeight"):
        ecalc.run_calculation(page, _setup(), sleep=lambda s: None)
    assert page.calculations == 0
    page2 = _page()
    with pytest.raises(ValueError, match="lists no 'XING X9999"):
        ecalc.run_calculation(page2, _setup(motor_type="XING X9999-1000KV (1000)"), sleep=lambda s: None)
    assert page2.calculations == 0


def test_a_logout_or_a_challenge_stops_the_run_and_an_alert_is_kept():
    page = _page(alert_on_calculate="Attention: the motor is overloaded")
    r = ecalc.run_calculation(page, _setup(), sleep=lambda s: None)
    assert r["alerts"] == ["Attention: the motor is overloaded"]
    out = _page(logout_after=1)
    with pytest.raises(ecalc.LoginError, match="logged out"):
        ecalc.run_calculation(out, _setup(), sleep=lambda s: None)
    gone = _page(logged_in=False)
    with pytest.raises(ecalc.LoginError):
        ecalc.run_calculation(gone, _setup(), sleep=lambda s: None)
    assert gone.calculations == 0
    chal = _page(challenge_after=1)
    with pytest.raises(Blocked, match="challenge"):
        ecalc.run_calculation(chal, _setup(), sleep=lambda s: None)


class _Clock:
    def __init__(self) -> None:
        self.t = 1000.0
        self.waits: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.waits.append(s)
        self.t += s


def _pacer(clock: _Clock, env: dict[str, str] | None = None) -> Pacer:
    p = ecalc_check.calculator_pacer(ScrapeSettings.from_env(env or {}), clock=clock.now, sleep=clock.sleep, today=lambda: date(2026, 11, 7))
    p.rng = random.Random(7)
    return p


def test_the_run_takes_the_documented_database_pacing_and_saves_numbers(tmp_path):
    """eCalc's host is a database host (`host_class_of`): the acquisition layer's Pacer gives each calculation its turn, 5 to 10 s after
    the previous one began (docs/ACQUISITION.md, `ScrapeSettings.delays_s`), and counts it against the host's daily budget."""
    setups = [_setup(key=f"s{i}") for i in range(3)]
    clock = _Clock()
    pacer = _pacer(clock)
    assert ecalc_check.ECALC_HOST == "www.ecalc.ch" and pacer.state(ecalc_check.ECALC_HOST).host_class == "database"
    lo, hi = pacer.settings.delay_range("database")
    assert (lo, hi) == (5.0, 10.0) and pacer.settings.budget("database") == 200
    starts: list[float] = []
    page = _page()
    orig = page.click

    def click(sel: str) -> None:
        if sel == ecalc.ECALC_CALC_SELECTORS["calculate"]:
            starts.append(clock.t)
        orig(sel)

    page.click = click  # type: ignore[method-assign]
    done = ecalc_check.run_setups(page, setups, tmp_path, pacer=pacer, delay_s=0.5, sleep=clock.sleep)
    assert [r["key"] for r in done] == ["s0", "s1", "s2"] and page.calculations == 3
    assert all(b - a >= lo for a, b in zip(starts, starts[1:]))  # never closer than the documented delay
    assert pacer.state(ecalc_check.ECALC_HOST).budget_used == 3
    saved = json.loads((tmp_path / "s1.json").read_text())
    assert saved["results"]["outTotHoverPin"]["number"] == 473.0 and saved["setup"]["key"] == "s1" and saved["date"]
    assert not list(tmp_path.glob("*.png"))  # numbers, never screenshots, beside the results
    assert [s.key for s in ecalc_check.setups_from_results(tmp_path)] == ["s0", "s1", "s2"]


def test_a_run_beyond_the_days_budget_is_refused_before_the_page_is_touched(tmp_path):
    clock = _Clock()
    pacer = _pacer(clock, {"SCRAPE_BUDGET_DATABASE": "3"})  # the owner's setting for database hosts (ScrapeSettings.from_env)
    page = _page()
    with pytest.raises(BudgetExhausted, match="daily page budget of 3"):
        ecalc_check.run_setups(page, [_setup(key=f"x{i}") for i in range(4)], tmp_path, pacer=pacer, sleep=clock.sleep)
    assert page.calculations == 0 and not list(tmp_path.glob("*.json"))
    ecalc_check.run_setups(page, [_setup(key="a"), _setup(key="b")], tmp_path, pacer=pacer, sleep=clock.sleep)
    with pytest.raises(BudgetExhausted, match="2 calculations asked, 1 left"):
        ecalc_check.run_setups(page, [_setup(key="c"), _setup(key="d")], tmp_path, pacer=pacer, sleep=clock.sleep)
    with pytest.raises(ValueError, match="duplicate"):
        ecalc_check.run_setups(page, [_setup(key="e"), _setup(key="e")], tmp_path, pacer=pacer, sleep=clock.sleep)
    assert page.calculations == 2


def test_a_stop_keeps_what_was_saved_says_why_and_blocks_the_host(tmp_path):
    page = _page(logout_after=2)
    clock = _Clock()
    pacer = _pacer(clock)
    with pytest.raises(ecalc.LoginError):
        ecalc_check.run_setups(page, [_setup(key=f"s{i}") for i in range(4)], tmp_path, pacer=pacer, sleep=clock.sleep)
    assert sorted(p.name for p in tmp_path.glob("*.json")) == ["s0.json"]  # the second calculation found the session logged out
    assert page.calculations == 2
    assert pacer.state(ecalc_check.ECALC_HOST).blocked and "logged out" in (pacer.state(ecalc_check.ECALC_HOST).blocked_reason or "")
    with pytest.raises(HostBlocked):  # the same pacer refuses the host for the day: a human decides
        ecalc_check.run_setups(_page(), [_setup(key="t")], tmp_path, pacer=pacer, sleep=clock.sleep)


def test_the_report_runs_the_engine_on_what_was_saved_and_states_its_acceptance(tmp_path):
    clock = _Clock()
    ecalc_check.run_setups(_page(), [_setup(key="a"), _setup(key="b", weight_g=700.0)], tmp_path, pacer=_pacer(clock), sleep=clock.sleep)
    results = ecalc_check.load_results(tmp_path)
    rep = ecalc_check.validation_report(results, Policy(), motors=[], propellers=[], date="2026-11-07", stated_accuracy=(0.15, "the page's td.accuracy cell"))
    assert rep["setups"] == 2 and rep["date"] == "2026-11-07" and rep["calculator"]["licence"] == "private_use"
    assert rep["calculator"]["stated_accuracy"] == 0.15 and rep["calculator"]["stated_accuracy_source"] == "the page's td.accuracy cell"
    assert rep["engine"]["overall"]["hover_power"]["within_accuracy"] <= rep["engine"]["overall"]["hover_power"]["n"]
    assert "within_accuracy" not in ecalc_check.validation_report(results, Policy())["engine"]["overall"]["hover_power"]  # no stated figure, no count
    assert "bands" not in rep and rep["acceptance"]["measured_propeller"]["tolerance"] == 0.15
    assert rep["acceptance"]["measured_propeller"]["holds"] is None and rep["acceptance"]["measured_table"]["holds"] is None  # no setup on either path: no pass
    assert all(r["engine"]["path"] == "fallback" for r in rep["rows"]) and rep["published"] == {"motors": [], "propellers": []}
    assert all(r["fallback"] == {"path": "fallback", "same_as": "engine"} for r in rep["rows"])  # written once
    assert rep["fallback"]["overall"]["hover_power"]["n"] == 2  # and still measured on every setup
    row = rep["rows"][0]
    assert row["calculator_motor"] == {"kv": 1800.0, "io_a": 1.2, "io_at_v": 10.0, "rm_ohm": 0.0815, "mass_g": 34.0, "max_current_a": None, "max_power_w": 845.0} and row["read_at"]
    assert row["calculator_cell"] == {"cell_capacity_mah": 1600.0, "ir_ohm": 0.0058, "v_cell": 3.7, "cells_s": 6.0, "cells_p": 1.0, "max_discharge": 0.85}
    assert "profile" not in row  # the purpose cites no mission profile


def test_a_setup_citing_a_mission_profile_records_what_the_profile_fixes():
    """Profiles 02 and 03 state a propeller size and a mission, no motor, pack or weight: the 5-inch and 7-inch setups that cite
    them are class setups at those sizes, never engine builds of the profiles, and the report says so on each row."""
    p02 = ecalc_check.profile_facts("PHY-004 5-inch (catalog_data/profiles/02-5-inch-trainer-cheapest.json: radio FPV, 5 in, calm), pack 1")
    assert p02 is not None and p02["requirement"]["prop_size_in"] == 5 and p02["fixes"] == ["propeller diameter"]
    assert {"motor", "cell type", "all-up weight"} <= set(p02["not_fixed"]) and "propeller diameter" not in p02["not_fixed"]
    assert "margin_overrides" not in p02["requirement"]  # the confidence the profile asks of the engine is no input of a calculator setup
    assert ecalc_check.profile_facts("coefficient path: UIUC static data") is None
    assert ecalc_check.profile_facts("see catalog_data/profiles/99-none.json")["missing"] is True
    report = json.loads((ROOT / "catalog_data" / "reports" / "validation_ecalc_2026-11-07.json").read_text(encoding="utf-8"))
    cited = [r for r in report["rows"] if "profile" in r]
    assert {r["profile"]["file"] for r in cited} == {"catalog_data/profiles/02-5-inch-trainer-cheapest.json", "catalog_data/profiles/03-7-inch-long-range-10-km.json"}
    assert all(r["profile"] == ecalc_check.profile_facts(r["purpose"]) and r["profile"]["fixes"] == ["propeller diameter"] for r in cited)


def test_published_data_comes_from_sourced_candidates_only(tmp_path):
    good = {"sources": [{"id": "src-a", "url": "https://maker.example/sheet.pdf", "publisher": "Maker", "publisher_class": "manufacturer", "retrieved_at": "2026-10-10"},
                        {"id": "src-b", "url": "https://forum.example/post", "publisher": "Forum", "publisher_class": "unsourced", "retrieved_at": "2026-10-10"}],
            "components": [{"category": "motor", "brand": "Maker", "mpn": "M1", "kv": 100.0, "provenance": {"thrust_tables": {"source_id": "src-a", "derivation": "parsed_pdf", "retrieved_at": "2026-10-10"}},
                            "thrust_tables": [{"voltage_v": 44.4, "prop_diameter_in": 28.0, "prop_pitch_in": 9.2, "prop_blades": 2,
                                               "provenance": {"source_id": "src-a", "derivation": "parsed_pdf", "retrieved_at": "2026-10-10"},
                                               "points": [{"throttle_pct": 50, "thrust_g": 3000, "current_a": 7.0, "power_w": 310}]}]},
                           {"category": "motor", "brand": "Maker", "mpn": "M2", "provenance": {"thrust_tables": {"source_id": "src-b", "derivation": "stated"}},
                            "thrust_tables": [{"voltage_v": 44.4, "prop_diameter_in": 28.0, "prop_blades": 2, "provenance": {"source_id": "src-b", "derivation": "stated"},
                                               "points": [{"thrust_g": 3000, "current_a": 7.0}]}]},
                           {"category": "propeller", "brand": "Maker", "mpn": "P1", "diameter_in": 28.0, "pitch_in": 9.2}]}
    (tmp_path / "c.json").write_text(json.dumps(good))
    motors = ecalc_check.published_motors(tmp_path)
    assert [m.mpn for m in motors] == ["M1"] and isinstance(motors[0], PublishedMotor) and motors[0].kv == 100.0
    assert "https://maker.example/sheet.pdf" in motors[0].source and "parsed_pdf" in motors[0].source and len(motors[0].tables) == 1


def test_a_calculator_name_joins_a_published_motor_through_the_calc_match_keys():
    """eCalc lists T-Motor's U8II Pro KV100 (the store page's tables, catalog_data/candidates, which spell it 'U8Ⅱ PRO KV100' with the
    Roman numeral) as `U8II Pro-100² (100)`; the key join takes it and refuses the plain U8II of the same KV."""
    from pathlib import Path

    cands = Path(__file__).resolve().parents[1] / "catalog_data" / "candidates"
    pro = _setup(key="u8pro", motor_manufacturer="T-Motor", motor_type="U8II Pro-100² (100)", prop_type="T-Motor CF", prop_diameter_in=28.0, prop_pitch_in=9.2,
                 prop_blades=2, cells_s=12, weight_g=12000.0)
    plain = _setup(key="u8", motor_manufacturer="T-Motor", motor_type="U8II-100² (100)", prop_type="T-Motor CF", prop_diameter_in=28.0, prop_pitch_in=9.2,
                   prop_blades=2, cells_s=12, weight_g=12000.0)
    motors = ecalc_check.published_motors(cands, setups=[pro, plain])
    u8 = next(m for m in motors if m.mpn == "U8Ⅱ PRO KV100")
    assert u8.aliases == ("U8II Pro-100",) and u8.brand == "T-Motor" and len(u8.tables) == 3 and "store.tmotor.com" in u8.source
