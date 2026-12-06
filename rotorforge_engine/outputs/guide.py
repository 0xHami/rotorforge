"""The build guide (OUT-010, OUT-011, SIT-010): one document per build that lets a person build and fly the aircraft without us.

Nine sections, every number taken from the Build, the RequirementSet, the Policy and the
Catalogue; nothing written separately: summary, parts, tools, build order with per-part steps
from the parts' own dimensions, firmware, first flight, cargo/spool/computer specifics with the
printed parts, confidence and bench checks, software and simulation. Rendered as Markdown;
`guide_html` is a small converter for the API and the pages (the PDF is the API's, OUT-012).
"""
from __future__ import annotations

import html as _html
import re

from ..catalog.store import Catalogue
from ..compat.rules import EK3_FLOW_MAX_DEFAULT_RAD_S, flow_navigation_limits
from ..policy import Policy
from ..schema import Build, ControlSystem, ProofState, RequirementSet
from .bom import SparesPolicy, bom
from .brand import logo_svg
from .cad import planned_parts
from .explain import explain_build, explain_confidence
from .firmware import ardupilot_params, bench_steps, betaflight_cli, pack_settings, px4_params
from .wiring import live_build, power_layout, wiring
from .workshop import NO_STAND_FIGURE, awg_number, stand_figure_g


def _screw_mm(mount_screw: str | None) -> float:
    m = re.match(r"M(\d+(?:\.\d+)?)", mount_screw or "")
    return float(m.group(1)) if m else 3.0


def per_part_steps(build: Build, req: RequirementSet, policy: Policy, cat: Catalogue | None) -> list[str]:
    """OUT-011: build steps with the real values from the parts. Motor screw length = the frame's arm thickness + thread
    engagement (policy `screw_engagement_diameters` x screw diameter); camera body against the frame's cage width; stack
    standoffs from the mount pattern; propeller mount; ESC placement by frame class; release and spool fixing. When a
    figure is not in the catalogue the step says what to measure instead of guessing."""
    roles = {pt.role: pt for pt in build.parts}

    def comp(role: str):
        pt = roles.get(role)
        if pt is None or cat is None or pt.component_id.startswith("SPEC-"):
            return None
        return cat.components.get(pt.component_id)

    out: list[str] = []
    motor = comp("motor") or (comp("powertrain").motor if comp("powertrain") else None)
    frame = comp("frame")
    if motor is not None:
        screw_d = _screw_mm(motor.mount_screw)
        screw = motor.mount_screw or f"M{screw_d:g}"
        engagement = policy.screw_engagement_diameters * screw_d
        pattern = ", ".join(motor.mount_patterns) if motor.mount_patterns else "see the datasheet"
        if frame is not None and frame.arm_thickness_mm:
            length = frame.arm_thickness_mm + engagement
            out.append(f"Motors: mount pattern {pattern}; {screw} x {length:.0f} mm screws ({frame.arm_thickness_mm:g} mm arm plate + {engagement:.1f} mm thread engagement, "
                       f"{policy.screw_engagement_diameters:g} diameters); thread-lock on every motor screw.")
        elif frame is not None and frame.arm_tube_diameter_mm:
            out.append(f"Motors: mount pattern {pattern} on the arm-end plates of the {frame.arm_tube_diameter_mm:g} mm arm tubes; {screw} screws with {engagement:.1f} mm of thread engagement "
                       f"({policy.screw_engagement_diameters:g} diameters); thread-lock.")
        else:
            out.append(f"Motors: mount pattern {pattern}; measure the arm thickness and add {engagement:.1f} mm of thread engagement ({screw}) for the screw length; thread-lock.")
        if getattr(motor, "prop_mount", None):
            out.append(f"Propellers: {motor.prop_mount.value.replace('_', ' ')} mount; tighten against rotation, mark the direction on each arm.")
    cam = comp("camera") or comp("cam_fwd")
    if cam is not None:
        width = cam.body_width_mm
        if frame is not None and frame.camera_width_mm and width:
            fit = "fits" if width <= frame.camera_width_mm else "does NOT fit: print the camera mount (section 7)"
            out.append(f"Camera: {width:g} mm body in the frame's {frame.camera_width_mm:g} mm cage ({fit}).")
        elif width:
            out.append(f"Camera: {width:g} mm body; the frame data has no cage width, so the printed camera mount (section 7) is sized for it.")
        else:
            out.append("Camera: body width not in the catalogue; measure it before printing the mount (section 7).")
    stack = comp("stack")
    fc = comp("flight_controller") or (stack.fc if stack is not None else None)
    esc = comp("esc") or (stack.esc if stack is not None else None)
    mount = (fc.mount_mm if fc is not None and fc.mount_mm and fc.mount_mm != "none" else None) or (esc.mount_mm if esc is not None and esc.mount_mm else None)
    if mount:
        standoff = "M3" if mount.startswith("30") else ("M2" if mount.startswith("20") else "see the datasheet")
        frame_note = ""
        if frame is not None and frame.stack_mounts and mount not in frame.stack_mounts:
            frame_note = f"; the frame offers {', '.join(frame.stack_mounts)}: use an adapter plate"
        out.append(f"Stack: {mount} mm mount pattern, {standoff} standoffs, flight controller soft-mounted on the top deck{frame_note}.")
    layout, _units = power_layout(build)  # what the build carries: a board, a harness built in the workshop, or one ESC board
    out.append({"board": "ESCs: one per arm under the motor, pack leads of equal length to the distribution board.",
                "harness": "ESCs: one per arm under the motor, their pack runs of equal length to the harness joint at the pack leads (built in the workshop; "
                           "the wiring list sizes every run)."}.get(layout, "ESC: in the stack under the flight controller, pack lead exits aft."))
    rel = comp("release")
    if rel is not None:
        out.append(f"Release: rated {rel.rated_load_kg:g} kg; on its printed bracket (section 7) under the centre, hook centred on the cargo.")
    kit = comp("fibre_kit")
    if kit is not None:
        out.append(f"Spool: {kit.spool_mass_g:.0f} g canister on the printed spool mount (section 7) aft of the centre, two straps, fibre free to pay out downward and aft.")
    return out


def software_section(build: Build, req: RequirementSet, cat: Catalogue | None = None, policy: Policy | None = None) -> list[str]:
    """SIT-010: the software that flies this design and the tests that must pass before the first flight; for optical-flow autonomy, the
    height and speed ceilings the autopilot imposes, against this build's cruise speed."""
    p = build.performance
    fw = build.firmware or "ardupilot"
    frame = "hexa" if p.rotors == 6 else "quad"
    lines = ["## 9. Software and simulation", ""]
    if fw == "betaflight":
        lines += [("Betaflight build: validate the generated CLI against the flight controller's unified target with `rotorforge_sitl.betaflight_check.validate_betaflight_cli` (SIT-009) before flashing; "
                  "the mixer and the motor resources must match the board."), ""]
    else:
        seed = ardupilot_params(build, req, cat, policy)["MOT_THST_HOVER"] if fw == "ardupilot" else px4_params(build, req, cat, policy)["MPC_THR_HOVER"]
        lines += [(f"{fw.capitalize()} build: fly the generated parameters in simulation first. `make sitl` builds the ArduPilot SITL image (`rotorforge_sitl/harness/Dockerfile`); "
                  f"`python -m rotorforge_sitl.harness --params <file> --frame {frame}` loads them, arms in GUIDED, hovers, flies a leg at {p.cruise_speed_kmh:.0f} km/h and lands. "
                  f"The report must show the arming checks passed, the learned hover throttle within 15 % of the seed {seed}, and the battery failsafe landing in place (never return-to-launch)."), ""]
    if req.control_system == ControlSystem.AUTONOMOUS_ONBOARD:
        lines += [("Companion computer: `rotorforge_sitl.companion`: the MAVLink link (heartbeat, GUIDED velocity setpoints bounded by this build's cruise speed and thrust margin, lost-link failsafe = land), "
                  "the Model 3 mission state machine, and the detector and OCR behind interfaces (mocks in tests, YOLO as an optional backend). "
                  "Before the first autonomous flight: `pytest tests_sitl` (unit) and `pytest tests_sitl -m sitl` (against the simulator) must pass."), ""]
        rf = None
        if cat is not None:
            pt = next((x for x in build.parts if x.role == "rangefinder"), None)
            rf = cat.components.get(pt.component_id) if pt is not None else None
        if rf is not None and getattr(rf, "range_m", None):
            ceiling, v_max = flow_navigation_limits(rf.range_m)
            cruise_ms = p.cruise_speed_kmh / 3.6
            need_range = (cruise_ms / (EK3_FLOW_MAX_DEFAULT_RAD_S - 1.0) + 1.0) / 0.7
            verdict = (f" This build's cruise speed is {p.cruise_speed_kmh:.0f} km/h ({cruise_ms:.1f} m/s): under flow-only navigation it will not be reached; it needs a rangefinder of at least "
                       f"{need_range:.0f} m range (height {cruise_ms / (EK3_FLOW_MAX_DEFAULT_RAD_S - 1.0):.0f} m) or a GPS or visual-odometry velocity source."
                       if cruise_ms > v_max + 1e-9 else " This build's cruise speed fits inside that limit.")
            lines += [(f"Optical-flow navigation limits (ArduPilot EKF3, seen in the simulator): height up to {ceiling:.1f} m with the {rf.range_m:g} m rangefinder (0.7 x range - 1 m) and ground speed "
                       f"up to {v_max:.1f} m/s ({v_max * 3.6:.0f} km/h) at that height ((EK3_FLOW_MAX - 1) x height)." + verdict), ""]
    if req.control_system == ControlSystem.FIBRE_AI_GROUND:
        lines += [("AI ground station: `rotorforge_sitl.ground_ai`: the detector on the fibre ground unit's video, stick commands through the input bridge (SBUS/CRSF over USB). "
                  "Before flying under AI control: `pytest tests_sitl` (command generation and frame packing) must pass; a human pilot flies the first flights."), ""]
    lines += ["Nothing in this section changes the aircraft: the same parameters fly in the simulator, on the bench and in the air.", ""]
    return lines


def _table(headers: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def tools_for(build: Build, req: RequirementSet, policy: Policy, cat: Catalogue | None) -> list[str]:
    """Tools this build class needs, derived from the parts (11_WORKSHOP rules, build-level subset): the soldering station from the
    pack leads' gauge the wiring sizes (`wiring`, an unverified gauge taking the heavy station), the thrust stand from the build's
    stand figure (`wiring.live_build` supplies it to a stored build; none leaves the stand's rating unverified), the stations, the
    stand margin and the scale margin from the workshop's policy values."""
    build = live_build(build, req, policy, cat)
    p = build.performance
    lead = wiring(build, req, policy, cat)[0]
    awg = awg_number(lead.gauge)
    iron_w = policy.workshop_iron_w_heavy if awg is None or awg <= policy.workshop_heavy_lead_awg else policy.workshop_iron_w_small
    tools = [f"soldering station: at least {iron_w:g} W (pack leads are {lead.gauge if awg is not None else 'of an unverified gauge'})",
             f"smoke stopper rated for {p.cells}S", "ESD mat and strap, hex drivers, cutters, strippers, tweezers, multimeter",
             f"charger class {p.cells}S" + (f" with a {next((pt.name for pt in build.parts if pt.role == 'charger'), 'matching')} lead" if any(pt.role == "charger" for pt in build.parts) else "")]
    if p.rotors > 4 or p.cells >= 8:
        stand_g = stand_figure_g(build)
        margin = policy.workshop_stand_margin
        full_v = pack_settings(build, req, cat, policy).full_cell_v * p.cells  # the pack's own full charge (ENG-151), never 4.2 V a cell
        tools.append(f"bench power supply above {full_v:.0f} V; " + (
            f"thrust stand rated above {stand_g * margin / 1000:.1f} kg per motor ({margin:g} x the {stand_g / 1000:.1f} kg the motor lifts on the stand at "
            "full charge)" if stand_g is not None else
            f"thrust stand rated above {margin:g} x the motor's thrust on the stand at full charge, which is unverified: the build carries no stand figure "
            f"({NO_STAND_FIGURE})"))
        tools.append(f"precision scale to at least {p.auw_g * policy.workshop_scale_margin / 1000:.1f} kg for the all-up mass check")
    if any(pt.role == "fibre_kit" for pt in build.parts):
        tools.append("fibre cleaver and connector kit the spool manufacturer specifies; a 12 V bench supply for the ground unit")
    if any(pt.role == "compute" for pt in build.parts):
        tools.append("USB-serial adapter and a monitor/keyboard for the onboard computer's first boot")
    return tools


def _bucket_usd(total: dict) -> str:
    """A parts-list bucket's total as the guide prints it: its dollars, or 'unpriced' when none of its lines has a price (the
    total is None then: a ground kit whose every part is unpriced)."""
    return f"${total['usd']:,.0f}" if total["usd"] is not None else "unpriced"


def guide_markdown(build: Build, req: RequirementSet, policy: Policy, cat: Catalogue | None = None, quantity: int = 1) -> str:
    p = build.performance
    lines: list[str] = [f"# Rotorforge build guide: {build.layout} {p.prop_in:g} in, {p.cells}S, {p.auw_g / 1000:.2f} kg", ""]
    if build.run:
        lines += [f"Run `{build.run.run_id}` · engine {build.run.engine_version} · policy {build.run.policy_hash} · catalogue {build.run.catalogue_hash}", ""]
    if cat is not None and cat.kind == "synthetic_fixture":
        lines += ["> **Synthetic test catalogue: not real parts.** This guide was generated on test data; do not order from it.", ""]

    # 1 summary and numbers
    lines += ["## 1. Summary and numbers", "", explain_build(build), ""]
    rows = [["All-up mass", f"{p.auw_g:.0f} g"], ["Empty mass", f"{p.empty_g:.0f} g"], ["Cargo", f"{p.cargo_g:.0f} g"],
            ["Hover", f"{p.hover_min:.0f} min at {p.hover_current_a:.1f} A, {p.hover_power_w:.0f} W"],
            ["Cruise", f"{p.cruise_speed_kmh:.0f} km/h ({p.cruise_speed_origin or 'class default'}), {p.range_km:.1f} km"],
            ["Thrust-to-weight", f"{p.twr_derated:.2f} derated / {p.twr_published:.2f} before the derate"],
            ["Climb", p.climb_rate_display or f"{p.climb_rate_ms:.1f} m/s"], ["Ceiling", p.ceiling_display or (f"{p.ceiling_m:.0f} m" if p.ceiling_m else "n/a")],
            ["Landing cell voltage", f"{p.landing_cell_v:.2f} V"], ["Max payload at the thrust floor", f"{p.max_payload_g:.0f} g"],
            ["Wheelbase / overall diameter", f"{p.wheelbase_mm:.0f} mm / {p.overall_diameter_mm or 0:.0f} mm"]]
    if p.tip_mach is not None:
        rows.append(["Propeller tip Mach", f"{p.tip_mach:.2f}"])
    if p.cg_offset_mm_full is not None:
        rows.append(["CG offset (take-off / end)", f"{p.cg_offset_mm_full:+.0f} / {p.cg_offset_mm_empty:+.0f} mm"])
    lines += [_table(["Figure", "Value"], rows), ""]
    if build.margins and build.margins.differs():
        lines += ["Margins differ from the policy defaults: " + ", ".join(f"{k} {v[1]} (default {v[0]})" for k, v in build.margins.differs().items()), ""]

    # 2 parts
    lines += ["## 2. Parts and where to buy them", ""]
    bl, totals = bom(build, quantity, SparesPolicy(sorties_per_day=req.sorties_per_day))
    rows = []
    for line in bl:
        price = f"${line.unit_price_usd:,.2f}" if line.unit_price_usd is not None else "unpriced"
        store = f"[{line.store}]({line.url})" if line.url else (line.store or "n/a")
        rows.append([line.bucket, line.role, line.name, f"{line.per_aircraft:g}", f"{line.total_units:g}", price, store])
    lines += [_table(["Bucket", "Role", "Part", "Per aircraft", f"Total for {quantity}", "Unit price", "Store"], rows), ""]
    lines += [f"Aircraft {_bucket_usd(totals['aircraft'])}; ground kit {_bucket_usd(totals['ground_kit'])}; fleet {_bucket_usd(totals['fleet'])}."
              + (" Unpriced: " + ", ".join(totals["aircraft"]["unpriced"] + totals["ground_kit"]["unpriced"] + totals["fleet"]["unpriced"]) + "." if any(totals[b]["unpriced"] for b in ("aircraft", "ground_kit", "fleet")) else ""), ""]

    # 3 tools
    lines += ["## 3. Tools", ""] + [f"- {t}" for t in tools_for(build, req, policy, cat)] + [""]

    # 4 build order
    lines += ["## 4. Build order", ""]
    steps = bench_steps(build, req)
    roles = {pt.role: pt for pt in build.parts}
    for i, s in enumerate(steps, 1):
        lines.append(f"{i}. {s}")
    per_part = per_part_steps(build, req, policy, cat)
    if per_part:
        lines += ["", "Per part, from the parts' own dimensions:", ""] + [f"- {s}" for s in per_part]
    lines += ["", "Wiring runs, in order:", ""]
    rows = [[str(w.n), w.frm, w.to, w.carries, w.gauge, w.note] for w in wiring(build, req, policy, cat)]
    lines += [_table(["#", "From", "To", "Carries", "Gauge", "Note"], rows), ""]

    # 5 firmware
    lines += ["## 5. Firmware configuration", ""]
    if build.firmware == "betaflight":
        lines += ["Betaflight CLI (verify on the bench, then `save`):", "", "```", *betaflight_cli(build, req, cat, policy), "```", ""]
    elif build.firmware == "px4":
        lines += ["PX4 parameters (seed values for a flight controller that runs PX4; the bench and the first flight set the rest):", "",
                  _table(["Parameter", "Value"], [[k, str(v)] for k, v in px4_params(build, req, cat, policy).items()]), ""]
    else:
        params = ardupilot_params(build, req, cat, policy)
        lines += [f"{build.firmware or 'ArduPilot'} parameters (seed values; the bench and the first flight set the rest):", "",
                  _table(["Parameter", "Value"], [[k, str(v)] for k, v in params.items()]), ""]
    lines += ["Measure on the bench, do not copy: ESC calibration or DShot confirmation, compass calibration (if fitted), hover throttle learn, PID tune.", ""]

    # 6 first flight
    lines += ["## 6. First flight", "",
              "1. Props off: arm, check motor order and direction, check the failsafe action (land, never cut).",
              "2. Props on, tethered or in a cage if available: lift to 0.5 m, hold, land. Check vibration and temperature.",
              f"3. Hover at low altitude for 2 minutes; compare the hover current with the engine's {p.hover_current_a:.1f} A and the hover throttle with {p.hover_throttle_fraction * 100:.0f} % of usable thrust.",
              "4. Only then fly the mission profile at increasing range; land with the reserve the policy set (" + f"{build.margins.derived.get('reserve_pct', req.reserve_pct) if build.margins else req.reserve_pct} %" + ").",
              "5. Log everything; the first flight's numbers become measured data for the catalogue (CAT-023).", ""]

    # 7 cargo / spool / compute
    specifics: list[str] = []
    if p.cargo_g > 0:
        specifics.append(f"Cargo {p.cargo_g / 1000:.2f} kg on the release" + (f" rated {getattr(cat.components.get(roles['release'].component_id), 'rated_load_kg', '?')} kg" if cat and "release" in roles and roles["release"].component_id in cat.components else "") + "; test the release under load on the ground.")
        if req.cargo_dims:
            specifics.append(f"Cargo box {req.cargo_dims.l_mm:g} x {req.cargo_dims.w_mm:g} x {req.cargo_dims.h_mm:g} mm: check the landing-gear clearance before the first flight (see the proofs).")
    if "fibre_kit" in roles:
        specifics.append("Fibre spool aft, canister fixed, fibre free to pay out; confirm the RF backup takes over when the fibre is disconnected on the ground.")
        specifics.append("CG: with the spool full and the cargo on; the end-of-mission CG is on the result page.")
    if "compute" in roles:
        specifics.append("Onboard computer on its own regulator; confirm the MAVLink heartbeat and a GUIDED velocity setpoint with props off before any autonomous flight.")
    if req.control_system == ControlSystem.AUTONOMOUS_ONBOARD:
        specifics.append("Failsafe without GPS is land-in-place; brief everyone that there is no return-to-home.")
    if req.control_system == ControlSystem.GPS_AUTOPILOT:
        specifics.append("GPS and compass on a mast, clear of the pack leads and ESCs; draw the geofence and set the return altitude above the site's obstacles before the first mission.")
    if req.tethered():
        specifics.append(f"Tether ({req.tether_m:g} m, {req.tether_g_per_m:g} g/m, {req.tether_power_w:g} W, as stated in the request): the airborne unit under the centre "
                         "with a strain relief that takes the cable's pull off the connector; it feeds the pack leads, so check its output against the "
                         "pack's voltage before connecting it. The pack stays fitted: it is the reserve that lands the aircraft when the ground power fails.")
    if req.equipment_kg > 0:
        specifics.append(f"Mission equipment ({req.equipment_kg:g} kg, {req.equipment_w:g} W, as stated in the request) under the centre of the motor circle; "
                         "check its input voltage against the pack or its regulator before connecting it.")
    lines += ["## 7. Cargo, spool and computer specifics", ""] + ([f"- {s}" for s in specifics] or ["- none for this build"]) + [""]
    parts_to_print = planned_parts(build, req, cat, policy)
    if parts_to_print:
        lines += ["Printed and machined parts (STEP and STL from `GET /api/builds/<run>/cad/<part>.step|.stl`; print settings from the materials table):", ""]
        rows = []
        for spec in parts_to_print:
            ps = spec.print_settings
            bb = spec.expected_bbox
            rows.append([spec.name, f"{bb[0]:g} x {bb[1]:g} x {bb[2]:g} mm", ps.material, f"{ps.walls} walls, {ps.infill_pct} % {ps.infill_pattern}, {ps.layer_mm} mm layers", ps.orientation])
        lines += [_table(["Part", "Bounding box", "Material", "Walls / infill / layer", "Orientation"], rows), ""]
        for spec in parts_to_print:
            src = "; ".join(f"{k}: {v}" for k, v in spec.sources.items())
            lines.append(f"- {spec.name}: {src}.")
        lines.append("")

    # 8 confidence and bench checks
    lines += ["## 8. Confidence and what to verify on the bench", "", explain_confidence(build), ""]
    attention = [x for x in build.proofs if x.state in (ProofState.WARN, ProofState.UNVERIFIED, ProofState.FAIL)]
    if attention:
        lines += [_table(["Interface", "State", "Result", "Note"], [[x.interface, x.state.value, x.result, x.margin or ""] for x in attention]), ""]
    else:
        lines += ["Every interface proof passed on manufacturer figures.", ""]
    if build.warnings:
        lines += ["Warnings:", ""] + [f"- {w}" for w in build.warnings] + [""]

    # 9 software and simulation (SIT-010)
    lines += software_section(build, req, cat, policy)
    return "\n".join(lines)


def guide_html(markdown_text: str, title: str = "Rotorforge build guide") -> str:
    """A small Markdown-to-HTML converter for headings, paragraphs, lists, tables, code blocks and links."""
    out: list[str] = []
    lines = markdown_text.splitlines()
    i = 0
    in_ul = in_ol = False

    def close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    def inline(s: str) -> str:
        s = _html.escape(s)
        s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', s)
        s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
        s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
        return s

    while i < len(lines):
        ln = lines[i]
        if ln.startswith("```"):
            close_lists()
            j = i + 1
            code = []
            while j < len(lines) and not lines[j].startswith("```"):
                code.append(_html.escape(lines[j]))
                j += 1
            out.append("<pre><code>" + "\n".join(code) + "</code></pre>")
            i = j + 1
            continue
        if ln.startswith("|") and i + 1 < len(lines) and re.match(r"^\|(\s*-+\s*\|)+\s*$", lines[i + 1]):
            close_lists()
            headers = [c.strip() for c in ln.strip("|").split("|")]
            j = i + 2
            body = []
            while j < len(lines) and lines[j].startswith("|"):
                body.append([c.strip() for c in lines[j].strip("|").split("|")])
                j += 1
            out.append("<table><thead><tr>" + "".join(f"<th>{inline(h)}</th>" for h in headers) + "</tr></thead><tbody>"
                       + "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body) + "</tbody></table>")
            i = j
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", ln)
        if m:
            close_lists()
            out.append(f"<h{len(m.group(1))}>{inline(m.group(2))}</h{len(m.group(1))}>")
        elif ln.startswith("> "):
            close_lists()
            out.append(f"<blockquote>{inline(ln[2:])}</blockquote>")
        elif re.match(r"^\d+\.\s", ln):
            if not in_ol:
                close_lists()
                out.append("<ol>")
                in_ol = True
            out.append(f"<li>{inline(re.sub(r'^\d+\.\s', '', ln))}</li>")
        elif ln.startswith("- "):
            if not in_ul:
                close_lists()
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{inline(ln[2:])}</li>")
        elif ln.strip() == "":
            close_lists()
        else:
            close_lists()
            out.append(f"<p>{inline(ln)}</p>")
        i += 1
    close_lists()
    body = "\n".join(out)
    # the document's masthead: the still logo in its own colours (the page is a white sheet) beside the name
    masthead = f'<header class="brand">{logo_svg(animated=False, scheme="light", size=72)}<span>Rotorforge</span></header>'
    return (f"<!doctype html><html><head><meta charset=\"utf-8\"><title>{_html.escape(title)}</title>"
            '<link rel="icon" type="image/svg+xml" href="/favicon.svg">'
            "<style>body{font-family:system-ui,sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem;line-height:1.45}"
            ".brand{display:flex;align-items:center;gap:.7rem;margin-bottom:1.2rem;padding-bottom:.8rem;border-bottom:1px solid #ddd;font-size:1.25rem;font-weight:650;color:#364761}"
            ".brand svg{height:44px;width:auto}"
            "table{border-collapse:collapse;width:100%;font-size:.92em}td,th{border:1px solid #ccc;padding:.3em .5em;text-align:left}"
            "pre{background:#f4f4f4;padding:.8em;overflow:auto}blockquote{border-left:4px solid #c33;padding:.3em .8em;background:#fff4f4}</style></head>"
            f"<body>{masthead}{body}</body></html>")
