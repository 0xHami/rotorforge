"""Firmware parameter sets generated from the build: ArduPilot or PX4 for cargo and autonomy, Betaflight for training.

Values come from the parts chosen (cell count, capacity, rotor count, protocol, the flight controller's motor
resources) and the policy (reserve). Anything that needs a bench measurement (ESC calibration, compass, PID tune) is
listed as a step, not invented. The engine picks the firmware (`Build.firmware`): ArduPilot by default for cargo and
autonomy, PX4 when the flight controller supports PX4 but not ArduPilot (OUT-021), Betaflight for training.
"""
from __future__ import annotations

import math
import re

from ..catalog.store import Catalogue
from ..schema import Build, ControlSystem, RequirementSet

PX4_AIRFRAMES = {4: 4001, 6: 6001}  # SYS_AUTOSTART: Generic Quadcopter X, Generic Hexarotor X


def _capacity_mah(build: Build) -> int:
    """The capacity the battery monitor counts down from: one pack's mAh (as the battery line states it) times the packs flown in
    parallel (the line's quantity), so two 10000 mAh packs are 20000 mAh; 0 when the line states no capacity."""
    bat = next((pt for pt in build.parts if pt.role == "battery"), None)
    if bat and bat.why:
        m = re.search(r"(\d+) mAh", bat.why)
        if m:
            return int(m.group(1)) * max(1, int(bat.quantity or 1))
    return 0


def _hover_seed(build: Build) -> float:
    return round(min(0.6, max(0.15, build.performance.hover_throttle_fraction * 0.7)), 2)


def _rangefinder(build: Build, cat: Catalogue | None):
    if cat is None:
        return None
    pt = next((x for x in build.parts if x.role == "rangefinder"), None)
    return cat.components.get(pt.component_id) if pt is not None else None


def lean_angle_max_cdeg(twr_derated: float, fraction: float = 0.8) -> int:
    """ANGLE_MAX in centidegrees: 80 % of the tilt at which the derated thrust just holds level flight (cos(tilt) = 1 / TWR), inside ArduPilot's 10-80 degree range."""
    tilt = math.degrees(math.acos(min(1.0, 1.0 / max(twr_derated, 1.0001))))
    return int(min(8000, max(1000, round(tilt * fraction * 100))))


def ardupilot_params(build: Build, req: RequirementSet, cat: Catalogue | None = None) -> dict[str, float | int | str]:
    """ArduPilot parameter seeds from the build. With the catalogue, the rangefinder's range sets RNGFND1_MAX (the flow-navigation
    height ceiling is 0.7 x that - 1 m); the cruise speed sets WPNAV_SPEED; the derated thrust margin sets ANGLE_MAX (SITL harness
    findings, docs/SERVICE.md)."""
    p = build.performance
    cells = p.cells
    capacity = _capacity_mah(build)
    params: dict[str, float | int | str] = {
        "FRAME_CLASS": 2 if p.rotors == 6 else 1,  # 1 quad, 2 hexa
        "FRAME_TYPE": 1,  # X
        "BATT_MONITOR": 4,  # analog voltage and current
        "BATT_CAPACITY": capacity,
        "BATT_LOW_VOLT": round(cells * 3.5, 1),
        "BATT_CRT_VOLT": round(cells * 3.4, 1),
        "BATT_LOW_MAH": int(capacity * req.reserve_pct / 100.0) if capacity else 0,
        "BATT_FS_LOW_ACT": 1,  # land
        "BATT_FS_CRT_ACT": 1,  # land
        "MOT_PWM_TYPE": 0,  # normal PWM for heavy-lift ESCs; set 6 (DShot600) for FPV-class stacks
        "MOT_BAT_VOLT_MAX": round(cells * 4.2, 1),
        "MOT_BAT_VOLT_MIN": round(cells * 3.3, 1),
        "MOT_THST_HOVER": _hover_seed(build),  # seed; learned in flight with MOT_HOVER_LEARN
        "MOT_HOVER_LEARN": 2,
        "FS_THR_ENABLE": 3 if req.control_system in (ControlSystem.FIBRE_HUMAN, ControlSystem.FIBRE_AI_GROUND) else 1,  # 3 = land (no GPS: never RTL)
        "FS_GCS_ENABLE": 0,
        "ARMING_CHECK": 1,
        "PILOT_THR_BHV": 0,
    }
    if req.control_system == ControlSystem.AUTONOMOUS_ONBOARD:
        params.update({
            "SERIAL1_PROTOCOL": 2,  # MAVLink2 to the companion computer
            "SERIAL1_BAUD": 921,
            "EK3_SRC1_POSXY": 0,  # no GPS
            "EK3_SRC1_VELXY": 5,  # optical flow
            "EK3_SRC1_POSZ": 1,  # baro
            "EK3_SRC1_VELZ": 0,
            "EK3_SRC1_YAW": 1,  # compass (or 6 = external nav when VIO is fused)
            "RNGFND1_TYPE": 20,  # Benewake-class serial lidar; change to the chosen sensor's type
            "FLOW_TYPE": 1,  # set to the chosen optical-flow sensor's type
            "GUID_OPTIONS": 0,
            "FS_GCS_ENABLE": 5,  # land when the companion computer's heartbeat stops: on an onboard-autonomy build the companion is the GCS
        })
        rf = _rangefinder(build, cat)
        if rf is not None and getattr(rf, "range_m", None):
            params["RNGFND1_MAX"] = float(rf.range_m)  # metres (Copter 4.6+ names); the flow-navigation ceiling is 0.7 x this - 1 m
            params["RNGFND1_MIN"] = 0.05
    params["WPNAV_SPEED"] = round(p.cruise_speed_kmh / 3.6 * 100)  # cm/s; ArduPilot's default 1000 would cap the cruise leg
    params["ANGLE_MAX"] = lean_angle_max_cdeg(p.twr_derated)
    if p.rotors == 6:
        params["MOT_YAW_HEADROOM"] = 200
    return params


def px4_params(build: Build, req: RequirementSet) -> dict[str, float | int | str]:
    """PX4 parameters for a flight controller that runs PX4 (OUT-021). Seed values: the airframe, battery, hover
    throttle, speed limits and the failsafe actions (land, never return-to-launch without GPS); the bench sets the rest."""
    p = build.performance
    cells = p.cells
    capacity = _capacity_mah(build)
    reserve = req.reserve_pct / 100.0
    params: dict[str, float | int | str] = {
        "SYS_AUTOSTART": PX4_AIRFRAMES.get(p.rotors, 4001),
        "BAT1_N_CELLS": cells,
        "BAT1_CAPACITY": capacity,
        "BAT1_V_CHARGED": 4.05,
        "BAT1_V_EMPTY": 3.5,
        "BAT1_V_LOAD_DROP": 0.3,
        "BAT_LOW_THR": round(min(0.9, reserve + 0.05), 2),
        "BAT_CRIT_THR": round(reserve, 2),
        "BAT_EMERGEN_THR": round(max(0.03, reserve - 0.05), 2),
        "COM_LOW_BAT_ACT": 3,  # land
        "MPC_THR_HOVER": _hover_seed(build),
        "MPC_XY_VEL_MAX": round(p.cruise_speed_kmh / 3.6, 1),
        "MPC_XY_CRUISE": round(p.cruise_speed_kmh / 3.6, 1),
        "COM_RC_LOSS_T": 0.5,
        "NAV_RCL_ACT": 3,  # land on RC loss
        "NAV_DLL_ACT": 0 if req.control_system != ControlSystem.AUTONOMOUS_ONBOARD else 3,  # datalink loss: land when the companion is the pilot
        "COM_ARM_WO_GPS": 0 if req.needs_gps else 1,
    }
    if req.control_system == ControlSystem.AUTONOMOUS_ONBOARD:
        params.update({
            "MAV_1_CONFIG": 102,  # TELEM2 to the companion computer
            "MAV_1_MODE": 2,  # Onboard
            "SER_TEL2_BAUD": 921600,
            "EKF2_GPS_CTRL": 0,  # no GPS
            "EKF2_OF_CTRL": 1,  # optical flow
            "EKF2_RNG_CTRL": 1,  # rangefinder
            "EKF2_HGT_REF": 0,  # barometer height reference
        })
    return params


def firmware_params(build: Build, req: RequirementSet, cat: Catalogue | None = None) -> dict:
    """The parameter set that matches `Build.firmware`: ArduPilot or PX4 as a dict, Betaflight as CLI lines."""
    fw = build.firmware or "ardupilot"
    if fw == "betaflight":
        return {"firmware": fw, "params": None, "cli": betaflight_cli(build, req, cat), "bench_steps": bench_steps(build, req)}
    if fw == "px4":
        return {"firmware": fw, "params": px4_params(build, req), "cli": None, "bench_steps": bench_steps(build, req)}
    return {"firmware": fw, "params": ardupilot_params(build, req, cat), "cli": None, "bench_steps": bench_steps(build, req)}


def _fc_record(build: Build, cat: Catalogue | None):
    if cat is None:
        return None
    roles = {pt.role: pt for pt in build.parts}
    for role in ("flight_controller", "stack"):
        pt = roles.get(role)
        if pt is not None and pt.component_id in cat.components:
            c = cat.components[pt.component_id]
            return getattr(c, "fc", c)
    return None


# Betaflight's `serialrx_provider` values (its CLI lookup table of serial receiver protocols)
SERIALRX_PROVIDERS = frozenset({"SPEK1024", "SPEK2048", "SBUS", "SUMD", "SUMH", "XB-B", "XB-B-RJ01", "IBUS", "JETIEXBUS", "CRSF", "SRXL", "CUSTOM",
                                "FPORT", "SRXL2", "GHST"})


def _receiver_record(build: Build, cat: Catalogue | None):
    """The receiver the build flies on: the separate part, else the stack's own receiver when the build takes the receiver from the
    board (`selection['integrated']`, ENG-140); None without the catalogue or a receiver."""
    if cat is None:
        return None
    roles = {pt.role: pt for pt in build.parts}
    if "receiver" in roles:
        return cat.components.get(roles["receiver"].component_id)
    if "receiver" in (build.selection or {}).get("integrated", []) and "stack" in roles:
        return getattr(cat.components.get(roles["stack"].component_id), "receiver", None)
    return None


def serialrx_line(build: Build, cat: Catalogue | None = None) -> str:
    """`set serialrx_provider` from the receiver's printed output protocol (`output_protocol`: CRSF, SBUS ..., spaces and dots
    aside, 'S.Bus' as SBUS); a comment line when the protocol is not in the catalogue or is no Betaflight serial receiver protocol,
    never an assumed one."""
    out = getattr(_receiver_record(build, cat), "output_protocol", None)
    if not out:
        return "# serialrx_provider: the receiver's output protocol is not in the catalogue; set it to the receiver's output on the bench"
    token = re.sub(r"[\s.]", "", out).upper()
    if token in SERIALRX_PROVIDERS:
        return f"set serialrx_provider = {token}"
    return f"# serialrx_provider: the receiver outputs {out}, which is no Betaflight serial receiver protocol; configure its input on the bench"


def betaflight_cli(build: Build, req: RequirementSet, cat: Catalogue | None = None) -> list[str]:
    """Betaflight CLI: voltages, protocol, failsafe, the serial receiver the receiver's output protocol names (`serialrx_line`), the
    mixer for the rotor count and, when the flight controller's unified target pins are in the catalogue (CAT-016), the
    `resource MOTOR n PIN` mapping for every rotor (OUT-022)."""
    p = build.performance
    cells = p.cells
    lines = [
        "# Rotorforge generated Betaflight settings - verify on the bench, then save",
        f"set vbat_min_cell_voltage = {int(3.3 * 100)}",
        f"set vbat_warning_cell_voltage = {int(3.5 * 100)}",
        f"set vbat_max_cell_voltage = {int(4.35 * 100) if cells and 'lihv' in (next((pt.why or '' for pt in build.parts if pt.role == 'battery'), '')) else int(4.2 * 100)}",
        "set motor_pwm_protocol = DSHOT600",
        "set dshot_bidir = ON",
        "set failsafe_procedure = DROP" if not req.needs_gps else "set failsafe_procedure = GPS-RESCUE",
        serialrx_line(build, cat),
        f"# rotors: {p.rotors} ({'hexa needs mixer HEXX' if p.rotors == 6 else 'mixer QUADX'})",
    ]
    fc = _fc_record(build, cat)
    pins = list(getattr(fc, "motor_pins", []) or []) if fc is not None else []
    if pins:
        for i in range(p.rotors):
            if i < len(pins):
                lines.append(f"resource MOTOR {i + 1} {pins[i]}")
        if len(pins) < p.rotors:
            lines.append(f"# the target exposes {len(pins)} motor resources; this build needs {p.rotors}")
    elif fc is not None:
        lines.append("# motor resources: the target's pins are not in the catalogue; keep the board's defaults")
    lines += ["mixer HEXX" if p.rotors == 6 else "mixer QUADX", "save"]
    return lines


def bench_steps(build: Build, req: RequirementSet) -> list[str]:
    big = build.performance.rotors > 4 or build.performance.cells >= 8
    steps = [
        "Fit motors to arms; dress wires before anything else.",
        "Mount the power distribution and run the pack leads first." if big else "Solder the ESC pads and the battery lead first.",
        "Flash and configure the flight controller on the bench, not in the airframe; load the generated parameters, then set the ESC protocol the chosen ESC supports.",
        "Calibrate ESCs (PWM ESCs) or confirm DShot; check motor order and direction with propellers OFF.",
        "Bind the link and confirm the failsafe action (land, never cut) before the propellers go on.",
        "First power-up through a smoke stopper, propellers off.",
        "Confirm the centre of gravity with the pack and (for cargo) the spool and a dummy load fitted.",
        "Verify thrust-to-weight on a scale before trusting the figure." if big else "Hover at low altitude first.",
        "Log the first flight; compare hover current with the engine's figure and record the result as measured data.",
    ]
    if req.control_system in (ControlSystem.FIBRE_HUMAN, ControlSystem.FIBRE_AI_GROUND):
        steps.insert(5, "Test the fibre link on the ground with the spool fitted; confirm the RF backup takes over when the fibre is disconnected.")
    if req.control_system == ControlSystem.AUTONOMOUS_ONBOARD:
        steps.insert(5, "Confirm MAVLink heartbeat from the companion computer and that GUIDED mode accepts a velocity setpoint on the bench (props off).")
    return steps
