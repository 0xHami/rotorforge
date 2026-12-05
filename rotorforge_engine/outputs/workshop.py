"""The workshop parts picker rules layer (11_WORKSHOP: WSH-010, WSH-011, WSH-012, WSH-014).

From one or more builds, the quantity and the workshop variables (technicians, throughput, in-house parts) to the
equipment and consumables a shop needs to build and maintain them: per technician, per bench, propulsion test,
charging and safety, crimping, consumables scaled to units, storage, printer. Every line names the rule that produced
it and the spec a tool must meet; it is priced from a sourced catalogue tool that meets the spec (cheapest listing) or
left "unpriced" with the spec. Thresholds and margins live in the policy (`workshop_*`). Nothing is invented: counts
follow the rules, prices follow listings.
"""
from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field

from ..catalog.store import Catalogue
from ..electrical import wire_awg_for_current
from ..policy import Policy
from ..schema import Build, Category, RequirementSet, ToolCategory
from .bom import SparesPolicy, packs_needed
from .wiring import Wire, live_build, wiring

CHARGER_CLASSES = (6, 8, 12, 14, 16)
HEX_FOR_SCREW_MM = {2.0: 1.5, 2.5: 2.0, 3.0: 2.5, 4.0: 3.0, 5.0: 4.0}  # ISO 4762 socket-head screws: hex key by thread
HEAVY_CONNECTORS = ("AS150", "XT150", "QS8", "XT90")


@dataclass
class WorkshopInputs:
    cells_max: int  # the most cells in series any build's pack holds: what the bench sees (smoke stopper, meter, supply)
    pack_voltage_max_v: float
    pack_lead_awg: int | None  # thickest pack lead across the builds (smallest AWG number); None when no build's pack lead is verified
    max_motor_thrust_g: float | None  # the most thrust per motor the stand carries across the builds (stand_figure_g); None: unverified
    heaviest_auw_g: float
    screw_sizes_mm: list[float]
    connectors: list[str]
    packs_per_day: int  # packs that must be recharged per day across the fleet
    charge_time_min: float
    aircraft_total: int
    technicians: int
    throughput_per_week: float | None
    in_house_parts: bool
    footprint_mm: float
    part_types: int
    rotors_max: int
    wheelbase_mm_max: float
    heavy: bool  # any build with 8S or more, or more than four rotors
    wiring_rows: list[Wire] = field(default_factory=list)
    hours_per_aircraft: float = 0.0
    stand_note: str = ""  # why max_motor_thrust_g is unverified (the builds that carry no stand figure)
    pack_cells_max: int | None = None  # the most cells one battery holds: what a charger balances; None: every pack is one battery

    @property
    def charge_cells(self) -> int:
        """The cells a charger, a checker and a charging box must take: one battery's, since batteries in series are charged one by one."""
        return self.pack_cells_max or self.cells_max


# Why a build carries no stand figure (physics stand_thrust gives None), in the words the stand line and the guide say it with: nothing
# gives the figure, or a point measured below full throttle lies above everything that gives one (a lower limit sizes no stand).
NO_STAND_FIGURE = ("no upper estimate of it: no figure measured at full throttle on the propeller and no coefficient model, or a point measured "
                   "below full throttle above them")


def stand_figure_g(b: Build) -> float | None:
    """The thrust per motor the shop's stand carries for a build (WSH-010): the build's Performance.stand_thrust_g, on its propeller
    at the pack's full charge in the bench's air, an upper estimate (physics stand_thrust); a build read through `wiring.live_build`
    carries it where its stored selection still assembles. None where it carries none (`NO_STAND_FIGURE` says why): the stand line
    is unverified, never sized from a lower figure."""
    return b.performance.stand_thrust_g


def build_words(b: Build) -> str:
    """A build in a few words: layout, propeller, cells and all-up mass."""
    p = b.performance
    return f"the {b.layout} {p.prop_in:g} in {p.cells}S build ({p.auw_g / 1000.0:.2f} kg)"


@dataclass
class WorkshopLine:
    name: str
    subtype: str
    per: str  # technician | bench | shop | aircraft
    quantity: float
    unit: str
    rule: str
    priority: str  # must | nice
    spec: str
    component_id: str | None = None
    unit_price_usd: float | None = None
    line_usd: float | None = None
    store: str | None = None
    url: str | None = None
    note: str = ""


@dataclass
class WorkshopList:
    lines: list[WorkshopLine]
    layout: dict
    totals: dict
    inputs: dict
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"lines": [asdict(l) for l in self.lines], "layout": self.layout, "totals": self.totals, "inputs": self.inputs, "notes": self.notes}


def awg_number(gauge: str) -> int | None:
    m = re.match(r"(\d+)\s*AWG", gauge)
    return int(m.group(1)) if m else None


def inputs_from_builds(builds: list[tuple[Build, RequirementSet]], policy: Policy, cat: Catalogue | None, quantity: int | None = None, technicians: int = 1,
                       throughput_per_week: float | None = None, in_house_parts: bool = False, charge_time_min: float = 60.0) -> WorkshopInputs:
    """What the rules need, read from the builds and their catalogue parts (never guessed when the catalogue has the figure). Each
    build is read with its full-throttle figures (`wiring.live_build`: a stored build lacking one gets it from its stored selection);
    a figure no build gives leaves its rule unverified."""
    if not builds:
        raise ValueError("the workshop needs at least one build")
    builds = [(live_build(b, req, policy, cat), req) for b, req in builds]
    cells = max(b.performance.cells for b, _ in builds)
    own_cells = max(b.performance.cells // max(b.performance.packs_series, 1) for b, _ in builds)  # one battery's cells: what a charger balances
    v_max = max(b.performance.cells * 4.35 for b, _ in builds)
    rows: list[Wire] = []
    awgs: list[int] = []
    screws: set[float] = set()
    connectors: set[str] = set()
    packs_per_day = 0
    total_aircraft = 0
    hours = 0.0
    for b, req in builds:
        w = wiring(b, req, policy, cat)
        rows += w
        a = awg_number(w[0].gauge) if w else None
        if a is not None:
            awgs.append(a)
        q = quantity if quantity is not None else req.quantity
        total_aircraft += q
        n_packs, _ = packs_needed(b, SparesPolicy(sorties_per_day=req.sorties_per_day, charge_time_min=charge_time_min))
        packs_per_day += n_packs * q * max(b.performance.packs_series, 1)  # batteries in series are charged one by one
        hours += (policy.workshop_hours_per_large_aircraft if b.performance.auw_g >= 2000 else policy.workshop_hours_per_small_aircraft) * q
        if cat is not None:
            roles = {pt.role: pt for pt in b.parts}
            motor = cat.components.get(roles["motor"].component_id) if "motor" in roles and roles["motor"].component_id in cat.components else None
            pw = cat.components.get(roles["powertrain"].component_id) if "powertrain" in roles and roles["powertrain"].component_id in cat.components else None
            m = motor or (pw.motor if pw is not None else None)
            if m is not None and getattr(m, "mount_screw", None):
                mm = re.match(r"M(\d+(?:\.\d+)?)", m.mount_screw)
                if mm:
                    screws.add(float(mm.group(1)))
            bat = cat.components.get(roles["battery"].component_id) if "battery" in roles and roles["battery"].component_id in cat.components else None
            if bat is not None and getattr(bat, "connector", None):
                connectors.add(bat.connector)
    stands = [(b, stand_figure_g(b)) for b, _ in builds]
    unstood = [build_words(b) for b, g in stands if g is None]
    return WorkshopInputs(
        cells_max=cells, pack_cells_max=own_cells, pack_voltage_max_v=round(v_max, 1), pack_lead_awg=min(awgs) if len(awgs) == len(builds) else None,
        max_motor_thrust_g=None if unstood else max(g for _b, g in stands if g is not None),
        heaviest_auw_g=max(b.performance.auw_g for b, _ in builds), screw_sizes_mm=sorted(screws) or [3.0], connectors=sorted(connectors),
        packs_per_day=packs_per_day, charge_time_min=charge_time_min, aircraft_total=total_aircraft, technicians=max(1, technicians),
        throughput_per_week=throughput_per_week, in_house_parts=in_house_parts, footprint_mm=max(b.performance.overall_diameter_mm or b.performance.wheelbase_mm for b, _ in builds),
        part_types=len({pt.component_id for b, _ in builds for pt in b.parts}), rotors_max=max(b.performance.rotors for b, _ in builds),
        wheelbase_mm_max=max(b.performance.wheelbase_mm for b, _ in builds), heavy=any(b.performance.cells >= 8 or b.performance.rotors > 4 for b, _ in builds),
        wiring_rows=rows, hours_per_aircraft=hours / max(total_aircraft, 1),
        stand_note="" if not unstood else (f"unverified: {', '.join(unstood)} carr{'ies' if len(unstood) == 1 else 'y'} no thrust on the stand "
                                           f"({NO_STAND_FIGURE})"),
    )


# ----------------------------------------------------------------------------- catalogue matching
def _tools(cat: Catalogue | None, subtype: ToolCategory):
    if cat is None:
        return []
    return [t for t in cat.of(Category.TOOL) if getattr(t, "subtype", None) == subtype]


def _priced(cat: Catalogue, tool) -> tuple[float | None, str | None, str | None]:
    s = cat.summary(tool.id)
    return s.best_price_usd, s.best_store, s.best_listing_url


def _match(cat: Catalogue | None, subtype: ToolCategory, pred: Callable = lambda t: True):
    """The cheapest sourced tool of the subtype that meets the predicate; a tool without a price only when none is priced."""
    cands = [t for t in _tools(cat, subtype) if pred(t)]
    if not cands or cat is None:
        return None
    priced = [(cat.unit_price(t.id), t) for t in cands if cat.unit_price(t.id) is not None]
    return min(priced, key=lambda x: x[0])[1] if priced else cands[0]


def _line(cat: Catalogue | None, name: str, subtype: ToolCategory, per: str, qty: float, unit: str, rule: str, spec: str, priority: str = "must",
          pred: Callable = lambda t: True, note: str = "") -> WorkshopLine:
    tool = _match(cat, subtype, pred)
    line = WorkshopLine(name, subtype.value, per, qty, unit, rule, priority, spec, note=note)
    if tool is not None and cat is not None:
        price, store, url = _priced(cat, tool)
        line.component_id, line.name = tool.id, tool.name
        line.unit_price_usd, line.store, line.url = price, store, url
        line.line_usd = round(price * qty, 2) if price is not None else None
    return line


# ----------------------------------------------------------------------------- the rules (one function each, one test each)
def lead_words(inp: WorkshopInputs) -> str:
    """The pack leads' gauge in words: its AWG, or unverified where a build's pack lead is."""
    return f"{inp.pack_lead_awg} AWG" if inp.pack_lead_awg is not None else "an unverified gauge (a build's pack lead is unverified)"


def heavy_leads(inp: WorkshopInputs, policy: Policy) -> bool:
    """The pack leads are at or thicker than policy workshop_heavy_lead_awg; an unverified gauge counts as heavy, the tooling that
    also takes a thinner lead."""
    return inp.pack_lead_awg is None or inp.pack_lead_awg <= policy.workshop_heavy_lead_awg


def rule_per_technician(inp: WorkshopInputs, policy: Policy, cat: Catalogue | None) -> list[WorkshopLine]:
    n = inp.technicians
    heavy = heavy_leads(inp, policy)
    iron_w = policy.workshop_iron_w_heavy if heavy else policy.workshop_iron_w_small
    hexes = sorted({HEX_FOR_SCREW_MM.get(s, 2.5) for s in inp.screw_sizes_mm})
    awg = inp.pack_lead_awg
    return [
        _line(cat, "Soldering station", ToolCategory.SOLDERING, "technician", n, "pcs", "per_technician", f"≥ {iron_w:.0f} W" + (f" (pack leads are {lead_words(inp)})" if heavy else ""),
              pred=lambda t: (t.power_w or 0) >= iron_w),
        _line(cat, "Fume extractor", ToolCategory.REWORK, "technician", n, "pcs", "per_technician", "any", pred=lambda t: "fume" in t.name.lower()),
        _line(cat, "ESD mat and wrist strap", ToolCategory.ESD, "technician", n, "pcs", "per_technician", "mat + strap"),
        _line(cat, "Hex drivers and screwdrivers", ToolCategory.HAND_TOOLS, "technician", n, "pcs", "per_technician", f"hex {', '.join(f'{h:g}' for h in hexes)} mm for M{', M'.join(f'{s:g}' for s in inp.screw_sizes_mm)} screws",
              pred=lambda t: "hex" in t.name.lower() or "driver" in t.name.lower()),
        _line(cat, "Cutters, strippers, tweezers", ToolCategory.HAND_TOOLS, "technician", n, "pcs", "per_technician", f"strippers down to {lead_words(inp)}",
              pred=lambda t: awg is not None and ("cutter" in t.name.lower() or "stripper" in t.name.lower()) and (t.awg_min is None or t.awg_min <= awg)),
        _line(cat, "Multimeter", ToolCategory.MEASUREMENT, "technician", n, "pcs", "per_technician", f"DC ≥ {inp.pack_voltage_max_v:.0f} V", pred=lambda t: "multimeter" in t.name.lower()),
        _line(cat, "Smoke stopper", ToolCategory.BATTERY_SAFETY, "technician", n, "pcs", "per_technician", f"rated ≥ {inp.cells_max}S", pred=lambda t: "smoke" in t.name.lower() and (t.cells_max or 0) >= inp.cells_max),
    ]


def rule_per_bench(inp: WorkshopInputs, policy: Policy, cat: Catalogue | None) -> list[WorkshopLine]:
    benches = benches_for(inp)
    return [
        _line(cat, "Bench power supply", ToolCategory.POWER_SUPPLY, "bench", benches, "pcs", "per_bench", f"≥ {inp.pack_voltage_max_v:.0f} V", pred=lambda t: (t.voltage_max_v or 0) >= inp.pack_voltage_max_v),
        _line(cat, "Hot-air rework station", ToolCategory.REWORK, "bench", benches, "pcs", "per_bench", "any", pred=lambda t: "hot" in t.name.lower() or "rework" in t.name.lower()),
        _line(cat, "Microscope", ToolCategory.MEASUREMENT, "bench", benches, "pcs", "per_bench", "any", "nice", pred=lambda t: "microscope" in t.name.lower()),
        _line(cat, "Oscilloscope or 3-in-1 meter", ToolCategory.MEASUREMENT, "bench", benches, "pcs", "per_bench", "any", "nice", pred=lambda t: "scope" in t.name.lower() or "3-in-1" in t.name.lower()),
    ]


def benches_for(inp: WorkshopInputs) -> int:
    return max(1, math.ceil(inp.technicians / 2))


def rule_propulsion_test(inp: WorkshopInputs, policy: Policy, cat: Catalogue | None) -> list[WorkshopLine]:
    """The thrust stand rated policy workshop_stand_margin over the most thrust any motor makes on the stand (WSH-010); where a build
    carries no stand figure the rating is unverified, no stand is matched and the line stays unpriced. A tachometer and the precision
    scale over the heaviest all-up mass."""
    scale_g = inp.heaviest_auw_g * policy.workshop_scale_margin
    if inp.max_motor_thrust_g is None:
        stand = _line(cat, "Thrust stand", ToolCategory.THRUST_STAND, "shop", 1, "pcs", "propulsion_test",
                      f"rated above {policy.workshop_stand_margin:g} x the largest motor's thrust on the stand at full charge; {inp.stand_note}",
                      pred=lambda t: False)
    else:
        stand_g = inp.max_motor_thrust_g * policy.workshop_stand_margin
        stand = _line(cat, "Thrust stand", ToolCategory.THRUST_STAND, "shop", 1, "pcs", "propulsion_test",
                      f"rated ≥ {stand_g / 1000:.1f} kg ({policy.workshop_stand_margin:g} x the largest motor's {inp.max_motor_thrust_g / 1000:.1f} kg on the "
                      "stand at full charge)", pred=lambda t: (t.thrust_rating_g or 0) >= stand_g)
    return [
        stand,
        _line(cat, "Optical tachometer", ToolCategory.MEASUREMENT, "shop", 1, "pcs", "propulsion_test", "any", pred=lambda t: "tacho" in t.name.lower()),
        _line(cat, "Precision scale", ToolCategory.MEASUREMENT, "shop", 1, "pcs", "propulsion_test", f"capacity ≥ {scale_g / 1000:.1f} kg ({policy.workshop_scale_margin:g} x the heaviest all-up mass {inp.heaviest_auw_g / 1000:.1f} kg)",
              pred=lambda t: (t.capacity_g or 0) >= scale_g),
    ]


def charger_class_for(cells: int) -> int:
    return next((c for c in CHARGER_CLASSES if c >= cells), CHARGER_CLASSES[-1])


def charger_channels(packs_per_day: int, charge_time_min: float, hours_per_day: float) -> tuple[int, str]:
    """WSH-012: channels = packs to charge per day / packs one channel charges per day."""
    per_channel = max(1, int(hours_per_day * 60.0 // max(charge_time_min, 1)))
    n = max(1, math.ceil(packs_per_day / per_channel))
    return n, f"{packs_per_day} pack charges per day / {per_channel} per channel per {hours_per_day:g} h day, so {n} channel(s)"


def rule_charging(inp: WorkshopInputs, policy: Policy, cat: Catalogue | None, builds: list[tuple[Build, RequirementSet]] | None = None) -> list[WorkshopLine]:
    cls = charger_class_for(inp.charge_cells)
    channels, why = charger_channels(inp.packs_per_day, inp.charge_time_min, policy.workshop_charge_hours_per_day)
    lines: list[WorkshopLine] = []
    charger_part = None
    if cat is not None:
        carried = [pt for b, _ in (builds or []) for pt in b.parts if pt.role == "charger" and pt.component_id in cat.components]
        covering = [pt for pt in carried if (getattr(cat.components[pt.component_id], "cells_max", 0) or 0) >= inp.charge_cells]
        if covering:  # the carried charger that covers the highest cell count, cheapest first: never the last build's by accident
            charger_part = min(covering, key=lambda pt: cat.unit_price(pt.component_id) or 1e9)
    chargers = []
    if cat is not None:
        chargers = [c for c in cat.of(Category.CHARGER) if (c.cells_max or 0) >= inp.charge_cells]
    if charger_part is not None and cat is not None and charger_part.component_id in cat.components:
        ch = cat.components[charger_part.component_id]
        units = math.ceil(channels / max(ch.channels or 1, 1))
        price = cat.unit_price(ch.id)
        lines.append(WorkshopLine(ch.name, "charger", "shop", units, "pcs", "charging", "must", f"{cls}S class, {channels} channel(s): {why}", ch.id, price, round(price * units, 2) if price else None,
                                  cat.summary(ch.id).best_store, cat.summary(ch.id).best_listing_url, "the charger the build already carries in its fleet bucket"))
    elif chargers:
        ch = min(chargers, key=lambda c: cat.unit_price(c.id) or 1e9)
        units = math.ceil(channels / max(ch.channels or 1, 1))
        price = cat.unit_price(ch.id)
        lines.append(WorkshopLine(ch.name, "charger", "shop", units, "pcs", "charging", "must", f"{cls}S class, {channels} channel(s): {why}", ch.id, price, round(price * units, 2) if price else None,
                                  cat.summary(ch.id).best_store, cat.summary(ch.id).best_listing_url))
    else:
        lines.append(WorkshopLine("Charger", "charger", "shop", channels, "channels", "charging", "must", f"{cls}S class, {channels} channel(s): {why}"))
    packs = max(inp.packs_per_day, inp.aircraft_total)
    lines += [
        _line(cat, "Battery checker", ToolCategory.BATTERY_SAFETY, "shop", 1, "pcs", "charging", f"≥ {inp.charge_cells}S", pred=lambda t: "checker" in t.name.lower() and (t.cells_max or 0) >= inp.charge_cells),
        _line(cat, "Fireproof charging bags or boxes", ToolCategory.BATTERY_SAFETY, "shop", packs, "pcs", "charging", f"one per pack in rotation ({packs}); boxes for packs above 6S" if inp.charge_cells > 6 else f"one per pack in rotation ({packs})",
              pred=lambda t: ("bag" in t.name.lower() or "box" in t.name.lower()) and (inp.charge_cells <= 6 or "box" in t.name.lower())),
        _line(cat, "Fire extinguisher", ToolCategory.BATTERY_SAFETY, "shop", max(1, math.ceil(benches_for(inp) / 2)), "pcs", "charging", "lithium-battery rated; one per two benches, at least one by the charging area",
              pred=lambda t: "extinguisher" in t.name.lower()),
    ]
    return lines


def rule_crimping(inp: WorkshopInputs, policy: Policy, cat: Catalogue | None) -> list[WorkshopLine]:
    heavy = [c for c in inp.connectors if any(c.upper().startswith(h) for h in HEAVY_CONNECTORS)] or (["pack lugs"] if heavy_leads(inp, policy) else [])
    if not heavy:
        return []
    awg = inp.pack_lead_awg
    return [_line(cat, "Heavy connector crimp or solder tooling", ToolCategory.CRIMPING, "shop", 1, "pcs", "crimping", f"{', '.join(heavy)}; " + (f"{awg} AWG lugs" if awg is not None else f"lugs for {lead_words(inp)}"),
                  pred=lambda t: awg is not None and (t.awg_min is None or t.awg_min <= awg)),
            _line(cat, f"Lugs and ferrules {lead_words(inp) if awg is not None else 'for the pack leads'}", ToolCategory.CONSUMABLE, "aircraft", inp.aircraft_total * 4, "pcs",
                  "crimping", "4 per aircraft (two pack leads, two distribution ends)" + ("" if awg is not None else f"; {lead_words(inp)}"),
                  pred=lambda t: awg is not None and "lug" in t.name.lower())]


def wire_lengths_m(inp: WorkshopInputs, per_aircraft_rows: list[Wire], wheelbase_mm: float, rotors: int) -> dict[str, float]:
    """WSH-011: metres of wire per aircraft by gauge, from the wiring rows and the geometry: pack leads run half the wheelbase
    (two conductors, 30 % slack), distribution to each ESC runs an arm length, phase leads 150 mm x 3 per rotor, signal and
    rail runs 300 mm each."""
    out: dict[str, float] = {}
    arm_m = wheelbase_mm / 2000.0
    for w in per_aircraft_rows:
        g = w.gauge if "AWG" in w.gauge else "signal"
        frm, to = w.frm.lower(), w.to.lower()
        if "battery" in frm:
            length = (wheelbase_mm / 2000.0) * 2 * 1.3
        elif "distribution" in frm and "esc" in to:
            length = arm_m * rotors * 2
        elif "esc" in frm and "motor" in to:
            length = 0.15 * 3 * rotors
        else:
            length = 0.3
        out[g] = round(out.get(g, 0.0) + length, 2)
    return out


def rule_consumables(inp: WorkshopInputs, policy: Policy, cat: Catalogue | None, builds: list[tuple[Build, RequirementSet]], quantity: int | None) -> list[WorkshopLine]:
    lines: list[WorkshopLine] = []
    wire_total: dict[str, float] = {}
    joints = 0
    for b, req in builds:
        q = quantity if quantity is not None else req.quantity
        rows = wiring(b, req, policy, cat)
        for g, m in wire_lengths_m(inp, rows, b.performance.wheelbase_mm, b.performance.rotors).items():
            wire_total[g] = round(wire_total.get(g, 0.0) + m * q, 1)
        joints += len(rows) * 2 * q
    for g, m in sorted(wire_total.items()):
        if g == "signal":
            lines.append(_line(cat, "Signal wire (26-28 AWG)", ToolCategory.CONSUMABLE, "aircraft", m, "m", "consumables", "silicone, 26-28 AWG", pred=lambda t: "signal" in t.name.lower() or "26" in t.name or "28" in t.name))
        else:
            awg = awg_number(g) or 0
            lines.append(_line(cat, f"Silicone wire {g}", ToolCategory.CONSUMABLE, "aircraft", m, "m", "consumables", f"{g} from the wiring rows",
                               pred=lambda t, a=awg: "wire" in t.name.lower() and t.unit == "m" and t.awg_min is not None and t.awg_max is not None and t.awg_min <= a <= t.awg_max))
    solder_g = round(joints * 1.5, 0)
    lines.append(_line(cat, "Solder", ToolCategory.CONSUMABLE, "aircraft", solder_g, "g", "consumables", f"{joints} joints x 1.5 g", pred=lambda t: "solder" in t.name.lower() and "station" not in t.name.lower()))
    lines.append(_line(cat, "Heat-shrink assortment", ToolCategory.CONSUMABLE, "aircraft", round(joints * 0.03, 1), "m", "consumables", f"30 mm per joint, sizes for {lead_words(inp)} and signal wire", pred=lambda t: "shrink" in t.name.lower()))
    for c in inp.connectors:
        lines.append(_line(cat, f"Connectors {c}", ToolCategory.CONSUMABLE, "aircraft", inp.aircraft_total * 2, "pairs", "consumables", "one pair per aircraft plus one spare", pred=lambda t, cc=c: cc.upper() in [x.upper() for x in t.connector_types] or cc.lower() in t.name.lower()))
    lines.append(_line(cat, "Zip ties", ToolCategory.CONSUMABLE, "aircraft", math.ceil(inp.aircraft_total / 5), "pack of 100", "consumables", "one pack per five aircraft", pred=lambda t: "zip" in t.name.lower()))
    lines.append(_line(cat, "Thread-lock (medium strength)", ToolCategory.CONSUMABLE, "aircraft", math.ceil(inp.aircraft_total / 20), "tube", "consumables", "one tube per twenty aircraft", pred=lambda t: "thread" in t.name.lower()))
    lines.append(_line(cat, "Double-sided foam tape", ToolCategory.CONSUMABLE, "aircraft", math.ceil(inp.aircraft_total / 10), "roll", "consumables", "one roll per ten aircraft", pred=lambda t: "tape" in t.name.lower()))
    if inp.in_house_parts:
        lines.append(_line(cat, "Filament PETG / ASA / PA-CF", ToolCategory.CONSUMABLE, "aircraft", math.ceil(inp.aircraft_total / 4), "spool", "consumables", "one spool per four aircraft of printed parts (materials table, OUT-019)",
                           pred=lambda t: "filament" in t.name.lower() or "spool" in (t.unit or "")))
    return lines


def rule_storage(inp: WorkshopInputs, policy: Policy, cat: Catalogue | None) -> list[WorkshopLine]:
    in_progress = min(inp.aircraft_total, inp.technicians * 2)
    bins = math.ceil(inp.part_types / 4) + in_progress
    shelf_m2 = round((inp.footprint_mm / 1000.0) ** 2 * in_progress, 1)
    return [
        _line(cat, "Parts bins", ToolCategory.STORAGE, "shop", bins, "pcs", "storage", f"one per four part types ({inp.part_types}) plus one per aircraft in progress ({in_progress})", pred=lambda t: "bin" in t.name.lower()),
        _line(cat, "Shelving", ToolCategory.STORAGE, "shop", max(1, math.ceil(shelf_m2 / 1.5)), "units of 1.5 m²", "storage", f"{shelf_m2} m² for {in_progress} aircraft in progress at {inp.footprint_mm / 1000:.1f} m across", pred=lambda t: "shelv" in t.name.lower()),
    ]


def rule_printer(inp: WorkshopInputs, policy: Policy, cat: Catalogue | None) -> list[WorkshopLine]:
    if inp.in_house_parts:
        return [_line(cat, "3D printer (enclosed, PA-CF capable)", ToolCategory.PRINTER, "shop", 1, "pcs", "printer", "enclosed; hardened nozzle; PETG, ASA, PA-CF",
                      pred=lambda t: bool(t.enclosed) and "PA-CF" in [m.upper() for m in t.materials])]
    return [WorkshopLine("Print / CNC service for the printed parts", "service", "aircraft", inp.aircraft_total, "orders", "printer", "must",
                         "no in-house printer: the parts of section 7 of the guide are ordered", note="set in_house_parts to size a printer instead")]


def throughput_note(inp: WorkshopInputs, policy: Policy) -> str | None:
    if not inp.throughput_per_week:
        return None
    needed = math.ceil(inp.throughput_per_week * inp.hours_per_aircraft / 40.0)
    if needed > inp.technicians:
        return f"{inp.throughput_per_week:g} aircraft per week at {inp.hours_per_aircraft:.0f} build hours each needs {needed} technicians (40 h weeks); {inp.technicians} given"
    return f"{inp.throughput_per_week:g} aircraft per week fits {inp.technicians} technician(s) at {inp.hours_per_aircraft:.0f} build hours each"


def workshop(builds: list[tuple[Build, RequirementSet]], policy: Policy, cat: Catalogue | None, quantity: int | None = None, technicians: int = 1,
             throughput_per_week: float | None = None, in_house_parts: bool = False, charge_time_min: float = 60.0) -> WorkshopList:
    """The workshop list for these builds. Lines carry the rule, the spec and the catalogue tool (priced) or 'unpriced'."""
    inp = inputs_from_builds(builds, policy, cat, quantity, technicians, throughput_per_week, in_house_parts, charge_time_min)
    lines = (rule_per_technician(inp, policy, cat) + rule_per_bench(inp, policy, cat) + rule_propulsion_test(inp, policy, cat) + rule_charging(inp, policy, cat, builds)
             + rule_crimping(inp, policy, cat) + rule_consumables(inp, policy, cat, builds, quantity) + rule_storage(inp, policy, cat) + rule_printer(inp, policy, cat))
    priced = [l.line_usd for l in lines if l.line_usd is not None]
    unpriced = [f"{l.name} ({l.spec})" for l in lines if l.line_usd is None and l.subtype != "service"]
    must = [l.line_usd for l in lines if l.line_usd is not None and l.priority == "must"]
    notes = [n for n in [throughput_note(inp, policy)] if n]
    layout = {"benches": benches_for(inp), "technicians": inp.technicians,
              "charging_area": f"separate from the benches, fire-rated cabinet or boxes for {max(inp.packs_per_day, inp.aircraft_total)} packs, extinguisher within reach",
              "storage_m2": round((inp.footprint_mm / 1000.0) ** 2 * min(inp.aircraft_total, inp.technicians * 2), 1),
              "propulsion_test": "thrust stand away from the benches, behind a guard; props off everywhere else"}
    totals = {"usd": round(sum(priced), 2), "usd_must": round(sum(must), 2), "unpriced": unpriced, "lines": len(lines)}
    inputs = {k: v for k, v in asdict(inp).items() if k != "wiring_rows"}
    return WorkshopList(lines, layout, totals, inputs, notes)


def workshop_cost_estimate(cells: int, pack_lead_current_a: float | None, max_motor_thrust_g: float | None, auw_g: float, rotors: int, wheelbase_mm: float, quantity: int,
                           technicians: int, policy: Policy, cat: Catalogue | None, pack_cells: int | None = None) -> tuple[float, list[str]]:
    """WSH-014: the priced must-have workshop lines for one candidate, from its numbers alone (no Build yet), for the budget
    check in the search: the pack lead sized for pack_lead_current_a (`wiring.pack_lead_current`, the rule the wiring applies; None: unverified) and
    the stand for max_motor_thrust_g (None: unverified, the stand unpriced). Consumables and storage are included at the given
    quantity; unpriced lines are named, never costed."""
    awg = None if pack_lead_current_a is None else wire_awg_for_current(pack_lead_current_a, policy)
    inp = WorkshopInputs(cells_max=cells, pack_cells_max=pack_cells, pack_voltage_max_v=cells * 4.35, pack_lead_awg=awg, max_motor_thrust_g=max_motor_thrust_g, heaviest_auw_g=auw_g,
                         screw_sizes_mm=[3.0], connectors=[], packs_per_day=quantity, charge_time_min=60.0, aircraft_total=quantity, technicians=technicians,
                         throughput_per_week=None, in_house_parts=False, footprint_mm=wheelbase_mm, part_types=8, rotors_max=rotors, wheelbase_mm_max=wheelbase_mm,
                         heavy=cells >= 8 or rotors > 4, hours_per_aircraft=policy.workshop_hours_per_large_aircraft if auw_g >= 2000 else policy.workshop_hours_per_small_aircraft)
    lines = rule_per_technician(inp, policy, cat) + rule_per_bench(inp, policy, cat) + rule_propulsion_test(inp, policy, cat) + rule_charging(inp, policy, cat) + rule_storage(inp, policy, cat)
    cost = sum(l.line_usd for l in lines if l.line_usd is not None and l.priority == "must")
    unpriced = [l.name for l in lines if l.line_usd is None and l.priority == "must"]
    return round(cost, 2), unpriced
