"""Parametric parts nobody sells (OUT-018): specifications from the chosen parts' dimensions, geometry through CadQuery.

Two layers. `planned_parts()` is pure Python: it decides which printed or machined parts this build needs (spool mount
for the fibre kit, release bracket, camera mount, computer tray, landing-gear extension for the cargo height, the frame
specification plate and motor plates when no catalogue frame fits) and sizes them from the parts' own dimensions and
the policy's bracket rules; every size carries where it came from. `build_part()` turns a specification into a CadQuery
solid and `export_part()` writes STEP and STL; CadQuery is imported lazily, so the engine imports without it and the
guide can list the parts without a CAD kernel. Materials and print settings come from `materials.py` (OUT-019).
"""
from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..catalog.store import Catalogue
from ..policy import Policy
from ..schema import Build, RequirementSet
from .materials import PrintSettings, print_settings
from .placement import placement

STANDARD_SERVO_MM = (40.5, 20.0, 38.0)  # a standard-size servo body (l, w, h); the release's own dims replace it when published


@dataclass
class PartSpec:
    kind: str
    name: str
    dims: dict[str, float]
    sources: dict[str, str]  # dimension -> where it came from (catalogue field, requirement, policy, estimate)
    print_settings: PrintSettings
    notes: list[str] = field(default_factory=list)

    @property
    def expected_bbox(self) -> tuple[float, float, float]:
        d = self.dims
        return (d["bbox_l"], d["bbox_w"], d["bbox_h"])

    def as_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["print_settings"] = self.print_settings.as_dict()
        out["expected_bbox_mm"] = list(self.expected_bbox)
        return out


def _screw_mm(mount_screw: str | None) -> float:
    m = re.match(r"M(\d+(?:\.\d+)?)", mount_screw or "")
    return float(m.group(1)) if m else 3.0


def _pattern_mm(patterns: list[str]) -> float | None:
    for pat in patterns:
        m = re.match(r"(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)", pat)
        if m:
            return float(m.group(1))
    return None


def planned_parts(build: Build, req: RequirementSet, cat: Catalogue | None, policy: Policy | None = None) -> list[PartSpec]:
    """The parts this build needs printed or machined, sized from the chosen components. Pure: no CAD kernel."""
    policy = policy or Policy()
    roles = {pt.role: pt for pt in build.parts}
    pl = placement(build, req, cat, policy)

    def comp(role: str):
        pt = roles.get(role)
        if pt is None or cat is None or pt.component_id.startswith("SPEC-"):
            return None
        return cat.components.get(pt.component_id)

    out: list[PartSpec] = []
    t0, tk = policy.printed_bracket_base_mm, policy.printed_bracket_mm_per_kg

    kit = comp("fibre_kit")
    spool = pl.by_id("spool")
    if kit is not None and spool is not None:
        sd, sh = spool.size[0], spool.size[2]
        t = round(t0 + tk * kit.spool_mass_g / 1000.0, 1)
        plate_l, plate_w = round(sd + 30, 1), 60.0
        cradle_h = round(sd * 0.3 + t, 1)
        out.append(PartSpec("spool_mount", f"Spool mount for {kit.name}", {"spool_diameter": round(sd, 1), "spool_height": round(sh, 1), "wall": t, "plate_l": plate_l, "plate_w": plate_w,
                                                                           "cradle_h": cradle_h, "hole": 3.4, "bbox_l": plate_l, "bbox_w": plate_w, "bbox_h": round(t + cradle_h, 1)},
                            {"spool_diameter": "estimated from the kit's spool mass at 1.2 g/cm3 (no spool dims in the catalogue)", "wall": f"policy printed_bracket_base_mm {t0} + {tk}/kg x {kit.spool_mass_g / 1000:.2f} kg",
                             "hole": "M3 clearance"}, print_settings("spool_mount"), ["two straps over the saddle hold the canister; fibre pays out aft"]))

    rel = comp("release")
    if rel is not None or build.performance.cargo_g > 0:
        sl, sw, shh = (rel.dims.l_mm, rel.dims.w_mm, rel.dims.h_mm) if (rel is not None and rel.dims) else STANDARD_SERVO_MM
        load = (rel.rated_load_kg if rel is not None else build.performance.cargo_g / 1000.0)
        t = round(t0 + tk * load, 1)
        out.append(PartSpec("release_bracket", f"Release bracket for {rel.name if rel is not None else 'the cargo release'}", {"servo_l": sl, "servo_w": sw, "servo_h": shh, "wall": t, "flange": 12.0, "hole": 3.4,
                                                                                                                                   "bbox_l": round(sl + 2 * t + 24, 1), "bbox_w": round(sw + 2 * t, 1), "bbox_h": round(shh + t, 1)},
                            {"servo": "release dims from the catalogue" if (rel is not None and rel.dims) else "standard servo body 40.5 x 20 x 38 mm (no dims in the catalogue)",
                             "wall": f"policy printed_bracket_base_mm {t0} + {tk}/kg x {load:.2f} kg rated load"}, print_settings("release_bracket"),
                            ["test under twice the cargo on the ground before flight"]))

    cam = comp("camera") or comp("cam_fwd")
    if cam is not None:
        w = (cam.body_width_mm or 20.0) + 1.0
        t = 3.0
        out.append(PartSpec("camera_mount", f"Camera mount for {cam.name}", {"inner": round(w, 1), "wall": t, "pivot_hole": 2.2, "bbox_l": round(w + 2 * t, 1), "bbox_w": round(w + 2 * t, 1), "bbox_h": round(w, 1)},
                            {"inner": f"camera body width {cam.body_width_mm or 20:g} mm + 1 mm clearance" + ("" if cam.body_width_mm else " (width not in the catalogue: 20 mm assumed)"), "wall": "3 mm, policy-free: a camera cage carries no load"},
                            print_settings("camera_mount"), ["tilt on the pivot screws; lock with a nylon nut"]))

    cmp_ = comp("compute")
    if cmp_ is not None:
        cl, cw, _ch = (cmp_.dims.l_mm, cmp_.dims.w_mm, cmp_.dims.h_mm) if cmp_.dims else (100.0, 80.0, 30.0)
        standoff = 6.0
        out.append(PartSpec("compute_tray", f"Tray for {cmp_.name}", {"module_l": cl, "module_w": cw, "standoff": standoff, "plate": 3.0, "hole": 2.6, "bbox_l": round(cl + 10, 1), "bbox_w": round(cw + 10, 1), "bbox_h": round(3.0 + standoff, 1)},
                            {"module": "compute dims from the catalogue" if cmp_.dims else "100 x 80 x 30 mm assumed (no dims in the catalogue)", "standoff": "6 mm for airflow under the module"},
                            print_settings("compute_tray"), ["the computer runs warm: leave the underside open"]))

    frame = comp("frame")
    legs = pl.by_id("legs")
    if legs is not None:
        needed = legs.size[2]
        existing = (frame.landing_gear_height_mm if frame is not None and frame.landing_gear_height_mm else 0.0)
        if needed > existing + 1e-6:
            tube = (frame.arm_tube_diameter_mm if frame is not None and frame.arm_tube_diameter_mm else 16.0)
            h = round(needed - existing, 1)
            od = round(tube + 8, 1)
            out.append(PartSpec("landing_gear_extension", "Landing-gear extension", {"height": h, "tube": tube, "od": od, "foot": round(od * 1.6, 1), "foot_t": 4.0, "clamp_hole": 3.4,
                                                                                    "bbox_l": round(od * 1.6, 1), "bbox_w": round(od * 1.6, 1), "bbox_h": h},
                                {"height": f"landing gear needed {needed:.0f} mm (cargo height + 40) minus the frame's {existing:.0f} mm", "tube": "frame arm tube diameter" if (frame is not None and frame.arm_tube_diameter_mm) else "16 mm assumed (no tube diameter in the catalogue)"},
                                print_settings("landing_gear_extension"), ["four, one per leg; a hard landing is the design case"]))

    if roles.get("frame") is not None and roles["frame"].component_id.startswith("SPEC-"):
        motor = comp("motor") or (comp("powertrain").motor if comp("powertrain") else None)
        pattern = _pattern_mm(list(getattr(motor, "mount_patterns", []) or [])) or 30.0
        screw = _screw_mm(getattr(motor, "mount_screw", None))
        plate = pl.plate_mm
        tube = max(16.0, round(pl.wheelbase_mm * 0.02, 1))
        out.append(PartSpec("frame_spec_plate", f"Frame specification: centre plate for {pl.rotors} arms", {"plate": round(plate, 1), "thickness": 4.0, "arms": pl.rotors, "tube": tube, "arm_bolt_hole": 4.3, "centre_hole": 20.0,
                                                                                                            "bbox_l": round(plate, 1), "bbox_w": round(plate, 1), "bbox_h": 4.0},
                            {"plate": "placement plate (28 % of the wheelbase, min 60 mm)", "tube": "2 % of the wheelbase, min 16 mm (estimate; no catalogue frame fits)", "arm_bolt_hole": "M4 clearance"},
                            print_settings("frame_spec_plate"), ["a printed plate is a jig and a test article; the flying plate is machined carbon or aluminium", f"arm tubes {tube:g} mm, arm length {pl.arm_length_mm:.0f} mm"]))
        out.append(PartSpec("motor_plate", f"Motor mount plate, pattern {pattern:g} mm", {"pattern": pattern, "plate": round(pattern + 16, 1), "thickness": 4.0, "screw_hole": round(screw + 0.4, 1), "tube": tube,
                                                                                         "bbox_l": round(pattern + 16, 1), "bbox_w": round(pattern + 16, 1), "bbox_h": 4.0},
                            {"pattern": "motor mount pattern from the catalogue" if motor is not None and motor.mount_patterns else "30 mm assumed", "screw_hole": f"M{screw:g} clearance"},
                            print_settings("frame_spec_plate"), [f"{pl.rotors} plates, one per arm end"]))
    return out


def build_part(spec: PartSpec):
    """A CadQuery solid for the specification. Raises RuntimeError with the install hint when CadQuery is missing."""
    try:
        import cadquery as cq
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("pip install cadquery (the 'cad' extra) to build geometry; the specifications work without it") from e
    d = spec.dims
    k = spec.kind
    if k == "spool_mount":
        t, L, W, sd, ch = d["wall"], d["plate_l"], d["plate_w"], d["spool_diameter"], d["cradle_h"]
        plate = cq.Workplane("XY").box(L, W, t, centered=(True, True, False))
        plate = plate.faces("<Z").workplane().rect(L - 16, W - 16, forConstruction=True).vertices().hole(d["hole"])
        cradles = cq.Workplane("XY")
        for x in (-(sd / 2 + t / 2 + 2), sd / 2 + t / 2 + 2):
            cradles = cradles.union(cq.Workplane("XY").box(t, W, ch, centered=(True, True, False)).translate((x, 0, t)))
        saddle = cq.Workplane("XZ").circle(sd / 2).extrude(W, both=True).translate((0, 0, t + ch + sd / 2 - ch * 0.5))
        return plate.union(cradles).cut(saddle)
    if k == "release_bracket":
        sl, sw, sh, t, fl = d["servo_l"], d["servo_w"], d["servo_h"], d["wall"], d["flange"]
        body = cq.Workplane("XY").box(sl + 2 * t, sw + 2 * t, sh + t, centered=(True, True, False))
        pocket = cq.Workplane("XY").box(sl, sw, sh, centered=(True, True, False)).translate((0, 0, t))
        body = body.cut(pocket)
        flange = cq.Workplane("XY").box(sl + 2 * t + 2 * fl, sw + 2 * t, t, centered=(True, True, False))
        flange = flange.faces(">Z").workplane().pushPoints([(-(sl / 2 + t + fl / 2), 0), (sl / 2 + t + fl / 2, 0)]).hole(d["hole"])
        return body.union(flange)
    if k == "camera_mount":
        w, t = d["inner"], d["wall"]
        outer = cq.Workplane("XY").box(w + 2 * t, w + 2 * t, w, centered=(True, True, False))
        inner = cq.Workplane("XY").box(w, w + 2 * t + 2, w + 2, centered=(True, True, False)).translate((0, 0, t))
        cage = outer.cut(inner)
        return cage.faces(">Y").workplane(centerOption="CenterOfBoundBox").hole(d["pivot_hole"])
    if k == "compute_tray":
        L, W, p, s = d["module_l"] + 10, d["module_w"] + 10, d["plate"], d["standoff"]
        tray = cq.Workplane("XY").box(L, W, p, centered=(True, True, False))
        pts = [(x, y) for x in (-(d["module_l"] / 2 - 3.5), d["module_l"] / 2 - 3.5) for y in (-(d["module_w"] / 2 - 3.5), d["module_w"] / 2 - 3.5)]
        bosses = tray.faces(">Z").workplane().pushPoints(pts).circle(3.0).extrude(s)
        return bosses.faces(">Z").workplane().pushPoints(pts).hole(d["hole"], depth=s + p)
    if k == "landing_gear_extension":
        h, tube, od, foot, ft = d["height"], d["tube"], d["od"], d["foot"], d["foot_t"]
        sleeve = cq.Workplane("XY").circle(od / 2).extrude(h)
        bore = cq.Workplane("XY").circle((tube + 0.3) / 2).extrude(h - ft).translate((0, 0, ft))
        footp = cq.Workplane("XY").circle(foot / 2).extrude(ft)
        part = sleeve.union(footp).cut(bore)
        clamp = cq.Workplane("YZ").circle(d["clamp_hole"] / 2).extrude(od, both=True).translate((0, 0, h * 0.75))  # a through hole across the sleeve (the curved face cannot host a workplane)
        return part.cut(clamp)
    if k == "frame_spec_plate":
        plate, th, arms, hole = d["plate"], d["thickness"], int(d["arms"]), d["arm_bolt_hole"]
        wp = cq.Workplane("XY").box(plate, plate, th, centered=(True, True, False))
        pts = []
        r = plate / 2 - 8
        for i in range(arms):
            ang = math.pi / arms + i * 2 * math.pi / arms
            for rr in (r, r - 14):
                pts.append((rr * math.cos(ang), rr * math.sin(ang)))
        wp = wp.faces(">Z").workplane().pushPoints(pts).hole(hole)
        return wp.faces(">Z").workplane().hole(d["centre_hole"])
    if k == "motor_plate":
        pat, plate, th = d["pattern"], d["plate"], d["thickness"]
        wp = cq.Workplane("XY").box(plate, plate, th, centered=(True, True, False))
        half = pat / 2
        return wp.faces(">Z").workplane().pushPoints([(-half, -half), (half, -half), (-half, half), (half, half)]).hole(d["screw_hole"]).faces(">Z").workplane().hole(8.0)
    raise ValueError(f"unknown part kind {k}")


def bounding_box_mm(solid) -> tuple[float, float, float]:
    bb = solid.val().BoundingBox()
    return (round(bb.xlen, 2), round(bb.ylen, 2), round(bb.zlen, 2))


def export_part(spec: PartSpec, out_dir: str | Path) -> dict[str, Any]:
    """Build and write `<kind>.step` and `<kind>.stl`; returns the paths and the measured bounding box."""
    import cadquery as cq

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    solid = build_part(spec)
    step = out / f"{spec.kind}.step"
    stl = out / f"{spec.kind}.stl"
    cq.exporters.export(solid, str(step))
    cq.exporters.export(solid, str(stl))
    return {"kind": spec.kind, "step": str(step), "stl": str(stl), "bbox_mm": list(bounding_box_mm(solid)), "expected_bbox_mm": list(spec.expected_bbox)}
