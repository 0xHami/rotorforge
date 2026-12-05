"""A propeller's blades, propellers per pack and size as its maker's page prints them (CLAUDE.md section 2 rules 3 and 5): KDE's
'Includes:' statement ('Two (2) KDE Direct Propeller Blades, 12.5" x 4.3, Dual-Edition (CW Matched Pair)' and its CCW twin), T-Motor's
series line ('2blades-separated') and title pieces per pair ('4PCS/Pair'), and T-Motor's one-piece weight ('2blades-integrated' with
'Weight(Single Blade)'). The pages are verbatim excerpts of the saved captures."""
from __future__ import annotations

from pathlib import Path

from rotorforge_scrape.adapters.manufacturers.kde import KDE, includes_fields
from rotorforge_scrape.adapters.manufacturers.tmotor import TMOTOR, propeller_counts, propeller_figures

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
    # on a separated propeller 'Weight(Single Blade)' weighs one blade of two, no propeller (CAT-027), so the part is held for its mass (ENG-146)
    assert "mass_g_each" not in g27.fields and "mass_g" not in g27.fields
    assert held_for(g27) == ["missing required field 'mass_g_each' or 'mass_g'"]


def test_tmotor_reads_no_pack_whose_pieces_are_not_the_pairs_blades() -> None:
    assert propeller_counts({}, {"T-MOTOR Series": "2blades-separated"}, "G26*8.5 Prop 6PCS/Pair")[0] == {"blades": 2}
    assert propeller_counts({}, {"T-MOTOR Series": "Foldable"}, "T-Motor 15.2X5")[0] == {}
    assert propeller_counts({}, {"A": "2 blades", "B": "3 blades"}, "x")[0] == {}  # two counts: none
    assert propeller_counts({"blades": 3}, {"T-MOTOR Series": "2blades"}, "6PCS/Pair")[0] == {"units_per_pack": 2}  # typed blades stand


TM = "https://store.tmotor.com/product/"


def _tm_prop(fixture: str, slug: str, mpn: str, title: str):
    return read(TMOTOR, "store.tmotor.com", fixture, TM + slug, "propeller", mpn, title)[0]


def test_tmotors_one_piece_propeller_weighs_its_piece_as_the_propeller() -> None:
    """T-Motor weighs one piece under 'Weight(Single Blade)' and 'Average Single Blade Weight' (DECISIONS.md section 6). On a propeller
    its page calls one piece ('T-MOTOR Series: 2blades-integrated', 'Type: One-Piece Straight Propeller') that piece is the propeller:
    the line is its mass, the nominal of a figure printed with a tolerance, and the part passes the gate. The one-piece HEP-L 28 in
    prints the same 59 g twice, as 'Single Propeller Weight' and as 'Average Single Blade Weight'; it states no blade count, so it is
    held for that field alone."""
    polish = _tm_prop("product_polish-21x6_3-prop_excerpt.html", "polish-carbon-fiber-21x6_3-prop.html", "P21X6.3",
                      "P21*6.3 UAV CF Polish Propellers - longer Flight Time")
    assert {f: polish.fields.get(f) for f in ("diameter_in", "pitch_in", "mass_g_each", "blades")} == {
        "diameter_in": 21.0, "pitch_in": 6.3, "mass_g_each": 58.0, "blades": 2}
    assert polish.field_note["mass_g_each"] == ("mass_g_each 58 as printed in 'Weight(Single Blade): 58g': the page calls the propeller one piece "
                                                "('T-MOTOR Series: 2blades-integrated'), and T-Motor weighs one piece under this label")
    assert "Weight(Single Blade)" not in polish.unmapped and held_for(polish) == []
    ns28 = _tm_prop("product_ns28x9_2-prop_excerpt.html", "ns28x9_2-prop-uav-carbon-fiber.html", "NS28X9.2",
                    "NS28*9.2 UAV Carbon Fiber Propellers - Ultra-Light & Efficient")
    assert (ns28.fields["diameter_in"], ns28.fields["pitch_in"], ns28.fields["mass_g_each"]) == (28.0, 9.2, 59.0)  # '2blades integrated'
    assert held_for(ns28) == []
    g26 = _tm_prop("product_g26x8_5-2pcs-prop_excerpt.html", "g26x8_5-prop-2pcs-1pair-glossy-carbon-fiber.html", "G26X8.5",
                   "G26*8.5 UAV Propellers - Carbon Fiber Glossy | T-Motor Store")
    assert g26.mpn == "G26X8.5" and g26.fields["mass_g_each"] == 68.0 and "'Weight(Single Blade): 68±5g'" in g26.field_note["mass_g_each"]
    assert held_for(g26) == []
    hep = _tm_prop("product_hep-l-28-prop_excerpt.html", "hep-l-28-9-carbon-fiber-multirotor-propeller.html", "HEP-L 28",
                   'HEP-L 28" Multi-Rotor Prop | Industrial High-Balance Carbon Blade')
    page = (Path(__file__).parent / "fixtures" / "store.tmotor.com" / "product_hep-l-28-prop_excerpt.html").read_text()
    assert "<span>Single Propeller Weight</span><strong>59g</strong>" in page and "Blade Weight (g)</td><td>59</td>" in page
    assert hep.fields["mass_g_each"] == 59.0 and "('Type: One-Piece Straight Propeller')" in hep.field_note["mass_g_each"]
    assert "blades" not in hep.fields and held_for(hep) == ["unsourced field 'blades'"]


def test_tmotors_separated_and_folding_propellers_weigh_one_blade_and_are_held() -> None:
    """On a separated or folding propeller the same line weighs one blade of two, so no mass is read and the part is held for it. Its
    page's series word joins a bare size code, so the separated 'G26X8.5' (41 g a blade) never merges with the one-piece 'G26X8.5'
    (68 g) of the 2PCS page."""
    sep = _tm_prop("product_g26x8_5-4pcs-prop_excerpt.html", "g26x8_5-prop-4pcs-1pair-glossy-carbon-fiber.html", "G26X8.5",
                   "G26*8.5 UAV Propellers 4PCS/Pair – Carbon Fiber Glossy")
    assert sep.mpn == "G26X8.5 (2blades-separated)" and sep.unmapped["Weight(Single Blade)"] == "41g"
    assert "mass_g_each" not in sep.fields and "mass_g" not in sep.fields
    assert held_for(sep) == ["missing required field 'mass_g_each' or 'mass_g'"]
    fold = _tm_prop("product_folding-carbon-fiber-15_2x5-prop_excerpt.html", "folding-carbon-fiber-15_2x5-prop.html", "15.2X5", "T-Motor 15.2X5")
    assert (fold.mpn, fold.name) == ("15.2X5 (Foldable)", "T-Motor 15.2X5 (Foldable)") and "mass_g_each" not in fold.fields
    assert "missing required field 'mass_g_each' or 'mass_g'" in held_for(fold)


def test_tmotors_propeller_figures_read_only_what_the_page_settles() -> None:
    one = {"T-MOTOR Series": "2blades-integrated", "Weight(Single Blade)": "58g", "Model No.": "21*6.3(533.4*160mm)"}
    values, notes, used = propeller_figures({}, one)
    assert values == {"diameter_in": 21.0, "pitch_in": 6.3, "mass_g_each": 58.0} and sorted(used) == ["Model No.", "Weight(Single Blade)"]
    assert notes["diameter_in"] == "diameter_in 21, pitch_in 6.3 as printed in the page's line 'Model No.: 21*6.3(533.4*160mm)'"
    assert propeller_figures({"diameter_in": 21.0, "pitch_in": 6.3, "mass_g_each": 60.0}, one)[0] == {}  # typed figures stand
    assert propeller_figures({}, {**one, "Model No.": "MS1101"})[0] == {"mass_g_each": 58.0}  # a model number that prints no size
    assert propeller_figures({}, {"Weight(Single Blade)": "58g"})[0] == {}  # no line says how it is made: one blade or one propeller is not known
    assert propeller_figures({}, {"T-MOTOR Series": "2blades-separated", "Weight(Single Blade)": "41g"})[0] == {}
    assert propeller_figures({}, {"T-MOTOR Series": "Foldable", "Weight(Single Blade)": "27.5g"})[0] == {}
    assert propeller_figures({}, {"T-MOTOR Series": "2blades-integrated", "Type": "Folding", "Weight(Single Blade)": "58g"})[0] == {}  # the two lines disagree
    two = {"Type": "One-Piece Straight Propeller", "Weight(Single Blade)": "58g", "Average Single Blade Weight (g)": "59"}
    assert propeller_figures({}, two)[0] == {}  # two weights that differ: none
    assert propeller_figures({}, {**two, "Weight(Single Blade)": "59g"})[0] == {"mass_g_each": 59.0}


def test_a_size_code_from_the_url_gives_way_to_the_pages_own_line() -> None:
    """The store's URL '.../polish-carbon-fiber-19_5x5_7-prop.html' gives the code '19.5X5.7'; the page it serves prints 'P19*5.7' in
    its title and 'Model No.: 19*5.7(482.6*144.8mm)'. The page stands: the size is 19 by 5.7 in and the part is named 19X5.7, with a
    note naming the code it replaced. A code that prints the page's size keeps its letters ('G26X8.5')."""
    page = (Path(__file__).parent / "fixtures" / "store.tmotor.com" / "product_polish-19x5_7-prop_excerpt.html").read_text()
    assert "<title>P19*5.7 UAV CF Polish Propellers" in page and "<td>Model No.</td><td>19*5.7(482.6*144.8mm)</td>" in page
    p19 = read(TMOTOR, "store.tmotor.com", "product_polish-19x5_7-prop_excerpt.html", TM + "polish-carbon-fiber-19_5x5_7-prop.html", "propeller", "19.5X5.7")[0]
    assert (p19.mpn, p19.name, p19.fields["diameter_in"], p19.fields["pitch_in"], p19.fields["mass_g_each"]) == ("19X5.7", "T-Motor 19X5.7", 19.0, 5.7, 41.0)
    assert any(n.startswith("Named 19X5.7: the code '19.5X5.7' the URL gave prints another size than the page's line") for n in p19.notes)
    assert held_for(p19) == []
    g26 = read(TMOTOR, "store.tmotor.com", "product_g26x8_5-2pcs-prop_excerpt.html", TM + "g26x8_5-prop-2pcs-1pair-glossy-carbon-fiber.html", "propeller", "G26X8.5")[0]
    assert g26.mpn == "G26X8.5" and not any(n.startswith("Named ") for n in g26.notes)
    assert g26.field_note["diameter_in"] == "diameter_in 26, pitch_in 8.5 as printed in the page's line 'Model No.: 26*8.5 (660.4*215.9mm)'"


def test_a_one_piece_propellers_pack_is_the_pieces_its_heading_sells_a_pair() -> None:
    """T-Motor's page heading 'P21*6.3 Prop-2PCS/PAIR' sells two pieces a pair; on a propeller the page calls one piece each piece
    is a propeller, so the pack is 2, read from the page's own heading where the title handed over prints no pieces. The separated
    G26*8.5 ('Prop-4PCS/PAIR', 2-blade) is one pair of two propellers by its blades, as before; a page without the statement files
    no pack."""
    from rotorforge_scrape.adapters.manufacturers.tmotor import page_heading

    page = (Path(__file__).parent / "fixtures" / "store.tmotor.com" / "product_polish-21x6_3-prop_excerpt.html").read_bytes()
    assert page_heading(page) == "P21*6.3 Prop-2PCS/PAIR"
    polish = _tm_prop("product_polish-21x6_3-prop_excerpt.html", "polish-carbon-fiber-21x6_3-prop.html", "21X6.3", None)
    assert polish.fields["units_per_pack"] == 2 and held_for(polish) == []
    assert polish.field_note["units_per_pack"] == "units_per_pack 2: the page's heading 'P21*6.3 Prop-2PCS/PAIR' sells 2 pieces a pair, each a one-piece propeller"
    g26 = _tm_prop("product_g26x8_5-2pcs-prop_excerpt.html", "g26x8_5-prop-2pcs-1pair-glossy-carbon-fiber.html", "G26X8.5", None)
    assert g26.fields["units_per_pack"] == 2
    sep = _tm_prop("product_g26x8_5-4pcs-prop_excerpt.html", "g26x8_5-prop-4pcs-1pair-glossy-carbon-fiber.html", "G26X8.5", None)
    assert (sep.fields["units_per_pack"], sep.fields["blades"]) == (2, 2) and "4 pieces of 2-blade propellers" in sep.field_note["units_per_pack"]
    assert propeller_counts({"blades": 2}, {"T-MOTOR Series": "2blades-integrated"}, "NS47*18", one_piece=True)[0] == {}  # no pieces stated: no pack
    assert propeller_counts({"blades": 2}, {}, "P21*6.3 Prop-2PCS/PAIR")[0] == {}  # not known to be one piece: two pieces may be two blades
    assert propeller_counts({"blades": 2}, {}, "G26*8.5 Prop-4PCS/PAIR", one_piece=True)[0] == {}  # four one-piece propellers are no pair: nothing is filed
