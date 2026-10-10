"""tests_scrape: no network, no secrets (SCR-033 / TST-012). Every test here runs with sockets blocked and the gated
environment variables cleared, so a placeholder that tried to fetch or a test that depended on a key would fail loudly."""
import socket

import pytest

from rotorforge_scrape.gated import REGISTRY

_real_connect = socket.socket.connect


def _blocked(*args, **kwargs):
    raise RuntimeError("network access is blocked in tests_scrape (SCR-033); live fetches run on KRC machines, not in tests")


@pytest.fixture(autouse=True)
def no_network_no_secrets(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
    for g in REGISTRY:
        for v in g.env_vars:
            monkeypatch.delenv(v, raising=False)
    monkeypatch.delenv("ROTORFORGE_VISION_MODEL", raising=False)
    yield
