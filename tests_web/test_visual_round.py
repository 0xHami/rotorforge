"""OUT-015: the standalone visual page lays its callout labels out without overlap and highlights on legend hover;
OUT-016: a manufacturer model in the asset store replaces the motor primitive in the result page's 3D island."""
from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.web
expect.set_options(timeout=20_000)

FIBRE = {"control_system": "fibre_human", "payload_kg": 3, "range_km": 10, "fibre_length_km": 10, "wind": "moderate"}


def _build(page: Page, base_url: str, payload: dict) -> dict:
    r = page.request.post(f"{base_url}/api/build", data=payload)
    assert r.ok, r.text()
    return r.json()


def _intersect(a: dict, b: dict) -> bool:
    return a["x"] < b["x"] + b["width"] and b["x"] < a["x"] + a["width"] and a["y"] < b["y"] + b["height"] and b["y"] < a["y"] + a["height"]


# ----------------------------------------------------------------------------- OUT-015
def test_visual_page_callouts_do_not_overlap_and_legend_hover_highlights(page: Page, base_url: str):
    b = _build(page, base_url, FIBRE)
    page.goto(f"/api/builds/{b['run']['run_id']}/visual.html")
    page.wait_for_function("document.querySelectorAll('.rf-label').length > 0 && document.querySelectorAll('#leaders line').length > 0")
    labels = page.locator(".rf-label:visible")
    n = labels.count()
    assert n >= 6, "the fibre build has at least six labelled parts"
    boxes = [labels.nth(i).bounding_box() for i in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            assert not _intersect(boxes[i], boxes[j]), f"labels {i} and {j} overlap"
    legend = page.locator(".rf-legend-item")
    expect(legend).to_have_count(page.locator(".rf-label").count())  # one legend line per label, shown or hidden for want of room
    legend.first.hover()
    expect(page.locator(".rf-label.hl")).to_have_count(1)
    expect(page.locator(".rf-legend-item.hl")).to_have_count(1)
    expect(page.locator("#info")).to_contain_text("CG take-off")


# ----------------------------------------------------------------------------- OUT-016
def test_manufacturer_model_replaces_the_motor_primitive(page: Page, base_url: str, models_dir: Path):
    import trimesh

    from rotorforge_engine.outputs.models import ModelAsset, write_index

    b = _build(page, base_url, FIBRE)
    rid = b["run"]["run_id"]
    scene = page.request.get(f"{base_url}/api/builds/{rid}/visual.json").json()
    motor = next(o for o in scene["objects"] if o["id"] == "motor_1")
    assert "model" not in motor
    glb = trimesh.creation.box(extents=motor["size"]).export(file_type="glb")
    (models_dir / "test-motor.glb").write_bytes(glb)
    write_index(models_dir, [ModelAsset(motor["component_id"], "test-motor.glb", "glb", "commercial_ok", "https://maker.example/motor.step", "2026-10-10", "synthetic test asset")])
    try:
        scene2 = page.request.get(f"{base_url}/api/builds/{rid}/visual.json").json()
        with_model = [o for o in scene2["objects"] if o.get("model")]
        assert len(with_model) == 6 and all(o["model"]["url"] == "/api/models/test-motor.glb" for o in with_model)
        served = page.request.get(f"{base_url}/api/models/test-motor.glb")
        assert served.ok and served.headers.get("x-model-licence") == "commercial_ok"
        page.goto(f"/build/{rid}")
        host = page.get_by_test_id("visual3d")
        expect(host).to_have_attribute("data-models-total", "6")
        expect(host).to_have_attribute("data-models-loaded", "6", timeout=45_000)
        expect(host).to_have_attribute("data-models-failed", "0")
        expect(page.get_by_test_id("visual-legend")).to_contain_text("manufacturer model")
    finally:
        write_index(models_dir, [])  # leave the store empty for the other tests
        (models_dir / "test-motor.glb").unlink(missing_ok=True)
