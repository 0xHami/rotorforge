import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))

from synthetic_catalogue import synthetic_catalogue  # noqa: E402

from rotorforge_engine import Engine, Policy  # noqa: E402


@pytest.fixture(scope="session")
def cat():
    return synthetic_catalogue()


@pytest.fixture(scope="session")
def policy():
    return Policy()


@pytest.fixture(scope="session")
def engine(cat, policy):
    return Engine(cat, policy)
