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


def test_a_refusal_stores_its_nearest_builds_derived_margins(engine):
    """ENG-147: a refusal's margins.derived are its nearest build's, at that build's own cruise speed, so the mission minutes, thermal
    fraction and reserve it shows belong to the build it names: {fibre_human, 5 kg, 15 km, fibre 20 km, moderate} is refused on range
    and stores its nearest build's 37.5 mission minutes, never the 11.8 of the first candidate the search evaluated."""
    from rotorforge_engine.outputs import evidence as ev

    req = RequirementSet(control_system="fibre_human", payload_kg=5, range_km=15, fibre_length_km=20, wind="moderate")
    r = engine.build(req)
    assert isinstance(r, Refusal) and r.constraint == "range" and r.nearest_feasible is not None
    cand, _rebuilt, eff = ev.reevaluate_selection(engine.cat, engine.policy, req, r.nearest_feasible.selection, r.run.seed)
    assert r.margins.derived == derive(req, eff, cruise_speed_kmh=cand.cruise_speed_ms * 3.6).as_dict()
    assert r.margins.derived["mission_minutes"] == 37.5



def test_the_reserve_has_no_cap_and_its_default_is_the_policys():
    """ENG-158: a reserve is any share under the whole pack (60 % is accepted, 100 % is not a reserve); left empty it is the policy's
    reserve_pct_default, which the derived margins name; a mission with neither range nor endurance flies the policy's
    mission_minutes_default; the hover share is a share under 1, never clamped."""
    import pytest
    from pydantic import ValidationError

    pol = Policy()
    req = RequirementSet(control_system="fibre_human", payload_kg=1, range_km=2, fibre_length_km=2, reserve_pct=60)
    assert req.reserve_pct == 60 and derive(req, pol).reserve_pct == 60
    with pytest.raises(ValidationError):
        RequirementSet(control_system="fibre_human", payload_kg=1, range_km=2, fibre_length_km=2, reserve_pct=100)
    plain = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm")
    assert derive(plain, pol).reserve_pct == pol.reserve_pct_default
    assert estimate_mission_minutes(plain, pol, 0.2) == pol.mission_minutes_default
    busy = RequirementSet(control_system="fibre_human", payload_kg=1, range_km=2, fibre_length_km=2, hover_share=0.95)
    legs = 1.0 if busy.one_way else 2.0
    assert estimate_mission_minutes(busy, pol, 0.95, 60.0) == pytest.approx(2 / 60 * 60 * legs / (1 - 0.95))
