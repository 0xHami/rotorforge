"""TST-004: property tests with Hypothesis for the direction of effects. No magic numbers: only monotonicity, bounds and
idempotence that must hold for every input in the physical range."""
from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from rotorforge_engine import Policy
from rotorforge_engine.electrical import wire_awg_for_current
from rotorforge_engine.geometry.cg import CGItem, estimate_cg
from rotorforge_engine.geometry.layout import geometry_for, min_wheelbase_mm
from rotorforge_engine.outputs.workshop import charger_channels, charger_class_for
from rotorforge_engine.physics.atmosphere import air_density, altitude_for_density, speed_of_sound_ms
from rotorforge_engine.physics.battery import default_ir_mohm
from rotorforge_engine.physics.propeller import typical_ct0
from rotorforge_llm.validate import strip_unknown_numbers

POLICY = Policy()
S = settings(max_examples=120, deadline=None)


@S
@given(alt=st.floats(-400, 8000), d_alt=st.floats(1, 2000), temp=st.floats(-40, 50))
def test_air_is_thinner_higher_up_and_denser_when_cold(alt, d_alt, temp):
    assert air_density(alt + d_alt, temp) < air_density(alt, temp)
    assert air_density(alt, temp - 5) > air_density(alt, temp)
    assert speed_of_sound_ms(temp + 10) > speed_of_sound_ms(temp)


@S
@given(alt=st.floats(0, 6000), temp=st.floats(-20, 40))
def test_altitude_for_density_inverts_air_density(alt, temp):
    rho = air_density(alt, temp)
    assert abs(altitude_for_density(rho, temp) - alt) < 2.0  # metres


@S
@given(i=st.floats(1, 300), d_i=st.floats(1, 200))
def test_more_current_never_means_thinner_wire(i, d_i):
    assert wire_awg_for_current(i + d_i, POLICY) <= wire_awg_for_current(i, POLICY)  # a smaller AWG number is a thicker wire


@S
@given(prop=st.floats(2, 40), arms=st.sampled_from([4, 6]), d=st.floats(0.1, 5))
def test_bigger_propellers_need_a_bigger_motor_circle(prop, arms, d):
    f, c = POLICY.tip_clearance_fraction, POLICY.tip_clearance_min_mm
    assert min_wheelbase_mm(prop + d, arms, f, c) > min_wheelbase_mm(prop, arms, f, c)
    assert min_wheelbase_mm(prop, 6, f, c) > min_wheelbase_mm(prop, 4, f, c)  # six discs around a circle need a larger one
    g = geometry_for(prop, arms, None, f, c)
    assert g.tip_clearance_mm >= max(f * prop * 25.4, c) - 1e-6 and g.footprint_mm > g.wheelbase_mm


@S
@given(wb=st.floats(100, 2000), m_air=st.floats(100, 20000), m_pack=st.floats(50, 10000), x_pack=st.floats(-0.5, 0.5), m_extra=st.floats(1, 5000))
def test_mass_moved_aft_moves_the_cg_aft(wb, m_air, m_pack, x_pack, m_extra):
    base = [CGItem("airframe", m_air, 0.0), CGItem("pack", m_pack, x_pack * wb / 2)]
    cg0 = estimate_cg(wb, base, 0.1)
    cg1 = estimate_cg(wb, base + [CGItem("cargo", m_extra, wb / 4)], 0.1)
    assert cg1.x_takeoff_mm > cg0.x_takeoff_mm
    assert abs(cg0.x_takeoff_mm) <= max(abs(x_pack * wb / 2), 1e-9) + 1e-9  # the CG sits between the masses
    if not cg0.inside:
        assert cg0.notes and "move the pack" in cg0.notes[0]


@S
@given(cap=st.floats(200, 30000), d=st.floats(10, 20000), chem=st.sampled_from(["lipo", "lihv", "liion"]))
def test_bigger_packs_have_lower_internal_resistance(cap, d, chem):
    ref = POLICY.default_ir_mohm_per_cell[chem]
    assert default_ir_mohm(chem, cap + d, ref) < default_ir_mohm(chem, cap, ref)


@S
@given(blades=st.sampled_from([2, 3, 4]), pr=st.floats(0.2, 1.0))
def test_typical_ct0_is_positive_and_grows_with_blades(blades, pr):
    assert 0 < typical_ct0(blades, pr) < 1
    if blades < 4:
        assert typical_ct0(blades + 1, pr) >= typical_ct0(blades, pr)


@S
@given(packs=st.integers(1, 500), d=st.integers(1, 100), t=st.floats(10, 240), hours=st.floats(1, 24), cells=st.integers(1, 16))
def test_charger_channels_grow_with_packs_and_charge_time(packs, d, t, hours, cells):
    n0 = charger_channels(packs, t, hours)[0]
    assert charger_channels(packs + d, t, hours)[0] >= n0 >= 1
    assert charger_channels(packs, t + 30, hours)[0] >= n0
    assert charger_class_for(cells) >= cells


@S
@given(text=st.text(alphabet=st.characters(whitelist_categories=("L", "N", "P", "Z")), max_size=200), pool=st.sets(st.floats(0, 1e6, allow_nan=False), max_size=10))
def test_number_stripping_is_idempotent_and_never_invents(text, pool):
    once, stripped = strip_unknown_numbers(text, pool)
    twice, stripped2 = strip_unknown_numbers(once, pool)
    assert twice == once and not stripped2
    assert once.count("[number removed]") == len(stripped)
