"""ENG-030 ambient derate of the motor rating, ENG-132 cumulative heat model for reusable airframes."""
import re

from rotorforge_engine import Policy, RequirementSet
from rotorforge_engine.margins import cumulative_heat_fraction, derive
from rotorforge_engine.schema import Build

CARGO = dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate", layout="quad")


def test_hot_ambient_lowers_the_allowed_hover_fraction():
    pol = Policy()
    cool = derive(RequirementSet(**CARGO), pol)
    hot = derive(RequirementSet(**CARGO, temperature_c=45), pol)
    assert cool.ambient_derate == 1.0 and hot.ambient_derate < 1.0
    assert abs(hot.ambient_derate - (1.0 - pol.motor_thermal_derate_per_10c * 2.0)) < 1e-9
    assert hot.thermal_fraction_max < cool.thermal_fraction_max
    assert any("ambient" in n for n in hot.notes) and "ambient" in hot.thermal_origin


def test_hot_ambient_reaches_the_build(engine):
    cool = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm"))
    hot = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", temperature_c=45))
    assert isinstance(cool, Build) and isinstance(hot, Build)
    asked = lambda b: next(c for c in b.requirement_checks if c["check"] == "motor_thermal")["asked"]  # noqa: E731
    pct = lambda s: float(re.search(r"under (\d+) %", s).group(1))  # noqa: E731
    assert pct(asked(hot)) < pct(asked(cool))
    assert hot.margins.derived["ambient_derate"] < 1.0


def test_cumulative_heat_model_lowers_the_fraction_for_long_flights():
    pol = Policy()
    assert cumulative_heat_fraction(5, pol) >= cumulative_heat_fraction(20, pol) > cumulative_heat_fraction(60, pol)
    assert cumulative_heat_fraction(0, pol) == 1.0
    strict = Policy(motor_temp_rise_allowed_c=20)
    long_flight = derive(RequirementSet(**CARGO, cruise_speed_kmh=20), strict)  # ~40 min mission
    assert "cumulative heat model" in long_flight.thermal_origin
    assert long_flight.thermal_fraction_max < strict.hover_current_fraction_max
    single = derive(RequirementSet(**CARGO, cruise_speed_kmh=20, design_life_flights=1), strict)
    assert "cumulative" not in single.thermal_origin  # one flight: cumulative heat protects nothing
    assert single.thermal_fraction_max > long_flight.thermal_fraction_max
