"""The 21 foundational types (Rotorforge_Reference_Drone_Types.pdf) on the sourced catalogue, the one the service serves. Each
type's profile (catalog_data/profiles/tNN-*.json) asks a confidence of 0.90. A type that builds returns its parts and its workshop
list at that confidence or more; a type the catalogue cannot build yet is refused with its constraint and its numbers, never built
on figures the catalogue does not hold. `python scripts/foundational_types.py` prints the same table.

The expectations below are a ratchet: a type that starts to build moves from REFUSED to BUILT here, and none moves back."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import foundational_types as ft

from rotorforge_engine import RequirementSet

# the types that build on the sourced catalogue at the confidence their profile asks
BUILT = (3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 16, 17, 18, 19, 20, 21)
# the types refused today, each with the constraint the refusal names
REFUSED = {1: "catalogue", 2: "catalogue", 13: "confidence", 15: "payload"}
# a right-sized aircraft: the top of the type's take-off mass range in the book, kg; a build may weigh a quarter more, no further
HEAVIEST_KG = {3: 0.8, 4: 1.0, 5: 2.5, 6: 3.5, 7: 35.0, 8: 9.0, 9: 25.0, 10: 9.0, 11: 2.5, 12: 3.0, 14: 25.0, 16: 9.0, 17: 8.0, 18: 30.0, 19: 8.0, 20: 8.0, 21: 0.8}


@pytest.fixture(scope="module")
def results() -> dict[int, dict]:
    return {r["n"]: r for r in ft.run(ft.type_profiles(), workers=3)}


def test_the_book_has_twenty_one_type_profiles_each_asking_ninety_percent():
    profiles = ft.type_profiles()
    assert [p["n"] for p in profiles] == list(range(1, 22)) and len({p["name"] for p in profiles}) == 21
    assert set(BUILT) | set(REFUSED) == set(range(1, 22)) and not set(BUILT) & set(REFUSED)
    for p in profiles:
        assert p["name"].startswith(f"Type {p['n']:02d}: ")
        req = RequirementSet(**p["requirement"])  # every profile is a valid request with nothing missing
        assert req.missing_fields() == [], p["name"]
        assert p["requirement"]["margin_overrides"] == {"confidence_refuse_below": 0.9}, p["name"]


@pytest.mark.parametrize("n", BUILT)
def test_the_type_builds_its_parts_and_its_workshop_at_ninety_percent(results, n):
    r = results[n]
    assert r["kind"] == "build", ft.line(r)
    assert r["confidence"] >= 0.9 and not r["failed"], ft.line(r)
    roles = {p["role"] for p in r["parts"]}
    assert {"motor", "propeller", "battery"} <= roles and ({"esc", "flight_controller"} <= roles or "stack" in roles), sorted(roles)
    assert r["auw_g"] / 1000.0 <= 1.25 * HEAVIEST_KG[n], f"{ft.line(r)}: heavier than the type"
    w = r["workshop"]  # the workshop list: every line carries its rule and spec; a tool the catalogue does not hold is unpriced, never left out
    assert w["lines"] >= 30 and w["must"] >= 20 and w["priced"] + len(w["must_unpriced"]) > 0


@pytest.mark.parametrize("n", sorted(REFUSED))
def test_a_type_the_catalogue_cannot_build_is_refused_with_its_numbers(results, n):
    r = results[n]
    assert r["kind"] == "refusal", f"{ft.line(r)}: it builds now, so move type {n} to BUILT"
    assert r["constraint"] == REFUSED[n] and r["asked"] and r["possible"] and r["what_to_relax"], ft.line(r)
