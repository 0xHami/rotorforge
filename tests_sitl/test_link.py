"""SIT-004 unit parts: limits from the build, setpoint bounds, the lost-link failsafe, and the MAVLink message handling without a socket."""
from __future__ import annotations

import math
import time
from types import SimpleNamespace

import pytest

from rotorforge_sitl.companion.link import (
    COPTER_MODES,
    MAV_SYS_STATUS_PREARM_CHECK,
    FakeLink,
    Limits,
    LinkError,
    MavlinkLink,
    Setpoint,
    bound_setpoint,
)


def perf(**over):
    base = dict(cruise_speed_kmh=36.0, climb_rate_ms=4.0, twr_derated=2.0)
    base.update(over)
    return SimpleNamespace(performance=SimpleNamespace(**base))


# --- limits ---------------------------------------------------------------------------------------------------------
def test_limits_from_build_speed_tilt_descent(autonomous, autonomous_params):
    build, _ = autonomous
    lim = Limits.from_build(build, autonomous_params)
    assert lim.max_speed_ms == pytest.approx(build.performance.cruise_speed_kmh / 3.6)
    assert lim.max_climb_ms == pytest.approx(build.performance.climb_rate_ms)
    physics = math.degrees(math.acos(1 / build.performance.twr_derated))
    angle_max = float(autonomous_params.get("ANGLE_MAX", 3000)) / 100.0  # the engine now seeds ANGLE_MAX from the thrust margin (docs/ENGINE.md)
    assert lim.max_tilt_deg == pytest.approx(min(physics, angle_max))
    assert lim.max_accel_ms2 == pytest.approx(9.80665 * math.tan(math.radians(lim.max_tilt_deg)))
    assert lim.max_descent_ms == 1.5 and "WPNAV_SPEED_DN" in lim.origin["max_descent_ms"]
    assert all(k in lim.origin for k in ("max_speed_ms", "max_climb_ms", "max_descent_ms", "max_tilt_deg", "max_accel_ms2"))


def test_limits_physics_tilt_binds_a_weak_build():
    lim = Limits.from_build(perf(twr_derated=1.1))
    assert lim.max_tilt_deg == pytest.approx(math.degrees(math.acos(1 / 1.1)))  # 24.6 deg < ANGLE_MAX
    assert "twr_derated" in lim.origin["max_tilt_deg"]
    lim45 = Limits.from_build(perf(twr_derated=5.0), {"ANGLE_MAX": 4500, "WPNAV_SPEED_DN": 250})
    assert lim45.max_tilt_deg == 45.0 and lim45.max_descent_ms == 2.5


# --- bounds ---------------------------------------------------------------------------------------------------------------------
def test_bound_setpoint_clamps_horizontal_speed_keeping_direction():
    lim = Limits.from_build(perf())  # 10 m/s
    sp = bound_setpoint(Setpoint(vx=30, vy=40), lim)
    assert sp.horizontal_speed() == pytest.approx(10.0)
    assert sp.vx / sp.vy == pytest.approx(0.75)
    inside = bound_setpoint(Setpoint(vx=3, vy=4), lim)
    assert (inside.vx, inside.vy) == (3, 4)


def test_bound_setpoint_clamps_climb_and_descent():
    lim = Limits.from_build(perf(), {"WPNAV_SPEED_DN": 150})
    assert bound_setpoint(Setpoint(vz=-100), lim).vz == -4.0
    assert bound_setpoint(Setpoint(vz=100), lim).vz == 1.5


def test_bound_setpoint_slew_limited_by_tilt_acceleration():
    lim = Limits.from_build(perf(twr_derated=1.2))  # tilt 33.6 -> capped at 30 deg -> 5.66 m/s^2
    prev = Setpoint()
    sp = bound_setpoint(Setpoint(vx=10), lim, previous=prev, dt=0.1)
    assert sp.vx == pytest.approx(lim.max_accel_ms2 * 0.1)
    sp2 = bound_setpoint(Setpoint(vx=10), lim, previous=prev, dt=10.0)
    assert sp2.vx == 10.0
    # a frame change is not slew limited against the previous frame's vector
    sp3 = bound_setpoint(Setpoint(vx=10, body_frame=True), lim, previous=prev, dt=0.1)
    assert sp3.vx == 10.0 and sp3.body_frame


# --- fake link failsafe -------------------------------------------------------------------------------------------------------------
def test_fake_link_lost_heartbeat_lands_once_and_recovers():
    now = {"t": 0.0}
    fired = []
    link = FakeLink(Limits.from_build(perf()), lost_link_s=3.0, clock=lambda: now["t"], on_link_lost=lambda: fired.append(now["t"]))
    link.connect()
    now["t"] = 2.9
    assert link.check_link() and not link.link_lost()
    now["t"] = 3.1
    assert not link.check_link()
    assert link.link_lost() and link.failsafe_fired and link.modes == ["LAND"] and fired == [3.1]
    now["t"] = 9.0
    assert not link.check_link()
    assert link.modes == ["LAND"]  # not repeated
    link.feed_heartbeat()
    assert link.check_link() and not link.link_lost()


def test_fake_link_records_bounded_setpoints_and_modes():
    link = FakeLink(Limits.from_build(perf()))
    link.connect()
    sent = link.send_velocity(Setpoint(vx=100))
    assert sent.vx == 10.0 and link.sent == [sent]
    assert link.set_mode("GUIDED") and link.arm() and link.takeoff(10)
    assert link.commands == ["mode GUIDED", "arm", "takeoff 10"]
    link.refuse_modes.add("RTL")
    assert not link.set_mode("RTL")
    with pytest.raises(LinkError):
        link.set_mode("NOT_A_MODE")


# --- MavlinkLink without a socket --------------------------------------------------------------------------------------------------------
def test_copter_mode_numbers():
    assert COPTER_MODES["GUIDED"] == 4 and COPTER_MODES["LAND"] == 9 and COPTER_MODES["RTL"] == 6 and COPTER_MODES["LOITER"] == 5


def test_mavlink_link_parses_messages_into_telemetry():
    pytest.importorskip("pymavlink")
    from pymavlink.dialects.v20 import ardupilotmega as m

    link = MavlinkLink("tcp:127.0.0.1:1", Limits.from_build(perf()))
    link._handle(m.MAVLink_heartbeat_message(type=13, autopilot=3, base_mode=81 | 128, custom_mode=4, system_status=4, mavlink_version=3))
    t = link.telemetry
    assert t.armed and t.mode == "GUIDED" and t.heartbeat_count == 1 and t.last_heartbeat_wall is not None
    # a GCS heartbeat (type 6) is a peer, not the autopilot
    link._handle(m.MAVLink_heartbeat_message(type=6, autopilot=8, base_mode=0, custom_mode=0, system_status=0, mavlink_version=3))
    assert t.heartbeat_count == 1
    link._handle(m.MAVLink_global_position_int_message(time_boot_ms=12000, lat=-353632610, lon=1491652299, alt=10000, relative_alt=9800, vx=300, vy=400, vz=-50, hdg=0))
    assert t.rel_alt_m == 9.8 and t.ground_speed_ms() == pytest.approx(5.0) and t.sim_time_s == 12.0
    link._handle(m.MAVLink_sys_status_message(onboard_control_sensors_present=0, onboard_control_sensors_enabled=MAV_SYS_STATUS_PREARM_CHECK,
                                              onboard_control_sensors_health=MAV_SYS_STATUS_PREARM_CHECK, load=0, voltage_battery=22200, current_battery=2844,
                                              battery_remaining=57, drop_rate_comm=0, errors_comm=0, errors_count1=0, errors_count2=0, errors_count3=0, errors_count4=0))
    assert t.prearm_ok is True and t.battery_v == 22.2 and t.battery_a == pytest.approx(28.44) and t.battery_remaining_pct == 57
    link._handle(m.MAVLink_battery_status_message(id=0, battery_function=0, type=0, temperature=32767, voltages=[22200] + [65535] * 9, current_battery=2800,
                                                  current_consumed=1234, energy_consumed=-1, battery_remaining=12))
    assert t.battery_consumed_mah == 1234 and t.battery_remaining_pct == 12
    link._handle(m.MAVLink_statustext_message(severity=4, text=b"PreArm: Battery 1 low voltage failsafe"))
    assert any("PreArm" in s for _, s in t.statustexts)
    link._handle(m.MAVLink_vfr_hud_message(airspeed=0, groundspeed=0, heading=0, throttle=28, alt=0, climb=0))
    assert t.throttle_pct == 28
    link._handle(m.MAVLink_heartbeat_message(type=13, autopilot=3, base_mode=81, custom_mode=9, system_status=4, mavlink_version=3))
    assert not t.armed and t.mode == "LAND" and [mo for _, mo in t.mode_history] == ["GUIDED", "LAND"]


def test_mavlink_link_failsafe_fires_without_heartbeat():
    fired = []
    link = MavlinkLink("tcp:127.0.0.1:1", Limits.from_build(perf()), lost_link_s=1.0, on_link_lost=lambda: fired.append(1))
    link.telemetry.last_heartbeat_wall = time.monotonic() - 5.0
    assert not link.check_link()
    assert link.link_lost() and link.failsafe_fired and fired == [1]
    assert not link.check_link() and fired == [1]  # once
