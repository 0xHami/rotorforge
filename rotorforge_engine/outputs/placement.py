"""Placement of every component on the airframe and the drawings that show it (OUT-013, OUT-014).

One source of truth for where things sit: the policy's placement fractions (pack, cargo, spool, forward avionics), the
geometry (motor circle, arm length, plate), the parts' own dimensions where the catalogue has them and the same
estimates the engine uses otherwise. The longitudinal CG is recomputed here from the build's mass table with the same
rule as ENG-041 (`geometry.cg.estimate_cg`), so the drawing, the 3D scene and the proof agree. Axes: x positive aft,
y positive to the right, z up; millimetres.

`placement_svg` draws the top and side views with dimensions (wheelbase, overall diameter, arm length, cargo and
landing-gear height) and the CG at take-off and at the end of the mission inside the policy envelope.
"""
from __future__ import annotations

import html
import math
from dataclasses import dataclass, field

from ..catalog.store import Catalogue
from ..geometry.cg import CGItem, CGResult, estimate_cg
from ..policy import Policy
from ..schema import Build, RequirementSet


@dataclass
class Placed:
    id: str
    label: str | None
    shape: str  # box | cylinder | disc
    size: tuple[float, float, float]  # l (x), w (y), h (z) in mm; cylinders and discs use (diameter, diameter, height)
    pos: tuple[float, float, float]  # centre, mm; x aft, y right, z up
    color: str
    role: str | None = None
    component_id: str | None = None
    rot_z: float = 0.0
    opacity: float | None = None
    mass_g: float | None = None


@dataclass
class Placement:
    wheelbase_mm: float
    arm_length_mm: float
    prop_diameter_mm: float
    overall_diameter_mm: float
    plate_mm: float
    rotors: int
    items: list[Placed]
    cg: CGResult
    notes: list[str] = field(default_factory=list)

    def by_id(self, item_id: str) -> Placed | None:
        return next((i for i in self.items if i.id == item_id), None)


def _x_of(policy: Policy, fraction_name: str, wheelbase_mm: float) -> float:
    return getattr(policy, fraction_name) * wheelbase_mm / 2.0


def _mass_items(build: Build, policy: Policy, wb: float) -> list[CGItem]:
    """The build's mass table placed by rule, as the CG proof does (ENG-041)."""
    items: list[CGItem] = []
    for m in build.mass_table:
        name = m.item.lower()
        x = 0.0
        takeoff, end = True, True
        if "pack" in name or "battery" in name:
            x = _x_of(policy, "pack_position_fraction", wb)
            key = "pack"
        elif "cargo" in name:
            x = _x_of(policy, "cargo_position_fraction", wb)
            key, end = "cargo", not build.performance.cargo_g or False
            end = False
        elif "spool" in name or "canister" in name:
            x = _x_of(policy, "spool_position_fraction", wb)
            key = "spool"
        elif "fibre" in name and ("pay" in name or "length" in name or "line" in name):
            x = _x_of(policy, "spool_position_fraction", wb)
            key, end = "fibre", False
        elif "airborne unit" in name or "fibre kit" in name:
            x = _x_of(policy, "spool_position_fraction", wb)
            key = "spool"
        elif any(k in name for k in ("computer", "compute", "camera", "vtx", "video", "rangefinder", "optical flow", "flow sensor")):  # assembly._FORWARD_ROLES
            x = _x_of(policy, "compute_position_fraction", wb)
            key = "avionics"
        else:
            key = "centre"
        items.append(CGItem(name=key if key in ("pack", "cargo", "spool", "fibre") else m.item, mass_g=m.mass_g, x_mm=x, present_at_takeoff=takeoff, present_at_end=end))
    return items


def placement(build: Build, req: RequirementSet, cat: Catalogue | None, policy: Policy | None = None) -> Placement:
    """Where every component sits, with the CG from the same masses and rules the engine used."""
    policy = policy or Policy()
    p = build.performance
    n = p.rotors
    wb = p.wheelbase_mm
    d_prop = p.prop_in * 25.4
    roles = {pt.role: pt for pt in build.parts}
    notes: list[str] = []

    def comp(role: str):
        pt = roles.get(role)
        if pt is None or cat is None or pt.component_id.startswith("SPEC-"):
            return None
        return cat.components.get(pt.component_id)

    def cid(role: str) -> str | None:
        pt = roles.get(role)
        return pt.component_id if pt else None

    items: list[Placed] = []
    plate = max(60.0, wb * 0.28)
    items.append(Placed("frame_plate", f"Frame: {roles['frame'].name} ({wb:.0f} mm wheelbase)", "box", (plate, plate, 6.0), (0.0, 0.0, 0.0), "#2b2f36", "frame", cid("frame")))
    arm_len = wb / 2.0
    motor = comp("motor") or (comp("powertrain").motor if comp("powertrain") else None)
    stator_d = motor.stator_dia_mm if motor is not None and motor.stator_dia_mm else max(12.0, d_prop * 0.09)
    stator_h = (motor.stator_len_mm if motor is not None and motor.stator_len_mm else stator_d * 0.4) + 10.0
    arm_w = max(8.0, wb * 0.035)
    motor_part = roles.get("motor") or roles.get("powertrain")
    for i in range(n):
        ang = math.pi / n + i * 2 * math.pi / n  # X configuration: no arm points straight forward
        x, y = -arm_len * math.cos(ang), arm_len * math.sin(ang)  # forward (negative x) is where the first pair of arms point
        items.append(Placed(f"arm_{i + 1}", f"Arm {i + 1}: {arm_len:.0f} mm centre to motor" if i == 0 else None, "box", (arm_len, arm_w, arm_w * 0.6),
                            (x / 2, y / 2, 0.0), "#3a4047", "frame", cid("frame"), rot_z=math.atan2(y, x)))
        items.append(Placed(f"motor_{i + 1}", f"Motor {i + 1}: {motor_part.name}" if (i == 0 and motor_part) else None, "cylinder", (stator_d + 6, stator_d + 6, stator_h),
                            (x, y, stator_h / 2 + 3), "#1f6f8b", motor_part.role if motor_part else "motor", motor_part.component_id if motor_part else None))
        items.append(Placed(f"prop_{i + 1}", f"Propeller {p.prop_in:g} in ({d_prop:.0f} mm), tip gap {p.tip_clearance_mm:.0f} mm" if i == 0 else None, "disc", (d_prop, d_prop, 2.0),
                            (x, y, stator_h + 6), "#5eead4", "propeller", cid("propeller"), opacity=0.25))
    bat = comp("battery")
    if bat is not None and bat.dims:
        bl, bw, bh = bat.dims.l_mm, bat.dims.w_mm, bat.dims.h_mm
    else:
        bm = (bat.mass_g if bat is not None else 300.0) or 300.0
        vol = bm / 1000.0 / 1.9 * 1e6  # ~1.9 g/cm3 pack density -> mm3
        bh = (vol / 6.0) ** (1 / 3)
        bl, bw = bh * 3.0, bh * 2.0
        notes.append("battery dimensions estimated from mass at 1.9 g/cm3 (no dims in the catalogue)")
    x_pack = _x_of(policy, "pack_position_fraction", wb)
    items.append(Placed("battery", f"Battery: {roles['battery'].name} ({bl:.0f}x{bw:.0f}x{bh:.0f} mm)", "box", (bl, bw, bh), (x_pack, 0.0, bh / 2 + 6), "#e8913c", "battery", cid("battery")))
    z_top = bh + 8
    if p.cargo_g > 0:
        if req.cargo_dims:
            cl, cw, ch = req.cargo_dims.l_mm, req.cargo_dims.w_mm, req.cargo_dims.h_mm
        else:
            side = (p.cargo_g / 1000.0 / 500.0) ** (1 / 3) * 1000.0
            cl = cw = ch = side
            notes.append("cargo box estimated as a 500 kg/m3 cube (no cargo_dims given)")
        x_cargo = _x_of(policy, "cargo_position_fraction", wb)
        items.append(Placed("cargo", f"Cargo {p.cargo_g / 1000:.1f} kg ({cl:.0f}x{cw:.0f}x{ch:.0f} mm), servo release above it", "box", (cl, cw, ch), (x_cargo, 0.0, -ch / 2 - 30), "#8a5620", "cargo", None))
        items.append(Placed("legs", f"Landing gear height ≥ {ch + 40:.0f} mm", "box", (plate * 1.2, 10.0, ch + 40), (0.0, 0.0, -(ch + 40) / 2), "#444444", "frame", cid("frame"), opacity=0.5))
    kit = comp("fibre_kit")
    if kit is not None:
        sd = max(60.0, (kit.spool_mass_g / 1.2) ** (1 / 3) * 2.2)
        x_spool = _x_of(policy, "spool_position_fraction", wb)
        items.append(Placed("spool", f"Fibre spool {kit.length_m / 1000:g} km, {kit.spool_mass_g:.0f} g, pays out aft", "cylinder", (sd, sd, sd * 0.8), (x_spool, 0.0, -sd * 0.4 - 8), "#9ba6ac", "fibre_kit", cid("fibre_kit")))
    x_fwd = _x_of(policy, "compute_position_fraction", wb)
    cmp_ = comp("compute")
    if cmp_ is not None:
        cl2, cw2, ch2 = (cmp_.dims.l_mm, cmp_.dims.w_mm, cmp_.dims.h_mm) if cmp_.dims else (100.0, 80.0, 30.0)
        items.append(Placed("compute", f"Onboard computer: {cmp_.name}", "box", (cl2, cw2, ch2), (x_fwd, 0.0, z_top + ch2 / 2), "#6b4fbb", "compute", cid("compute")))
        z_top += ch2 + 2
    for role, color, label in (("camera", "#c0392b", "Camera"), ("cam_fwd", "#c0392b", "Forward camera"), ("cam_down", "#c0392b", "Downward camera (global shutter)")):
        c = comp(role)
        if c is not None:
            w = c.body_width_mm or 20.0
            pos = (-(plate / 2 + w / 2), 0.0, 10.0) if role != "cam_down" else (x_fwd, 0.0, -12.0)
            items.append(Placed(role, f"{label}: {c.name}", "box", (w, w, w), pos, color, role, c.id))
    k = 0
    for role, color, label in (("vtx", "#777777", "Video transmitter"), ("receiver", "#999999", "Receiver"), ("rangefinder", "#2e7f74", "Rangefinder"),
                               ("optical_flow", "#2e7f74", "Optical-flow sensor"), ("release", "#8a5620", "Cargo release"),
                               ("pdb", "#555555", "Power distribution board"), ("gps", "#eeeeee", "GPS")):
        c = comp(role)
        if c is not None:
            items.append(Placed(role, f"{label}: {c.name}", "box", (30.0, 20.0, 10.0), (0.0, -(plate / 2 + 15), 10.0 + 12.0 * k), color, role, c.id))
            k += 1
    cg_items = _mass_items(build, policy, wb)
    cg = estimate_cg(wb, cg_items, policy.cg_envelope_fraction)
    if p.cg_offset_mm_full is not None and p.cg_offset_mm_empty is not None:
        # the engine's own CG (ENG-041, assembly.cg_for) is the single source of truth; the drawing shows exactly what the proof checked
        env = policy.cg_envelope_fraction * wb
        pack_mass = next((m.mass_g for m in build.mass_table if "pack" in m.item.lower() or "battery" in m.item.lower()), 0.0)
        shift = -p.cg_offset_mm_full * p.auw_g / pack_mass if pack_mass else 0.0
        inside = abs(p.cg_offset_mm_full) <= env + 1e-9 and abs(p.cg_offset_mm_empty) <= env + 1e-9
        cg = CGResult(wb, env, p.cg_offset_mm_full, p.cg_offset_mm_empty, inside, shift, cg_items,
                      [] if inside else [f"CG {p.cg_offset_mm_full:.0f} mm at take-off / {p.cg_offset_mm_empty:.0f} mm at the end is outside the +/-{env:.0f} mm envelope; move the pack {shift:+.0f} mm (aft positive)"])
    for it in items:
        if it.id == "battery":
            it.mass_g = next((m.mass_g for m in build.mass_table if "pack" in m.item.lower() or "battery" in m.item.lower()), None)
    notes += cg.notes
    return Placement(wb, arm_len, d_prop, wb + d_prop, plate, n, items, cg, notes)


# ----------------------------------------------------------------------------- SVG drawings
def _esc(s: str) -> str:
    return html.escape(s, quote=True)


def placement_svg(pl: Placement, view: str = "top", width_px: int = 900) -> str:
    """Top or side view with dimensions and the CG marker; everything in the SVG is in mm scaled to the page."""
    if view not in ("top", "side"):
        raise ValueError("view is 'top' or 'side'")
    span = pl.overall_diameter_mm * 1.25
    zs = [i.pos[2] + i.size[2] / 2 for i in pl.items] + [i.pos[2] - i.size[2] / 2 for i in pl.items]
    z_min, z_max = min(zs) - 40, max(zs) + 40
    height_px = int(width_px * 0.75) if view == "top" else int(width_px * (z_max - z_min) / span) + 120
    scale = (width_px - 80) / span  # px per mm
    cx = width_px / 2.0
    cy = (height_px - 60) / 2.0 if view == "top" else height_px - 60 - (0 - z_min) * scale

    def X(x_mm: float) -> float:
        return cx + x_mm * scale

    def Y(v_mm: float) -> float:
        return cy + v_mm * scale if view == "top" else cy - v_mm * scale

    out: list[str] = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width_px}" height="{height_px}" viewBox="0 0 {width_px} {height_px}" font-family="system-ui, sans-serif" font-size="12" data-view="{view}" data-wheelbase-mm="{pl.wheelbase_mm:.0f}" data-cg-takeoff-mm="{pl.cg.x_takeoff_mm:.1f}" data-cg-end-mm="{pl.cg.x_end_mm:.1f}" data-cg-envelope-mm="{pl.cg.envelope_mm:.1f}">',
                      '<rect width="100%" height="100%" fill="#fbfbfd"/>',
                      f'<text x="16" y="22" font-size="15" font-weight="600">Rotorforge placement, {view} view</text>',
                      f'<text x="16" y="40" fill="#555">x increases aft, mm; wheelbase {pl.wheelbase_mm:.0f} mm, overall {pl.overall_diameter_mm:.0f} mm across propeller tips, {pl.rotors} rotors</text>']
    order = {"disc": 0, "box": 1, "cylinder": 2}
    for it in sorted(pl.items, key=lambda i: (order.get(i.shape, 1), i.pos[2])):
        l, w, h = it.size
        op = f' fill-opacity="{it.opacity}"' if it.opacity else ""
        title = f"<title>{_esc(it.label or it.id)}</title>"
        if view == "top":
            if it.shape in ("cylinder", "disc"):
                out.append(f'<circle id="{_esc(it.id)}" cx="{X(it.pos[0]):.1f}" cy="{Y(it.pos[1]):.1f}" r="{l / 2 * scale:.1f}" fill="{it.color}"{op} stroke="#223" stroke-width="0.6">{title}</circle>')
            else:
                rot = f' transform="rotate({math.degrees(it.rot_z):.1f} {X(it.pos[0]):.1f} {Y(it.pos[1]):.1f})"' if it.rot_z else ""
                out.append(f'<rect id="{_esc(it.id)}" x="{X(it.pos[0]) - l / 2 * scale:.1f}" y="{Y(it.pos[1]) - w / 2 * scale:.1f}" width="{l * scale:.1f}" height="{w * scale:.1f}" fill="{it.color}"{op} stroke="#223" stroke-width="0.6"{rot}>{title}</rect>')
        else:
            if it.id.startswith("arm_") and it.rot_z:
                continue  # arms foreshorten in the side view; the plate and motors show the span
            out.append(f'<rect id="{_esc(it.id)}" x="{X(it.pos[0]) - l / 2 * scale:.1f}" y="{Y(it.pos[2] + h / 2):.1f}" width="{l * scale:.1f}" height="{h * scale:.1f}" fill="{it.color}"{op} stroke="#223" stroke-width="0.6">{title}</rect>')
    # dimensions
    def dim(x1: float, y1: float, x2: float, y2: float, text: str, dy: float = -6) -> None:
        out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#c0392b" stroke-width="1" marker-end="url(#a)" marker-start="url(#a)"/>')
        out.append(f'<text x="{(x1 + x2) / 2:.1f}" y="{(y1 + y2) / 2 + dy:.1f}" text-anchor="middle" fill="#c0392b" class="dimension">{_esc(text)}</text>')

    out.append('<defs><marker id="a" markerWidth="6" markerHeight="6" refX="3" refY="3" orient="auto"><circle cx="3" cy="3" r="2" fill="#c0392b"/></marker></defs>')
    motors = [i for i in pl.items if i.id.startswith("motor_")]
    if view == "top" and len(motors) >= 2:
        far = max(motors, key=lambda m: math.hypot(m.pos[0] - motors[0].pos[0], m.pos[1] - motors[0].pos[1]))
        dim(X(motors[0].pos[0]), Y(motors[0].pos[1]), X(far.pos[0]), Y(far.pos[1]), f"wheelbase {pl.wheelbase_mm:.0f} mm")
        yb = Y(pl.overall_diameter_mm / 2) + 18
        dim(X(-pl.overall_diameter_mm / 2), yb, X(pl.overall_diameter_mm / 2), yb, f"overall {pl.overall_diameter_mm:.0f} mm across propeller tips", dy=16)
        dim(X(0), Y(0), X(motors[0].pos[0]), Y(motors[0].pos[1]), f"arm {pl.arm_length_mm:.0f} mm", dy=-10)
    if view == "side":
        xr = X(pl.overall_diameter_mm / 2) + 14
        dim(xr, Y(0), xr, Y(z_min + 40), f"ground clearance {abs(z_min + 40):.0f} mm", dy=-4)
        cargo = pl.by_id("cargo")
        if cargo is not None:
            xl = X(cargo.pos[0] - cargo.size[0] / 2) - 14
            dim(xl, Y(cargo.pos[2] + cargo.size[2] / 2), xl, Y(cargo.pos[2] - cargo.size[2] / 2), f"cargo {cargo.size[2]:.0f} mm", dy=-4)
    # CG envelope and markers (longitudinal; drawn on the centreline of the top view, on the plate of the side view)
    env = pl.cg.envelope_mm
    yc = Y(0) if view == "top" else Y(3)
    out.append(f'<rect id="cg-envelope" x="{X(-env):.1f}" y="{yc - 10:.1f}" width="{2 * env * scale:.1f}" height="20" fill="#2e7f74" fill-opacity="0.18" stroke="#2e7f74" stroke-dasharray="4 3"><title>CG envelope ±{env:.0f} mm</title></rect>')
    for key, x_mm, color, label in (("cg-takeoff", pl.cg.x_takeoff_mm, "#1d4ed8", "CG take-off"), ("cg-end", pl.cg.x_end_mm, "#7c3aed", "CG end of mission")):
        px, py = X(x_mm), yc
        out.append(f'<g id="{key}" class="cg-marker" data-x-mm="{x_mm:.1f}"><circle cx="{px:.1f}" cy="{py:.1f}" r="7" fill="none" stroke="{color}" stroke-width="2"/>'
                   f'<line x1="{px - 10:.1f}" y1="{py:.1f}" x2="{px + 10:.1f}" y2="{py:.1f}" stroke="{color}" stroke-width="2"/><line x1="{px:.1f}" y1="{py - 10:.1f}" x2="{px:.1f}" y2="{py + 10:.1f}" stroke="{color}" stroke-width="2"/>'
                   f'<text x="{px + 12:.1f}" y="{py - 12 if key == "cg-takeoff" else py + 24:.1f}" fill="{color}">{_esc(label)} {x_mm:+.0f} mm</text></g>')
    status = "inside" if pl.cg.inside else f"OUTSIDE the envelope: move the pack {pl.cg.pack_shift_to_centre_mm:+.0f} mm"
    out.append(f'<text x="16" y="{height_px - 28}" fill="#333">CG envelope ±{env:.0f} mm ({status}); take-off {pl.cg.x_takeoff_mm:+.0f} mm, end of mission {pl.cg.x_end_mm:+.0f} mm.</text>')
    legend = [i for i in pl.items if i.label]
    out.append(f'<text x="16" y="{height_px - 10}" fill="#555" font-size="11">' + _esc("; ".join(i.label for i in legend[:6]) + (f"; and {len(legend) - 6} more" if len(legend) > 6 else "")) + "</text>")
    out.append("</svg>")
    return "\n".join(out)
