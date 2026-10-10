"""Margins derived from design lifetime and mission profile (rotorforge_engine/margins.py)."""
from rotorforge_engine import Policy, RequirementSet
from rotorforge_engine.margins import apply, derive, estimate_mission_minutes, thermal_fraction
from rotorforge_engine.outputs import explain_build, explain_refusal
from rotorforge_engine.schema import Build, Refusal

CARGO = dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate", layout="quad")


def test_single_flight_releases_life_insurance_not_physics():
    pol = Policy()
    reusable = derive(RequirementSet(**CARGO), pol)
    single = derive(RequirementSet(**CARGO, design_life_flights=1), pol)
    assert reusable.pack_reused and not single.pack_reused
    assert single.reserve_pct == pol.single_flight_reserve_pct and reusable.reserve_pct == 10.0
    assert single.thermal_fraction_max > reusable.thermal_fraction_max  # cumulative-life cap dropped
    assert single.thermal_fraction_max <= 1.0  # per-flight heat still applies
    assert single.esc_headroom < reusable.esc_headroom
    # a user-set reserve is honoured even on a single flight
    explicit = derive(RequirementSet(**CARGO, design_life_flights=1, reserve_pct=12), pol)
    assert explicit.reserve_pct == 12


def test_per_flight_heat_depends_on_flight_length():
    pol = Policy()
    assert thermal_fraction(3, pol) > thermal_fraction(20, pol) > thermal_fraction(90, pol)
    short = derive(RequirementSet(**CARGO, design_life_flights=1, cruise_speed_kmh=80), pol)
    long = derive(RequirementSet(**CARGO, design_life_flights=1, cruise_speed_kmh=30), pol)
    assert short.mission_minutes < long.mission_minutes
    assert short.thermal_fraction_max >= long.thermal_fraction_max
    assert estimate_mission_minutes(RequirementSet(control_system="radio_fpv", endurance_min=25), pol, 0.5) == 25


def test_transit_mission_uses_takeoff_floor_and_cruise_authority():
    pol = Policy()
    hover = derive(RequirementSet(**CARGO), pol)
    transit = derive(RequirementSet(**CARGO, hover_share=0.05, precision_landing=False), pol)
    still_hover = derive(RequirementSet(**CARGO, hover_share=0.05, precision_landing=True), pol)  # landing on a target keeps the hover floor
    assert hover.hover_floor == pol.min_twr_moderate
    assert transit.hover_floor == pol.min_twr_transit < hover.hover_floor
    assert still_hover.hover_floor == pol.min_twr_moderate
    assert transit.cruise_authority_floor == pol.min_cruise_authority
    applied = apply(pol, transit, "moderate")
    assert applied.min_twr_moderate == pol.min_twr_transit and applied.air_density_sea_level == pol.air_density_sea_level


def test_lifetime_changes_the_build_and_is_visible(engine):
    reusable = engine.build(RequirementSet(**CARGO))
    single = engine.build(RequirementSet(**CARGO, design_life_flights=1, hover_share=0.05, precision_landing=False, cruise_speed_kmh=60))
    assert isinstance(single, Build)
    d = single.margins.derived
    assert d["single_flight"] and not d["pack_reused"] and d["reserve_pct"] == 3.0 and "transit" in d["hover_floor_origin"]
    assert single.performance.cruise_authority and single.performance.cruise_authority >= d["cruise_authority_floor"]
    assert single.performance.mission_minutes and single.performance.design_life_flights == 1
    assert any(c["check"] == "cruise_authority" and c["ok"] for c in single.requirement_checks)
    assert "single-flight" in explain_build(single) and "cruise authority" in explain_build(single)
    assert any("transit mission" in w or "single-flight" in w for w in single.warnings)
    if isinstance(reusable, Build):
        assert single.performance.auw_g <= reusable.performance.auw_g * 1.05  # releasing margins never costs mass


def test_cruise_authority_is_a_real_check(engine):
    # a very fast transit with a draggy cargo must either fail cruise authority or show it near the floor
    r = engine.build(RequirementSet(**CARGO, design_life_flights=1, hover_share=0.05, precision_landing=False, cruise_speed_kmh=180,
                                    margin_profile="minimal"))
    if isinstance(r, Refusal):
        assert r.constraint in ("cruise_authority", "range", "payload", "payload_and_range")
        assert "cruise" in explain_refusal(r) or r.constraint != "cruise_authority"
    else:
        assert r.performance.cruise_authority >= 1.3
