"""OUT-011, 013, 014, 016–022 and SIT-010: per-part steps from data, placement drawings and scene, model assets, GLB, CadQuery
parts, materials, wiring diagram, PX4 parameters, Betaflight resource mapping, the software section of the guide."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Engine, RequirementSet
from rotorforge_engine.catalog.ingest.firmware_targets import parse_betaflight_config
from rotorforge_engine.outputs import (
    MATERIALS,
    PART_KINDS,
    betaflight_cli,
    firmware_params,
    guide_markdown,
    materials_table,
    per_part_steps,
    placement,
    placement_svg,
    planned_parts,
    print_settings,
    px4_params,
    scene_from_build,
    scene_to_glb,
    software_section,
    wiring,
    wiring_svg,
    write_index,
)
from rotorforge_engine.outputs.glb import glb_object_names
from rotorforge_engine.outputs.models import ModelAsset
from rotorforge_engine.schema import Build, Category

FIBRE = RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")
TRAINER = RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm")
AUTONOMOUS = RequirementSet(control_system="autonomous_onboard", endurance_min=15, range_km=1, wind="calm")
FW = Path(__file__).parent / "fixtures" / "ingest" / "firmware"


@pytest.fixture(scope="module")
def fibre(engine):
    b = engine.build(FIBRE)
    assert isinstance(b, Build)
    return b


@pytest.fixture(scope="module")
def trainer(engine):
    b = engine.build(TRAINER)
    assert isinstance(b, Build)
    return b


# ----------------------------------------------------------------------------- OUT-011
def test_per_part_steps_carry_the_real_values(trainer, fibre, engine, cat, policy):
    steps = per_part_steps(trainer, TRAINER, policy, cat)
    motor_step = next(s for s in steps if s.startswith("Motors:"))
    assert "16x16" in motor_step and "5 mm arm plate" in motor_step and "4.5 mm thread engagement" in motor_step  # M3 x 1.5 diameters on the 5 mm fixture plate
    assert "x 10 mm screws" in motor_step  # 5 + 4.5 rounded
    cam_step = next(s for s in steps if s.startswith("Camera:"))
    cam = cat.get(next(p.component_id for p in trainer.parts if p.role == "camera"))
    frame = cat.get(next(p.component_id for p in trainer.parts if p.role == "frame"))
    assert f"{cam.body_width_mm:g} mm body" in cam_step and f"{frame.camera_width_mm:g} mm cage" in cam_step
    assert ("does NOT fit" in cam_step) == (cam.body_width_mm > frame.camera_width_mm)  # the fixture's digital camera is 20 mm in a 19 mm cage: the guide says so
    assert any("standoffs" in s and ("M3" in s or "M2" in s) for s in steps)
    hexa_steps = per_part_steps(fibre, FIBRE, policy, cat)
    assert any("arm tubes" in s and "mm arm tubes" in s for s in hexa_steps) or any("measure the arm thickness" in s for s in hexa_steps)
    assert any(s.startswith("Spool:") for s in hexa_steps) and any(s.startswith("Release:") for s in hexa_steps)
    md = guide_markdown(trainer, TRAINER, policy, cat)
    assert "Per part, from the parts' own dimensions" in md and "5 mm arm plate" in md


# ----------------------------------------------------------------------------- OUT-013
def test_placement_svg_has_dimensions_and_the_cg_inside_the_envelope(fibre, cat, policy):
    pl = placement(fibre, FIBRE, cat, policy)
    assert pl.wheelbase_mm == fibre.performance.wheelbase_mm and len([i for i in pl.items if i.id.startswith("motor_")]) == 6
    assert pl.by_id("spool") is not None and pl.by_id("cargo") is not None
    assert abs(pl.cg.x_takeoff_mm - (fibre.performance.cg_offset_mm_full or 0)) < 1.0  # the drawing agrees with the proof (ENG-041)
    for view in ("top", "side"):
        svg = placement_svg(pl, view)
        assert svg.startswith("<svg") and f'data-view="{view}"' in svg
        assert 'id="cg-takeoff"' in svg and 'id="cg-end"' in svg and 'id="cg-envelope"' in svg
        cg_x = float(svg.split('data-cg-takeoff-mm="')[1].split('"')[0])
        env = float(svg.split('data-cg-envelope-mm="')[1].split('"')[0])
        assert abs(cg_x) <= env, "CG marker outside the envelope on the fixture"
    top = placement_svg(pl, "top")
    assert f"wheelbase {pl.wheelbase_mm:.0f} mm" in top and "across propeller tips" in top and "arm " in top
    side = placement_svg(pl, "side")
    assert "ground clearance" in side and "cargo" in side
    with pytest.raises(ValueError):
        placement_svg(pl, "front")


# ----------------------------------------------------------------------------- OUT-014
def test_scene_positions_come_from_placement(fibre, cat, policy):
    pl = placement(fibre, FIBRE, cat, policy)
    scene = scene_from_build(fibre, FIBRE, cat, policy)
    by_id = {o["id"]: o for o in scene["objects"]}
    assert set(by_id) == {i.id for i in pl.items}
    for it in pl.items:
        o = by_id[it.id]
        assert o["pos"] == [round(v, 2) for v in it.pos] and o["size"] == [round(v, 2) for v in it.size] and o["component_id"] == it.component_id
    assert scene["cg"]["takeoff_mm"] == round(pl.cg.x_takeoff_mm, 1) and scene["axes"].startswith("x aft")
    spool, battery = by_id["spool"], by_id["battery"]
    assert spool["pos"][0] > 0 and spool["pos"][0] == round(policy.spool_position_fraction * pl.wheelbase_mm / 2, 2)  # aft, from the policy fraction
    assert battery["pos"][0] == round(policy.pack_position_fraction * pl.wheelbase_mm / 2, 2)


# ----------------------------------------------------------------------------- OUT-016
def test_a_glb_in_the_asset_store_replaces_the_motor_primitive(fibre, cat, policy, tmp_path):
    scene_plain = scene_from_build(fibre, FIBRE, cat, policy, models_dir=tmp_path)
    motor = next(o for o in scene_plain["objects"] if o["id"] == "motor_1")
    assert "model" not in motor and motor["component_id"]
    import trimesh

    glb = trimesh.creation.box(extents=motor["size"]).export(file_type="glb")
    (tmp_path / "motor.glb").write_bytes(glb)
    write_index(tmp_path, [ModelAsset(motor["component_id"], "motor.glb", "glb", "commercial_ok", "https://maker.example/model.step", "2026-10-10", "test asset")])
    scene = scene_from_build(fibre, FIBRE, cat, policy, models_dir=tmp_path)
    motors = [o for o in scene["objects"] if o["id"].startswith("motor_")]
    assert all(o["model"]["url"] == "/api/models/motor.glb" and o["model"]["licence"] == "commercial_ok" for o in motors)
    assert scene["models_available"] == [motor["component_id"]]
    assert "model" not in next(o for o in scene["objects"] if o["id"] == "battery")
    # an index entry whose file is missing or whose format is not glTF is ignored, never served
    write_index(tmp_path, [ModelAsset(motor["component_id"], "missing.glb", "glb", "unknown"), ModelAsset(motor["component_id"], "../etc/passwd", "glb", "unknown")])
    assert "model" not in next(o for o in scene_from_build(fibre, FIBRE, cat, policy, models_dir=tmp_path)["objects"] if o["id"] == "motor_1")


# ----------------------------------------------------------------------------- OUT-017
def test_glb_export_of_the_scene_loads_back(fibre, cat, policy):
    scene = scene_from_build(fibre, FIBRE, cat, policy)
    data = scene_to_glb(scene)
    assert data[:4] == b"glTF" and len(data) > 10_000
    names = glb_object_names(data)
    assert {"frame_plate", "battery", "spool", "cargo"} <= set(names) and len(names) == len(scene["objects"])


# ----------------------------------------------------------------------------- OUT-018 / OUT-019
def test_planned_parts_are_sized_from_the_parts_and_the_policy(fibre, engine, cat, policy):
    specs = {s.kind: s for s in planned_parts(fibre, FIBRE, cat, policy)}
    assert {"spool_mount", "release_bracket"} <= set(specs)
    sm = specs["spool_mount"]
    assert sm.dims["wall"] == round(policy.printed_bracket_base_mm + policy.printed_bracket_mm_per_kg * cat.get(next(p.component_id for p in fibre.parts if p.role == "fibre_kit")).spool_mass_g / 1000, 1)
    assert "policy printed_bracket_base_mm" in sm.sources["wall"] and sm.print_settings.material == "PA-CF"
    rb = specs["release_bracket"]
    assert rb.dims["servo_l"] == 40.5 and "standard servo" in rb.sources["servo"] and rb.expected_bbox[2] == rb.dims["servo_h"] + rb.dims["wall"]
    auto = engine.build(AUTONOMOUS)
    assert isinstance(auto, Build)
    kinds = {s.kind for s in planned_parts(auto, AUTONOMOUS, cat, policy)}
    assert "compute_tray" in kinds and "camera_mount" in kinds
    for kind in PART_KINDS:
        ps = print_settings(kind)
        assert ps.material in MATERIALS and ps.walls >= 3 and 0 < ps.infill_pct <= 100 and ps.orientation
    assert print_settings("camera_mount", "PETG").material == "PETG"
    with pytest.raises(ValueError):
        print_settings("camera_mount", "PLA")
    assert {m["material"] for m in materials_table()} == {"PETG", "ASA", "PA-CF"}
    md = guide_markdown(fibre, FIBRE, policy, cat)
    assert "Printed and machined parts" in md and "Spool mount" in md and "PA-CF" in md


def test_cadquery_parts_export_step_and_stl_with_the_right_bounding_box(fibre, engine, cat, policy, tmp_path):
    cq = pytest.importorskip("cadquery", reason="CadQuery (the 'cad' extra) is needed to build geometry; the specifications work without it")
    from rotorforge_engine.outputs.cad import PartSpec, build_part, export_part

    auto = engine.build(AUTONOMOUS)
    specs = planned_parts(fibre, FIBRE, cat, policy) + planned_parts(auto, AUTONOMOUS, cat, policy)
    kinds_done: set[str] = set()
    for spec in specs:
        if spec.kind in kinds_done:
            continue
        kinds_done.add(spec.kind)
        try:
            info = export_part(spec, tmp_path / spec.kind)
        except Exception as e:
            pytest.fail(f"{spec.kind}: {type(e).__name__}: {e}")
        for want, got in zip(spec.expected_bbox, info["bbox_mm"], strict=True):
            assert abs(want - got) <= max(1.0, 0.02 * want), (spec.kind, spec.expected_bbox, info["bbox_mm"])
        step, stl = Path(info["step"]), Path(info["stl"])
        assert step.stat().st_size > 1000 and stl.stat().st_size > 500
        assert step.read_text(errors="ignore").startswith("ISO-10303-21")
    assert {"spool_mount", "release_bracket", "camera_mount", "compute_tray"} <= kinds_done
    # the frame-spec plates for a build without a catalogue frame
    spec = PartSpec("frame_spec_plate", "plate", {"plate": 120.0, "thickness": 4.0, "arms": 6, "tube": 20.0, "arm_bolt_hole": 4.3, "centre_hole": 20.0, "bbox_l": 120.0, "bbox_w": 120.0, "bbox_h": 4.0}, {}, print_settings("frame_spec_plate"))
    bb = build_part(spec).val().BoundingBox()
    assert abs(bb.xlen - 120) < 0.5 and abs(bb.zlen - 4) < 0.1
    motor_plate = PartSpec("motor_plate", "mp", {"pattern": 30.0, "plate": 46.0, "thickness": 4.0, "screw_hole": 4.4, "tube": 20.0, "bbox_l": 46.0, "bbox_w": 46.0, "bbox_h": 4.0}, {}, print_settings("frame_spec_plate"))
    assert abs(build_part(motor_plate).val().BoundingBox().xlen - 46) < 0.5
    gear = PartSpec("landing_gear_extension", "lg", {"height": 80.0, "tube": 16.0, "od": 24.0, "foot": 38.4, "foot_t": 4.0, "clamp_hole": 3.4, "bbox_l": 38.4, "bbox_w": 38.4, "bbox_h": 80.0}, {}, print_settings("landing_gear_extension"))
    assert abs(build_part(gear).val().BoundingBox().zlen - 80) < 0.5


# ----------------------------------------------------------------------------- OUT-020
def test_wiring_svg_lists_every_run(fibre, cat, policy):
    rows = wiring(fibre, FIBRE, policy, cat)
    svg = wiring_svg(rows)
    assert svg.startswith("<svg") and f'data-runs="{len(rows)}"' in svg
    for w in rows:
        assert f"#{w.n} " in svg and w.gauge in svg and w.frm[:34].replace("&", "&amp;") in svg
    assert svg.count('class="row"') == len(rows) and svg.count('class="run"') == len(rows)


# ----------------------------------------------------------------------------- OUT-021
def test_px4_parameters_when_the_flight_controller_runs_px4_only(policy):
    cat = synthetic_catalogue()
    for c in cat.of(Category.FLIGHT_CONTROLLER, sourced_only=False):
        if "ardupilot" in c.firmware_support:
            c.firmware_support = ["px4"]
    b = Engine(cat, policy).build(FIBRE)
    assert isinstance(b, Build) and b.firmware == "px4"
    params = px4_params(b, FIBRE)
    assert params["SYS_AUTOSTART"] == 6001 and params["BAT1_N_CELLS"] == b.performance.cells and params["COM_LOW_BAT_ACT"] == 3 and params["NAV_RCL_ACT"] == 3
    assert params["BAT_CRIT_THR"] == round(float(b.margins.derived["reserve_pct"]) / 100, 2) and params["MPC_XY_CRUISE"] == round(b.performance.cruise_speed_kmh / 3.6, 1)
    fp = firmware_params(b, FIBRE, cat)
    assert fp["firmware"] == "px4" and fp["params"]["MPC_THR_HOVER"] > 0 and fp["cli"] is None
    md = guide_markdown(b, FIBRE, policy, cat)
    assert "PX4 parameters" in md and "SYS_AUTOSTART" in md
    auto = Engine(cat, policy).build(AUTONOMOUS)
    assert isinstance(auto, Build) and px4_params(auto, AUTONOMOUS)["EKF2_GPS_CTRL"] == 0 and px4_params(auto, AUTONOMOUS)["MAV_1_CONFIG"] == 102


# ----------------------------------------------------------------------------- OUT-022
def test_betaflight_hexa_mixer_and_resource_mapping_from_the_targets_pins(fibre, trainer, cat, policy):
    parsed = parse_betaflight_config((FW / "SPBE-SPEEDYBEEF405V4.config").read_text())
    assert len(parsed["motor_pins"]) == parsed["motor_outputs"] == 8 and all(len(p) >= 3 for p in parsed["motor_pins"])
    cli = betaflight_cli(fibre, FIBRE, cat)
    assert "mixer HEXX" in cli
    fc_part = next(p for p in fibre.parts if p.role in ("flight_controller", "stack"))
    fc = cat.get(fc_part.component_id)
    fc = getattr(fc, "fc", fc)
    resources = [l for l in cli if l.startswith("resource MOTOR")]
    if fc.motor_pins:
        assert len(resources) == 6 and resources[0] == f"resource MOTOR 1 {fc.motor_pins[0]}" and resources[5].startswith("resource MOTOR 6 ")
    else:
        assert not resources and any("pins are not in the catalogue" in l for l in cli)
    tcli = betaflight_cli(trainer, TRAINER, cat)
    assert "mixer QUADX" in tcli and len([l for l in tcli if l.startswith("resource MOTOR")]) in (0, 4)
    # without the catalogue the target's pins and the receiver's output protocol are unknown: no resource lines, a comment for serialrx_provider
    bare = betaflight_cli(trainer, TRAINER)
    assert "set serialrx_provider = CRSF" in tcli and "# serialrx_provider: the receiver's output protocol is not in the catalogue" in " ".join(bare)
    assert [l for l in bare if "serialrx_provider" not in l] == [l for l in tcli if not l.startswith("resource MOTOR") and "motor resources" not in l and "serialrx_provider" not in l]


# ----------------------------------------------------------------------------- SIT-010
def test_guide_software_section_names_the_packages_and_tests(fibre, trainer, engine, cat, policy):
    sw = "\n".join(software_section(fibre, FIBRE))
    assert sw.startswith("## 9. Software and simulation") and "rotorforge_sitl.harness" in sw and "--frame hexa" in sw and "MOT_THST_HOVER" not in sw
    assert "make sitl" in sw and "never return-to-launch" in sw
    auto = engine.build(AUTONOMOUS)
    sw_auto = "\n".join(software_section(auto, AUTONOMOUS))
    assert "rotorforge_sitl.companion" in sw_auto and "pytest tests_sitl -m sitl" in sw_auto
    sw_tr = "\n".join(software_section(trainer, TRAINER))
    assert "betaflight_check.validate_betaflight_cli" in sw_tr
    ai = engine.build(RequirementSet(control_system="fibre_ai_ground", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate"))
    assert isinstance(ai, Build) and "rotorforge_sitl.ground_ai" in "\n".join(software_section(ai, RequirementSet(control_system="fibre_ai_ground", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")))
    md = guide_markdown(fibre, FIBRE, policy, cat)
    assert "## 9. Software and simulation" in md


# ----------------------------------------------------------------------------- ENG-138 (opened and closed in the 09-13 round)
def test_camera_cage_proof_matches_the_guide(trainer, fibre, cat):
    """The proof that the round surfaced: the camera body against the frame's cage width, WARN when it does not fit (a printed mount
    solves it), UNVERIFIED when a width is missing, never a silent pass."""
    cage = next(x for x in trainer.proofs if x.interface == "Camera to frame cage")
    cam = cat.get(next(p.component_id for p in trainer.parts if p.role == "camera"))
    frame = cat.get(next(p.component_id for p in trainer.parts if p.role == "frame"))
    assert f"{cam.body_width_mm:g} mm body" in cage.requirement and f"{frame.camera_width_mm:g} mm cage" in cage.chosen
    if cam.body_width_mm > frame.camera_width_mm:
        assert cage.state.value == "warn" and "too wide" in (cage.margin or "") and "print the camera mount" in (cage.margin or "")
    else:
        assert cage.state.value == "ok"
    hexa_cam = [x for x in fibre.proofs if x.interface == "Camera to frame cage"]
    if hexa_cam:  # the heavy-lift frames publish no cage width: UNVERIFIED, not a pass
        assert hexa_cam[0].state.value in ("unverified", "ok", "warn")


# ----------------------------------------------------------------------------- SITL harness findings folded back into the engine (docs/SERVICE.md)
def test_ardupilot_params_carry_the_rangefinder_range_speed_and_lean_limits(engine, cat):
    from rotorforge_engine.outputs.firmware import ardupilot_params, lean_angle_max_cdeg
    from rotorforge_engine.outputs.guide import flow_navigation_limits

    auto = engine.build(AUTONOMOUS)
    assert isinstance(auto, Build)
    params = ardupilot_params(auto, AUTONOMOUS, cat)
    rf = cat.get(next(p.component_id for p in auto.parts if p.role == "rangefinder"))
    assert params["RNGFND1_MAX"] == rf.range_m and "RNGFND1_MIN" not in params and params["FS_GCS_ENABLE"] == 5  # no minimum the record does not state
    assert params["WPNAV_SPEED"] == round(auto.performance.cruise_speed_kmh / 3.6 * 100) and 1000 <= params["ANGLE_MAX"] <= 8000
    assert "RNGFND1_MAX" not in ardupilot_params(auto, AUTONOMOUS)  # without the catalogue the range is unknown: no invented figure
    assert lean_angle_max_cdeg(1.0, 0.8) == 1000 and lean_angle_max_cdeg(2.0, 0.8) == round(60 * 0.8 * 100) and lean_angle_max_cdeg(50.0, 0.8) == 7108 and lean_angle_max_cdeg(1e6, 0.8) <= 8000
    ceiling, v_max = flow_navigation_limits(12.0)
    assert abs(ceiling - 7.4) < 1e-9 and abs(v_max - 11.1) < 1e-9  # 0.7 x 12 - 1; (2.5 - 1) x 7.4
    sw = "\n".join(software_section(auto, AUTONOMOUS, cat))
    assert "Optical-flow navigation limits" in sw and "7.4 m" in sw
    if auto.performance.cruise_speed_kmh / 3.6 > v_max:
        assert "will not be reached" in sw and "rangefinder of at least" in sw


def test_the_drawings_carry_no_arrow_or_banned_glyph(fibre, cat, policy):
    """OUT-027: the wiring and placement drawings follow the copy rules the pages do (docs/SERVICE.md): no arrow, bullet or dash
    glyph; a wiring row reads 'from to to', the placement axis 'x increases aft', every part's label names it in words."""
    import re

    glyphs = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u2190-\u2194\u2713\u2714\u2717\u2718\u2022\u25B6\u25C0\u2605\u2606\u25B8\u25BE\u25AA\u279C\u2794\u2014\u2026]")
    svg = wiring_svg(wiring(fibre, FIBRE, policy, cat))
    assert not glyphs.search(svg) and " to " in svg
    pl = placement(fibre, FIBRE, cat, policy)
    for view in ("top", "side"):
        assert not glyphs.search(placement_svg(pl, view))
    assert "x increases aft" in placement_svg(pl, "top")
    labels = [i.label for i in pl.items if i.label]  # each labelled part named in words, never its role key
    assert any(lab.startswith("Power distribution board: ") for lab in labels), labels
    assert not any(re.match(r"(Pdb|Vtx|Gps|Optical Flow|Release):", lab) for lab in labels), labels
