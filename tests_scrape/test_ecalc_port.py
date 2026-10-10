"""SCR-017: the eCalc reader on the calculator-page interface. The loop runs here on a fake page holding a saved database; the
real page is the UC session on the KRC machine behind the owner's membership (live, gated)."""
from __future__ import annotations

import importlib

import pytest

from rotorforge_engine.catalog.ingest.base import read_candidates
from rotorforge_scrape.gated import GatedSourceError, ecalc

DB = {
    "KDE Direct": {"KDE6213XF-108": {"kv": "108", "io_a": "0.9", "rm_ohm": "48", "mass_g": "338", "max_current_a": "40", "max_power_w": "1950"},
                   "KDE4215XF-465": {"kv": "465", "io_a": "1.1", "rm_ohm": "0.045", "mass_g": "155", "max_current_a": "", "max_power_w": "0"}},
    "T-Motor": {"U8II KV100": {"kv": "100", "io_a": "1,0", "rm_ohm": "137", "mass_g": "287"}},
}


def test_motor_fields_convert_and_skip_blanks():
    f = ecalc.motor_fields(DB["KDE Direct"]["KDE6213XF-108"])
    assert f == {"kv": 108.0, "io_a": 0.9, "rm_ohm": 0.048, "mass_g": 338.0, "max_current_a": 40.0, "max_power_w": 1950.0}
    g = ecalc.motor_fields(DB["KDE Direct"]["KDE4215XF-465"])
    assert g["rm_ohm"] == 0.045 and "max_current_a" not in g and "max_power_w" not in g
    assert ecalc.motor_fields({"kv": "abc", "io_a": ""}) == {} and ecalc.motor_fields(DB["T-Motor"]["U8II KV100"])["io_a"] == 1.0


def test_reader_is_targeted_paced_and_records_private_use(tmp_path):
    page = ecalc.FakeCalculatorPage(DB)
    with pytest.raises(ValueError, match="extensive use"):
        ecalc.read_motor_records(page)  # a sweep of the whole database is refused
    slept: list[float] = []
    recs = ecalc.read_motor_records(page, delay_s=2.0, manufacturers=["kde direct"], sleep=slept.append, screenshot_dir=tmp_path / "shots")
    assert [r.mpn for r in recs] == ["KDE6213XF-108", "KDE4215XF-465"] and all(r.brand == "KDE Direct" and r.category == "motor" for r in recs)
    assert recs[0].fields["kv"] == 108.0 and recs[0].fields["rm_ohm"] == 0.048 and recs[0].derivation.value == "read_calculator"
    assert recs[0].source.licence.value == "private_use" and recs[0].source.publisher_class.value == "professional_database" and recs[0].source.url == ecalc.ECALC_URL
    assert slept == [2.0, 2.0, 2.0] and len(list((tmp_path / "shots").glob("*.png"))) == 2 and any("screenshot" in n for n in recs[0].notes)
    assert page.selections[0] == (ecalc.ECALC_SELECTORS["manufacturer_select"], "KDE Direct") and not any(label == "T-Motor" for _s, label in page.selections)
    one = ecalc.read_motor_records(ecalc.FakeCalculatorPage(DB), motors=["U8II KV100"], sleep=lambda s: None)
    assert [r.name for r in one] == ["T-Motor U8II KV100"] and one[0].fields["rm_ohm"] == 0.137
    assert len(ecalc.read_motor_records(ecalc.FakeCalculatorPage(DB), limit=1, sleep=lambda s: None)) == 1


def test_read_motor_database_writes_candidates_and_the_gate_still_guards_the_live_path(tmp_path):
    out = ecalc.read_motor_database(tmp_path / "ecalc.json", page=ecalc.FakeCalculatorPage(DB), manufacturers=["KDE Direct"], delay_s=0)
    sources, comps = read_candidates(out)
    assert len(comps) == 2 and sources[0].licence.value == "private_use" and comps[0]["mpn"] == "KDE6213XF-108"
    with pytest.raises(GatedSourceError):  # no page, gate closed: the owner's to-do list
        ecalc.read_motor_database(tmp_path / "x.json", manufacturers=["KDE Direct"])
    with pytest.raises(RuntimeError, match="headed"):  # gate open but no human to log in: refused before any browser starts
        ecalc.read_motor_database(tmp_path / "x.json", env={"ECALC_USER": "u", "ECALC_PASSWORD": "p"}, headed=False, manufacturers=["KDE Direct"])


def test_playwright_sketch_is_retired():
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("rotorforge_engine.catalog.ingest.ecalc_playwright")
    assert set(ecalc.FIELD_KEYS) <= set(ecalc.ECALC_SELECTORS)
