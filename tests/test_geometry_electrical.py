import math

from rotorforge_engine.electrical import connector_for_current, esc_check, wire_awg_for_current
from rotorforge_engine.geometry import adjacent_spacing_mm, frame_fits, geometry_for, min_wheelbase_mm
from rotorforge_engine.policy import Policy


def test_quad_and_hexa_spacing():
    assert abs(adjacent_spacing_mm(224, 4) - 224 / math.sqrt(2)) < 1e-9
    assert abs(adjacent_spacing_mm(1200, 6) - 600) < 1e-9


def test_min_wheelbase_grows_with_arms_and_prop():
    w4 = min_wheelbase_mm(21, 4, 0.10, 15)
    w6 = min_wheelbase_mm(21, 6, 0.10, 15)
    assert w6 > w4
    assert min_wheelbase_mm(24, 6, 0.10, 15) > w6
    # 21 in on six arms: 533 mm plus 10 % clearance, over sin(30 deg)
    assert abs(w6 - (533.4 * 1.1) / 0.5) < 0.5


def test_frame_fits_rejects_overlap():
    ok, why = frame_fits(224, 5.1, 4, 5.1, 4, 0.10, 15)
    assert ok
    ok, why = frame_fits(224, 7.0, 4, 7.0, 4, 0.10, 15)
    assert not ok  # 7 in props on a 224 mm quad overlap


def test_geometry_spec_mode():
    g = geometry_for(21, 6, None, 0.10, 15)
    assert abs(g.wheelbase_mm - g.min_wheelbase_mm) < 1e-9
    assert g.tip_clearance_mm >= 53.0


def test_wire_and_connector_sizing():
    pol = Policy()
    assert wire_awg_for_current(10, pol) in (20, 18)
    assert wire_awg_for_current(100, pol) <= 8
    assert connector_for_current(25, pol) == "XT30"
    assert connector_for_current(50, pol) == "XT60"
    assert connector_for_current(140, pol) == "AS150"


def test_esc_headroom_policy():
    pol = Policy()
    assert esc_check(36, 50, pol).ok  # 50 >= 36 * 1.25
    assert not esc_check(36, 40, pol).ok
