"""Compatibility proofs: every interface compared field against field.

A missing figure yields UNVERIFIED, never a silent pass (DECISIONS.md §5).
"""
from __future__ import annotations

from ..assembly import Assembled
from ..electrical import (bec_check, connector_check, esc_check, motor_outputs_check,
                          pack_discharge_check, uart_check)
from ..physics import hover_state
from ..policy import Policy
from ..schema import (VTX, Camera, Category, ControlSystem, FibreKit, Proof, ProofState,
                      Release, RequirementSet)


def _norm(p: str) -> str:
    return p.lower().replace("×", "x").replace(" ", "").replace("mm", "")


def _p(interface: str, req: str, chosen: str, state: ProofState, result: str, margin: str | None = None) -> Proof:
    return Proof(interface=interface, requirement=req, chosen=chosen, state=state, result=result, margin=margin)


def _unverified(interface: str, req: str | None, chosen: str | None) -> Proof:
    return _p(interface, req or "not in catalogue", chosen or "not in catalogue", ProofState.UNVERIFIED,
              "Cannot verify", "a figure is missing from the catalogue; check by hand before ordering")


def proofs(asm: Assembled, req: RequirementSet, policy: Policy, rho: float) -> list[Proof]:
    sel = asm.sel
    motor, prop, bat = sel.motor_spec, sel.prop, sel.battery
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
    if motor.prop_min_in is not None and motor.prop_max_in is not None:
        ok = motor.prop_min_in - 1e-9 <= prop.diameter_in <= motor.prop_max_in + 1e-9
        out.append(_p("Propeller size to motor", f"{prop.diameter_in:g} in", f"motor rated {motor.prop_min_in:g}-{motor.prop_max_in:g} in",
                      ProofState.OK if ok else ProofState.FAIL, "Inside the manufacturer's range" if ok else "Outside the manufacturer's range"))
    elif any(abs(t.prop_diameter_in - prop.diameter_in) < 0.15 for t in motor.thrust_tables):
        out.append(_p("Propeller size to motor", f"{prop.diameter_in:g} in", "manufacturer thrust table exists at this size",
                      ProofState.OK, "Published combination"))
    else:
        out.append(_unverified("Propeller size to motor", f"{prop.diameter_in:g} in", None))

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
                out.append(_p("Battery to flight controller", f"{bat.cells}S", "input range not in catalogue",
                              ProofState.UNVERIFIED, "Cannot verify", "confirm the board's input voltage or feed it from a BEC"))
            else:
                out.append(_unverified(f"Battery to {label.lower()}", f"{bat.cells}S", None))
            continue
        ok = cmin <= bat.cells <= cmax
        out.append(_p(f"Battery to {label.lower()}", f"{label} rated {cmin}S to {cmax}S", f"battery is {bat.cells}S {bat.chemistry}",
                      ProofState.OK if ok else ProofState.FAIL, "Inside the rated range" if ok else "Outside the rated range",
                      f"{asm.aircraft.pack.v_nom:.1f} V nominal"))

    # 7 motor current to ESC
    if asm.motor_max_current_a > 0 and esc is not None:
        c = esc_check(asm.motor_max_current_a, esc.cont_current_a, policy)
        out.append(_p(c.name, c.requirement, c.chosen, ProofState.OK if c.ok else ProofState.FAIL,
                      "Headroom kept" if c.ok else "ESC undersized", c.margin))
    else:
        out.append(_unverified("Motor current to ESC", None, esc and f"{esc.cont_current_a} A"))

    # 8 motor outputs and ESC channels vs rotors
    for c in motor_outputs_check(fc.motor_outputs if fc else None, sel.esc_channels_total, sel.rotors):
        out.append(_p(c.name, c.requirement, c.chosen, ProofState.OK if c.ok else (ProofState.UNVERIFIED if "cannot" in c.margin else ProofState.FAIL),
                      "Enough outputs" if c.ok else ("Cannot verify" if "cannot" in c.margin else "Not enough"), c.margin or None))

    # 9 pack discharge and connector: continuous against hover, burst against the thrust the mission demands
    hs = hover_state(asm.aircraft, rho)
    w_n = asm.aircraft.takeoff_mass_g / 1000.0 * 9.80665
    t_req_per = policy.min_twr(req.wind.value) * w_n / sel.rotors
    st_req = asm.aircraft.rotor.state_for_thrust(t_req_per, rho, asm.aircraft.pack.v_nom)
    i_required = st_req.pack_current_a * sel.rotors + asm.aircraft.continuous_w / asm.aircraft.pack.v_nom
    i_full = (asm.motor_max_current_a or st_req.pack_current_a) * sel.rotors + asm.aircraft.continuous_w / asm.aircraft.pack.v_nom
    burst_a = (bat.c_rating_burst * bat.capacity_mah / 1000.0) if bat.c_rating_burst else None
    c = pack_discharge_check(hs.pack_current_a, i_required, asm.aircraft.pack.max_cont_current_a, burst_a, policy)
    out.append(_p(c.name, c.requirement, c.chosen, ProofState.OK if (c.ok and "cannot" not in c.margin) else (ProofState.UNVERIFIED if "cannot" in c.margin else ProofState.FAIL),
                  "Pack can deliver it" if c.ok and "cannot" not in c.margin else ("Cannot verify" if "cannot" in c.margin else "Pack cannot deliver the thrust the mission needs"), c.margin))
    pack_burst = burst_a if burst_a is not None else ((asm.aircraft.pack.max_cont_current_a or 0.0) * policy.pack_burst_factor_default)
    if asm.aircraft.pack.max_cont_current_a and i_full > pack_burst:
        out.append(_p("Full-throttle current", f"motors can pull {i_full:.0f} A at full throttle", f"pack burst {pack_burst:.0f} A",
                      ProofState.WARN, "Full throttle is pack-limited", "the pack sags before the motors reach their maximum; the mission's thrust margin is still met"))
    c = connector_check(bat.connector, hs.pack_current_a, i_required, policy)
    out.append(_p(c.name, c.requirement, c.chosen, ProofState.OK if (c.ok and "cannot" not in c.margin) else (ProofState.UNVERIFIED if "cannot" in c.margin else ProofState.FAIL),
                  "Rated for the current" if c.ok and "cannot" not in c.margin else ("Cannot verify" if "cannot" in c.margin else "Connector under-rated"), c.margin))

    # 10 hover current against the motor's continuous rating (thermal)
    if motor.max_current_a:
        frac = hs.pack_current_a / sel.rotors / motor.max_current_a
        ok = frac <= policy.hover_current_fraction_max
        out.append(_p("Hover current to motor rating", f"hover {hs.pack_current_a / sel.rotors:.1f} A per motor",
                      f"motor max {motor.max_current_a:.0f} A continuous", ProofState.OK if ok else ProofState.FAIL,
                      "Cool at hover" if ok else "Motor runs hot at hover", f"{frac*100:.0f} % of the rating, policy limit {policy.hover_current_fraction_max*100:.0f} %"))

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

    # 12 avionics interfaces
    av = sel.avionics
    vtx = av.get("vtx")
    cam = av.get("camera")
    ant = av.get("antenna")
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
            ok = bat.cells <= vtx.cells_max
            out.append(_p("Video transmitter to battery", f"VTX rated to {vtx.cells_max}S", f"battery {bat.cells}S",
                          ProofState.OK if ok else ProofState.WARN, "Can run from the pack" if ok else "Needs a regulated rail"))
    kit = av.get("fibre_kit")
    if isinstance(kit, FibreKit):
        if isinstance(cam, Camera):
            want = {"analog": "CVBS"}.get(cam.system, cam.interface or cam.system)
            ok = any(_norm(x) == _norm(want) for x in kit.video_in)
            out.append(_p("Camera to fibre kit", f"camera output {want}", f"kit accepts {', '.join(kit.video_in) or 'not in catalogue'}",
                          ProofState.OK if ok else (ProofState.FAIL if kit.video_in else ProofState.UNVERIFIED),
                          "Video goes down the fibre" if ok else "Kit does not take this video format"))
        if kit.control_out:
            out.append(_p("Fibre kit to flight controller", f"kit emits {', '.join(kit.control_out)}", "flight controller serial receiver input",
                          ProofState.OK, "Standard RC protocol", "configure the FC's receiver input to match"))
        need_km = req.fibre_length_km or 0.0
        ok = kit.length_m / 1000.0 >= need_km
        out.append(_p("Fibre length to mission", f"{need_km:g} km", f"{kit.length_m/1000:g} km spool",
                      ProofState.OK if ok else ProofState.FAIL, "Long enough" if ok else "Spool too short"))
    rel = av.get("release")
    if isinstance(rel, Release) and req.payload_kg > 0:
        ok = rel.rated_load_kg >= req.payload_kg
        out.append(_p("Cargo release rating", f"{req.payload_kg:g} kg cargo", f"release rated {rel.rated_load_kg:g} kg",
                      ProofState.OK if ok else ProofState.FAIL, "Rated above the cargo" if ok else "Under-rated for the cargo"))
    comp = av.get("compute")
    if comp is not None:
        cams = [c for r, c in av.items() if isinstance(c, Camera) and r != "camera"]
        csi = getattr(comp, "csi_ports", None)
        need_csi = sum(1 for c in cams if (c.interface or "").upper() in ("MIPI", "CSI", "MIPI-CSI"))
        if csi is not None:
            ok = csi >= need_csi
            out.append(_p("Cameras to onboard computer", f"{need_csi} MIPI cameras", f"{csi} CSI ports",
                          ProofState.OK if ok else ProofState.FAIL, "Enough camera ports" if ok else "Not enough camera ports"))
        else:
            out.append(_unverified("Cameras to onboard computer", f"{need_csi} MIPI cameras", None))

    # 13 regulated rails: only loads whose input range excludes the pack voltage need a BEC
    v_pack = asm.aircraft.pack.v_nom
    becs: list[tuple[float, float]] = []
    for c in (esc, fc, av.get("pdb")):
        for b in (getattr(c, "bec", None) or []):
            becs.append((b.voltage_v, b.current_a))
    rails: dict[float, float] = {}
    for role, c in av.items():
        pw = getattr(c, "power_w", None) or getattr(c, "power_w_typ", None)
        vmin, vmax = getattr(c, "input_v_min", None), getattr(c, "input_v_max", None)
        cmax = getattr(c, "cells_max", None)
        if not pw:
            continue
        direct = (vmin is not None and vmax is not None and vmin <= v_pack <= vmax) or (cmax is not None and bat.cells <= cmax)
        if direct or (vmin is None and cmax is None):
            continue
        usable = [bv for bv, _ in becs if (vmin is None or bv >= vmin - 0.3) and (vmax is None or bv <= vmax + 0.3)]
        if usable:
            v = max(usable)
            rails[v] = rails.get(v, 0.0) + pw
        else:
            out.append(_p(f"Power for {role}", f"{c.name} needs {vmin:g}-{vmax:g} V", f"pack {v_pack:.1f} V, BEC rails {', '.join(f'{b:g} V' for b, _ in becs) or 'none'}",
                          ProofState.WARN, "Needs its own regulator", "add a regulator in this component's input range"))
    for c in bec_check(rails, becs, policy):
        out.append(_p(c.name, c.requirement, c.chosen, ProofState.OK if c.ok else ProofState.WARN,
                      "Rail can feed it" if c.ok else "Add a dedicated regulator for this rail", c.margin or None))

    # 14 serial ports
    if fc is not None:
        needs: list[str] = []
        if "receiver" in av:
            needs.append("receiver")
        if isinstance(vtx, VTX) and vtx.system != "analog":
            needs.append("digital video")
        if "gps" in av:
            needs.append("GPS")
        if comp is not None:
            needs.append("MAVLink to computer")
        for r in ("rangefinder", "optical_flow"):
            if r in av and (getattr(av[r], "interface", "") or "").upper() == "UART":
                needs.append(r)
        if isinstance(kit, FibreKit):
            needs.append("fibre kit control")
        c = uart_check(fc.uarts, len(needs), needs)
        out.append(_p(c.name, c.requirement, c.chosen, ProofState.OK if (c.ok and "cannot" not in c.margin) else (ProofState.UNVERIFIED if "cannot" in c.margin else ProofState.FAIL),
                      "Enough ports" if c.ok and "cannot" not in c.margin else ("Cannot verify" if "cannot" in c.margin else "Not enough ports"), c.margin))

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
    return out
