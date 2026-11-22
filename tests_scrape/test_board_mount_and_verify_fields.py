"""A board's one mounting pattern is its `mount_mm` (the flight controller to frame proof reads it), and provenance verification
labels a field the component's category does not carry `not_a_field`, never `different` (an ESC current on an AIO flight
controller's page, a connector on a camera's: nothing of it is served, so nothing differs)."""
from __future__ import annotations

import pytest

from rotorforge_engine.catalog.ingest.normalise import normalise_record
from rotorforge_scrape.verify import DIFFERENT, NOT_A_FIELD, VERIFIED, FieldCheck, _compare


@pytest.mark.parametrize("category", ["flight_controller", "esc", "stack"])
def test_a_boards_one_mounting_pattern_is_its_mount(category: str) -> None:
    assert normalise_record({"Mount pattern": "30.5x30.5mm/Φ4mm"}, category) == ({"mount_mm": "30.5x30.5"}, {})
    # two patterns name no one mount: the line stays raw
    assert normalise_record({"Mount pattern": "20*20 / 30*30"}, category) == ({}, {"Mount pattern": "20*20 / 30*30"})


def test_a_boards_holes_printed_with_a_unit_after_each_figure_are_its_mount() -> None:
    """Lumenier's LUX F765 flight controller prints 'Holes: 30.5mm x 30.5mm' and its ESC 22725 'Mounting holes: 30.5mm x 30.5mm' (the
    saved pages of 2026-11-07): each is the board's one mounting pattern. A frame's bare 'Holes' names no one set of holes."""
    assert normalise_record({"Holes": "30.5mm x 30.5mm"}, "flight_controller") == ({"mount_mm": "30.5x30.5"}, {})
    assert normalise_record({"Mounting holes": "30.5mm x 30.5mm"}, "esc") == ({"mount_mm": "30.5x30.5"}, {})
    assert normalise_record({"Holes": "30.5mm x 30.5mm"}, "frame") == ({}, {"Holes": "30.5mm x 30.5mm"})
    assert normalise_record({"Hole Size": "5.6mm"}, "motor") == ({}, {"Hole Size": "5.6mm"})  # T-Motor GB4106's: a size, no pattern


def test_a_motors_mounting_patterns_stay_a_list() -> None:
    assert normalise_record({"Mount pattern": "16x16mm"}, "motor") == ({"mount_patterns": ["16x16"]}, {})


def _check(field: str) -> FieldCheck:
    return FieldCheck(component="RF-TEST-1", brand="B", mpn="M", field=field, source_id="src", url="https://maker.example/p", source="maker",
                      derivation="parsed_html", read_on="2026-11-20")


def test_a_field_the_category_does_not_carry_is_not_a_field() -> None:
    camera = {"id": "RF-TEST-1", "category": "camera", "system": "analog", "mass_g": 5.0}
    fc = _check("connector")
    _compare(fc, camera, {"connector": "STANDARD 6-PIN (1.25MM)"}, "2026-11-20")
    assert fc.status == NOT_A_FIELD and fc.found == "STANDARD 6-PIN (1.25MM)"
    aio = {"id": "RF-TEST-1", "category": "flight_controller", "mass_g": 8.0}
    current = _check("cont_current_a")
    _compare(current, aio, {"cont_current_a": 40.0}, "2026-11-20")
    assert current.status == NOT_A_FIELD


def test_a_field_the_category_carries_still_verifies_or_differs() -> None:
    camera = {"id": "RF-TEST-1", "category": "camera", "system": "analog", "mass_g": 5.0}
    same, other = _check("mass_g"), _check("mass_g")
    _compare(same, camera, {"mass_g": 5.0}, "2026-11-20")
    _compare(other, camera, {"mass_g": 6.0}, "2026-11-20")
    assert (same.status, other.status) == (VERIFIED, DIFFERENT)
