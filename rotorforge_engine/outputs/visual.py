"""3D visual of the finished build: every component as a labelled shape at its real dimensions and position.

`scene_from_build` produces a plain JSON scene (shape, size in mm, position in mm, label, role, component id) from the
same placement the drawings use (OUT-014, `placement.py`), with a `model` reference where the asset store holds a
manufacturer's glTF for the component (OUT-016, `models.py`); `html_page` wraps it in a self-contained three.js page
with callout labels that never overlap, a legend whose hover highlights the part (OUT-015), orbit and zoom. Axes: x aft,
y right, z up; millimetres.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..catalog.store import Catalogue
from ..policy import Policy
from ..schema import Build, RequirementSet
from .models import attach_models
from .placement import placement


def scene_from_build(build: Build, req: RequirementSet, cat: Catalogue, policy: Policy | None = None, models_dir: str | Path | None = None,
                     model_url_prefix: str = "/api/models/") -> dict:
    """The scene JSON. Positions come from `placement()` (policy fractions, geometry, part dimensions), so the 3D view, the
    SVG drawings and the CG proof agree; `models_dir` (default `catalog_data/models`) supplies manufacturer models by id."""
    pl = placement(build, req, cat, policy)
    p = build.performance
    objs: list[dict] = []
    for it in pl.items:
        o: dict = {"id": it.id, "shape": it.shape, "size": [round(v, 2) for v in it.size], "pos": [round(v, 2) for v in it.pos], "color": it.color,
                   "label": it.label, "role": it.role, "component_id": it.component_id}
        if it.rot_z:
            o["rot_z"] = round(it.rot_z, 6)
        if it.opacity is not None:
            o["opacity"] = it.opacity
        objs.append(o)
    scene = {"units": "mm", "axes": "x aft, y right, z up", "footprint_mm": pl.overall_diameter_mm, "wheelbase_mm": pl.wheelbase_mm, "rotors": pl.rotors,
             "objects": objs, "title": f"{build.layout} {p.prop_in:g} in, {p.cells}S, {p.auw_g / 1000:.2f} kg",
             "cg": {"takeoff_mm": round(pl.cg.x_takeoff_mm, 1), "end_mm": round(pl.cg.x_end_mm, 1), "envelope_mm": round(pl.cg.envelope_mm, 1), "inside": pl.cg.inside},
             "notes": pl.notes}
    return attach_models(scene, models_dir, model_url_prefix)


def _three_js() -> str:
    """three.js r160 (MIT) vendored so the page is self-contained and works offline."""
    return (Path(__file__).parent / "assets" / "three.min.js").read_text()


def html_page(scene: dict, inline_three: bool = True) -> str:
    """A self-contained page: three.js scene, DOM callout labels in two columns with leader lines (no two label boxes
    overlap), a legend whose hover highlights the part and its label, orbit by drag, zoom by wheel."""
    data = json.dumps(scene)
    three_tag = f"<script>{_three_js()}</script>" if inline_three else '<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/0.160.0/three.min.js"></script>'
    cg = scene.get("cg") or {}
    cg_text = f" · CG take-off {cg.get('takeoff_mm', 0):+.0f} mm, end {cg.get('end_mm', 0):+.0f} mm (envelope ±{cg.get('envelope_mm', 0):.0f} mm)" if cg else ""
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Rotorforge build visual</title>
<style>body{{margin:0;background:#0f1115;color:#dfe6ee;font-family:system-ui,sans-serif;overflow:hidden}}#info{{position:absolute;left:12px;bottom:12px;max-width:420px;background:rgba(15,17,21,.88);padding:10px 12px;border-radius:8px;font-size:13px;line-height:1.4;z-index:3}}
#info h1{{font-size:15px;margin:0 0 6px}}#legend{{margin:6px 0 0;padding:0;list-style:none;max-height:38vh;overflow:auto}}#legend li{{margin:2px 0;cursor:pointer;padding:1px 4px;border-radius:4px}}#legend li.hl,#legend li:hover{{background:#263241}}
#legend li span{{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:middle}}
#labels{{position:absolute;inset:0;pointer-events:none;z-index:2}}.rf-label{{position:absolute;height:22px;line-height:20px;padding:0 6px;border:1px solid #475569;border-radius:4px;background:rgba(15,17,21,.85);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;box-sizing:border-box}}
.rf-label.hl{{border-color:#f59e0b;background:#3b2f14}}.rf-label i{{display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:5px;vertical-align:middle}}#leaders{{position:absolute;inset:0;pointer-events:none;z-index:1}}</style></head>
<body><div id="info"><h1>{scene['title']}</h1><div>Footprint {scene['footprint_mm']:.0f} mm across propeller tips · wheelbase {scene['wheelbase_mm']:.0f} mm · {scene['rotors']} rotors{cg_text}. Drag to orbit, scroll to zoom; hover a legend line to highlight the part.</div><ul id="legend"></ul></div>
<svg id="leaders"></svg><div id="labels"></div>
{three_tag}
<script>
const scene_data = {data};
const scene = new THREE.Scene(); scene.background = new THREE.Color(0x0f1115);
const camera = new THREE.PerspectiveCamera(45, innerWidth/innerHeight, 1, 100000);
const span = scene_data.footprint_mm; camera.up.set(0,0,1);
const renderer = new THREE.WebGLRenderer({{antialias:true}}); renderer.setSize(innerWidth, innerHeight); document.body.appendChild(renderer.domElement);
scene.add(new THREE.AmbientLight(0xffffff, 0.7)); const dl = new THREE.DirectionalLight(0xffffff, 0.8); dl.position.set(span, -span, span*2); scene.add(dl);
const grid = new THREE.GridHelper(span*2, 20, 0x334455, 0x223344); grid.rotation.x = Math.PI/2; scene.add(grid);
const legend = document.getElementById('legend'), labelsEl = document.getElementById('labels'), leaders = document.getElementById('leaders');
const anchors = []; const meshes = {{}};
for (const o of scene_data.objects) {{
  let geo; const [a,b,c] = o.size;
  if (o.shape === 'box') geo = new THREE.BoxGeometry(a,b,c);
  else if (o.shape === 'cylinder') {{ geo = new THREE.CylinderGeometry(a/2, b/2, c, 32); geo.rotateX(Math.PI/2); }}
  else {{ geo = new THREE.CylinderGeometry(a/2, a/2, c, 48); geo.rotateX(Math.PI/2); }}
  const mat = new THREE.MeshStandardMaterial({{color: o.color, transparent: !!o.opacity, opacity: o.opacity || 1}});
  const m = new THREE.Mesh(geo, mat); m.position.set(...o.pos); if (o.rot_z) m.rotation.z = o.rot_z; scene.add(m); meshes[o.id] = m;
  if (o.label) {{
    const text = o.label + (o.model ? ' (3D model in the web viewer)' : '');
    const div = document.createElement('div'); div.className = 'rf-label'; div.dataset.id = o.id; div.innerHTML = '<i style="background:' + o.color + '"></i>' + text; div.title = text; labelsEl.appendChild(div);
    const li = document.createElement('li'); li.className = 'rf-legend-item'; li.dataset.id = o.id; li.innerHTML = '<span style="background:' + o.color + '"></span>' + text; legend.appendChild(li);
    li.addEventListener('mouseenter', () => highlight(o.id, true)); li.addEventListener('mouseleave', () => highlight(o.id, false));
    anchors.push({{o, div, li, v: new THREE.Vector3(...o.pos)}});
  }}
}}
function highlight(id, on) {{ const m = meshes[id]; if (m) m.material.emissive.setHex(on ? 0x665522 : 0x000000); for (const a of anchors) if (a.o.id === id) {{ a.div.classList.toggle('hl', on); a.li.classList.toggle('hl', on); }} }}
const PAD = 6, LH = 22, PITCH = 26;
function layoutLabels() {{
  const w = innerWidth, h = innerHeight, colW = Math.max(120, Math.floor(w*0.3)); const fit = Math.max(1, Math.floor((h - 2*PAD - LH)/PITCH) + 1);
  const items = anchors.map(a => {{ const p = a.v.clone().project(camera); return {{a, ax: (p.x+1)/2*w, ay: (1-p.y)/2*h}}; }});
  const left = items.filter(i => i.ax < w/2).sort((x,y) => x.ay-y.ay), right = items.filter(i => i.ax >= w/2).sort((x,y) => x.ay-y.ay);
  while (left.length > fit && right.length < fit) right.push(left.pop()); while (right.length > fit && left.length < fit) left.push(right.pop());
  left.sort((x,y)=>x.ay-y.ay); right.sort((x,y)=>x.ay-y.ay);
  let svg = '';
  const place = (col, side) => {{
    const vis = col.slice(0, fit); for (const hid of col.slice(fit)) hid.a.div.style.display = 'none';
    const ys = vis.map(i => i.ay - LH/2);
    for (let i = 0; i < ys.length; i++) ys[i] = Math.max(i === 0 ? PAD : ys[i-1] + PITCH, ys[i]);
    const maxY = h - PAD - LH; for (let i = ys.length-1; i >= 0; i--) ys[i] = Math.min(i === ys.length-1 ? maxY : ys[i+1] - PITCH, ys[i]);
    vis.forEach((it, i) => {{ const x = side === 'left' ? PAD : w - PAD - colW; const d = it.a.div; d.style.display = ''; d.style.left = x + 'px'; d.style.top = ys[i] + 'px'; d.style.width = colW + 'px';
      const ex = side === 'left' ? x + colW : x, ey = ys[i] + LH/2;
      svg += '<line x1="' + it.ax.toFixed(1) + '" y1="' + it.ay.toFixed(1) + '" x2="' + ex + '" y2="' + ey.toFixed(1) + '" stroke="#8aa0b4" stroke-width="1"/><circle cx="' + it.ax.toFixed(1) + '" cy="' + it.ay.toFixed(1) + '" r="2.5" fill="' + it.a.o.color + '"/>'; }});
  }};
  place(left, 'left'); place(right, 'right');
  leaders.setAttribute('width', w); leaders.setAttribute('height', h); leaders.innerHTML = svg;
}}
let dragging=false, px=0, py=0, theta=-0.9, phi=0.95, r=span*1.7;
function place() {{ camera.position.set(r*Math.cos(phi)*Math.cos(theta), r*Math.cos(phi)*Math.sin(theta), r*Math.sin(phi)); camera.lookAt(0,0,0); }}
addEventListener('mousedown', e=>{{dragging=true;px=e.clientX;py=e.clientY}}); addEventListener('mouseup', ()=>dragging=false);
addEventListener('mousemove', e=>{{ if(!dragging) return; theta -= (e.clientX-px)*0.005; phi = Math.min(1.5, Math.max(0.05, phi + (e.clientY-py)*0.005)); px=e.clientX; py=e.clientY; }});
addEventListener('wheel', e=>{{ r = Math.min(span*6, Math.max(span*0.4, r * (1 + Math.sign(e.deltaY)*0.08))); }});
addEventListener('resize', ()=>{{ camera.aspect=innerWidth/innerHeight; camera.updateProjectionMatrix(); renderer.setSize(innerWidth, innerHeight); }});
(function loop(){{ place(); camera.updateMatrixWorld(); renderer.render(scene, camera); layoutLabels(); requestAnimationFrame(loop); }})();
document.body.dataset.labels = String(anchors.length);
</script></body></html>"""
