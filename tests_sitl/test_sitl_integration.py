"""Simulator-backed tests (marker ``sitl``; need Docker and the ``rotorforge-sitl`` image from ``make sitl``).

SIT-001 the image boots and answers a heartbeat; SIT-002 the runner flies a build's generated parameters through the
scripted mission with the battery failsafe landing (never RTL); SIT-003 the simulated hover throttle, with the SITL
frame model built from the build, lands within the band of the engine's hover seed; SIT-004 the companion link
against SITL: GUIDED velocity setpoints move the vehicle within the build's bounds and a frozen autopilot triggers the
companion's lost-link failsafe.

Each mission runs once per module (module-scoped fixtures) and several tests read the report; the reports are
printed so the numbers appear in the test log (``pytest -m sitl -s``).
"""
from __future__ import annotations

import json
import time

import pytest

from rotorforge_engine.outputs.firmware import ardupilot_params
from rotorforge_sitl.companion.link import EKF_POS_HORIZ_ABS, EKF_PRED_POS_HORIZ_ABS, Limits, MavlinkLink, Setpoint
from rotorforge_sitl.harness.runner import MissionPlan, frame_json_from_build, run_mission, start_sitl, write_param_file

pytestmark = pytest.mark.sitl

SPEEDUP = 10.0


def _print_report(name: str, report) -> None:
    keys = ["heartbeat_s", "firmware_version", "model", "prearm_ok", "ekf_flags_at_arm", "armed", "takeoff_alt_m", "flow_ceiling_m", "takeoff_reached", "hover_s",
            "hover_throttle_seed", "hover_throttle_learned", "hover_throttle_observed_mean", "hover_within_band", "hover_current_a", "cruise_speed_target_ms",
            "cruise_speed_limit_ms", "cruise_speed_max_ms",
            "failsafe_mode", "failsafe_sim_time_s", "failsafe_text", "failsafe_trigger", "failsafe_remaining_pct", "failsafe_voltage_v", "landed", "disarmed",
            "modes_seen", "overlay", "notes", "failures", "wall_s"]
    d = report.to_dict()
    print(f"\n--- SITL report: {name}")
    for k in keys:
        print(f"  {k}: {json.dumps(d.get(k), default=str)}")


@pytest.fixture(scope="module")
def autonomous_report(autonomous):
    build, req = autonomous
    report = run_mission(build, req, plan=MissionPlan(), speedup=SPEEDUP, log=lambda s: print("  [auto]", s))
    _print_report("autonomous Model 3 quad (GPS-less, flow EKF)", report)
    return report


@pytest.fixture(scope="module")
def hexa_report(fibre_hexa):
    build, req = fibre_hexa
    report = run_mission(build, req, plan=MissionPlan(), speedup=SPEEDUP, log=lambda s: print("  [hexa]", s))
    _print_report("fibre cargo hexa (GPS EKF)", report)
    return report


# --- SIT-001 ---------------------------------------------------------------------------------------------------------------------
def test_sitl_boots_and_answers_heartbeat(autonomous, tmp_path):
    build, req = autonomous
    params = ardupilot_params(build, req)
    fj = frame_json_from_build(build, params)
    write_param_file(params, tmp_path / "build.parm")
    fj.write(tmp_path / "frame.json")
    t0 = time.monotonic()
    sitl = start_sitl(tmp_path / "build.parm", fj.model, tmp_path / "frame.json", speedup=SPEEDUP, workdir=tmp_path / "work")
    try:
        boot_s = time.monotonic() - t0
        link = MavlinkLink(f"tcp:127.0.0.1:{sitl.port}", Limits.from_build(build, params))
        hb = link.connect(timeout_s=60)
        try:
            assert hb < 30.0
            assert link.wait_for(lambda t: t.heartbeat_count >= 3, 30.0)
            link.wait_for(lambda t: t.sim_time_s is not None, 10.0)
            assert link.get_param("FRAME_CLASS") == params["FRAME_CLASS"]
            assert link.get_param("BATT_FS_LOW_ACT") == 1  # land, as generated
            assert link.get_param("MOT_THST_HOVER") == pytest.approx(params["MOT_THST_HOVER"], abs=1e-3)
            assert any("Loaded model params from frame.json" in ln for ln in sitl.logs(200)), sitl.logs(20)
            print(f"\n  SIT-001: container up in {boot_s:.1f} s, first heartbeat after {hb:.2f} s, {link.telemetry.heartbeat_count} heartbeats, firmware {link.autopilot_version}, model {fj.model}")
        finally:
            link.close()
    finally:
        sitl.stop()


# --- SIT-002 / SIT-003 -------------------------------------------------------------------------------------------------------------------
def test_autonomous_mission_arms_flies_and_lands_on_battery_failsafe(autonomous_report):
    r = autonomous_report
    assert r.prearm_ok and r.armed and r.guided_ok and r.takeoff_reached, r.failures
    # GPS-less set: armed in ALT_HOLD, GUIDED once the flow EKF had a relative position, mission altitude under ArduPilot's flow ceiling
    assert r.modes_seen[:4] == ["STABILIZE", "ALT_HOLD", "GUIDED", "LAND"], r.modes_seen
    assert r.flow_ceiling_m is not None and r.takeoff_alt_m is not None and r.takeoff_alt_m < r.flow_ceiling_m
    assert r.hover_s >= 60.0
    assert r.failsafe_mode == "LAND", (r.failsafe_mode, r.failures)  # never RTL without GPS
    assert "RTL" not in r.modes_seen
    assert r.landed and r.disarmed
    assert r.failsafe_trigger is not None and "unclear" not in r.failsafe_trigger, r.failsafe_trigger
    assert r.ok, r.failures


def test_hexa_mission_arms_flies_and_lands_on_battery_failsafe(hexa_report):
    r = hexa_report
    assert r.model == "hexax" and r.frame == "hexa"
    assert r.prearm_ok and r.armed and r.guided_ok and r.takeoff_reached, r.failures
    assert r.hover_s >= 60.0
    assert r.failsafe_mode == "LAND", (r.failsafe_mode, r.failures)
    assert r.landed and r.disarmed
    assert r.ok, r.failures


def test_battery_failsafe_trips_at_the_configured_reserve(autonomous_report, hexa_report, autonomous, fibre_hexa):
    for r, (build, req) in ((autonomous_report, autonomous), (hexa_report, fibre_hexa)):
        assert r.failsafe_mode == "LAND"
        low_v = r.battery_low_volt
        reserve_pct = float(build.margins.derived["reserve_pct"])  # the reserve the build derived, the policy's default when none is asked
        voltage_trip = r.failsafe_voltage_v is not None and low_v is not None and r.failsafe_voltage_v <= low_v + 0.3
        capacity_trip = r.failsafe_remaining_pct is not None and abs(r.failsafe_remaining_pct - reserve_pct) <= 5.0
        assert voltage_trip or capacity_trip, (r.failsafe_trigger, r.failsafe_remaining_pct, r.failsafe_voltage_v, low_v, reserve_pct)


@pytest.mark.parametrize("which", ["autonomous_report", "hexa_report"])
def test_hover_throttle_within_band_of_the_engine_seed(which, request):
    r = request.getfixturevalue(which)
    assert r.hover_throttle_learned is not None and r.hover_throttle_seed
    dev = (r.hover_throttle_learned - r.hover_throttle_seed) / r.hover_throttle_seed
    print(f"\n  SIT-003 {which}: learned MOT_THST_HOVER {r.hover_throttle_learned:.3f} vs seed {r.hover_throttle_seed:.2f} ({dev:+.1%}); observed throttle mean {r.hover_throttle_observed_mean}; hover current {r.hover_current_a} A")
    assert abs(dev) <= r.hover_band_pct / 100.0
    assert r.hover_within_band
    if r.hover_throttle_observed_mean is not None:
        assert abs(r.hover_throttle_observed_mean - r.hover_throttle_seed) / r.hover_throttle_seed <= 0.25


def test_cruise_leg_reaches_the_build_speed_or_the_autopilots_flow_limit(hexa_report, autonomous_report):
    """The GPS-aided hexa reaches the build's cruise speed. The flow-only build is held by EKF3 at (EK3_MAX_FLOW - 1) x height, which the
    report records and which is below the engine's cruise speed at the flow ceiling: a finding about the build, not the harness."""
    for r in (hexa_report, autonomous_report):
        assert r.cruise_speed_target_ms and r.cruise_speed_max_ms and r.cruise_speed_expected_ms
        print(f"\n  cruise {r.build_layout}: target {r.cruise_speed_target_ms:.1f} m/s, autopilot limit {r.cruise_speed_limit_ms}, reached max {r.cruise_speed_max_ms:.2f} m/s")
        assert r.cruise_speed_max_ms >= 0.8 * r.cruise_speed_expected_ms, (r.cruise_speed_max_ms, r.cruise_speed_expected_ms)
        assert r.cruise_speed_max_ms <= 1.25 * r.cruise_speed_expected_ms
    assert hexa_report.cruise_speed_limit_ms is None and hexa_report.cruise_speed_expected_ms == hexa_report.cruise_speed_target_ms
    assert autonomous_report.cruise_speed_limit_ms is not None and any("optical-flow navigation limits" in n for n in autonomous_report.notes)


# --- SIT-004 ---------------------------------------------------------------------------------------------------------------------------------------
def test_companion_link_against_sitl(fibre_hexa, tmp_path):
    """The companion link (sysid 254 / onboard computer) on a GPS-aided set: GUIDED, arm, take off, bounded velocity setpoints move the
    vehicle; freezing the autopilot (docker pause) trips the lost-link failsafe and the queued LAND arrives when it resumes."""
    build, req = fibre_hexa
    params = ardupilot_params(build, req)
    fj = frame_json_from_build(build, params)
    write_param_file(params, tmp_path / "build.parm")
    fj.write(tmp_path / "frame.json")
    sitl = start_sitl(tmp_path / "build.parm", fj.model, tmp_path / "frame.json", speedup=SPEEDUP, workdir=tmp_path / "work")
    lost = []
    link = MavlinkLink(f"tcp:127.0.0.1:{sitl.port}", Limits.from_build(build, params), lost_link_s=2.0, on_link_lost=lambda: lost.append(time.monotonic()))
    try:
        hb = link.connect(timeout_s=60)
        tele = link.telemetry
        assert link.wait_for(lambda t: t.prearm_ok is True and ((t.ekf_flags or 0) & (EKF_POS_HORIZ_ABS | EKF_PRED_POS_HORIZ_ABS)), 90.0), (tele.prearm_ok, tele.ekf_flags)
        assert link.set_mode("GUIDED") and tele.mode == "GUIDED"
        assert link.arm(15.0) and tele.armed
        assert link.takeoff(8.0)
        assert link.wait_for(lambda t: (t.rel_alt_m or 0) >= 7.5, 60.0), tele.rel_alt_m
        # velocity setpoints: 3 m/s north for 6 sim s
        start = tele.sim_time_s or 0.0
        sent = []
        while (tele.sim_time_s or 0.0) - start < 6.0:
            sent.append(link.send_velocity(Setpoint(vx=3.0)))
            time.sleep(0.05)
        vn = tele.vel_ned_ms[0] if tele.vel_ned_ms else None
        assert vn is not None and vn > 1.5, tele.vel_ned_ms
        # a request far above the build's cruise speed goes out clamped
        huge = link.send_velocity(Setpoint(vx=100.0))
        assert huge.vx == pytest.approx(link.limits.max_speed_ms, rel=1e-6) or huge.vx < link.limits.max_speed_ms  # slew-limited or clamped
        assert all(s.horizontal_speed() <= link.limits.max_speed_ms + 1e-9 for s in sent)
        stop = tele.sim_time_s or 0.0
        while (tele.sim_time_s or 0.0) - stop < 3.0:
            link.send_velocity(Setpoint())
            time.sleep(0.05)
        # lost link: freeze the autopilot
        sitl.pause()
        t_pause = time.monotonic()
        try:
            deadline = time.monotonic() + 8.0
            while time.monotonic() < deadline and not link.link_lost():
                time.sleep(0.1)
            assert link.link_lost() and link.failsafe_fired and lost, "lost-link failsafe did not fire"
            detect_s = lost[0] - t_pause
        finally:
            sitl.unpause()
        assert link.wait_for(lambda t: t.mode == "LAND", 20.0), (tele.mode, tele.mode_history)
        assert link.wait_for(lambda t: t.last_heartbeat_wall is not None and time.monotonic() - t.last_heartbeat_wall < 1.0, 5.0) and not link.link_lost()
        print(f"\n  SIT-004: heartbeat {hb:.2f} s; north velocity {vn:.2f} m/s on a 3 m/s setpoint (limit {link.limits.max_speed_ms:.1f} m/s); lost link detected {detect_s:.2f} s after the freeze; mode after resume: {tele.mode}")
        link.wait_for(lambda t: not t.armed, 60.0)
    finally:
        link.close()
        sitl.stop()
