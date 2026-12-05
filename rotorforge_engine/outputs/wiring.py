"""Wiring list derived from the parts' own interfaces (connectors, protocols, rails).

Every run's gauge comes from the current that run actually carries (ENG-055): pack leads from
the hover draw with the connector margin and the pack's full-throttle draw within the peak
factor, distribution and motor leads from the motor's full-throttle current (where nothing gives
it, the ESC's continuous rating per channel), rails from the loads they feed. A run whose current
nothing gives is unverified and its gauge reads n/a. Signal and video runs are fixed small gauges.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..assembly import assemble, firmware_for, lists_firmware
from ..catalog.store import Catalogue
from ..electrical import conductor_words, connector_for_current, firmware_name, gps_port
from ..physics import air_density, stand_thrust
from ..policy import Policy
from ..schema import ESC, AirUnit, Build, Camera, FlightController, RequirementSet, Stack, camera_output, takes_camera

# the full-throttle figures the wiring and the workshop read from a build (`live_build` supplies one a stored build lacks)
LIVE_FIGURES = ("motor_max_current_a", "motor_max_current_source", "pack_full_throttle_current_a", "stand_thrust_g")


@dataclass
class Wire:
    n: int
    frm: str
    to: str
    carries: str
    gauge: str
    note: str
    current_a: float | None = None  # the continuous current this run was sized for


def _awg(current_a: float | None, policy: Policy) -> str:
    return "n/a" if current_a is None else conductor_words(current_a, policy)  # parallel runs past the thickest single wire (ENG-158)


def esc_record(build: Build, cat: Catalogue | None) -> ESC | None:
    """The catalogue record of the build's ESC: its standalone ESC, its stack's or its integrated powertrain's; None without a
    catalogue or with the record gone from it."""
    if cat is None:
        return None
    roles = {pt.role: pt for pt in build.parts}
    for role in ("esc", "stack", "powertrain"):
        pt = roles.get(role)
        if pt is not None and pt.component_id in cat.components:
            comp = cat.get(pt.component_id)
            esc = comp if role == "esc" else getattr(comp, "esc", None)
            return esc if isinstance(esc, ESC) else None
    return None


def pack_lead_current(i_hover: float, i_full: float, policy: Policy) -> float:
    """The current a pack lead is sized for: the larger of the hover current x policy connector_cont_margin (continuous) and the
    pack's full-throttle current / policy connector_peak_factor (a burst within the lead's momentary limit)."""
    return max(i_hover * policy.connector_cont_margin, i_full / policy.connector_peak_factor)


def live_build(build: Build, req: RequirementSet, policy: Policy, cat: Catalogue | None) -> Build:
    """The build with the full-throttle figures the wiring and the workshop read (LIVE_FIGURES: the motor's full-throttle current for the
    ratings and its source, the pack's full-throttle current, the thrust on the stand). A figure the build carries is read as it is.
    One it does not carry (a build stored before the figure existed, or one nothing gave it) is computed again where the catalogue
    still holds the stored selection: the selection assembled on the catalogue, the request and the request's effective policy, as
    the engine assembles it (`assembly.assemble`, `physics.stand_thrust`); so is a motor current stored without its source, which an
    earlier rule computed. Else, and where the assembly gives none either, it stays absent and the run or line that reads it is
    unverified."""
    p = build.performance
    missing = [k for k in LIVE_FIGURES if getattr(p, k) is None]
    if "motor_max_current_source" in missing and "motor_max_current_a" not in missing:
        missing.append("motor_max_current_a")  # a current stored without its source came from an earlier rule: computed again with it
    if not missing or cat is None or build.selection is None:
        return build
    from ..engine import Engine  # the engine assembles the stored selection (`Engine._selection_from`)

    eng = Engine(cat, policy)
    try:
        sel = eng._selection_from(dict(build.selection), {})
        asm = assemble(cat, sel, req, eng.effective_policy(req), air_density(req.altitude_m, req.temperature_c))
    except (KeyError, ValueError):  # a stored part the catalogue no longer holds, or one without a mass the build counts (MissingFigure)
        return build
    rated = asm.rating is not None and asm.rating.current_a is not None
    live = {"motor_max_current_a": asm.rating.current_a if asm.rating is not None else None,
            "motor_max_current_source": asm.rating.source if rated and asm.rating is not None else None,
            "pack_full_throttle_current_a": asm.pack_current.current_a if asm.pack_current is not None else None,
            "stand_thrust_g": stand_thrust(asm.aircraft.rotor, asm.aircraft.pack).thrust_g}
    update = {k: live[k] for k in missing if live[k] is not None}
    if "motor_max_current_a" in missing and live["motor_max_current_a"] is None and p.motor_max_current_a is not None:
        update["motor_max_current_a"] = None  # the stored figure without its source is not read where nothing gives one today
    return build.model_copy(update={"performance": p.model_copy(update=update)}) if update else build


def power_layout(build: Build) -> tuple[str, int]:
    """How the build's ESCs meet the pack, and the ESC units it carries: 'board' (a power distribution board is among its parts),
    'harness' (separate ESC units and no board: their runs are spliced to the pack leads in the workshop) or 'single' (one ESC
    board, a 4-in-1 or a stack, fed on its own pack pads). An integrated powertrain counts one ESC per rotor."""
    roles = {pt.role: pt for pt in build.parts}
    if "powertrain" in roles:
        units = build.performance.rotors
    elif "esc" in roles:
        units = max(1, round(roles["esc"].quantity))
    else:
        units = 1  # a stack
    if "pdb" in roles:
        return "board", units
    return ("harness", units) if units > 1 else ("single", 1)


def wiring(build: Build, req: RequirementSet, policy: Policy, cat: Catalogue | None = None) -> list[Wire]:
    """Wiring rows for a build. With a catalogue the rail runs are sized from the components' published draw;
    without one they fall back to the small-signal gauge and say so.

    The full-throttle runs read the build's figures (`live_build` supplies one a stored build lacks). The motor leads and the
    distribution runs carry the motor's full-throttle current (Performance.motor_max_current_a, an upper estimate at full charge);
    where a part-throttle lower limit holds it (no upper estimate), the larger of that limit and the ESC's continuous rating per
    channel; where nothing gives it, the ESC's continuous rating per channel from its catalogue record, the most the ESC is rated to
    deliver to one motor, which the note says; else they are unverified and read n/a. The pack leads carry the larger of the hover current x
    connector_cont_margin and the pack's full-throttle current (Performance.pack_full_throttle_current_a: every rotor at that current
    and the continuous loads) / connector_peak_factor; unverified without it."""
    build = live_build(build, req, policy, cat)
    p = build.performance
    roles = {pt.role: pt for pt in build.parts}
    rows: list[Wire] = []
    layout, esc_units = power_layout(build)
    i_hover = p.hover_current_a
    esc = esc_record(build, cat)
    i_motor: float | None
    lead = ""  # where the motor's full-throttle current is not known, what the leads carry instead
    per_motor: str | None  # what one motor's runs carry, in words; None: unverified
    if p.motor_max_current_a and p.motor_max_current_source == "part_throttle":  # a lower limit, no upper estimate (performance.rating_current)
        if esc is not None:
            i_motor = max(p.motor_max_current_a, esc.cont_current_a)
            lead = (f"the larger of the {p.motor_max_current_a:.0f} A lower limit a point measured below full throttle sets and the {esc.name}'s "
                    f"{esc.cont_current_a:g} A continuous rating per channel")
            per_motor = f"{lead} (nothing gives an upper estimate of the motor's full-throttle current)"
        else:  # a lower limit alone sizes no lead
            i_motor, per_motor = None, None
    elif p.motor_max_current_a:  # on the build's own propeller at full charge, an upper estimate (performance.rating_current, PHY-012)
        i_motor = p.motor_max_current_a
        per_motor = f"{i_motor:.0f} A full throttle"
    elif esc is not None:
        i_motor = esc.cont_current_a
        lead = f"the {esc.name}'s {i_motor:g} A continuous rating per channel"
        per_motor = (f"{lead}, the most it is rated to deliver to one motor (no full-throttle current on this propeller: no figure measured at full "
                     "throttle on it states one, no coefficient model, no motor rating)")
    else:
        i_motor, per_motor = None, None
    unverified = (f"unverified: at least {p.motor_max_current_a:.0f} A, a lower limit a point measured below full throttle sets, and no ESC record to "
                  "bound it" if p.motor_max_current_a and p.motor_max_current_source == "part_throttle" else
                  "unverified: no full-throttle current on this propeller and no ESC record to bound it")
    i_full = p.pack_full_throttle_current_a
    i_pack_sizing = None if i_full is None else pack_lead_current(i_hover, i_full, policy)
    main_awg = _awg(i_pack_sizing, policy)
    if i_full is not None:
        at_esc = lead or "the ESC's continuous rating per channel"  # the build's own figure where the record is not in the catalogue
        pack_note = (f"sized for {i_hover:.0f} A hover x {policy.connector_cont_margin:g} and {i_full:.0f} A full throttle / {policy.connector_peak_factor:g}"
                     + ("" if p.motor_max_current_a and p.motor_max_current_source != "part_throttle" else f", every motor at {at_esc}"))
    else:
        pack_note = (f"unverified: no full-throttle pack current (the build carries none and the catalogue does not hold its selection); the hover "
                     f"alone needs {_awg(i_hover * policy.connector_cont_margin, policy)} for {i_hover * policy.connector_cont_margin:.0f} A")
    conn = connector_for_current(i_hover * policy.connector_cont_margin, policy)
    bat_part = roles.get("battery")
    if cat is not None and bat_part is not None and bat_part.component_id in cat.components:
        conn = getattr(cat.get(bat_part.component_id), "connector", None) or conn
    n = 1

    def add(frm, to, carries, gauge, note="", current=None):
        nonlocal n
        rows.append(Wire(n, frm, to, carries, gauge, note, current))
        n += 1

    series = max(p.packs_series, 1)
    string_words = f" ({series} x {p.cells // series}S in series)" if series > 1 else ""
    hub = {"board": "Power distribution board", "harness": "Power distribution harness"}.get(layout)  # where separate ESCs meet the pack
    add("Battery pack", hub or "ESC pack pads", f"{p.cells}S pack voltage{string_words}, {conn}", main_awg,
        f"{pack_note}; smoke stopper here on first power-up" + ("; keep both leads equal length" if hub else ""), i_pack_sizing)
    if series > 1:  # batteries in series: each link joins one battery's positive to the next one's negative and carries the pack current
        add("Battery positive", "next battery negative", f"series link, {conn}", main_awg,
            f"{series - 1} link{'s' if series > 2 else ''} join the {series} batteries end to end into the {p.cells}S pack; never join two batteries of "
            "the string in parallel, and charge each on its own", i_pack_sizing)
    if hub:
        per_unit = max(1, round(p.rotors / esc_units))  # the motors one ESC unit drives: its run carries them all
        i_run = None if i_motor is None else i_motor * per_unit
        add(hub, f"each of {esc_units} ESCs", "pack voltage", _awg(i_run, policy),
            (f"one motor's full-throttle current per run, {per_motor}" if per_motor and per_unit == 1 else
             f"{per_unit} motors' full-throttle current per run, each {per_motor}" if per_motor else f"each run {unverified}")
            + "; equal-length runs so the current shares"
            + ("" if layout == "board" else "; the runs are spliced to the pack leads in the workshop (no board in the catalogue carries the current): "
               "solder and sleeve each joint, or bolt the lugs to a bus bar"), i_run)
        add("Each ESC", "its motor", "three phase", _awg(i_motor, policy),
            (f"phase leads carry the motor's full current, {per_motor}" if per_motor else f"phase leads {unverified}") + "; swap any two phases to reverse direction",
            i_motor)
        if layout == "board":
            add("PDB 5 V / 12 V BEC", "flight controller and avionics", "regulated rails", "22 AWG", "the flight controller never takes raw pack voltage on a 12S build")
        else:
            add("Regulated outputs (the checks name each load's supply)", "flight controller and avionics", "regulated rails", "22 AWG",
                "the flight controller never takes raw pack voltage unless its record states that range")
    else:
        add("ESC", f"{p.rotors} motors", "three phase", _awg(i_motor, policy),
            (f"motor leads at {per_motor}" if per_motor else f"motor leads {unverified}") + "; swap any two phases to reverse direction", i_motor)
        add("ESC", "flight controller", "regulated 5 V / 9 V and current sense", "ribbon or 24 AWG", "")
    add("Flight controller", "each ESC signal", "DShot or PWM signal + shared ground", "signal wire", "one per rotor")
    known = cat.components if cat is not None else {}
    if "receiver" in roles:  # the RC output the receiver prints; a closed link's air unit included (ENG-142)
        rx = known.get(roles["receiver"].component_id)
        out = getattr(rx, "output_protocol", None)
        add("Flight controller UART", "receiver", out or "RC signal (output protocol not in catalogue)", "26 AWG",
            "telemetry back on the same pair" if (out or "").upper() == "CRSF" else "")
        camera_part = known.get(roles["camera"].component_id) if "camera" in roles else None
        if isinstance(rx, AirUnit) and isinstance(camera_part, Camera) and not {"vtx", "fibre_kit"} & set(roles) and takes_camera(rx.video_in, camera_part):
            add(camera_part.name, "receiver", f"{camera_output(camera_part)} video to the air unit's input", "signal cable",
                f"the closed link {rx.closed_link} carries it to the handset")
    on_board = set((build.selection or {}).get("integrated", []))  # ENG-140: roles the stack's own parts fill, wired on the board by its maker
    for vtx_role, cam_role in (("vtx", "camera"), ("dev_vtx", "dev_camera")):
        if vtx_role in roles:
            add("Flight controller / BEC", roles[vtx_role].name, "power and video", "26 AWG", "direct from the pack only if the VTX is rated for it")
        if cam_role in roles and vtx_role in roles:
            add(roles[cam_role].name, roles[vtx_role].name, "video", "26 AWG", "short run, away from the pack leads")
        elif cam_role in roles and vtx_role in on_board and "stack" in roles:
            add(roles[cam_role].name, roles["stack"].name, "video", "26 AWG", "the camera input of the video transmitter on the stack; short run, away from the pack leads")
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
    if "gps" in roles:  # ENG-141: wired by the port its interface takes on this controller and firmware, as the GPS proof judges it
        gps = known.get(roles["gps"].component_id)
        board = next((known.get(roles[r].component_id) for r in ("flight_controller", "stack") if r in roles), None)
        fc = board.fc if isinstance(board, Stack) else board
        iface = getattr(gps, "interface", None)
        controller = fc if isinstance(fc, FlightController) else None
        firmware = firmware_for(req, controller, p.rotors)
        port, verdict, why = gps_port(iface, getattr(fc, "uarts", None), getattr(fc, "can_ports", None), firmware, lists_firmware(controller))
        compass = getattr(gps, "has_compass", None)
        note = f"compass at least {policy.compass_standoff_mm:g} mm from pack leads" + ("" if verdict == "ok" else f"; the port is not proved ({why})")
        if port == "UART":
            add("Flight controller UART" + (" + I2C" if compass else ""), "GPS/compass", "NMEA/UBX" + (" + I2C compass" if compass else ""), "26 AWG",
                note + ("" if compass is not None else "; add the I2C pair if the unit carries a compass"))
        elif port == "CAN":
            add("Flight controller CAN port", "GPS/compass", "CAN bus", "26 AWG", note + f"; enable the {firmware_name(firmware)} CAN driver for the GPS")
        else:
            add("Flight controller", "GPS/compass", f"GPS interface {iface or 'n/a'}", "26 AWG", note + "; check the GPS and controller manuals before wiring")
    return rows


def wiring_svg(rows: list[Wire], width_px: int = 960) -> str:
    """A wiring diagram (OUT-020): every node once, in the order it first appears, left to right by role (pack and power on the
    left, the flight controller in the middle, loads on the right); one line per run, labelled with its number, what it
    carries and the gauge the current sized. Every wiring row appears as text, so the drawing is also the list."""
    import html as _html

    names: list[str] = []
    for w in rows:
        for nm in (w.frm, w.to):
            if nm not in names:
                names.append(nm)
    def column(nm: str) -> int:
        n = nm.lower()
        if "battery" in n or "pack" in n or "distribution" in n or "pdb" in n or "bec" in n or "regulator" in n:
            return 0
        if "esc" in n or "motor" in n or "stack" in n:
            return 1
        if "flight controller" in n:
            return 2
        return 3
    cols: dict[int, list[str]] = {0: [], 1: [], 2: [], 3: []}
    for nm in names:
        cols[column(nm)].append(nm)
    box_w, box_h, gap_y, top = 190, 34, 18, 60
    positions: dict[str, tuple[float, float]] = {}
    col_x = {c: 20 + c * (width_px - 40 - box_w) / 3 for c in range(4)}
    height = top + max(len(v) for v in cols.values()) * (box_h + gap_y) + 40 + len(rows) * 0  # nodes
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width_px}" height="{height + 20 * len(rows) + 40}" font-family="system-ui, sans-serif" font-size="11" data-runs="{len(rows)}">',
           '<rect width="100%" height="100%" fill="#fbfbfd"/>', '<text x="16" y="24" font-size="15" font-weight="600">Rotorforge wiring diagram</text>',
           f'<text x="16" y="42" fill="#555">{len(rows)} runs; gauge from the current each run carries (ENG-055)</text>']
    for c, items in cols.items():
        for i, nm in enumerate(items):
            x, y = col_x[c], top + i * (box_h + gap_y)
            positions[nm] = (x, y)
            out.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{box_w}" height="{box_h}" rx="6" fill="#eef2f7" stroke="#334"/>')
            out.append(f'<text x="{x + 8:.0f}" y="{y + 21:.0f}" class="node">{_html.escape(nm[:34])}</text>')
    for w in rows:
        (x1, y1), (x2, y2) = positions[w.frm], positions[w.to]
        sx, sy = x1 + box_w, y1 + box_h / 2
        ex, ey = x2, y2 + box_h / 2
        if x2 < x1:  # a run flowing right to left: leave from the left edge
            sx, ex = x1, x2 + box_w
        out.append(f'<path d="M {sx:.0f} {sy:.0f} C {(sx + ex) / 2:.0f} {sy:.0f}, {(sx + ex) / 2:.0f} {ey:.0f}, {ex:.0f} {ey:.0f}" fill="none" stroke="#1f6f8b" stroke-width="1.4"/>')
        out.append(f'<text x="{(sx + ex) / 2:.0f}" y="{(sy + ey) / 2 - 4:.0f}" text-anchor="middle" fill="#1f6f8b" class="run">#{w.n} {_html.escape(w.gauge)}</text>')
    y = height
    out.append(f'<text x="16" y="{y:.0f}" font-weight="600">Runs</text>')
    for i, w in enumerate(rows):
        out.append(f'<text x="16" y="{y + 18 + i * 20:.0f}" class="row" data-run="{w.n}">{_html.escape(f"#{w.n} {w.frm} to {w.to}: {w.carries}, {w.gauge}" + (f" ({w.note})" if w.note else ""))[:220]}</text>')
    out.append("</svg>")
    return "\n".join(out)
