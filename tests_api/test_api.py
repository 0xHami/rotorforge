"""docs/SERVICE.md API-001 … API-017, one test per item (API-010 is struck: the workshop endpoint is WSH-013)."""
from __future__ import annotations

import os
import uuid

import pytest
from fastapi.testclient import TestClient

from rotorforge_api import Settings, create_app
from rotorforge_engine import Policy

from .conftest import UPLOAD_SOURCE, build_request, cited_by, make_settings, synthetic_catalogue

FIBRE = {"control_system": "fibre_human", "payload_kg": 3, "range_km": 10, "fibre_length_km": 10, "wind": "moderate"}


# ----------------------------------------------------------------------------- API-001 / API-017
def test_health_reports_catalogue_kind_hashes_and_freshness(client):
    h = client.get("/health").json()
    assert h["status"] == "ok" and h["catalogue_kind"] == "synthetic_fixture" and h["components"] > 50
    assert len(h["catalogue_hash"]) == 16 and len(h["policy_hash"]) == 16 and h["policy_version"] >= 1
    assert h["listing_freshness"]["newest"] == "2026-10-08"
    s = client.get("/api/stats").json()
    assert s["catalogue_kind"] == "synthetic_fixture" and s["listing_freshness"]["oldest"] and "by_category" in s


# ----------------------------------------------------------------------------- API-002
def test_settings_from_env_and_sqlite_default(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert Settings.from_env().database_url.startswith("sqlite+aiosqlite")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@h/db")
    monkeypatch.setenv("API_KEY", "k")
    s = Settings.from_env()
    assert s.database_url.startswith("postgresql+asyncpg") and s.api_key == "k"


def test_app_runs_on_postgres_when_configured(tmp_path):
    url = os.environ.get("ROTORFORGE_TEST_PG_URL")
    if not url:
        pytest.skip("ROTORFORGE_TEST_PG_URL is not set; the Postgres leg of API-002 needs a server")
    import asyncio

    from sqlalchemy import text
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import create_async_engine

    name = f"rf_api_{uuid.uuid4().hex[:10]}"

    async def _exec(sql: str) -> None:
        eng = create_async_engine(url, isolation_level="AUTOCOMMIT")
        try:
            async with eng.connect() as conn:
                await conn.execute(text(sql))
        finally:
            await eng.dispose()

    asyncio.run(_exec(f'CREATE DATABASE "{name}"'))
    try:
        s = make_settings(tmp_path, database_url=make_url(url).set(database=name).render_as_string(hide_password=False))
        with TestClient(create_app(s, catalogue=synthetic_catalogue(), policy=Policy())) as c:
            assert c.get("/health").json()["status"] == "ok"
            assert c.post("/api/build", json=build_request()).json()["ok"] is True
    finally:
        asyncio.run(_exec(f'DROP DATABASE "{name}"'))


# ----------------------------------------------------------------------------- API-003 / API-015
def test_build_is_persisted_with_run_metadata_and_read_back(client):
    r = client.post("/api/build", json=build_request())
    assert r.status_code == 200
    b = r.json()
    assert b["ok"] is True and b["layout"] == "quad"
    run = b["run"]
    assert set(run) >= {"run_id", "engine_version", "policy_hash", "catalogue_hash", "seed"}
    again = client.get(f"/api/builds/{run['run_id']}")
    assert again.status_code == 200 and again.json()["run"]["run_id"] == run["run_id"] and again.json()["performance"]["hover_min"] == b["performance"]["hover_min"]
    assert client.get("/api/builds/nope").status_code == 404
    listed = client.get("/api/builds").json()
    assert any(x["run_id"] == run["run_id"] for x in listed)
    refusal = client.post("/api/build", json=build_request(payload_kg=5, prop_size_in=3)).json()
    assert refusal["ok"] is False and refusal["constraint"] == "payload" and refusal["run"]["run_id"]
    stored = client.get(f"/api/builds/{refusal['run']['run_id']}").json()
    assert stored["ok"] is False and stored["requirement"]["payload_kg"] == 5  # the stored requirement rides along so the page can re-run it


# ----------------------------------------------------------------------------- API-004
def test_feasibility_on_partial_input(client):
    env = client.post("/api/feasibility", json={"control_system": "fibre_human", "payload_kg": 3, "fibre_length_km": 10}).json()
    assert env["max_payload_g"] and env["max_payload_g"] > 3000 and env["feasible_layouts"] and env["run"]["run_id"]
    assert env["margins"]["profile"] == "conservative" and env["margins"]["derived"]  # the panel can show the floors before a build
    single = client.post("/api/feasibility", json={"control_system": "fibre_human", "payload_kg": 3, "fibre_length_km": 10, "design_life_flights": 1, "margin_profile": "minimal"}).json()
    assert single["margins"]["profile"] == "minimal" and single["margins"]["derived"] != env["margins"]["derived"]
    empty = client.post("/api/feasibility", json={}).json()
    assert empty["missing_fields"] == ["control_system"]


# ----------------------------------------------------------------------------- API-005
def test_reevaluate_swaps_a_part(client):
    """The 7-inch 5 km build flies the 4 Ah 6S Li-ion pack behind a 65 A four-in-one ESC, sized to the mission: the 8 Ah Li-ion pack
    swaps in; the 10 Ah LiPo, whose lower resistance lets each motor draw 59.8 A at full charge (74.7 A with the 25 % headroom), is
    refused on the ESC proof, as tests/test_search_round.py's engine test states (PHY-012)."""
    b = client.post("/api/build", json=build_request(prop_size_in=7, range_km=5)).json()
    parts = {p["role"]: p["component_id"] for p in b["parts"]}
    assert (parts["battery"], parts["esc"]) == ("RF-BAT-S6S4000LI", "RF-ESC-S65x4")
    other = "RF-BAT-S6S8000LI"
    r = client.post("/api/reevaluate", json={"run_id": b["run"]["run_id"], "swaps": {"battery": other}})
    assert r.status_code == 200 and r.json()["ok"] is True
    assert next(p for p in r.json()["parts"] if p["role"] == "battery")["component_id"] == other
    assert r.json()["performance"]["hover_min"] != b["performance"]["hover_min"]
    lipo = client.post("/api/reevaluate", json={"run_id": b["run"]["run_id"], "swaps": {"battery": "RF-BAT-S6S10000"}})
    assert lipo.status_code == 200 and lipo.json()["ok"] is False and lipo.json()["constraint"] == "compatibility: Motor current to ESC"
    assert client.post("/api/reevaluate", json={"run_id": "nope", "swaps": {}}).status_code == 404
    assert client.post("/api/reevaluate", json={"run_id": b["run"]["run_id"], "swaps": {"battery": "RF-NOPE"}}).status_code == 422


# ----------------------------------------------------------------------------- API-006
def test_catalogue_endpoints_filter_and_detail(client):
    motors = client.get("/api/components?category=motor&cells=6").json()
    assert motors["total"] >= 3 and all(i["category"] == "motor" for i in motors["items"])
    props = client.get("/api/components?category=propeller&prop_in=5").json()
    assert props["total"] >= 1 and all(abs(float(i["name"].split()[1].split("x")[0]) - 5) <= 0.5 for i in props["items"] if "x" in i["name"].split()[1])
    page = client.get("/api/components?limit=5&offset=5").json()
    assert len(page["items"]) == 5 and page["offset"] == 5
    d = client.get("/api/components/RF-MOT-S2306").json()
    assert d["sourced"] and d["sources"] and d["listings"] and "component" in d and isinstance(d["findings"], list)
    assert client.get("/api/components/RF-NOPE").status_code == 404
    ls = client.get("/api/listings/RF-MOT-S2306").json()
    assert len(ls) == 2 and {l["store"] for l in ls} == {"Synthetic US Store", "Synthetic CN Store"}


# ----------------------------------------------------------------------------- API-007
def test_the_policy_reads_as_json_with_its_value_sources(client):
    """GET /api/policy returns every value as JSON, the record of where a value was read included: esc_resistance_by_class's source
    is eCalc under private use, read on the calculator (PHY-012)."""
    r = client.get("/api/policy")
    assert r.status_code == 200
    rows = {d["name"]: d for d in r.json()["describe"]}
    vs = rows["value_sources"]["value"]["esc_resistance_by_class"]
    assert (vs["source"]["licence"], vs["source"]["publisher"], vs["derivation"], vs["read_on"]) == ("private_use", "eCalc", "read_calculator", "2026-11-07")
    assert r.json()["values"]["value_sources"] == rows["value_sources"]["value"] and rows["thrust_derate"]["value"] == r.json()["values"]["thrust_derate"]


def test_policy_put_creates_a_version_the_engine_uses(client):
    p0 = client.get("/api/policy").json()
    v0 = p0["version"]
    stale = client.put("/api/policy", json={"policy": {"thrust_derate": 0.75}, "change": "x", "expected_version": v0 - 1})
    assert stale.status_code == 409
    bad = client.put("/api/policy", json={"policy": {"thrust_derate": "lots"}, "change": "x"})
    assert bad.status_code == 422
    ok = client.put("/api/policy", json={"policy": {"thrust_derate": 0.75}, "change": "test raise", "who": "tester", "expected_version": v0})
    assert ok.status_code == 200 and ok.json()["version"] == v0 + 1 and ok.json()["values"]["thrust_derate"] == 0.75
    hist = client.get("/api/policy/history").json()
    assert len(hist) >= 2 and hist[-1]["version"] == v0 + 1 and hist[-1]["created_by"] == "tester"
    b = client.post("/api/build", json=build_request()).json()
    assert b["margins"]["defaults"]["thrust_derate"] == 0.75 and b["run"]["policy_hash"] == ok.json()["hash"]
    same = client.put("/api/policy", json={"policy": {"thrust_derate": 0.75}, "change": "no-op"})
    assert same.json()["version"] == v0 + 1  # nothing changed: no new version
    client.put("/api/policy", json={"policy": {"thrust_derate": 0.70}, "change": "restore", "who": "tester"})


# ----------------------------------------------------------------------------- API-008
def test_profiles_seeded_and_crud(client):
    names = [p["name"] for p in client.get("/api/profiles").json()]
    assert len(names) >= 6 and any("fibre" in n.lower() for n in names)
    r = client.post("/api/profiles", json={"name": "my 7 inch", "requirement": {"control_system": "radio_fpv", "prop_size_in": 7}}, headers={"X-User": "hamy"})
    assert r.status_code == 201 and r.json()["owner"] == "hamy"
    assert client.get("/api/profiles/my 7 inch", headers={"X-User": "hamy"}).status_code == 200
    assert client.post("/api/profiles", json={"name": "bad", "requirement": {"payload_kg": -1}}).status_code == 422
    assert client.delete("/api/profiles/my 7 inch", headers={"X-User": "hamy"}).json()["deleted"] == "my 7 inch"
    assert client.delete(f"/api/profiles/{names[0]}").status_code == 404  # shared profiles stay


# ----------------------------------------------------------------------------- API-009
def test_outputs_endpoints(client):
    b = client.post("/api/build", json=FIBRE).json()
    rid = b["run"]["run_id"]
    bom = client.get(f"/api/builds/{rid}/bom?quantity=3&prop_sets=1").json()
    assert bom["totals"]["quantity"] == 3 and any(l["role"] == "battery" and l["total_units"] >= 3 for l in bom["lines"])
    fw = client.get(f"/api/builds/{rid}/firmware").json()
    assert fw["firmware"] == "ardupilot" and fw["ardupilot"]["FRAME_CLASS"] == 2 and fw["bench_steps"]
    wiring = client.get(f"/api/builds/{rid}/wiring").json()
    assert wiring and wiring[0]["gauge"].endswith("AWG")
    md = client.get(f"/api/builds/{rid}/guide")
    assert md.status_code == 200 and md.text.startswith("# Rotorforge build guide") and "## 8." in md.text
    html = client.get(f"/api/builds/{rid}/guide?format=html")
    assert html.status_code == 200 and "<table>" in html.text and "Synthetic test catalogue" in html.text
    scene = client.get(f"/api/builds/{rid}/visual.json").json()
    assert scene["rotors"] == 6 and any(o["id"] == "spool" for o in scene["objects"])
    page = client.get(f"/api/builds/{rid}/visual.html")
    assert page.status_code == 200 and "THREE" in page.text
    ex = client.get(f"/api/builds/{rid}/explain?llm=true").json()
    assert ex["source"] == "template" and "Confidence" in ex["text"] and ex["note"]
    refusal = client.post("/api/build", json=build_request(payload_kg=5, prop_size_in=3)).json()
    assert client.get(f"/api/builds/{refusal['run']['run_id']}/bom").status_code == 409


# ----------------------------------------------------------------------------- API-011
def test_ingest_upload_held_and_promote(client, app):
    """A record whose every field cites a test-only maker's source is accepted and promoted, one without provenance is held, one that
    names no part is rejected; one that cites the synthetic test fixture's source is rejected and the fixture's source is never stored
    (CAT-052)."""
    cat = app.state.cat
    motor = cat.get("RF-MOT-S2306")
    good = cited_by(motor.model_dump(mode="json"), UPLOAD_SOURCE.id)
    good.update({"id": "RF-MOT-UPLOADED1", "mpn": "UPLOAD-1", "name": "uploaded test motor"})
    bad = {k: v for k, v in good.items() if k != "provenance"}
    bad.update({"id": "RF-MOT-UPLOADED2", "mpn": "UPLOAD-2", "provenance": {}})
    fixture = motor.model_dump(mode="json") | {"id": "RF-MOT-UPLOADED3", "mpn": "UPLOAD-3", "name": "uploaded fixture motor"}
    sources = [UPLOAD_SOURCE.model_dump(mode="json"), cat.sources["src-synthetic-fixture"].model_dump(mode="json")]
    r = client.post("/api/ingest/candidates", json={"sources": sources, "components": [good, bad, fixture, {"category": "motor"}]})
    assert r.status_code == 201
    rep = r.json()
    assert rep["accepted"] == 1 and rep["held"] == 1 and rep["rejected"] == 2 and rep["refused_sources"] == ["src-synthetic-fixture"]
    assert {"id": "RF-MOT-UPLOADED3", "state": "rejected",
            "reason": "cites the synthetic test fixture's source src-synthetic-fixture: test data is never promoted"} in rep["items"]
    held = client.get("/api/ingest/held").json()
    assert any(h["component_id"] == "RF-MOT-UPLOADED2" for h in held) and not any(h["component_id"] == "RF-MOT-UPLOADED3" for h in held)
    pr = client.post("/api/ingest/promote").json()
    assert pr["added_to_live_catalogue"] >= 1
    assert client.get("/api/components/RF-MOT-UPLOADED1").status_code == 200 and client.get("/api/components/RF-MOT-UPLOADED3").status_code == 404
    assert client.get("/health").json()["catalogue_hash"] == pr["catalogue_hash"]


# ----------------------------------------------------------------------------- API-012
def test_ws_live_last_message_wins(client):
    with client.websocket_connect("/ws/live") as ws:
        for seq in range(1, 5):
            ws.send_json({"type": "fields", "seq": seq, "fields": {"control_system": "radio_fpv", "prop_size_in": 3, "payload_kg": 5, "wind": "calm"}})
        ws.send_json({"type": "fields", "seq": 5, "fields": {"control_system": "radio_fpv", "prop_size_in": 5, "wind": "calm"}})
        results = []
        for _ in range(40):
            m = ws.receive_json()
            assert m["seq"] <= 5
            if m["type"] == "result":
                results.append(m)
                if m["seq"] == 5:
                    break
        assert results and results[-1]["seq"] == 5 and results[-1]["data"]["ok"] is True
        ws.send_json({"type": "fields", "seq": 6, "fields": {"control_system": "radio_fpv", "payload_kg": -3}})
        assert ws.receive_json()["type"] == "invalid"
        ws.send_json({"type": "fields", "seq": 7, "fields": {"control_system": "fibre_human", "payload_kg": 3, "range_km": 8}})
        env = ws.receive_json()
        assert env["type"] == "feasibility" and env["data"]["missing_fields"] == ["fibre_length_km"]


# ----------------------------------------------------------------------------- API-013
def test_openapi_and_mode3_tools_come_from_the_same_schema(client):
    spec = client.get("/openapi.json").json()
    req = spec["components"]["schemas"]["RequirementSet"]
    assert "payload_kg" in req["properties"] and req["properties"]["payload_kg"]["description"]
    tools = client.get("/api/tools").json()["tools"]
    names = {t["name"] for t in tools}
    assert {"get_requirement_schema", "set_fields", "feasibility", "build", "explain_build", "list_profiles", "load_profile"} <= names
    set_fields = next(t for t in tools if t["name"] == "set_fields")
    assert set_fields["input_schema"]["properties"]["payload_kg"]["description"] == req["properties"]["payload_kg"]["description"]


# ----------------------------------------------------------------------------- API-014
def test_api_key_gate(tmp_path):
    with TestClient(create_app(make_settings(tmp_path, api_key="secret"), catalogue=synthetic_catalogue(), policy=Policy())) as c:
        assert c.get("/health").status_code == 200  # health is open
        assert c.get("/api/stats").status_code == 401
        assert c.get("/api/stats", headers={"X-API-Key": "secret"}).status_code == 200
        with pytest.raises(Exception):
            with c.websocket_connect("/ws/live") as ws:
                ws.receive_json()
        with c.websocket_connect("/ws/live?api_key=secret") as ws:
            ws.send_json({"type": "fields", "seq": 1, "fields": {}})
            assert ws.receive_json()["type"] == "feasibility"


# ----------------------------------------------------------------------------- API-016
def test_margins_endpoint_presets_and_profile_builds(client):
    m = client.get("/api/policy/margins").json()
    assert set(m["profiles"]) == {"conservative", "standard", "minimal"} and m["hard_floor_twr"] == 1.15
    adj = {a["key"]: a for a in m["user_adjustable"]}
    assert adj["thrust_derate"]["min"] == 0.5 and adj["thrust_derate"]["meaning"] and adj["twr_at_voltage"]["choices"] == ["nominal", "full"]
    b = client.post("/api/build", json=dict(FIBRE, margin_profile="minimal")).json()
    assert b["ok"] and b["margins"]["profile"] == "minimal"
    bad = client.post("/api/build", json=dict(build_request(), margin_overrides={"min_twr_calm": 1.0}))
    assert bad.status_code == 200 and bad.json()["ok"] is False and bad.json()["constraint"] == "inputs"
    assert client.post("/api/margin-presets", json={"name": "bench", "profile": "minimal", "overrides": {"thrust_derate": 0.95}}, headers={"X-User": "hamy"}).status_code == 201
    assert client.post("/api/margin-presets", json={"name": "bad", "profile": "minimal", "overrides": {"min_twr_calm": 0.5}}).status_code == 422
    presets = client.get("/api/margin-presets", headers={"X-User": "hamy"}).json()
    assert any(p["name"] == "bench" and p["overrides"] == {"thrust_derate": 0.95} for p in presets)
    assert client.delete("/api/margin-presets/bench", headers={"X-User": "hamy"}).json()["deleted"] == "bench"


# ----------------------------------------------------------------------------- pages (placeholder until rotorforge_web exists)
def test_pages_render_without_a_catalogue_status_line(client):
    """The pages carry no catalogue status line (owner's instruction, 2026-10-10): the catalogue state is /health and the docs."""
    for path in ("/", "/build", "/catalogue", "/designs", "/admin/policy"):
        r = client.get(path)
        assert r.status_code == 200 and "catalogue-banner" not in r.text and "SYNTHETIC FIXTURE" not in r.text


def test_a_motor_that_states_only_its_largest_propeller_matches_a_size_up_to_it():
    """E1 of review 4 in the catalogue filter: a motor whose page states its largest propeller alone (constructed: the synthetic
    RF-MOT-S2306 with no prop_min_in and prop_max_in 8) matches a propeller size up to it, never above."""
    from rotorforge_api.routes.catalogue import _matches

    motor = synthetic_catalogue().get("RF-MOT-S2306").model_copy(update={"prop_min_in": None, "prop_max_in": 8.0})
    assert _matches(motor, "motor", None, None, 5.0) and _matches(motor, "motor", None, None, 7.0)
    assert not _matches(motor, "motor", None, None, 9.0)
