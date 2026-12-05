"""Bill of materials in three buckets, scaled to a batch, with a spares policy that invents nothing.

Spares (DECISIONS.md §5): battery count from the sortie schedule and charge time;
propellers as consumables at a user-set rate; everything else 0 unless the user sets it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from ..schema import Build


@dataclass
class SparesPolicy:
    prop_sets_per_aircraft: float = 0.0  # extra full sets of propellers per aircraft (user sets; training schools use 2-5)
    extra_packs_per_aircraft: int = 0  # user-set extra packs beyond the schedule-derived count
    sorties_per_day: int = 1
    flight_min_per_sortie: float | None = None  # defaults to the build's hover endurance
    charge_time_min: float = 60.0  # 1C charge of a LiPo, roughly; set from the charger
    turnaround_min: float = 10.0
    other_spares: dict[str, float] = field(default_factory=dict)  # role -> extra units per aircraft, user-set


@dataclass
class BomLine:
    bucket: str
    role: str
    component_id: str
    name: str
    per_aircraft: float
    spares_per_aircraft: float
    total_units: float
    unit_price_usd: float | None
    line_usd: float | None
    store: str | None
    url: str | None
    note: str = ""


def packs_needed(build: Build, sp: SparesPolicy) -> tuple[int, str]:
    """How many packs keep one aircraft flying the schedule: a pack is busy for flight + charge + turnaround."""
    flight = sp.flight_min_per_sortie or build.performance.hover_min
    cycle = flight + sp.charge_time_min + sp.turnaround_min
    # sorties start every (day_minutes / sorties_per_day); a pack can serve one sortie per cycle
    day_min = 8 * 60.0
    interval = day_min / max(sp.sorties_per_day, 1)
    n = max(1, math.ceil(cycle / max(interval, 1e-9)))
    return n, f"{sp.sorties_per_day} sorties/day, {flight:.0f} min flight + {sp.charge_time_min:.0f} min charge + {sp.turnaround_min:.0f} min turnaround, so {n} pack(s) in rotation"


def bom(build: Build, quantity: int, sp: SparesPolicy | None = None) -> tuple[list[BomLine], dict]:
    sp = sp or SparesPolicy()
    lines: list[BomLine] = []
    n_packs, pack_note = packs_needed(build, sp)
    life_packs = build.performance.packs_over_life  # ENG-133: packs consumed over the design life at the datasheet cycle life
    for p in build.parts:
        spares = 0.0
        note = ""
        if p.role == "propeller":
            spares = p.quantity * sp.prop_sets_per_aircraft
            note = f"{sp.prop_sets_per_aircraft:g} spare set(s) per aircraft (user policy)"
        elif p.role == "battery":
            # a pack in rotation is one flight's set: every battery the aircraft carries, in series and in parallel
            rotation = ((n_packs - 1) + sp.extra_packs_per_aircraft) * p.quantity
            spares = rotation
            note = pack_note + (f", each a set of {p.quantity:g} batteries" if p.quantity > 1 else "")
            if life_packs:
                over_life = life_packs * p.quantity - p.quantity  # replacements beyond the first set over the airframe's life
                if over_life > spares:
                    spares = over_life
                    note += f"; {build.performance.design_life_flights} flights at a cycle life of {build.performance.pack_cycle_life} consume {life_packs} pack(s) per slot over the airframe's life"
                else:
                    note += f"; the {life_packs} pack(s) the design life consumes are covered by the rotation"
            elif build.performance.design_life_flights:
                note += "; pack cycle life not published, packs over the design life not counted"
        elif p.role in sp.other_spares:
            spares = sp.other_spares[p.role]
            note = "user-set spares"
        per_unit = p.quantity + spares
        if p.bucket == "aircraft":
            total = per_unit * quantity
        elif p.bucket == "ground_kit":
            total = per_unit  # one kit per operator; the user scales this separately
        else:
            total = per_unit
        line_usd = (p.unit_price_usd * total) if p.unit_price_usd is not None else None
        if p.out_of_stock and p.last_price_usd is not None:  # listed but out of stock when read: unpriced, its last price named
            note = (note + "; " if note else "") + f"out of stock when read; last ${p.last_price_usd:,.2f} at {p.store or 'the store'} on {p.price_retrieved_at}"
        lines.append(BomLine(p.bucket, p.role, p.component_id, p.name, p.quantity, spares, total, p.unit_price_usd, line_usd, p.store, p.url, note))
    totals: dict[str, Any] = {}
    for b in ("aircraft", "ground_kit", "fleet"):
        known = [l.line_usd for l in lines if l.bucket == b and l.line_usd is not None]
        unknown = [l.name for l in lines if l.bucket == b and l.line_usd is None]
        # a bucket of lines none of which has a price has no total: None, never $0 (ENG-159); `unpriced` names the lines left out
        totals[b] = {"usd": round(sum(known), 2) if known or not unknown else None, "unpriced": unknown}
    totals["quantity"] = quantity
    totals["packs_per_aircraft"] = n_packs + sp.extra_packs_per_aircraft
    totals["packs_over_life"] = life_packs
    return lines, totals
