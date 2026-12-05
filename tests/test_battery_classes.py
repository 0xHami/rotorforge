"""The search starts at the first battery size that can fly the mission (ENG-164). `search_batteries_per_cells` capacity classes
are evaluated per cell count; where the catalogue holds more, a pack the mission's own cruise and energy simulation finds short
(`_energy_ratio` under 1) is passed over without an evaluation, so the classes evaluated start at the first that can fly the
mission, not at the smallest in the catalogue. Where no class can, the one passed over that came closest is evaluated, so the
refusal carries the best figure. With no more classes than the policy counts, every class is evaluated as before."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine import Engine, Policy, RequirementSet
from rotorforge_engine.assembly import assemble
from rotorforge_engine.optimise.search import _battery_classes, _energy_ratio, enumerate_candidates
from rotorforge_engine.physics import air_density
from rotorforge_engine.schema import Build, Category, Refusal

SEVEN = dict(control_system="radio_fpv", prop_size_in=7, wind="calm")
ADDED = (500, 2000, 2500, 3000, 3500, 5000, 6000, 7000)  # test-only 6S capacity classes beside the fixture's five


def _crowded():
    """The fixture with eight more 6S capacity classes (test-only copies of its 1300 mAh pack, the mass in proportion): thirteen in
    all, the six smallest too small for a long flight."""
    cat = synthetic_catalogue()
    orig = cat.get("RF-BAT-S6S1300")
    for c in ADDED:
        cat.add_component(orig.model_copy(update={"id": f"RF-BAT-T6S{c}", "mpn": f"T6S{c}", "name": f"Test-only 6S {c} mAh", "capacity_mah": float(c),
                                                  "mass_g": round(orig.mass_g * c / orig.capacity_mah, 1)}))
    return cat


def _six_s(cands) -> dict[str, list]:
    out: dict[str, list] = {}
    for c in cands:
        if c.sel.battery.cells == 6:
            out.setdefault(c.sel.battery.id, []).append(c)
    return out


def test_every_capacity_class_is_listed_smallest_first():
    cat, pol = _crowded(), Policy()
    classes = _battery_classes(pol, RequirementSet(**SEVEN), cat, sorted(cat.of(Category.BATTERY), key=lambda b: b.capacity_mah), 6)
    caps = [b.capacity_mah for b, _series in classes]
    assert len(classes) == 13 > pol.search_batteries_per_cells and caps == sorted(caps) and all(series == 1 for _b, series in classes)


def test_a_long_flight_is_built_on_a_pack_past_the_six_smallest():
    """12 km on a 7-inch: the six smallest 6S classes (500 to 3000 mAh) cannot fly it and are passed over without an evaluation; the
    build flies the 8000 mAh Li-ion pack, a single battery, and every class evaluated can fly the range."""
    cat = _crowded()
    eng = Engine(cat, Policy())
    req = RequirementSet(**SEVEN, range_km=12)
    b = eng.build(req)
    assert isinstance(b, Build) and (b.selection["roles"]["battery"], b.selection["packs_parallel"]) == ("RF-BAT-S6S8000LI", 1)
    cands, _ = enumerate_candidates(cat, eng.effective_policy(req), req)
    seen = _six_s(cands)
    assert "RF-BAT-S6S8000LI" in seen and not {"RF-BAT-T6S500", "RF-BAT-S6S1300", "RF-BAT-T6S2000", "RF-BAT-T6S2500", "RF-BAT-T6S3000"} & set(seen)
    assert all(c.mission.range_km >= 12.0 for cs in seen.values() for c in cs)
    assert all(c.sel.packs_parallel == 1 for cs in seen.values() for c in cs)  # no two-pack twin of a pack too small: a larger one flies it


def test_the_probe_is_the_evaluations_own_mission():
    """`_energy_ratio` gives the share of the mission the evaluation's own figures give: the smaller of hover over endurance asked
    and range over range asked, infinite when neither is asked."""
    cat = synthetic_catalogue()
    eng = Engine(cat, Policy())
    req = RequirementSet(**SEVEN, range_km=5, endurance_min=15)
    pol = eng.effective_policy(req)
    rho = air_density(req.altitude_m, req.temperature_c)
    cands, _ = enumerate_candidates(cat, pol, req)
    assert cands
    for c in cands[:12]:
        share = _energy_ratio(assemble(cat, c.sel, req, pol, rho), req, pol, rho)
        assert share == pytest.approx(min(c.mission.hover_min / 15.0, c.mission.range_km / 5.0), rel=1e-9)
    free = RequirementSet(**SEVEN)
    assert _energy_ratio(assemble(cat, cands[0].sel, free, pol, rho), free, pol, rho) == float("inf")


def test_a_flight_no_pack_covers_is_refused_with_the_closest_packs_figure():
    """25 min and 90 min of hover on a 7-inch, which no 6S pack of the catalogue flies: the pack passed over that came closest (the
    8000 mAh Li-ion, 23.4 min, keeping the thrust margin) is evaluated, so the refusal states what is possible and names the nearest
    build; a heavier pack that flies less is never the figure."""
    cat = _crowded()
    eng = Engine(cat, Policy())
    for minutes in (25, 90):
        r = eng.build(RequirementSet(**SEVEN, endurance_min=minutes))
        assert isinstance(r, Refusal) and r.constraint == "endurance", minutes
        assert r.possible.startswith("23.4 min") and r.nearest_feasible is not None and r.nearest_feasible.battery == "Synthetic 6S 8000 mAh Li-ion", minutes


def test_six_classes_or_fewer_are_all_evaluated_as_before():
    """The fixture itself holds five 6S classes, no more than the policy counts: every one a candidate carries is evaluated, the packs too small for the range among
    them (their two-pack twins too), as before the probe existed."""
    cat = synthetic_catalogue()
    eng = Engine(cat, Policy())
    req = RequirementSet(**SEVEN, range_km=12)
    cands, _ = enumerate_candidates(cat, eng.effective_policy(req), req)
    seen = _six_s(cands)
    assert any(c.mission.range_km < 12.0 for cs in seen.values() for c in cs) and any(c.sel.packs_parallel == 2 for cs in seen.values() for c in cs)
