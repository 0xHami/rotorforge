"""Automated plausibility validation: the replacement for human verification (DECISIONS.md §6).

Every candidate record is checked for internal consistency against physics and
against other sources of the same part. A failing record is not deleted; it is
flagged, excluded from "best reliable", and listed with the reason.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..geometry import min_wheelbase_mm
from ..physics.rotor import TABLE_RHO
from ..schema import Battery, Category, ComponentBase, FibreKit, Frame, Motor, Propeller

G = 9.80665
RHO = TABLE_RHO  # the bench's density a published table is taken at, ISA sea level as the atmosphere model computes it
# pitch over diameter of a fixed-pitch propeller: makers publish pitch up to twice the diameter (APC's 8x10E 1.25, 6x10E 1.67);
# the page parser reads no propeller size outside it either (html_tables)
PITCH_RATIO_BAND = (0.15, 2.0)
# one propeller's mass in grams over its diameter in inches squared: published masses run from 0.063 (APC's thin 9 in SF, HQProp's
# 1.4 in whoop at 0.13 g) to 0.71 (APC's 10x10M); a figure a unit or decimal slip moves out of 0.03 to 1.5 is a misread, not a
# propeller (HQProp's 8 in slow flyer printed at 0.41 g is 0.0064). No size bounds the check: the band scales with the diameter
PROP_MASS_PER_D2 = (0.03, 1.5)


@dataclass
class Finding:
    component_id: str
    severity: str  # "error" | "warn" | "info"
    check: str
    detail: str


@dataclass
class ValidationReport:
    findings: list[Finding] = field(default_factory=list)

    def add(self, cid: str, sev: str, check: str, detail: str) -> None:
        self.findings.append(Finding(cid, sev, check, detail))

    def errors(self, cid: str | None = None) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error" and (cid is None or f.component_id == cid)]

    def summary(self) -> dict:
        return {"errors": sum(1 for f in self.findings if f.severity == "error"),
                "warnings": sum(1 for f in self.findings if f.severity == "warn"),
                "infos": sum(1 for f in self.findings if f.severity == "info")}


def validate_motor(m: Motor, rep: ValidationReport) -> None:
    """Physics bounds and unit mix-ups are errors that hold the part; a figure outside the usual range for a multirotor motor warns
    and never holds it (ENG-158, CLAUDE.md section 2: no caps)."""
    if m.kv <= 0:
        rep.add(m.id, "error", "kv_range", f"KV {m.kv} is not a motor constant")
    elif m.kv > 20000:
        rep.add(m.id, "warn", "kv_range", f"KV {m.kv} is above the usual multirotor range; check the page")
    if m.mass_g is not None and m.mass_g <= 0:
        rep.add(m.id, "error", "mass_range", f"mass {m.mass_g} g is no mass")
    elif m.mass_g is not None and (m.mass_g < 1 or m.mass_g > 5000):
        rep.add(m.id, "warn", "mass_range", f"mass {m.mass_g} g is outside the usual multirotor motor range; check the page")
    if m.cells_min and m.cells_max and m.cells_min > m.cells_max:
        rep.add(m.id, "error", "cells_order", "cells_min exceeds cells_max")
    if m.max_power_w and m.max_current_a and m.cells_max:
        v = m.cells_max * 4.2
        if m.max_power_w > v * m.max_current_a * 1.15:
            rep.add(m.id, "warn", "power_vs_current", f"max power {m.max_power_w} W exceeds V x I at full charge ({v*m.max_current_a:.0f} W)")
    if m.rm_ohm is not None and (m.rm_ohm <= 0 or m.rm_ohm > 5):
        rep.add(m.id, "error", "rm_range", f"Rm {m.rm_ohm} ohm: check milliohm/ohm units")
    for t in m.thrust_tables:
        pts = sorted(t.points, key=lambda p: p.thrust_g)
        if any(p.thrust_g <= 0 for p in pts):
            rep.add(m.id, "error", "table_nonpositive", f"thrust table at {t.voltage_v} V has non-positive thrust")
        cur = [p.current_a for p in pts if p.current_a is not None]
        if cur and any(b < a for a, b in zip(cur, cur[1:])):
            rep.add(m.id, "warn", "table_monotonic", f"current is not monotonic with thrust in the {t.voltage_v} V table")
        if m.mass_g:
            ratio = pts[-1].thrust_g / m.mass_g
            if ratio < 3 or ratio > 80:
                rep.add(m.id, "warn", "thrust_to_motor_mass", f"max thrust / motor mass = {ratio:.1f}; outside the usual 3-80")
        # momentum-theory ceiling: implied figure of merit must stay below ~0.85
        d_m = t.prop_diameter_in * 0.0254
        area = math.pi * (d_m / 2) ** 2
        for p in pts[-2:]:
            pw = p.power_w if p.power_w is not None else ((p.voltage_v or t.voltage_v) * p.current_a if p.current_a else None)
            if not pw:
                continue
            t_n = p.thrust_g / 1000 * G
            p_ideal = t_n * math.sqrt(t_n / (2 * RHO * area))
            fm_elec = p_ideal / pw  # electrical figure of merit (includes motor+ESC loss)
            if fm_elec > 0.80:
                rep.add(m.id, "warn", "optimistic_table", f"{t.voltage_v} V table: {p.thrust_g:.0f} g for {pw:.0f} W implies rotor+motor efficiency {fm_elec:.2f}, above what momentum theory allows; published figure is optimistic")
        rpm = [p.rpm for p in pts if p.rpm]
        if rpm and m.kv:
            v = t.voltage_v
            if max(rpm) > m.kv * v * 1.05:
                rep.add(m.id, "error", "rpm_vs_kv", f"table RPM {max(rpm):.0f} exceeds KV x V = {m.kv*v:.0f} at {v} V")
        if m.prop_min_in and m.prop_max_in and not (m.prop_min_in - 0.6 <= t.prop_diameter_in <= m.prop_max_in + 0.6):
            rep.add(m.id, "info", "table_prop_outside_range", f"table uses {t.prop_diameter_in} in, stated range {m.prop_min_in}-{m.prop_max_in} in")


def validate_propeller(p: Propeller, rep: ValidationReport) -> None:
    # a misread unit, not a real propeller: makers publish pitch up to twice the diameter (APC's 8x10E 1.25, 5x7.5E 1.5, 6x10E 1.67,
    # each with its PER3 performance file); a pitch in mm read as inches gives 25 times the figure
    r = p.pitch_in / p.diameter_in if p.diameter_in else 0
    lo, hi = PITCH_RATIO_BAND
    if not (lo <= r <= hi):
        rep.add(p.id, "error", "pitch_ratio", f"pitch/diameter {r:.2f} is outside {lo}-{hi}")
    if p.ct0 is not None and not (0.04 <= p.ct0 <= 0.40):
        rep.add(p.id, "error", "ct0_range", f"ct0 {p.ct0} outside 0.04-0.40")
    if p.cp0 is not None and not (0.01 <= p.cp0 <= 0.30):
        rep.add(p.id, "error", "cp0_range", f"cp0 {p.cp0} outside 0.01-0.30")
    if p.ct0 and p.cp0:
        fm = p.ct0 ** 1.5 * math.sqrt(2 / math.pi) / p.cp0
        if fm > 0.85:
            rep.add(p.id, "warn", "fm_too_high", f"implied figure of merit {fm:.2f} exceeds 0.85")
        if fm < 0.25:
            rep.add(p.id, "warn", "fm_too_low", f"implied figure of merit {fm:.2f} is very low; check cp0 units")
    m = p.mass_g_each or p.mass_g
    if m and p.diameter_in:
        lo, hi = (k * p.diameter_in ** 2 for k in PROP_MASS_PER_D2)
        if not lo <= m <= hi:
            rep.add(p.id, "error", "mass_range", f"propeller mass {m} g implausible for {p.diameter_in:g} in: outside {lo:.2g} to {hi:.3g} g")


def validate_battery(b: Battery, rep: ValidationReport) -> None:
    if b.cells < 1:
        rep.add(b.id, "error", "cells_range", f"{b.cells}S is no pack")
    elif b.cells > 30:
        rep.add(b.id, "warn", "cells_range", f"{b.cells}S is above the usual multirotor range; check the page")
    if b.mass_g:
        v = b.cells * {"lipo": 3.7, "lihv": 3.8, "liion": 3.6, "semisolid": 3.7, "life": 3.2}[b.chemistry]
        wh_kg = b.capacity_mah / 1000 * v / (b.mass_g / 1000)
        lo, hi = {"lipo": (90, 260), "lihv": (100, 270), "liion": (140, 300), "semisolid": (150, 320), "life": (60, 150)}[b.chemistry]
        if not (lo <= wh_kg <= hi):
            rep.add(b.id, "error", "energy_density", f"{wh_kg:.0f} Wh/kg is outside {lo}-{hi} for {b.chemistry}")
    if b.c_rating_cont and b.c_rating_cont > 200:
        rep.add(b.id, "warn", "c_rating_marketing", f"{b.c_rating_cont} C continuous is a marketing figure; treat with the policy burst factor")
    if b.c_rating_burst and b.c_rating_cont and b.c_rating_burst < b.c_rating_cont:
        rep.add(b.id, "error", "burst_below_cont", "burst C below continuous C")


def validate_frame(f: Frame, rep: ValidationReport) -> None:
    if f.arms not in (4, 6, 8):
        rep.add(f.id, "warn", "arms", f"{f.arms} arms")
    wmin = min_wheelbase_mm(f.max_prop_in, f.arms, 0.0, 0.0)  # pure non-overlap floor
    if f.wheelbase_mm < wmin * 0.98:
        rep.add(f.id, "error", "prop_overlap", f"{f.max_prop_in} in props overlap at {f.wheelbase_mm} mm on {f.arms} arms (floor {wmin:.0f} mm)")
    if f.mass_g:
        ref = 120 * (f.wheelbase_mm / 224) ** 1.6 * (1.35 if f.arms == 6 else 1.0)
        if not (0.3 * ref <= f.mass_g <= 3.0 * ref):
            rep.add(f.id, "warn", "mass_band", f"frame mass {f.mass_g} g vs typical ~{ref:.0f} g for this wheelbase")


def _calculator_masses_cleared(recs: list[dict], fld: str) -> set[int]:
    """The calculator records among `recs` whose mass is no conflict (DECISIONS.md section 6: a calculator mass equal to any weight
    the page states is no conflict): the indexes of the records read from a calculator (`calc_match.is_calculator_record`) whose mass
    equals, at printed precision both ways, a weight another record's note says its page states (`page_weights`: with or without the
    part's cables, never a packed gross weight): the calculator's figure as it shows it (`plain_figure`), the page's in the unit and to
    the digit it printed (`weight_span`: '1.35 kg' stands for 1345 to 1355 g)."""
    from fractions import Fraction

    from .ingest.calc_match import is_calculator_record  # lazy: the ingest package imports this module
    from .ingest.normalise import page_weights, plain_figure, printed_span, weight_span

    stated: list[tuple[Fraction, Fraction]] = []
    for r in recs:
        note = ((r.get("provenance") or {}).get(fld) or {}).get("note")
        if not is_calculator_record(r) and isinstance(note, str):
            stated += [weight_span(figure, unit) for figure, unit in page_weights(note)]  # each in the unit and precision the page printed
    cleared = set()
    for i, r in enumerate(recs):
        if is_calculator_record(r) and isinstance(r.get(fld), (int, float)):
            lo, hi = printed_span(plain_figure(r[fld]))  # the calculator's figure as it shows it
            if any(lo < b and a < hi for a, b in stated):
                cleared.add(i)
    return cleared


def cross_source_conflicts(records: list[dict]) -> list[Finding]:
    """Same brand+mpn from different sources: flag numeric fields whose figures disagree at their printed precision (ENG-158: the
    spans the figures stand for, half their last digit either side, `normalise.printed_span`, share no point; '30' and '30.4' g agree,
    '30' and '31' g do not), field by field in name order, so the promote and nightly reports read the same on every run. A calculator's mass equal, at printed precision, to a weight the
    other record's page states (its mass's note lists them) is no conflict (DECISIONS.md section 6: eCalc's 29 g beside KDE's 42 g with
    the wires is the page's 29 g without them); every other comparison is as stated."""
    from .ingest.base import identity_text  # the part as the merge groups it (`merge.part_key`)
    from .ingest.normalise import plain_figure, printed_span

    by_key: dict[tuple, list[dict]] = {}
    for r in records:
        by_key.setdefault((identity_text(r["brand"]), identity_text(r["mpn"])), []).append(r)
    out: list[Finding] = []
    for key, recs in by_key.items():
        if len(recs) < 2:
            continue
        fields = set()
        for r in recs:
            fields |= {k for k, v in r.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
        for fld in sorted(fields):
            cleared = _calculator_masses_cleared(recs, fld) if fld in ("mass_g", "mass_g_each") else set()
            vals = [(r[fld], r.get("datasheet_url")) for i, r in enumerate(recs) if isinstance(r.get(fld), (int, float)) and i not in cleared]
            if len(vals) < 2:
                continue
            spans = [printed_span(plain_figure(v)) for v, _ in vals]
            if max(a for a, _ in spans) >= min(b for _, b in spans):  # no point every figure's span holds
                lo, hi = min(v for v, _ in vals), max(v for v, _ in vals)
                out.append(Finding(recs[0].get("id", str(key)), "warn", "source_conflict", f"{fld}: {lo} vs {hi} across {len(vals)} sources"))
    return out


def validate_fibre_kit(k: FibreKit, rep: ValidationReport) -> None:
    """A stated mass per metre whose fibre outweighs the spool that holds it contradicts the kit's own figures (a physics error,
    PHY-018): one of them is wrong, and the engine refuses the kit rather than clamp the canister to zero."""
    if k.fibre_g_per_m is not None and k.length_m * k.fibre_g_per_m > k.spool_mass_g:
        rep.add(k.id, "error", "fibre_outweighs_spool",
                f"{k.length_m:g} m at {k.fibre_g_per_m:g} g/m is {k.length_m * k.fibre_g_per_m:.0f} g of fibre, more than the {k.spool_mass_g:g} g spool")


def validate_component(c: ComponentBase, rep: ValidationReport) -> None:
    if c.category == Category.FIBRE_KIT:
        validate_fibre_kit(c, rep)  # type: ignore[arg-type]
    if c.category == Category.MOTOR:
        validate_motor(c, rep)  # type: ignore[arg-type]
    elif c.category == Category.PROPELLER:
        validate_propeller(c, rep)  # type: ignore[arg-type]
    elif c.category == Category.BATTERY:
        validate_battery(c, rep)  # type: ignore[arg-type]
    elif c.category == Category.FRAME:
        validate_frame(c, rep)  # type: ignore[arg-type]
    if c.mass_g is not None and c.mass_g < 0:
        rep.add(c.id, "error", "negative_mass", "mass below zero")


def validate_all(components: list[ComponentBase]) -> ValidationReport:
    rep = ValidationReport()
    for c in components:
        validate_component(c, rep)
    return rep
