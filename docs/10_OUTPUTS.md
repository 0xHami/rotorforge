# 10 — Outputs (`rotorforge_engine/outputs/`) — partly built

Everything a person needs to build the aircraft without us. All generated from the same
`Build`, `RequirementSet`, `Policy` and `Catalogue`; nothing written separately.

## Built

| Module | Function | What it produces |
|---|---|---|
| `bom.py` | `bom(build, quantity, SparesPolicy)` → lines + totals; `packs_needed()` | three buckets; per-aircraft and total units; battery count from the sortie schedule (flight + charge + turnaround within an 8-hour day); props as consumables at the user's rate; other spares 0 unless set; unpriced parts listed |
| `firmware.py` | `ardupilot_params(build, req)`, `betaflight_cli(build, req)`, `bench_steps(build, req)` | ArduPilot: FRAME_CLASS/TYPE, BATT_* from cells/capacity/reserve, MOT_* seeds, failsafe = land (no RTL without GPS), EK3 sources and sensor types for GPS-denied autonomy, SERIAL for MAVLink; Betaflight CLI: voltages, DShot, failsafe, mixer; bench steps ordered by build class and control system |
| `wiring.py` | `wiring(build, req, policy)` → rows (from, to, carries, gauge, note) | pack → PDB/ESC with gauge and connector; ESCs; FC; receiver; VTX/camera; fibre kit (video in, control out, 12 V rail); compute (own regulator, MAVLink); cameras and sensors; release; GPS |
| `visual.py` | `scene_from_build(build, req, cat)` → scene JSON; `html_page(scene)` → self-contained three.js page | plate, arms, motors (stator size), prop discs (real diameter, tip gap label), battery (dims or density estimate), cargo box and landing-gear height, spool, compute, cameras, small avionics; legend with dimensions; orbit/zoom; three.js r160 vendored |
| `explain.py` | `explain_build`, `explain_confidence`, `explain_refusal` | deterministic English (also the LLM-off fallback) |

## Designed (to build)

### Build guide (`guide.py`)
A single document per build, sections: 1 summary and numbers; 2 parts with store links;
3 tools needed (from the workshop layer for this build class); 4 build order (from
`bench_steps` expanded with per-part steps: motor mounting pattern and screw length from
the frame/motor data, ESC placement, wiring rows in order with gauge and connector,
antenna placement, camera cage width); 5 firmware configuration (parameters + what must be
measured on the bench: ESC calibration, compass, hover throttle learn, PID tune); 6 first
flight procedure; 7 cargo/spool/compute specifics; 8 confidence explanation and the
checks that need bench verification. Rendered as Markdown and HTML (PDF via the API).

### Placement and CG drawing (`placement.py`)
Top and side views (SVG) with dimensions: wheelbase, arm length, prop discs, pack position,
cargo and spool positions, computed CG and the policy envelope (ENG-041). Feeds the 3D
scene positions too (today the scene uses simple placement rules).

### Parametric CAD (`cad.py`, CadQuery → STEP/STL)
Only for the parts nobody sells, generated from the chosen parts' dimensions: spool mount
for the chosen fibre kit, cargo release bracket, camera/sensor mounts, compute tray,
landing-gear extensions for the cargo height, and the frame specification drawing when a
frame spec is emitted (tube diameter, arm length, motor pattern plate). Print orientation
and wall/infill rules per material from a small materials table (policy-like).

### Visual improvements
Callout label layout without overlap; manufacturer 3D models (STEP/GLB) by component id
when available (Holybro and T-Motor publish some); GLB export via trimesh for the web
viewer; exploded view toggle.

## Checklist
- [x] OUT-001 BOM in three buckets with the no-invented-numbers spares policy — test_outputs_for_a_cargo_build
- [x] OUT-002 ArduPilot parameters and Betaflight CLI from the build — test_outputs_for_a_cargo_build, test_outputs_for_a_trainer_and_a_refusal
- [x] OUT-003 Bench steps per build class and control system — covered by the same tests
- [x] OUT-004 Wiring list from component interfaces — covered
- [x] OUT-005 3D scene JSON + self-contained three.js page with labels and dimensions — covered; rendered headless in the sandbox
- [x] OUT-006 Deterministic explanations — covered
- [x] OUT-010 `guide.py` Markdown + HTML build guide with the eight sections (`guide_markdown`, `guide_html`, `tools_for`; served by `GET /api/builds/{run_id}/guide?format=md|html`) — tests: tests/test_guide.py::test_fibre_guide_has_every_section_and_every_part (all eight sections, every part by name); tests_api/test_api.py::test_outputs_endpoints
- [ ] OUT-011 Per-part build steps from data (screw length from frame arm thickness + motor base; cage width; stack standoffs) — test: steps mention the real values
- [ ] OUT-012 PDF rendering of the guide (API) — test: PDF produced
- [ ] OUT-013 `placement.py` top/side SVG with dimensions and CG (ENG-041) — test: SVG contains wheelbase label and CG marker inside envelope
- [ ] OUT-014 Scene positions from `placement.py` instead of the simple rules — test: scene matches placement
- [ ] OUT-015 Label callout layout (no overlap) and legend hover highlight — Playwright test: no two label boxes intersect
- [ ] OUT-016 Manufacturer 3D models by component id (asset store under `catalog_data/models/`, licence flag) — test: a GLB replaces the motor cylinder when present
- [ ] OUT-017 GLB export of the scene (trimesh) — test: file loads
- [ ] OUT-018 `cad.py` CadQuery: spool mount, release bracket, camera/sensor mounts, compute tray, landing-gear extension, frame-spec plate — tests: each exports STEP and STL with the right bounding dimensions
- [ ] OUT-019 Materials table and print settings per part (PETG/ASA/PA-CF; orientation; walls; infill) — test: settings emitted
- [ ] OUT-020 Wire gauge per run from real currents (ENG-055) and a wiring diagram SVG — test: SVG lists every wiring row
- [ ] OUT-021 Firmware: PX4 parameter set as an alternative to ArduPilot when the FC supports only PX4 — test: px4 params when firmware_support=[px4]
- [ ] OUT-022 Betaflight: hexa mixer and resource mapping from the FC's motor outputs (Betaflight unified target data, CAT-016) — test: HEXX with 6 resources
