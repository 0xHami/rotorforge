"""The gated-source register: closed gates refuse with the owner's steps, open gates reach the placeholder, pure helpers work now."""
import importlib
import re
import socket
from pathlib import Path

import pytest

from rotorforge_engine.schema import CostClass, Licence
from rotorforge_scrape.gated import REGISTRY, GatedSourceError, aliexpress, amazon, anthropic_api, blocked_items, ecalc, get, require, status
from rotorforge_scrape.gated.__main__ import main as gated_main

ROOT = Path(__file__).parents[1]
DOC = ROOT / "docs" / "SOURCES.md"


def test_network_is_blocked_here():
    with pytest.raises(RuntimeError, match="blocked"):
        socket.create_connection(("example.com", 80), timeout=1)


def test_registry_is_consistent_with_schema_and_modules():
    keys = [g.key for g in REGISTRY]
    assert len(keys) == len(set(keys)) and set(keys) == {"ecalc", "anthropic_api", "keepa", "aliexpress"}  # money, keys and reviewed registrations only
    for g in REGISTRY:
        CostClass(g.cost_class)
        Licence(g.licence)
        assert g.gate in ("membership", "api_key", "affiliate_api", "account", "permission")
        assert g.env_vars and g.manual_steps and g.plan and g.gives
        assert not re.search(r"\$\s?\d|\d\s?(USD|EUR|CHF)", g.plan), "no prices in code: the owner reads them on the publisher's page"
        importlib.import_module(f"rotorforge_scrape.gated.{g.module}")
        for item in g.blocked_items:
            assert re.fullmatch(r"(SCR|CAT|PHY)-\d{3}", item)


def test_every_blocked_item_and_every_source_is_in_the_sources_doc():
    text = DOC.read_text()
    for g in REGISTRY:
        assert g.key in text, g.key
        for item in g.blocked_items:
            assert item in text, f"{item} ({g.key}) is not in docs/SOURCES.md"
        for v in g.env_vars:
            assert v in text, f"{v} ({g.key}) is not in docs/SOURCES.md"


def test_all_gates_closed_without_env_and_status_says_so():
    rows = status()
    assert all(not r["configured"] for r in rows) and all(r["missing_env"] for r in rows)
    blocked = blocked_items()
    assert {"CAT-013", "PHY-004", "SCR-024"} <= set(blocked) and "SCR-017" not in blocked and "CAT-012" not in blocked  # the reader is built (its live run is CAT-013); the image route is validated
    assert blocked["SCR-024"] == ["keepa", "aliexpress"] and "SCR-016" not in blocked  # miniquadtestbench is ungated (2026-11-06); PA-API 5 is gone


def test_require_names_the_plan_the_steps_and_the_missing_variables():
    with pytest.raises(GatedSourceError) as e:
        require("ecalc")
    msg = str(e.value)
    assert "membership" in msg and "ECALC_USER" in msg and "CAT-013" in msg and "docs/SOURCES.md" in msg and "1." in msg
    with pytest.raises(KeyError):
        get("nope")


def test_gate_opens_with_env_and_configured_is_pure(monkeypatch):
    env = {"ECALC_USER": "a", "ECALC_PASSWORD": "b"}
    assert require("ecalc", env).key == "ecalc" and not get("ecalc").configured()
    monkeypatch.setenv("ECALC_USER", "a")
    monkeypatch.setenv("ECALC_PASSWORD", "b")
    assert get("ecalc").configured() and "ecalc" not in {k for ks in blocked_items().values() for k in ks}


def test_placeholders_refuse_closed_gates_and_name_their_item_when_open(tmp_path, monkeypatch):
    for fn, args in ((ecalc.read_motor_database, (tmp_path / "e.json",)), (ecalc.read_battery_database, (tmp_path / "b.json",)),
                     (aliexpress.fetch_listing, ("100500", "RF-MOT-X")), (aliexpress.search_products, ("motor",)),
                     (amazon.fetch_listing, ("B000TEST", "RF-MOT-X")), (anthropic_api.transcribe, (tmp_path / "x.png",))):
        with pytest.raises(GatedSourceError):
            fn(*args)
    assert "KEEPA_API_KEY" in str(pytest.raises(GatedSourceError, amazon.route).value)
    # with the variables set, each placeholder stops at NotImplementedError carrying the checklist id
    open_env = {v: "x" for g in REGISTRY for v in g.env_vars}
    # the eCalc reader is built (SCR-017, CAT-013): with the gate open it logs in headless through the browser, which a test never
    # starts (no network, SCR-033; a CI runner has no Chromium either): the session class is replaced, so reaching it proves the gate
    # opened; the login flow itself is proven on a fake page in tests_scrape/test_ecalc_port.py
    class _NoBrowser:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("a test never starts a browser: the gate opened and the reader reached the browser start")

    monkeypatch.setattr("rotorforge_scrape.browser.UCSession", _NoBrowser)
    with pytest.raises(RuntimeError, match="never starts a browser"):
        ecalc.read_motor_database(tmp_path / "e.json", env=open_env, headed=False, manufacturers=["KDE Direct"])
    with pytest.raises(RuntimeError, match="never starts a browser"):
        ecalc.read_battery_database(tmp_path / "b.json", env=open_env, brands=["Samsung"])
    with pytest.raises(NotImplementedError, match="SCR-024"):
        aliexpress.fetch_listing("1", "RF-MOT-X", env=open_env)
    assert amazon.route(open_env) == "keepa" and amazon.route({"KEEPA_API_KEY": "k"}) == "keepa"
    with pytest.raises(NotImplementedError, match="keepa"):
        amazon.fetch_listing("B000TEST", "RF-MOT-X", env={"KEEPA_API_KEY": "k"})


def test_env_example_lists_every_gated_variable_without_values():
    text = (ROOT / ".env.example").read_text()
    for g in REGISTRY:
        for v in g.env_vars:
            assert re.search(rf"^#?\s*{v}=\s*$", text, re.M), f"{v} missing from .env.example or carries a value"


def test_example_amazon_listing_is_labelled_and_valid():
    l = amazon.example_listing("B000TEST", "RF-MOT-X", 19.99)
    assert l.store.startswith("Amazon US") and "example" in l.store and l.url.endswith("B000TEST") and l.ships_to_us


def test_image_agreement_is_pure_and_scores_cells():
    parsed = [{"voltage_v": 22.2, "prop_diameter_in": 5.1, "prop_pitch_in": 4.6, "prop_blades": 3,
               "points": [{"throttle_pct": 50, "thrust_g": 600, "current_a": 10.0, "power_w": 222, "rpm": 16000},
                          {"throttle_pct": 100, "thrust_g": 1500, "current_a": 35.0, "power_w": 777, "rpm": 25000}]}]
    good = [{"voltage_v": 22.2, "prop_diameter_in": 5.1, "prop_pitch_in": 4.6, "prop_blades": 3,
             "points": [{"throttle_pct": 50, "thrust_g": 601, "current_a": 10.1, "power_w": 222, "rpm": 16000},
                        {"throttle_pct": 100, "thrust_g": 1500, "current_a": 35.0, "power_w": 777, "rpm": 25100}]}]
    a = anthropic_api.agreement(good, parsed)
    assert a["cells"] == 8 and a["agree"] == 8 and a["passes"] and not a["disagreements"]
    bad = [{**good[0], "points": [{**good[0]["points"][0], "thrust_g": 660}, good[0]["points"][1]]}]
    b = anthropic_api.agreement(bad, parsed)
    assert b["agree"] == 7 and not b["passes"] and b["disagreements"][0]["field"] == "thrust_g"
    other = [{**good[0], "voltage_v": 16.8}]
    c = anthropic_api.agreement(other, parsed)
    assert c["cells"] == 0 and c["fraction"] is None and not c["passes"] and c["unmatched_tables"]
    assert anthropic_api.model_name({}) == "claude-sonnet-5-5" and anthropic_api.model_name({"ROTORFORGE_IMAGE_TABLE_MODEL": "m"}) == "m"
    # a parsed HTML table with a voltage column per row is split by the parser at every sag of the supply (T-Motor); the picture is one table:
    # tables pair on the propeller and a voltage within 10 percent, points on the throttle, nearest voltage first; voltage_v is a cell too
    sag = [{"voltage_v": 48.0, "prop_diameter_in": 20, "prop_pitch_in": 6, "prop_blades": 2, "points": [{"throttle_pct": 40, "voltage_v": 48.0, "thrust_g": 1414, "current_a": 2.7}]},
           {"voltage_v": 47.9, "prop_diameter_in": 20, "prop_pitch_in": 6, "prop_blades": 2, "points": [{"throttle_pct": 50, "voltage_v": 47.9, "thrust_g": 1957, "current_a": 4.3}]},
           {"voltage_v": 24.0, "prop_diameter_in": 20, "prop_pitch_in": 6, "prop_blades": 2, "points": [{"throttle_pct": 50, "voltage_v": 23.9, "thrust_g": 900, "current_a": 4.0}]}]
    picture = [{"voltage_v": 48, "prop_diameter_in": 20, "prop_pitch_in": 6, "prop_blades": 2,
                "points": [{"throttle_pct": 40, "voltage_v": 47.96, "thrust_g": 1414, "current_a": 2.7}, {"throttle_pct": 50, "voltage_v": 47.9, "thrust_g": 1957, "current_a": 4.3},
                           {"throttle_pct": 60, "thrust_g": 2540}]}]
    s = anthropic_api.agreement(picture, sag)
    assert s["cells"] == 6 and s["agree"] == 6 and s["passes"] and s["unmatched_points"] == 1 and not s["unmatched_tables"]
    worst = anthropic_api.agreement([{**picture[0], "points": [{"throttle_pct": 50, "thrust_g": 1975, "current_a": 4.6}]}], sag)  # 0.9 % agrees, 7 % does not
    assert worst["cells"] == 2 and worst["agree"] == 1 and worst["disagreements"][0]["parsed"] == 4.3 and 0.06 < worst["disagreements"][0]["rel"] < 0.08
    # the harness with an injected transcriber (the gate stays closed): the report names the tables on both sides
    rep = anthropic_api.validation_run([("/x/picture.jpg", sag)], transcriber=lambda p: {"tables": [{"voltage_v": 48, "prop": "P20x6", "points": picture[0]["points"]}]})
    assert rep["passes"] and rep["cells"] == 6 and rep["images"][0]["transcribed_tables"] == [(48.0, 20.0, 6.0, 2)] and rep["images"][0]["parsed_tables"] == [(20.0, 6.0, 2)]


def test_ecalc_cross_check_is_pure():
    ours = [{"setup": "5in-4S", "hover_current_a": 10.0, "flight_time_min": 8.0}, {"setup": "7in-6S", "hover_current_a": 6.0, "flight_time_min": 20.0}]
    theirs = [{"setup": "5in-4S", "hover_current_a": 10.5, "flight_time_min": 7.5}, {"setup": "7in-6S", "hover_current_a": 8.0, "flight_time_min": 19.0}]
    r = ecalc.compare_predictions(ours, theirs)
    assert r["n"] == 4 and r["matched_setups"] == 2 and r["within_tolerance"] == 0.75 and r["worst"][0]["field"] == "hover_current_a"
    assert ecalc.compare_predictions([], theirs)["within_tolerance"] is None


def test_status_cli_prints_every_gate(capsys):
    assert gated_main(["status"]) == 0
    out = capsys.readouterr().out
    for g in REGISTRY:
        assert g.key in out
    assert "0 of" in out and "closed" in out
    assert gated_main(["steps", "ecalc"]) == 0 and "ECALC_PASSWORD" in capsys.readouterr().out
