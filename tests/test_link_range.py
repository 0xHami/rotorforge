"""PHY-014: every RF link of a build is checked at the mission's farthest point.

Budgets are worked by hand in the comments, in free space: FSPL = 20 log10(d / m) + 20 log10(f / Hz) - 147.55, received power
= transmit power + both antenna gains - FSPL, and the reach is the distance where it falls to the sensitivity plus the fade
margin. The hand figures are rounded to 0.01 dB, which is the tolerance the dB comparisons use, and the reaches to four
significant figures (rel 1e-3). The fade-margin default and the free-space equation are read from the saved excerpt of
Campbell Scientific application note 3RF-F (tests_scrape/fixtures/s.campbellsci.com/, README there); the engine cases run
on the synthetic catalogue with the synthetic link parts (tests/fixtures/link/, README there).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
sys.path.insert(0, str(Path(__file__).parent / "fixtures" / "link"))
from synthetic_catalogue import synthetic_catalogue
from synthetic_link_parts import (
    ANTENNA_2DBI,
    ANTENNA_8DBI,
    ANTENNA_NO_GAIN,
    GOGGLES_ANALOG_15DBI,
    GOGGLES_HIGH_GAIN,
    GOGGLES_NO_SENSITIVITY,
    GOGGLES_STD,
    RADIO_1W,
    RADIO_10MW,
    RX_24,
    RX_915,
    VTX_1W,
    VTX_1W_STATED_8KM,
    VTX_25MW,
    VTX_ANALOG_1W,
    VTX_ANALOG_NO_POWER,
    link_catalogue,
)

from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine.catalog.access import check_access, load_register
from rotorforge_engine.compat.links import CONTROL, LINK_INTERFACES, RF_BACKUP, VIDEO, check_link, farthest_point_m, link_proof
from rotorforge_engine.optimise.avionics import _pick
from rotorforge_engine.physics.link import BUDGET, FSPL_CONSTANT_DB, STATED, budget_reach_m, dbm_from_mw, fspl_db, link_budget, received_dbm
from rotorforge_engine.schema import VTX, Antenna, Build, Objective, Proof, ProofState, Refusal, RunMeta
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, RobotsState, Terms

NOTE = Path(__file__).parents[1] / "tests_scrape" / "fixtures" / "s.campbellsci.com" / "link-budget_excerpt.txt"  # the passages read here
NOTE_URL = "https://s.campbellsci.com/documents/us/technical-papers/link-budget.pdf"
LONG_RANGE = dict(control_system="radio_fpv", prop_size_in=7, wind="calm", range_km=10)  # catalog_data/profiles/03-7-inch-long-range-10-km.json
FIBRE = dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")
DB = 0.01  # the hand figures' rounding, dB


def _note_text() -> str:
    """The saved passages of the note as pdfplumber extracted them from the PDF, whitespace collapsed."""
    return re.sub(r"\s+", " ", NOTE.read_text(encoding="utf-8"))


def _links(b: Build) -> dict[str, Proof]:
    return {p.interface: p for p in b.proofs if p.interface in LINK_INTERFACES}


def _role(b: Build, role: str) -> str:
    return next(p.component_id for p in b.parts if p.role == role)


# ----------------------------------------------------------------------------- physics, by hand
def test_free_space_constant_matches_the_saved_notes_equation_and_worked_example():
    # 20 log10(4 pi / c) with c = 299 792 458 m/s exactly: 20 log10(4.1917e-8) = -147.55 dB for d in m and f in Hz
    constant = FSPL_CONSTANT_DB
    assert constant == pytest.approx(-147.55, abs=DB)
    text = _note_text()
    # equation 5-5 of the note is the same law in km and MHz: 32.45 = -147.55 + 20 log10(1000) + 20 log10(1e6) = -147.55 + 60 + 120
    assert "32.45+20log" in text.replace(" ", "")
    assert constant + 60.0 + 120.0 == pytest.approx(32.45, abs=DB)
    # the note's worked example, read from the saved excerpt: FSL = 32.45 + 20 log (32.2) + 20 log (170) dB, FSL = 107.2 dB
    m = re.search(r"FSL = 32\.45 \+ 20 log \((\d+(?:\.\d+)?)\) \+ 20 log \((\d+(?:\.\d+)?)\) dB FSL = (\d+\.\d) dB", text)
    assert m, "the worked free-space example is no longer where the test reads it"
    d_km, f_mhz, fsl_db = (float(x) for x in m.groups())
    assert (d_km, f_mhz, fsl_db) == (32.2, 170.0, 107.2)
    # ours: 20 log10(32 200) + 20 log10(170e6) - 147.55 = 90.16 + 164.61 - 147.55 = 107.21, printed by the note to 0.1 dB
    assert round(fspl_db(d_km * 1000.0, f_mhz * 1e6), 1) == fsl_db


def test_budget_at_915_mhz_by_hand():
    # 1 W handset (30 dBm), 2 dBi at each end, receiver -112 dBm, 20 dB fade margin, 10 km:
    # FSPL = 80 + 20 log10(915e6) - 147.55 = 80 + 179.23 - 147.55 = 111.68 dB
    # P_rx = 30 + 2 + 2 - 111.68 = -77.68 dBm against -112 + 20 = -92 dBm: 14.32 dB to spare
    # reach: allowed loss 30 + 2 + 2 + 112 - 20 = 126 dB; d = 10^((126 - 179.23 + 147.55) / 20) = 10^(94.32 / 20) = 52.02 km
    assert dbm_from_mw(1000) == pytest.approx(30.0, abs=DB)
    assert fspl_db(10_000, 915e6) == pytest.approx(111.68, abs=DB)
    assert received_dbm(30.0, 2.0, 2.0, 10_000, 915e6) == pytest.approx(-77.68, abs=DB)
    assert budget_reach_m(30.0, 2.0, 2.0, -112.0, 20.0, 915e6) == pytest.approx(52_020, rel=1e-3)
    lb = link_budget(30.0, 2.0, 2.0, -112.0, 20.0, 915e6, 10_000)
    assert lb.passes and lb.governed_by == BUDGET and lb.margin_at_need_db == pytest.approx(14.32, abs=DB)


def test_budget_at_2_4_ghz_by_hand():
    # 250 mW handset: 10 log10(250) = 23.98 dBm; 2 dBi each end; receiver -108 dBm; 20 dB fade margin; 10 km:
    # FSPL = 80 + 20 log10(2.4e9) - 147.55 = 80 + 187.60 - 147.55 = 120.05 dB
    # P_rx = 23.98 + 2 + 2 - 120.05 = -92.07 dBm against -108 + 20 = -88 dBm: 4.07 dB short
    # reach: allowed 23.98 + 4 + 108 - 20 = 115.98 dB; d = 10^((115.98 - 187.60 + 147.55) / 20) = 10^(75.93 / 20) = 6.26 km
    assert dbm_from_mw(250) == pytest.approx(23.98, abs=DB)
    assert fspl_db(10_000, 2.4e9) == pytest.approx(120.05, abs=DB)
    lb = link_budget(dbm_from_mw(250), 2.0, 2.0, -108.0, 20.0, 2.4e9, 10_000)
    assert lb.received_dbm_at_need == pytest.approx(-92.07, abs=DB)
    assert lb.margin_at_need_db == pytest.approx(-4.07, abs=DB)
    assert lb.reach_m == pytest.approx(6_260, rel=1e-3) and not lb.passes


def test_budget_at_5_8_ghz_by_hand():
    # 1 W air unit (30 dBm) with 3 dBi, goggles with a 21 dBi antenna at -95 dBm, 20 dB fade margin, 10 km:
    # FSPL = 80 + 20 log10(5.8e9) - 147.55 = 80 + 195.27 - 147.55 = 127.72 dB
    # P_rx = 30 + 3 + 21 - 127.72 = -73.72 dBm against -95 + 20 = -75 dBm: 1.28 dB to spare
    # reach: allowed 30 + 3 + 21 + 95 - 20 = 129 dB; d = 10^((129 - 195.27 + 147.55) / 20) = 10^(81.28 / 20) = 11.59 km
    assert fspl_db(10_000, 5.8e9) == pytest.approx(127.72, abs=DB)
    lb = link_budget(30.0, 3.0, 21.0, -95.0, 20.0, 5.8e9, 10_000)
    assert lb.received_dbm_at_need == pytest.approx(-73.72, abs=DB) and lb.margin_at_need_db == pytest.approx(1.28, abs=DB)
    assert lb.reach_m == pytest.approx(11_590, rel=1e-3) and lb.passes
    # 25 mW (13.98 dBm) on the same antennas: allowed 13.98 + 3 + 21 + 95 - 20 = 112.98 dB;
    # d = 10^((112.98 - 195.27 + 147.55) / 20) = 10^(65.26 / 20) = 1.83 km
    assert budget_reach_m(dbm_from_mw(25), 3.0, 21.0, -95.0, 20.0, 5.8e9) == pytest.approx(1_833, rel=1e-3)


def test_a_stated_maximum_range_bounds_the_reach_and_the_result_says_which_governs():
    # the 5.8 GHz link above reaches 11.59 km on its budget; a maker's 8 km governs, a 20 km one does not
    short = link_budget(30.0, 3.0, 21.0, -95.0, 20.0, 5.8e9, 10_000, stated_max_m=8_000)
    assert short.reach_m == 8_000 and short.governed_by == STATED and not short.passes
    assert short.budget_reach_m == pytest.approx(11_590, rel=1e-3)
    long = link_budget(30.0, 3.0, 21.0, -95.0, 20.0, 5.8e9, 10_000, stated_max_m=20_000)
    assert long.reach_m == pytest.approx(11_590, rel=1e-3) and long.governed_by == BUDGET and long.passes


# ----------------------------------------------------------------------------- the policy value and its source
def test_the_fade_margin_is_a_user_adjustable_policy_value_from_the_saved_note():
    text = _note_text()
    m = re.search(r"design goal should be for a minimum fade margin of (\d+) to (\d+) dB", text)
    assert m and "highly reliable, mission critical" in text
    low, high = float(m.group(1)), float(m.group(2))
    floor = re.search(r"fade margin of less than (\d+) dB, one should exercise all possible options", text)
    assert floor
    p = Policy()
    assert p.link_fade_margin_db == low == 20.0  # the low end of the note's design band
    assert p.effective("standard").link_fade_margin_db == low
    assert p.effective("minimal").link_fade_margin_db == float(floor.group(1)) == 10.0
    # the note's band is a minimum to design for, not a limit: the override floor is free space (0 dB) and there is no ceiling
    assert p.override_limits["link_fade_margin_db"] == [0.0, None]
    assert "link_fade_margin_db" in p.user_adjustable and "link_fade_margin_db" in p.margin_keys()
    meaning = type(p).model_fields["link_fade_margin_db"].description or ""
    assert "3RF-F" in meaning and "multipath" in meaning and "polarisation" in meaning and "shadowing" in meaning
    assert "no ceiling" in meaning and "30 dB (" not in meaning
    assert p.with_overrides({"link_fade_margin_db": 25}).link_fade_margin_db == 25.0
    assert high < 35 and p.with_overrides({"link_fade_margin_db": 35}).link_fade_margin_db == 35.0  # past the note's band, accepted
    with pytest.raises(ValueError, match=re.escape("'link_fade_margin_db'=-1.0 is below the allowed minimum 0.0")):
        p.with_overrides({"link_fade_margin_db": -1})
    saved = Policy.load(Path(__file__).parents[1] / "catalog_data" / "policy" / "default.json")
    # PHY-014's changelog entry, version 6, found by what it says: a later change (PHY-011, version 7) is listed after it
    assert saved.link_fade_margin_db == 20.0 and [e["version"] for e in saved.changelog if e["change"].startswith("PHY-014")] == [6]
    assert saved.override_limits["link_fade_margin_db"] == [0.0, None]
    # a two-sided limit still refuses on both sides, with the range in the message
    with pytest.raises(ValueError, match=re.escape("outside the allowed range 1.15-5.0")):
        p.with_overrides({"min_twr_calm": 1.0})
    # an open side is not a door for a value that is no number: NaN and infinity are refused on open and closed limits alike
    for key in ("link_fade_margin_db", "thrust_derate"):
        for bad in ("nan", "inf", float("nan"), float("inf")):
            with pytest.raises(ValueError, match="is not a finite number"):
                p.with_overrides({key: bad})


def test_the_notes_host_is_recorded_in_the_access_register():
    """CLAUDE.md rule 11: the reads behind the saved excerpt are recorded. s.campbellsci.com's row names the document and the
    excerpt; the host has no robots.txt and neither of the site's terms pages (its Copyright Policy and its Terms and Conditions)
    says anything on automated access, so the register allows it. tests_scrape/test_fade_source.py checks the row against the saved
    robots files, both terms pages and the note."""
    reg = load_register(Path(__file__).parents[1] / "catalog_data" / "access_register.json")
    row = reg["s.campbellsci.com"]
    assert row.publisher == "Campbell Scientific" and row.access == AccessRoute.HTTP and row.cost == CostClass.FREE
    assert "/documents/us/technical-papers/link-budget.pdf" in (row.note or "") and NOTE.name in (row.note or "")
    assert (row.terms, row.robots, row.read_on) == (Terms.SILENT, RobotsState.NONE, "2026-11-09")
    assert check_access(NOTE_URL, reg) is row


# ----------------------------------------------------------------------------- the proofs
def test_a_missing_sensitivity_gives_unverified_naming_the_field():
    lc = check_link(VIDEO, VTX_1W, GOGGLES_NO_SENSITIVITY, 5800, 10_000, 20.0)
    assert lc.state == ProofState.UNVERIFIED and lc.reach_m is None
    assert lc.missing == ("goggles sensitivity_dbm (Synthetic digital goggles without a published sensitivity)",)
    b = Engine(link_catalogue(VTX_1W, GOGGLES_NO_SENSITIVITY), Policy()).build(RequirementSet(**LONG_RANGE))
    assert isinstance(b, Build)  # an unverified link is said, not refused
    video = _links(b)[VIDEO]
    assert video.state == ProofState.UNVERIFIED and video.result == "Cannot verify"
    assert "goggles sensitivity_dbm (Synthetic digital goggles without a published sensitivity)" in video.margin
    assert "n/a" in video.chosen


def test_ten_km_with_only_a_25_mw_vtx_is_refused_with_the_distance_it_reaches():
    # the farthest-reaching pairing the catalogue offers: 25 mW (13.98 dBm), 3 dBi, into the 21 dBi goggles at -95 dBm:
    # allowed 13.98 + 3 + 21 + 95 - 20 = 112.98 dB; d = 10^((112.98 - 195.27 + 147.55) / 20) = 1.83 km
    # (the 2 dBi goggles: 13.98 + 3 + 2 + 95 - 20 = 93.98 dB, 0.21 km)
    r = Engine(link_catalogue(VTX_25MW, GOGGLES_STD, GOGGLES_HIGH_GAIN), Policy()).build(RequirementSet(**LONG_RANGE))
    assert isinstance(r, Refusal) and r.constraint == "link_range"
    assert "10 km" in r.asked and "video link" in r.asked
    assert r.possible.startswith("1.83 km is the farthest the best video link the catalogue offers for this build reaches")
    assert "Synthetic 25 mW digital air unit" in r.possible and "with a high-gain antenna" in r.possible and "20 dB fade margin" in r.possible
    assert r.nearest_feasible is not None and r.nearest_feasible.prop_in == 7.0
    assert r.what_to_relax[0] == "range_km" and "link_fade_margin_db (margin override, 20 dB now)" in r.what_to_relax
    assert r.reason.endswith("the video link falls 8.17 km short")  # 10 - 1.83
    # the proof of that link carries both numbers
    proof = link_proof(check_link(VIDEO, VTX_25MW, GOGGLES_HIGH_GAIN, 5800, 10_000, 20.0), one_way=False)
    assert proof.state == ProofState.FAIL and proof.margin.startswith("reaches 1.83 km, 10 km needed")
    # a pinned video system is named among what to relax
    pinned = Engine(link_catalogue(VTX_25MW, GOGGLES_STD, GOGGLES_HIGH_GAIN), Policy()).build(RequirementSet(**LONG_RANGE, video_system="digital"))
    assert isinstance(pinned, Refusal) and pinned.constraint == "link_range" and "video_system (pinned to digital)" in pinned.what_to_relax


def test_ten_km_with_a_1_w_vtx_and_a_high_gain_goggle_antenna_passes():
    # video: 1 W, 3 dBi, 21 dBi goggles at -95 dBm: 11.59 km (5.8 GHz case above); the 25 mW unit is refuted and never chosen.
    # control: 1 W handset, 2 dBi, receiver -108 dBm with 2 dBi at 2.4 GHz: allowed 30 + 2 + 2 + 108 - 20 = 122 dB;
    # d = 10^((122 - 187.60 + 147.55) / 20) = 10^(81.95 / 20) = 12.51 km
    cat = link_catalogue(VTX_25MW, VTX_1W, GOGGLES_STD, GOGGLES_HIGH_GAIN, RX_24, RADIO_1W)
    b = Engine(cat, Policy()).build(RequirementSet(**LONG_RANGE))
    assert isinstance(b, Build)
    assert _role(b, "vtx") == VTX_1W.id and _role(b, "goggles") == GOGGLES_HIGH_GAIN.id
    links = _links(b)
    assert links[VIDEO].state == ProofState.OK and links[VIDEO].margin.startswith("reaches 11.59 km against 10 km needed")
    assert links[CONTROL].state == ProofState.OK and links[CONTROL].margin.startswith("reaches 12.51 km against 10 km needed")
    assert "+1.3 dB at 10 km" in links[VIDEO].margin and "+1.9 dB at 10 km" in links[CONTROL].margin
    # swapping in the 25 mW unit (1.83 km with these goggles, the 5.8 GHz case above) is refused with both numbers, never returned
    swapped = Engine(cat, Policy()).reevaluate(b, {"vtx": VTX_25MW.id})
    assert isinstance(swapped, Refusal) and swapped.constraint == "link_range"
    assert swapped.asked == "the video link to reach 10 km, the mission's farthest point"
    assert swapped.possible == ("1.83 km is the farthest the video link reaches, Synthetic 25 mW digital air unit to Synthetic digital goggles with a "
                                "high-gain antenna (link budget with the 20 dB fade margin)")
    assert "compatibility: Video link range" in swapped.reason and swapped.reason.endswith("the video link falls 8.17 km short")  # 10 - 1.83
    assert swapped.what_to_relax[0] == "swap back or choose another part for: vtx"
    assert "range_km" in swapped.what_to_relax and "link_fade_margin_db (margin override, 20 dB now)" in swapped.what_to_relax
    assert swapped.nearest_feasible is not None and swapped.margins is not None


def test_a_swap_that_also_fails_a_requirement_check_names_the_check_and_prints_the_link_shortfall():
    # the 1 W build above flies the 10 km round trip on its 8 Ah 6S Li-ion pack (the 10 Ah LiPo draws 59.8 A per motor at full
    # charge, beyond the 65 A ESC's headroom, PHY-012); a 4 Ah 6S pack reaches 8.3 km (the range check's own figures, the motor's
    # thrust table read with the air density counted once, PHY-004; 8.2 km while the per-amp wiring mass read the 6S table's 48 A,
    # where the 4 Ah pack's sag holds each motor to 45.6 A at full charge, PHY-012) and the 25 mW unit 1.83 km: the failing check
    # leads with its numbers, the reason prints the link's
    cat = link_catalogue(VTX_25MW, VTX_1W, GOGGLES_STD, GOGGLES_HIGH_GAIN, RX_24, RADIO_1W)
    b = Engine(cat, Policy()).build(RequirementSet(**LONG_RANGE))
    assert isinstance(b, Build) and _role(b, "battery") == "RF-BAT-S6S8000LI"
    r = Engine(cat, Policy()).reevaluate(b, {"battery": "RF-BAT-S6S4000LI", "vtx": VTX_25MW.id})
    assert isinstance(r, Refusal) and (r.constraint, r.asked, r.possible) == ("range", "10 km round trip", "8.3 km")
    assert r.reason.startswith("the swapped parts do not meet: range, compatibility: Video link range")
    assert r.reason.endswith("; at the mission's farthest point the video link falls 8.17 km short")
    assert r.what_to_relax[:2] == ["swap back or choose another part for: battery, vtx", "range_km"]
    # the pack alone: no link falls short, so nothing about links is added
    pack = Engine(cat, Policy()).reevaluate(b, {"battery": "RF-BAT-S6S4000LI"})
    assert isinstance(pack, Refusal) and pack.constraint == "range" and "link" not in pack.reason
    assert pack.what_to_relax == ["swap back or choose another part for: battery"]


def test_a_stated_maximum_range_below_the_need_refuses_even_when_the_budget_passes():
    r = Engine(link_catalogue(VTX_1W_STATED_8KM, GOGGLES_HIGH_GAIN), Policy()).build(RequirementSet(**LONG_RANGE))
    assert isinstance(r, Refusal) and r.constraint == "link_range"
    assert r.possible.startswith("8.00 km is the farthest the best video link the catalogue offers for this build reaches")
    assert "stated maximum range; the budget alone allows 11.59 km" in r.possible
    assert any("makers state a range of at least 10 km" in w for w in r.what_to_relax)
    # the stated range refutes on its own, even with a budget figure missing
    lc = check_link(VIDEO, VTX_1W_STATED_8KM, GOGGLES_NO_SENSITIVITY, 5800, 10_000, 20.0)
    assert lc.state == ProofState.FAIL and lc.reach_m == 8_000 and lc.governed_by == STATED and lc.missing


def test_a_verified_link_is_preferred_over_an_unverified_one():
    cat = link_catalogue(VTX_1W, GOGGLES_HIGH_GAIN, GOGGLES_NO_SENSITIVITY)
    pol = Policy()
    # without the link check the cheap objective takes the cheaper goggles, whose sensitivity is not published
    assert _pick(cat, pol, [cat.get(GOGGLES_NO_SENSITIVITY.id), cat.get(GOGGLES_HIGH_GAIN.id)], Objective.CHEAP).id == GOGGLES_NO_SENSITIVITY.id
    b = Engine(cat, pol).build(RequirementSet(**LONG_RANGE, objective="cheap"))
    assert isinstance(b, Build) and _role(b, "goggles") == GOGGLES_HIGH_GAIN.id
    assert _links(b)[VIDEO].state == ProofState.OK


def test_an_analog_transmitter_takes_the_antenna_that_makes_its_link_reach():
    # 1 W (30 dBm) into analog goggles with 15 dBi at -95 dBm, 20 dB fade margin, 10 km:
    # 8 dBi antenna: allowed 30 + 8 + 15 + 95 - 20 = 128 dB; d = 10^((128 - 195.27 + 147.55) / 20) = 10^(80.28 / 20) = 10.33 km
    # 2 dBi antenna: 122 dB, 10^(74.28 / 20) = 5.17 km, refuted; the antenna without a published gain is unverified.
    # The cheaper transmitter publishes no power, so each of its links is unverified: the 1 W unit's best antenna decides.
    cat = link_catalogue(VTX_ANALOG_1W, VTX_ANALOG_NO_POWER, GOGGLES_ANALOG_15DBI, ANTENNA_2DBI, ANTENNA_8DBI, ANTENNA_NO_GAIN)
    pol = Policy()
    ants = [cat.get(a.id) for a in (ANTENNA_NO_GAIN, ANTENNA_2DBI, ANTENNA_8DBI)]
    assert _pick(cat, pol, ants, Objective.CHEAP).id != ANTENNA_8DBI.id  # the cheap objective alone would not take the patch
    vtxs = [cat.get(v.id) for v in (VTX_ANALOG_1W, VTX_ANALOG_NO_POWER)]
    assert _pick(cat, pol, vtxs, Objective.CHEAP).id == VTX_ANALOG_NO_POWER.id  # nor the transmitter whose link reaches
    b = Engine(cat, pol).build(RequirementSet(**LONG_RANGE, objective="cheap"))
    assert isinstance(b, Build) and _role(b, "vtx") == VTX_ANALOG_1W.id and _role(b, "antenna") == ANTENNA_8DBI.id
    video = _links(b)[VIDEO]
    assert video.state == ProofState.OK and video.margin.startswith("reaches 10.33 km against 10 km needed")
    assert "Synthetic analog 1 W VTX with Synthetic 8 dBi MMCX patch antenna" in video.chosen and "antenna 8 dBi" in video.chosen


def test_a_verified_link_outranks_the_objectives_video_system():
    # best-reliable prefers the complete digital set, but its goggles publish no sensitivity (unverified); the analog set
    # reaches 10.33 km (8 dBi patch into the 15 dBi goggles, case above), so the analog set is taken and the note says why
    cat = link_catalogue(VTX_1W, VTX_ANALOG_1W, GOGGLES_NO_SENSITIVITY, GOGGLES_ANALOG_15DBI, ANTENNA_8DBI)
    b = Engine(cat, Policy()).build(RequirementSet(**LONG_RANGE))
    assert isinstance(b, Build) and _role(b, "vtx") == VTX_ANALOG_1W.id and _role(b, "goggles") == GOGGLES_ANALOG_15DBI.id
    assert _links(b)[VIDEO].state == ProofState.OK
    note = next(w for w in b.warnings if w.startswith("video system:"))
    assert note == "video system: the objective's preferred system is passed over; its video link to the 10 km farthest point is unverified, another system's is verified to reach it"


def test_the_fibre_builds_rf_backup_is_checked_at_915_mhz():
    ok = Engine(link_catalogue(RX_915, RADIO_1W), Policy()).build(RequirementSet(**FIBRE))
    assert isinstance(ok, Build)
    backup = _links(ok)[RF_BACKUP]  # 52.02 km (915 MHz case above); the video goes down the fibre, so there is no video link
    assert backup.state == ProofState.OK and backup.margin.startswith("reaches 52.02 km against 10 km needed")
    assert set(_links(ok)) == {RF_BACKUP}
    # 10 mW: allowed 10 + 2 + 2 + 112 - 20 = 106 dB; d = 10^((106 - 179.23 + 147.55) / 20) = 10^(74.32 / 20) = 5.20 km;
    # under 'minimal' (10 dB): 116 dB, 10^(84.32 / 20) = 16.45 km, past the 10 km point
    r = Engine(link_catalogue(RX_915, RADIO_10MW), Policy()).build(RequirementSet(**FIBRE))
    assert isinstance(r, Refusal) and r.constraint == "link_range"
    assert r.possible.startswith("5.20 km is the farthest the best RF backup link the catalogue offers for this build reaches")
    assert r.passes_under_profile == "minimal"


def test_the_farthest_point_is_range_km_on_a_round_trip_and_one_way():
    # the engine's mission range is the distance reached (half the distance flown on a round trip) and the range check
    # compares it with range_km, so the farthest point is range_km either way
    assert farthest_point_m(RequirementSet(**LONG_RANGE)) == 10_000
    assert farthest_point_m(RequirementSet(**FIBRE)) == 10_000
    assert farthest_point_m(RequirementSet(control_system="radio_fpv", prop_size_in=3)) is None
    cat = link_catalogue(VTX_1W, GOGGLES_HIGH_GAIN)
    b = Engine(cat, Policy()).build(RequirementSet(**LONG_RANGE))
    assert isinstance(b, Build)
    rng = next(k for k in b.requirement_checks if k["check"] == "range")
    assert rng["asked"] == "10 km round trip" and b.performance.range_km >= 10.0
    assert _links(b)[VIDEO].requirement == "reach 10 km, the farthest point of the round-trip mission"


def test_no_link_proof_without_a_range_or_on_onboard_autonomy(engine):
    trainer = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=3, wind="calm"))
    assert isinstance(trainer, Build) and not _links(trainer)
    auto = engine.build(RequirementSet(control_system="autonomous_onboard", endurance_min=15, range_km=1, wind="calm", dev_video=True))
    assert isinstance(auto, Build) and "receiver" in {p.role for p in auto.parts} and not _links(auto)


def test_the_fade_margin_override_reaches_the_check():
    # 25 dB on the 1 W link of the 5.8 GHz case: allowed 129 - 5 = 124 dB; d = 10^((124 - 195.27 + 147.55) / 20) = 10^(76.28 / 20) = 6.52 km
    r = Engine(link_catalogue(VTX_1W, GOGGLES_HIGH_GAIN), Policy()).build(RequirementSet(**LONG_RANGE, margin_overrides={"link_fade_margin_db": 25}))
    assert isinstance(r, Refusal) and r.constraint == "link_range"
    assert r.possible.startswith("6.52 km") and "25 dB fade margin" in r.possible
    assert "link_fade_margin_db (margin override, 25 dB now)" in r.what_to_relax
    assert r.margins is not None and r.margins.values["link_fade_margin_db"] == 25.0
    # 35 dB, past the top of the note's 20 to 30 dB band, is a margin the user may keep (no ceiling), not an input refusal:
    # allowed 129 - 15 = 114 dB; d = 10^((114 - 195.27 + 147.55) / 20) = 10^(66.28 / 20) = 2.06 km
    r35 = Engine(link_catalogue(VTX_1W, GOGGLES_HIGH_GAIN), Policy()).build(RequirementSet(**LONG_RANGE, margin_overrides={"link_fade_margin_db": 35}))
    assert isinstance(r35, Refusal) and r35.constraint == "link_range"
    assert r35.possible.startswith("2.06 km") and "35 dB fade margin" in r35.possible


def test_an_antenna_fitted_to_the_transmitter_replaces_its_own_gain():
    ant = synthetic_catalogue().get("RF-ANT-SMMCX")  # the synthetic 5.8 GHz antenna states no gain
    analog = VTX(id="RF-VTX-SLRAN", category=VTX_1W.category, brand="Synthetic", mpn="LRAN", name="Synthetic analog 1 W VTX", system="analog",
                 power_mw_max=1000, antenna_gain_dbi=3.0, antenna_connector="MMCX", mass_g=12)
    lc = check_link(VIDEO, analog, GOGGLES_HIGH_GAIN, 5800, 10_000, 20.0, tx_antenna=ant)
    assert lc.state == ProofState.UNVERIFIED and lc.missing == ("antenna gain_dbi (Synthetic 5.8 GHz MMCX LHCP antenna)",)
    assert isinstance(ant, Antenna)
    fitted = check_link(VIDEO, analog, GOGGLES_HIGH_GAIN, 5800, 10_000, 20.0, tx_antenna=ant.model_copy(update={"gain_dbi": 5.0}))
    # 5 dBi in place of the unit's 3 dBi: allowed 129 + 2 = 131 dB; d = 10^((131 - 195.27 + 147.55) / 20) = 10^(83.28 / 20) = 14.59 km
    assert fitted.tx_gain_dbi == 5.0 and fitted.reach_m == pytest.approx(14_590, rel=1e-3)


def test_a_short_radio_link_leaves_an_airframe_refusal_unchanged(monkeypatch):
    """Every candidate of a search carries the same radios, so a refuted link must not move what the airframe refusal
    says: lifters, the nearest build and the parallel-pack retry ignore it. The Monte Carlo seed is pinned so the two
    catalogues (passing and refuted RF backup) sample alike."""
    monkeypatch.setattr(Engine, "run_meta", lambda self, req, pol: RunMeta(run_id="pinned", engine_version="test", policy_hash=pol.hash(),
                                                                          catalogue_hash="pinned", seed=7))
    for req in (dict(control_system="fibre_human", payload_kg=3, range_km=14, fibre_length_km=15, wind="moderate"),
                dict(control_system="fibre_human", payload_kg=5, range_km=15, fibre_length_km=15, wind="moderate")):
        ok = Engine(link_catalogue(RX_915, RADIO_1W), Policy()).build(RequirementSet(**req))  # RF backup 52 km: passes
        short = Engine(link_catalogue(RX_915, RADIO_10MW), Policy()).build(RequirementSet(**req))  # 5.20 km: refuted on every candidate
        assert isinstance(ok, Refusal) and isinstance(short, Refusal)
        assert ok.constraint in ("range", "payload_and_range")
        assert (short.constraint, short.asked, short.possible) == (ok.constraint, ok.asked, ok.possible)
        assert short.nearest_feasible is not None and ok.nearest_feasible is not None
        airframe = lambda n: (n.layout, n.prop_in, n.cells, n.motor, n.battery, round(n.range_km, 2), (n.selection or {}).get("roles"))
        assert airframe(short.nearest_feasible) == airframe(ok.nearest_feasible)
