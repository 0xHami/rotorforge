"""Wiring list derived from the parts' own interfaces (connectors, protocols, rails).

Every run's gauge comes from the current that run actually carries (ENG-055): pack leads from
the hover draw with the connector margin and the full-throttle draw within the peak factor,
distribution and motor leads from the motor's full-throttle current, rails from the loads
they feed. Signal and video runs are fixed small gauges.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..catalog.store import Catalogue
from ..electrical import connector_for_current, wire_awg_for_current
from ..policy import Policy
from ..schema import Build, RequirementSet


@dataclass
class Wire:
    n: int
    frm: str
    to: str
    carries: str
    gauge: str
    note: str
    current_a: float | None = None  # the continuous current this run was sized for


def _awg(current_a: float, policy: Policy) -> str:
    return f"{wire_awg_for_current(current_a, policy)} AWG"


def wiring(build: Build, req: RequirementSet, policy: Policy, cat: Catalogue | None = None) -> list[Wire]:
    """Wiring rows for a build. With a catalogue the rail runs are sized from the components' published draw;
    without one they fall back to the small-signal gauge and say so."""
    p = build.performance
    roles = {pt.role: pt for pt in build.parts}
    rows: list[Wire] = []
    big = p.rotors > 4 or p.cells >= 8
    i_hover = p.hover_current_a
    i_motor_max = p.motor_max_current_a or (i_hover / max(p.rotors, 1)) / max(p.hover_throttle_fraction, 0.2)
    motor_note = "" if p.motor_max_current_a else "; motor maximum current not in catalogue: estimated from the hover fraction"
    i_full_total = i_motor_max * p.rotors + max(0.0, i_hover - (i_hover * 0.95))  # motors at full throttle plus the continuous loads
    i_pack_sizing = max(i_hover * policy.connector_cont_margin, i_full_total / policy.connector_peak_factor)
    main_awg = _awg(i_pack_sizing, policy)
    conn = connector_for_current(i_hover * policy.connector_cont_margin, policy)
    bat_part = roles.get("battery")
    if cat is not None and bat_part is not None and bat_part.component_id in cat.components:
        conn = getattr(cat.get(bat_part.component_id), "connector", None) or conn
    n = 1

    def add(frm, to, carries, gauge, note="", current=None):
        nonlocal n
        rows.append(Wire(n, frm, to, carries, gauge, note, current))
        n += 1

    add("Battery pack", "Power distribution board" if big else "ESC pack pads", f"{p.cells}S pack voltage, {conn}", main_awg,
        f"sized for {i_hover:.0f} A hover x {policy.connector_cont_margin:g} and {i_full_total:.0f} A full throttle / {policy.connector_peak_factor:g}; smoke stopper here on first power-up"
        + ("; keep both leads equal length" if big else "") + motor_note, i_pack_sizing)
    if big:
        add("Power distribution board", f"each of {p.rotors} ESCs", "pack voltage", _awg(i_motor_max, policy), f"one motor's full-throttle current ({i_motor_max:.0f} A) per run; equal-length runs so the current shares", i_motor_max)
        add("Each ESC", "its motor", "three phase", _awg(i_motor_max, policy), "phase leads carry the motor's full current; swap any two phases to reverse direction", i_motor_max)
        add("PDB 5 V / 12 V BEC", "flight controller and avionics", "regulated rails", "22 AWG", "the flight controller never takes raw pack voltage on a 12S build")
    else:
        add("ESC", f"{p.rotors} motors", "three phase", _awg(i_motor_max, policy), f"motor leads at {i_motor_max:.0f} A full throttle; swap any two phases to reverse direction", i_motor_max)
        add("ESC", "flight controller", "regulated 5 V / 9 V and current sense", "ribbon or 24 AWG", "")
    add("Flight controller", "each ESC signal", "DShot or PWM signal + shared ground", "signal wire", "one per rotor")
    if "receiver" in roles:
        add("Flight controller UART", "receiver", "CRSF", "26 AWG", "telemetry back on the same pair")
    for vtx_role, cam_role in (("vtx", "camera"), ("dev_vtx", "dev_camera")):
        if vtx_role in roles:
            add("Flight controller / BEC", roles[vtx_role].name, "power and video", "26 AWG", "direct from the pack only if the VTX is rated for it")
        if cam_role in roles and vtx_role in roles:
            add(roles[cam_role].name, roles[vtx_role].name, "video", "26 AWG", "short run, away from the pack leads")
    if "fibre_kit" in roles:
        add("Camera", "fibre airborne unit", "video (CVBS/HDMI)", "26 AWG", "the kit's video input must match the camera")
        add("Fibre airborne unit", "flight controller UART or receiver port", "SBUS/CRSF control", "26 AWG", "configure the FC input protocol to the kit's output")
        add("BEC 12 V", "fibre airborne unit", "regulated supply", "22 AWG", "its own rail, not the flight controller BEC")
    if "compute" in roles:
        reg = roles.get("regulator_compute")
        cur, gauge, src_note = None, "20 AWG", "regulator current not in catalogue"
        if cat is not None and roles["compute"].component_id in cat.components:
            comp = cat.get(roles["compute"].component_id)
            pw = getattr(comp, "power_w_max", None) or getattr(comp, "power_w_typ", None) or 0.0
            v_out = getattr(cat.get(reg.component_id), "output_v", None) if (reg is not None and reg.component_id in cat.components) else None
            v = v_out or getattr(comp, "input_v_min", None) or 12.0
            cur = pw / v * (1.0 + policy.bec_headroom)
            gauge = _awg(cur, policy)
            src_note = f"{pw:g} W at {v:g} V with {policy.bec_headroom*100:.0f} % headroom"
        add(reg.name if reg is not None else "BEC / dedicated regulator", "onboard computer", "regulated supply at its input range", gauge,
            f"{src_note}; a computer brown-out must not touch the flight supply", cur)
        add("Onboard computer UART/USB", "flight controller TELEM port", "MAVLink2", "26 AWG", "this is the link that lets software command the aircraft")
        for cam in ("cam_down", "cam_fwd"):
            if cam in roles:
                add(roles[cam].name, "onboard computer CSI/USB", "camera data", "ribbon", "rigid, vibration-isolated mount")
        for s in ("rangefinder", "optical_flow"):
            if s in roles:
                add(roles[s].name, "flight controller UART/I2C", "sensor data", "26 AWG", "mount facing down, clear of the props' wash")
    for role, part in roles.items():
        if role.startswith("regulator_") and role != "regulator_compute":
            add("Pack voltage", part.name, f"input for {role.removeprefix('regulator_')}", "22 AWG", "regulator input from the PDB or pack pads")
    if "release" in roles:
        add("Flight controller servo output or BEC", "cargo release servo", "PWM signal + 5-7.4 V", "22 AWG", "rated above the cargo; test under load")
    if "gps" in roles:
        add("Flight controller UART + I2C", "GPS/compass", "NMEA/UBX + I2C", "26 AWG", f"compass at least {policy.compass_standoff_mm:g} mm from pack leads")
    return rows
