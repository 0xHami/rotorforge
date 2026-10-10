"""Multirotor geometry: wheelbase from propeller diameter and arm count, tip clearance.

Motors sit on a circle whose diameter is the wheelbase W. Adjacent motors are a chord
apart: s = W * sin(pi / N). The propeller discs must not overlap and must keep a gap:
    s >= D + max(f * D, c_min)
"""
from __future__ import annotations

import math
from dataclasses import dataclass

IN_TO_M = 0.0254


@dataclass
class Geometry:
    arms: int
    prop_in: float
    wheelbase_mm: float
    adjacent_spacing_mm: float
    tip_clearance_mm: float
    arm_length_mm: float  # centre to motor axis
    min_wheelbase_mm: float
    footprint_mm: float  # overall span including propellers


def adjacent_spacing_mm(wheelbase_mm: float, arms: int) -> float:
    return wheelbase_mm * math.sin(math.pi / arms)


def min_wheelbase_mm(prop_in: float, arms: int, clearance_fraction: float, clearance_min_mm: float) -> float:
    d = prop_in * 25.4
    gap = max(clearance_fraction * d, clearance_min_mm)
    return (d + gap) / math.sin(math.pi / arms)


def geometry_for(prop_in: float, arms: int, wheelbase_mm: float | None,
                 clearance_fraction: float, clearance_min_mm: float) -> Geometry:
    """Geometry at a given wheelbase (a catalogue frame) or at the minimum wheelbase (a frame spec)."""
    wmin = min_wheelbase_mm(prop_in, arms, clearance_fraction, clearance_min_mm)
    w = wheelbase_mm if wheelbase_mm is not None else wmin
    s = adjacent_spacing_mm(w, arms)
    d = prop_in * 25.4
    return Geometry(
        arms=arms, prop_in=prop_in, wheelbase_mm=w, adjacent_spacing_mm=s,
        tip_clearance_mm=s - d, arm_length_mm=w / 2.0, min_wheelbase_mm=wmin, footprint_mm=w + d,
    )


def frame_fits(frame_wheelbase_mm: float, frame_max_prop_in: float, frame_arms: int,
               prop_in: float, arms: int, clearance_fraction: float, clearance_min_mm: float) -> tuple[bool, str]:
    if frame_arms != arms:
        return False, f"frame has {frame_arms} arms, layout needs {arms}"
    if prop_in > frame_max_prop_in + 1e-9:
        return False, f"frame takes up to {frame_max_prop_in} in, propeller is {prop_in} in"
    g = geometry_for(prop_in, arms, frame_wheelbase_mm, clearance_fraction, clearance_min_mm)
    if g.tip_clearance_mm < max(clearance_fraction * prop_in * 25.4, clearance_min_mm) - 1e-9:
        return False, f"tip clearance {g.tip_clearance_mm:.0f} mm at {frame_wheelbase_mm:.0f} mm wheelbase is below the policy minimum"
    return True, f"clearance {g.tip_clearance_mm:.0f} mm between adjacent tips"
