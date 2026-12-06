"""A design's card (OUT-029): one SVG picture of a verified design, or of a refused profile, drawn from its record.

The aircraft is drawn from above to scale, from the geometry the record keeps of the engine's placement (wheelbase, arms, propeller
discs, the plate and each placed part), with a scale bar; under it the headline figures, the confidence against the confidence asked
and who verified it. A refused profile's card states the constraint, what was asked and what is possible. Every figure on a card is
copied from the record: nothing is computed here but where a line goes.

The SVG is self-contained (no script, no font or image fetched), follows the page's light or dark scheme (`theme="auto"`) or one
fixed scheme, and uses the theme's colours (`rotorforge_web/src/styles.css`).
"""
from __future__ import annotations

import html
import math
from collections.abc import Mapping
from typing import Any

WIDTH = 400
SANS = "Geist, Inter, ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
MONO = "'Geist Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
# the theme's tokens (styles.css), light then dark; battery, cargo and part are the placement drawing's own part colours
LIGHT = {"paper": "#f2f2ed", "surface": "#ffffff", "surface2": "#f0f0ea", "edge": "#e1e1d8", "edge2": "#c9cabf", "ink": "#3a3f63", "text": "#1f2235", "muted": "#5a5e78",
         "faint": "#868aa0", "action": "#118ab2", "accent": "#7cd5c7", "ok": "#1f7a58", "oksoft": "#dcf2e8", "danger": "#b23b30", "dangersoft": "#f8e1de",
         "battery": "#e8913c", "cargo": "#8a5620", "part": "#868aa0", "disc": "#118ab2"}
DARK = {"paper": "#0b0d12", "surface": "#12151c", "surface2": "#1a1e27", "edge": "#252a35", "edge2": "#353b49", "ink": "#f3f4f6", "text": "#e2e5ea", "muted": "#9aa1ad",
        "faint": "#6f7683", "action": "#38bdf8", "accent": "#7cd5c7", "ok": "#4ade80", "oksoft": "#0e2618", "danger": "#f87171", "dangersoft": "#2d1416",
        "battery": "#e8913c", "cargo": "#b07a3c", "part": "#6f7683", "disc": "#7cd5c7"}
ORIGIN_WORDS = {"reference": "Reference aircraft", "type": "Foundational type", "generated": "Generated design"}
CONSTRAINT_WORDS = {"catalogue": "the catalogue", "payload": "payload", "range": "range", "payload_and_range": "payload and range", "endurance": "endurance",
                    "thrust_to_weight": "thrust-to-weight", "confidence": "confidence", "budget": "budget", "sub_250g": "the 250 g limit", "max_dimension": "the size limit",
                    "cruise_authority": "cruise authority", "climb": "climb", "motor_thermal": "motor temperature", "pack_power": "pack power", "inputs": "the request",
                    "tether_power": "tether power", "tether_reserve": "the tether reserve", "link_range": "link range", "fibre": "fibre length",
                    "throttle_headroom": "throttle headroom at hover", "motor_out": "motor-out tolerance", "pack_fraction": "the pack's share of the mass"}
SCALE_BARS_MM = (10, 20, 50, 100, 200, 500, 1000, 2000)
PURPOSE_LINES = 4  # the lines a generated design's purpose may take on its card
UNDER_PLATE = ("cargo", "spool", "cam_down")  # parts hung under the plate: drawn in outline
LEFT_OUT = ("legs", "frame_plate")  # the plate is drawn from its own figure, the legs are under it


def esc(text: Any) -> str:
    return html.escape(str(text), quote=True)


def wrap(text: str, width: int, lines: int | None = None) -> list[str]:
    """`text` broken at spaces into lines of at most `width` characters; with `lines`, no more than that many, the last cut at a word."""
    out: list[str] = []
    line = ""
    for word in str(text).split():
        if line and len(line) + 1 + len(word) > width:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        out.append(line)
    return out if lines is None else out[:lines]


def capital(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def style(theme: str = "auto", extra: str = "") -> str:
    """The card's style block: the theme's colours as variables, light, dark, or following the page (`auto`)."""
    def block(colours: Mapping[str, str]) -> str:
        return "".join(f"--{k}:{v};" for k, v in colours.items())

    if theme == "light":
        variables = f"svg{{{block(LIGHT)}}}"
    elif theme == "dark":
        variables = f"svg{{{block(DARK)}}}"
    else:
        variables = f"svg{{{block(LIGHT)}}}@media (prefers-color-scheme: dark){{svg{{{block(DARK)}}}}}"
    return (f"<style>{variables}"
            f"text{{font-family:{SANS};fill:var(--text)}}.mono{{font-family:{MONO}}}.muted{{fill:var(--muted)}}.faint{{fill:var(--faint)}}"
            f".kicker{{font-size:10.5px;font-weight:600;letter-spacing:.04em}}.name{{font-size:17px;font-weight:650;fill:var(--ink)}}"
            f".label{{font-size:10px;fill:var(--muted)}}.value{{font-size:14.5px;font-weight:600;font-family:{MONO};fill:var(--ink)}}"
            f".small{{font-size:10.5px}}.body{{font-size:11.5px}}{extra}</style>")


def rotor_positions(rotors: int, arm_mm: float) -> list[tuple[float, float]]:
    """(x aft, y right) of each motor, mm: an X layout with no arm straight ahead, as the placement lays it out."""
    out = []
    for i in range(rotors):
        ang = math.pi / rotors + i * 2 * math.pi / rotors
        out.append((-arm_mm * math.cos(ang), arm_mm * math.sin(ang)))
    return out


def top_view(geometry: Mapping[str, Any], cx: float, cy: float, px_per_mm: float, detail: bool = True) -> str:
    """The aircraft from above, nose up, centred on (cx, cy): propeller discs with a blade each, arms, the plate, the placed parts
    (those hung under the plate in outline) and the motors. `detail` off draws the silhouette only (discs, arms, plate)."""
    s = px_per_mm
    rotors, arm = int(geometry["rotors"]), float(geometry["arm_length_mm"])
    prop_r = float(geometry["prop_diameter_mm"]) / 2 * s
    plate = float(geometry["plate_mm"]) * s
    motor_r = max(1.6, float(geometry.get("motor_diameter_mm") or geometry["prop_diameter_mm"] * 0.1) / 2 * s)
    arm_w = max(1.6, float(geometry["wheelbase_mm"]) * 0.03 * s)

    def at(x_aft: float, y_right: float) -> tuple[float, float]:
        return cx + y_right * s, cy + x_aft * s

    motors = [at(x, y) for x, y in rotor_positions(rotors, arm)]
    out: list[str] = []
    for i, (mx, my) in enumerate(motors):
        tilt = 35 + i * 360 / rotors  # each blade at its own angle, so the discs do not read as a stamp
        out.append(f'<circle cx="{mx:.1f}" cy="{my:.1f}" r="{prop_r:.1f}" fill="var(--disc)" fill-opacity=".13" stroke="var(--disc)" stroke-opacity=".7" stroke-width="1"/>')
        out.append(f'<rect x="{mx - prop_r * 0.94:.1f}" y="{my - max(1.0, prop_r * 0.075):.1f}" width="{prop_r * 1.88:.1f}" height="{max(2.0, prop_r * 0.15):.1f}" '
                   f'rx="{max(1.0, prop_r * 0.075):.1f}" fill="var(--disc)" fill-opacity=".55" transform="rotate({tilt:.0f} {mx:.1f} {my:.1f})"/>')
    for mx, my in motors:
        out.append(f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{mx:.1f}" y2="{my:.1f}" stroke="var(--ink)" stroke-width="{arm_w:.1f}" stroke-linecap="round"/>')
    out.append(f'<rect x="{cx - plate / 2:.1f}" y="{cy - plate / 2:.1f}" width="{plate:.1f}" height="{plate:.1f}" rx="{plate * 0.22:.1f}" fill="var(--surface2)" stroke="var(--ink)" stroke-width="1.4"/>')
    if detail:
        for it in geometry.get("items", []):
            if it["id"] in LEFT_OUT:
                continue
            (l, w, _h), (x, y, _z) = it["size"], it["pos"]
            px, py = at(x, y)
            colour = {"battery": "var(--battery)", "cargo": "var(--cargo)"}.get(it["id"], "var(--part)")
            under = it["id"] in UNDER_PLATE
            paint = f'fill="{colour}" fill-opacity=".14" stroke="{colour}" stroke-width="1.2" stroke-dasharray="3 2"' if under else f'fill="{colour}" stroke="var(--surface)" stroke-width=".8"'
            if it["shape"] in ("cylinder", "disc"):
                out.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{max(1.5, l / 2 * s):.1f}" {paint}/>')
            else:  # a box's length runs fore and aft: up and down on the card
                out.append(f'<rect x="{px - max(2.0, w * s) / 2:.1f}" y="{py - max(2.0, l * s) / 2:.1f}" width="{max(2.0, w * s):.1f}" height="{max(2.0, l * s):.1f}" rx="1.5" {paint}/>')
        nose = cy - plate / 2
        out.append(f'<path d="M{cx - 4:.1f} {nose + 1:.1f} L{cx:.1f} {nose - 5:.1f} L{cx + 4:.1f} {nose + 1:.1f} Z" fill="var(--ink)"/>')
    for mx, my in motors:
        out.append(f'<circle cx="{mx:.1f}" cy="{my:.1f}" r="{motor_r:.1f}" fill="var(--ink)"/>')
    return "".join(out)


def scale_bar(span_mm: float, px_per_mm: float, x: float, y: float) -> str:
    """A bar of a round length, the longest that fits a quarter of the span, with its length in words."""
    target = span_mm * 0.3
    bar = max((b for b in SCALE_BARS_MM if b <= target), default=SCALE_BARS_MM[0])
    w = bar * px_per_mm
    words = f"{bar} mm" if bar < 1000 else f"{bar / 1000:g} m"
    return (f'<path d="M{x:.1f} {y - 3:.1f} V{y + 3:.1f} M{x:.1f} {y:.1f} H{x + w:.1f} M{x + w:.1f} {y - 3:.1f} V{y + 3:.1f}" stroke="var(--muted)" stroke-width="1.2" fill="none"/>'
            f'<text x="{x + w + 6:.1f}" y="{y + 3.5:.1f}" class="small muted mono">{words}</text>')


def _frame(height: int, theme: str, title: str, body: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" width="{WIDTH}" height="{height}" role="img" aria-label="{esc(title)}">'
            f'<title>{esc(title)}</title>{style(theme)}'
            f'<defs><pattern id="dots" width="14" height="14" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r=".8" fill="var(--edge2)"/></pattern></defs>'
            f'<rect x=".75" y=".75" width="{WIDTH - 1.5}" height="{height - 1.5}" rx="14" fill="var(--surface)" stroke="var(--edge)" stroke-width="1.5"/>{body}</svg>')


def _header(kicker: str, colour: str, name: str) -> tuple[str, int]:
    """The kicker and the name on one or two lines; returns the fragment and the y under it."""
    lines = wrap(name, 34, 2)
    out = [f'<text x="24" y="33" class="kicker" style="fill:{colour}">{esc(kicker)}</text>']
    for i, line in enumerate(lines):
        out.append(f'<text x="24" y="{57 + i * 21}" class="name">{esc(line)}</text>')
    return "".join(out), 57 + 21 + 12  # two lines of name are always kept, so the cards of a row are one height


def _kicker(origin: str, name: str) -> tuple[str, str]:
    """(kicker, the name without its number): a type's number moves to the kicker."""
    words = ORIGIN_WORDS.get(origin, "Design")
    if origin == "type" and name.lower().startswith("type ") and ": " in name:
        number, rest = name.split(": ", 1)
        return f"{words} {number[5:]}", capital(rest)
    return words, capital(name)


def _mass(grams: float) -> str:
    return f"{grams / 1000:.2f} kg" if grams >= 1000 else f"{grams:.0f} g"


def _verified_lines(record: Mapping[str, Any]) -> list[str]:
    last = record["verifications"][-1]
    lines = [f"Verified by {last['by']} on {last['on']}"]
    lineage = record.get("lineage") or {}
    if lineage.get("proposed_by"):
        lines.append(f"Request proposed by {lineage['proposed_by']}")
    return lines


def design_card_svg(record: Mapping[str, Any], theme: str = "auto") -> str:
    """The card of a design record (`DesignRecord.model_dump(mode="json")` or the record's JSON file as a dict)."""
    a, g = record["aircraft"], record["geometry"]
    kicker, name = _kicker(record["origin"], record["name"])
    colour = {"type": "var(--action)", "generated": "var(--ok)"}.get(record["origin"], "var(--ink)")
    head, y = _header(kicker, colour, name)
    body = [head]
    purpose = wrap(capital(record.get("purpose") or ""), 62, PURPOSE_LINES)
    for i, line in enumerate(purpose):
        body.append(f'<text x="24" y="{y + 6 + i * 15}" class="body muted">{esc(line)}</text>')
    if record["origin"] == "generated":  # a generated design's card keeps the room of a whole purpose, whatever its length
        y += PURPOSE_LINES * 15 + 10
    # the drawing
    top, box_h = y, 244
    body.append(f'<rect x="20" y="{top}" width="{WIDTH - 40}" height="{box_h}" rx="10" fill="var(--paper)"/><rect x="20" y="{top}" width="{WIDTH - 40}" height="{box_h}" rx="10" fill="url(#dots)"/>')
    span = float(g["overall_diameter_mm"])
    s = min((WIDTH - 40 - 28) / span, (box_h - 36) / span)
    body.append(top_view(g, WIDTH / 2, top + (box_h - 12) / 2, s))
    body.append(scale_bar(span, s, 32, top + box_h - 14))
    body.append(f'<text x="{WIDTH - 32}" y="{top + box_h - 10.5}" text-anchor="end" class="small muted">Wheelbase {g["wheelbase_mm"]:,.0f} mm</text>')
    y = top + box_h + 24
    # the figures
    pack_label = f"Pack, {a['packs_series']} in series" if (a.get("packs_series") or 1) > 1 else "Pack"
    hover = ("Hover on the pack", f"{a['hover_min']:.1f} min") if a.get("tethered") else ("Hover", f"{a['hover_min']:.0f} min")
    reach = ("Flight", "Ground power") if a.get("tethered") else ("Range", f"{a['range_km']:.1f} km" if a["range_km"] < 100 else f"{a['range_km']:.0f} km")
    tiles = [("Take-off mass", _mass(a["auw_g"])), ("Propellers", f"{a['rotors']} x {a['prop_in']:g} in"), (pack_label, f"{a['cells']}S, {a['pack_wh']:.0f} Wh"),
             hover, reach, ("Thrust-to-weight", f"{a['twr_derated']:.2f}")]
    col = (WIDTH - 48) / 3
    for i, (label, value) in enumerate(tiles):
        x, ty = 24 + (i % 3) * col, y + (i // 3) * 42
        body.append(f'<text x="{x:.0f}" y="{ty}" class="label">{esc(label)}</text><text x="{x:.0f}" y="{ty + 18}" class="value">{esc(value)}</text>')
    y += 42 * 2 + 4
    # the confidence against the confidence asked
    score, asked = float(record["confidence"]["score"]), float(record["confidence_asked"])
    bar_x, bar_w = 24, WIDTH - 48
    body.append(f'<line x1="20" y1="{y - 14}" x2="{WIDTH - 20}" y2="{y - 14}" stroke="var(--edge)"/>')
    body.append(f'<text x="24" y="{y + 6}" class="label">Confidence</text><text x="{WIDTH - 24}" y="{y + 8}" text-anchor="end" class="value" style="fill:var(--ok)">{score * 100:.1f} %</text>')
    body.append(f'<rect x="{bar_x}" y="{y + 16}" width="{bar_w}" height="6" rx="3" fill="var(--oksoft)"/><rect x="{bar_x}" y="{y + 16}" width="{bar_w * score:.1f}" height="6" rx="3" fill="var(--ok)"/>')
    body.append(f'<line x1="{bar_x + bar_w * asked:.1f}" y1="{y + 12}" x2="{bar_x + bar_w * asked:.1f}" y2="{y + 26}" stroke="var(--ink)" stroke-width="1.5"/>')
    body.append(f'<text x="{bar_x + bar_w * asked - 5:.1f}" y="{y + 38}" text-anchor="end" class="small muted">{asked * 100:g} % asked</text>')
    y += 56
    for i, line in enumerate(_verified_lines(record)):
        body.append(f'<text x="24" y="{y + i * 15}" class="small {"" if i == 0 else "muted"}">{esc(line)}</text>')
    height = y + (len(_verified_lines(record)) - 1) * 15 + 20
    return _frame(height, theme, f"{record['name']}: {a['layout']}, {a['prop_in']:g} in, {a['cells']}S, {_mass(a['auw_g'])}, confidence {score * 100:.1f} %", "".join(body))


def refusal_card_svg(row: Mapping[str, Any], theme: str = "auto") -> str:
    """The card of a profile the engine refuses (a `ProfileVerification` row): the constraint, what was asked, what is possible and,
    where the refusal is the catalogue's, what it lacks."""
    kicker, name = _kicker(row["origin"], row["name"])
    head, under = _header(kicker, "var(--danger)", name)
    body = [head]
    top, box_h = under, 112
    body.append(f'<rect x="20" y="{top}" width="{WIDTH - 40}" height="{box_h}" rx="10" fill="var(--dangersoft)"/>')
    cx, cy = 76.0, top + box_h / 2
    ghost = {"rotors": 4, "arm_length_mm": 100.0, "prop_diameter_mm": 110.0, "plate_mm": 56.0, "wheelbase_mm": 200.0, "motor_diameter_mm": 18.0}
    body.append(f'<g opacity=".5" style="--disc:var(--danger);--ink:var(--danger);--surface2:var(--dangersoft)">{top_view(ghost, cx, cy, 0.27, detail=False)}</g>')
    constraint = CONSTRAINT_WORDS.get(str(row.get("constraint")), str(row.get("constraint") or "").replace("_", " "))
    body.append(f'<text x="140" y="{top + 44}" class="label" style="fill:var(--danger)">Not built</text>')
    for i, line in enumerate(wrap(f"Refused on {constraint}", 26, 2)):
        body.append(f'<text x="140" y="{top + 66 + i * 20}" class="name" style="fill:var(--danger)">{esc(line)}</text>')
    y: float = top + box_h + 26
    reason = str(row.get("reason") or "").split(" (")[0].split(";")[0].strip()
    blocks = [("Asked", str(row.get("asked") or "")), ("Possible", str(row.get("possible") or ""))]
    if row.get("constraint") == "catalogue" and reason:
        blocks.append(("Missing", reason))
    for label, text in blocks:
        body.append(f'<text x="24" y="{y}" class="label">{label}</text>')
        lines = wrap(capital(text), 60, 4)
        for i, line in enumerate(lines):
            body.append(f'<text x="24" y="{y + 17 + i * 15.5:.1f}" class="body">{esc(line)}</text>')
        y += 17 + len(lines) * 15.5 + 12
    body.append(f'<line x1="20" y1="{y - 6:.0f}" x2="{WIDTH - 20}" y2="{y - 6:.0f}" stroke="var(--edge)"/>')
    body.append(f'<text x="24" y="{y + 14:.0f}" class="small">Verified by {esc(row["verified_by"])} on {esc(row["verified_on"])}</text>')
    return _frame(int(y + 32), theme, f"{row['name']}: refused on {constraint}", "".join(body))


def card_svg(entry: Mapping[str, Any], theme: str = "auto") -> str:
    """The card of a design record or of a refused profile's verification row, whichever `entry` is."""
    return design_card_svg(entry, theme) if "aircraft" in entry and isinstance(entry.get("aircraft"), Mapping) else refusal_card_svg(entry, theme)
