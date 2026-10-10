"""WSH-013: POST /api/workshop on stored runs."""
from __future__ import annotations

from .conftest import build_request

FIBRE = {"control_system": "fibre_human", "payload_kg": 3, "range_km": 10, "fibre_length_km": 10, "wind": "moderate"}


def test_workshop_endpoint(client):
    fibre = client.post("/api/build", json=FIBRE).json()
    trainer = client.post("/api/build", json=build_request()).json()
    r = client.post("/api/workshop", json={"run_ids": [fibre["run"]["run_id"], trainer["run"]["run_id"]], "quantity": 10, "technicians": 2, "in_house_parts": True})
    assert r.status_code == 200, r.text
    d = r.json()
    names = [l["name"] for l in d["lines"]]
    assert "Synthetic 100 W soldering station" in names and "Synthetic 40 kg thrust stand" in names and any("printer" in n.lower() for n in names)
    station = next(l for l in d["lines"] if l["name"] == "Synthetic 100 W soldering station")
    assert station["quantity"] == 2 and station["rule"] == "per_technician" and station["line_usd"] == 2 * 120 * 0.75
    assert d["totals"]["usd"] > 2000 and d["layout"]["benches"] == 1 and d["inputs"]["aircraft_total"] == 20 and d["run_ids"]
    assert client.post("/api/workshop", json={"run_ids": ["nope"]}).status_code == 404
    refusal = client.post("/api/build", json=build_request(payload_kg=5, prop_size_in=3)).json()
    assert client.post("/api/workshop", json={"run_ids": [refusal["run"]["run_id"]]}).status_code == 409
    assert client.post("/api/workshop", json={"run_ids": []}).status_code == 422
