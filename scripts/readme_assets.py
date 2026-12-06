"""The README's pictures (OUT-029), drawn from the design library: `python scripts/designs.py pictures` writes them under
`docs/assets/`.

    designs/<id>.svg     one card per design and per refused profile (rotorforge_engine/outputs/card.py)
    hero.svg             the banner: the logo, the library's counts and one design as the engine built it
    logo.svg             the logo on its own, animated (rotorforge_engine/outputs/brand.py)
    badges/<name>.svg    the counts as badges
    pipeline.svg         a request's way through the engine
    fleet.svg            the seeded profiles that build, from above at one scale
    scale.svg            every design by take-off mass and propeller size, by origin

Every number on a picture is read from the records, the profile table, the run reports or the catalogue: none is typed here. The
pictures are self-contained SVG (no script, no font or image fetched) in the theme's colours, light or dark with the page.
"""
from __future__ import annotations

import json
import math
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

from rotorforge_engine.outputs.brand import BLUE_ON_DARK, SLATE_ON_DARK, logo_data, logo_embedded, logo_svg
from rotorforge_engine.outputs.card import CONSTRAINT_WORDS, DARK, LIGHT, MONO, SANS, capital, card_svg, esc, rotor_positions, top_view, wrap

# the three origins as chart series: the first three slots of the chart palette, which hold apart for every pair of them in both
# schemes (validated on the card surfaces); text never wears them
SERIES = {"reference": ("#257de0", "#338ced", "Reference aircraft"), "type": ("#f47230", "#e76624", "Foundational types"), "generated": ("#00b894", "#00a888", "Generated designs")}
W = 1280


def _style(extra: str = "") -> str:
    def block(colours: dict[str, str]) -> str:
        return "".join(f"--{k}:{v};" for k, v in colours.items())

    brand = logo_data()["colours"]
    light = (block(LIGHT) + "".join(f"--s-{k}:{v[0]};" for k, v in SERIES.items()) + "--onaction:#ffffff;--actionbg:#0d7094;--okbg:#1f7a58;--inkbg:#3a3f63;--dangerbg:#b23b30;"
             + f"--rfl-slate:{brand['slate']};--rfl-blue:{brand['blue']};")
    dark = (block(DARK) + "".join(f"--s-{k}:{v[1]};" for k, v in SERIES.items()) + "--onaction:#04121c;--actionbg:#38bdf8;--okbg:#4ade80;--inkbg:#c9cdd6;--dangerbg:#f87171;"
            + f"--rfl-slate:{SLATE_ON_DARK};--rfl-blue:{BLUE_ON_DARK};")
    return (f"<style>svg{{{light}}}@media (prefers-color-scheme: dark){{svg{{{dark}}}}}"
            f"text{{font-family:{SANS};fill:var(--text)}}.mono{{font-family:{MONO}}}.muted{{fill:var(--muted)}}.faint{{fill:var(--faint)}}.ink{{fill:var(--ink)}}{extra}</style>")


def _svg(width: int, height: int, title: str, body: str, extra_style: str = "", frame: bool = True) -> str:
    dots = '<defs><pattern id="dots" width="16" height="16" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r=".9" fill="var(--edge2)"/></pattern></defs>'
    back = (f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="18" fill="var(--paper)" stroke="var(--edge)" stroke-width="1.5"/>'
            f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="18" fill="url(#dots)" opacity=".7"/>') if frame else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="{esc(title)}">'
            f"<title>{esc(title)}</title>{_style(extra_style)}{dots}{back}{body}</svg>")


# ----------------------------------------------------------------------------- what the pictures state
def library_facts(root: Path) -> dict[str, Any]:
    """The numbers the pictures and the README state, read from the library, the run reports and the catalogue."""
    from rotorforge_engine import Catalogue
    from rotorforge_engine.designs import RUNS_DIR, DesignLibrary

    library = DesignLibrary.load(root / "catalog_data" / "designs")
    cat = Catalogue.load_dir(str(root / "catalog_data" / "sourced"), allow_unsourced=False)
    runs = [json.loads(f.read_text()) for f in sorted((root / "catalog_data" / "designs" / RUNS_DIR).glob("*.json"))]
    designs = [d.model_dump(mode="json") for _id, d in sorted(library.designs.items())]
    profiles = [p.model_dump(mode="json") for p in library.profiles]
    by_origin = Counter(d["origin"] for d in designs)
    proposed = sum(r["summary"].get("proposed", 0) for r in runs)
    kept = sum(r["summary"].get("kept", 0) for r in runs)
    refused_on: Counter[str] = Counter()
    for r in runs:
        refused_on.update(r["summary"].get("refused_on", {}))
    masses = sorted(d["aircraft"]["auw_g"] / 1000.0 for d in designs)
    verifiers = sorted({d["verifications"][-1]["by"] for d in designs} | {p["verified_by"] for p in profiles})
    return {
        "designs": designs, "profiles": profiles, "runs": runs, "by_origin": dict(by_origin),
        "profiles_built": sum(1 for p in profiles if p["outcome"] == "build"), "types_built": sum(1 for p in profiles if p["outcome"] == "build" and p["origin"] == "type"),
        "types": sum(1 for p in profiles if p["origin"] == "type"), "reference_built": sum(1 for p in profiles if p["outcome"] == "build" and p["origin"] == "reference"),
        "reference": sum(1 for p in profiles if p["origin"] == "reference"), "proposed": proposed, "kept": kept, "refused_on": dict(refused_on.most_common()),
        "parts": sum(1 for c in cat.components.values() if cat.is_sourced(c)),  # the parts that pass the sourced gate: what a build may use
        "confidence_asked": min((d["confidence_asked"] for d in designs), default=0.0), "lightest_kg": masses[0] if masses else None, "heaviest_kg": masses[-1] if masses else None,
        "median_confidence": statistics.median(d["confidence"]["score"] for d in designs) if designs else None, "verifiers": verifiers,
    }


# ----------------------------------------------------------------------------- badges
def badge_svg(label: str, value: str, tone: str = "action") -> str:
    """A two-part badge: the label on the surface, the value on the tone's colour."""
    def width(text: str, weight: float) -> float:
        return sum(4.1 if ch in "il.,:;'|! " else 9.6 if ch in "mwMW%" else 7.9 if ch.isupper() or ch.isdigit() else 6.9 for ch in text) * weight + 22

    wl, wv = width(label, 1.0), width(value, 1.04)
    total, h = wl + wv, 28
    body = (f'<clipPath id="r"><rect width="{total:.0f}" height="{h}" rx="7"/></clipPath><g clip-path="url(#r)">'
            f'<rect width="{wl:.0f}" height="{h}" fill="var(--surface2)"/><rect x="{wl:.0f}" width="{wv:.0f}" height="{h}" fill="var(--{tone}bg)"/></g>'
            f'<rect x=".5" y=".5" width="{total - 1:.0f}" height="{h - 1}" rx="6.5" fill="none" stroke="var(--edge2)"/>'
            f'<text x="{wl / 2:.1f}" y="18.5" text-anchor="middle" font-size="12.5" class="muted" font-weight="500">{esc(label)}</text>'
            f'<text x="{wl + wv / 2:.1f}" y="18.5" text-anchor="middle" font-size="12.5" font-weight="650" style="fill:var(--onaction)">{esc(value)}</text>')
    return _svg(round(total), h, f"{label}: {value}", body, frame=False)


def badges(facts: dict[str, Any]) -> dict[str, str]:
    asked = f"{facts['confidence_asked'] * 100:g} % or more"
    out = {
        "types": badge_svg("foundational types built", f"{facts['types_built']} of {facts['types']}", "ok"),
        "reference": badge_svg("reference aircraft built", f"{facts['reference_built']} of {facts['reference']}", "ok"),
        "generated": badge_svg("generated designs kept", f"{facts['by_origin'].get('generated', 0)}", "action"),
        "confidence": badge_svg("confidence of every design", asked, "action"),
        "parts": badge_svg("sourced parts", f"{facts['parts']:,}", "ink"),
        "physics": badge_svg("engine", "deterministic physics", "ink"),
        "python": badge_svg("python", "3.12+", "ink"),
    }
    if facts["verifiers"]:
        out["verified"] = badge_svg("verified by", ", ".join(facts["verifiers"]), "action")
    return out


# ----------------------------------------------------------------------------- the banner
def _spinning_view(geometry: dict[str, Any], cx: float, cy: float, s: float) -> str:
    """The aircraft from above with its propellers turning, each rotor against its neighbour; still for a reader who asks for less motion."""
    rotors, arm = int(geometry["rotors"]), float(geometry["arm_length_mm"])
    prop_r = float(geometry["prop_diameter_mm"]) / 2 * s
    plate = float(geometry["plate_mm"]) * s
    motor_r = max(2.0, float(geometry.get("motor_diameter_mm") or 40) / 2 * s)
    out = []
    motors = [(cx + y * s, cy + x * s) for x, y in rotor_positions(rotors, arm)]
    for i, (mx, my) in enumerate(motors):
        out.append(f'<circle cx="{mx:.1f}" cy="{my:.1f}" r="{prop_r:.1f}" fill="var(--disc)" fill-opacity=".12" stroke="var(--disc)" stroke-opacity=".75" stroke-width="1.4"/>')
        out.append(f'<g class="spin{" back" if i % 2 else ""}" style="transform-origin:{mx:.1f}px {my:.1f}px">'
                   f'<rect x="{mx - prop_r * 0.95:.1f}" y="{my - prop_r * 0.075:.1f}" width="{prop_r * 1.9:.1f}" height="{prop_r * 0.15:.1f}" rx="{prop_r * 0.075:.1f}" fill="var(--disc)" fill-opacity=".6"/></g>')
    for mx, my in motors:
        out.append(f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{mx:.1f}" y2="{my:.1f}" stroke="var(--ink)" stroke-width="{max(3.0, geometry["wheelbase_mm"] * 0.03 * s):.1f}" stroke-linecap="round"/>')
    out.append(f'<rect x="{cx - plate / 2:.1f}" y="{cy - plate / 2:.1f}" width="{plate:.1f}" height="{plate:.1f}" rx="{plate * 0.22:.1f}" fill="var(--surface)" stroke="var(--ink)" stroke-width="2"/>')
    for it in geometry.get("items", []):
        if it["id"] == "battery":
            (l, w, _h), (x, y, _z) = it["size"], it["pos"]
            out.append(f'<rect x="{cx + y * s - w * s / 2:.1f}" y="{cy + x * s - l * s / 2:.1f}" width="{w * s:.1f}" height="{l * s:.1f}" rx="2" fill="var(--battery)"/>')
    for mx, my in motors:
        out.append(f'<circle cx="{mx:.1f}" cy="{my:.1f}" r="{motor_r:.1f}" fill="var(--ink)"/>')
    return "".join(out)


def hero_svg(facts: dict[str, Any], shown: dict[str, Any]) -> str:
    """The banner. `shown` is the design record drawn on it."""
    h = 430
    a, g = shown["aircraft"], shown["geometry"]
    asked = facts["confidence_asked"] * 100
    stats = [(f"{facts['profiles_built']} of {len(facts['profiles'])}", "seeded profiles build", f"at {asked:g} % confidence or more"),
             (f"{facts['by_origin'].get('generated', 0)}", "new designs: a model", "proposed, physics built"),
             (f"{facts['parts']:,}", "sourced parts, each field", "with its source and date")]
    mark, mark_css, _mark_h = logo_embedded(56, 34, 132)  # the logo, alive: its drone hovers and its rotors turn
    body = [(mark + '<text x="204" y="104" font-size="54" font-weight="700" class="ink" letter-spacing="-1.5">Rotorforge</text>'
            '<text x="64" y="166" font-size="24" font-weight="600" class="ink">A mission in, a proven aircraft out.</text>'
            '<text x="64" y="197" font-size="16" class="muted">Deterministic, physics-based parts picker for quad and hexa</text>'
            '<text x="64" y="220" font-size="16" class="muted">multirotors, with the workshop to build them. Every number is</text>'
            '<text x="64" y="243" font-size="16" class="muted">sourced, and what the numbers do not support is refused.</text>')]
    for i, (value, line1, line2) in enumerate(stats):
        x = 64 + i * 210
        body.append(f'<rect x="{x}" y="278" width="196" height="108" rx="14" fill="var(--surface)" stroke="var(--edge)"/>'
                    f'<text x="{x + 16}" y="322" font-size="30" font-weight="700" class="mono ink">{esc(value)}</text>'
                    f'<text x="{x + 16}" y="347" font-size="12" class="muted">{esc(line1)}</text><text x="{x + 16}" y="364" font-size="12" class="muted">{esc(line2)}</text>')
    # the design, as the engine built it
    cx, cy = 1046.0, 204.0
    span = float(g["overall_diameter_mm"])
    s = 290.0 / span
    body.append(_spinning_view(g, cx, cy, s))
    # dimension line across the wheelbase, and the figures as callouts
    wb = float(g["wheelbase_mm"]) * s
    body.append(f'<path d="M{cx - wb / 2:.1f} {cy + 176:.1f} V{cy + 188:.1f} M{cx - wb / 2:.1f} {cy + 182:.1f} H{cx + wb / 2:.1f} M{cx + wb / 2:.1f} {cy + 176:.1f} V{cy + 188:.1f}" stroke="var(--muted)" stroke-width="1.3" fill="none"/>'
                f'<text x="{cx:.1f}" y="{cy + 204:.1f}" text-anchor="middle" font-size="12.5" class="mono muted">wheelbase {g["wheelbase_mm"]:,.0f} mm</text>')
    kicker, name = shown["name"].split(": ", 1) if ": " in shown["name"] else ("", shown["name"])
    callouts = [(f"{a['rotors']} x {a['prop_in']:g} in", "propellers"), (f"{a['auw_g'] / 1000:.2f} kg", "take-off mass"), (f"{a['hover_min']:.0f} min", "hover"),
                (f"{shown['confidence']['score'] * 100:.1f} %", "confidence")]
    for i, (value, label) in enumerate(callouts):
        x, y = 742, 86 + i * 62
        body.append(f'<text x="{x}" y="{y}" font-size="22" font-weight="700" class="mono ink">{esc(value)}</text><text x="{x}" y="{y + 19}" font-size="12.5" class="muted">{esc(label)}</text>')
    body.append(f'<text x="742" y="352" font-size="12.5" class="muted">{esc(kicker)}</text><text x="742" y="371" font-size="14" font-weight="600" class="ink">{esc(capital(name))}</text>'
                f'<text x="742" y="390" font-size="12.5" class="muted">as the engine built it</text>')
    spin = ("@keyframes turn{to{transform:rotate(360deg)}}.spin{animation:turn 1.6s linear infinite}.spin.back{animation-direction:reverse}"
            "@media (prefers-reduced-motion: reduce){.spin{animation:none}}")
    return _svg(W, h, "Rotorforge: a mission in, a proven aircraft out", "".join(body), spin + mark_css)


# ----------------------------------------------------------------------------- the pipeline
def pipeline_svg(facts: dict[str, Any]) -> str:
    """A request's way through the engine, with what feeds it and what comes out."""
    h = 392
    boxes = [
        (40, "1. The mission", ["A saved profile, a live form", "or a conversation fills one", "requirement set: what to carry,", "how far, how long, in what wind."]),
        (350, "2. The engine", ["Physics on every candidate:", "thrust, power, energy, heat, CG.", "Field-against-field proofs of", "every interface between parts."]),
        (660, "3. The verdict", ["Monte Carlo over the sourced", "figures' uncertainty gives the", "confidence. Below the bar the", "request is refused, with numbers."]),
        (970, "4. What you get", ["Parts with store listings, wiring,", "placement and CG, a 3D view,", "firmware, a build guide and the", "workshop to build the fleet."]),
    ]
    body = ['<defs><marker id="tip" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M1 1 L9 5 L1 9 Z" fill="var(--muted)"/></marker></defs>']
    for x, title, lines in boxes:
        body.append(f'<rect x="{x}" y="40" width="270" height="150" rx="14" fill="var(--surface)" stroke="var(--edge2)" stroke-width="1.3"/>'
                    f'<text x="{x + 20}" y="74" font-size="17" font-weight="650" class="ink">{esc(title)}</text>')
        for i, line in enumerate(lines):
            body.append(f'<text x="{x + 20}" y="{102 + i * 20}" font-size="13.5" class="muted">{esc(line)}</text>')
    for x in (310, 620, 930):
        body.append(f'<line x1="{x + 4}" y1="115" x2="{x + 36}" y2="115" stroke="var(--muted)" stroke-width="1.6" marker-end="url(#tip)"/>')
    # what feeds the engine, and where the model sits
    body.append(f'<rect x="350" y="246" width="270" height="106" rx="14" fill="var(--surface2)" stroke="var(--edge2)"/>'
                f'<text x="370" y="278" font-size="15" font-weight="650" class="ink">The sourced catalogue</text>'
                f'<text x="370" y="302" font-size="13.5" class="muted">{facts["parts"]:,} parts from makers\' own pages,</text>'
                f'<text x="370" y="322" font-size="13.5" class="muted">each field with its source and date.</text>'
                f'<line x1="485" y1="244" x2="485" y2="196" stroke="var(--muted)" stroke-width="1.6" marker-end="url(#tip)"/>')
    body.append('<rect x="660" y="246" width="270" height="106" rx="14" fill="var(--surface2)" stroke="var(--edge2)"/>'
                '<text x="680" y="278" font-size="15" font-weight="650" class="ink">The policy table</text>'
                '<text x="680" y="302" font-size="13.5" class="muted">Every margin with its meaning.</text>'
                '<text x="680" y="322" font-size="13.5" class="muted">Yours to change; the physics is not.</text>'
                '<line x1="795" y1="244" x2="795" y2="196" stroke="var(--muted)" stroke-width="1.6" marker-end="url(#tip)"/>')
    body.append('<rect x="40" y="246" width="270" height="106" rx="14" fill="none" stroke="var(--action)" stroke-width="1.4"/>'
                '<text x="60" y="278" font-size="15" font-weight="650" class="ink">Where a language model sits</text>'
                '<text x="60" y="302" font-size="13.5" class="muted">In front, filling the request, and</text>'
                '<text x="60" y="322" font-size="13.5" class="muted">behind, writing English. It never</text>'
                '<text x="60" y="342" font-size="13.5" class="muted">changes a number or picks a part.</text>'
                '<line x1="175" y1="244" x2="175" y2="196" stroke="var(--action)" stroke-width="1.6" marker-end="url(#tip)"/>')
    body.append('<rect x="970" y="246" width="270" height="106" rx="14" fill="none" stroke="var(--ok)" stroke-width="1.4"/>'
                '<text x="990" y="278" font-size="15" font-weight="650" class="ink">The design library</text>'
                '<text x="990" y="302" font-size="13.5" class="muted">A build at the confidence asked is</text>'
                '<text x="990" y="322" font-size="13.5" class="muted">kept as a record with what computed</text>'
                '<text x="990" y="342" font-size="13.5" class="muted">it and who verified it.</text>'
                '<line x1="1105" y1="196" x2="1105" y2="244" stroke="var(--ok)" stroke-width="1.6" marker-end="url(#tip)"/>')
    return _svg(W, h, "A request's way through the engine: the mission, the engine, the verdict, the outputs", "".join(body))


# ----------------------------------------------------------------------------- the fleet at one scale
def fleet_svg(facts: dict[str, Any]) -> str:
    """The seeded profiles that build, from above at one scale, lightest first: what scaling means. The aircraft flow along rows, each
    as wide as its own span (a small one keeps the width its name needs), at the largest scale that fits them in three rows."""
    built = sorted((d for d in facts["designs"] if d["origin"] != "generated"), key=lambda d: d["aircraft"]["auw_g"])
    if not built:
        return _svg(W, 120, "No seeded profile builds", '<text x="40" y="66" font-size="16" class="muted">No seeded profile builds on this catalogue.</text>')
    spans = [float(d["geometry"]["overall_diameter_mm"]) for d in built]
    inner, gap, label_w, max_rows = W - 80, 18, 108, 3

    def rows_at(s: float) -> list[list[int]]:
        rows: list[list[int]] = [[]]
        used = 0.0
        for i, span in enumerate(spans):
            w = max(span * s, label_w)
            if rows[-1] and used + gap + w > inner:
                rows.append([])
                used = 0.0
            used += (gap if rows[-1] else 0) + w
            rows[-1].append(i)
        return rows

    lo, hi = 0.01, 1.0
    for _ in range(40):  # the largest scale whose flow fits the rows
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if len(rows_at(mid)) <= max_rows and max(spans) * mid <= inner else (lo, mid)
    s = lo
    rows = rows_at(s)
    bar_mm = next(b for b in (1000, 500, 200, 100) if b * s <= 220)
    body = ['<text x="40" y="50" font-size="19" font-weight="650" class="ink">One scale, every seeded profile that builds</text>',
            f'<text x="40" y="74" font-size="13.5" class="muted">From above, lightest first. The bar is {bar_mm:,} mm.</text>',
            f'<path d="M{W - 40 - bar_mm * s:.1f} 58 V70 M{W - 40 - bar_mm * s:.1f} 64 H{W - 40} M{W - 40} 58 V70" stroke="var(--muted)" stroke-width="1.4" fill="none"/>']
    y = 104.0
    for row in rows:
        tall = max(spans[i] for i in row) * s
        widths = [max(spans[i] * s, label_w) for i in row]
        x = 40 + (inner - sum(widths) - gap * (len(row) - 1)) / 2  # the row centred
        for i, w in zip(row, widths, strict=True):
            d = built[i]
            cx, cy = x + w / 2, y + tall / 2
            body.append(top_view(d["geometry"], cx, cy, s, detail=False))
            lines = wrap(capital(d["name"].split(": ", 1)[-1]), 18, 2)
            for j, line in enumerate(lines):
                body.append(f'<text x="{cx:.1f}" y="{y + tall + 20 + j * 14:.1f}" text-anchor="middle" font-size="11" class="muted">{esc(line)}</text>')
            body.append(f'<text x="{cx:.1f}" y="{y + tall + 20 + len(lines) * 14 + 3:.1f}" text-anchor="middle" font-size="12" font-weight="650" class="mono ink">{d["aircraft"]["auw_g"] / 1000:.2f} kg</text>')
            x += w + gap
        y += tall + 82
    return _svg(W, int(y + 4), "The seeded profiles that build, from above at one scale", "".join(body))


# ----------------------------------------------------------------------------- the span of the library
def _log_ticks(lo: float, hi: float) -> list[float]:
    ticks = []
    for decade in range(math.floor(math.log10(lo)) - 1, math.ceil(math.log10(hi)) + 1):
        for m in (1, 2, 5):
            v = m * 10.0**decade
            if lo <= v <= hi:
                ticks.append(v)
    return ticks


def scale_svg(facts: dict[str, Any]) -> str:
    """Every design of the library by take-off mass and propeller diameter, both on logarithmic axes, by origin. A static picture:
    the legend names the series, the lightest and the heaviest are labelled, and the records are the table behind it."""
    designs = facts["designs"]
    h = 560
    left, right, top, bottom = 86, 40, 96, 70
    pw, ph = W - left - right, h - top - bottom
    if not designs:
        return _svg(W, 120, "The library holds no design", '<text x="40" y="66" font-size="16" class="muted">The library holds no design yet.</text>')
    xs = [d["aircraft"]["auw_g"] / 1000.0 for d in designs]
    ys = [float(d["aircraft"]["prop_in"]) for d in designs]
    x_lo, x_hi = min(xs) / 1.35, max(xs) * 1.35
    y_lo, y_hi = min(ys) / 1.45, max(ys) * 1.4  # room under the lowest dot and over the highest for a name

    def px(v: float) -> float:
        return left + (math.log10(v) - math.log10(x_lo)) / (math.log10(x_hi) - math.log10(x_lo)) * pw

    def py(v: float) -> float:
        return top + ph - (math.log10(v) - math.log10(y_lo)) / (math.log10(y_hi) - math.log10(y_lo)) * ph

    body = ['<text x="40" y="46" font-size="19" font-weight="650" class="ink">How far the library spans</text>',
            f'<text x="40" y="70" font-size="13.5" class="muted">Every design kept at {facts["confidence_asked"] * 100:g} % confidence or more, by take-off mass and propeller diameter. Both axes are logarithmic.</text>',
            f'<rect x="{left}" y="{top}" width="{pw}" height="{ph}" rx="8" fill="var(--surface)"/>']
    for v in _log_ticks(x_lo, x_hi):
        body.append(f'<line x1="{px(v):.1f}" y1="{top}" x2="{px(v):.1f}" y2="{top + ph}" stroke="var(--edge)" stroke-width="1"/>'
                    f'<text x="{px(v):.1f}" y="{top + ph + 22}" text-anchor="middle" font-size="12.5" class="mono muted">{v:g}</text>')
    for v in _log_ticks(y_lo, y_hi):
        body.append(f'<line x1="{left}" y1="{py(v):.1f}" x2="{left + pw}" y2="{py(v):.1f}" stroke="var(--edge)" stroke-width="1"/>'
                    f'<text x="{left - 12}" y="{py(v) + 4:.1f}" text-anchor="end" font-size="12.5" class="mono muted">{v:g}</text>')
    body.append(f'<text x="{left + pw / 2:.0f}" y="{h - 22}" text-anchor="middle" font-size="13" class="muted">Take-off mass, kg</text>'
                f'<text x="24" y="{top + ph / 2:.0f}" text-anchor="middle" font-size="13" class="muted" transform="rotate(-90 24 {top + ph / 2:.0f})">Propeller diameter, in</text>')
    order = {"generated": 0, "type": 1, "reference": 2}  # the many first, so the few sit on top
    for d in sorted(designs, key=lambda d: order[d["origin"]]):
        x, y = px(d["aircraft"]["auw_g"] / 1000.0), py(float(d["aircraft"]["prop_in"]))
        body.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6.5" fill="var(--s-{d["origin"]})" stroke="var(--surface)" stroke-width="2"/>')
    # the two ends, named
    lightest, heaviest = min(designs, key=lambda d: d["aircraft"]["auw_g"]), max(designs, key=lambda d: d["aircraft"]["auw_g"])
    # the lightest named under its dot, the heaviest over its own: clear of the dots between them, on a halo of the surface
    for d, anchor, y1, y2 in ((lightest, "start", 24, 40), (heaviest, "end", -32, -16)):
        x, y = px(d["aircraft"]["auw_g"] / 1000.0), py(float(d["aircraft"]["prop_in"]))
        name = capital(d["name"].split(": ", 1)[-1])
        x0 = x - 6 if anchor == "start" else x + 6
        body.append(f'<text x="{x0:.1f}" y="{y + y1:.1f}" text-anchor="{anchor}" font-size="12.5" font-weight="600" class="ink halo">{esc(name)}</text>'
                    f'<text x="{x0:.1f}" y="{y + y2:.1f}" text-anchor="{anchor}" font-size="12" class="mono muted halo">{d["aircraft"]["auw_g"] / 1000:.2f} kg, '
                    f'{d["aircraft"]["rotors"]} x {d["aircraft"]["prop_in"]:g} in</text>')
    counts = Counter(d["origin"] for d in designs)
    lx = W - right
    for key in ("generated", "type", "reference"):
        label = f"{SERIES[key][2]} ({counts.get(key, 0)})"
        width = len(label) * 7.1 + 30
        lx -= width
        body.append(f'<circle cx="{lx + 8:.1f}" cy="41" r="6" fill="var(--s-{key})"/><text x="{lx + 20:.1f}" y="45.5" font-size="13" class="muted">{esc(label)}</text>')
    return _svg(W, h, "Every design of the library by take-off mass and propeller diameter", "".join(body), ".halo{paint-order:stroke;stroke:var(--surface);stroke-width:5px;stroke-linejoin:round}")


# ----------------------------------------------------------------------------- writing them
def write_all(root: Path) -> list[Path]:
    """Every picture written under `docs/assets/`; pictures of designs and badges no longer in the library are removed. Returns the files."""
    facts = library_facts(root)
    assets = root / "docs" / "assets"
    written: list[Path] = []

    def put(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n")
        written.append(path)

    for d in facts["designs"]:
        put(assets / "designs" / f"{d['id']}.svg", card_svg(d))
    for p in facts["profiles"]:
        if p["outcome"] != "build":
            put(assets / "designs" / f"{Path(p['file']).stem}.svg", card_svg(p))
    for name, text in badges(facts).items():
        put(assets / "badges" / f"{name}.svg", text)
    by_id = {d["id"]: d for d in facts["designs"]}
    shown = by_id.get("t07-heavy-cinema-hexacopter") or (max(facts["designs"], key=lambda d: d["aircraft"]["rotors"] * 100 + d["aircraft"]["auw_g"] / 1e6) if facts["designs"] else None)
    if shown is not None:
        put(assets / "hero.svg", hero_svg(facts, shown))
    put(assets / "logo.svg", logo_svg())  # the logo on its own: animated, in the reader's light or dark scheme
    put(assets / "pipeline.svg", pipeline_svg(facts))
    put(assets / "fleet.svg", fleet_svg(facts))
    put(assets / "scale.svg", scale_svg(facts))
    keep = {p.resolve() for p in written}
    for sub in ("designs", "badges"):
        for old in (assets / sub).glob("*.svg"):
            if old.resolve() not in keep:
                old.unlink()
    return written


# ----------------------------------------------------------------------------- the README's results, written from the records
BEGIN, END = "<!-- designs:begin (written by `python scripts/designs.py pictures`; edit the records, not this block) -->", "<!-- designs:end -->"
ORIGIN_DIR = {"reference": "reference", "type": "types", "generated": "generated"}


def _percent(score: float) -> str:
    return f"{score * 100:.1f} %"


def _card(entry: dict[str, Any], width: str = "32%") -> str:
    """One card as a linked image: a design links to its record, a refused profile to the table of the profiles' answers."""
    if isinstance(entry.get("aircraft"), dict):
        alt = f"{capital(entry['name'])}: {entry['aircraft']['layout']}, {entry['aircraft']['prop_in']:g} in, {entry['aircraft']['cells']}S, {entry['aircraft']['auw_g'] / 1000:.2f} kg, confidence {_percent(entry['confidence']['score'])}"
        return f'<a href="catalog_data/designs/{ORIGIN_DIR[entry["origin"]]}/{entry["id"]}.json"><img src="docs/assets/designs/{entry["id"]}.svg" width="{width}" align="top" alt="{esc(alt)}"></a>'
    stem = Path(entry["file"]).stem
    return f'<a href="catalog_data/designs/profiles.json"><img src="docs/assets/designs/{stem}.svg" width="{width}" align="top" alt="{esc(capital(entry["name"]))}: refused on {esc(_constraint(entry["constraint"]))}"></a>'


def _gallery(entries: list[dict[str, Any]]) -> str:
    return '<p align="center">\n' + "\n".join(_card(e) for e in entries) + "\n</p>"


def _constraint(name: Any) -> str:
    """A refusal's constraint in words: a failed proof by its interface, a check by its name."""
    text = str(name)
    if text.startswith("compatibility: "):
        rest = text[len("compatibility: "):]
        return "compatibility, " + rest[:1].lower() + rest[1:]
    return CONSTRAINT_WORDS.get(text, text.replace("_", " "))


def _profile_rows(facts: dict[str, Any], origin: str) -> list[str]:
    """The answers to the profiles of one origin as a table. Who verified them is said once under it when it is one verifier on one
    day, else on every row."""
    by_id = {d["id"]: d for d in facts["designs"]}
    mine = [p for p in facts["profiles"] if p["origin"] == origin]
    who = sorted({(p["verified_by"], p["verified_on"]) for p in mine})
    each = len(who) > 1
    rows = ["| Profile | Answer | Aircraft | Take-off | Hover | Range | Confidence |" + (" Verified by |" if each else ""), "|---|---|---|---|---|---|---|" + ("---|" if each else "")]
    for p in mine:
        name = capital(p["name"])
        tail = f" {p['verified_by']}, {p['verified_on']} |" if each else ""
        if p["outcome"] == "build":
            a = by_id[p["design"]]["aircraft"]
            flight = ("ground power", "on its tether") if a.get("tethered") else (f"{a['hover_min']:.0f} min", f"{a['range_km']:.1f} km")
            rows.append(f"| [{name}](catalog_data/designs/{ORIGIN_DIR[origin]}/{p['design']}.json) | built | {a['layout']}, {a['rotors']} x {a['prop_in']:g} in, {a['cells']}S | "
                        f"{a['auw_g'] / 1000:.2f} kg | {flight[0]} | {flight[1]} | **{_percent(p['confidence'])}** |{tail}")
        else:
            rows.append(f"| {name} | refused on {_constraint(p['constraint'])} | {capital(str(p['possible']))} | | | | |{tail}")
    if not each and who:
        rows += ["", f"Every answer in this table was verified by {who[0][0]} on {who[0][1]}."]
    return rows


def readme_block(facts: dict[str, Any]) -> str:
    """The README's results, from the records: the answers to the 21 types and the six reference aircraft with their cards, the fleet
    at one scale, and the generated designs with the runs that made them."""
    designs, profiles = facts["designs"], facts["profiles"]
    by_id = {d["id"]: d for d in designs}
    asked = f"{facts['confidence_asked'] * 100:g} %"
    out = [BEGIN, ""]

    def of(origin: str, outcome: str) -> list[dict[str, Any]]:
        return [by_id[p["design"]] if outcome == "build" else p for p in profiles if p["origin"] == origin and p["outcome"] == outcome]

    types_line = (f"**{facts['types_built']} of the {facts['types']} types build at {asked} confidence or more** on the sourced catalogue. The others are refused with "
                  "the numbers: what was asked, what is possible, and what the catalogue lacks. A card links to the type's record.")
    out += ["### The 21 foundational types", "", types_line, "", _gallery(of("type", "build")), "", _gallery(of("type", "refusal")), "", *_profile_rows(facts, "type"), ""]
    out += ["### The six reference aircraft", "",
            f"The acceptance requests the engine was first built against, asked at the same {asked}: {facts['reference_built']} of {facts['reference']} build.", "",
            _gallery(of("reference", "build") + of("reference", "refusal")), "", *_profile_rows(facts, "reference"), ""]
    out += ["### One scale", "", '<p align="center"><img src="docs/assets/fleet.svg" width="100%" alt="The seeded profiles that build, from above at one scale"></p>', ""]
    generated = sorted((d for d in designs if d["origin"] == "generated"), key=lambda d: d["aircraft"]["auw_g"])
    out += ["### Designs that did not exist", ""]
    if generated:
        models = sorted({str((d.get("lineage") or {}).get("proposed_by")) for d in generated})
        distinct = len({(d["selection"].get("layout"), json.dumps(d["selection"].get("roles", {}), sort_keys=True)) for d in generated})
        kept_line = (f"The generator drew {facts['proposed']} crossings of the library's designs, a model ({', '.join(models)}) wrote a request for each, and the engine built "
                     f"every one. **{facts['kept']} stand at {asked} confidence or more** and are kept, from {generated[0]['aircraft']['auw_g'] / 1000:.2f} kg to "
                     f"{generated[-1]['aircraft']['auw_g'] / 1000:.2f} kg at take-off, on {distinct} different sets of motor, propeller, ESC, controller and battery.")
        out += [kept_line, "", '<p align="center"><img src="docs/assets/scale.svg" width="100%" alt="Every design of the library by take-off mass and propeller diameter"></p>', ""]
        rows = ["| Run | Proposed by | Drawn | Kept | Refused | Not built for another reason | Lightest | Heaviest |", "|---|---|---|---|---|---|---|---|"]
        for r in facts["runs"]:
            sm = r["summary"]
            oc = sm.get("outcomes", {})
            other = sum(n for k, n in oc.items() if k not in ("build", "refusal"))
            span = sm.get("take_off_mass_kg", {})
            rows.append(f"| [{r['run']}](catalog_data/designs/runs/{r['run']}.json) | {r['proposed_by']} | {sm.get('proposed', 0)} | **{sm.get('kept', 0)}** | {oc.get('refusal', 0)} | {other} | "
                        f"{span.get('lightest', 'n/a')} kg | {span.get('heaviest', 'n/a')} kg |")
        out += [*rows, ""]
        if facts["refused_on"]:
            out += ["What the engine refused, by the constraint it named (each refusal is in its run's report with what was asked and what is possible):", "",
                    "| Refused on | Requests |", "|---|---|", *[f"| {_constraint(k)} | {n} |" for k, n in facts["refused_on"].items()], ""]
        shown, rest = generated[:9], generated[9:]
        out += ["The lightest nine, then the rest:", "", _gallery(shown), ""]
        if rest:
            out += ["<details>", f"<summary>The other {len(rest)} generated designs</summary>", "", _gallery(rest), "", "</details>", ""]
        out += ["| Design | Purpose | Aircraft | Take-off | Confidence | Drawn from |", "|---|---|---|---|---|---|"]
        for d in generated:
            a, lineage = d["aircraft"], d.get("lineage") or {}
            parents = " and ".join(capital(str(x).split(": ", 1)[-1]) for x in lineage.get("parents", []))
            out.append(f"| [{capital(d['name'])}](catalog_data/designs/generated/{d['id']}.json) | {d.get('purpose') or ''} | {a['layout']}, {a['rotors']} x {a['prop_in']:g} in, {a['cells']}S | "
                       f"{a['auw_g'] / 1000:.2f} kg | **{_percent(d['confidence']['score'])}** | {parents}, scale {lineage.get('scale', 1):g} |")
        out.append("")
    else:
        out += ["No generated design is kept yet: `python scripts/designs.py generate` makes them.", ""]
    out.append(END)
    return "\n".join(out)


def write_readme(root: Path, facts: dict[str, Any] | None = None) -> bool:
    """The README's results block written again from the records; True when the file changed. The block lies between two marker lines
    and nothing outside them is touched."""
    path = root / "README.md"
    text = path.read_text()
    if BEGIN not in text or END not in text:
        raise ValueError(f"{path}: no results block ({BEGIN} ... {END})")
    block = readme_block(facts or library_facts(root))
    new = text[:text.index(BEGIN)] + block + text[text.index(END) + len(END):]
    if new != text:
        path.write_text(new)
    return new != text
