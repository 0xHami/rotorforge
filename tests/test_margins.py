"""Margin profiles and per-build overrides: defaults from the policy, user-adjustable, always visible."""
import pytest

from rotorforge_engine import Policy, RequirementSet
from rotorforge_engine.outputs import explain_build, explain_refusal
from rotorforge_engine.schema import Build, Refusal


def test_policy_profiles_and_overrides():
    p = Policy()
    assert p.with_profile("conservative").thrust_derate == p.thrust_derate
    m = p.effective("minimal", {"thrust_derate": 0.95})
    assert m.thrust_derate == 0.95 and m.min_twr_moderate == 1.5
    with pytest.raises(ValueError):
        p.effective("minimal", {"air_density_sea_level": 1.0})  # physics constants are not user-adjustable
    with pytest.raises(ValueError):
        p.effective("standard", {"min_twr_moderate": 1.0})  # below the hover-authority floor
    with pytest.raises(ValueError):
        p.with_profile("reckless")
    used = p.margins_used("standard", {"esc_headroom": 0.1})
    assert used["values"]["esc_headroom"] == 0.1 and used["defaults"]["esc_headroom"] == 0.25


def test_profile_changes_the_answer_and_is_recorded(engine):
    base = dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="strong")
    r = engine.build(RequirementSet(**base))
    assert isinstance(r, Refusal)
    assert r.passes_under_profile in ("standard", "minimal")
    assert any("margin profile" in w for w in r.what_to_relax)
    assert "margin profile" in explain_refusal(r)
    b = engine.build(RequirementSet(**base, margin_profile=r.passes_under_profile))
    assert isinstance(b, Build)
    assert b.margins.profile == r.passes_under_profile and b.margins.differs()
    assert b.warnings and "margin profile" in b.warnings[0]
    assert "Margins:" in explain_build(b)
    assert any("thrust derate" in n for n in b.performance.notes)


def test_overrides_apply_per_build_and_bad_ones_are_refused(engine):
    req = RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate",
                         layout="quad", margin_overrides={"thrust_derate": 0.85, "min_twr_moderate": 1.6})
    b = engine.build(req)
    assert isinstance(b, Build) and b.margins.overrides == {"thrust_derate": 0.85, "min_twr_moderate": 1.6}
    assert b.margins.values["thrust_derate"] == 0.85 and b.margins.defaults["thrust_derate"] == 0.7
    bad = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, margin_overrides={"min_twr_calm": 1.0}))
    assert isinstance(bad, Refusal) and bad.constraint == "inputs" and "min_twr_calm" in bad.reason
    env = engine.feasibility(RequirementSet(control_system="radio_fpv", margin_overrides={"nonsense": 1}))
    assert any("rejected" in n for n in env.notes)


def test_conservative_is_the_default_and_physics_is_unchanged(engine):
    a = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm"))
    b = engine.build(RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm", margin_profile="conservative"))
    assert isinstance(a, Build) and isinstance(b, Build)
    assert a.margins.profile == "conservative" and not a.margins.differs()
    assert a.performance.hover_min == b.performance.hover_min  # same physics, same answer
