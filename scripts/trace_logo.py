"""The Rotorforge logo from its picture to vector paths (OUT-030): `rotorforge_logo.png` -> `rotorforge_engine/outputs/assets/logo.json`.

    python scripts/trace_logo.py [--png FILE] [--out FILE] [--check]

The picture is two flat colours on a transparent ground: a slate drone seen from the front and a blue ring behind it. Each colour's
coverage (the pixel's alpha times its share of that colour) is contoured at one half with sub-pixel interpolation, the loops are
made into shapes by the even-odd rule, specks under `MIN_AREA` are dropped, and each rotor is cut from its motor pod at the neck so
the blades can turn on their own. Every outline is then thinned (`TOLERANCE` px) and written as cubic curves through points of the
contour (a centripetal Catmull-Rom spline), with a corner kept sharp where the outline turns by more than `CORNER_DEG` within
`CORNER_SPAN` px, and a further point taken wherever a curve strays more than `FIT` px from the contour. `--check` lays the paths on the picture's contours again and prints how they overlap and how far they stray.

A drawing tool, run by hand when the logo's picture changes (it needs contourpy and Pillow); what it writes is committed, and
`rotorforge_engine/outputs/brand.py` draws every logo from it.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SLATE, BLUE = (54.0, 71.0, 97.0), (8.0, 113.0, 218.0)  # the picture's two colours, read from its commonest pixels
MIN_AREA = 60.0  # px^2: smaller shapes are anti-aliasing specks
TOLERANCE = 0.6  # px: how far a thinned outline may leave the contour
FIT = 0.45  # px: how far a curve may stray from the contour before it is given another point
CORNER_DEG, CORNER_SPAN = 48.0, 3.5  # an outline that turns by more than this many degrees within this many px each side has a corner there


def coverage(png: Path) -> tuple[np.ndarray, np.ndarray]:
    """(slate, blue) coverage of each pixel, 0 to 1: its alpha times how far its colour lies toward that colour."""
    from PIL import Image

    im = np.asarray(Image.open(png).convert("RGBA")).astype(float)
    alpha, rgb = im[..., 3] / 255.0, im[..., :3]
    axis = np.array(BLUE) - np.array(SLATE)
    t = np.clip(((rgb - np.array(SLATE)) @ axis) / float(axis @ axis), 0.0, 1.0)
    return alpha * (1.0 - t), alpha * t


def shapes(field: np.ndarray) -> list:
    """The connected shapes of a coverage field at one half, as shapely polygons with their holes, largest first."""
    import contourpy
    from shapely.geometry import Polygon

    padded = np.pad(field, 1)  # the picture's edge closes every loop
    loops = contourpy.contour_generator(z=padded, name="serial").lines(0.5)
    whole = None
    for loop in sorted(loops, key=lambda p: -abs(Polygon(p).area) if len(p) >= 4 else 0):
        if len(loop) < 4:
            continue
        poly = Polygon(loop - 0.5)  # a pixel's centre is at its index plus one half; the padding moved everything by one
        if not poly.is_valid:
            poly = poly.buffer(0)
        whole = poly if whole is None else whole.symmetric_difference(poly)  # the even-odd rule: a loop inside a shape is a hole
    parts = list(getattr(whole, "geoms", [whole])) if whole is not None else []
    return sorted((p for p in parts if p.area >= MIN_AREA), key=lambda p: -p.area)


def neck_y(shape) -> float:
    """Where a rotor meets its motor pod: the narrowest row of the shape between its blades and its pod."""
    from shapely.geometry import LineString

    x0, y0, x1, y1 = shape.bounds
    rows = np.arange(y0 + 6, y1 - 6, 0.5)
    widths = np.array([shape.intersection(LineString([(x0 - 1, y), (x1 + 1, y)])).length for y in rows])
    wide = widths > 0.6 * widths.max()  # the blades' rows; the neck is the narrowest row under the last of them in the upper half
    upper = rows < (y0 + y1) / 2
    start = int(np.nonzero(wide & upper)[0].max()) + 1
    below = slice(start, int(np.nonzero(rows < y0 + 0.75 * (y1 - y0))[0].max()))
    return float(rows[below][int(np.argmin(widths[below]))])


def _corner(ring: np.ndarray, along: np.ndarray, at: float) -> bool:
    """Whether the dense ring turns sharply at arc length `at`: the directions `CORNER_SPAN` before and after differ by more than `CORNER_DEG`."""
    total = along[-1]

    def point(s: float) -> np.ndarray:
        s %= total
        i = int(np.searchsorted(along, s, side="right")) - 1
        f = (s - along[i]) / max(along[i + 1] - along[i], 1e-9)
        return ring[i] + f * (ring[i + 1] - ring[i])

    a, b, c = point(at - CORNER_SPAN), point(at), point(at + CORNER_SPAN)
    u, v = b - a, c - b
    cos = float(u @ v) / (float(np.linalg.norm(u)) * float(np.linalg.norm(v)) + 1e-12)
    return math.degrees(math.acos(max(-1.0, min(1.0, cos)))) > CORNER_DEG


def ring_path(coords) -> str:
    """One closed outline as an SVG path: points of the contour joined by cubic curves, straight into and out of a corner. It starts
    from the thinned outline and takes a further point of the contour wherever a curve strays more than `FIT` px from it."""
    from shapely.geometry import LinearRing, LineString, Point

    dense = np.asarray(coords, dtype=float)
    if np.allclose(dense[0], dense[-1]):
        dense = dense[:-1]
    m = len(dense)
    closed = np.vstack([dense, dense[:1]])
    along = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(closed, axis=0), axis=1))])
    thin = np.asarray(LinearRing(closed).simplify(TOLERANCE, preserve_topology=True).coords)[:-1]
    if len(thin) < 3:
        return ""
    taken = sorted({int(np.argmin(np.linalg.norm(dense - q, axis=1))) for q in thin})
    corner = {k: _corner(closed, along, float(along[k])) for k in range(m)} if m <= 4000 else {}

    def is_corner(k: int) -> bool:
        if k not in corner:
            corner[k] = _corner(closed, along, float(along[k]))
        return corner[k]

    def curves(points: list[int]) -> list[tuple[int, int, np.ndarray | None, np.ndarray | None]]:
        """(from, to, control 1, control 2) for each span of the ring; the controls are None for a straight line between two corners."""
        n = len(points)
        out = []
        for i in range(n):
            a, b = points[i], points[(i + 1) % n]
            p1, p2 = dense[a], dense[b]
            if is_corner(a) and is_corner(b):
                out.append((a, b, None, None))
                continue
            # a corner has no neighbour beyond it: the curve leaves it along the chord (centripetal Catmull-Rom otherwise)
            p0 = p1 - (p2 - p1) if is_corner(a) else dense[points[(i - 1) % n]]
            p3 = p2 + (p2 - p1) if is_corner(b) else dense[points[(i + 2) % n]]
            d1, d2, d3 = (max(float(np.linalg.norm(v - u)), 1e-6) ** 0.5 for u, v in ((p0, p1), (p1, p2), (p2, p3)))
            b1 = (d1 * d1 * p2 - d2 * d2 * p0 + (2 * d1 * d1 + 3 * d1 * d2 + d2 * d2) * p1) / (3 * d1 * (d1 + d2))
            b2 = (d3 * d3 * p1 - d2 * d2 * p3 + (2 * d3 * d3 + 3 * d3 * d2 + d2 * d2) * p2) / (3 * d3 * (d3 + d2))
            out.append((a, b, b1, b2))
        return out

    ts = np.linspace(0.0, 1.0, 17)[:, None]
    spans = curves(taken)
    for _ in range(12):  # take a further point of the contour in the middle of every span that strays from it
        more = []
        for a, b, b1, b2 in spans:
            between = list(range(a + 1, b)) if b > a else [*range(a + 1, m), *range(0, b)]
            if not between:
                continue
            p1, p2 = dense[a], dense[b]
            line = LineString([p1, p2]) if b1 is None else LineString((1 - ts) ** 3 * p1 + 3 * (1 - ts) ** 2 * ts * b1 + 3 * (1 - ts) * ts * ts * b2 + ts**3 * p2)
            if max(line.distance(Point(dense[k])) for k in between) > FIT:
                more.append(between[len(between) // 2])
        if not more:
            break
        taken = sorted(set(taken) | set(more))
        spans = curves(taken)

    def xy(q: np.ndarray) -> str:
        return f"{q[0]:.1f} {q[1]:.1f}"

    out = [f"M{xy(dense[spans[0][0]])}"]
    for _a, b, b1, b2 in spans:
        out.append(f"L{xy(dense[b])}" if b1 is None else f"C{xy(b1)} {xy(b2)} {xy(dense[b])}")
    return "".join(out) + "Z"


def shape_path(shape) -> str:
    """A shape with its holes as one path (filled by the even-odd rule)."""
    return "".join(ring_path(r.coords) for r in [shape.exterior, *shape.interiors])


def trace(png: Path) -> dict:
    """The logo's parts: each a path in the picture's own pixel coordinates, with the hub each rotor turns about."""
    from PIL import Image
    from shapely.geometry import box

    slate, blue = coverage(png)
    size = Image.open(png).size
    dark, ring = shapes(slate), shapes(blue)
    body = dark[0]
    cx = body.centroid.x
    rotors = sorted((s for s in dark[1:] if s.bounds[1] < body.centroid.y and s.area > 1500), key=lambda s: s.bounds[0])
    legs = sorted((s for s in dark[1:] if s.bounds[1] > body.centroid.y), key=lambda s: s.bounds[0])
    if len(rotors) != 2 or len(legs) != 2 or len(ring) != 6:
        raise SystemExit(f"the picture is not the logo this tool knows: {len(rotors)} rotors, {len(legs)} legs, {len(ring)} blue shapes")
    parts: dict[str, dict] = {"body": {"d": shape_path(body), "fill": "slate"}}
    for name, leg in zip(("leg-left", "leg-right"), legs, strict=True):
        parts[name] = {"d": shape_path(leg), "fill": "slate"}
    for side, rotor in zip(("left", "right"), rotors, strict=True):
        y = neck_y(rotor)
        x0, y0, x1, y1 = rotor.bounds
        blades, pod = rotor.intersection(box(x0 - 2, y0 - 2, x1 + 2, y)), rotor.intersection(box(x0 - 2, y, x1 + 2, y1 + 2))
        hub_x = pod.centroid.x
        parts[f"pod-{side}"] = {"d": shape_path(pod), "fill": "slate"}
        parts[f"blades-{side}"] = {"d": shape_path(blades), "fill": "slate", "hub": [round(hub_x, 1), round(float(y), 1)]}
    # the blue shapes by where they sit: the spike on the axis above everything, the brow just over the body, four arcs of the ring
    spike = min(ring, key=lambda s: s.bounds[1])
    rest = [s for s in ring if s is not spike]
    brow = min(rest, key=lambda s: abs(s.centroid.x - cx) + s.area / 1e4)
    arcs = [s for s in rest if s is not brow]
    centre = [round(cx, 1), round(float(np.mean([a.centroid.y for a in arcs])), 1)]
    clock = sorted(arcs, key=lambda s: math.atan2(s.centroid.x - centre[0], -(s.centroid.y - centre[1])) % (2 * math.pi))  # clockwise from the top
    parts["spike"] = {"d": shape_path(spike), "fill": "blue"}
    parts["brow"] = {"d": shape_path(brow), "fill": "blue"}
    for name, arc in zip(("arc-top-right", "arc-bottom-right", "arc-bottom-left", "arc-top-left"), clock, strict=True):
        parts[name] = {"d": shape_path(arc), "fill": "blue"}
    every = [body, *legs, *rotors, *ring]
    bounds = [min(s.bounds[0] for s in every), min(s.bounds[1] for s in every), max(s.bounds[2] for s in every), max(s.bounds[3] for s in every)]
    return {"source": png.name, "size": list(size), "colours": {"slate": "#" + "".join(f"{int(c):02x}" for c in SLATE), "blue": "#" + "".join(f"{int(c):02x}" for c in BLUE)},
            "bounds": [round(b, 1) for b in bounds], "ring_centre": centre, "parts": parts}


# ----------------------------------------------------------------------------- the check: the paths drawn again against the picture
def _flatten(d: str, steps: int = 12) -> list[list[tuple[float, float]]]:
    """The rings of a path as point lists, each cubic curve cut into `steps` chords."""
    import re

    rings: list[list[tuple[float, float]]] = []
    for sub in d.split("Z"):
        tokens = re.findall(r"[MLC]|-?\d+(?:\.\d+)?", sub)
        pts: list[tuple[float, float]] = []
        i = 0
        while i < len(tokens):
            cmd = tokens[i]
            if cmd in "ML":
                pts.append((float(tokens[i + 1]), float(tokens[i + 2])))
                i += 3
            else:
                p0 = np.array(pts[-1])
                b1, b2, p3 = (np.array([float(tokens[i + k]), float(tokens[i + k + 1])]) for k in (1, 3, 5))
                for t in np.linspace(0, 1, steps + 1)[1:]:
                    q = (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * b1 + 3 * (1 - t) * t * t * b2 + t**3 * p3
                    pts.append((float(q[0]), float(q[1])))
                i += 7
        if len(pts) >= 3:
            rings.append(pts)
    return rings


def overlap(data: dict, png: Path) -> dict[str, tuple[float, float]]:
    """How the traced paths lie on the picture's own contours, by colour: (the overlap of the two as a share of their union, 1 being
    the same shape; the farthest any point of one outline lies from the other, px)."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    slate, blue = coverage(png)
    out = {}
    for colour, field in (("slate", slate), ("blue", blue)):
        drawn = []
        for part in data["parts"].values():
            if part["fill"] == colour:
                rings = _flatten(part["d"])
                drawn.append(Polygon(rings[0], rings[1:]).buffer(0))
        mine, theirs = unary_union(drawn), unary_union(shapes(field))
        out[colour] = (float(mine.intersection(theirs).area / mine.union(theirs).area), float(mine.boundary.hausdorff_distance(theirs.boundary)))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--png", default=str(ROOT / "rotorforge_logo.png"))
    ap.add_argument("--out", default=str(ROOT / "rotorforge_engine" / "outputs" / "assets" / "logo.json"))
    ap.add_argument("--check", action="store_true", help="print how the paths overlap the picture and write nothing")
    a = ap.parse_args(argv)
    data = trace(Path(a.png))
    cover = overlap(data, Path(a.png))
    size = sum(len(p["d"]) for p in data["parts"].values())
    sys.stdout.write(f"{len(data['parts'])} parts, {size:,} characters of path; against the picture's contours: slate overlap {cover['slate'][0]:.4f}, "
                     f"farthest {cover['slate'][1]:.2f} px; blue overlap {cover['blue'][0]:.4f}, farthest {cover['blue'][1]:.2f} px\n")
    if not a.check:
        Path(a.out).write_text(json.dumps(data, indent=1) + "\n")
        sys.stdout.write(f"written to {a.out}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
