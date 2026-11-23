

from datetime import date

import pytest

from rotorforge_engine.physics import Aircraft, MotorModel, PackModel, PropModel, RotorUnit, air_density, altitude_for_density, calibrate_from_table, cruise_power_w, hover_state, simulate
from rotorforge_engine.physics.rotor import TABLE_RHO
from rotorforge_engine.policy import Policy
from rotorforge_engine.schema import Derivation, FieldProvenance, ThrustPoint, ThrustTable


def test_air_density_sea_level_isa():
    assert abs(air_density(0.0, 15.0) - 1.225) < 0.002


def test_air_density_falls_with_altitude_and_heat():
    assert air_density(1600, 25) < air_density(0, 25) < air_density(0, 5)
    # Denver-ish: about 14 % thinner than sea level at the same temperature
    assert 0.80 < air_density(1600, 15) / air_density(0, 15) < 0.88


def test_altitude_for_density_inverts():
    rho = air_density(2500, 20)
    assert abs(altitude_for_density(rho, 20) - 2500) < 1.0


def test_motor_dc_model_power_balance():
    m = MotorModel(kv=1755, rm_ohm=0.1, io_a=1.5)
    op = m.operating_point(rpm=20000, shaft_power_w=300, v_pack=22.2)
    # electrical power = shaft + copper loss + no-load loss, all positive
    i = op["current_a"]
    e = m.back_emf(20000)
    assert abs(op["p_elec_w"] - (e + i * 0.1) * i) < 1e-6
    assert op["p_elec_w"] > 300
    assert 0 < op["efficiency"] < 1


def test_prop_coefficient_calibration_roundtrip():
    """A table generated from ct0/cp0 must calibrate back to the same ct0/cp0."""
    rho = 1.225
    ct0, cp0 = 0.22, 0.11
    prop = PropModel(5.1, 4.6, 3, ct0=ct0, cp0=cp0)
    m = MotorModel(kv=1755, rm_ohm=0.1, io_a=1.5)
    pts = []
    for rpm in (10000, 15000, 20000, 25000):
        n = rpm / 60
        t = prop.thrust_at_rps(n, rho)
        p_sh = prop.power_at_rps(n, rho)
        op = m.operating_point(rpm, p_sh, 22.2)
        pts.append(ThrustPoint(thrust_g=t / 9.80665 * 1000, current_a=op["current_a"], power_w=op["p_elec_w"], rpm=rpm, voltage_v=22.2))
    table = ThrustTable(voltage_v=22.2, prop_diameter_in=5.1, prop_pitch_in=4.6, prop_blades=3, points=pts,
                        provenance=FieldProvenance(source_id="x", derivation=Derivation.STATED, retrieved_at=date.today()))
    ct, cp, diag = calibrate_from_table(table, rho, motor_rm_ohm=0.1, motor_io_a=1.5, motor_kv=1755)
    assert abs(ct - ct0) / ct0 < 1e-6
    assert abs(cp - cp0) / cp0 < 1e-6
    assert not diag["used_fallback_efficiency"]


def test_momentum_theory_fallback_scales_with_thrust():
    prop = PropModel(21.0, 6.3, 2, fm_fallback=0.7)
    p1 = prop.shaft_power(10.0, 1.225)
    p2 = prop.shaft_power(20.0, 1.225)
    assert abs(p2 / p1 - 2 ** 1.5) < 1e-9


def test_battery_sag_and_ocv():
    pack = PackModel("lipo", 6, 1300, Policy().ocv_per_cell["lipo"], ir_mohm_per_cell=3.0, c_rating_cont=100)
    assert pack.ocv(1.0) > pack.ocv(0.5) > pack.ocv(0.1)
    assert pack.terminal_voltage(0.5, 30) < pack.ocv(0.5)
    i = pack.current_for_power(0.5, 200)
    assert abs(pack.terminal_voltage(0.5, i) * i - 200) < 1e-6


def _aircraft(empty_g=600.0, cargo_g=0.0, fibre_g=0.0, g_per_m=0.0):
    pol = Policy()
    m = MotorModel(kv=1755, rm_ohm=0.1, io_a=1.5)
    prop = PropModel(5.1, 4.6, 3, ct0=0.22, cp0=0.11)
    rotor = RotorUnit(m, prop, published_max_thrust_g=2000, published_max_thrust_v=22.2)
    pack = PackModel("lipo", 6, 1300, pol.ocv_per_cell["lipo"], ir_mohm_per_cell=3.0, c_rating_cont=100)
    return Aircraft(4, rotor, pack, empty_g, cargo_g, fibre_g, g_per_m, avionics_w=3.0, cd_a_m2=0.012, wheelbase_mm=224, prop_in=5.1), pol


def test_payload_reduces_endurance_and_raises_current():
    ac0, pol = _aircraft()
    ac1, _ = _aircraft(cargo_g=300)
    r0 = simulate(ac0, pol, 0, 25, 50 / 3.6, 0.0, False, 10)
    r1 = simulate(ac1, pol, 0, 25, 50 / 3.6, 0.0, False, 10)
    assert r1.hover_min < r0.hover_min
    assert r1.hover_current_a > r0.hover_current_a
    assert r1.range_km < r0.range_km


def test_spool_payout_extends_range():
    ac_fixed, pol = _aircraft(fibre_g=200, g_per_m=0.0)  # fibre mass that never pays out
    ac_payout, _ = _aircraft(fibre_g=200, g_per_m=0.1)  # same mass, pays out over 2 km
    r_fixed = simulate(ac_fixed, pol, 0, 25, 40 / 3.6, 0.0, True, 10)
    r_payout = simulate(ac_payout, pol, 0, 25, 40 / 3.6, 0.0, True, 10)
    assert r_payout.range_km > r_fixed.range_km


def test_headwind_costs_range():
    ac, pol = _aircraft()
    calm = simulate(ac, pol, 0, 25, 50 / 3.6, 0.0, True, 10)
    windy = simulate(ac, pol, 0, 25, 50 / 3.6, 10.0, True, 10)
    assert windy.range_km < calm.range_km
    assert windy.cruise_power_w > calm.cruise_power_w


def test_glauert_cruise_power_has_a_bowl():
    """Slow forward flight is cheaper than hover; fast flight is dearer (induced power falls, drag rises)."""
    ac, pol = _aircraft()
    rho = 1.225
    p_hover = hover_state(ac, rho).pack_w
    p_slow, _, _ = cruise_power_w(ac, rho, 6.0, ac.takeoff_mass_g)
    p_fast, _, _ = cruise_power_w(ac, rho, 30.0, ac.takeoff_mass_g)
    assert p_slow < p_hover
    assert p_fast > p_hover


def test_density_altitude_reduces_max_thrust():
    ac, pol = _aircraft()
    t0, _ = ac.rotor.max_thrust_n(1.225, 22.2)
    t1, _ = ac.rotor.max_thrust_n(air_density(2000, 30), 22.2)
    assert t1 < t0


def test_table_interpolation_matches_model_at_table_points(cat):
    m = cat.get("RF-MOT-S2306")
    table = m.thrust_tables[0]
    rotor = RotorUnit(MotorModel(kv=m.kv, rm_ohm=m.rm_ohm, io_a=m.io_a), PropModel(5.1, 4.6, 3, ct0=0.25, cp0=0.1157), table=table)
    pt = table.points[3]
    st = rotor.state_for_thrust(pt.thrust_g / 1000 * 9.80665, TABLE_RHO, table.voltage_v)  # the table's own density: its own power
    assert st.mode == "table"
    assert st.pack_w == pytest.approx(pt.power_w, rel=1e-12)


def test_hover_current_and_duty_are_the_loaded_packs():
    """PHY-017: the hover current is the pack's at its nominal voltage behind its resistance (the root the discharge solves), above
    P / V; the ESC's duty is the nominal one scaled by V / (V - R I); a stiff pack gives P / V and the nominal duty. A pack past its
    most power gives an infinite current, which the checks state in words and the confidence's spread reads as the failing side."""
    import math

    import numpy as np

    from rotorforge_engine.confidence.montecarlo import _sigma_margin
    from rotorforge_engine.electrical import BEYOND_PACK, connector_check, pack_discharge_check

    ac, pol = _aircraft()
    hs = hover_state(ac, 1.225)
    v, r = ac.pack.v_nom, ac.pack.r_pack_ohm
    assert hs.pack_current_a == pytest.approx((v - math.sqrt(v * v - 4 * r * hs.pack_w)) / (2 * r), rel=1e-12) and hs.pack_current_a > hs.pack_w / v
    nominal_duty = ac.rotor.state_for_thrust(hs.thrust_per_rotor_n, 1.225, v).duty
    assert hs.duty == pytest.approx(nominal_duty * v / (v - r * hs.pack_current_a), rel=1e-12)
    ac.pack.ir_mohm_per_cell = 0.0
    stiff = hover_state(ac, 1.225)
    assert stiff.pack_current_a == stiff.pack_w / v and stiff.duty == pytest.approx(nominal_duty, rel=1e-12)
    ac.pack.ir_mohm_per_cell = 3.0
    ac.avionics_w = v * v / (4 * r) * 1.01  # a load past the pack's most power at its nominal voltage
    past = hover_state(ac, 1.225)
    assert past.pack_current_a == math.inf and past.duty == math.inf
    c = pack_discharge_check(past.pack_current_a, past.pack_current_a, 130.0, 260.0, pol)
    assert not c.ok and BEYOND_PACK in c.requirement and "inf" not in c.requirement
    k = connector_check("XT60", past.pack_current_a, past.pack_current_a, pol)
    assert not k.ok and "inf" not in k.requirement + k.margin
    assert _sigma_margin(np.full(10, math.inf), 0.8, False) == -math.inf and _sigma_margin(np.full(10, math.inf), 10.0, True) == math.inf


def test_the_ceiling_follows_the_isa_lapse():
    """PHY-029: above the mission's air the temperature falls 0.0065 K/m: at 25 C the altitude where density falls to 0.6 of sea
    level's lies 817 m above a reading that holds the temperature, and an aircraft's service ceiling is solved in that atmosphere
    from the user's temperature at the mission altitude."""
    from rotorforge_engine.physics import full_throttle, service_ceiling_m, twr_voltage
    from rotorforge_engine.physics.atmosphere import RHO_SEA_LEVEL, temperature_at

    lapse = altitude_for_density(0.6 * RHO_SEA_LEVEL, 25.0, lapse_from_m=0.0)
    held = altitude_for_density(0.6 * RHO_SEA_LEVEL, 25.0)
    assert round(lapse - held) == 817 and temperature_at(1000.0, 25.0, 0.0) == pytest.approx(18.5)
    assert air_density(lapse, temperature_at(lapse, 25.0, 0.0)) == pytest.approx(0.6 * RHO_SEA_LEVEL, rel=1e-6)
    ac, pol = _aircraft(empty_g=1800.0)  # heavy enough that its ceiling lies under the solver's bound
    t0 = full_throttle(ac, pol.air_density_sea_level, twr_voltage(ac, pol)).thrust_per_rotor_n
    rho_c = pol.air_density_sea_level * pol.ceiling_twr / (t0 * pol.thrust_derate * ac.rotors / (ac.takeoff_mass_g / 1000.0 * 9.80665))
    for at in (0.0, 1500.0):
        assert service_ceiling_m(ac, pol, 25.0, at) == pytest.approx(altitude_for_density(rho_c, 25.0, lapse_from_m=at), abs=1e-6)
    assert altitude_for_density(rho_c, 25.0) < service_ceiling_m(ac, pol, 25.0, 0.0) < 12000.0
