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
