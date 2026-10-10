"""ENG-103 / TST-003: a build on a 2,000-part synthetic catalogue stays fast.

Measured on the development machine on 2026-10-09: 0.17-0.34 s pinned, 0.8-0.9 s unpinned (target < 1 s).
The assertion allows 1.5 s so a slower CI runner does not fail the suite for the wrong reason.
"""
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from large_catalogue import large_catalogue  # noqa: E402

from rotorforge_engine import Engine, Policy, RequirementSet  # noqa: E402
from rotorforge_engine.schema import Build, Refusal  # noqa: E402

REQUESTS = {
    "5-inch trainer (pinned)": dict(control_system="radio_fpv", prop_size_in=5, wind="calm"),
    "fibre 3 kg 10 km (unpinned)": dict(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate"),
    "autonomous 15 min 1 km (unpinned)": dict(control_system="autonomous_onboard", range_km=1, endurance_min=15, wind="moderate"),
}


def test_large_catalogue_builds_quickly():
    cat = large_catalogue(2000)
    assert cat.stats()["components"] >= 2000
    eng = Engine(cat, Policy())
    times = {}
    for name, kw in REQUESTS.items():
        t = perf_counter()
        r = eng.build(RequirementSet(**kw))
        times[name] = perf_counter() - t
        assert isinstance(r, (Build, Refusal))
    assert max(times.values()) < 1.5, times
