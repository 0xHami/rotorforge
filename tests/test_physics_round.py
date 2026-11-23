"""ENG-029 display clamps, ENG-031 return-leg-empty round trips, ENG-033 range-optimal cruise speed, ENG-034 tip Mach."""
from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine.physics import display_clamped
from rotorforge_engine.schema import Build, ProofState

AUTO_CARGO = dict(control_system="autonomous_onboard", payload_kg=1, range_km=3, wind="calm")
SEVEN = dict(control_system="radio_fpv", prop_size_in=7, wind="calm", range_km=5)


def test_display_clamps_report_greater_than_cap():
    assert display_clamped(40.0, 40.0, 30.0, "m/s") == ("> 30 m/s", True)
    assert display_clamped(31.0, 40.0, 30.0, "m/s")[1] is True
    assert display_clamped(12.34, 40.0, 30.0, "m/s") == ("12.3 m/s", False)
    assert display_clamped(12000.0, 12000.0, 6000.0, "m", 0) == ("> 6000 m", True)


def test_build_reports_climb_and_ceiling_displays(engine):
    b = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm"))
    assert isinstance(b, Build) and b.performance.climb_rate_display and b.performance.ceiling_display
    if b.performance.climb_rate_clamped:
        assert b.performance.climb_rate_display.startswith(">")
    if b.performance.ceiling_clamped:
        assert b.performance.ceiling_display.startswith(">")


def test_return_leg_flown_empty_extends_the_range(engine):
    req = RequirementSet(**AUTO_CARGO)
    b = engine.build(req)
    assert isinstance(b, Build) and req.return_empty is False
    again = engine.reevaluate(b, {}, req=req.model_copy(update={"return_empty": True}))
    assert isinstance(again, Build)
    assert again.performance.range_km > b.performance.range_km
    assert any("return leg empty" in w for w in again.warnings)


def test_cruise_speed_is_optimised_for_range_when_blank(engine, cat):
    free = engine.build(RequirementSet(**SEVEN))
    pinned = engine.build(RequirementSet(**SEVEN, cruise_speed_kmh=50))
    assert isinstance(free, Build) and isinstance(pinned, Build)
    assert free.performance.cruise_speed_origin == "range-optimal" and pinned.performance.cruise_speed_origin == "user"
    lo, hi, _ = Policy().cruise_speed_search_kmh
    assert lo <= free.performance.cruise_speed_kmh <= hi
    assert any("maximum range" in n for n in free.performance.notes)
    off = Engine(cat, Policy(optimise_cruise_speed=False)).build(RequirementSet(**SEVEN))
    assert isinstance(off, Build) and off.performance.cruise_speed_origin == "class default" and off.performance.cruise_speed_kmh == 50
    # the same aircraft flown at the range-optimal speed never has less range than at the class default
    same = engine.reevaluate(off, {}, req=RequirementSet(**SEVEN))
    assert isinstance(same, Build) and same.performance.range_km >= off.performance.range_km - 1e-6


def test_tip_mach_is_reported_and_warns_above_the_limit(engine):
    b = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm"))
    assert isinstance(b, Build) and b.performance.tip_mach and 0.2 < b.performance.tip_mach < 1.0
    tip = next(p for p in b.proofs if p.interface == "Propeller tip speed")
    assert tip.state in (ProofState.OK, ProofState.WARN)
    strict = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", margin_overrides={"max_tip_mach": 0.4}))
    loose = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", margin_overrides={"max_tip_mach": 0.9}))
    s = next(p for p in strict.proofs if p.interface == "Propeller tip speed")
    l = next(p for p in loose.proofs if p.interface == "Propeller tip speed")
    assert l.state == ProofState.OK
    if b.performance.tip_mach > 0.4:
        assert s.state == ProofState.WARN  # a WARN, never a FAIL: compressibility is a loss, not an incompatibility


def test_tip_mach_reads_full_charge_and_the_cruise_airspeed(engine):
    """PHY-029: the tips run fastest on a full pack, and in edgewise flight the advancing tip meets the cruise airspeed besides: the
    tip Mach is (pi D n / 60 + V) / a with n the full-throttle rpm at full charge and V the cruise airspeed, so the same aircraft
    flown faster reads a higher tip Mach, and the proof says both."""
    req = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", cruise_speed_kmh=30)
    slow = engine.build(req)
    assert isinstance(slow, Build)
    fast = engine.reevaluate(slow, {}, req=req.model_copy(update={"cruise_speed_kmh": 90}))
    assert isinstance(fast, Build) and fast.selection == slow.selection
    assert fast.performance.tip_mach > slow.performance.tip_mach
    tip = next(p for p in fast.proofs if p.interface == "Propeller tip speed")
    pol = Policy()
    air = 90 / 3.6 + pol.wind_ms_calm * pol.headwind_fraction_round_trip  # the cruise airspeed: ground speed plus the policy share of calm air's wind
    assert f"rpm at full charge, plus {air:.0f} m/s cruise airspeed on the advancing tip" in tip.chosen


def test_a_part_rated_below_the_mission_altitude_refuses_it():
    """PHY-029: a motor or battery's stated max_altitude_m is read (DECISIONS.md section 2): the synthetic 5-inch motor rated to 3000 m
    passes a 2500 m mission with its altitude check and bounds the ceiling at its rating, naming it, and a 4000 m mission is refused
    on that rating, with the asked and the highest rating on offer as numbers and the altitude that passes."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
    from synthetic_catalogue import synthetic_catalogue

    from rotorforge_engine.schema import Refusal

    cat = synthetic_catalogue()
    motor = cat.get("RF-MOT-S2306")
    motor.max_altitude_m = 3000.0
    motor.provenance["max_altitude_m"] = motor.provenance["kv"]  # stated on the motor's own page, as its KV is
    cat.rebuild_summaries()
    eng = Engine(cat, Policy())
    ok = eng.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", altitude_m=2500))
    assert isinstance(ok, Build)
    check = next(c for c in ok.requirement_checks if c["check"] == "altitude_rating")
    assert check["ok"] and check["got"] == "the motor Synthetic 2306 1755KV is rated to 3000 m" and check["margin"] == 0.2
    assert ok.performance.ceiling_m == 3000.0 and any("the motor Synthetic 2306 1755KV is rated to 3000 m" in n for n in ok.warnings)
    no = eng.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", altitude_m=4000))
    assert isinstance(no, Refusal) and no.constraint == "altitude_rating" and no.asked == "4000 m operating altitude"
    assert no.possible.startswith("3000 m: the highest altitude rating") and "motor Synthetic 2306 1755KV" in no.reason
    assert no.what_to_relax[0] == "altitude_m: at most 3000 m"
