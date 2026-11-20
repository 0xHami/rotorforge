"""A count the maker states in words is a stated figure, read only when the page prints no number for it (DECISIONS.md section 6): an
ESC named 'N-in-1' has N channels and a 'Single ESC' one; a frame its maker calls a quad has 4 arms, a hexa 6; an X8, octo or coaxial
frame is neither. A printed count wins, and a printed count the name contradicts files none. The names are the makers' own (TBS's
Lucid 6S 4in1 ESC, SpeedyBee's BLS 60A 4-in-1, iFlight's BLITZ E80 Single ESC, Tarot's hexacopter frames)."""

import pytest

from rotorforge_engine.catalog.ingest.normalise import derive_fields, esc_name_count, frame_arm_counts, frame_name_arms
from rotorforge_engine.schema.provenance import Derivation


@pytest.mark.parametrize(("name", "count"), [
    ("TBS Lucid 6S 4in1 ESC", 4), ("SpeedyBee BLS 60A 30x30 4-in-1 ESC", 4), ("Holybro Tekko32 F4 4 in 1 ESC", 4),
    ("iFlight BLITZ E80 Single ESC", 1), ("BLITZ Mini E55S single-channel ESC", 1),
    ("KDE Direct KDE-UAS35HVC", None), ("4-in-1 and 2-in-1 ESC bundle", None), ("XING2 2207 1855KV motor", None),
])
def test_an_escs_name_states_its_channels_in_words(name: str, count: int | None) -> None:
    assert esc_name_count(name) == count


def test_a_printed_count_wins_and_a_name_alone_gives_the_count_with_the_title_quoted() -> None:
    printed = derive_fields("esc", {}, {"Continuous Current": "60A * 4"}, "SpeedyBee BLS 60A 30x30 4-in-1 ESC")
    assert printed.fields == {"channels": 4} and "as printed in 'Continuous Current: 60A * 4'" in printed.notes["channels"]
    named = derive_fields("esc", {}, {}, "TBS Lucid 6S 4in1 ESC")
    assert named.fields == {"channels": 4} and named.derivation["channels"] is Derivation.STATED
    assert named.notes["channels"] == "channels 4 as named in the manufacturer's title 'TBS Lucid 6S 4in1 ESC'"
    against = derive_fields("esc", {}, {"Continuous Current": "60A * 4"}, "iFlight BLITZ E80 Single ESC")
    assert against.fields == {} and against.left_out["channels"].startswith("channels left out: 'Continuous Current: 60A * 4' prints 4")
    assert derive_fields("esc", {"channels": 2}, {}, "TBS Lucid 6S 4in1 ESC").fields == {}  # a typed count stands
    assert derive_fields("esc", {}, {}, "KDE Direct KDE-UAS35HVC").fields == {}  # no number and no word: no count


@pytest.mark.parametrize(("name", "arms"), [
    ("Tarot T960 hexacopter frame", 6), ("Tarot FY690S Hexa frame kit", 6), ("GEPRC Mark4 quad frame", 4),
    ("Foxtech 4-axis quadcopter frame", 4), ("iFlight Nazgul Evoque F5 V3 Frame Kit", None), ("Macroquad 10 inch frame", None),
    ("Tarot X8 coaxial frame", None), ("Octocopter frame", None), ("Quad and hexa convertible frame", None),
    ("X8 coaxial quadcopter frame", None), ("Octo quad frame", None),
])
def test_a_frames_name_states_its_arms_in_words(name: str, arms: int | None) -> None:
    assert frame_name_arms(name) == arms


@pytest.mark.parametrize(("key", "value", "counts"), [
    ("Package", "4x Arms, 1x top plate, 1x bottom plate", [4]), ("Includes", "Arm x 4", [4]), ("Arms", "4", [4]),
    ("Package include", "4 pcs arms", [4]), ("Arm thickness", "5mm", []), ("Arm Length", "120mm", []), ("Wheelbase", "224mm", []),
])
def test_a_frame_line_counts_arms_only_where_it_prints_a_count_of_arms(key: str, value: str, counts: list[int]) -> None:
    assert frame_arm_counts(key, value) == counts


def test_a_frames_arms_come_from_its_lines_else_its_name_and_never_from_a_contradiction() -> None:
    printed = derive_fields("frame", {}, {"Package": "4x Arms, 1x top plate"}, "GEPRC Mark4 quad frame")
    assert printed.fields == {"arms": 4} and printed.notes["arms"] == "arms 4 as printed in 'Package: 4x Arms, 1x top plate'"
    named = derive_fields("frame", {}, {}, "Tarot T960 hexacopter frame")
    assert named.fields == {"arms": 6} and named.notes["arms"] == "arms 6 as named in the manufacturer's title 'Tarot T960 hexacopter frame'"
    against = derive_fields("frame", {}, {"Package": "4x Arms"}, "Tarot T960 hexacopter frame")
    assert against.fields == {} and "prints 4, the name 'Tarot T960 hexacopter frame' states 6" in against.left_out["arms"]
    coax = derive_fields("frame", {}, {"Package": "4x Arms"}, "Tarot X8 coaxial frame")
    assert coax.fields == {} and "no quad or hexa" in coax.left_out["arms"]
    assert derive_fields("frame", {}, {}, "iFlight Nazgul Evoque F5 V3 Frame Kit").fields == {}  # says neither: no arms
