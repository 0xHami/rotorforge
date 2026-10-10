"""tests_llm: the Mode 3 layer without any API call. Sockets are blocked so a test can never reach Anthropic by accident."""
from __future__ import annotations

import json
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))

from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Engine, Policy


def _blocked(*args, **kwargs):
    raise RuntimeError("network access is blocked in tests_llm: the model is scripted or rule-based here, never called")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_ENABLED", raising=False)


@pytest.fixture(scope="session")
def engine() -> Engine:
    return Engine(synthetic_catalogue(), Policy())


@pytest.fixture(scope="session")
def profiles() -> list[dict]:
    out = []
    for f in sorted((ROOT / "catalog_data" / "profiles").glob("*.json")):
        d = json.loads(f.read_text())
        out.append({"name": d.get("name", f.stem), "requirement": d.get("requirement", d)})
    return out
