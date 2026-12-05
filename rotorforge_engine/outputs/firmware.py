"""Firmware parameter sets generated from the build: ArduPilot or PX4 for cargo and autonomy, Betaflight for training.

Values come from the parts chosen (cell count, capacity, rotor count, protocol, the flight controller's motor
resources) and the policy (reserve). Anything that needs a bench measurement (ESC calibration, compass, PID tune) is
listed as a step, not invented. The engine picks the firmware (`Build.firmware`): ArduPilot by default for cargo and
autonomy, PX4 when the flight controller supports PX4 but not ArduPilot (OUT-021), Betaflight for training.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from ..catalog.store import Catalogue
from ..electrical import cell_window
from ..policy import Policy
from ..schema import Battery, Build, ControlSystem, RequirementSet

PX4_AIRFRAMES = {4: 4001, 6: 6001}  # SYS_AUTOSTART: Generic Quadcopter X, Generic Hexarotor X


CHEMISTRIES: tuple[str, ...] = ("lihv", "liion", "semisolid", "life", "lipo")  # 'lihv' before 'lipo': no chemistry's word holds another's


@dataclass(frozen=True)
class PackSettings:
    """The pack figures every firmware's battery settings read (OUT-025), each with where it came from (`sources`)."""

    cells: int
    capacity_mah: int  # the bank: one pack's capacity times the packs in parallel; 0 when nothing states it
    full_cell_v: float
    empty_cell_v: float
    low_cell_v: float  # the build's loaded landing cell voltage at its reserve: the low-voltage failsafe
    reserve_pct: float  # the derived landing reserve the low-capacity warning sits at
    sources: dict[str, str] = field(default_factory=dict)


def pack_settings(build: Build, req: RequirementSet, cat: Catalogue | None = None, policy: Policy | None = None) -> PackSettings:
    """The battery settings of a build from its own pack: the bank's capacity from the battery record (else the battery line's
    stated capacity) times the packs in parallel; the full and empty cell voltages from the record, else the chemistry's OCV curve
    at full and empty charge (the policy's `ocv_per_cell`, the chemistry the record or the battery line names); the low voltage at
    the build's loaded landing cell voltage; the reserve the build derived (`margins.derived`, else the request's). Assumes the build
    carries a performance and a battery line."""
    pol = policy or Policy()
    p = build.performance
    line = next((pt for pt in build.parts if pt.role == "battery"), None)
    packs = max(1, int(line.quantity or 1) // max(p.packs_series, 1)) if line is not None else 1  # the strings in parallel: batteries in series add no capacity
    rec = cat.components.get(line.component_id) if (cat is not None and line is not None) else None
    bat = rec if isinstance(rec, Battery) else None
    src: dict[str, str] = {}
    chem: str
    if bat is not None:
        capacity = round(bat.capacity_mah) * packs
        src["capacity_mah"] = f"the battery record's capacity_mah x {packs} pack{'s' if packs > 1 else ''} in parallel ({bat.name})"
        chem = bat.chemistry
    else:
        m = re.search(r"(\d+) mAh", (line.why or "") if line is not None else "")
        capacity = int(m.group(1)) * packs if m else 0
        src["capacity_mah"] = (f"the battery line's stated capacity x {packs} pack{'s' if packs > 1 else ''} in parallel" if m
                               else "not stated: the battery line names no capacity")
        words = ((line.why or "") + " " + (line.name or "")).lower() if line is not None else ""
        chem = next((c for c in CHEMISTRIES if c in words.replace("li-ion", "liion")), "lipo")  # the line's own word, else LiPo
    empty, full, window_src = cell_window(chem, bat.v_min_per_cell if bat is not None else None, bat.v_max_per_cell if bat is not None else None, pol)
    src.update(window_src)  # the same window every supply proof reads (electrical.cell_window, ENG-151)
    src["low_cell_v"] = "the build's loaded landing cell voltage at its reserve (Performance.landing_cell_v)"
    derived = build.margins.derived if build.margins is not None else {}
    asked = req.reserve_pct if req.reserve_pct is not None else pol.reserve_pct_default
    reserve = float(derived["reserve_pct"]) if "reserve_pct" in derived else float(asked)
    src["reserve_pct"] = ("the build's derived landing reserve (margins.derived)" if "reserve_pct" in derived
                          else "the request's reserve_pct" if req.reserve_pct is not None else "the policy's reserve_pct_default")
    return PackSettings(p.cells, capacity, full, empty, float(p.landing_cell_v), reserve, src)


def _capacity_mah(build: Build) -> int:
    """The bank's capacity as the battery line states it (`pack_settings` without the catalogue)."""
    line = next((pt for pt in build.parts if pt.role == "battery"), None)
    m = re.search(r"(\d+) mAh", (line.why or "") if line is not None else "")
    return int(m.group(1)) * max(1, int(line.quantity or 1)) if (m and line is not None) else 0


def _hover_seed(build: Build, policy: Policy | None = None) -> float:
    """The hover throttle seed: the hover fraction of derated thrust times the build's own thrust derate (its margin profile's,
    `margins.values`, else the policy's), held inside 0.15 to 0.6 as ArduPilot's MOT_THST_HOVER range."""
    pol = policy or Policy()
    values = build.margins.values if build.margins is not None else {}
    derate = float(values.get("thrust_derate", pol.thrust_derate))
    return round(min(0.6, max(0.15, build.performance.hover_throttle_fraction * derate)), 2)


def _rangefinder(build: Build, cat: Catalogue | None):
    if cat is None:
        return None
    pt = next((x for x in build.parts if x.role == "rangefinder"), None)
    return cat.components.get(pt.component_id) if pt is not None else None


def lean_angle_max_cdeg(twr_derated: float, fraction: float) -> int:
    """ANGLE_MAX in centidegrees: `fraction` (the policy's angle_max_tilt_fraction) of the tilt at which the derated thrust just holds
    level flight (cos(tilt) = 1 / TWR), inside ArduPilot's 10-80 degree range."""
    tilt = math.degrees(math.acos(min(1.0, 1.0 / max(twr_derated, 1.0001))))
    return int(min(8000, max(1000, round(tilt * fraction * 100))))


def ardupilot_params(build: Build, req: RequirementSet, cat: Catalogue | None = None, policy: Policy | None = None) -> dict[str, float | int | str]:
    """ArduPilot parameter seeds from the build. The battery settings are the pack's own (`pack_settings`): the bank's capacity, the
    low-voltage failsafe at the loaded landing cell voltage, the critical one and MOT_BAT_VOLT_MIN at the empty cell, MOT_BAT_VOLT_MAX
    at the full cell, the low-capacity warning at the derived reserve. A GPS autopilot build returns to launch on a lost radio, a
    lost ground station or a low battery and enables the geofence. With the catalogue, the rangefinder's range sets RNGFND1_MAX
    (the flow-navigation height ceiling is 0.7 x that - 1 m); the cruise speed sets WPNAV_SPEED; the derated thrust margin and the
    policy's angle_max_tilt_fraction set ANGLE_MAX (SITL harness findings, docs/SERVICE.md)."""
    pol = policy or Policy()
    p = build.performance
    ps = pack_settings(build, req, cat, pol)
    cells, capacity = ps.cells, ps.capacity_mah
    params: dict[str, float | int | str] = {
        "FRAME_CLASS": 2 if p.rotors == 6 else 1,  # 1 quad, 2 hexa
        "FRAME_TYPE": 1,  # X
        "BATT_MONITOR": 4,  # analog voltage and current
        "BATT_CAPACITY": capacity,
        "BATT_LOW_VOLT": round(cells * ps.low_cell_v, 2),
        "BATT_CRT_VOLT": round(cells * ps.empty_cell_v, 2),
        "BATT_LOW_MAH": round(capacity * ps.reserve_pct / 100.0) if capacity else 0,
        "BATT_FS_LOW_ACT": 1,  # land
        "BATT_FS_CRT_ACT": 1,  # land
        "MOT_PWM_TYPE": 0,  # normal PWM for heavy-lift ESCs; set 6 (DShot600) for FPV-class stacks
        "MOT_BAT_VOLT_MAX": round(cells * ps.full_cell_v, 2),
        "MOT_BAT_VOLT_MIN": round(cells * ps.empty_cell_v, 2),
        "MOT_THST_HOVER": _hover_seed(build, pol),  # seed; learned in flight with MOT_HOVER_LEARN
        "MOT_HOVER_LEARN": 2,
        "FS_THR_ENABLE": 3 if req.control_system in (ControlSystem.FIBRE_HUMAN, ControlSystem.FIBRE_AI_GROUND) else 1,  # 3 = land (no GPS: never RTL)
        "FS_GCS_ENABLE": 0,
        "ARMING_CHECK": 1,
        "PILOT_THR_BHV": 0,
    }
    if req.control_system == ControlSystem.GPS_AUTOPILOT:
        params.update({
            "FS_THR_ENABLE": 1,  # radio failsafe: return to launch on GPS
            "FS_GCS_ENABLE": 1,  # ground-station heartbeat lost: return to launch
            # low battery: return to launch while the reserve lasts; on a tether the ground power has failed and the pack is the
            # reserve that lands the aircraft where it hangs
            "BATT_FS_LOW_ACT": 1 if req.tethered() else 2,
            "FENCE_ENABLE": 1,  # the geofence the operator draws before the first mission
            "FENCE_ACTION": 1,  # return to launch, else land
            "RTL_ALT": 3000,  # cm; set above the site's obstacles before flying
        })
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
            # metres (Copter 4.6+ names); the flow-navigation ceiling is 0.7 x this - 1 m. No minimum is written: the record states none,
            # so ArduPilot's own default stands until the bench sets the sensor's
            params["RNGFND1_MAX"] = float(rf.range_m)
    params["WPNAV_SPEED"] = round(p.cruise_speed_kmh / 3.6 * 100)  # cm/s; ArduPilot's default 1000 would cap the cruise leg
    params["ANGLE_MAX"] = lean_angle_max_cdeg(p.twr_derated, pol.angle_max_tilt_fraction)
    if p.rotors == 6:
        params["MOT_YAW_HEADROOM"] = 200
    return params


def px4_params(build: Build, req: RequirementSet, cat: Catalogue | None = None, policy: Policy | None = None) -> dict[str, float | int | str]:
    """PX4 parameters for a flight controller that runs PX4 (OUT-021). Seed values: the airframe, the pack's own battery settings
    (`pack_settings`: the bank's capacity, the full and empty cell, the critical threshold at the derived reserve), hover throttle,
    speed limits and the failsafe actions (land, never return-to-launch without GPS); the bench sets the rest."""
    pol = policy or Policy()
    p = build.performance
    ps = pack_settings(build, req, cat, pol)
    reserve = ps.reserve_pct / 100.0
    params: dict[str, float | int | str] = {
        "SYS_AUTOSTART": PX4_AIRFRAMES.get(p.rotors, 4001),
        "BAT1_N_CELLS": ps.cells,
        "BAT1_CAPACITY": ps.capacity_mah,
        "BAT1_V_CHARGED": round(ps.full_cell_v, 2),
        "BAT1_V_EMPTY": round(ps.empty_cell_v, 2),
        "BAT1_V_LOAD_DROP": 0.3,
        "BAT_LOW_THR": round(min(0.9, reserve + 0.05), 2),
        "BAT_CRIT_THR": round(reserve, 2),
        "BAT_EMERGEN_THR": round(max(0.03, reserve - 0.05), 2),
        "COM_LOW_BAT_ACT": 3,  # land
        "MPC_THR_HOVER": _hover_seed(build, pol),
        "MPC_XY_VEL_MAX": round(p.cruise_speed_kmh / 3.6, 1),
        "MPC_XY_CRUISE": round(p.cruise_speed_kmh / 3.6, 1),
        "COM_RC_LOSS_T": 0.5,
        "NAV_RCL_ACT": 2 if req.control_system == ControlSystem.GPS_AUTOPILOT else 3,  # RC loss: return on GPS, else land
        # datalink loss: land when the companion is the pilot, return to launch on GPS, nothing otherwise
        "NAV_DLL_ACT": 3 if req.control_system == ControlSystem.AUTONOMOUS_ONBOARD else (2 if req.control_system == ControlSystem.GPS_AUTOPILOT else 0),
        "COM_ARM_WO_GPS": 0 if req.carries_gps() else 1,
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


def firmware_params(build: Build, req: RequirementSet, cat: Catalogue | None = None, policy: Policy | None = None) -> dict:
    """The parameter set that matches `Build.firmware`: ArduPilot or PX4 as a dict, Betaflight as CLI lines."""
    fw = build.firmware or "ardupilot"
    if fw == "betaflight":
        return {"firmware": fw, "params": None, "cli": betaflight_cli(build, req, cat, policy), "bench_steps": bench_steps(build, req)}
    if fw == "px4":
        return {"firmware": fw, "params": px4_params(build, req, cat, policy), "cli": None, "bench_steps": bench_steps(build, req)}
    return {"firmware": fw, "params": ardupilot_params(build, req, cat, policy), "cli": None, "bench_steps": bench_steps(build, req)}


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


def betaflight_cli(build: Build, req: RequirementSet, cat: Catalogue | None = None, policy: Policy | None = None) -> list[str]:
    """Betaflight CLI: the pack's own cell voltages (`pack_settings`: minimum at the empty cell, warning at the loaded landing cell,
    maximum at the full cell), protocol, failsafe, the serial receiver the receiver's output protocol names (`serialrx_line`), the
    mixer for the rotor count and, when the flight controller's unified target pins are in the catalogue (CAT-016), the
    `resource MOTOR n PIN` mapping for every rotor (OUT-022)."""
    p = build.performance
    ps = pack_settings(build, req, cat, policy)
    lines = [
        "# Rotorforge generated Betaflight settings - verify on the bench, then save",
        f"set vbat_min_cell_voltage = {round(ps.empty_cell_v * 100)}",
        f"set vbat_warning_cell_voltage = {round(ps.low_cell_v * 100)}",
        f"set vbat_max_cell_voltage = {round(ps.full_cell_v * 100)}",
        "set motor_pwm_protocol = DSHOT600",
        "set dshot_bidir = ON",
        "set failsafe_procedure = DROP" if not req.carries_gps() else "set failsafe_procedure = GPS-RESCUE",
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
    roles = {pt.role: pt for pt in build.parts}  # the power layout the wiring list names (wiring.power_layout): a board, a harness, one ESC board
    separate = "pdb" in roles or "powertrain" in roles or ("esc" in roles and roles["esc"].quantity > 1)
    steps = [
        "Fit motors to arms; dress wires before anything else.",
        "Mount the power distribution and run the pack leads first." if separate else "Solder the ESC pads and the battery lead first.",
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
    if req.control_system == ControlSystem.GPS_AUTOPILOT:
        steps.insert(5, "Calibrate the compass and the accelerometer, wait for a GPS fix, then confirm on the ground that a radio failsafe switches to return-to-launch (props off).")
    return steps
