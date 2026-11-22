"""OUT-025: every firmware's battery settings come from the build's own pack, its chemistry and its derived reserve, through one
helper (`firmware.pack_settings`), and the seeds from the margins and the policy, never from fixed LiPo constants."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))

from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine.outputs import ardupilot_params, betaflight_cli, px4_params
from rotorforge_engine.outputs.firmware import lean_angle_max_cdeg, pack_settings
from rotorforge_engine.schema import Build

FIBRE = dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")
AUTO = dict(control_system="autonomous_onboard", range_km=1, endurance_min=15, wind="moderate")


def _build(**kw) -> tuple[Build, RequirementSet, object]:
    cat = synthetic_catalogue()
    req = RequirementSet(**kw)
    b = Engine(cat, Policy()).build(req)
    assert isinstance(b, Build)
    return b, req, cat


def test_a_two_pack_build_writes_its_whole_bank():
    """Two 10000 mAh packs in parallel are a 20000 mAh bank on every firmware, the low-capacity warning at the derived reserve."""
    b, req, cat = _build(**FIBRE)
    pack = cat.get(b.selection["roles"]["battery"])
    ps = pack_settings(b, req, cat)
    assert b.selection["packs_parallel"] == 2 and ps.capacity_mah == 2 * pack.capacity_mah == 20000
    ap = ardupilot_params(b, req, cat)
    assert ap["BATT_CAPACITY"] == 20000 and ap["BATT_LOW_MAH"] == round(20000 * ps.reserve_pct / 100.0)
    assert px4_params(b, req, cat)["BAT1_CAPACITY"] == 20000
    assert ps.sources["capacity_mah"] == f"the battery record's capacity_mah x 2 packs in parallel ({pack.name})"


def test_the_voltages_follow_the_packs_own_figures_and_its_landing_voltage():
    """The full and empty cell voltages are the battery record's own (else its chemistry's OCV curve at full and empty charge), the
    low-voltage failsafe the build's loaded landing cell voltage at its reserve; ArduPilot, PX4 and Betaflight read the same figures."""
    b, req, cat = _build(**AUTO)
    pack = cat.get(b.selection["roles"]["battery"])
    ps = pack_settings(b, req, cat)
    assert (ps.full_cell_v, ps.empty_cell_v) == (pack.v_max_per_cell, pack.v_min_per_cell)
    assert ps.low_cell_v == b.performance.landing_cell_v
    cells = b.performance.cells
    ap = ardupilot_params(b, req, cat)
    assert ap["MOT_BAT_VOLT_MAX"] == round(cells * ps.full_cell_v, 2) and ap["MOT_BAT_VOLT_MIN"] == round(cells * ps.empty_cell_v, 2)
    assert ap["BATT_LOW_VOLT"] == round(cells * ps.low_cell_v, 2) and ap["BATT_CRT_VOLT"] == round(cells * ps.empty_cell_v, 2)
    px4 = px4_params(b, req, cat)
    assert (px4["BAT1_V_CHARGED"], px4["BAT1_V_EMPTY"]) == (round(ps.full_cell_v, 2), round(ps.empty_cell_v, 2))
    cli = betaflight_cli(b, req, cat)
    assert f"set vbat_min_cell_voltage = {round(ps.empty_cell_v * 100)}" in cli and f"set vbat_max_cell_voltage = {round(ps.full_cell_v * 100)}" in cli
    assert f"set vbat_warning_cell_voltage = {round(ps.low_cell_v * 100)}" in cli


def test_a_li_ion_build_lands_on_its_chemistry_never_on_lipo_constants():
    """A Li-ion pack's empty cell is its own 2.8 V, never LiPo's 3.3 V; without the catalogue the chemistry's OCV curve gives the
    figures (the battery line names the chemistry), so a Li-ion build never lands at the LiPo figures."""
    b, req, cat = _build(**AUTO)
    pack = cat.get(b.selection["roles"]["battery"])
    assert pack.chemistry == "liion"
    ps = pack_settings(b, req, cat)
    assert ps.empty_cell_v == 2.8 and ardupilot_params(b, req, cat)["BATT_CRT_VOLT"] == round(b.performance.cells * 2.8, 2)
    bare = pack_settings(b, req)  # no catalogue: the chemistry the battery line names, through the policy's OCV curve
    curve = Policy().ocv_per_cell["liion"]
    assert (bare.full_cell_v, bare.empty_cell_v) == (curve[-1][1], curve[0][1]) and "OCV curve" in bare.sources["empty_cell_v"]


def test_a_single_flight_build_warns_at_its_derived_reserve():
    """A pack flown once lands at the policy's single-flight reserve, and the low-capacity warning sits there, not at the asked 10 %."""
    b, req, cat = _build(**FIBRE, design_life_flights=1)  # one flight: the pack is not reused
    reserve = float(b.margins.derived["reserve_pct"])
    assert reserve == Policy().single_flight_reserve_pct != req.reserve_pct
    ps = pack_settings(b, req, cat)
    assert ps.reserve_pct == reserve
    ap = ardupilot_params(b, req, cat)
    assert ap["BATT_LOW_MAH"] == round(ps.capacity_mah * reserve / 100.0)
    px4 = px4_params(b, req, cat)
    assert px4["BAT_CRIT_THR"] == round(reserve / 100.0, 2)


def test_the_seeds_come_from_the_margins_and_the_policy():
    """MOT_THST_HOVER is the hover fraction of derated thrust times the build's own thrust derate (its margin profile's), ANGLE_MAX
    the policy's fraction of the tilt the derated thrust holds level, and no rangefinder minimum is written that the record does not
    state."""
    b, req, cat = _build(**AUTO)
    derate = float(b.margins.values["thrust_derate"])
    ap = ardupilot_params(b, req, cat)
    assert ap["MOT_THST_HOVER"] == round(min(0.6, max(0.15, b.performance.hover_throttle_fraction * derate)), 2)
    pol = Policy()
    assert ap["ANGLE_MAX"] == lean_angle_max_cdeg(b.performance.twr_derated, pol.angle_max_tilt_fraction)
    assert "RNGFND1_MIN" not in ap
    wide = ardupilot_params(b, req, cat, pol.model_copy(update={"angle_max_tilt_fraction": 0.9}))
    assert wide["ANGLE_MAX"] == lean_angle_max_cdeg(b.performance.twr_derated, 0.9) >= ap["ANGLE_MAX"]
