"""The gated-source register: closed gates refuse with the owner's steps, open gates reach the placeholder, pure helpers work now."""
import importlib
import re
import socket
from pathlib import Path

import pytest

from rotorforge_engine.catalog.access import AccessDenied
from rotorforge_engine.schema import CostClass, Licence
from rotorforge_scrape.gated import REGISTRY, GatedSourceError, aliexpress, amazon, anthropic_vision, blocked_items, ecalc, get, mqtb, require, status, tyto
from rotorforge_scrape.gated.__main__ import main as gated_main

ROOT = Path(__file__).parents[1]
DOC = ROOT / "docs" / "18_GATED_SOURCES.md"


def test_network_is_blocked_here():
    with pytest.raises(RuntimeError, match="blocked"):
        socket.create_connection(("example.com", 80), timeout=1)


def test_registry_is_consistent_with_schema_and_modules():
    keys = [g.key for g in REGISTRY]
    assert len(keys) == len(set(keys)) and len(keys) >= 6
    for g in REGISTRY:
        CostClass(g.cost_class)
        Licence(g.licence)
        assert g.gate in ("membership", "api_key", "affiliate_api", "account", "permission")
        assert g.env_vars and g.manual_steps and g.blocked_items and g.plan and g.gives
        assert not re.search(r"\$\s?\d|\d\s?(USD|EUR|CHF)", g.plan), "no prices in code: the owner reads them on the publisher's page"
        importlib.import_module(f"rotorforge_scrape.gated.{g.module}")
        for item in g.blocked_items:
            assert re.fullmatch(r"(SCR|CAT|PHY)-\d{3}", item)


def test_every_blocked_item_and_every_source_is_in_doc_18():
    text = DOC.read_text()
    for g in REGISTRY:
        assert g.key in text, g.key
        for item in g.blocked_items:
            assert item in text, f"{item} ({g.key}) is not in docs/18"
        for v in g.env_vars:
            assert v in text, f"{v} ({g.key}) is not in docs/18"


def test_all_gates_closed_without_env_and_status_says_so():
    rows = status()
    assert all(not r["configured"] for r in rows) and all(r["missing_env"] for r in rows)
    blocked = blocked_items()
    assert {"CAT-013", "PHY-004", "CAT-012", "SCR-024", "SCR-016", "CAT-015"} <= set(blocked) and "SCR-017" not in blocked  # the reader is built; its live run is CAT-013
    assert blocked["SCR-024"] == ["amazon_paapi", "keepa", "aliexpress"] and blocked["SCR-016"] == ["tyto", "mqtb"]


def test_require_names_the_plan_the_steps_and_the_missing_variables():
    with pytest.raises(GatedSourceError) as e:
        require("ecalc")
    msg = str(e.value)
    assert "membership" in msg and "ECALC_USER" in msg and "CAT-013" in msg and "docs/18" in msg and "1." in msg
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
                     (tyto.read_motor_tests, (tmp_path / "t.json",)), (mqtb.fetch_motor_tests, (tmp_path / "m.json",)),
                     (amazon.fetch_listing, ("B000TEST", "RF-MOT-X")), (anthropic_vision.transcribe, (tmp_path / "x.png",))):
        with pytest.raises(GatedSourceError):
            fn(*args)
    assert "or, without the sales rule" in str(pytest.raises(GatedSourceError, amazon.route).value)
    # with the variables set, each placeholder stops at NotImplementedError carrying the checklist id
    open_env = {v: "x" for g in REGISTRY for v in g.env_vars}
    with pytest.raises(RuntimeError, match="headed"):  # the reader is built (SCR-017): with the gate open it asks for a headed first login, never starts headless
        ecalc.read_motor_database(tmp_path / "e.json", env=open_env, headed=False, manufacturers=["KDE Direct"])
    with pytest.raises(NotImplementedError, match="CAT-013"):
        ecalc.read_battery_database(tmp_path / "b.json", env=open_env)
    with pytest.raises(NotImplementedError, match="SCR-024"):
        aliexpress.fetch_listing("1", "RF-MOT-X", env=open_env)
    assert amazon.route(open_env) == "paapi" and amazon.route({"KEEPA_API_KEY": "k"}) == "keepa"
    with pytest.raises(NotImplementedError, match="keepa"):
        amazon.fetch_listing("B000TEST", "RF-MOT-X", env={"KEEPA_API_KEY": "k"})
    # both bench databases are 'silent' in the register, so with credentials the placeholder itself is reached
    with pytest.raises(NotImplementedError, match="SCR-016"):
        tyto.read_motor_tests(tmp_path / "t.json", env=open_env)
    with pytest.raises(NotImplementedError, match="SCR-016"):
        mqtb.fetch_motor_tests(tmp_path / "m.json", env=open_env)
    # and the register still stops them if a row is set back to unknown
    monkeypatch.setattr("rotorforge_scrape.gated.tyto.check_access", lambda url: (_ for _ in ()).throw(AccessDenied("terms unknown")))
    with pytest.raises(AccessDenied):
        tyto.read_motor_tests(tmp_path / "t.json", env=open_env)


def test_env_example_lists_every_gated_variable_without_values():
    text = (ROOT / ".env.example").read_text()
    for g in REGISTRY:
        for v in g.env_vars:
            assert re.search(rf"^#?\s*{v}=\s*$", text, re.M), f"{v} missing from .env.example or carries a value"


def test_example_amazon_listing_is_labelled_and_valid():
    l = amazon.example_listing("B000TEST", "RF-MOT-X", 19.99)
    assert l.store.startswith("Amazon US") and "example" in l.store and l.url.endswith("B000TEST") and l.ships_to_us


def test_vision_agreement_is_pure_and_scores_cells():
    parsed = [{"voltage_v": 22.2, "prop_diameter_in": 5.1, "prop_pitch_in": 4.6, "prop_blades": 3,
               "points": [{"throttle_pct": 50, "thrust_g": 600, "current_a": 10.0, "power_w": 222, "rpm": 16000},
                          {"throttle_pct": 100, "thrust_g": 1500, "current_a": 35.0, "power_w": 777, "rpm": 25000}]}]
    good = [{"voltage_v": 22.2, "prop_diameter_in": 5.1, "prop_pitch_in": 4.6, "prop_blades": 3,
             "points": [{"throttle_pct": 50, "thrust_g": 601, "current_a": 10.1, "power_w": 222, "rpm": 16000},
                        {"throttle_pct": 100, "thrust_g": 1500, "current_a": 35.0, "power_w": 777, "rpm": 25100}]}]
    a = anthropic_vision.agreement(good, parsed)
    assert a["cells"] == 8 and a["agree"] == 8 and a["passes"] and not a["disagreements"]
    bad = [{**good[0], "points": [{**good[0]["points"][0], "thrust_g": 660}, good[0]["points"][1]]}]
    b = anthropic_vision.agreement(bad, parsed)
    assert b["agree"] == 7 and not b["passes"] and b["disagreements"][0]["field"] == "thrust_g"
    other = [{**good[0], "voltage_v": 16.8}]
    c = anthropic_vision.agreement(other, parsed)
    assert c["cells"] == 0 and c["fraction"] is None and not c["passes"] and c["unmatched_tables"]
    assert anthropic_vision.model_name({}) == "claude-sonnet-5-5" and anthropic_vision.model_name({"ROTORFORGE_VISION_MODEL": "m"}) == "m"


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
