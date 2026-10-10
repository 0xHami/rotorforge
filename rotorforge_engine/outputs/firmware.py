"""Firmware parameter sets generated from the build: ArduPilot for cargo/autonomy, Betaflight for training.

Values come from the parts chosen (cell count, capacity, rotor count, protocol) and the
policy (reserve). Anything that needs a bench measurement (ESC calibration, compass,
PID tune) is listed as a step, not invented.
"""
from __future__ import annotations

from ..schema import Build, ControlSystem, RequirementSet


def ardupilot_params(build: Build, req: RequirementSet) -> dict[str, float | int | str]:
    p = build.performance
    cells = p.cells
    cap_mah = next((pt for pt in build.parts if pt.role == "battery"), None)
    capacity = 0
    if cap_mah and cap_mah.why:
        import re

        m = re.search(r"(\d+) mAh", cap_mah.why)
        capacity = int(m.group(1)) if m else 0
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
        "MOT_THST_HOVER": round(min(0.6, max(0.15, p.hover_throttle_fraction * 0.7)), 2),  # seed; learned in flight with MOT_HOVER_LEARN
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
        })
    if p.rotors == 6:
        params["MOT_YAW_HEADROOM"] = 200
    return params


def betaflight_cli(build: Build, req: RequirementSet) -> list[str]:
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
        "set serialrx_provider = CRSF",
        f"# rotors: {p.rotors} ({'hexa needs mixer HEXX' if p.rotors == 6 else 'mixer QUADX'})",
        "mixer HEXX" if p.rotors == 6 else "mixer QUADX",
        "save",
    ]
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
