"""Materials and print settings for the printed parts (OUT-019): a small table with a meaning per entry, policy-like.

These are generic filament-class rules a workshop can start from, not measured properties of any one spool: walls,
infill and orientation per part kind, and the material each part defaults to. They never enter the physics or the
search. The guide prints them next to the part; the owner changes them here, with the reason in the note.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

MATERIALS: dict[str, dict[str, str]] = {
    "PETG": {"meaning": "tough, easy to print, softens around 80 °C: brackets and trays away from motors and ESCs", "nozzle_c": "235-250", "bed_c": "70-85", "notes": "dry the spool; 0.4 mm nozzle; avoid near heat sources"},
    "ASA": {"meaning": "UV and heat resistant to about 100 °C: outdoor parts and anything near warm electronics", "nozzle_c": "240-260", "bed_c": "90-110", "notes": "enclosure recommended against warping; ventilate"},
    "PA-CF": {"meaning": "stiff and strong carbon-filled nylon for load paths: spool mounts, release brackets, landing-gear extensions", "nozzle_c": "260-290", "bed_c": "60-90", "notes": "hardened nozzle; dry before printing; anneal per the spool's datasheet; hygroscopic"},
}


@dataclass
class PrintSettings:
    part_kind: str
    material: str
    orientation: str  # which face on the bed and why
    walls: int  # perimeters
    infill_pct: int
    infill_pattern: str
    layer_mm: float
    notes: str

    def as_dict(self) -> dict:
        d = asdict(self)
        d["material_meaning"] = MATERIALS[self.material]["meaning"]
        d["nozzle_c"] = MATERIALS[self.material]["nozzle_c"]
        d["bed_c"] = MATERIALS[self.material]["bed_c"]
        return d


_SETTINGS: dict[str, PrintSettings] = {
    "spool_mount": PrintSettings("spool_mount", "PA-CF", "base plate flat on the bed; saddle up, so layers run across the load path", 5, 50, "gyroid", 0.2, "the straps carry the spool; the plate carries the straps: no bridging over the saddle"),
    "release_bracket": PrintSettings("release_bracket", "PA-CF", "back plate flat; the servo pocket opens upward", 6, 60, "grid", 0.2, "load-bearing: walls over infill; chamfer the hole edges; test under 2x the cargo on the ground"),
    "camera_mount": PrintSettings("camera_mount", "ASA", "side plates flat; print the two halves separately", 3, 30, "gyroid", 0.16, "a loose fit is better than a cracked plate: the camera is held by the pivot screw"),
    "compute_tray": PrintSettings("compute_tray", "ASA", "tray flat, standoffs up", 3, 25, "gyroid", 0.2, "leave airflow under the module; the computer runs warm"),
    "landing_gear_extension": PrintSettings("landing_gear_extension", "PA-CF", "standing, sleeve axis vertical, so the tube load runs along the layers' long direction", 5, 40, "gyroid", 0.2, "thicken the foot; a hard landing is the design case"),
    "frame_spec_plate": PrintSettings("frame_spec_plate", "PA-CF", "flat", 6, 60, "grid", 0.2, "a printed plate is a jig and a test article; the flying plate is machined carbon or aluminium"),
}


def print_settings(part_kind: str, material: str | None = None) -> PrintSettings:
    """Settings for a part kind, with an optional material override (must be a known material)."""
    base = _SETTINGS[part_kind]
    if material is None:
        return base
    if material not in MATERIALS:
        raise ValueError(f"unknown material {material!r}; known: {', '.join(MATERIALS)}")
    return PrintSettings(base.part_kind, material, base.orientation, base.walls, base.infill_pct, base.infill_pattern, base.layer_mm, base.notes)


def materials_table() -> list[dict]:
    """The whole table for the guide and the admin page."""
    return [{"material": k, **v} for k, v in MATERIALS.items()]


PART_KINDS = tuple(_SETTINGS)
