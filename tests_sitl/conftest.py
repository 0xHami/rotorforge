"""tests_sitl fixtures (docs/SERVICE.md).

* ``engine`` / ``builds``: the synthetic fixture catalogue and the three builds the SITL work is tested on —
  the autonomous Model 3 platform (ArduPilot quad, no GPS), the fibre cargo hexa (ArduPilot) and the 5-inch
  trainer (Betaflight).
* ``sitl`` marker: tests that need Docker and the ``rotorforge-sitl`` image (``make sitl``). They are skipped with
  the reason when either is missing; unit tests always run. Nothing in this suite opens the network.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))

from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine.outputs.firmware import ardupilot_params, betaflight_cli

REQUESTS: dict[str, dict] = {
    "autonomous": {"control_system": "autonomous_onboard", "payload_kg": 0, "range_km": 1, "endurance_min": 15, "wind": "moderate"},
    "fibre_hexa": {"control_system": "fibre_human", "payload_kg": 3, "range_km": 10, "fibre_length_km": 10, "wind": "moderate"},
    "trainer": {"control_system": "radio_fpv", "prop_size_in": 5, "wind": "calm"},
}
FIRMWARE_FIXTURES = ROOT / "tests" / "fixtures" / "ingest" / "firmware"


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "sitl: needs Docker and the rotorforge-sitl image (make sitl); skipped with the reason otherwise")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    sitl_items = [it for it in items if it.get_closest_marker("sitl") is not None]
    if not sitl_items:
        return
    from rotorforge_sitl.harness.runner import DEFAULT_IMAGE, image_available

    if os.environ.get("ROTORFORGE_SKIP_SITL"):
        ok, why = False, "ROTORFORGE_SKIP_SITL is set"
    else:
        ok, why = image_available(DEFAULT_IMAGE)
    if not ok:
        marker = pytest.mark.skip(reason=f"SITL unavailable: {why}")
        for it in sitl_items:
            it.add_marker(marker)


@pytest.fixture(scope="session")
def engine() -> Engine:
    return Engine(synthetic_catalogue(), Policy())


@pytest.fixture(scope="session")
def builds(engine: Engine) -> dict[str, tuple]:
    out = {}
    for name, kw in REQUESTS.items():
        req = RequirementSet(**kw)
        b = engine.build(req)
        assert hasattr(b, "performance"), f"{name}: the engine refused the fixture request: {b}"
        out[name] = (b, req)
    return out


@pytest.fixture(scope="session")
def autonomous(builds):
    return builds["autonomous"]


@pytest.fixture(scope="session")
def fibre_hexa(builds):
    return builds["fibre_hexa"]


@pytest.fixture(scope="session")
def trainer(builds):
    return builds["trainer"]


@pytest.fixture(scope="session")
def autonomous_params(autonomous) -> dict:
    return ardupilot_params(*autonomous)


@pytest.fixture(scope="session")
def hexa_params(fibre_hexa) -> dict:
    return ardupilot_params(*fibre_hexa)


@pytest.fixture(scope="session")
def trainer_cli(trainer, engine: Engine) -> list[str]:
    return betaflight_cli(*trainer, engine.cat)  # the catalogue names the receiver's output protocol (serialrx_provider)


@pytest.fixture(scope="session")
def target_configs() -> dict[str, str]:
    return {p.stem: p.read_text() for p in sorted(FIRMWARE_FIXTURES.glob("*.config"))}
