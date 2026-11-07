"""tests_scrape: no network, no secrets (SCR-033 / TST-012). Every test here runs with sockets blocked and the gated environment
variables cleared, so a placeholder that tried to fetch or a test that depended on a key would fail loudly. Tests marked
`live` are the exception: they run only with `pytest tests_scrape --live` on a KRC machine, with the network restored, and
make a handful of polite requests to hosts the register permits."""
import socket
from pathlib import Path

import pytest

from rotorforge_scrape.gated import REGISTRY

FIXTURES = Path(__file__).parent / "fixtures"
_real_connect = socket.socket.connect
_real_create_connection = socket.create_connection


def _blocked(*args, **kwargs):
    raise RuntimeError("network access is blocked in tests_scrape (SCR-033); live fetches run on KRC machines, not in tests")


def pytest_addoption(parser):
    parser.addoption("--live", action="store_true", default=False, help="run the live acquisition smoke tests (network, KRC machine only)")


def pytest_configure(config):
    config.addinivalue_line("markers", "live: needs the network and a permitted host; runs only with --live")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--live"):
        return
    skip = pytest.mark.skip(reason="live acquisition test; run with --live on a KRC machine")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def no_network_no_secrets(request, monkeypatch):
    if "live" not in request.keywords:
        monkeypatch.setattr(socket.socket, "connect", _blocked)
        monkeypatch.setattr(socket, "create_connection", _blocked)
    for g in REGISTRY:
        for v in g.env_vars:
            monkeypatch.delenv(v, raising=False)
    monkeypatch.delenv("ROTORFORGE_IMAGE_TABLE_MODEL", raising=False)
    yield


@pytest.fixture
def fixtures() -> Path:
    return FIXTURES


def read_fixture(*parts: str) -> bytes:
    return FIXTURES.joinpath(*parts).read_bytes()
