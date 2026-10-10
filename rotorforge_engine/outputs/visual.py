"""3D visual of the finished build: every component as a labelled shape at its real dimensions.

`scene_from_build` produces a plain JSON scene (shape, size in mm, position in mm,
label) that any renderer can use; `html_page` wraps it in a self-contained three.js
page with labels and an overall dimension readout. Simplified shapes by default; a
manufacturer's own 3D model can replace a shape later by component id.
"""
from __future__ import annotations

import json
import math

from ..catalog.store import Catalogue
from ..schema import Build, RequirementSet


def scene_from_build(build: Build, req: RequirementSet, cat: Catalogue) -> dict:
    p = build.performance
    n = p.rotors
    wb = p.wheelbase_mm
    d_prop = p.prop_in * 25.4
    objs: list[dict] = []
    roles = {pt.role: pt for pt in build.parts}

    def comp(role):
        pt = roles.get(role)
        if pt is None or pt.component_id.startswith("SPEC-"):
            return None
        return cat.components.get(pt.component_id)

    # centre plate
    plate = max(60.0, wb * 0.28)
    objs.append({"id": "frame_plate", "shape": "box", "size": [plate, plate, 6], "pos": [0, 0, 0], "color": "#2b2f36",
                 "label": f"Frame: {roles['frame'].name} ({wb:.0f} mm wheelbase)"})
    arm_len = wb / 2.0
    motor = comp("motor") or (comp("powertrain").motor if comp("powertrain") else None)
    stator_d = (motor.stator_dia_mm if motor and motor.stator_dia_mm else max(12.0, d_prop * 0.09))
    stator_h = (motor.stator_len_mm if motor and motor.stator_len_mm else stator_d * 0.4) + 10
    arm_w = max(8.0, wb * 0.035)
    for i in range(n):
        ang = math.pi / n + i * 2 * math.pi / n  # X configuration
        x, y = arm_len * math.cos(ang), arm_len * math.sin(ang)
        objs.append({"id": f"arm_{i+1}", "shape": "box", "size": [arm_len, arm_w, arm_w * 0.6], "pos": [x / 2, y / 2, 0],
                     "rot_z": ang, "color": "#3a4047", "label": f"Arm {i+1}: {arm_len:.0f} mm centre to motor" if i == 0 else None})
        objs.append({"id": f"motor_{i+1}", "shape": "cylinder", "size": [stator_d + 6, stator_d + 6, stator_h], "pos": [x, y, stator_h / 2 + 3],
                     "color": "#1f6f8b", "label": (f"Motor {i+1}: {roles.get('motor', roles.get('powertrain')).name}" if i == 0 else None)})
        objs.append({"id": f"prop_{i+1}", "shape": "disc", "size": [d_prop, d_prop, 2], "pos": [x, y, stator_h + 6],
                     "color": "#5eead4", "opacity": 0.25, "label": (f"Propeller {p.prop_in:g} in ({d_prop:.0f} mm), tip gap {p.tip_clearance_mm:.0f} mm" if i == 0 else None)})
    bat = comp("battery")
    if bat and bat.dims:
        bl, bw, bh = bat.dims.l_mm, bat.dims.w_mm, bat.dims.h_mm
    else:
        bm = (bat.mass_g if bat else 300.0) or 300.0
        vol = bm / 1000.0 / 1.9 * 1e6  # ~1.9 g/cm3 pack density -> mm3
        bh = (vol / 6.0) ** (1 / 3)
        bl, bw = bh * 3.0, bh * 2.0
    objs.append({"id": "battery", "shape": "box", "size": [bl, bw, bh], "pos": [0, 0, bh / 2 + 6], "color": "#e8913c",
                 "label": f"Battery: {roles['battery'].name} ({bl:.0f}x{bw:.0f}x{bh:.0f} mm)"})
    z_top = bh + 8
    if p.cargo_g > 0:
        if req.cargo_dims:
            cl, cw, ch = req.cargo_dims.l_mm, req.cargo_dims.w_mm, req.cargo_dims.h_mm
        else:
            side = (p.cargo_g / 1000.0 / 500.0) ** (1 / 3) * 1000.0
            cl = cw = ch = side
        objs.append({"id": "cargo", "shape": "box", "size": [cl, cw, ch], "pos": [0, 0, -ch / 2 - 30], "color": "#8a5620",
                     "label": f"Cargo {p.cargo_g / 1000:.1f} kg ({cl:.0f}x{cw:.0f}x{ch:.0f} mm), servo release above it"})
        objs.append({"id": "legs", "shape": "box", "size": [plate * 1.2, 10, ch + 40], "pos": [0, 0, -(ch + 40) / 2], "color": "#444", "opacity": 0.5, "label": f"Landing gear height ≥ {ch + 40:.0f} mm"})
    kit = comp("fibre_kit")
    if kit:
        sd = max(60.0, (kit.spool_mass_g / 1.2) ** (1 / 3) * 2.2)
        objs.append({"id": "spool", "shape": "cylinder", "size": [sd, sd, sd * 0.8], "pos": [-plate * 0.9, 0, -sd * 0.4 - 8], "color": "#9ba6ac",
                     "label": f"Fibre spool {kit.length_m / 1000:g} km, {kit.spool_mass_g:.0f} g, pays out aft"})
    cmp_ = comp("compute")
    if cmp_:
        objs.append({"id": "compute", "shape": "box", "size": [100, 80, 30], "pos": [0, 0, z_top + 15], "color": "#6b4fbb", "label": f"Onboard computer: {cmp_.name}"})
        z_top += 32
    for role, color, label in (("camera", "#c0392b", "Camera"), ("cam_fwd", "#c0392b", "Forward camera"), ("cam_down", "#c0392b", "Downward camera (global shutter)")):
        c = comp(role)
        if c:
            w = c.body_width_mm or 20.0
            pos = [plate / 2 + w / 2, 0, 10] if role != "cam_down" else [0, 0, -12]
            objs.append({"id": role, "shape": "box", "size": [w, w, w], "pos": pos, "color": color, "label": f"{label}: {c.name}"})
    for role, color in (("vtx", "#777"), ("receiver", "#999"), ("rangefinder", "#2e7f74"), ("optical_flow", "#2e7f74"), ("release", "#8a5620"), ("pdb", "#555"), ("gps", "#eee")):
        c = comp(role)
        if c:
            objs.append({"id": role, "shape": "box", "size": [30, 20, 10], "pos": [0, -plate / 2 - 15, 10 + 12 * len([o for o in objs if o["id"] in ("vtx", "receiver")])],
                         "color": color, "label": f"{role.replace('_', ' ').title()}: {c.name}"})
    span = wb + d_prop
    return {"units": "mm", "footprint_mm": span, "wheelbase_mm": wb, "rotors": n, "objects": objs,
            "title": f"{build.layout} {p.prop_in:g} in, {p.cells}S, {p.auw_g / 1000:.2f} kg"}


def _three_js() -> str:
    """three.js r160 (MIT) vendored so the page is self-contained and works offline."""
    from pathlib import Path

    return (Path(__file__).parent / "assets" / "three.min.js").read_text()


def html_page(scene: dict, inline_three: bool = True) -> str:
    data = json.dumps(scene)
    three_tag = f"<script>{_three_js()}</script>" if inline_three else '<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/0.160.0/three.min.js"></script>'
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Rotorforge build visual</title>
<style>body{{margin:0;background:#0f1115;color:#dfe6ee;font-family:system-ui,sans-serif}}#info{{position:absolute;left:12px;top:12px;max-width:380px;background:rgba(15,17,21,.85);padding:10px 12px;border-radius:8px;font-size:13px;line-height:1.4}}
#info h1{{font-size:15px;margin:0 0 6px}}#info li{{margin:2px 0}}#info li span{{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:middle}}</style></head>
<body><div id="info"><h1>{scene['title']}</h1><div>Footprint {scene['footprint_mm']:.0f} mm across propeller tips · wheelbase {scene['wheelbase_mm']:.0f} mm · {scene['rotors']} rotors. Drag to orbit, scroll to zoom.</div><ul id="legend"></ul></div>
{three_tag}
<script>
const scene_data = {data};
const scene = new THREE.Scene(); scene.background = new THREE.Color(0x0f1115);
const camera = new THREE.PerspectiveCamera(45, innerWidth/innerHeight, 1, 100000);
const span = scene_data.footprint_mm; camera.position.set(span*0.9, -span*1.1, span*0.8); camera.up.set(0,0,1); camera.lookAt(0,0,0);
const renderer = new THREE.WebGLRenderer({{antialias:true}}); renderer.setSize(innerWidth, innerHeight); document.body.appendChild(renderer.domElement);
scene.add(new THREE.AmbientLight(0xffffff, 0.7)); const dl = new THREE.DirectionalLight(0xffffff, 0.8); dl.position.set(span, -span, span*2); scene.add(dl);
const grid = new THREE.GridHelper(span*2, 20, 0x334, 0x223); grid.rotation.x = Math.PI/2; scene.add(grid);
let nlab = 0;
function label(text, pos) {{ const k = nlab++; const c = document.createElement('canvas'); c.width = 512; c.height = 64; const g = c.getContext('2d'); g.font = '26px system-ui'; g.fillStyle = 'rgba(15,17,21,0.75)'; g.fillRect(0,0,512,64); g.fillStyle = '#dfe6ee'; g.fillText(text.slice(0,42), 8, 42);
  const s = new THREE.Sprite(new THREE.SpriteMaterial({{map: new THREE.CanvasTexture(c), depthTest:false}})); s.scale.set(span*0.5, span*0.0625, 1); const side = (k % 2 ? 1 : -1); s.position.set(pos[0] + side*span*0.22, pos[1], pos[2] + span*0.05 + k*span*0.045); scene.add(s);
  const lg = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(...pos), s.position.clone()]), new THREE.LineBasicMaterial({{color: 0x667788}})); scene.add(lg); }}
const legend = document.getElementById('legend');
for (const o of scene_data.objects) {{
  let geo; const [a,b,c] = o.size;
  if (o.shape === 'box') geo = new THREE.BoxGeometry(a,b,c);
  else if (o.shape === 'cylinder') {{ geo = new THREE.CylinderGeometry(a/2, b/2, c, 32); geo.rotateX(Math.PI/2); }}
  else {{ geo = new THREE.CylinderGeometry(a/2, a/2, c, 48); geo.rotateX(Math.PI/2); }}
  const mat = new THREE.MeshStandardMaterial({{color: o.color, transparent: !!o.opacity, opacity: o.opacity || 1}});
  const m = new THREE.Mesh(geo, mat); m.position.set(...o.pos); if (o.rot_z) m.rotation.z = o.rot_z; scene.add(m);
  if (o.label) {{ label(o.label, o.pos); const li = document.createElement('li'); li.innerHTML = '<span style="background:'+o.color+'"></span>' + o.label; legend.appendChild(li); }}
}}
let dragging=false, px=0, py=0, theta=-0.9, phi=0.95, r=span*1.7;
function place() {{ camera.position.set(r*Math.cos(phi)*Math.cos(theta), r*Math.cos(phi)*Math.sin(theta), r*Math.sin(phi)); camera.lookAt(0,0,0); }}
addEventListener('mousedown', e=>{{dragging=true;px=e.clientX;py=e.clientY}}); addEventListener('mouseup', ()=>dragging=false);
addEventListener('mousemove', e=>{{ if(!dragging) return; theta -= (e.clientX-px)*0.005; phi = Math.min(1.5, Math.max(0.05, phi + (e.clientY-py)*0.005)); px=e.clientX; py=e.clientY; }});
addEventListener('wheel', e=>{{ r = Math.min(span*6, Math.max(span*0.4, r * (1 + Math.sign(e.deltaY)*0.08))); }});
addEventListener('resize', ()=>{{ camera.aspect=innerWidth/innerHeight; camera.updateProjectionMatrix(); renderer.setSize(innerWidth, innerHeight); }});
(function loop(){{ place(); renderer.render(scene, camera); requestAnimationFrame(loop); }})();
</script></body></html>"""
