"""Compatibility proofs: every interface compared field against field.

A missing figure yields UNVERIFIED, never a silent pass (CLAUDE.md rule 5). Interfaces 1-16 are
the milestone-1 set; 17-24 were added in the 03/04 round (tip Mach, CG, cargo bay and gear,
regulators, receiver-handset, goggles-video, charger-pack, GPS placement).
"""
from __future__ import annotations

import math

from ..assembly import Assembled
from ..electrical import (
    amps_words,
    assign_outputs,
    board_becs,
    board_outputs,
    connector_check,
    drives_can_gps,
    esc_check,
    firmware_name,
    gps_port,
    gps_uart_need,
    loads_of,
    motor_outputs_check,
    pack_discharge_check,
    pack_window,
    range_holds,
    range_words,
    sensor_port,
    uart_check,
)
from ..physics import FullThrottle, full_throttle, hover_state, speed_of_sound_ms, twr_voltage
from ..policy import Policy
from ..roles import role_words
from ..schema import (
    PDB,
    RECEIVER_MODELS,
    VTX,
    AirUnit,
    Camera,
    ComponentBase,
    ControlSystem,
    FibreKit,
    Motor,
    Proof,
    ProofState,
    Propeller,
    Receiver,
    Regulator,
    Release,
    RequirementSet,
    camera_output,
    closed_link_of,
    takes_camera,
)
from .links import link_proofs


def _norm(p: str) -> str:
    return p.lower().replace("×", "x").replace(" ", "").replace("mm", "")


def _p(interface: str, req: str, chosen: str, state: ProofState, result: str, margin: str | None = None) -> Proof:
    return Proof(interface=interface, requirement=req, chosen=chosen, state=state, result=result, margin=margin)


BOARD_PORT = "which port a part on the board uses is not in the catalogue"  # the serial ports proof's reason for a part on the board (ENG-140)


def _listed(names: list[str]) -> str:
    """'the A', 'the A and the B', 'the A, the B and the C'."""
    named = [f"the {n}" for n in names]
    return named[0] if len(named) == 1 else ", ".join(named[:-1]) + " and " + named[-1]


def _unverified(interface: str, req: str | None, chosen: str | None) -> Proof:
    return _p(interface, req or "not in catalogue", chosen or "not in catalogue", ProofState.UNVERIFIED,
              "Cannot verify", "a figure is missing from the catalogue; check by hand before ordering")


def prop_size_proofs(motor: Motor, prop: Propeller) -> list[Proof]:
    """The propeller's diameter against the motor's: inside the range the manufacturer states; up to a maximum stated alone (KDE's
    'Up to 8"'), with the smallest size the motor takes unverified and never failed; else a thrust table at this size; else
    unverified."""
    d = prop.diameter_in
    if motor.prop_min_in is not None and motor.prop_max_in is not None:
        ok = motor.prop_min_in - 1e-9 <= d <= motor.prop_max_in + 1e-9
        return [_p("Propeller size to motor", f"{d:g} in", f"motor rated {motor.prop_min_in:g}-{motor.prop_max_in:g} in",
                   ProofState.OK if ok else ProofState.FAIL, "Inside the manufacturer's range" if ok else "Outside the manufacturer's range")]
    if motor.prop_max_in is not None:
        ok = d <= motor.prop_max_in + 1e-9
        return [_p("Propeller size to motor", f"{d:g} in", f"motor rated up to {motor.prop_max_in:g} in",
                   ProofState.OK if ok else ProofState.FAIL, "Inside the manufacturer's maximum" if ok else "Above the manufacturer's maximum"),
                _unverified("Propeller size to motor, smallest", f"{d:g} in", None)]
    if any(abs(t.prop_diameter_in - d) < 0.15 for t in motor.thrust_tables):
        return [_p("Propeller size to motor", f"{d:g} in", "manufacturer thrust table exists at this size", ProofState.OK, "Published combination")]
    return [_unverified("Propeller size to motor", f"{d:g} in", None)]


def _systems_shown(g) -> set[str]:
    systems = {s.lower() for s in (getattr(g, "video_systems", None) or [])}
    if not systems and getattr(g, "protocol", None):
        systems = {g.protocol.lower()}
    return systems


def _closed_link_proof(rx: ComponentBase, radio: ComponentBase) -> Proof:
    """Receiver to radio handset when either names a closed link (ENG-142): OK when both name the same one; FAIL when the
    other names another closed link or speaks an open protocol, since a closed link pairs only with its own parts."""
    rx_link, radio_link = getattr(rx, "closed_link", None), getattr(radio, "closed_link", None)
    band = getattr(rx, "band_mhz", None)
    rx_text = f"air unit of the closed link {rx_link}" if rx_link else f"receiver {getattr(rx, 'protocol', None) or 'n/a'} {f'{band:g}' if band is not None else 'n/a'} MHz"
    radio_text = f"handset of the closed link {radio_link}" if radio_link else f"handset {getattr(radio, 'protocol', None) or 'n/a'}"
    same = closed_link_of(rx) is not None and closed_link_of(rx) == closed_link_of(radio)
    why = None if same else ("a closed link pairs only with a handset of its own link" if rx_link else "a closed link's handset pairs only with its own air unit")
    return _p("Receiver to radio handset", rx_text, radio_text, ProofState.OK if same else ProofState.FAIL,
              "Same closed link" if same else "Different links", why)


EK3_FLOW_MAX_DEFAULT_RAD_S = 2.5  # ArduPilot EKF3 default; ground speed under optical-flow navigation is limited to (EK3_FLOW_MAX - 1) x height


def flow_navigation_limits(rangefinder_range_m: float, ek3_flow_max: float = EK3_FLOW_MAX_DEFAULT_RAD_S) -> tuple[float, float]:
    """(height ceiling m, ground-speed ceiling m/s) ArduPilot's EKF3 imposes under optical-flow navigation: 0.7 x rangefinder range - 1 m,
    and (EK3_FLOW_MAX - 1) x that height (observed in the SITL harness, docs/SERVICE.md). Firmware behaviour, not a margin."""
    ceiling = max(0.0, 0.7 * rangefinder_range_m - 1.0)
    return ceiling, max(0.0, (ek3_flow_max - 1.0) * ceiling)


def flow_speed_proof(asm: Assembled, cruise_speed_ms: float) -> Proof | None:
    """ENG-139: an onboard-autonomy build that navigates on optical flow (an optical-flow sensor and no GPS) against EKF3's limit at
    its rangefinder's range: OK inside it, WARN above it naming the limit and what would allow the speed (the rangefinder range that
    raises the limit, or a GPS or visual-odometry velocity source), UNVERIFIED when no rangefinder range is in the catalogue. None
    for a build that does not navigate on flow."""
    av = asm.sel.avionics
    if "optical_flow" not in av or "gps" in av:
        return None
    rf = av.get("rangefinder")
    range_m = getattr(rf, "range_m", None) if rf is not None else None
    asked = f"cruise {cruise_speed_ms:.1f} m/s ({cruise_speed_ms * 3.6:.0f} km/h) under optical-flow navigation"
    if rf is None or not range_m:
        return _p("Optical-flow navigation speed", asked, f"{rf.name}: range not in the catalogue" if rf is not None else "no rangefinder in the build",
                  ProofState.UNVERIFIED, "Cannot verify", "the flow limit rests on the rangefinder's range, which the catalogue does not hold")
    ceiling, v_max = flow_navigation_limits(range_m)
    chosen = f"{rf.name}: {range_m:g} m range, so height up to {ceiling:.1f} m and ground speed up to {v_max:.1f} m/s"
    if cruise_speed_ms <= v_max + 1e-9:
        return _p("Optical-flow navigation speed", asked, chosen, ProofState.OK, "Inside the flow limit")
    need_m = (cruise_speed_ms / (EK3_FLOW_MAX_DEFAULT_RAD_S - 1.0) + 1.0) / 0.7
    return _p("Optical-flow navigation speed", asked, chosen, ProofState.WARN, "Cruise speed above the flow limit",
              f"flow-only navigation holds it to {v_max:.1f} m/s; reaching the cruise speed needs a rangefinder of at least {need_m:.1f} m range, "
              "or a GPS or visual-odometry velocity source")


def proofs(asm: Assembled, req: RequirementSet, policy: Policy, rho: float, tip_mach: tuple[float, str, float] | None = None,
           ft: FullThrottle | None = None, cruise_speed_ms: float | None = None) -> list[Proof]:
    """All interface proofs for an assembled candidate. `tip_mach` (mach, rpm source, the airspeed on the advancing tip: the
    full-throttle rpm at full charge and the cruise airspeed, PHY-029) and `ft`, the candidate's full-throttle point
    (`physics.full_throttle` at the policy voltage, PHY-012), are passed in when the caller already computed them (ENG-034);
    otherwise they are computed here from the rotor unit at the request's temperature."""
    if ft is None:
        ft = full_throttle(asm.aircraft, rho, twr_voltage(asm.aircraft, policy))
    sel = asm.sel
    motor, prop, bat = sel.motor_spec, sel.prop, sel.battery
    # the pack as the voltage proofs read it: batteries in series add their cells (DECISIONS.md section 9). `bat` stays the one
    # battery for what is true of each battery alone: its discharge rating, its connector, its bay and its charger
    string = sel.string_battery
    series_words = f" ({sel.packs_series} x {bat.cells}S in series)" if sel.packs_series > 1 else ""
    esc, fc = sel.esc_spec, sel.fc_spec
    out: list[Proof] = []

    # 1 motor bolt pattern to frame arms
    if sel.frame is not None:
        mp = {_norm(x) for x in motor.mount_patterns}
        fp = {_norm(x) for x in sel.frame.motor_mount_patterns}
        if mp and fp:
            ok = bool(mp & fp)
            out.append(_p("Motor to frame arm", f"motor pattern {', '.join(motor.mount_patterns)}",
                          f"frame pattern {', '.join(sel.frame.motor_mount_patterns)}",
                          ProofState.OK if ok else ProofState.FAIL, "Bolts line up" if ok else "Does not bolt on",
                          f"screw {motor.mount_screw}" if motor.mount_screw else None))
        else:
            out.append(_unverified("Motor to frame arm", ", ".join(motor.mount_patterns) or None, ", ".join(sel.frame.motor_mount_patterns) or None))
    else:
        out.append(_p("Motor to frame arm", f"motor pattern {', '.join(motor.mount_patterns) or 'unknown'}",
                      "frame to be specified", ProofState.WARN, "Frame spec carries the motor pattern",
                      "no catalogue frame; the frame spec lists this pattern as a requirement"))

    # 2 propeller mount to motor
    if prop.mount is not None and motor.prop_mount is not None:
        ok = prop.mount == motor.prop_mount
        out.append(_p("Propeller to motor", f"prop mount {prop.mount.value}", f"motor {motor.prop_mount.value}",
                      ProofState.OK if ok else ProofState.FAIL, "Fits the motor" if ok else "Different mounting"))
    elif prop.bore_mm is not None and motor.shaft_mm is not None:
        ok = abs(prop.bore_mm - motor.shaft_mm) < 0.2
        out.append(_p("Propeller to motor", f"prop bore {prop.bore_mm} mm", f"motor shaft {motor.shaft_mm} mm",
                      ProofState.OK if ok else ProofState.FAIL, "Fits the shaft" if ok else "Bore does not match the shaft"))
    else:
        out.append(_unverified("Propeller to motor", prop.mount and prop.mount.value, motor.prop_mount and motor.prop_mount.value))

    # 3 propeller diameter within the motor's recommended range
    out += prop_size_proofs(motor, prop)

    # 4 propeller to frame and tip clearance
    if sel.frame is not None:
        gap = sel.frame.max_prop_in - prop.diameter_in
        out.append(_p("Propeller to frame", f"{prop.diameter_in:g} in", f"frame takes up to {sel.frame.max_prop_in:g} in",
                      ProofState.OK if gap >= -1e-9 else ProofState.FAIL, "Inside the limit" if gap >= -1e-9 else "Too large for the frame",
                      f"{gap:.2f} in spare" if gap > 0 else None))
    g = asm.geometry
    need = max(policy.tip_clearance_fraction * prop.diameter_in * 25.4, policy.tip_clearance_min_mm)
    st = ProofState.OK if g.tip_clearance_mm >= need - 1e-9 else (ProofState.WARN if g.tip_clearance_mm > 0 else ProofState.FAIL)
    out.append(_p("Propeller tip clearance", f"{prop.diameter_in:g} in propeller is {prop.diameter_in*25.4:.0f} mm",
                  f"{g.arms} arms at {g.wheelbase_mm:.0f} mm wheelbase: {g.adjacent_spacing_mm:.0f} mm between adjacent motors",
                  st, f"Clearance {g.tip_clearance_mm:.0f} mm" if g.tip_clearance_mm > 0 else "Discs overlap",
                  f"policy minimum {need:.0f} mm"))

    # 5 stack / FC mount to frame
    mount = (sel.stack.fc.mount_mm if sel.stack else (fc.mount_mm if fc else None))
    if sel.frame is not None:
        if mount and sel.frame.stack_mounts:
            fm = {_norm(x) for x in sel.frame.stack_mounts}
            plate = bool(fm & {"none", "plate", "any"})
            ok = plate or _norm(mount) in fm
            out.append(_p("Flight controller to frame", f"mount {mount}", f"frame mounts {', '.join(sel.frame.stack_mounts)}",
                          ProofState.OK if ok else ProofState.FAIL, ("Mounts on the plate" if plate else "Holes line up") if ok else "Mount does not match"))
        else:
            out.append(_unverified("Flight controller to frame", mount, ", ".join(sel.frame.stack_mounts) or None))

    # 6 cell count: motor, ESC, FC
    for label, comp in (("Motor", motor), ("ESC", esc), ("Flight controller", fc)):
        if comp is None:
            continue
        cmin, cmax = getattr(comp, "cells_min", None), getattr(comp, "cells_max", None)
        if cmin is None or cmax is None:
            if label == "Flight controller" and fc is not None and fc.bec == [] and fc.cells_max is None:
                out.append(_p("Battery to flight controller", f"{string.cells}S", "input range not in catalogue",
                              ProofState.UNVERIFIED, "Cannot verify", "confirm the board's input voltage or feed it from a BEC"))
            else:
                out.append(_unverified(f"Battery to {label.lower()}", f"{string.cells}S", None))
            continue
        ok = cmin <= string.cells <= cmax
        out.append(_p(f"Battery to {label.lower()}", f"{label} rated {cmin}S to {cmax}S", f"battery is {string.cells}S {bat.chemistry}{series_words}",
                      ProofState.OK if ok else ProofState.FAIL, "Inside the rated range" if ok else "Outside the rated range",
                      f"{asm.aircraft.pack.v_nom:.1f} V nominal"))

    # 6b the pack's voltage, empty to full charge, inside the supply window the ESC's page states (DECISIONS.md section 6); compared
    # exactly, a bound the page does not state is UNVERIFIED on its side, and an ESC that states no window carries no such proof
    if esc is not None and (esc.input_v_min is not None or esc.input_v_max is not None):
        lo_v, hi_v = pack_window(string, policy)
        held = range_holds(lo_v, hi_v, esc.input_v_min, esc.input_v_max)
        out.append(_p("Pack voltage to ESC", f"{esc.name}: {range_words(esc.input_v_min, esc.input_v_max)}", f"pack {lo_v:.1f}-{hi_v:.1f} V, empty to full",
                      ProofState.OK if held else ProofState.FAIL if held is False else ProofState.UNVERIFIED,
                      "Inside the supply window" if held else "Outside the supply window" if held is False else "Cannot verify",
                      None if held is not None else "the page states one bound of the window only; check the ESC's manual for the other"))

    # 7 motor current to ESC
    if asm.motor_max_current_a > 0 and esc is not None:
        source = asm.rating.source if asm.rating is not None else ""
        c = esc_check(asm.motor_max_current_a, esc.cont_current_a, policy, source)
        if source == "part_throttle" and c.ok:  # the headroom over a lower limit proves nothing: the full-throttle current may be larger
            out.append(_p(c.name, c.requirement, c.chosen, ProofState.UNVERIFIED, "Cannot verify",
                          f"{c.margin}, a lower limit only: no figure gives an upper estimate of the motor's full-throttle current"))
        else:  # below the lower limit with the headroom the ESC is short whatever the current is
            out.append(_p(c.name, c.requirement, c.chosen, ProofState.OK if c.ok else ProofState.FAIL,
                          "Headroom kept" if c.ok else "ESC undersized", c.margin))
    else:
        out.append(_unverified("Motor current to ESC", None, esc and f"{esc.cont_current_a} A"))

    # 7b the full-throttle thrust the thrust-to-weight reads (PHY-012): unverified where it comes from a figure that states no current
    # and nothing bounds that current (no coefficient model, no rated motor current), so the pack's sag at full throttle is not computed
    if not ft.verified:
        what = next((f.what for f in ft.figures if f.source == ft.source), "the full-throttle figure")
        out.append(_p("Full-throttle thrust", "the pack's sag at full throttle computed under the motor's current",
                      f"{what}: no current published with it, no coefficient model and no rated motor current", ProofState.UNVERIFIED, "Cannot verify",
                      f"the thrust-to-weight reads the figure at the unloaded {ft.v_loaded:.2f} V, an estimate, not a lower bound; the figure's current or the "
                      "motor's rated current proves it"))

    # 8 motor outputs and ESC channels vs rotors
    # a count the catalogue does not hold (an output count, a stack ESC's channel count) is UNVERIFIED, never a pass on an assumed one
    for c in motor_outputs_check(fc.motor_outputs if fc else None, sel.esc_channels_total, sel.rotors):
        unknown = "cannot" in c.margin
        out.append(_p(c.name, c.requirement, c.chosen, ProofState.UNVERIFIED if unknown else (ProofState.OK if c.ok else ProofState.FAIL),
                      "Cannot verify" if unknown else ("Enough outputs" if c.ok else "Not enough"), c.margin or None))

    # 9 pack discharge and connector: continuous against hover, burst against the thrust the mission demands
    hs = hover_state(asm.aircraft, rho)
    w_n = asm.aircraft.takeoff_mass_g / 1000.0 * 9.80665
    t_req_per = policy.min_twr(req.wind.value) * w_n / sel.rotors
    st_req = asm.aircraft.rotor.state_for_thrust(t_req_per, rho, asm.aircraft.pack.v_nom)
    # the current at the thrust the mission demands, at the nominal voltage behind the pack's resistance as at hover (PHY-017)
    i_required = asm.aircraft.pack.current_at_nominal(st_req.pack_w * sel.rotors + asm.aircraft.continuous_w)
    burst_a = (bat.c_rating_burst * bat.capacity_mah / 1000.0 * sel.packs_parallel) if bat.c_rating_burst else None  # strings in parallel share the current
    c = pack_discharge_check(hs.pack_current_a, i_required, asm.aircraft.pack.max_cont_current_a, burst_a, policy)
    out.append(_p(c.name, c.requirement, c.chosen, ProofState.OK if (c.ok and "cannot" not in c.margin) else (ProofState.UNVERIFIED if "cannot" in c.margin else ProofState.FAIL),
                  "Pack can deliver it" if c.ok and "cannot" not in c.margin else ("Cannot verify" if "cannot" in c.margin else "Pack cannot deliver the thrust the mission needs"), c.margin))
    pack_burst = burst_a if burst_a is not None else ((asm.aircraft.pack.max_cont_current_a or 0.0) * policy.pack_burst_factor_default)
    # the pack's full-throttle current at full charge (assembly.lead_current: every motor at the rating current; where a part-throttle
    # lower limit holds it, at the larger of it and the ESC's continuous rating per channel; else at that rating; and the continuous
    # loads), the figure the pack leads are sized for
    pc = asm.pack_current
    if pc is None:
        out.append(_unverified("Full-throttle current", "the motors' full-throttle current against the pack's burst",
                               "no full-throttle current: no figure, no coefficient model, no motor rating and no ESC rating"))
    elif asm.aircraft.pack.max_cont_current_a and pc.current_a > pack_burst:
        basis = {"esc_rating": " (every motor at the ESC's continuous rating per channel: nothing gives the motor's full-throttle current)",
                 "part_throttle": f" (every motor at {pc.words})"}  # the current rests on no full-throttle figure: the warning says what it rests on
        out.append(_p("Full-throttle current", f"motors can pull {pc.current_a:.0f} A at full throttle" + basis.get(pc.source, ""),
                      f"pack burst {pack_burst:.0f} A", ProofState.WARN, "Full throttle is pack-limited",
                      "the pack sags before the motors reach their maximum; the mission's thrust margin is still met"))
    c = connector_check(bat.connector, hs.pack_current_a, i_required, policy)
    out.append(_p(c.name, c.requirement, c.chosen, ProofState.OK if (c.ok and "cannot" not in c.margin) else (ProofState.UNVERIFIED if "cannot" in c.margin else ProofState.FAIL),
                  "Rated for the current" if c.ok and "cannot" not in c.margin else ("Cannot verify" if "cannot" in c.margin else "Connector under-rated"), c.margin))
    # 9b the PDB against the pack (ENG-150): its cells and its continuous rating against the hover current times the margin, the
    # full-throttle current within the peak factor; its BECs count as rails only when both pass (below)
    pdb = sel.avionics.get("pdb")
    pdb_ok = False
    if isinstance(pdb, PDB):
        cells_ok = string.cells <= pdb.cells_max
        out.append(_p("PDB to battery", f"{string.cells}S pack", f"{pdb.name}: up to {pdb.cells_max}S", ProofState.OK if cells_ok else ProofState.FAIL,
                      "Rated for the pack" if cells_ok else "PDB not rated for the pack's cells", None if cells_ok else f"{string.cells}S pack on a {pdb.cells_max}S PDB"))
        need = hs.pack_current_a * policy.pdb_cont_margin
        full = pc.current_a if pc is not None else None
        cont_ok = pdb.cont_current_a >= need
        peak_ok = full is None or pdb.cont_current_a * policy.connector_peak_factor >= full
        state = (ProofState.OK if (cont_ok and peak_ok and full is not None) else ProofState.FAIL if not (cont_ok and peak_ok) else ProofState.UNVERIFIED)
        full_text = f"; full throttle {full:.0f} A within {policy.connector_peak_factor:g} x the rating" if full is not None else "; full-throttle current not known"
        out.append(_p("Current to PDB", f"hover {amps_words(hs.pack_current_a)} x {policy.pdb_cont_margin:g} = {amps_words(need)} continuous{full_text}",
                      f"{pdb.name}: {pdb.cont_current_a:g} A continuous", state,
                      "Rated for the current" if state == ProofState.OK else ("Cannot verify" if state == ProofState.UNVERIFIED else "PDB under-rated"),
                      f"{pdb.cont_current_a - need:.0f} A spare at hover" if cont_ok else f"{amps_words(need - pdb.cont_current_a)} short at hover"))
        pdb_ok = cells_ok and cont_ok and peak_ok

    # 10 hover current against the motor's continuous rating (thermal; the policy carries the derived fraction, ENG-030/132)
    if motor.max_current_a:
        frac = hs.pack_current_a / sel.rotors / motor.max_current_a
        ok = frac <= policy.hover_current_fraction_max
        out.append(_p("Hover current to motor rating", f"hover {amps_words(hs.pack_current_a / sel.rotors, 1)} per motor",
                      f"motor max {motor.max_current_a:.0f} A continuous", ProofState.OK if ok else ProofState.FAIL,
                      "Cool at hover" if ok else "Motor runs hot at hover",
                      (f"{frac*100:.0f} % of the rating" if math.isfinite(frac) else "the pack cannot give the hover power")
                      + f", allowed {policy.hover_current_fraction_max*100:.0f} % (derived for this mission and ambient)"))

    # 11 control system vs firmware
    if fc is not None:
        fw = [f.lower() for f in fc.firmware_support]
        if req.control_system == ControlSystem.AUTONOMOUS_ONBOARD:
            ok = bool(fc.offboard_capable)
            out.append(_p("Onboard computer to flight controller", "position/velocity commands over MAVLink",
                          f"{fc.name}: {', '.join(fc.firmware_support) or 'firmware not in catalogue'}",
                          ProofState.OK if ok else (ProofState.FAIL if fc.offboard_capable is False else ProofState.UNVERIFIED),
                          "Can be commanded by the computer" if ok else "Cannot be commanded by a companion computer",
                          None if ok else "a Betaflight-class board cannot do this; the mission needs ArduPilot or PX4"))
        if sel.rotors == 6 or req.motor_out_tolerance:
            ok = "ardupilot" in fw or "px4" in fw
            out.append(_p("Hexacopter firmware", "motor-out handling and hexa mixer",
                          ", ".join(fc.firmware_support) or "firmware not in catalogue",
                          ProofState.OK if ok else (ProofState.WARN if fw else ProofState.UNVERIFIED),
                          "ArduPilot/PX4 supported" if ok else "Betaflight flies a hexa but has no motor-out recovery"))

    # 12 avionics interfaces: the separate parts and the stack's own receiver and VTX in the roles they fill (ENG-140)
    av = sel.avionics_in_use()
    gk = sel.ground_kit
    # 29 a part the build takes from the stack (ENG-140): a reevaluation that swapped in a stack without it leaves the role empty
    for role in sel.missing_integrated():
        part = {"receiver": "receiver", "vtx": "video transmitter"}.get(role, role)
        out.append(_p(f"{part.capitalize()} on the stack", f"the build takes its {part} from the stack",
                      f"{sel.stack.name if sel.stack is not None else 'no stack'} carries no {part}", ProofState.FAIL, f"No {part}",
                      f"swap back the stack or add a separate {part}"))
    for vtx_role, cam_role, ant_role, gog_role in (("vtx", "camera", "antenna", "goggles"), ("dev_vtx", "dev_camera", "dev_antenna", "dev_goggles")):
        vtx = av.get(vtx_role)
        cam = av.get(cam_role)
        ant = av.get(ant_role)
        if isinstance(vtx, VTX) and isinstance(cam, Camera):
            ok = (vtx.system == cam.system) or (vtx.system == "analog" and cam.system == "analog")
            out.append(_p("Camera to video transmitter", f"camera {cam.system}", f"VTX {vtx.system}",
                          ProofState.OK if ok else ProofState.FAIL, "Same video system" if ok else "Different video systems"))
        if isinstance(vtx, VTX) and ant is not None:
            ok = _norm(ant.connector).split("90")[0] == _norm(vtx.antenna_connector or "").split("90")[0] if vtx.antenna_connector else None
            if ok is None:
                out.append(_unverified("Antenna to video transmitter", ant.connector, None))
            else:
                out.append(_p("Antenna to video transmitter", f"antenna {ant.connector}", f"VTX {vtx.antenna_connector}",
                              ProofState.OK if ok else ProofState.FAIL, "Same fitting" if ok else "Different fitting"))
        if isinstance(vtx, VTX):
            if vtx.cells_max is not None:
                ok = string.cells <= vtx.cells_max
                out.append(_p("Video transmitter to battery", f"VTX rated to {vtx.cells_max}S", f"battery {string.cells}S",
                              ProofState.OK if ok else ProofState.WARN, "Can run from the pack" if ok else "Needs a regulated rail"))
            # 18 goggles to video system (ENG-072); with none in the catalogue that show it, the pilot's own goggles must (DECISIONS.md section 2)
            gog = gk.get(gog_role)
            if gog is None and vtx_role == "vtx":
                out.append(_p("Goggles to video system", f"{vtx.system} video from {vtx.name}", "the pilot's goggles (none in the catalogue show it)",
                              ProofState.UNVERIFIED, "Cannot verify", f"the pilot's goggles must show {vtx.system} video; the video link's reach is not checked"))
            if gog is not None:
                shown = _systems_shown(gog)
                if not shown:
                    out.append(_unverified("Goggles to video system", f"{vtx.system} video", gog.name))
                else:
                    ok = vtx.system.lower() in shown
                    out.append(_p("Goggles to video system", f"{vtx.system} video from {vtx.name}", f"{gog.name} shows {', '.join(sorted(shown))}",
                                  ProofState.OK if ok else ProofState.FAIL, "Goggles show this video system" if ok else "Goggles cannot show this video system"))
    cam = av.get("camera")
    vtx = av.get("vtx")
    kit = av.get("fibre_kit")
    # 25 camera body to the frame's camera cage (ENG-138). A WARN, never a FAIL: a printed camera mount (OUT-018) carries a
    # camera the cage cannot; a missing width on either side is UNVERIFIED.
    if isinstance(cam, Camera):
        body = f"{cam.body_width_mm:g} mm body" if cam.body_width_mm else None
        if sel.frame is None:
            out.append(_p("Camera to frame cage", body or "camera body width", "frame to be specified", ProofState.WARN, "Frame spec must take the camera",
                          "the camera mount is a printed part (guide section 7)"))
        elif cam.body_width_mm is None or sel.frame.camera_width_mm is None:
            out.append(_unverified("Camera to frame cage", body, f"{sel.frame.camera_width_mm:g} mm cage" if sel.frame.camera_width_mm else None))
        else:
            fits = cam.body_width_mm <= sel.frame.camera_width_mm + 1e-9
            out.append(_p("Camera to frame cage", body, f"{sel.frame.camera_width_mm:g} mm cage", ProofState.OK if fits else ProofState.WARN,
                          "Camera fits the cage" if fits else "Camera is wider than the cage",
                          None if fits else f"{cam.body_width_mm - sel.frame.camera_width_mm:g} mm too wide: print the camera mount (guide section 7) or choose a camera up to {sel.frame.camera_width_mm:g} mm"))
    if isinstance(kit, FibreKit):
        if isinstance(cam, Camera):
            want = camera_output(cam)
            ok = any(_norm(x) == _norm(want) for x in kit.video_in)
            out.append(_p("Camera to fibre kit", f"camera output {want}", f"kit accepts {', '.join(kit.video_in) or 'not in catalogue'}",
                          ProofState.OK if ok else (ProofState.FAIL if kit.video_in else ProofState.UNVERIFIED),
                          "Video goes down the fibre" if ok else "Kit does not take this video format"))
        if kit.control_out:
            out.append(_p("Fibre kit to flight controller", f"kit emits {', '.join(kit.control_out)}", "flight controller serial receiver input",
                          ProofState.OK, "Standard RC protocol", "configure the FC's receiver input to match"))
        # the spool covers the farther of the fibre length asked and the farthest point (ENG-149)
        fibre_km, far_km = req.fibre_length_km or 0.0, req.range_km or 0.0
        need_km, kit_km = max(fibre_km, far_km), kit.length_m / 1000.0
        ok = kit_km >= need_km
        asked = (f"{need_km:g} km, the farther of the fibre length asked ({fibre_km:g} km) and the farthest point ({far_km:g} km)"
                 if fibre_km and far_km and fibre_km != far_km else f"{need_km:g} km")
        out.append(_p("Fibre length to mission", asked, f"{kit_km:g} km spool", ProofState.OK if ok else ProofState.FAIL,
                      "Long enough" if ok else "Spool too short", None if ok else f"{need_km - kit_km:g} km short"))
        # 18b monitor to the ground unit's video output (ENG-072)
        mon = gk.get("monitor")
        if mon is not None:
            outs = {o.lower() for o in kit.ground_video_out}
            shown = _systems_shown(mon)
            if not outs or not shown:
                out.append(_unverified("Monitor to fibre ground unit", ", ".join(kit.ground_video_out) or None, mon.name))
            else:
                ok = bool(outs & shown)
                out.append(_p("Monitor to fibre ground unit", f"ground unit outputs {', '.join(sorted(outs))}", f"{mon.name} shows {', '.join(sorted(shown))}",
                              ProofState.OK if ok else ProofState.FAIL, "Monitor takes the ground unit's video" if ok else "No common video format"))
    rel = av.get("release")
    if isinstance(rel, Release) and req.payload_kg > 0:
        ok = rel.rated_load_kg >= req.payload_kg
        out.append(_p("Cargo release rating", f"{req.payload_kg:g} kg cargo", f"release rated {rel.rated_load_kg:g} kg",
                      ProofState.OK if ok else ProofState.FAIL, "Rated above the cargo" if ok else "Under-rated for the cargo"))
    comp = av.get("compute")
    if comp is not None:
        cams = [c for r, c in av.items() if isinstance(c, Camera) and r not in ("camera", "dev_camera")]
        csi = getattr(comp, "csi_ports", None)
        need_csi = sum(1 for c in cams if (c.interface or "").upper() in ("MIPI", "CSI", "MIPI-CSI"))
        if csi is not None:
            ok = csi >= need_csi
            out.append(_p("Cameras to onboard computer", f"{need_csi} MIPI cameras", f"{csi} CSI ports",
                          ProofState.OK if ok else ProofState.FAIL, "Enough camera ports" if ok else "Not enough camera ports"))
        else:
            out.append(_unverified("Cameras to onboard computer", f"{need_csi} MIPI cameras", None))

    # 17 receiver to radio handset: protocol and band (ENG-071); a closed link by its name (ENG-142)
    rx = av.get("receiver")
    radio = gk.get("radio")
    if isinstance(rx, RECEIVER_MODELS) and radio is not None and (isinstance(rx, AirUnit) or closed_link_of(radio) is not None):
        out.append(_closed_link_proof(rx, radio))
    elif isinstance(rx, Receiver) and radio is not None:
        if not radio.protocol:
            out.append(_unverified("Receiver to radio handset", f"{rx.protocol} on {rx.band_mhz:g} MHz", radio.name))
        elif radio.protocol.lower() != rx.protocol.lower():
            out.append(_p("Receiver to radio handset", f"receiver {rx.protocol} {rx.band_mhz:g} MHz", f"handset {radio.protocol}",
                          ProofState.FAIL, "Different link protocols", "the handset cannot bind to this receiver"))
        else:
            bands = getattr(radio, "bands_mhz", None) or []
            if not bands:
                out.append(_p("Receiver to radio handset", f"receiver {rx.protocol} {rx.band_mhz:g} MHz", f"handset {radio.protocol}, bands not in catalogue",
                              ProofState.UNVERIFIED, "Protocol matches; band cannot be verified", "confirm the handset transmits on the receiver's band"))
            else:
                ok = any(abs(b - rx.band_mhz) / max(rx.band_mhz, 1e-9) < 0.05 for b in bands)
                out.append(_p("Receiver to radio handset", f"receiver {rx.protocol} {rx.band_mhz:g} MHz", f"handset {radio.protocol} on {', '.join(f'{b:g}' for b in bands)} MHz",
                              ProofState.OK if ok else ProofState.FAIL, "Same protocol and band" if ok else "Handset does not transmit on the receiver's band"))
    # 28 the camera to a closed link's air unit, when the link carries the video (ENG-142): the camera's output among its inputs;
    # on a fibre build the camera's video goes down the fibre
    if isinstance(rx, AirUnit) and isinstance(cam, Camera) and not isinstance(vtx, VTX) and not isinstance(kit, FibreKit):
        ok = takes_camera(rx.video_in, cam)
        out.append(_p("Camera to air unit", f"camera output {camera_output(cam)}", f"{rx.name} takes {', '.join(rx.video_in) or 'n/a'}",
                      ProofState.OK if ok else (ProofState.FAIL if rx.video_in else ProofState.UNVERIFIED),
                      "Video goes over the closed link" if ok else ("Air unit does not take this video" if rx.video_in else "Cannot verify"),
                      f"the closed link {rx.closed_link} carries it to its handset" if ok else ("choose a camera with this output or a separate video transmitter"
                                                                                                if rx.video_in else "the air unit's video input is not in the catalogue")))
    # 31 the ground end of a closed link that carries the video (ENG-142): no goggles or monitor are fitted, so the handset's own screen shows
    # it; a screen the catalogue does not state is UNVERIFIED, never a silent pass (rule 5)
    if isinstance(rx, AirUnit) and isinstance(cam, Camera) and not isinstance(vtx, VTX) and not isinstance(kit, FibreKit) and radio is not None:
        screen = getattr(radio, "screen_in", None)
        has_screen = screen is not None and screen > 0
        out.append(_p("Handset screen", f"the closed link {rx.closed_link} carries the camera's video to {radio.name}",
                      f"{radio.name}: {f'{screen:g} in screen' if has_screen else 'screen n/a'}", ProofState.OK if has_screen else ProofState.UNVERIFIED,
                      "Handset shows the video" if has_screen else "Cannot verify",
                      "no goggles or monitor: the handset's screen is the ground station's display" if has_screen else
                      "the handset's screen is not in the catalogue; check that it shows the link's video, or add goggles or a monitor, before ordering"))
    # 26 every RF link the mission flies on, at its farthest point (PHY-014)
    out += link_proofs(av, gk, req, policy)

    # 13 regulated rails: loads whose input range excludes the pack voltage need a BEC or a regulator (ENG-054); the rails carry the
    # separate parts, a part on the stack draws from the board's own supply (30)
    # every load's supply is proved across the pack's window, empty to full charge, compared exactly; a missing bound is UNVERIFIED
    # on its side (ENG-151). Each load runs on one output with its own budget; two outputs are never pooled, and a load on its own
    # regulator is proved by that regulator's proof (ENG-152)
    lo, hi = pack_window(string, policy)
    outputs = board_outputs(esc, fc, sel.avionics.get("pdb") if pdb_ok else None)  # a PDB's BECs count only when it is proved for the pack (ENG-150)
    regs = {role: c for role, c in sel.avionics.items() if isinstance(c, Regulator)}
    own = {key.removeprefix("regulator_") for key in regs}
    loads = [ld for ld in loads_of(sel.avionics) if ld.role not in own]
    plan = assign_outputs(loads, outputs, (lo, hi), string.cells, policy.bec_headroom)
    pack_words = f"pack {lo:.1f}-{hi:.1f} V, empty to full"
    out_words = "; ".join(f"{n} {v:g} V {a:g} A" for v, a, n in outputs) or "no board output in the catalogue"
    for ld in loads:
        if ld.draws_nothing():
            continue
        supply = f"Supply for the {role_words(ld.role)}"
        takes = f"{ld.name}: {range_words(ld.input_v_min, ld.input_v_max)}" + (f", up to {ld.cells_max}S stated" if ld.cells_max is not None else "")
        if ld in plan.direct:
            out.append(_p(supply, takes, pack_words, ProofState.OK, "Fed from the pack"))
        elif ld.role in plan.placed:
            v, _a, board_name = outputs[plan.placed[ld.role]]
            out.append(_p(supply, takes, f"the {v:g} V output of {board_name}", ProofState.OK, "Fed from a board output"))
        elif ld in plan.unproved:
            out.append(_p(supply, takes, f"{pack_words}; {out_words}", ProofState.UNVERIFIED, "Cannot verify",
                          "the part's input range is not in the catalogue on the side its supply needs; check its manual before wiring"))
    for ld in plan.unmet:
        out.append(_p(f"Power for {ld.role}", f"{ld.name} needs {range_words(ld.input_v_min, ld.input_v_max)}", f"{pack_words}; {out_words}",
                      ProofState.WARN, "Needs its own regulator", "no output in its range and no regulator in the catalogue fits; add one in this component's input range"))
    for ld in plan.overloaded:
        draw = f"{ld.power_w:g} W" if ld.power_w is not None else f"{ld.momentary_a:g} A momentary"
        out.append(_p(f"Power for {ld.role}", f"{ld.name} needs {range_words(ld.input_v_min, ld.input_v_max)}, {draw} with {policy.bec_headroom * 100:.0f} % headroom",
                      out_words, ProofState.WARN, "Needs its own regulator",
                      "the outputs in its range cannot carry it with the headroom and no regulator in the catalogue fits; add one in its range"))
    for i, (v, a, board_name) in enumerate(outputs):
        on = [ld for ld in loads if plan.placed.get(ld.role) == i]
        if not on:
            continue
        unknown = plan.undrawn.get(i, [])
        need = plan.drawn.get(i, 0.0)
        said = f"{', '.join(ld.name for ld in on)}: {need:.2f} A with {policy.bec_headroom * 100:.0f} % headroom" + (
            f", and {len(unknown)} whose draw is not in the catalogue" if unknown else "")
        out.append(_p(f"{v:g} V rail budget ({board_name})", said, f"{board_name} provides {a:g} A at {v:g} V",
                      ProofState.UNVERIFIED if unknown else ProofState.OK, "Cannot verify" if unknown else "Rail can feed it",
                      f"{a - need:.2f} A to spare" + (" before the loads whose draw is not stated" if unknown else "")))
    # 31 a figure no record states counts no number of its own (ENG-146): a load's draw (the pack power counts only the policy's
    # overhead for small avionics in its place, and no rail budget holds it), a fibre kit's airborne unit (the mass table carries
    # the canister alone, the pack power no draw for it) and its fibre's payout rate (the whole spool stays aboard); each is
    # UNVERIFIED, never a silent pass (rule 5)
    for role, name, field_name in asm.unstated:
        if role == "equipment":  # the request's mission equipment (DECISIONS.md section 2): no record states what feeds it
            out.append(_p("Supply for the mission equipment", f"{req.equipment_w:g} W, as stated in the request",
                          "its input voltage is not in the catalogue: the pack power counts its draw, and no rail budget holds it",
                          ProofState.UNVERIFIED, "Cannot verify", "check the equipment's input range against the pack's voltage, or feed it from its own regulator"))
        elif role == "tether":  # a tether (DECISIONS.md section 2): its weight is counted; its drag in wind and its supply are stated nowhere
            out.append(_p("Tether drag in wind", f"{req.tether_m:g} m of cable in {req.wind.value} wind",
                          "the request states the cable's mass, not its diameter: its weight is in the mass table, its drag in no figure",
                          ProofState.UNVERIFIED, "Cannot verify", "ask the tether's maker for the cable's drag or its wind limit at this height"))
            out.append(_p("Tether supply to the pack", f"{req.tether_power_w:g} W continuous at the aircraft, as stated in the request",
                          f"the airborne unit's output voltage is not in the catalogue; the pack runs {pack_window(string, policy)[0]:.1f}-{pack_window(string, policy)[1]:.1f} V",
                          ProofState.UNVERIFIED, "Cannot verify", "check that the airborne unit's output matches the pack's voltage and floats it without overcharging"))
        elif field_name == "fibre_g_per_m":  # PHY-018: no stated rate and no sourced density for a printed diameter
            spool = sel.avionics.get(role)
            diameter = getattr(spool, "fibre_diameter_mm", None)
            why = (f"not in the catalogue, and the printed {diameter:g} mm diameter gives none without a sourced fibre density in the policy" if diameter is not None
                   else "not in the catalogue")
            out.append(_p("Fibre payout", f"{name}: the fibre's mass per metre, the rate it pays out at",
                          f"{why}: nothing pays out, the whole {getattr(spool, 'spool_mass_g', 0.0):g} g spool stays aboard for the mission",
                          ProofState.UNVERIFIED, "Cannot verify", "find the fibre's mass per metre in the kit's documentation, or weigh a measured length, before ordering"))
        elif field_name == "airborne_unit_mass_g":
            out.append(_p("Fibre airborne unit mass", f"{name}: the mass of the airborne unit", "not in the catalogue: the mass table carries the canister alone",
                          ProofState.UNVERIFIED, "Cannot verify", "weigh the airborne unit or find its mass in the kit's documentation before ordering"))
        elif field_name == "airborne_power_w":
            out.append(_p("Fibre airborne unit power", f"{name}: the airborne unit's power draw", "not in the catalogue: the pack power and no rail budget hold it",
                          ProofState.UNVERIFIED, "Cannot verify", "find the airborne unit's draw and input range in the kit's documentation before ordering"))
        else:
            out.append(_p(f"Power draw of the {role_words(role)}", f"{name}: its power draw",
                          f"not in the catalogue: the pack power counts only the policy's {policy.avionics_overhead_w:g} W overhead for small avionics, and no rail budget holds it",
                          ProofState.UNVERIFIED, "Cannot verify", "find the part's draw in its manual and the rail that feeds it before ordering"))
    # 30 the receiver and VTX on the stack (ENG-140) draw from the board's own supply: their draw is in the pack power, but which supply
    # feeds them and its rating are not in the catalogue, so the board's capacity for them is UNVERIFIED, never a silent pass (rule 5)
    on_board = sel.integrated_parts()
    if on_board and sel.stack is not None:
        draws = "; ".join(f"{p.name} draws {w:g} W" if (w := getattr(p, "power_w", None)) else f"{p.name}: draw not in the catalogue"
                          for p in on_board.values())
        outputs = ", ".join(f"{v:g} V {a:g} A" for v, a in board_becs(sel.stack.esc, sel.stack.fc)) or "none in the catalogue"
        out.append(_p("Power for the parts on the stack", draws, f"{sel.stack.name}: BEC outputs {outputs}; the supply of the parts it carries is not in the catalogue",
                      ProofState.UNVERIFIED, "Cannot verify", "their draw is in the pack power; check in the board's manual that it powers its own receiver and VTX "
                                                              "beside the loads on its BEC outputs"))
    # 20 regulator to its load and to the pack (ENG-074)
    for key, r in regs.items():
        role = key.removeprefix("regulator_")
        load = sel.avionics.get(role)
        if load is None:
            continue
        vmin, vmax = getattr(load, "input_v_min", None), getattr(load, "input_v_max", None)
        pw = getattr(load, "power_w", None) or getattr(load, "power_w_typ", None) or 0.0
        in_ok = range_holds(lo, hi, r.input_v_min, r.input_v_max)  # the regulator's input across the pack's whole window (ENG-151)
        out_fit = range_holds(r.output_v, r.output_v, vmin, vmax)  # its output exactly inside the load's range; None on a missing bound
        cur_ok = r.cont_current_a >= pw / r.output_v * (1.0 + policy.bec_headroom)
        req_words = f"{load.name} takes {range_words(vmin, vmax)}, {pw:g} W; pack {lo:.1f}-{hi:.1f} V"
        chosen = f"{r.name}: in {r.input_v_min:g}-{r.input_v_max:g} V, out {r.output_v:g} V, {r.cont_current_a:g} A"
        if in_ok is not False and out_fit is None and cur_ok:
            out.append(_p(f"Regulator to {role}", req_words, chosen, ProofState.UNVERIFIED, "Cannot verify",
                          "the load's input range is not in the catalogue on one side; check its manual before wiring"))
            continue
        ok = bool(in_ok) and bool(out_fit) and cur_ok
        why = "Regulator feeds it" if ok else ("output outside the load's input range" if out_fit is False else ("input range does not cover the pack" if not in_ok else "regulator current too low"))
        out.append(_p(f"Regulator to {role}", req_words, chosen, ProofState.OK if ok else ProofState.FAIL, why,
                      f"{r.cont_current_a / max(pw / r.output_v, 1e-9):.1f} x the load current"))

    # 14 serial ports: a part counts when it takes a UART. A part that may or may not take one counts only as far as the ports allow:
    # a GPS whose interface is absent or whose CAN port cannot be settled (ENG-141), and the receiver or digital video transmitter on
    # the board (ENG-140), which may sit on the board's SPI bus or on a UART its maker wires inside and may leave out of the stated
    # count: the catalogue gives neither. The proof holds when a port is left for each, else it is UNVERIFIED with the reason, never a
    # silent count (rule 5)
    gps = av.get("gps")
    gps_iface = getattr(gps, "interface", None) if gps is not None else None
    firmware, listed = sel.firmware(req), sel.firmware_listed()
    if fc is not None:
        on_board = sel.integrated_parts()
        needs: list[str] = []
        maybe: dict[str, str] = {}  # part -> why the catalogue cannot say whether it takes a UART
        if "receiver" in av:
            if "receiver" in on_board:
                maybe["receiver on the board"] = BOARD_PORT
            else:
                needs.append("receiver")
        if isinstance(vtx, VTX) and vtx.system != "analog":
            if "vtx" in on_board:
                maybe["digital video on the board"] = BOARD_PORT
            else:
                needs.append("digital video")
        if gps is not None:
            gps_need, gps_why = gps_uart_need(gps_iface, fc.uarts, fc.can_ports, firmware, listed)
            if gps_need == "yes":
                needs.append("GPS")
            elif gps_need == "maybe":
                maybe["GPS"] = gps_why
        if comp is not None:
            needs.append("MAVLink to computer")
        for sensor_role in ("rangefinder", "optical_flow"):  # each by the port its printed interfaces name (ENG-144)
            if sensor_role not in av:
                continue
            iface = getattr(av[sensor_role], "interface", None)
            port, pstate, why = sensor_port(iface, fc.uarts, fc.can_ports, firmware, listed)
            if port == "UART":
                needs.append(sensor_role)
            words = "Rangefinder" if sensor_role == "rangefinder" else "Optical-flow sensor"
            out.append(_p(f"{words} to flight controller", f"{av[sensor_role].name}: {iface or 'interface not in the catalogue'}",
                          f"{fc.name}: {port or 'no port'} ({fc.uarts if fc.uarts is not None else 'n/a'} UARTs, {fc.can_ports if fc.can_ports is not None else 'n/a'} CAN)",
                          {"ok": ProofState.OK, "fail": ProofState.FAIL}.get(pstate, ProofState.UNVERIFIED),
                          {"ok": "Takes a port", "fail": "No port for it"}.get(pstate, "Cannot verify"), why))
        if isinstance(kit, FibreKit):
            needs.append("fibre kit control")
        c = uart_check(fc.uarts, len(needs), needs)
        state = ProofState.OK if (c.ok and "cannot" not in c.margin) else (ProofState.UNVERIFIED if "cannot" in c.margin else ProofState.FAIL)
        requirement, margin = c.requirement, c.margin
        if maybe:
            requirement = (c.requirement if needs else "no UART needed") + f", up to {len(maybe)} more ({', '.join(maybe)})"
            if state == ProofState.OK and fc.uarts is not None:
                left, k = fc.uarts - len(needs), len(maybe)
                parts, whys = _listed(list(maybe)), "; ".join(dict.fromkeys(maybe.values()))
                if left >= k:
                    margin += f"; {'one is' if k == 1 else f'{k} are'} left for {parts} should {'it' if k == 1 else 'each'} take a UART ({whys})"
                else:
                    state = ProofState.UNVERIFIED
                    margin = (f"{whys}: should {parts} take a UART{' each' if k > 1 else ''}, "
                              + ("no port is left" if left <= 0 else f"{left} {'port is' if left == 1 else 'ports are'} left for {k}"))
        out.append(_p(c.name, requirement, c.chosen, state,
                      {ProofState.OK: "Enough ports", ProofState.UNVERIFIED: "Cannot verify"}.get(state, "Not enough ports"), margin))
    # 27 GPS to the flight controller by its interface (ENG-141): a UART or a CAN port the controller states, a CAN port only on a
    # firmware that drives a CAN GPS (ArduPilot, PX4); FAIL when the controller states none of the port the GPS takes or the firmware
    # has no CAN driver, UNVERIFIED when the interface, the controller's count or the firmware cannot settle it
    if gps is not None and fc is not None:
        port, verdict, why = gps_port(gps_iface, fc.uarts, fc.can_ports, firmware, listed)
        st = {"ok": ProofState.OK, "fail": ProofState.FAIL}.get(verdict, ProofState.UNVERIFIED)
        refused = "No CAN driver" if port == "CAN" and drives_can_gps(firmware) is False else f"No {port} port"  # the firmware, not the board
        out.append(_p("GPS to flight controller", f"{gps.name}: interface {gps_iface or 'n/a'}",
                      f"{fc.name}: {fc.uarts if fc.uarts is not None else 'n/a'} UARTs, {fc.can_ports if fc.can_ports is not None else 'n/a'} CAN ports, "
                      f"firmware {firmware_name(firmware)}{'' if listed else ' (the controller lists none)'}", st,
                      {ProofState.OK: f"On a {port} port", ProofState.FAIL: refused}.get(st, "Cannot verify"), why))

    # 15 battery fits the frame's bay (when both are in the catalogue)
    if sel.frame is not None and sel.frame.battery_bay and bat.dims:
        bay = sorted([sel.frame.battery_bay.l_mm, sel.frame.battery_bay.w_mm, sel.frame.battery_bay.h_mm])
        bd = sorted([bat.dims.l_mm, bat.dims.w_mm, bat.dims.h_mm])
        ok = all(b <= y + 1e-9 for b, y in zip(bd, bay))
        out.append(_p("Battery to frame bay", f"pack {bat.dims.l_mm:g} x {bat.dims.w_mm:g} x {bat.dims.h_mm:g} mm",
                      f"bay {sel.frame.battery_bay.l_mm:g} x {sel.frame.battery_bay.w_mm:g} x {sel.frame.battery_bay.h_mm:g} mm",
                      ProofState.OK if ok else ProofState.FAIL, "Fits the bay" if ok else "Pack does not fit the frame"))
    # 16 frame rating
    if sel.frame is not None and sel.frame.max_takeoff_mass_g:
        ok = asm.aircraft.takeoff_mass_g <= sel.frame.max_takeoff_mass_g
        out.append(_p("Frame takeoff mass rating", f"{asm.aircraft.takeoff_mass_g:.0f} g all-up", f"frame rated {sel.frame.max_takeoff_mass_g:.0f} g",
                      ProofState.OK if ok else ProofState.FAIL, "Inside the rating" if ok else "Over the frame's rating"))

    # 19 cargo to the frame's payload bay and landing-gear height (ENG-042)
    if req.cargo_dims is not None and req.payload_kg > 0:
        cd = req.cargo_dims
        if sel.frame is not None:
            fr = sel.frame
            if fr.payload_bay is not None:
                bay = sorted([fr.payload_bay.l_mm, fr.payload_bay.w_mm, fr.payload_bay.h_mm])
                box = sorted([cd.l_mm, cd.w_mm, cd.h_mm])
                ok = all(b <= y + 1e-9 for b, y in zip(box, bay))
                out.append(_p("Cargo to payload bay", f"cargo {cd.l_mm:g} x {cd.w_mm:g} x {cd.h_mm:g} mm",
                              f"bay {fr.payload_bay.l_mm:g} x {fr.payload_bay.w_mm:g} x {fr.payload_bay.h_mm:g} mm",
                              ProofState.OK if ok else ProofState.FAIL, "Cargo fits the bay" if ok else "Cargo does not fit the bay"))
            else:
                out.append(_unverified("Cargo to payload bay", f"cargo {cd.l_mm:g} x {cd.w_mm:g} x {cd.h_mm:g} mm", None))
            if fr.landing_gear_height_mm is not None:
                ok = cd.h_mm <= fr.landing_gear_height_mm
                out.append(_p("Cargo height to landing gear", f"cargo {cd.h_mm:g} mm tall under the frame", f"landing gear {fr.landing_gear_height_mm:g} mm",
                              ProofState.OK if ok else ProofState.FAIL, "Clears the ground" if ok else "Cargo would touch the ground",
                              f"{fr.landing_gear_height_mm - cd.h_mm:.0f} mm clearance" if ok else "raise the gear or shorten the cargo"))
            else:
                out.append(_unverified("Cargo height to landing gear", f"cargo {cd.h_mm:g} mm tall", None))
        else:
            out.append(_p("Cargo height to landing gear", f"cargo {cd.h_mm:g} mm tall under the frame", "frame to be specified",
                          ProofState.WARN, "Frame spec must provide the clearance",
                          f"specify landing gear of at least {cd.h_mm:g} mm and a bay of {cd.l_mm:g} x {cd.w_mm:g} mm"))

    # 21 propeller tip Mach at full throttle (ENG-034): the full-throttle rpm at full charge plus the cruise airspeed on the advancing tip
    # (PHY-029), as search.evaluate gives it; computed here the same way when it does not
    if tip_mach is None:
        ac = asm.aircraft
        v_full = ac.pack.ocv(1.0)
        ft_full = ft if math.isclose(ft.v_policy, v_full) else full_throttle(ac, rho, v_full)
        air = (cruise_speed_ms or 0.0) + policy.wind_ms(req.wind.value) * (policy.headwind_fraction_one_way if req.one_way else policy.headwind_fraction_round_trip)
        mach0, src0 = ac.rotor.tip_mach(rho, v_full, speed_of_sound_ms(req.temperature_c), (ft_full.rpm or 0.0, ft_full.rpm_source), airspeed_ms=air)
        tip_mach = (mach0, src0, air)
    mach, src, airspeed = tip_mach  # src: the rpm's source, an estimate's named as one ('table estimate', 'upper estimate'; RotorFullThrottle)
    ok = mach <= policy.max_tip_mach
    on_tip = f", plus {airspeed:.0f} m/s cruise airspeed on the advancing tip" if airspeed > 0 else ""
    out.append(_p("Propeller tip speed", f"tip Mach under {policy.max_tip_mach:g} at full throttle", f"Mach {mach:.2f} ({src.replace('_', ' ')} rpm at full charge{on_tip})",
                  ProofState.OK if ok else ProofState.WARN, "Tips stay subsonic with margin" if ok else "Tips run into compressibility and noise",
                  f"{policy.max_tip_mach - mach:+.2f} Mach to the limit"))

    # 22 centre of gravity from placement (ENG-041)
    if asm.cg is not None:
        cg = asm.cg
        out.append(_p("Centre of gravity", f"within +/-{cg.envelope_mm:.0f} mm of the motor-circle centre, spool full and paid out",
                      f"{cg.x_takeoff_mm:+.0f} mm at take-off, {cg.x_end_mm:+.0f} mm at the end of the mission",
                      ProofState.OK if cg.inside else ProofState.WARN, "Balanced with the policy placement" if cg.inside else "Move the pack to balance",
                      None if cg.inside else f"shift the pack {cg.pack_shift_to_centre_mm:+.0f} mm (aft positive)"))

    # 23 charger to pack (ENG-073)
    ch = sel.fleet.get("charger")
    if ch is not None:
        cm = getattr(ch, "cells_max", None)
        if cm is None:
            out.append(_unverified("Charger to battery", f"{bat.cells}S {bat.connector or ''}", ch.name))
        elif cm < bat.cells:
            out.append(_p("Charger to battery", f"{bat.cells}S pack", f"{ch.name} charges up to {cm}S", ProofState.FAIL, "Charger cannot balance this pack"))
        else:
            conns = {x.split(" ")[0].upper() for x in (getattr(ch, "connectors", None) or [])}
            fam = (bat.connector or "").split("/")[0].strip().split(" ")[0].upper()
            if conns and fam:
                ok = fam in conns
                out.append(_p("Charger to battery", f"{bat.cells}S pack with {bat.connector}", f"{ch.name}: up to {cm}S, leads {', '.join(sorted(conns))}",
                              ProofState.OK if ok else ProofState.WARN, "Charger takes the pack" if ok else "Adapter lead needed", None if ok else f"{fam} to {'/'.join(sorted(conns))} lead"))
            else:
                out.append(_p("Charger to battery", f"{bat.cells}S pack", f"{ch.name}: up to {cm}S", ProofState.OK, "Cell count covered", "connector lead not in catalogue; check the lead"))

    # 24 GPS / compass placement (ENG-075)
    if gps is not None:
        out.append(_p("GPS / compass placement", f"compass at least {policy.compass_standoff_mm:g} mm from pack leads and ESCs", gps.name,
                      ProofState.WARN, "Mount on a mast", f"keep {policy.compass_standoff_mm:g} mm from the pack leads and ESCs; run the compass calibration after mounting"))
    # 32 the cruise speed under optical-flow navigation (ENG-139), at the speed the search chose
    if cruise_speed_ms is not None:
        flow = flow_speed_proof(asm, cruise_speed_ms)
        if flow is not None:
            out.append(flow)
    return out
