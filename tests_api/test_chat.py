"""LLM-010: /api/chat with the rule-based stand-in (LLM_PROVIDER=fake) drives the real tool loop, persists the build, and the
default app (no provider) answers 503 with instructions."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from rotorforge_api import create_app
from rotorforge_engine import Policy

from .conftest import make_settings, synthetic_catalogue


@pytest.fixture(scope="module")
def fake_client(tmp_path_factory):
    app = create_app(make_settings(tmp_path_factory.mktemp("chat"), llm_provider="fake"), catalogue=synthetic_catalogue(), policy=Policy())
    with TestClient(app) as c:
        yield c


def test_chat_round_trip_fills_fields_builds_and_persists(fake_client):
    c = fake_client
    r = c.post("/api/chat", json={"message": "control fibre_human, payload 3 kg, fibre 10 km, wind moderate"})
    assert r.status_code == 200, r.text
    d = r.json()
    sid = d["session_id"]
    assert d["provider"] == "rule-based-fake" and d["reply"].startswith("[rule-based assistant")
    assert d["fields"]["payload_kg"] == 3 and d["missing_fields"] == ["range_km or endurance_min"]
    assert d["feasibility"]["max_payload_g"] > 3000 and d["result"] is None and d["tool_calls"] == ["set_fields"]
    assert d["usage"]["calls"] >= 2 and d["usage"]["cost_usd"] is None
    d2 = c.post("/api/chat", json={"session_id": sid, "message": "range 10 km"}).json()
    assert d2["missing_fields"] == [] and "Nothing is missing" in d2["reply"]
    d3 = c.post("/api/chat", json={"session_id": sid, "message": "build"}).json()
    assert d3["result"]["ok"] is True and d3["result"]["layout"] == "hexa" and "Built: a hexa" in d3["reply"] and not d3["warnings"]
    run_id = d3["result"]["run"]["run_id"]
    assert c.get(f"/api/builds/{run_id}").status_code == 200  # the conversation's build is a stored run like any other
    got = c.get(f"/api/chat/{sid}").json()
    assert got["turns"] == 3 and len(got["transcript"]) == 6 and got["fields"]["range_km"] == 10
    assert c.delete(f"/api/chat/{sid}").status_code == 204 and c.get(f"/api/chat/{sid}").status_code == 404


def test_chat_relays_a_refusal_and_keeps_margins_to_the_user(fake_client):
    c = fake_client
    d = c.post("/api/chat", json={"message": "control radio_fpv, prop 3, payload 5 kg, wind calm, build"}).json()
    assert d["result"]["ok"] is False and d["result"]["constraint"] == "payload"
    assert d["result"]["asked"] in d["reply"] and d["result"]["possible"] in d["reply"]
    assert "margin_profile" not in d["fields"]
    d2 = c.post("/api/chat", json={"session_id": d["session_id"], "message": "payload 0.2 kg with minimal margins"}).json()
    assert d2["fields"]["margin_profile"] == "minimal"  # the user asked, so the field is set
    assert c.post("/api/chat", json={"message": ""}).status_code == 422


def test_chat_is_503_without_a_provider_and_explain_uses_the_stand_in(client, fake_client):
    r = client.post("/api/chat", json={"message": "hello"})
    assert r.status_code == 503 and "LLM_PROVIDER=fake" in r.json()["detail"]
    b = fake_client.post("/api/build", json={"control_system": "radio_fpv", "prop_size_in": 5, "wind": "calm"}).json()
    ex = fake_client.get(f"/api/builds/{b['run']['run_id']}/explain?llm=true").json()
    assert ex["source"] == "rule-based-fake" and ex["provider"] == "rule-based-fake" and "quad" in ex["text"]
    plain = fake_client.get(f"/api/builds/{b['run']['run_id']}/explain").json()
    assert plain["source"] == "template" and plain["provider"] is None
