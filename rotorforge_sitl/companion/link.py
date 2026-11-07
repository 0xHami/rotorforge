"""MAVLink link for the companion computer (docs/SERVICE.md SIT-004) and a fake for tests.

``MavlinkLink`` wraps pymavlink: it keeps a heartbeat thread alive towards the autopilot, keeps a
telemetry snapshot up to date from a receiver thread, changes mode, arms, takes off and sends GUIDED
velocity setpoints that are bounded by ``Limits`` derived from the build (max speed from the cruise
speed, max tilt from the derated thrust-to-weight). When the autopilot's heartbeat is missing for
``lost_link_s`` the link declares the link lost, calls the failsafe callback and commands LAND itself.

``FakeLink`` implements the same interface in memory so the state machine, the bounds and the failsafe
timer are unit-tested without a simulator.

Assumptions: ArduPilot Copter mode numbers; velocity setpoints in LOCAL_NED (x north, y east, z down)
or, with ``Setpoint.body_frame``, BODY_OFFSET_NED (x forward, y right, z down); the lost-link timer
runs on the companion's wall clock (injectable in the fake so tests do not sleep).
"""
from __future__ import annotations

import contextlib
import math
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

# ArduPilot Copter flight-mode numbers (custom_mode in HEARTBEAT).
COPTER_MODES: dict[str, int] = {
    "STABILIZE": 0, "ACRO": 1, "ALT_HOLD": 2, "AUTO": 3, "GUIDED": 4, "LOITER": 5, "RTL": 6, "CIRCLE": 7,
    "LAND": 9, "DRIFT": 11, "SPORT": 13, "FLIP": 14, "AUTOTUNE": 15, "POSHOLD": 16, "BRAKE": 17, "THROW": 18,
    "AVOID_ADSB": 19, "GUIDED_NOGPS": 20, "SMART_RTL": 21, "FLOWHOLD": 22, "FOLLOW": 23, "ZIGZAG": 24,
    "SYSTEMID": 25, "AUTOROTATE": 26, "AUTO_RTL": 27, "TURTLE": 28,
}
MODE_NAMES: dict[int, str] = {v: k for k, v in COPTER_MODES.items()}

# MAVLink constants used here (common dialect values; local so FakeLink needs no pymavlink).
MAV_SYS_STATUS_PREARM_CHECK = 0x10000000
MAV_MODE_FLAG_SAFETY_ARMED = 128
MAV_LANDED_STATE_ON_GROUND = 1
MAV_LANDED_STATE_IN_AIR = 2
MAV_FRAME_LOCAL_NED = 1
MAV_FRAME_BODY_OFFSET_NED = 9
EKF_POS_HORIZ_REL = 8
EKF_POS_HORIZ_ABS = 16
EKF_PRED_POS_HORIZ_REL = 256
EKF_PRED_POS_HORIZ_ABS = 512
G0 = 9.80665


class LinkError(RuntimeError):
    """A command was refused, timed out, or the link is not connected."""


@dataclass(frozen=True)
class Limits:
    """Setpoint bounds for the companion, derived from the build.

    * ``max_speed_ms``: the build's cruise speed (the engine sized the pack for it).
    * ``max_climb_ms``: the build's climb rate.
    * ``max_descent_ms``: WPNAV_SPEED_DN from the parameter file, else ArduPilot's default 1.5 m/s; GUIDED descents are
      bounded by it inside the autopilot anyway.
    * ``max_tilt_deg``: the physics bound ``acos(1 / twr_derated)`` (the tilt at which the derated thrust just holds
      the weight) or ANGLE_MAX from the parameter file (ArduPilot default 30 deg), whichever is smaller.
    * ``max_accel_ms2``: ``g * tan(max_tilt)``, used as a slew limit on velocity setpoints.
    ``origin`` says where each value came from.
    """

    max_speed_ms: float
    max_climb_ms: float
    max_descent_ms: float
    max_tilt_deg: float
    max_accel_ms2: float
    origin: dict[str, str] = field(default_factory=dict, compare=False)

    @classmethod
    def from_build(cls, build: Any, params: dict[str, Any] | None = None) -> Limits:
        """Limits from a ``rotorforge_engine.schema.Build`` and (optionally) its generated ArduPilot parameters."""
        p = build.performance
        params = params or {}
        origin: dict[str, str] = {}
        max_speed = float(p.cruise_speed_kmh) / 3.6
        origin["max_speed_ms"] = f"cruise speed {p.cruise_speed_kmh:.1f} km/h from the build"
        max_climb = float(p.climb_rate_ms)
        origin["max_climb_ms"] = f"climb rate {p.climb_rate_ms:.1f} m/s from the build"
        if "WPNAV_SPEED_DN" in params:
            max_desc = float(params["WPNAV_SPEED_DN"]) / 100.0
            origin["max_descent_ms"] = "WPNAV_SPEED_DN from the parameter file"
        else:
            max_desc = 1.5
            origin["max_descent_ms"] = "ArduPilot default WPNAV_SPEED_DN 150 cm/s (not in the parameter file)"
        twr = float(p.twr_derated)
        physics_tilt = math.degrees(math.acos(min(1.0, 1.0 / twr))) if twr > 0 else 0.0
        angle_max = float(params["ANGLE_MAX"]) / 100.0 if "ANGLE_MAX" in params else 30.0
        if physics_tilt <= angle_max:
            tilt = physics_tilt
            origin["max_tilt_deg"] = f"acos(1/twr_derated) with twr_derated {twr:.2f}"
        else:
            tilt = angle_max
            src = "ANGLE_MAX from the parameter file" if "ANGLE_MAX" in params else "ArduPilot default ANGLE_MAX 30 deg"
            origin["max_tilt_deg"] = f"{src} (physics bound {physics_tilt:.0f} deg is higher)"
        accel = G0 * math.tan(math.radians(tilt))
        origin["max_accel_ms2"] = "g * tan(max_tilt)"
        return cls(max_speed_ms=max_speed, max_climb_ms=max_climb, max_descent_ms=max_desc, max_tilt_deg=tilt, max_accel_ms2=accel, origin=origin)


@dataclass(frozen=True)
class Setpoint:
    """A GUIDED velocity setpoint in m/s: LOCAL_NED (x north, y east, z down) or, when ``body_frame``, BODY_OFFSET_NED
    (x forward, y right, z down). Negative z climbs."""

    vx: float = 0.0
    vy: float = 0.0
    vz: float = 0.0
    yaw_rate_rads: float | None = None
    body_frame: bool = False

    def horizontal_speed(self) -> float:
        return math.hypot(self.vx, self.vy)


def bound_setpoint(requested: Setpoint, limits: Limits, previous: Setpoint | None = None, dt: float | None = None) -> Setpoint:
    """Clamp a setpoint to the limits: horizontal speed, climb/descent, and (when ``previous`` and ``dt`` are given) the
    acceleration implied by the change, which is what bounds the tilt the autopilot will command."""
    vx, vy, vz = requested.vx, requested.vy, requested.vz
    h = math.hypot(vx, vy)
    if h > limits.max_speed_ms and h > 0:
        s = limits.max_speed_ms / h
        vx, vy = vx * s, vy * s
    vz = max(-limits.max_climb_ms, min(limits.max_descent_ms, vz))
    if previous is not None and dt is not None and dt > 0 and previous.body_frame == requested.body_frame:
        dvx, dvy, dvz = vx - previous.vx, vy - previous.vy, vz - previous.vz
        dv = math.sqrt(dvx * dvx + dvy * dvy + dvz * dvz)
        allowed = limits.max_accel_ms2 * dt
        if dv > allowed and dv > 0:
            s = allowed / dv
            vx, vy, vz = previous.vx + dvx * s, previous.vy + dvy * s, previous.vz + dvz * s
    return Setpoint(vx=vx, vy=vy, vz=vz, yaw_rate_rads=requested.yaw_rate_rads, body_frame=requested.body_frame)


@dataclass
class Telemetry:
    """The latest state the link has heard from the autopilot. A figure not yet received stays None (never a silent default)."""

    mode: str | None = None
    armed: bool = False
    rel_alt_m: float | None = None
    alt_amsl_m: float | None = None
    lat_deg: float | None = None
    lon_deg: float | None = None
    vel_ned_ms: tuple[float, float, float] | None = None
    pos_ned_m: tuple[float, float, float] | None = None
    throttle_pct: float | None = None
    climb_ms: float | None = None
    rangefinder_m: float | None = None
    rc_channels_us: tuple[int, ...] | None = None
    battery_v: float | None = None
    battery_a: float | None = None
    battery_consumed_mah: float | None = None
    battery_remaining_pct: float | None = None
    gps_fix: int | None = None
    ekf_flags: int | None = None
    prearm_ok: bool | None = None
    landed_state: int | None = None
    sim_time_s: float | None = None
    last_heartbeat_wall: float | None = None
    heartbeat_count: int = 0
    statustexts: list[tuple[float, str]] = field(default_factory=list)
    mode_history: list[tuple[float, str]] = field(default_factory=list)

    def ground_speed_ms(self) -> float | None:
        if self.vel_ned_ms is None:
            return None
        return math.hypot(self.vel_ned_ms[0], self.vel_ned_ms[1])


class Link(Protocol):
    """What the mission state machine and the harness need from a link (real or fake)."""

    limits: Limits
    telemetry: Telemetry

    def connect(self, timeout_s: float = 60.0) -> float: ...
    def close(self) -> None: ...
    def set_mode(self, mode: str, timeout_s: float = 5.0) -> bool: ...
    def arm(self, timeout_s: float = 10.0) -> bool: ...
    def disarm(self, timeout_s: float = 10.0, force: bool = False) -> bool: ...
    def takeoff(self, alt_m: float, timeout_s: float = 5.0) -> bool: ...
    def send_velocity(self, setpoint: Setpoint) -> Setpoint: ...
    def land(self) -> bool: ...
    def link_lost(self) -> bool: ...
    def check_link(self) -> bool: ...


class FakeLink:
    """In-memory link with the ``Link`` interface for unit tests.

    Records every mode change and setpoint; ``feed_heartbeat()`` and the injectable ``clock`` drive the lost-link
    timer deterministically; ``telemetry`` is set by the test. Mode changes succeed unless ``refuse_modes`` lists them.
    """

    def __init__(self, limits: Limits, lost_link_s: float = 3.0, clock: Callable[[], float] | None = None, on_link_lost: Callable[[], None] | None = None) -> None:
        self.limits = limits
        self.lost_link_s = lost_link_s
        self._clock = clock or time.monotonic
        self.on_link_lost = on_link_lost
        self.telemetry = Telemetry()
        self.sent: list[Setpoint] = []
        self.modes: list[str] = []
        self.commands: list[str] = []
        self.refuse_modes: set[str] = set()
        self.connected = False
        self._lost = False
        self._failsafe_fired = False
        self._last_sent: Setpoint | None = None
        self._last_sent_t: float | None = None

    # --- lifecycle ---------------------------------------------------------------
    def connect(self, timeout_s: float = 60.0) -> float:
        self.connected = True
        self.feed_heartbeat()
        return 0.0

    def close(self) -> None:
        self.connected = False

    # --- heartbeat / failsafe -----------------------------------------------------
    def feed_heartbeat(self) -> None:
        self.telemetry.last_heartbeat_wall = self._clock()
        self.telemetry.heartbeat_count += 1
        self._lost = False

    def check_link(self) -> bool:
        """True while heartbeats are fresh; declares the link lost (once) and commands LAND when they are not."""
        last = self.telemetry.last_heartbeat_wall
        if last is None or self._clock() - last > self.lost_link_s:
            if not self._lost:
                self._lost = True
                self._fire_failsafe()
            return False
        return True

    def link_lost(self) -> bool:
        return self._lost

    @property
    def failsafe_fired(self) -> bool:
        return self._failsafe_fired

    def _fire_failsafe(self) -> None:
        self._failsafe_fired = True
        self.land()
        if self.on_link_lost is not None:
            self.on_link_lost()

    # --- commands ---------------------------------------------------------------------
    def set_mode(self, mode: str, timeout_s: float = 5.0) -> bool:
        if mode not in COPTER_MODES:
            raise LinkError(f"unknown Copter mode {mode!r}")
        self.commands.append(f"mode {mode}")
        if mode in self.refuse_modes:
            return False
        self.modes.append(mode)
        self.telemetry.mode = mode
        self.telemetry.mode_history.append((self._clock(), mode))
        return True

    def arm(self, timeout_s: float = 10.0) -> bool:
        self.commands.append("arm")
        self.telemetry.armed = True
        return True

    def disarm(self, timeout_s: float = 10.0, force: bool = False) -> bool:
        self.commands.append("disarm")
        self.telemetry.armed = False
        return True

    def takeoff(self, alt_m: float, timeout_s: float = 5.0) -> bool:
        self.commands.append(f"takeoff {alt_m:g}")
        return True

    def rc_override(self, channels: Sequence[int | None]) -> None:
        self.commands.append(f"rc {list(channels)}")

    def send_velocity(self, setpoint: Setpoint) -> Setpoint:
        now = self._clock()
        dt = None if self._last_sent_t is None else now - self._last_sent_t
        bounded = bound_setpoint(setpoint, self.limits, self._last_sent, dt)
        self.sent.append(bounded)
        self._last_sent, self._last_sent_t = bounded, now
        return bounded

    def land(self) -> bool:
        return self.set_mode("LAND")


class MavlinkLink:
    """pymavlink-backed link to an ArduPilot autopilot (SITL or hardware) with the ``Link`` interface.

    Threads: one sends our heartbeat at 1 Hz; one receives and updates ``telemetry``; both stop on ``close()``.
    All sends go through one lock (pymavlink's sequence counter is not thread-safe). The lost-link timer runs on
    the wall clock: ``check_link()`` runs after every received message and from the heartbeat thread, so the
    failsafe fires even when nothing arrives.
    """

    def __init__(self, address: str, limits: Limits, *, lost_link_s: float = 3.0, source_system: int = 254, source_component: int = 191,
                 on_link_lost: Callable[[], None] | None = None, stream_rate_hz: int = 4) -> None:
        self.address = address
        self.limits = limits
        self.lost_link_s = lost_link_s
        self.source_system = source_system
        self.source_component = source_component  # 191 = MAV_COMP_ID_ONBOARD_COMPUTER
        self.on_link_lost = on_link_lost
        self.stream_rate_hz = stream_rate_hz
        self.telemetry = Telemetry()
        self._conn: Any = None
        self._mav: Any = None
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._acks: dict[int, Any] = {}
        self._params: dict[str, float] = {}
        self._param_event = threading.Condition(self._lock)
        self._lost = False
        self._failsafe_fired = False
        self._last_sent: Setpoint | None = None
        self._last_sent_t: float | None = None
        self.heartbeat_s: float | None = None
        self.autopilot_version: str | None = None

    # --- lifecycle -------------------------------------------------------------------
    def connect(self, timeout_s: float = 60.0) -> float:
        """Open the connection, wait for the autopilot's first heartbeat and start the threads. Returns the wall seconds it took."""
        from pymavlink import mavutil  # lazy: FakeLink users need no pymavlink

        t0 = time.monotonic()
        self._conn = mavutil.mavlink_connection(self.address, source_system=self.source_system, source_component=self.source_component, autoreconnect=False)
        self._mav = self._conn.mav
        hb = self._conn.wait_heartbeat(timeout=timeout_s)
        if hb is None:
            raise LinkError(f"no heartbeat from {self.address} within {timeout_s:.0f} s")
        self.heartbeat_s = time.monotonic() - t0
        self._handle(hb)
        self._stop.clear()
        for target in (self._heartbeat_loop, self._receive_loop):
            th = threading.Thread(target=target, name=target.__name__, daemon=True)
            th.start()
            self._threads.append(th)
        self.request_streams(self.stream_rate_hz)
        return self.heartbeat_s

    def close(self) -> None:
        self._stop.set()
        for th in self._threads:
            th.join(timeout=2.0)
        self._threads.clear()
        if self._conn is not None:
            with contextlib.suppress(Exception):
                self._conn.close()
            self._conn = None

    @property
    def target_system(self) -> int:
        return self._conn.target_system if self._conn is not None else 1

    @property
    def target_component(self) -> int:
        return self._conn.target_component if self._conn is not None else 1

    def _send(self, fn: Callable[..., Any], *args: Any) -> None:
        with self._send_lock:
            fn(*args)

    # --- threads ---------------------------------------------------------------------------
    def _heartbeat_loop(self) -> None:
        from pymavlink import mavutil

        while not self._stop.is_set():
            with contextlib.suppress(Exception):
                self._send(self._mav.heartbeat_send, mavutil.mavlink.MAV_TYPE_ONBOARD_CONTROLLER, mavutil.mavlink.MAV_AUTOPILOT_INVALID, 0, 0, 0)
            self.check_link()
            self._stop.wait(1.0)

    def _receive_loop(self) -> None:
        while not self._stop.is_set():
            try:
                msg = self._conn.recv_match(blocking=True, timeout=0.5)
            except Exception:
                msg = None
            if msg is not None:
                self._handle(msg)
            self.check_link()

    def _handle(self, msg: Any) -> None:
        t = msg.get_type()
        tele = self.telemetry
        with self._lock:
            if t == "HEARTBEAT":
                if msg.type in (6, 18):  # GCS and onboard-controller heartbeats are peers, not the autopilot
                    return
                tele.last_heartbeat_wall = time.monotonic()
                tele.heartbeat_count += 1
                tele.armed = bool(msg.base_mode & MAV_MODE_FLAG_SAFETY_ARMED)
                mode = MODE_NAMES.get(msg.custom_mode, str(msg.custom_mode))
                if mode != tele.mode:
                    tele.mode = mode
                    tele.mode_history.append((tele.sim_time_s or 0.0, mode))
                self._lost = False
            elif t == "GLOBAL_POSITION_INT":
                tele.rel_alt_m = msg.relative_alt / 1000.0
                tele.alt_amsl_m = msg.alt / 1000.0
                tele.lat_deg, tele.lon_deg = msg.lat / 1e7, msg.lon / 1e7
                tele.vel_ned_ms = (msg.vx / 100.0, msg.vy / 100.0, msg.vz / 100.0)
                tele.sim_time_s = msg.time_boot_ms / 1000.0
            elif t == "LOCAL_POSITION_NED":
                tele.pos_ned_m = (msg.x, msg.y, msg.z)
                tele.sim_time_s = msg.time_boot_ms / 1000.0
            elif t == "VFR_HUD":
                tele.throttle_pct = float(msg.throttle)
                tele.climb_ms = float(msg.climb)
            elif t == "RANGEFINDER":
                tele.rangefinder_m = float(msg.distance)
            elif t == "RC_CHANNELS":
                tele.rc_channels_us = tuple(getattr(msg, f"chan{i}_raw") for i in range(1, 9))
            elif t == "SYS_STATUS":
                tele.battery_v = msg.voltage_battery / 1000.0 if msg.voltage_battery != 0xFFFF else None
                tele.battery_a = msg.current_battery / 100.0 if msg.current_battery != -1 else None
                if msg.battery_remaining != -1:
                    tele.battery_remaining_pct = float(msg.battery_remaining)
                tele.prearm_ok = bool(msg.onboard_control_sensors_health & MAV_SYS_STATUS_PREARM_CHECK) if (msg.onboard_control_sensors_enabled & MAV_SYS_STATUS_PREARM_CHECK) else None
            elif t == "BATTERY_STATUS":
                if msg.current_consumed != -1:
                    tele.battery_consumed_mah = float(msg.current_consumed)
                if msg.battery_remaining != -1:
                    tele.battery_remaining_pct = float(msg.battery_remaining)
            elif t == "GPS_RAW_INT":
                tele.gps_fix = msg.fix_type
            elif t == "EKF_STATUS_REPORT":
                tele.ekf_flags = msg.flags
            elif t == "EXTENDED_SYS_STATE":
                tele.landed_state = msg.landed_state
            elif t == "SYSTEM_TIME":
                tele.sim_time_s = msg.time_boot_ms / 1000.0
            elif t == "STATUSTEXT":
                tele.statustexts.append((tele.sim_time_s or 0.0, msg.text))
            elif t == "COMMAND_ACK":
                self._acks[msg.command] = msg
            elif t == "PARAM_VALUE":
                self._params[msg.param_id] = float(msg.param_value)
                self._param_event.notify_all()
            elif t == "AUTOPILOT_VERSION":
                v = msg.flight_sw_version
                self.autopilot_version = f"{(v >> 24) & 0xFF}.{(v >> 16) & 0xFF}.{(v >> 8) & 0xFF}"

    # --- heartbeat / failsafe -------------------------------------------------------------------
    def check_link(self) -> bool:
        """True while the autopilot's heartbeat is fresh; on first expiry declares the link lost, commands LAND and calls the callback."""
        last = self.telemetry.last_heartbeat_wall
        if last is None or time.monotonic() - last > self.lost_link_s:
            if not self._lost:
                self._lost = True
                self._failsafe_fired = True
                with contextlib.suppress(Exception):  # best effort: the command is queued for when the link comes back
                    self._send_mode("LAND")
                if self.on_link_lost is not None:
                    self.on_link_lost()
            return False
        return True

    def link_lost(self) -> bool:
        return self._lost

    @property
    def failsafe_fired(self) -> bool:
        return self._failsafe_fired

    # --- streams / params ----------------------------------------------------------------------
    def request_streams(self, rate_hz: int) -> None:
        from pymavlink import mavutil

        self._send(self._mav.request_data_stream_send, self.target_system, self.target_component, mavutil.mavlink.MAV_DATA_STREAM_ALL, rate_hz, 1)
        for msg_id in (mavutil.mavlink.MAVLINK_MSG_ID_BATTERY_STATUS, mavutil.mavlink.MAVLINK_MSG_ID_EXTENDED_SYS_STATE, mavutil.mavlink.MAVLINK_MSG_ID_EKF_STATUS_REPORT,
                       mavutil.mavlink.MAVLINK_MSG_ID_RANGEFINDER, mavutil.mavlink.MAVLINK_MSG_ID_RC_CHANNELS):
            self._send(self._mav.command_long_send, self.target_system, self.target_component, mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL, 0, msg_id, int(1e6 / rate_hz), 0, 0, 0, 0, 0)
        self._send(self._mav.command_long_send, self.target_system, self.target_component, mavutil.mavlink.MAV_CMD_REQUEST_AUTOPILOT_CAPABILITIES, 0, 1, 0, 0, 0, 0, 0, 0)

    def get_param(self, name: str, timeout_s: float = 3.0) -> float:
        """Read one parameter's current (in-memory) value; raises LinkError when the autopilot does not answer."""
        with self._lock:
            self._params.pop(name, None)
        self._send(self._mav.param_request_read_send, self.target_system, self.target_component, name.encode("ascii"), -1)
        deadline = time.monotonic() + timeout_s
        with self._param_event:
            while name not in self._params:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise LinkError(f"no PARAM_VALUE for {name} within {timeout_s} s")
                self._param_event.wait(remaining)
            return self._params[name]

    def set_param(self, name: str, value: float, timeout_s: float = 3.0) -> float:
        from pymavlink import mavutil

        with self._lock:
            self._params.pop(name, None)
        self._send(self._mav.param_set_send, self.target_system, self.target_component, name.encode("ascii"), float(value), mavutil.mavlink.MAV_PARAM_TYPE_REAL32)
        return self.get_param(name, timeout_s)

    # --- commands -----------------------------------------------------------------------------------
    def _command(self, command: int, *params: float, timeout_s: float = 5.0) -> Any:
        """Send COMMAND_LONG and wait for its COMMAND_ACK; returns the ack (result 0 = accepted) or None on timeout."""
        with self._lock:
            self._acks.pop(command, None)
        p = list(params) + [0.0] * (7 - len(params))
        self._send(self._mav.command_long_send, self.target_system, self.target_component, command, 0, *p)
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            with self._lock:
                ack = self._acks.get(command)
            if ack is not None:
                return ack
            time.sleep(0.02)
        return None

    def _send_mode(self, mode: str) -> None:
        from pymavlink import mavutil

        self._send(self._mav.command_long_send, self.target_system, self.target_component, mavutil.mavlink.MAV_CMD_DO_SET_MODE, 0,
                   mavutil.mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, COPTER_MODES[mode], 0, 0, 0, 0, 0)

    def set_mode(self, mode: str, timeout_s: float = 5.0) -> bool:
        from pymavlink import mavutil

        if mode not in COPTER_MODES:
            raise LinkError(f"unknown Copter mode {mode!r}")
        ack = self._command(mavutil.mavlink.MAV_CMD_DO_SET_MODE, mavutil.mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, COPTER_MODES[mode], timeout_s=timeout_s)
        return ack is not None and ack.result == 0

    def arm(self, timeout_s: float = 10.0) -> bool:
        from pymavlink import mavutil

        ack = self._command(mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM, 1, 0, timeout_s=timeout_s)
        if ack is None or ack.result != 0:
            return False
        return self.wait_for(lambda t: t.armed, timeout_s)

    def disarm(self, timeout_s: float = 10.0, force: bool = False) -> bool:
        from pymavlink import mavutil

        ack = self._command(mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM, 0, 21196 if force else 0, timeout_s=timeout_s)
        if ack is None or ack.result != 0:
            return False
        return self.wait_for(lambda t: not t.armed, timeout_s)

    def takeoff(self, alt_m: float, timeout_s: float = 5.0) -> bool:
        from pymavlink import mavutil

        ack = self._command(mavutil.mavlink.MAV_CMD_NAV_TAKEOFF, 0, 0, 0, float("nan"), 0, 0, alt_m, timeout_s=timeout_s)
        return ack is not None and ack.result == 0

    def land(self) -> bool:
        return self.set_mode("LAND")

    def rc_override(self, channels: Sequence[int | None]) -> None:
        """RC_CHANNELS_OVERRIDE for channels 1..8 (None = leave the channel to the radio). ArduPilot honours overrides only from
        SYSID_MYGCS (255), so this is for a harness acting as the GCS, not for the companion in flight."""
        vals = [65535 if c is None else int(c) for c in list(channels)[:8]] + [65535] * (8 - min(8, len(channels)))
        self._send(self._mav.rc_channels_override_send, self.target_system, self.target_component, *vals)

    def send_velocity(self, setpoint: Setpoint) -> Setpoint:
        """Send a bounded velocity setpoint (SET_POSITION_TARGET_LOCAL_NED: velocity, optional yaw rate). Returns what was sent."""
        now = time.monotonic()
        dt = None if self._last_sent_t is None else now - self._last_sent_t
        sp = bound_setpoint(setpoint, self.limits, self._last_sent, dt)
        # type_mask bits: 1,2,4 position ignored; 8,16,32 velocity used; 64,128,256 accel ignored; 512 force; 1024 yaw ignored; 2048 yaw-rate ignored unless given
        mask = 1 | 2 | 4 | 64 | 128 | 256 | 1024 | (0 if sp.yaw_rate_rads is not None else 2048)
        frame = MAV_FRAME_BODY_OFFSET_NED if sp.body_frame else MAV_FRAME_LOCAL_NED
        self._send(self._mav.set_position_target_local_ned_send, int((self.telemetry.sim_time_s or 0.0) * 1000) & 0xFFFFFFFF, self.target_system,
                   self.target_component, frame, mask, 0, 0, 0, sp.vx, sp.vy, sp.vz, 0, 0, 0, 0, sp.yaw_rate_rads or 0.0)
        self._last_sent, self._last_sent_t = sp, now
        return sp

    # --- waiting -----------------------------------------------------------------------------------------
    def wait_for(self, predicate: Callable[[Telemetry], bool], timeout_s: float, poll_s: float = 0.05) -> bool:
        """Poll the telemetry until ``predicate`` holds or the wall timeout passes."""
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            with self._lock:
                ok = predicate(self.telemetry)
            if ok:
                return True
            time.sleep(poll_s)
        with self._lock:
            return predicate(self.telemetry)

    def wait_sim_seconds(self, seconds: float, speedup: float, margin_s: float = 15.0) -> bool:
        """Wait ``seconds`` of simulated time (time_boot_ms based) with a wall guard of 3x the expected wall time plus a margin."""
        if self.telemetry.sim_time_s is None and not self.wait_for(lambda t: t.sim_time_s is not None, margin_s):
            return False
        start = self.telemetry.sim_time_s or 0.0
        return self.wait_for(lambda t: t.sim_time_s is not None and t.sim_time_s - start >= seconds, seconds / max(speedup, 0.1) * 3 + margin_s)

    def statustexts_matching(self, needle: str) -> list[str]:
        with self._lock:
            return [s for _, s in self.telemetry.statustexts if needle.lower() in s.lower()]
