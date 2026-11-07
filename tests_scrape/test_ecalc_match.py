"""CAT-035: the eCalc reader takes its targeted list from the manufacturer motors held. The calculator is a FakeCalculatorPage
holding real eCalc entries: labels and raw field strings rebuilt from the records of the 2026-11-07 read excerpted in
`tests/fixtures/ingest/calc_match/` (the engine suite's fixture, shared here); no request leaves the machine."""
from __future__ import annotations

from pathlib import Path

import pytest

from rotorforge_engine.catalog.ingest.base import read_candidates
from rotorforge_engine.catalog.ingest.calc_match import BRAND_ALIASES as ENGINE_ALIASES
from rotorforge_engine.catalog.ingest.calc_match import manufacturer_motors, targets_for_calculator
from rotorforge_scrape.gated import ecalc
from rotorforge_scrape.listings import match as listing_match

FIX = Path(__file__).parents[1] / "tests" / "fixtures" / "ingest" / "calc_match"
ECALC_SPELLING = {"KDE Direct": "KDEDirect", "iFlight": "iFlight", "T-Motor": "T-Motor", "EMAX": "EMAX"}  # eCalc's manufacturer dropdown
FIELDS = ("kv", "io_a", "io_at_v", "rm_ohm", "mass_g", "max_current_a", "max_power_w")


def _raw(rec: dict) -> dict[str, str]:
    """The inM* strings the calculator shows for a record (the limit is one field with a unit dropdown)."""
    raw = {k: str(rec[k]) for k in ("kv", "io_a", "io_at_v", "rm_ohm", "mass_g") if k in rec}
    if "max_power_w" in rec:
        raw |= {"limit": str(rec["max_power_w"]), "limit_type": "W"}
    elif "max_current_a" in rec:
        raw |= {"limit": str(rec["max_current_a"]), "limit_type": "A"}
    return raw


def _calculator() -> tuple[dict[str, dict[str, dict[str, str]]], list[dict]]:
    _sources, comps = read_candidates(FIX / "ecalc_motors.json")
    db: dict[str, dict[str, dict[str, str]]] = {}
    for c in comps:
        db.setdefault(ECALC_SPELLING[c["brand"]], {})[f"{c['mpn']} ({c['kv']:g})"] = _raw(c)
    return db, comps


def _held() -> list[dict]:
    pub, recs = {}, []
    for name in ("kde.json", "iflight.json", "tmotor.json"):
        sources, comps = read_candidates(FIX / name)
        pub.update({s.id: s.publisher_class for s in sources})
        recs.extend(comps)
    return manufacturer_motors(recs, pub)


def test_targets_select_only_the_entries_of_the_motors_held_and_stay_paced():
    db, comps = _calculator()
    targets = targets_for_calculator(_held())
    page = ecalc.FakeCalculatorPage(db)
    slept: list[float] = []
    recs = ecalc.read_motor_records(page, delay_s=2.0, targets=targets, sleep=slept.append)
    # KDE's exact part numbers (KDE2306XF-2050 through its name, the page's field read 2.05) and the two iFlight entries whose key a
    # held motor shares; not KDE2315XF-965 (KV), KDE4012XF-400 (size), the XING Camo and XING X2207 entries (series words)
    assert [r.mpn for r in recs] == ["KDE2315XF-885", "KDE2306XF-2050", "KDE7215XF-135", "XING X1303-5000KV", "XING X2205-2300KV"]
    assert [r.brand for r in recs] == ["KDE Direct"] * 3 + ["iFlight"] * 2
    picked = [label for sel, label in page.selections if sel == ecalc.ECALC_SELECTORS["manufacturer_select"]]
    assert picked == ["KDEDirect", "iFlight", "T-Motor"]  # EMAX names no held motor and is never opened; T-Motor's entries meet none
    assert slept == [2.0] * len(page.selections) == [2.0] * 8
    by_mpn = {c["mpn"]: c for c in comps}
    for r in recs:  # the values read are the calculator's own, as saved
        assert r.fields == {k: by_mpn[r.mpn][k] for k in FIELDS if k in by_mpn[r.mpn]} and r.derivation.value == "read_calculator"
        assert r.source is not None and r.source.licence.value == "private_use"


def test_targets_combine_with_the_other_filters_and_an_empty_list_reads_nothing():
    db, _comps = _calculator()
    targets = targets_for_calculator(_held())
    only_iflight = ecalc.read_motor_records(ecalc.FakeCalculatorPage(db), targets=targets, manufacturers=["iFlight"], sleep=lambda s: None)
    assert [r.mpn for r in only_iflight] == ["XING X1303-5000KV", "XING X2205-2300KV"]
    page = ecalc.FakeCalculatorPage(db)
    assert ecalc.read_motor_records(page, targets=[], sleep=lambda s: None) == [] and page.selections == []
    with pytest.raises(ValueError, match="extensive use"):
        ecalc.read_motor_records(ecalc.FakeCalculatorPage(db))


def test_the_next_run_reads_the_motors_held_in_the_candidates_directory(tmp_path):
    db, _comps = _calculator()
    targets = ecalc.targets_from_candidates(FIX)  # the eCalc file in the same directory is not a target source
    assert targets == targets_for_calculator(_held()) and len(targets) == 9
    out = ecalc.read_motor_database(tmp_path / "ecalc.json", page=ecalc.FakeCalculatorPage(db), targets=targets, delay_s=0)
    sources, comps = read_candidates(out)
    assert [c["mpn"] for c in comps] == ["KDE2315XF-885", "KDE2306XF-2050", "KDE7215XF-135", "XING X1303-5000KV", "XING X2205-2300KV"]
    assert sources[0].licence.value == "private_use" and comps[0]["provenance"]["rm_ohm"]["derivation"] == "read_calculator"


def test_the_listing_matcher_shares_the_engines_brand_aliases():
    assert listing_match.BRAND_ALIASES is ENGINE_ALIASES
    assert listing_match.norm_brand("KDEDirect") == listing_match.norm_brand("KDE Direct") == "kdedirect"
