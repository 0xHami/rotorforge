"""Wiring list derived from the parts' own interfaces (connectors, protocols, rails)."""
from __future__ import annotations

from dataclasses import dataclass

from ..electrical import connector_for_current, wire_awg_for_current
from ..policy import Policy
from ..schema import Build, ControlSystem, RequirementSet


@dataclass
class Wire:
    n: int
    frm: str
    to: str
    carries: str
    gauge: str
    note: str


def wiring(build: Build, req: RequirementSet, policy: Policy) -> list[Wire]:
    p = build.performance
    roles = {pt.role: pt for pt in build.parts}
    rows: list[Wire] = []
    big = p.rotors > 4 or p.cells >= 8
    i_hover = p.hover_current_a
    i_peak = i_hover * 3.0
    main_awg = wire_awg_for_current(max(i_hover * policy.connector_cont_margin, i_peak / policy.connector_peak_factor), policy)
    conn = roles["battery"].why.split("plug")[0] if "battery" in roles and roles["battery"].why and "plug" in roles["battery"].why else connector_for_current(i_hover * policy.connector_cont_margin, policy)
    n = 1

    def add(frm, to, carries, gauge, note=""):
        nonlocal n
        rows.append(Wire(n, frm, to, carries, gauge, note))
        n += 1

    add("Battery pack", "Power distribution board" if big else "ESC pack pads", f"{p.cells}S pack voltage, {conn}", f"{main_awg} AWG",
        "smoke stopper here on first power-up" + ("; keep both leads equal length" if big else ""))
    if big:
        add("Power distribution board", f"each of {p.rotors} ESCs", "pack voltage", f"{wire_awg_for_current(i_peak / p.rotors, policy)} AWG", "equal-length runs so the current shares")
        add("Each ESC", "its motor", "three phase", "bullet or solder", "swap any two phases to reverse direction")
        add("PDB 5 V / 12 V BEC", "flight controller and avionics", "regulated rails", "22 AWG", "the flight controller never takes raw pack voltage on a 12S build")
    else:
        add("ESC", f"{p.rotors} motors", "three phase", "motor leads", "swap any two phases to reverse direction")
        add("ESC", "flight controller", "regulated 5 V / 9 V and current sense", "ribbon or 24 AWG", "")
    add("Flight controller", "each ESC signal", "DShot or PWM signal + shared ground", "signal wire", "one per rotor")
    if "receiver" in roles:
        add("Flight controller UART", "receiver", "CRSF", "26 AWG", "telemetry back on the same pair")
    if "vtx" in roles:
        add("Flight controller / BEC", "video transmitter", "power and video", "26 AWG", "direct from the pack only if the VTX is rated for it")
    if "camera" in roles and "vtx" in roles:
        add("Camera", "video transmitter", "video", "26 AWG", "short run, away from the pack leads")
    if "fibre_kit" in roles:
        add("Camera", "fibre airborne unit", "video (CVBS/HDMI)", "26 AWG", "the kit's video input must match the camera")
        add("Fibre airborne unit", "flight controller UART or receiver port", "SBUS/CRSF control", "26 AWG", "configure the FC input protocol to the kit's output")
        add("BEC 12 V", "fibre airborne unit", "regulated supply", "22 AWG", "its own rail, not the flight controller BEC")
    if "compute" in roles:
        add("BEC / dedicated regulator", "onboard computer", "regulated supply at its input range", "20 AWG", "own regulator rated with headroom; a computer brown-out must not touch the flight supply")
        add("Onboard computer UART/USB", "flight controller TELEM port", "MAVLink2", "26 AWG", "this is the link that lets software command the aircraft")
        for cam in ("cam_down", "cam_fwd"):
            if cam in roles:
                add(roles[cam].name, "onboard computer CSI/USB", "camera data", "ribbon", "rigid, vibration-isolated mount")
        for s in ("rangefinder", "optical_flow"):
            if s in roles:
                add(roles[s].name, "flight controller UART/I2C", "sensor data", "26 AWG", "mount facing down, clear of the props' wash")
    if "release" in roles:
        add("Flight controller servo output or BEC", "cargo release servo", "PWM signal + 5-7.4 V", "22 AWG", "rated above the cargo; test under load")
    if "gps" in roles:
        add("Flight controller UART + I2C", "GPS/compass", "NMEA/UBX + I2C", "26 AWG", "compass away from pack leads")
    return rows
