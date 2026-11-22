"""Deterministic English for the confidence breakdown and the build (the LLM-off fallback).

The LLM, when enabled, is handed exactly this structured data and asked to write
from it. It never changes a number. This template is what ships when the LLM is off.
"""
from __future__ import annotations

from ..schema import Build, Refusal

_INPUT_NAMES = {
    "thrust": "the published thrust figures",
    "power": "the hover and cruise power model",
    "capacity": "the battery's real capacity",
    "hardware_mass": "the estimated masses (wiring, hardware, any frame specification)",
    "cd_a": "the airframe drag estimate",
    "avionics_w": "the continuous avionics draw",
}


def explain_confidence(b: Build) -> str:
    c = b.confidence
    pct = round(c.score * 100)
    lines = [f"Confidence {pct} %: in {c.samples:,} simulated variants of this build, {pct} % met every requirement with the policy margins."]
    weakest = sorted(c.pass_fraction_by_check.items(), key=lambda kv: kv[1])
    if weakest and weakest[0][1] < 0.999:
        name, frac = weakest[0]
        lines.append(f"The check most often missed is {name.replace('_', ' ')} ({round(frac * 100)} % pass).")
    if c.dominant_inputs:
        lines.append("The uncertainty that drives the misses comes from " + ", ".join(_INPUT_NAMES.get(k, k) for k in c.dominant_inputs) + ".")
    worst_unc = max(c.inputs_uncertainty.items(), key=lambda kv: kv[1])
    lines.append(f"The widest input band is {_INPUT_NAMES.get(worst_unc[0], worst_unc[0])} at ±{round(worst_unc[1] * 100)} %; "
                 "a measured thrust table or a catalogue frame would narrow it.")
    if c.refused:
        lines.append("This is below the refusal line, so the build is not offered.")
    elif c.flagged:
        lines.append("This is below the flag line: build it only with the margins checked on the bench first.")
    else:
        lines.append("This is above the flag line.")
    return " ".join(lines)


def _cost_sentence(b: Build) -> str:
    """What the parts cost, over the priced lines only (DECISIONS.md: a price comes from a listing or is unpriced): an aircraft with no
    priced part is unpriced, never $0; one with some parts unpriced says how many the sum leaves out."""
    aircraft = [x for x in b.parts if x.bucket == "aircraft"]
    priced = [x for x in aircraft if x.line_usd is not None]
    if not priced:
        return "No part of the aircraft has a price in the catalogue, so its cost is unpriced."
    left_out = len(aircraft) - len(priced)
    ground = [x for x in b.parts if x.bucket == "ground_kit" and x.line_usd is not None]
    return (f"The priced parts for one aircraft come to ${b.cost_aircraft_usd:,.0f}"
            + (f" ({left_out} unpriced {'part' if left_out == 1 else 'parts'} not counted)" if left_out else "")
            + (f", the ground kit ${b.cost_ground_kit_usd:,.0f}" if ground else "") + ".")


def explain_build(b: Build) -> str:
    p = b.performance
    parts = [
        f"A {b.layout} on {p.prop_in:g}-inch propellers and a {p.cells}S pack, {p.auw_g / 1000:.2f} kg all-up"
        + (f" with {p.cargo_g / 1000:.2f} kg of cargo" if p.cargo_g else "") + ".",
        (f"It hovers at {round(p.hover_throttle_fraction * 100)} % of its usable thrust drawing {p.hover_current_a:.1f} A, "
        f"for {p.hover_min:.0f} minutes to the reserve; at {p.cruise_speed_kmh:g} km/h it covers {p.range_km:.1f} km."),
        (f"Thrust-to-weight is {p.twr_derated:.2f} on derated thrust ({p.twr_published:.2f} before the derate); "
        f"it climbs at {min(p.climb_rate_ms, 30):.0f} m/s and lands at {p.landing_cell_v:.2f} V per cell."),
        _cost_sentence(b),
    ]
    bad = [x for x in b.proofs if x.state.value in ("fail", "warn", "unverified")]
    if bad:
        parts.append(f"{len(bad)} of {len(b.proofs)} interface checks need attention: " + "; ".join(f"{x.interface}: {x.result}" for x in bad[:4]) + ".")
    else:
        parts.append(f"All {len(b.proofs)} interface checks pass on manufacturer figures.")
    if b.margins and b.margins.derived:
        dv = b.margins.derived
        bits = []
        if dv.get("single_flight"):
            bits.append(f"single-flight airframe: motor thermal limit {dv['thermal_fraction_max']} of rating for a ~{dv['mission_minutes']:.0f} min flight, ESC headroom {dv['esc_headroom']}, landing reserve {dv['reserve_pct']:g} %")
        if "transit" in str(dv.get("hover_floor_origin", "")):
            bits.append(f"transit mission: hover floor {dv['hover_floor']:g} (take-off authority), cruise authority {p.cruise_authority:.2f} against a floor of {dv['cruise_authority_floor']:g} at cruise + {dv['gust_ms']:g} m/s gust")
        if bits:
            parts.append("Design lifetime and mission profile: " + "; ".join(bits) + ".")
    if b.margins and b.margins.differs():
        d = b.margins.differs()
        parts.append(f"Margins: '{b.margins.profile}' profile" + (" with user overrides" if b.margins.overrides else "") + ": "
                     + ", ".join(f"{k} {v[1]} instead of {v[0]}" for k, v in list(d.items())[:5]) + ". The physics is unchanged; the aircraft keeps less authority in reserve.")
    parts.append(explain_confidence(b))
    return " ".join(parts)


def explain_refusal(r: Refusal) -> str:
    s = f"Not built: {r.constraint}. Asked for {r.asked}; {r.possible}. {r.reason}."
    if r.nearest_feasible:
        n = r.nearest_feasible
        s += (f" The closest configuration is a {n.layout} on {n.prop_in:g}-inch propellers at {n.cells}S "
              f"({n.auw_g / 1000:.1f} kg, {n.hover_min:.0f} min hover, {n.range_km:.1f} km, thrust-to-weight {n.twr_derated:.2f}).")
    if r.what_to_relax:
        s += " What would change the answer: " + ", ".join(r.what_to_relax) + "."
    if r.missing_fields:
        s += " Fill in: " + ", ".join(r.missing_fields) + "."
    if r.passes_under_profile:
        s += f" Under the '{r.passes_under_profile}' margin profile this request does produce a build; that is a choice about how much authority the aircraft keeps in reserve, not about the physics."
    return s
