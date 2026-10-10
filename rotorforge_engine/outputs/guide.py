"""The build guide (OUT-010): one document per build that lets a person build and fly the aircraft without us.

Eight sections, every number taken from the Build, the RequirementSet, the Policy and the
Catalogue — nothing written separately. Rendered as Markdown; `guide_html` is a small
converter for the API and the pages (no third-party dependency, no PDF here: OUT-012).
"""
from __future__ import annotations

import html as _html
import re

from ..catalog.store import Catalogue
from ..electrical import wire_awg_for_current
from ..policy import Policy
from ..schema import Build, ControlSystem, ProofState, RequirementSet
from .bom import SparesPolicy, bom
from .explain import explain_build, explain_confidence
from .firmware import ardupilot_params, bench_steps, betaflight_cli
from .wiring import wiring


def _table(headers: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def tools_for(build: Build, req: RequirementSet, policy: Policy, cat: Catalogue | None) -> list[str]:
    """Tools this build class needs, derived from the parts (11_WORKSHOP rules, build-level subset)."""
    p = build.performance
    i_pack = max(p.hover_current_a * policy.connector_cont_margin, (p.motor_max_current_a or 0.0) * p.rotors / policy.connector_peak_factor)
    awg = wire_awg_for_current(i_pack, policy)
    tools = [f"soldering station: {'at least 100 W' if awg <= 10 else 'at least 60 W'} (pack leads are {awg} AWG)",
             f"smoke stopper rated for {p.cells}S", "ESD mat and strap, hex drivers, cutters, strippers, tweezers, multimeter",
             f"charger class {p.cells}S" + (f" with a {next((pt.name for pt in build.parts if pt.role == 'charger'), 'matching')} lead" if any(pt.role == "charger" for pt in build.parts) else "")]
    if p.rotors > 4 or p.cells >= 8:
        tools.append(f"bench power supply above {p.cells * 4.2:.0f} V; thrust stand rated above {(p.motor_max_current_a or 0) and ''}{p.twr_published * p.auw_g / p.rotors / 1000:.1f} kg per motor")
        tools.append(f"precision scale to at least {p.auw_g * 1.2 / 1000:.1f} kg for the all-up mass check")
    if any(pt.role == "fibre_kit" for pt in build.parts):
        tools.append("fibre cleaver and connector kit the spool manufacturer specifies; a 12 V bench supply for the ground unit")
    if any(pt.role == "compute" for pt in build.parts):
        tools.append("USB-serial adapter and a monitor/keyboard for the onboard computer's first boot")
    return tools


def guide_markdown(build: Build, req: RequirementSet, policy: Policy, cat: Catalogue | None = None, quantity: int = 1) -> str:
    p = build.performance
    lines: list[str] = [f"# Rotorforge build guide — {build.layout} {p.prop_in:g} in, {p.cells}S, {p.auw_g / 1000:.2f} kg", ""]
    if build.run:
        lines += [f"Run `{build.run.run_id}` · engine {build.run.engine_version} · policy {build.run.policy_hash} · catalogue {build.run.catalogue_hash}", ""]
    if cat is not None and cat.kind == "synthetic_fixture":
        lines += ["> **SYNTHETIC FIXTURE — not real parts.** This guide was generated on test data; do not order from it.", ""]

    # 1 summary and numbers
    lines += ["## 1. Summary and numbers", "", explain_build(build), ""]
    rows = [["All-up mass", f"{p.auw_g:.0f} g"], ["Empty mass", f"{p.empty_g:.0f} g"], ["Cargo", f"{p.cargo_g:.0f} g"],
            ["Hover", f"{p.hover_min:.0f} min at {p.hover_current_a:.1f} A, {p.hover_power_w:.0f} W"],
            ["Cruise", f"{p.cruise_speed_kmh:.0f} km/h ({p.cruise_speed_origin or 'class default'}), {p.range_km:.1f} km"],
            ["Thrust-to-weight", f"{p.twr_derated:.2f} derated / {p.twr_published:.2f} published"],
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
        store = f"[{line.store}]({line.url})" if line.url else (line.store or "—")
        rows.append([line.bucket, line.role, line.name, f"{line.per_aircraft:g}", f"{line.total_units:g}", price, store])
    lines += [_table(["Bucket", "Role", "Part", "Per aircraft", f"Total for {quantity}", "Unit price", "Store"], rows), ""]
    lines += [f"Aircraft ${totals['aircraft']['usd']:,.0f}; ground kit ${totals['ground_kit']['usd']:,.0f}; fleet ${totals['fleet']['usd']:,.0f}."
              + (" Unpriced: " + ", ".join(totals["aircraft"]["unpriced"] + totals["ground_kit"]["unpriced"] + totals["fleet"]["unpriced"]) + "." if any(totals[b]["unpriced"] for b in ("aircraft", "ground_kit", "fleet")) else ""), ""]

    # 3 tools
    lines += ["## 3. Tools", ""] + [f"- {t}" for t in tools_for(build, req, policy, cat)] + [""]

    # 4 build order
    lines += ["## 4. Build order", ""]
    steps = bench_steps(build, req)
    roles = {pt.role: pt for pt in build.parts}
    per_part: list[str] = []
    motor = cat.components.get(roles["motor"].component_id) if (cat and "motor" in roles and roles["motor"].component_id in cat.components) else None
    frame = cat.components.get(roles["frame"].component_id) if (cat and "frame" in roles and roles["frame"].component_id in cat.components) else None
    if motor is not None:
        per_part.append(f"Motors: pattern {', '.join(getattr(motor, 'mount_patterns', []) or ['see datasheet'])}"
                        + (f", {motor.mount_screw} screws" if getattr(motor, "mount_screw", None) else "")
                        + (f"; arm thickness {frame.arm_thickness_mm:g} mm, so screw length = base thread depth + {frame.arm_thickness_mm:g} mm" if frame is not None and getattr(frame, "arm_thickness_mm", None) else "; measure the arm thickness for the screw length")
                        + (f"; propeller mount {motor.prop_mount.value}" if getattr(motor, "prop_mount", None) else ""))
    if frame is not None and getattr(frame, "camera_width_mm", None):
        per_part.append(f"Camera cage: {frame.camera_width_mm:g} mm wide")
    for i, s in enumerate(steps, 1):
        lines.append(f"{i}. {s}")
    if per_part:
        lines += [""] + [f"- {s}" for s in per_part]
    lines += ["", "Wiring runs, in order:", ""]
    rows = [[str(w.n), w.frm, w.to, w.carries, w.gauge, w.note] for w in wiring(build, req, policy, cat)]
    lines += [_table(["#", "From", "To", "Carries", "Gauge", "Note"], rows), ""]

    # 5 firmware
    lines += ["## 5. Firmware configuration", ""]
    if build.firmware == "betaflight":
        lines += ["Betaflight CLI (verify on the bench, then `save`):", "", "```", *betaflight_cli(build, req), "```", ""]
    else:
        params = ardupilot_params(build, req)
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
    lines += ["## 7. Cargo, spool and computer specifics", ""] + ([f"- {s}" for s in specifics] or ["- none for this build"]) + [""]

    # 8 confidence and bench checks
    lines += ["## 8. Confidence and what to verify on the bench", "", explain_confidence(build), ""]
    attention = [x for x in build.proofs if x.state in (ProofState.WARN, ProofState.UNVERIFIED, ProofState.FAIL)]
    if attention:
        lines += [_table(["Interface", "State", "Result", "Note"], [[x.interface, x.state.value, x.result, x.margin or ""] for x in attention]), ""]
    else:
        lines += ["Every interface proof passed on manufacturer figures.", ""]
    if build.warnings:
        lines += ["Warnings:", ""] + [f"- {w}" for w in build.warnings] + [""]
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
    return (f"<!doctype html><html><head><meta charset=\"utf-8\"><title>{_html.escape(title)}</title>"
            "<style>body{font-family:system-ui,sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem;line-height:1.45}"
            "table{border-collapse:collapse;width:100%;font-size:.92em}td,th{border:1px solid #ccc;padding:.3em .5em;text-align:left}"
            "pre{background:#f4f4f4;padding:.8em;overflow:auto}blockquote{border-left:4px solid #c33;padding:.3em .8em;background:#fff4f4}</style></head>"
            f"<body>{body}</body></html>")
