"""OUT-030: the logo. One mark, traced from its picture (`rotorforge_logo.png`) into thirteen vector parts and drawn from them
wherever it is shown: as a file, set into a page in the page's own colours, inside another drawing. The paths follow the picture's
own contours, the animated mark moves by CSS alone and stands still for a reader who asks for less motion, and nothing is fetched."""
from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from rotorforge_engine.outputs import brand, guide_html

ROOT = Path(__file__).resolve().parents[1]
SVG = "{http://www.w3.org/2000/svg}"
PARTS = {"body": "slate", "leg-left": "slate", "leg-right": "slate", "pod-left": "slate", "blades-left": "slate", "pod-right": "slate", "blades-right": "slate",
         "spike": "blue", "brow": "blue", "arc-top-right": "blue", "arc-bottom-right": "blue", "arc-bottom-left": "blue", "arc-top-left": "blue"}
PATH = re.compile(r"(?:M-?\d+(?:\.\d)? -?\d+(?:\.\d)?(?:[CL](?:-?\d+(?:\.\d)? ?)+)+Z)+")


def _root(text: str) -> ET.Element:
    root = ET.fromstring(text)
    assert root.tag == f"{SVG}svg"
    return root


def test_the_logo_is_thirteen_parts_in_two_colours_each_a_closed_path():
    data = brand.logo_data()
    assert {name: part["fill"] for name, part in data["parts"].items()} == PARTS
    assert data["colours"] == {"slate": "#364761", "blue": "#0871da"} and data["source"] == "rotorforge_logo.png" and data["size"] == [740, 740]
    x0, y0, x1, y1 = data["bounds"]
    for name, part in data["parts"].items():
        assert PATH.fullmatch(part["d"]), name
        xs = [float(v) for v in re.findall(r"-?\d+(?:\.\d)?", part["d"])][0::2]
        assert x0 - 3 <= min(xs) and max(xs) <= x1 + 3, name  # every part inside the mark's bounds
    assert data["parts"]["body"]["d"].count("M") == 2  # the body and the lens cut out of it
    for side, x_range in (("left", (100, 200)), ("right", (540, 640))):  # each rotor's hub, where its blades turn: on its own side, at the neck above its pod
        hx, hy = data["parts"][f"blades-{side}"]["hub"]
        assert x_range[0] < hx < x_range[1] and y0 < hy < y1
    assert 360 < data["ring_centre"][0] < 380  # the ring is centred on the drone's axis


def test_the_traced_paths_follow_the_picture():
    """The committed paths against the picture's own contours: they overlap almost wholly and no point of an outline lies farther
    than six tenths of a pixel (of 740) from the other. A picture changed without tracing it again fails here."""
    pytest.importorskip("contourpy")
    pytest.importorskip("PIL")
    sys.path.insert(0, str(ROOT / "scripts"))
    import trace_logo

    cover = trace_logo.overlap(brand.logo_data(), ROOT / "rotorforge_logo.png")
    for colour in ("slate", "blue"):
        share, farthest = cover[colour]
        assert share >= 0.985 and farthest <= 0.6, (colour, share, farthest)


def test_the_logo_file_is_self_contained_and_follows_the_readers_scheme():
    text = brand.logo_svg()
    root = _root(text)
    assert root.get("role") == "img" and root.get("aria-label") == "Rotorforge" and root.find(f"{SVG}title").text == "Rotorforge"
    assert len(list(root.iter(f"{SVG}path"))) == 13
    assert not list(root.iter(f"{SVG}script")) and not list(root.iter(f"{SVG}image")) and re.findall(r"https?://[^\s\"'<)]+", text) == ["http://www.w3.org/2000/svg"]
    assert ".rfl-slate{fill:#364761}" in text and ".rfl-blue{fill:#0871da}" in text  # the logo's own colours on a light ground
    assert f"@media (prefers-color-scheme: dark){{.rfl-slate{{fill:{brand.SLATE_ON_DARK}}}.rfl-blue{{fill:{brand.BLUE_ON_DARK}}}}}" in text
    x, y, w, h = (float(v) for v in root.get("viewBox").split())
    x0, y0, x1, y1 = brand.logo_data()["bounds"]
    assert x < x0 and y < y0 and x + w > x1 and y + h > y1 and w > h  # the whole mark, in its own proportions
    dark, light = brand.logo_svg(scheme="dark"), brand.logo_svg(scheme="light")
    assert f".rfl-slate{{fill:{brand.SLATE_ON_DARK}}}" in dark and "prefers-color-scheme" not in dark and "prefers-color-scheme" not in light


def test_the_animated_mark_moves_by_css_alone_and_stands_still_on_request():
    text = brand.logo_svg()
    root = _root(text)
    for keyframes in ("rfl-hover", "rfl-spin", "rfl-sweep", "rfl-signal"):
        assert f"@keyframes {keyframes}" in text, keyframes
    assert "@media (prefers-reduced-motion: reduce){.rfl-drone,.rfl-blades,.rfl-arc,.rfl-signal{animation:none}}" in text
    drone = next(g for g in root.iter(f"{SVG}g") if g.get("class") == "rfl-drone")  # the drone hovers as one: body, legs, pods and blades
    assert len(list(drone.iter(f"{SVG}path"))) == 7
    blades = [p for p in root.iter(f"{SVG}path") if "rfl-blades" in p.get("class", "")]
    hubs = [brand.logo_data()["parts"][f"blades-{side}"]["hub"] for side in ("left", "right")]
    assert [p.get("style") for p in blades] == [f"transform-origin:{hx}px {hy}px" for hx, hy in hubs]  # each rotor turns about its own hub
    arcs = [p.get("class") for p in root.iter(f"{SVG}path") if "rfl-arc" in p.get("class", "")]
    assert arcs == [f"rfl-blue rfl-arc rfl-{name}" for name in brand.ARC_ORDER]
    delays = [float(m) for m in re.findall(r"\.rfl-arc-[a-z-]+\{animation-delay:([\d.]+)s\}", text)]
    assert delays == sorted(delays) and len(set(delays)) == 4 and delays[-1] < brand.SWEEP_S  # the dimming runs round the ring, one arc after another
    still = brand.logo_svg(animated=False)
    assert "animation" not in still and "@keyframes" not in still and len(list(_root(still).iter(f"{SVG}path"))) == 13


def test_the_favicon_is_the_still_mark_in_a_square():
    text = brand.logo_svg(animated=False, square=True)
    root = _root(text)
    x, y, w, h = (float(v) for v in root.get("viewBox").split())
    x0, y0, x1, y1 = brand.logo_data()["bounds"]
    assert w == h and x < x0 and x + w > x1 and y < y0 and y + h > y1 and root.get("width") == root.get("height")
    assert (y0 - y) == pytest.approx((y + h) - y1, abs=0.2)  # centred in its square
    assert "animation" not in text and "prefers-color-scheme: dark" in text


def test_the_mark_set_into_a_page_takes_the_pages_colours():
    text = brand.logo_inline("h-8 w-auto", label=None)
    root = _root(text)
    assert root.get("class") == "h-8 w-auto" and root.get("aria-hidden") == "true" and root.get("role") is None and root.get("data-testid") == "logo"
    assert ".rfl-slate{fill:var(--rf-logo-body)}" in text and ".rfl-blue{fill:var(--rf-logo-ring)}" in text and "#364761" not in text
    named = _root(brand.logo_inline("h-16", testid="logo-hero"))
    assert named.get("role") == "img" and named.get("aria-label") == "Rotorforge" and named.get("data-testid") == "logo-hero"
    # a style set into a page is the whole page's: a still mark beside an animated one stands still under a class of its own
    still = brand.logo_inline("h-9", animated=False, label=None, testid="logo-footer")
    assert _root(still).get("class") == "h-9 rfl-still" and "@keyframes" not in still
    assert ".rfl-still .rfl-drone,.rfl-still .rfl-blades,.rfl-still .rfl-arc,.rfl-still .rfl-signal{animation:none}" in still
    assert "rfl-still" not in text
    # the theme's two logo colours are the logo's own on the light theme and the brand module's on the dark one
    css = (ROOT / "rotorforge_web" / "src" / "styles.css").read_text()
    light, dark = css.split(':root[data-theme="dark"]', 1)
    colours = brand.logo_data()["colours"]
    assert f"--rf-logo-body: {colours['slate']};" in light and f"--rf-logo-ring: {colours['blue']};" in light
    assert f"--rf-logo-body: {brand.SLATE_ON_DARK};" in dark and f"--rf-logo-ring: {brand.BLUE_ON_DARK};" in dark


def test_the_mark_inside_another_drawing_is_placed_and_coloured_by_it():
    svg, css, height = brand.logo_embedded(56, 34, 132)
    root = ET.fromstring(svg.replace("<svg ", f'<svg xmlns="{SVG[1:-1]}" ', 1))
    vx, vy, vw, vh = brand.view_box()
    assert (root.get("x"), root.get("y"), root.get("width")) == ("56", "34", "132") and height == pytest.approx(132 * vh / vw)
    assert root.get("viewBox") == f"{vx:g} {vy:g} {vw:g} {vh:g}" and len(list(root.iter(f"{SVG}path"))) == 13
    assert ".rfl-slate{fill:var(--rfl-slate)}" in css and ".rfl-blue{fill:var(--rfl-blue)}" in css and "@keyframes rfl-spin" in css


def test_the_guide_is_headed_by_the_still_logo_and_its_pdf_text_leaves_it_out():
    page = guide_html("# A guide\n\nA paragraph.")
    assert '<header class="brand"><svg ' in page and "<span>Rotorforge</span></header><h1>A guide</h1>" in page
    masthead = page[page.index('<header class="brand">'):page.index("</header>")]
    assert "animation" not in masthead and ".rfl-slate{fill:#364761}" in masthead and "prefers-color-scheme" not in masthead  # still, in its own colours on the white sheet
    assert '<link rel="icon" type="image/svg+xml" href="/favicon.svg">' in page
    from rotorforge_api.pdf import _body

    text = _body(page)
    assert "<svg" not in text and "brand" not in text and text.lstrip().startswith("<h1>A guide</h1>")  # the PDF's renderer draws no SVG
