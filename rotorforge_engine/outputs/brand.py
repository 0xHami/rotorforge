"""The Rotorforge logo (OUT-030): one mark, drawn everywhere from the paths traced from its picture.

`assets/logo.json` holds the logo's thirteen parts as vector paths in the picture's own coordinates (`scripts/trace_logo.py` writes
it from `rotorforge_logo.png`): the drone's body, its two legs, its two motor pods and the blades of its two rotors in slate, and
behind it the four arcs of a ring, the spike over it and the brow under the spike in blue. Every logo the product shows is made
here from those parts, so the pages, the favicon and the README carry the same mark.

The animated mark is alive without being busy: the drone hovers, its rotors turn (each pair of blades swings about its hub, as a
rotor seen from the front does), a dimming runs round the ring's arcs and the spike and brow pulse with it. A reader who asks for
less motion gets the still mark. The file is self-contained SVG: no script, no font or image fetched.
"""
from __future__ import annotations

import html
import json
from functools import cache
from pathlib import Path
from typing import Any

SLATE_ON_DARK, BLUE_ON_DARK = "#e2e5ea", "#4aa8ff"  # the mark on a dark ground: the dark theme's text colour and the logo's blue lifted to stand on it
PAD = 22.0  # room round the mark, in the picture's pixels, so the hover never clips
ARC_ORDER = ("arc-top-right", "arc-bottom-right", "arc-bottom-left", "arc-top-left")  # clockwise from the top: the order the dimming runs in
SWEEP_S, HOVER_S, SPIN_S = 3.2, 3.4, 0.7  # one turn of the dimming round the ring, one rise or fall of the hover, one turn of a rotor


@cache
def logo_data() -> dict[str, Any]:
    """The traced logo: its parts, its two colours, its bounds and the ring's centre."""
    return json.loads((Path(__file__).parent / "assets" / "logo.json").read_text())


def view_box(square: bool = False) -> tuple[float, float, float, float]:
    """(x, y, width, height) of the mark with its padding: the mark's own proportions, or a square about its centre (a favicon)."""
    x0, y0, x1, y1 = logo_data()["bounds"]
    w, h = x1 - x0 + 2 * PAD, y1 - y0 + 2 * PAD
    if not square:
        return (round(x0 - PAD, 1), round(y0 - PAD, 1), round(w, 1), round(h, 1))
    side = max(w, h)
    return (round((x0 + x1 - side) / 2, 1), round((y0 + y1 - side) / 2, 1), round(side, 1), round(side, 1))


def logo_css(animated: bool = True, body: str | None = None, ring: str | None = None, scheme: str = "auto") -> str:
    """The mark's style: its two colours and, when animated, its motion. `body` and `ring` name CSS colours or variables of the page
    the mark is set in (`var(--rf-logo-body)`); without them the mark carries its own colours, for a light ground, a dark one, or
    following the reader's scheme (`scheme`: light, dark or auto)."""
    colours = logo_data()["colours"]
    if body or ring:
        fills = f".rfl-slate{{fill:{body or colours['slate']}}}.rfl-blue{{fill:{ring or colours['blue']}}}"
    elif scheme == "dark":
        fills = f".rfl-slate{{fill:{SLATE_ON_DARK}}}.rfl-blue{{fill:{BLUE_ON_DARK}}}"
    else:
        fills = f".rfl-slate{{fill:{colours['slate']}}}.rfl-blue{{fill:{colours['blue']}}}"
        if scheme == "auto":
            fills += f"@media (prefers-color-scheme: dark){{.rfl-slate{{fill:{SLATE_ON_DARK}}}.rfl-blue{{fill:{BLUE_ON_DARK}}}}}"
    if not animated:
        return fills
    step = SWEEP_S / len(ARC_ORDER)
    delays = "".join(f".rfl-{name}{{animation-delay:{i * step:.2f}s}}" for i, name in enumerate(ARC_ORDER))
    return (fills
            + f".rfl-drone{{animation:rfl-hover {HOVER_S}s ease-in-out infinite alternate}}"
            + "@keyframes rfl-hover{from{transform:translateY(6px)}to{transform:translateY(-8px)}}"
            + f".rfl-blades{{animation:rfl-spin {SPIN_S}s cubic-bezier(.37,0,.63,1) infinite}}"
            + "@keyframes rfl-spin{0%,100%{transform:scaleX(1)}50%{transform:scaleX(-1)}}"
            + f".rfl-arc{{animation:rfl-sweep {SWEEP_S}s ease-in-out infinite}}{delays}"
            + "@keyframes rfl-sweep{0%,55%,100%{opacity:1}22%{opacity:.3}}"
            + f".rfl-signal{{animation:rfl-signal {SWEEP_S}s ease-in-out infinite}}"
            + "@keyframes rfl-signal{0%,100%{opacity:1;transform:translateY(0)}50%{opacity:.5;transform:translateY(-5px)}}"
            + "@media (prefers-reduced-motion: reduce){.rfl-drone,.rfl-blades,.rfl-arc,.rfl-signal{animation:none}}")


def logo_parts() -> str:
    """The mark's parts as SVG: the ring behind, the drone in front, each part classed for its colour and its motion."""
    parts = logo_data()["parts"]

    def path(name: str, classes: str, style: str = "") -> str:
        p = parts[name]
        return f'<path class="rfl-{p["fill"]} {classes}"{style} fill-rule="evenodd" d="{p["d"]}"/>'

    ring = "".join(path(name, f"rfl-arc rfl-{name}") for name in ARC_ORDER) + path("spike", "rfl-signal") + path("brow", "rfl-signal")
    rotors = ""
    for side in ("left", "right"):
        hx, hy = parts[f"blades-{side}"]["hub"]
        rotors += path(f"pod-{side}", "rfl-pod") + path(f"blades-{side}", "rfl-blades", f' style="transform-origin:{hx}px {hy}px"')
    drone = path("body", "rfl-body") + path("leg-left", "rfl-leg") + path("leg-right", "rfl-leg") + rotors
    return f'<g class="rfl-ring">{ring}</g><g class="rfl-drone">{drone}</g>'


def logo_svg(animated: bool = True, scheme: str = "auto", square: bool = False, size: int | None = None, title: str = "Rotorforge") -> str:
    """The logo as a file: the animated mark by default, the still one for a favicon (`animated=False`, `square=True`). Its colours
    follow the reader's scheme, or are fixed for a light or a dark ground."""
    x, y, w, h = view_box(square)
    width = size or round(w)
    height = round(width * h / w)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x:g} {y:g} {w:g} {h:g}" width="{width}" height="{height}" role="img" aria-label="{html.escape(title)}">'
            f"<title>{html.escape(title)}</title><style>{logo_css(animated, scheme=scheme)}</style>{logo_parts()}</svg>")


def logo_inline(css_class: str = "", animated: bool = True, label: str | None = "Rotorforge", testid: str = "logo") -> str:
    """The logo set into a page: its colours are the page's own (`--rf-logo-body` and `--rf-logo-ring`, the theme's tokens, so the
    mark follows the theme the reader chose), its size is the page's (`css_class`). With `label` None it is decoration beside a name
    that is already written out. A style set into a page is the whole page's, so a still mark beside an animated one (a footer's
    under a header's) says so itself: it carries the class `rfl-still`, under which no part moves."""
    x, y, w, h = view_box()
    a11y = f'role="img" aria-label="{html.escape(label)}"' if label else 'aria-hidden="true"'
    css = logo_css(animated, body="var(--rf-logo-body)", ring="var(--rf-logo-ring)")
    if not animated:
        css += ".rfl-still .rfl-drone,.rfl-still .rfl-blades,.rfl-still .rfl-arc,.rfl-still .rfl-signal{animation:none}"
    classes = " ".join(c for c in (css_class, "" if animated else "rfl-still") if c)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x:g} {y:g} {w:g} {h:g}" class="{html.escape(classes)}" data-testid="{html.escape(testid)}" {a11y}>'
            f"<style>{css}</style>{logo_parts()}</svg>")


def logo_embedded(x: float, y: float, width: float, animated: bool = True) -> tuple[str, str, float]:
    """The mark for another drawing (the README's banner): (a nested `svg` placed at x, y with that width; the style the outer
    drawing must carry; the mark's height there). The outer drawing sets the two colours through `--rfl-slate` and `--rfl-blue`."""
    vx, vy, vw, vh = view_box()
    height = width * vh / vw
    css = logo_css(animated, body="var(--rfl-slate)", ring="var(--rfl-blue)")
    return f'<svg x="{x:g}" y="{y:g}" width="{width:g}" height="{height:.1f}" viewBox="{vx:g} {vy:g} {vw:g} {vh:g}">{logo_parts()}</svg>', css, height
