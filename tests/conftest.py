import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))

from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Engine, Policy


@pytest.fixture(scope="session")
def cat():
    return synthetic_catalogue()


@pytest.fixture(scope="session")
def policy():
    return Policy()


@pytest.fixture(scope="session")
def engine(cat, policy):
    return Engine(cat, policy)


def pytest_addoption(parser):
    parser.addoption("--update-golden", action="store_true", default=False,
                     help="rewrite tests/golden/*.json from the current results (TST-006): the explicit approval step for a changed result")
