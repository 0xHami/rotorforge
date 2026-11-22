"""A propeller's blades, propellers per pack and size as its maker's page prints them (CLAUDE.md section 2 rules 3 and 5): KDE's
'Includes:' statement ('Two (2) KDE Direct Propeller Blades, 12.5" x 4.3, Dual-Edition (CW Matched Pair)' and its CCW twin), T-Motor's
series line ('2blades-separated') and title pieces per pair ('4PCS/Pair'). The pages are verbatim excerpts of the saved captures."""
from __future__ import annotations

from rotorforge_scrape.adapters.manufacturers.kde import KDE, includes_fields
from rotorforge_scrape.adapters.manufacturers.tmotor import TMOTOR, propeller_counts

from .test_required_fields import held_for, read

KDE_DP = "https://www.kdedirect.com/products/kde-cf125-dp"
KDE_TP = "https://www.kdedirect.com/products/kde-cf125-tp"
TM_G27 = "https://store.tmotor.com/product/g27-8_8-prop-4pcs-1pair-glossy-carbon-fiber.html"


def test_kdes_includes_statement_gives_the_blades_the_pack_and_the_size() -> None:
    dp = read(KDE, "kdedirect.com", "product_kde-cf125-dp_excerpt.html", KDE_DP, "propeller", "KDE-CF125-DP",
              'KDE-CF125-DP Propeller Blades, 12.5" x 4.3, Dual-Edition Series (CW/CCW Pair)')[0]
    assert {f: dp.fields.get(f) for f in ("blades", "units_per_pack", "diameter_in", "pitch_in")} == {
        "blades": 2, "units_per_pack": 2, "diameter_in": 12.5, "pitch_in": 4.3}
    assert dp.field_note["blades"].startswith("blades 2 as printed in the page's statement 'Includes: Two (2) KDE Direct Propeller Blades")
    assert held_for(dp) == ["missing required field 'mass_g_each' or 'mass_g'"]  # a blade's weight is no propeller's mass (CAT-027, ENG-146)
    tp = read(KDE, "kdedirect.com", "product_kde-cf125-tp_excerpt.html", KDE_TP, "propeller", "KDE-CF125-TP",
              'KDE-CF125-TP Propeller Blades, 12.5" x 4.3, Triple-Edition Series (CW/CCW Set)')[0]
    assert (tp.fields.get("blades"), tp.fields.get("units_per_pack")) == (3, 2)
    assert held_for(tp) == ["missing required field 'mass_g_each' or 'mass_g'"]  # a blade's weight is no propeller's mass (CAT-027, ENG-146)


def test_an_includes_statement_that_disagrees_or_repeats_a_direction_gives_nothing() -> None:
    one = 'Two (2) KDE Direct Propeller Blades, 12.5" x 4.3, Dual-Edition (CW Matched Pair)'
    assert includes_fields(one)[0] == {"blades": 2, "units_per_pack": 1, "diameter_in": 12.5, "pitch_in": 4.3}
    assert includes_fields(one + " " + one.replace("Two (2)", "Three (3)").replace("(CW", "(CCW")) is None  # 2 and 3 blades
    assert includes_fields(one + " " + one) is None  # two CW propellers: no pack the statement describes
    assert includes_fields("Material: Carbon-Fiber, 3K Matrix") is None


def test_tmotors_series_line_and_pieces_per_pair_give_the_blades_and_the_pack() -> None:
    g27 = read(TMOTOR, "store.tmotor.com", "product_g27-propeller_excerpt.html", TM_G27, "propeller", "G27*8.8",
               "G27*8.8 UAV Propellers 4PCS/Pair – Carbon Fiber Glossy")[0]
    assert (g27.fields.get("diameter_in"), g27.fields.get("pitch_in"), g27.fields.get("blades"), g27.fields.get("units_per_pack")) == (27.0, 8.8, 2, 2)
    assert g27.field_note["blades"] == "blades 2 as printed in 'T-MOTOR Series: 2blades-separated'"
    # its 'Weight(Single Blade)' weighs one blade, no propeller (CAT-027), so the part is held for its mass (ENG-146)
    assert "mass_g_each" not in g27.fields and "mass_g" not in g27.fields
    assert held_for(g27) == ["missing required field 'mass_g_each' or 'mass_g'"]


def test_tmotor_reads_no_pack_whose_pieces_are_not_the_pairs_blades() -> None:
    assert propeller_counts({}, {"T-MOTOR Series": "2blades-separated"}, "G26*8.5 Prop 6PCS/Pair")[0] == {"blades": 2}
    assert propeller_counts({}, {"T-MOTOR Series": "Foldable"}, "T-Motor 15.2X5")[0] == {}
    assert propeller_counts({}, {"A": "2 blades", "B": "3 blades"}, "x")[0] == {}  # two counts: none
    assert propeller_counts({"blades": 3}, {"T-MOTOR Series": "2blades"}, "6PCS/Pair")[0] == {"units_per_pack": 2}  # typed blades stand
