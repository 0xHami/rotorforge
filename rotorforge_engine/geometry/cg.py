"""Longitudinal centre-of-gravity estimate from placement rules (ENG-041).

The motor circle is symmetric, so frame, motors, ESCs and propellers sit on the centre. Pack,
cargo, spool and forward avionics sit where the policy's placement fractions put them (as a
fraction of half the wheelbase; positive aft). The CG is computed with the spool full and the
cargo on board (take-off) and with the fibre paid out and the cargo released (end of mission);
both must stay inside the policy envelope. Placement is a rule the builder can change, so a CG
outside the envelope is a WARN that states the pack shift that would centre it, never a FAIL.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class CGItem:
    name: str
    mass_g: float
    x_mm: float  # longitudinal position, positive aft of the motor-circle centre
    present_at_takeoff: bool = True
    present_at_end: bool = True


@dataclass
class CGResult:
    wheelbase_mm: float
    envelope_mm: float
    x_takeoff_mm: float
    x_end_mm: float
    inside: bool
    pack_shift_to_centre_mm: float  # move the pack by this (positive aft) to put the take-off CG on the centre
    items: list[CGItem] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _cg(items: list[CGItem], at_takeoff: bool) -> float:
    sel = [i for i in items if (i.present_at_takeoff if at_takeoff else i.present_at_end)]
    m = sum(i.mass_g for i in sel)
    if m <= 0:
        return 0.0
    return sum(i.mass_g * i.x_mm for i in sel) / m


def estimate_cg(wheelbase_mm: float, items: list[CGItem], envelope_fraction: float) -> CGResult:
    """CG at take-off and at the end of the mission, the envelope, and the pack shift that centres it."""
    env = envelope_fraction * wheelbase_mm
    x0 = _cg(items, True)
    x1 = _cg(items, False)
    inside = abs(x0) <= env + 1e-9 and abs(x1) <= env + 1e-9
    pack = [i for i in items if i.name == "pack"]
    shift = 0.0
    if pack and pack[0].mass_g > 0:
        total = sum(i.mass_g for i in items if i.present_at_takeoff)
        shift = -x0 * total / pack[0].mass_g
    notes = []
    if not inside:
        notes.append(f"CG {x0:.0f} mm at take-off / {x1:.0f} mm at the end of the mission is outside the +/-{env:.0f} mm envelope; move the pack {shift:+.0f} mm (aft positive)")
    return CGResult(wheelbase_mm, env, x0, x1, inside, shift, items, notes)
