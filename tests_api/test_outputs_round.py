"""The output routes added in the 09–13 round: PDF guide (OUT-012), GLB (OUT-017), placement and wiring SVG (OUT-013/020),
printed parts (OUT-018/019), firmware bundle (OUT-021/022), the model asset store (OUT-016)."""
from __future__ import annotations

import io

import pytest

from .conftest import build_request

FIBRE = {"control_system": "fibre_human", "payload_kg": 3, "range_km": 10, "fibre_length_km": 10, "wind": "moderate"}


@pytest.fixture(scope="module")
def run_id(client) -> str:
    b = client.post("/api/build", json=FIBRE).json()
    assert b["ok"]
    return b["run"]["run_id"]


def test_guide_pdf(client, run_id):
    r = client.get(f"/api/builds/{run_id}/guide?format=pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content[:5] == b"%PDF-" and len(r.content) > 20_000
    assert "attachment" in r.headers["content-disposition"]


def test_visual_glb_and_svgs(client, run_id):
    glb = client.get(f"/api/builds/{run_id}/visual.glb")
    assert glb.status_code == 200 and glb.headers["content-type"] == "model/gltf-binary" and glb.content[:4] == b"glTF"
    trimesh = pytest.importorskip("trimesh")
    loaded = trimesh.load(io.BytesIO(glb.content), file_type="glb")
    assert "spool" in loaded.geometry
    for view in ("top", "side"):
        svg = client.get(f"/api/builds/{run_id}/placement.svg?view={view}")
        assert svg.status_code == 200 and svg.headers["content-type"].startswith("image/svg+xml") and 'id="cg-takeoff"' in svg.text
    assert client.get(f"/api/builds/{run_id}/placement.svg?view=front").status_code == 422
    w = client.get(f"/api/builds/{run_id}/wiring.svg")
    rows = client.get(f"/api/builds/{run_id}/wiring").json()
    assert w.status_code == 200 and f'data-runs="{len(rows)}"' in w.text


def test_cad_specs_and_exports(client, run_id):
    cad = client.get(f"/api/builds/{run_id}/cad").json()
    kinds = {p["kind"] for p in cad["parts"]}
    assert {"spool_mount", "release_bracket"} <= kinds and cad["formats"] == ["step", "stl"]
    spool = next(p for p in cad["parts"] if p["kind"] == "spool_mount")
    assert spool["print_settings"]["material"] == "PA-CF" and spool["expected_bbox_mm"][2] > 0 and "wall" in spool["sources"]
    assert client.get(f"/api/builds/{run_id}/cad/nope.step").status_code == 404
    assert client.get(f"/api/builds/{run_id}/cad/spool_mount.obj").status_code == 404
    pytest.importorskip("cadquery", reason="CadQuery (the 'cad' extra) is needed to export geometry")
    stl = client.get(f"/api/builds/{run_id}/cad/release_bracket.stl")
    assert stl.status_code == 200 and stl.headers["content-type"].startswith("model/stl") and len(stl.content) > 500
    step = client.get(f"/api/builds/{run_id}/cad/release_bracket.step")
    assert step.status_code == 200 and step.content.startswith(b"ISO-10303-21")


def test_firmware_bundle_and_models_store(client, run_id):
    fw = client.get(f"/api/builds/{run_id}/firmware").json()
    assert fw["firmware"] == "ardupilot" and fw["params"]["FRAME_CLASS"] == 2 and fw["cli"] is None and "mixer HEXX" in fw["betaflight"]
    trainer = client.post("/api/build", json=build_request()).json()
    tfw = client.get(f"/api/builds/{trainer['run']['run_id']}/firmware").json()
    assert tfw["firmware"] == "betaflight" and tfw["params"] is None and "mixer QUADX" in tfw["cli"]
    models = client.get("/api/models").json()
    assert models["models"] == [] and models["dir"].endswith("catalog_data/models")  # the store is empty until a manufacturer model enters it with its licence
    assert client.get("/api/models/anything.glb").status_code == 404
    scene = client.get(f"/api/builds/{run_id}/visual.json").json()
    assert scene["models_available"] == [] if "models_available" in scene else True
    assert all("component_id" in o for o in scene["objects"]) and scene["cg"]["inside"] is True
