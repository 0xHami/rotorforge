# 10 — Outputs (`rotorforge_engine/outputs/`) — built (OUT-001…022, 09–13 round 2026-10-10)

Everything a person needs to build the aircraft without us. All generated from the same
`Build`, `RequirementSet`, `Policy` and `Catalogue`; nothing written separately.

## Built

| Module | Function | What it produces |
|---|---|---|
| `bom.py` | `bom(build, quantity, SparesPolicy)` → lines + totals; `packs_needed()` | three buckets; per-aircraft and total units; battery count from the sortie schedule (flight + charge + turnaround within an 8-hour day); props as consumables at the user's rate; other spares 0 unless set; unpriced parts listed |
| `firmware.py` | `ardupilot_params(build, req, cat)`, `px4_params`, `betaflight_cli(build, req, cat)`, `firmware_params(build, req, cat)`, `lean_angle_max_cdeg`, `bench_steps` | ArduPilot: FRAME_CLASS/TYPE, BATT_* from cells/capacity/reserve, MOT_* seeds, failsafe = land (no RTL without GPS), EK3 sources for GPS-denied autonomy, SERIAL for MAVLink, and from the simulator round (docs/12): `WPNAV_SPEED` from the cruise speed, `ANGLE_MAX` from the derated thrust margin, `RNGFND1_MAX/MIN` from the chosen rangefinder's range, `FS_GCS_ENABLE 5` (land) when the companion is the GCS; **PX4** (OUT-021) when the flight controller runs PX4 but not ArduPilot: SYS_AUTOSTART by rotor count, BAT1_*, battery thresholds from the reserve, COM_LOW_BAT_ACT and NAV_RCL_ACT = land, MPC speed limits from the cruise speed, TELEM2 to the companion and EKF2 flow/range sources for autonomy; Betaflight CLI: voltages, DShot, failsafe, **HEXX or QUADX mixer and `resource MOTOR n PIN` from the target's pins** (OUT-022); bench steps by build class and control system |
| `wiring.py` | `wiring(build, req, policy, cat)` → rows; `wiring_svg(rows)` | pack → PDB/ESC with gauge from the current each run carries (ENG-055) and connector; ESCs; FC; receiver; VTX/camera; fibre kit; compute; cameras and sensors; release; GPS; the **diagram** (OUT-020) with every run as a labelled line and listed as text |
| `placement.py` | `placement(build, req, cat, policy)` → `Placement` (items with size, position, colour, role, component id; CG); `placement_svg(pl, view)` | **one source of truth for where things sit** (OUT-013/014): policy fractions for pack, cargo, spool and forward avionics, motor circle and plate from the geometry, part dimensions from the catalogue with the engine's estimates otherwise; the CG is the engine's own (ENG-041) so drawing and proof agree; top and side SVG with wheelbase, overall diameter, arm length, cargo and ground clearance dimensions and the CG markers inside the envelope |
| `visual.py` | `scene_from_build(build, req, cat, policy, models_dir)` → scene JSON; `html_page(scene)` | the scene from `placement()` (every object carries `role` and `component_id`; `cg`; axes x aft, y right, z up); `model` references from the asset store (OUT-016); the self-contained three.js page with **callout labels in two columns with leader lines that never overlap and a legend whose hover highlights the part** (OUT-015) |
| `models.py` | `load_index`, `write_index`, `attach_models` | the manufacturer 3D model store `catalog_data/models/index.json` + files (glTF only, licence recorded per asset); the web island replaces the primitive with the loaded model, the standalone page says one exists |
| `glb.py` | `scene_to_glb(scene)`, `glb_object_names` | binary glTF of the scene through trimesh (OUT-017), one named mesh per object, mm, z-up |
| `cad.py` | `planned_parts(build, req, cat, policy)` → `PartSpec` list (pure); `build_part(spec)`, `export_part(spec, dir)` (CadQuery) | **the parts nobody sells** (OUT-018), sized from the chosen parts: spool mount (spool diameter from the kit, wall from the policy bracket rule), release bracket (servo pocket from the release's dims or a standard servo, wall from the rated load), camera mount (body width + 1 mm), computer tray (module dims, 6 mm standoffs), landing-gear extension (cargo height minus the frame's gear, tube diameter from the frame), frame-specification centre plate and motor plates (pattern and screw from the motor); every dimension carries its source; STEP and STL through CadQuery |
| `materials.py` | `MATERIALS`, `print_settings(kind, material)`, `materials_table()` | PETG / ASA / PA-CF with a meaning each; orientation, walls, infill, layer per part kind (OUT-019) |
| `guide.py` | `guide_markdown`, `guide_html`, `per_part_steps`, `software_section`, `tools_for` | the nine-section build guide: summary, parts, tools, build order **with per-part steps from the parts' dimensions** (OUT-011: screw length = arm thickness + policy thread engagement × screw diameter; camera body against the cage; standoffs from the mount pattern; ESC placement; release and spool fixing), firmware (ArduPilot, PX4 or Betaflight), first flight, cargo/spool/computer specifics **with the printed parts table**, confidence and bench checks, **software and simulation** (SIT-010) |
| `explain.py` | `explain_build`, `explain_confidence`, `explain_refusal` | deterministic English (also the LLM-off fallback) |

API (`rotorforge_api/routes/outputs.py`, `routes/models.py`): `/api/builds/{run_id}/bom`, `/firmware` (the set for the build's
firmware plus every set), `/wiring`, `/wiring.svg`, `/guide?format=md|html|pdf` (PDF through fpdf2 with the system's DejaVu
font, OUT-012), `/placement.svg?view=top|side`, `/visual.json`, `/visual.html`, `/visual.glb`, `/cad` (the planned parts with
dimensions, sources and print settings), `/cad/{part}.step|.stl` (generated on request; 501 without CadQuery), `/explain`;
`/api/models` and `/api/models/{file}` serve the asset store.

## Decisions made while building

- **Placement is the single source of truth.** The 3D scene, the SVG drawings, the printed parts and the CG all read
  `placement()`; the CG numbers on the drawing are the engine's own (`Performance.cg_offset_mm_*`), so the picture can
  never disagree with the proof.
- **Manufacturer models are an asset store with a licence per file**, not a scrape: a model enters `catalog_data/models/`
  only with its licence and source recorded in `index.json`; the index refuses files that are missing, not glTF or
  outside the directory. The store is empty until a manufacturer model is added by hand (Holybro and T-Motor publish some).
- **CadQuery is an optional kernel.** The part specifications (dimensions, sources, print settings) are pure Python and
  always available to the guide and the API; geometry and STEP/STL need the `cad` extra (CadQuery has a wheel for
  Python 3.14; it is installed on the dev machine, left out of CI, and its tests skip with a reason without it).
- **The printed-bracket wall rule and the screw engagement rule are policy values** (`printed_bracket_base_mm`,
  `printed_bracket_mm_per_kg`, `screw_engagement_diameters`), not constants in the code.
- **The guide has nine sections**, not eight: the software and simulation section (SIT-010) names the packages and the
  tests that must pass before the first flight.
- **One real finding:** the fixture's digital camera (20 mm) does not fit the fixture frames' 19 mm cage; the guide says
  so and the printed camera mount is sized for it. The compatibility proofs do not check camera width yet (a candidate
  ENG item for the next engine round).

## Checklist
- [x] OUT-001 BOM in three buckets with the no-invented-numbers spares policy — test_outputs_for_a_cargo_build
- [x] OUT-002 ArduPilot parameters and Betaflight CLI from the build — test_outputs_for_a_cargo_build, test_outputs_for_a_trainer_and_a_refusal
- [x] OUT-003 Bench steps per build class and control system — covered by the same tests
- [x] OUT-004 Wiring list from component interfaces — covered
- [x] OUT-005 3D scene JSON + self-contained three.js page with labels and dimensions — covered; rendered headless in the sandbox
- [x] OUT-006 Deterministic explanations — covered
- [x] OUT-010 `guide.py` Markdown + HTML build guide with the eight sections (`guide_markdown`, `guide_html`, `tools_for`; served by `GET /api/builds/{run_id}/guide?format=md|html`) — tests: tests/test_guide.py::test_fibre_guide_has_every_section_and_every_part (all eight sections, every part by name); tests_api/test_api.py::test_outputs_endpoints
- [x] OUT-011 Per-part build steps from data (screw length = arm thickness + policy engagement × screw diameter; camera body against the cage width; stack standoffs from the mount pattern; ESC placement; release and spool fixing; "measure" when a figure is absent) — test: tests/test_outputs_round.py::test_per_part_steps_carry_the_real_values (the 5-inch fixture: 16x16 pattern, M3 x 10 mm on a 5 mm plate, the 20 mm camera in the 19 mm cage flagged)
- [x] OUT-012 PDF rendering of the guide (API, fpdf2 with DejaVu Sans) — test: tests_api/test_outputs_round.py::test_guide_pdf
- [x] OUT-013 `placement.py` top/side SVG with dimensions and the CG (ENG-041) inside its envelope — test: tests/test_outputs_round.py::test_placement_svg_has_dimensions_and_the_cg_inside_the_envelope; API: test_visual_glb_and_svgs
- [x] OUT-014 Scene positions from `placement.py` (one source of truth) — test: tests/test_outputs_round.py::test_scene_positions_come_from_placement
- [x] OUT-015 Callout label layout (two columns, leader lines, no overlap) and legend hover highlight on the standalone page — Playwright test: tests_web/test_visual_round.py::test_visual_page_callouts_do_not_overlap_and_legend_hover_highlights
- [x] OUT-016 Manufacturer 3D models by component id (asset store `catalog_data/models/index.json`, licence per file, served by `/api/models/{file}`; the island loads the glTF in place of the primitive) — tests: tests/test_outputs_round.py::test_a_glb_in_the_asset_store_replaces_the_motor_primitive (scene level); Playwright: tests_web/test_visual_round.py::test_manufacturer_model_replaces_the_motor_primitive
- [x] OUT-017 GLB export of the scene (trimesh) — tests: tests/test_outputs_round.py::test_glb_export_of_the_scene_loads_back; API: test_visual_glb_and_svgs
- [x] OUT-018 `cad.py` CadQuery: spool mount, release bracket, camera mount, computer tray, landing-gear extension, frame-spec plate and motor plates — tests: tests/test_outputs_round.py::test_planned_parts_are_sized_from_the_parts_and_the_policy (specifications, pure) and test_cadquery_parts_export_step_and_stl_with_the_right_bounding_box (each part exports STEP and STL whose bounding box matches the specification; skips with a reason without CadQuery); API: test_cad_specs_and_exports
- [x] OUT-019 Materials table and print settings per part (PETG / ASA / PA-CF; orientation; walls; infill; layer) — test: test_planned_parts_are_sized_from_the_parts_and_the_policy (settings emitted for every part kind; unknown material refused)
- [x] OUT-020 Wire gauge per run from real currents (ENG-055, built in the 03/04 round) and the wiring diagram SVG — test: tests/test_outputs_round.py::test_wiring_svg_lists_every_run
- [x] OUT-021 Firmware: PX4 parameter set when the flight controller supports PX4 but not ArduPilot (the engine already chose `px4`; the guide and `/firmware` follow) — test: tests/test_outputs_round.py::test_px4_parameters_when_the_flight_controller_runs_px4_only
- [x] OUT-022 Betaflight: HEXX mixer and `resource MOTOR n PIN` from the flight controller's unified-target pins (`FlightController.motor_pins`, parsed by CAT-016) — test: tests/test_outputs_round.py::test_betaflight_hexa_mixer_and_resource_mapping_from_the_targets_pins (8 pins parsed from the real SpeedyBee config; six resources on the hexa)
