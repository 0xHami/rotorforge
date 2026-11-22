"""Package normalise: battery synonyms (CAT-026), propeller sizes (CAT-027), the flight controller's 'Power Input' (CAT-028, the
normaliser's share), iFlight's synonyms and one record per KV variant on a motor page (CAT-033), what a manufacturer's title and a
pack weight state beyond the typed values (`derive_fields`: filed as stated or computed, with a note on the field's provenance), and
the sourced gate for a propeller. Nothing is worked out by a guess: no cell count from a voltage, no size from a code or a part number,
none picked among several sizes or among statements of one field that disagree, no propeller's mass from a blade's weight.
The values are the ones the saved pages print (tests_scrape/fixtures/ holds the pages; tests_scrape/test_normalise.py reads them through
the adapters and the jobs); the combinations of size statements no saved page prints are the synthetic pages of
tests/fixtures/ingest/propeller_statements.json."""
import json
from datetime import date
from fractions import Fraction
from pathlib import Path

from rotorforge_engine import Catalogue
from rotorforge_engine.catalog.ingest.base import RawCapture, write_candidates
from rotorforge_engine.catalog.ingest.cli import main as ingest_main
from rotorforge_engine.catalog.ingest.fetch import ingest_capture, ingest_capture_variants
from rotorforge_engine.catalog.ingest.normalise import (
    KV_VARIANT_CATEGORIES,
    c_ratings,
    canonical_key,
    capacity_mah,
    cells_range,
    chemistry_from_text,
    component_weight,
    connector_name,
    current_a,
    derive_fields,
    dims_mm,
    grams,
    inches_of,
    inches_span,
    key_unit,
    kv_figures,
    kv_statements,
    kv_variants,
    largest_propeller,
    mount_pattern,
    normalise_record,
    number,
    pack_count,
    pack_units,
    page_weights,
    piece_grams,
    printed_figures,
    printed_size,
    printed_span,
    prints_range,
    prop_inches,
    prop_size,
    propeller_range,
    propeller_sizes,
    resistance_ohms,
    size_fields,
    split_kv_variants,
    stator_from_code,
    uart_count,
    weight_pieces,
)
from rotorforge_engine.catalog.validate import validate_all
from rotorforge_engine.schema import Category, Derivation, Licence, PublisherClass, parse_component
from rotorforge_engine.schema.components import REQUIRED_FIELDS, required_any_for

PUB = {"src-t": PublisherClass.MANUFACTURER}
COMPUTED, STATED = Derivation.COMPUTED, Derivation.STATED
HQ_TITLE = "HQProp T3.6X3X3 Grey (2CW+2CCW)-Poly Carbonate-1.5MM"  # the h1 and JSON-LD name of HQProp's p0567 page
XING_TITLE = "XING2 2207 4S 6S FPV Motor"
XING_LINES = ("<p>KV: 1855KV / 2755KV</p><p>Weight(included wire): 31.6g</p><p>Interphase Resistance: 50mΩ / 41.5mΩ</p><p>Input Volts: {volts}</p>"
              "<p>Peak Current: 35.08A / 40.35A</p><p>Max Watt: 841.90W / 645.60W</p><p>Lead: 160mm/20AWG</p>")
# synthetic propeller pages: the combinations of size statements no saved capture prints (the file says so)
STATEMENTS = json.loads((Path(__file__).parent / "fixtures" / "ingest" / "propeller_statements.json").read_text())["pages"]
# synthetic lines: the forms of the readers' rules no saved capture prints (the file says so)
FORMS = json.loads((Path(__file__).parent / "fixtures" / "ingest" / "normaliser_forms.json").read_text())


def _prov(*keys: str) -> dict:
    return {k: {"source_id": "src-t", "derivation": "parsed_html", "retrieved_at": "2026-10-10"} for k in keys}


def _html_capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 10, 10), content_type="text/html", sha256="0" * 64, path="/tmp/page.html")


def test_printed_size_reads_every_published_form_as_printed():
    """CAT-027: 'diameter x pitch x blades' as printed, whatever the figures ('40x5' too: the validator's pitch-ratio check judges it,
    nothing here rewrites a stated figure), blades only when written. A size code alone reads more than one way ('1045' as 1.0 x 4.5 or
    10 x 4.5) and a form whose decimal points were dropped ('12x08x3') is no printed size: neither is read for the fields, and no figure
    picks a reading. A thrust table's propeller column keeps `prop_size`, which reads a four-digit code."""
    assert printed_size("5x4.3x3") == (5.0, 4.3, 3) and printed_size("T3.6X3X3") == (3.6, 3.0, 3) and printed_size("7X8X3R") == (7.0, 8.0, 3)
    assert printed_size("E-16X10") == (16.0, 10.0, None) and printed_size("NS17x5.8") == (17.0, 5.8, None) and printed_size("22.2V 5.1x4.6x3") == (5.1, 4.6, 3)
    assert printed_size("P21*6.3") == (21.0, 6.3, None) and printed_size("1.2X0.8X3(31MM)") == (1.2, 0.8, 3) and printed_size("6x10") == (6.0, 10.0, None)
    assert printed_size("24x12x3") == (24.0, 12.0, 3) and printed_size("40x5") == (40.0, 5.0, None)
    assert printed_size("HQ 7040 3-blade (7x4x3)") == (7.0, 4.0, 3) and printed_size("Tri-blade 5x4.5") == (5.0, 4.5, 3)
    assert printed_size("12x08x3 (1.2x0.8x3)") == (1.2, 0.8, 3)  # the form that dropped its decimal points is passed over, the printed one read
    assert printed_size("HQProp 5X4.3X3V1S (2CW+2CCW)") == (5.0, 4.3, 3)
    # not sizes: codes alone, forms that dropped their decimal points, a bearing, a KV, a name, dimensions in mm, codes glued to letters
    for text in ("5146", "1045", "7040", "51466", "8040-3", "Gemfan 51466 MCK V2 3-Blade", "12x08x3", "2x08", "φ9*φ4*4", "1700KV",
                 "Ethix P2 Pickle Prop (2CW+2CCW)", "117 × 38 × 36mm", "40*17mm", "75.5*50*13mm", "KDE6213XF-108", "MF2211", "2306.5"):
        assert printed_size(text) is None and size_fields(text) is None, text
    assert prop_size("5146") == (5.1, 4.6, 2) and prop_size("T-MOTOR G40x13.1 CF") == (40.0, 13.1, 2)  # the thrust-table reader


def test_printed_size_reads_no_box_and_no_form_whose_decimal_points_were_dropped():
    """CAT-027: a box is no propeller size: mm or cm after the third figure make three figures dimensions as surely as after the second,
    and no form starts inside another ('45*44*83±1.5mm' holds no 44 x 83). The box sizes are the 'Size' lines of the saved captures that
    would be misread on a propeller page (CNHL ESCs and batteries, iFlight packs and an iFlight board, T-Motor's Air Gear sets, TBS's
    Unify Pro32 Nano), and two the reviewer wrote. No form shows alone whether its decimal points were dropped: HQProp's name LR10X5X3 is a
    10 x 5 x 3 propeller and T-Motor's P15*5 and NS30*10 are 15 x 5 and 30 x 10 (saved product names), so they read as printed. HQProp's
    slug code T36X3X3 beside its name 'HQProp T3.6X3X3 ...' prints the same figures with one point fewer: it dropped it and reads nothing."""
    saved_boxes = ("60 × 25 × 8mm (L × W × H)", "45 × 23 × 8mm (L × W × H)", "38 × 17 × 5mm (L × W × H)", "85 × 36 × 9mm (L × W × H)", "41.6 × 16.6 × 7mm",
                   "23 × 10 × 2mm.", "25 × 13 × 6mm", "45*44*83±1.5mm", "46.5*39*77±1.5mm", "16.5*11*3mm", "53x22x7mm", "15 x 13 x 2mm")
    for text in (*saved_boxes, "45x12x8 mm", "Size 12 x 10 x 3 cm", "24x12x3x2"):
        assert printed_size(text) is None and size_fields(text) is None, text
    assert printed_size("Prop size: 11x8") == (11.0, 8.0, None)  # CNHL's saved line: a size, not a box
    for name, size in (("HQProp LR10X5X3 (2CCW+2CW) Black-Glass Fiber Reinforced Nylon", (10.0, 5.0, 3)), ("MQ15X10X3-GRN", (15.0, 10.0, 3)),
                       ("P15*5 Prop-2PCS/PAIR", (15.0, 5.0, None)), ("NS30*10 UAV Carbon Fiber Propellers - Ultra-Light & Efficient", (30.0, 10.0, None))):
        assert printed_size(name) == size, name
    assert printed_size("T36X3X3", [HQ_TITLE]) is None and size_fields("T36X3X3", ["Size: 5x4", HQ_TITLE]) is None
    assert printed_size("T36X3X3 (T3.6X3X3)") == (3.6, 3.0, 3) and printed_size(HQ_TITLE, ["T36X3X3"]) == (3.6, 3.0, 3)
    assert printed_size("36X3.5X3", ["3.6X3.5X3"]) is None and printed_size("LR10X5X3", ["HQProp T3.6X3X3"]) == (10.0, 5.0, 3)  # one point dropped of two; other figures


def test_size_fields_reads_the_size_a_title_prints():
    """CAT-027: HQProp's and EMAX's title forms give only the figures they print (no default blade count). A title that prints no size, a
    stator code and a size code give nothing. HQProp's slugs drop the decimal point (T36X3X3 for T3.6X3X3, T19X3X3 for T1.9X3X3), so a
    part number is never read as a size: the title prints it, and beside the title the slug's form reads nothing."""
    assert size_fields(HQ_TITLE) == {"diameter_in": 3.6, "pitch_in": 3.0, "blades": 3}
    assert size_fields("HQProp 5X4.3X3V1S (2CW+2CCW)-Poly Carbonate") == {"diameter_in": 5.0, "pitch_in": 4.3, "blades": 3}
    assert size_fields("HQ Ultralight  Prop 2X0.8 (51MM) Grey(2CW+2CCW)-PC-1MM Shaft") == {"diameter_in": 2.0, "pitch_in": 0.8}
    assert size_fields("HQ Ultralight Whoop Prop 31MMX3(1.2X1.1X3)  (2CW+2CCW)-PC-0.8MM Shaft") == {"diameter_in": 1.2, "pitch_in": 1.1, "blades": 3}
    assert size_fields("EMAX AVAN Babyhawk 2.3 Inch 2.3x2.7x3 3-Blade Propeller T2345") == {"diameter_in": 2.3, "pitch_in": 2.7, "blades": 3}
    assert size_fields("HQ Durable Prop T1.9X3X3 Black (2CW+2CCW)-Poly Carbonate") == {"diameter_in": 1.9, "pitch_in": 3.0, "blades": 3}  # as printed
    for text in ("Ethix P2 Pickle Prop (2CW+2CCW)-Poly Carbonate", XING_TITLE, "Gemfan 51466 MCK V2 3-Blade", "HQ Whoop Prop 12X08X3"):
        assert size_fields(text) is None, text
    assert size_fields("T19X3X3", ["HQ Durable Prop T1.9X3X3 Black (2CW+2CCW)-Poly Carbonate"]) is None  # the slug code beside the saved name


def test_normalise_record_maps_a_propeller_page_as_printed():
    """CAT-027: the keys HQProp's lines carry (Propeller Diameter, Pitch, Blades, Material, Weight, Shaft) land on the propeller's fields
    as printed; a propeller's weight is one propeller's (`mass_g_each`); the same keys keep their motor meaning on a motor page. A size
    line stays raw here: `derive_fields` reads it beside the title (the next test). A weight of four pieces stays raw."""
    pairs = {"Propeller Diameter": "5.1 inch", "Pitch": "2.9", "Blades": "3", "Material": "Poly Carbonate", "Weight": "3.8g", "Hub Diameter": "12.3mm",
             "Hub Thickness": "6.3mm", "Shaft": "5mm", "Adaptor Rings": "NO"}
    f, un = normalise_record(pairs, "propeller")
    assert f == {"diameter_in": 5.1, "pitch_in": 2.9, "blades": 3, "material": "Poly Carbonate", "mass_g_each": 3.8, "bore_mm": 5.0}
    assert set(un) == {"Hub Diameter", "Hub Thickness", "Adaptor Rings"}
    assert normalise_record({"Prop Size": "5x4.3x3"}, "propeller") == ({}, {"Prop Size": "5x4.3x3"})
    assert normalise_record({"Size": "5146", "Weight": "15.2g (4pcs)"}, "propeller") == ({}, {"Size": "5146", "Weight": "15.2g (4pcs)"})
    assert normalise_record({"Size": "5.1x4.6", "Diameter": "130mm", "Blade count": "Tri-blade"}, "propeller") == ({"diameter_in": 5.12, "blades": 3}, {"Size": "5.1x4.6"})  # mm converted at the edge
    f4, un4 = normalise_record({"Size": "51mm", "Blades": "n/a", "Shaft": "9.5/5mm"}, "propeller")
    assert f4 == {} and set(un4) == {"Size", "Blades", "Shaft"}  # not a size, not a count, two holes: nothing is invented
    fm, _ = normalise_record({"Propeller Diameter": "5 inch", "Shaft": "5mm", "Pitch": "irrelevant", "Material": "aluminium"}, "motor")
    assert fm == {"prop_min_in": 5.0, "prop_max_in": 5.0, "shaft_mm": 5.0}
    assert canonical_key("Blades", "propeller") == "blades" and canonical_key("Blades", "motor") is None and canonical_key("Material", "frame") == "material"
    assert canonical_key("Shaft Length", "propeller") is None and canonical_key("Weight", "propeller") == "mass_g_each" and canonical_key("Weight", "motor") == "mass_g"
    big = parse_component({"id": "RF-PRP-TEST0040", "category": "propeller", "brand": "x", "mpn": "40X5", "name": "x", "diameter_in": 40.0, "pitch_in": 5.0,
                           "blades": 2, "units_per_pack": 2, "mass_g_each": 300.0})
    assert any(f.check == "pitch_ratio" for f in validate_all([big]).errors(big.id))  # a figure printed wrong is refused by the validator, never corrected


def test_derive_fields_reads_the_size_line_beside_the_title():
    """CAT-027: a propeller's size line gives, as printed (stated, the line in the note), what the diameter, pitch and blade lines do not
    state, and leaves the raw pairs; the title is always read beside it, and a field the two state differently is left out, never picked
    (`test_a_field_on_which_two_statements_disagree_is_left_out`). A size line whose figures the title prints with a decimal point dropped
    it: 'Size: T36X3X3' beside HQProp's name 'HQProp T3.6X3X3 ...' stays raw, and the name gives 3.6 x 3 x 3. A code, dropped decimal
    points and a box (the saved CNHL and iFlight 'Size' lines) read nothing and stay raw."""
    d = derive_fields("propeller", {}, {"Prop Size": "5x4.3x3"}, None)
    assert d.fields == {"diameter_in": 5.0, "pitch_in": 4.3, "blades": 3} and d.used == {"Prop Size"} and set(d.derivation.values()) == {STATED}
    assert d.notes["pitch_in"] == "diameter_in 5, pitch_in 4.3, blades 3 as printed in the page's line 'Prop Size: 5x4.3x3'"
    assert derive_fields("propeller", {}, {"Size": "40x5"}, None).fields == {"diameter_in": 40.0, "pitch_in": 5.0}  # as printed, not rewritten to 4 x 5
    mixed = derive_fields("propeller", {"diameter_in": 5.12, "blades": 3}, {"Size": "5.1x4.6"}, None)
    assert mixed.fields == {"pitch_in": 4.6} and mixed.used == {"Size"} and mixed.left_out == {}  # 5.12 lies in the 5.1 printed: they agree
    page = STATEMENTS["size_line_beside_a_title"]  # 'Size: 5x4.3x3' beside the title 'SAMPLE 6X4X3' (synthetic: no saved page prints such a pair)
    beside = derive_fields("propeller", {}, dict(page["pairs"]), page["title"], page["pairs"])
    assert set(beside.left_out) == {"diameter_in"} and beside.fields == {"pitch_in": 4.3, "blades": 3} and beside.used == set()  # the line stays raw
    assert beside.left_out["diameter_in"] == ("diameter_in left out: the page's line 'Size: 5x4.3x3' gives 5 in and the manufacturer's title 'SAMPLE 6X4X3' gives "
                                              "6 in, which disagree beyond the rounding of their printed figures; none is picked")
    hq = derive_fields("propeller", {}, {"Size": "T36X3X3"}, HQ_TITLE)
    assert hq.fields == {"diameter_in": 3.6, "pitch_in": 3.0, "blades": 3, "units_per_pack": 4} and hq.used == set()  # the line stays raw
    assert hq.notes["diameter_in"] == f"diameter_in 3.6, pitch_in 3, blades 3 as printed in the manufacturer's title '{HQ_TITLE}'"
    for raw in ({"Size": "5146"}, {"Size": "12x08x3"}, {"Size": "60 × 25 × 8mm (L × W × H)"}, {"Size": "45*44*83±1.5mm"}, {"Size": "51mm"}):
        assert derive_fields("propeller", {}, raw, None).fields == {} and derive_fields("propeller", {}, raw, None).used == set(), raw


def test_derive_fields_adds_what_a_propeller_title_and_pack_weight_state():
    """CAT-027: the size as printed in the manufacturer's title (stated; blades only when written) for what the page's lines do not
    state; one propeller's mass from a weight of several, divided (computed); the pack count from the title ('(2CW+2CCW)' adds to 4:
    computed; '(2CCW)' and '4PCS' are stated). Every field carries a note naming the text; a typed field is never overridden by the
    title, and one the title contradicts is left out. A size code and a size whose decimal points were dropped give no size."""
    t = derive_fields("propeller", {"mass_g_each": 2.4}, {}, HQ_TITLE)
    assert t.fields == {"diameter_in": 3.6, "pitch_in": 3.0, "blades": 3, "units_per_pack": 4}
    assert t.derivation == {"diameter_in": STATED, "pitch_in": STATED, "blades": STATED, "units_per_pack": COMPUTED} and t.used == set()
    assert t.notes["diameter_in"] == f"diameter_in 3.6, pitch_in 3, blades 3 as printed in the manufacturer's title '{HQ_TITLE}'"
    assert t.notes["units_per_pack"] == f"units_per_pack 4: the propellers the manufacturer's title '{HQ_TITLE}' counts, added"
    d = derive_fields("propeller", {}, {"Size": "5146", "Weight": "15.2g (4pcs)"}, None)
    assert d.fields == {"mass_g_each": 3.8} and d.derivation == {"mass_g_each": COMPUTED} and d.used == {"Weight"}  # the code stays raw
    assert d.notes["mass_g_each"] == "mass_g_each 3.8: 'Weight: 15.2g (4pcs)' divided by its 4 pieces"
    assert derive_fields("propeller", {}, {"Size": "12x08x3"}, "HQ Whoop Prop 12X08X3").fields == {}  # 1.2 x 0.8 or 12 x 0.8: nothing is guessed
    two_blades = derive_fields("propeller", {"blades": 2}, {}, "HQProp 5X4.3X3V1S")  # a typed 2 beside the title's 3: neither is picked
    assert two_blades.fields == {"diameter_in": 5.0, "pitch_in": 4.3} and set(two_blades.left_out) == {"blades"}
    assert two_blades.left_out["blades"] == ("blades left out: the record's parsed blades gives 2 and the manufacturer's title 'HQProp 5X4.3X3V1S' gives 3, "
                                             "which disagree; none is picked")
    wider = derive_fields("propeller", {"diameter_in": 5.1}, {}, HQ_TITLE)  # a typed 5.1 beside the title's 3.6: the diameter is left out, the rest filed
    assert wider.fields == {"pitch_in": 3.0, "blades": 3, "units_per_pack": 4} and set(wider.left_out) == {"diameter_in"} and wider.restored == {}
    assert [pack_units(t) for t in ("(2CW+2CCW)", "E-10X10 (2CCW)", "HQ 4PCS", "1CW1CCW", "2 pairs", "a pair", "2CW+2CCW 4pcs", "2CW+2CCW 6pcs", "HQProp 10x4.5")] == \
        [(4, False), (2, True), (4, True), (2, False), (4, False), (2, False), (4, False), None, None]  # statements that disagree, or none: nothing
    one = derive_fields("propeller", {}, {}, "Thin Electric Prop E-8X6 (2CCW)")
    assert one.fields == {"diameter_in": 8.0, "pitch_in": 6.0, "units_per_pack": 2} and one.derivation["units_per_pack"] is STATED


def test_a_field_on_which_two_statements_disagree_is_left_out():
    """CAT-027: every statement of a propeller's diameter, pitch and blades is compared before one is filed: the typed lines (each pair
    that typed the field, handed over as `typed_from`), each size line's printed size and the title's. A figure stands for half its last
    printed digit either side, a mm figure in mm before it is converted ('7.5mm' is 0.2933 to 0.2972 in, '130mm' 5.0984 to 5.1378 in);
    two agree when their spans overlap, blade counts only when equal. A field on which two disagree is left out (CLAUDE.md rule 5): a
    typed value is withdrawn and every pair that typed it goes back among the raw pairs, no size line or title gives it, and the note
    names every statement; the other fields are filed as they agree. The pages are synthetic (tests/fixtures/ingest/
    propeller_statements.json), the combinations no saved capture prints; the saved pages whose lines and title disagree are read
    through their adapters in tests_scrape/test_normalise.py."""
    # the spans, on figures the saved iFlight and Lumenier propeller pages print
    assert printed_span("7.5") == (Fraction("7.45"), Fraction("7.55")) and printed_span("10") == (Fraction("9.5"), Fraction("10.5"))
    assert inches_span("7.5mm") == (Fraction("7.45") / Fraction("25.4"), Fraction("7.55") / Fraction("25.4")) and inches_span("11 inch") == (Fraction("10.5"), Fraction("11.5"))
    assert inches_span('10"') == (Fraction("9.5"), Fraction("10.5")) and inches_span("17inch(432mm)") == (Fraction("16.5"), Fraction("17.5"))  # the figure inches_of reads
    # exact fractions: '1.1' ends where '1.2' starts, so the two never agree (floats would let 1.1 and 1.2 overlap)
    assert printed_span("1.1") == (Fraction("1.05"), Fraction("1.15")) and printed_span("1.2") == (Fraction("1.15"), Fraction("1.25"))
    tenth = STATEMENTS["size_line_a_tenth_from_the_title"]  # 'Size: 1.1x1.2x3' beside the title 'HQ Whoop Prop 1.2X1.2X3'
    near = derive_fields("propeller", {}, dict(tenth["pairs"]), tenth["title"], tenth["pairs"])
    assert set(near.left_out) == {"diameter_in"} and near.fields == {"pitch_in": 1.2, "blades": 3}
    # a figure reads as `number` reads it (CAT-036): a comma before three digits groups thousands, any other is a decimal comma
    assert inches_of("1,270mm") == 50.0 and inches_span("1,270mm") == (Fraction("1269.5") / Fraction("25.4"), Fraction("1270.5") / Fraction("25.4"))
    assert printed_span("4,5") == (Fraction("4.45"), Fraction("4.55")) and printed_span("1,270") == (Fraction("1269.5"), Fraction("1270.5"))
    assert printed_figures("Master Airscrew 3X Power 10x9 3-Blade Propeller") == ("10", "9", 3) and printed_figures("HQ 11X7.5X3 Macroquad Prop") == ("11", "7.5", 3)
    assert printed_figures("5x4.3 (5.0x4.30x3)") == ("5.0", "4.30", 3)  # one size printed twice: its more precise figures
    lines = STATEMENTS["typed_lines_beside_a_size_line"]  # 'Propeller Diameter: 5 inch', 'Diameter: 150mm', 'Pitch: 4.3', 'Prop Size: 5x4.5x3'
    typed, raw = normalise_record(lines["pairs"], "propeller")
    assert typed == {"diameter_in": 5.91, "pitch_in": 4.3} and raw == {"Prop Size": "5x4.5x3"}  # the normaliser keeps the last diameter line it reads
    d = derive_fields("propeller", typed, raw, lines["title"], lines["pairs"])
    assert set(d.left_out) == {"diameter_in", "pitch_in"} and d.restored == {"Propeller Diameter": "5 inch", "Diameter": "150mm", "Pitch": "4.3"}
    assert d.fields == {"blades": 3} and d.used == set()  # the size line is the one statement of the blades; it states left-out fields and stays raw
    assert d.left_out["diameter_in"] == ("diameter_in left out: the page's line 'Propeller Diameter: 5 inch' gives 5 in, the page's line 'Diameter: 150mm' gives "
                                         "5.91 in and the page's line 'Prop Size: 5x4.5x3' gives 5 in, which disagree beyond the rounding of their printed figures; none is picked")
    assert typed == {"diameter_in": 5.91, "pitch_in": 4.3} and raw == {"Prop Size": "5x4.5x3"}  # derive_fields changes neither
    agree = STATEMENTS["statements_that_agree"]  # 'Diameter: 130mm', 'Blade count: Tri-blade', 'Size: 5.1x4.6', the title 'SAMPLE 5.1X4.6X3'
    typed, raw = normalise_record(agree["pairs"], "propeller")
    a = derive_fields("propeller", typed, raw, agree["title"], agree["pairs"])
    assert typed == {"diameter_in": 5.12, "blades": 3} and a.left_out == {} and a.restored == {}  # 130 mm lies in the 5.1 printed by the line and the title
    assert a.fields == {"pitch_in": 4.6} and a.used == {"Size"} and a.notes["pitch_in"] == "pitch_in 4.6 as printed in the page's line 'Size: 5.1x4.6'"


def test_a_text_that_prints_several_sizes_names_no_single_part():
    """CAT-027: EMAX's saved names '★18inch ... 18x6 18x8 18x10 ...' and '★16inch ... 16x10 16x7 ...' are each one listing for several
    propellers: no size is read from them, and none is picked (the first, 18 x 6 and 16 x 10, was read before). A name that prints one size
    still gives it ('★21inch 2112 21*12 ...' is 21 x 12; '2112' is a code, no form), as does one size printed twice; forms whose blade
    counts differ name two parts, and blade counts that disagree with each other state none. Size lines that print two sizes give none
    either; identical ones read once and all leave the raw pairs."""
    for name in ("★18inch 1806 1808 1810 18x6 18x8 18x10 Wooden Electric Propeller Blade Gasoline Propeller For RC Airplane",
                 "★16inch 1610 1607 16x10 16x7 Wooden Electric Propeller Blade Gasoline Propeller For RC Airplane"):
        assert printed_size(name) is None and size_fields(name) is None and derive_fields("propeller", {}, {}, name).fields == {}, name
    twenty_one = "★21inch 2112 21*12 Wooden Electric Propeller Blade Gasoline Propeller For RC Airplane"
    assert printed_size(twenty_one) == (21.0, 12.0, None) and derive_fields("propeller", {}, {}, twenty_one).fields == {"diameter_in": 21.0, "pitch_in": 12.0}
    assert printed_size("HQ 7040 3-blade (7x4x3)") == (7.0, 4.0, 3) and printed_size("12x08x3 (1.2x0.8x3)") == (1.2, 0.8, 3) and printed_size("5x4.3 (5x4.3x3)") == (5.0, 4.3, 3)
    assert printed_size("5x4.3x3 / 5x4.3x2") is None and printed_size("5x4.3x3 2-blade") == (5.0, 4.3, None) and printed_size("5x4.3 2-blade 3-blade") == (5.0, 4.3, None)
    two = derive_fields("propeller", {}, {"Size": "5x4.3x3", "Prop Size": "5x4.5x3"}, None)
    assert two.fields == {} and two.used == set()
    same = derive_fields("propeller", {}, {"Size": "5x4.3x3", "Prop Size": "5x4.3x3"}, None)
    assert same.fields == {"diameter_in": 5.0, "pitch_in": 4.3, "blades": 3} and same.used == {"Size", "Prop Size"}
    assert same.notes["diameter_in"] == "diameter_in 5, pitch_in 4.3, blades 3 as printed in the page's line 'Size: 5x4.3x3'"


def test_a_blades_weight_is_no_parts_mass_and_its_page_states_no_pack_count():
    """CAT-027: a weight given for one blade is no propeller's mass (a propeller has two or more blades, and a hub or adapter besides) and no
    other part's: T-Motor's 'Weight(Single Blade): 27.5g' (the FA15.2*5 page; 'Weight (Single Blade)' on the MF1604VP page), '10g' on the
    MS1101 page the T-Motor adapter files as a motor and '320±20g' on the U15L combo page, KDE's '10.1 g/blade (...)'; nor is one cell's
    weight a pack's (Lumenier's NAV packs print 'Weight: ±69g (Per Cell)' beside the pack's weight) or one arm's a frame's (Tarot's
    'Weight/arm: 113G'). Each stays raw, is never divided by pieces nor multiplied by a count; a weight per piece or per pack weighs the
    part and reads ('16.8g/pc' on iFlight's Gemfan 1050 page, 'Approx. 275g each pack' on CNHL's two-pack page). Beside a blade's weight a
    title's pieces may be blades: 'FA15.2*5 Prop-2PCS/PAIR' gives no pack count, where without the line it gives 2, as printed. Counts
    joined by 'or' are alternatives ('1CW or 1CCW', EMAX's Avia singles, is one propeller, stated), a slash may mean both or either, and
    pieces counted to a pair other than two are blades (T-Motor's 'G26*8.5 Prop-4PCS/PAIR', a pair of propellers of separate blades):
    those give no count."""
    for pairs, category in (({"Weight(Single Blade)": "27.5g"}, "propeller"), ({"Weight (Single Blade)": "38.3g"}, "propeller"),
                            ({"Weight": "10.1 g/blade (design is FEA optimized for maximum strength and minimum weight)"}, "propeller"),
                            ({"Weight(Single Blade)": "10g"}, "motor"), ({"Weight(Single Blade)": "320±20g"}, "powertrain"),
                            ({"Weight": "±69g (Per Cell)"}, "battery"), ({"Weight/arm": "113G"}, "frame")):
        assert normalise_record(pairs, category) == ({}, pairs), pairs
        assert derive_fields(category, {}, pairs, None).fields == {}, pairs
    assert normalise_record({"WEIGHT": "205g", "Weight": "45g (Per Cell)"}, "battery") == ({"mass_g": 205.0}, {"Weight": "45g (Per Cell)"})  # the NAV 3000mAh 4S lines
    assert component_weight("Weight(Single Blade)", "27.5g") and component_weight("Weight", "12 g per blade") and not component_weight("Weight", "4.3 grams")
    assert derive_fields("propeller", {}, {"Weight": "55g (2pcs), 27.5g per blade"}, None).fields == {}  # a blade's weight is never divided
    assert normalise_record({"weight": "4.3 grams"}, "propeller")[0] == {"mass_g_each": 4.3}  # EMAX's Avan Flow line: one propeller
    assert normalise_record({"Weight": "16.8g/pc"}, "propeller")[0] == {"mass_g_each": 16.8} and normalise_record({"Weight": "Approx. 275g each pack"}, "battery")[0] == {"mass_g": 275.0}
    fa15 = "FA15.2*5 Prop-2PCS/PAIR"
    assert pack_units(fa15) == (2, True) and derive_fields("propeller", {}, {}, fa15).fields == {"diameter_in": 15.2, "pitch_in": 5.0, "units_per_pack": 2}
    by_blade = derive_fields("propeller", {}, {"Weight(Single Blade)": "27.5g"}, fa15)
    assert by_blade.fields == {"diameter_in": 15.2, "pitch_in": 5.0} and by_blade.used == set()
    avia = "Avia 1050 10 Inch 1050-3 FPV Propeller Single (Choose Direction Option) 1CW or 1CCW"
    assert pack_units(avia) == (1, True) and derive_fields("propeller", {}, {}, avia).fields == {"units_per_pack": 1}
    assert derive_fields("propeller", {}, {}, avia).derivation == {"units_per_pack": STATED}
    for title in ("G26*8.5 Prop-4PCS/PAIR", "G27*8.8 UAV Propellers 4PCS/Pair – Carbon Fiber Glossy", "2CW/2CCW", "2CW or 4CCW", "1CW+1CW or 2CCW"):
        assert pack_units(title) is None, title


def test_normalise_record_maps_the_battery_synonyms():
    """CAT-026: the CNHL table's keys land on the battery's fields; `cells` is a count the pack states, a family range is not a pack, a
    voltage alone stays raw; the connector is the connector family's name; the burst C rating is read when the page names it."""
    pairs = {"Capacity": "2200mAh", "Nominal Voltage": "22.2V", "Cell Count": "6S", "Discharge Rating": "120C", "Output Connector": "XT60 Plug",
             "Approx. Weight": "315g / 0.69lb", "Fully Charged Voltage": "25.2V / 4.20V per Cell", "Stock Number": "2201206PZ"}
    f, un = normalise_record(pairs, "battery")
    assert f == {"capacity_mah": 2200.0, "cells": 6, "c_rating_cont": 120.0, "connector": "XT60", "mass_g": 315.0}
    assert set(un) == {"Nominal Voltage", "Fully Charged Voltage", "Stock Number"}
    assert normalise_record({"Nominal Voltage": "22.2V"}, "battery") == ({}, {"Nominal Voltage": "22.2V"})  # a voltage states no count
    assert normalise_record({"Nominal Voltage": "14.8V", "Cell Count": "6S"}, "battery")[0] == {"cells": 6}
    assert normalise_record({"Cell Count": "3S-6S"}, "battery")[0] == {}  # a family, not a pack
    assert normalise_record({"Configuration": "4S2P / 8 cells", "Battery Type": "21700 Li-ion battery pack"}, "battery")[0] == {"cells": 4, "chemistry": "liion"}
    assert normalise_record({"Battery Type": "LiHV", "Cell Count": "1S", "Chemistry": "unobtainium"}, "battery")[0] == {"chemistry": "lihv", "cells": 1}
    assert normalise_record({"Discharge Rate": "75C Continual / 150C Burst"}, "battery")[0] == {"c_rating_cont": 75.0, "c_rating_burst": 150.0}
    assert normalise_record({"Discharge Rate (Continuous/Burst)": "130C / 260C"}, "battery")[0] == {"c_rating_cont": 130.0, "c_rating_burst": 260.0}
    assert normalise_record({"Approx. Weight": "2.95 kg"}, "battery")[0] == {"mass_g": 2950.0}
    assert normalise_record({"Weight": "Approx. 531g", "Voltage (S/cell)": "7.4V / 2S2P / 2-Cell"}, "battery")[0] == {"mass_g": 531.0, "cells": 2}  # CNHL's 10500mAh 2S lines
    assert [grams(w) for w in ("503.9grams (Included no TPU Parts)", "643grams", "10.5±0.5g", "61g±1", "0.69lb", "1.08")] == [503.9, 643.0, 10.5, 61.0, 312.978, 1.08]
    fullsend = {"Capacity": "2200mAh", "Battery Capacity": "48.84Wh", "Cell Combination": "6S1P", "Battery type": "LI-PO"}  # iFlight's Fullsend 6S 2200mAh lines
    assert normalise_record(fullsend, "battery") == ({"capacity_mah": 2200.0, "cells": 6, "chemistry": "lipo"}, {"Battery Capacity": "48.84Wh"})  # an energy is no charge
    assert normalise_record({"Capacity": "10Ah"}, "battery")[0] == {"capacity_mah": 10000.0}
    assert normalise_record({"Capacity": "6S 2200mAh", "Weight": "2 x 15g"}, "battery") == ({}, {"Capacity": "6S 2200mAh", "Weight": "2 x 15g"})  # a figure in another unit
    assert chemistry_from_text("Tattu 4S 18650 pack") is None and chemistry_from_text("26650 cells") is None  # a cell format names a size, LiFePO4 is made in it too
    assert canonical_key("Approx. Weight") == "mass_g" and canonical_key("Approximate weight (g)") == "mass_g" and canonical_key("Cell Count", "battery") == "cells"
    assert canonical_key("Discharge Rating") == "c_rating_cont" and canonical_key("Output Connector") == "connector" and canonical_key("Balance Connector", "battery") is None
    assert connector_name("XT60 Plug") == "XT60" and connector_name("XT-90S anti-spark") == "XT90S" and connector_name("AS150U") == "AS150U"
    assert connector_name("JST-PH 2.0") == "PH2.0" and connector_name("Deans T-plug") == "DEANS" and connector_name("Bullet 4mm") == "BULLET 4MM"
    assert connector_name("EC5 plug; confirm exact fit, polarity, and current rating") == "EC5" and connector_name("Not pre-installed") is None and connector_name("XT60 / XT90") is None
    assert connector_name("EC5 high-current plug (commonly used in IC5 ecosystem setups)") == "EC5" and connector_name("AS150-F Red Shell / AS150-M Black Shell, Anti-Spark") == "AS150"
    assert chemistry_from_text("CNHL Speedy Pizza Series 2200mAh 22.2V 6S 120C LiPo Battery with XT60 Plug") == "lipo"
    assert chemistry_from_text("Tattu 4S 18650 Li-ion pack") == "liion" and chemistry_from_text("GNB 1S 300mAh LiHV") == "lihv" and chemistry_from_text("2200mAh 6S") is None
    assert chemistry_from_text("Semi-solid 6S 8000mAh") == "semisolid" and chemistry_from_text("LiFePO4 4S") == "life" and chemistry_from_text("LiHV Lithium Polymer") == "lihv"
    assert chemistry_from_text("Long Life LiPo") == "lipo" and chemistry_from_text("LiPo / Li-ion") is None
    # CNHL titles: a LiPo beside a lone 'HV' may be LiHV and names nothing; 'LiHV' or 'HV Lipo' names LiHV
    assert chemistry_from_text("16 Packs CNHL MiniStar HV 500mAh 3.8V 1S 75C Lipo Battery with BT2.0 Plug For BETAFPV Air75") is None
    assert chemistry_from_text("CNHL Lightning LiHV 3500mAh 7.6V 2S 120C HV Lipo Battery with TRX Plug") == "lihv" and chemistry_from_text("HV-LiPo 4S") == "lihv"


def test_a_current_is_no_c_rating_and_a_jst_pitch_is_read_whole():
    """CAT-026: a discharge line that prints amps states a current, no C rating, and stays raw: Lumenier's 6S4P Li-ion pack 'Discharge
    Rating: 60A - Burst 150A' and an iFlight pack's 'Continuous Discharge Rating (max): 35A' (saved lines) were read as 60 C and 35 C. A
    bare figure or a C figure reads as before. A JST connector's pitch is read whole ('4-pin JST-GH1.25', a saved Lumenier line, is
    GH1.25, not GH1.2); a pitch with no JST series named names no family and is kept as printed ('JST-2.0PXH (20awg wire)' on Lumenier's
    1S packs and 'JST 1.25 / USB-C power interface' on RunCam's Thumb 2 were read as '2.0' and '1.2')."""
    for pairs in ({"Discharge Rating": "60A - Burst 150A"}, {"Continuous Discharge Rating (max)": "35A"}, {"Burst (C)": "150A"}):
        assert normalise_record(pairs, "battery") == ({}, pairs), pairs
    assert normalise_record({"Discharge rate": "25"}, "battery")[0] == {"c_rating_cont": 25.0}
    assert normalise_record({"Max Burst Discharge Rate": "50C", "Discharge Rating": "25C"}, "battery")[0] == {"c_rating_burst": 50.0, "c_rating_cont": 25.0}
    assert connector_name("4-pin JST-GH1.25") == "GH1.25" and connector_name("JST-PH 2.0") == "PH2.0" and connector_name("JST GH(compliance with DroneCode standard)") == "GH"
    assert connector_name("JST-2.0PXH (20awg wire)") == "JST-2.0PXH (20AWG WIRE)" and connector_name("JST 1.25 / USB-C power interface") == "JST 1.25 / USB-C POWER INTERFACE"
    assert connector_name("JST Male") == "JST" and connector_name("BT2.0") == "BT2.0"


def test_derive_fields_names_a_battery_chemistry_from_the_title_and_no_cells_from_a_voltage():
    """CAT-026: the chemistry as named in the manufacturer's title (stated, the title in the note); a chemistry the page states wins. A
    pack voltage gives no cell count: 'Nominal Voltage: 22.2V' stays raw, the count is read only where the page states it as such."""
    title = "CNHL Speedy Pizza Series 2200mAh 120C LiPo Battery"
    d = derive_fields("battery", {"capacity_mah": 2200.0}, {"Nominal Voltage": "22.2V"}, title)
    assert d.fields == {"chemistry": "lipo"} and d.derivation == {"chemistry": STATED} and d.used == set()
    assert d.notes["chemistry"] == f"chemistry lipo as named in the manufacturer's title '{title}'"
    assert derive_fields("battery", {"chemistry": "lihv"}, {}, title).fields == {}
    for volts in ("22.2V", "29.6V", "72V", "12.8V"):
        assert derive_fields("battery", {"chemistry": "lipo"}, {"Voltage": volts}, None).fields == {}, volts


def test_a_cell_count_is_read_only_where_it_is_stated():
    """CAT-026, CAT-028 and CAT-033: a count or range stated as such is read on every part; a voltage alone is no count on any part ('12V'
    is no 3S, 16.8 V is a charged 4S LiPo and no 5S, 'Input Volts: 24V' on a motor names neither a pack nor its cells), under every key
    that may state cells ('Voltage', 'Input Voltage', 'Operating Voltage', 'Voltage Range' as much as 'Input Volts' and 'Power Input'),
    whatever counts the title lists: nothing assumes volts per cell or which pack a voltage belongs to."""
    assert cells_range("3S - 6S Lipo") == (3, 6) and cells_range("7-34V(2-8S)") == (2, 8) and cells_range("6S1P") == (6, 6) and cells_range("12S / 8S") == (8, 12)
    assert cells_range("12V") is cells_range("24V / 16V") is cells_range("4.5-28V") is cells_range("5V") is cells_range("16.8V") is None
    for pairs, category in (({"Input Voltage": "24V"}, "motor"), ({"Voltage": "16.8V"}, "esc"), ({"Operating Voltage": "5.5V-26V"}, "flight_controller"),
                            ({"Input Voltage": "DC 10–28V"}, "vtx"), ({"Rated Voltage": "22.2V"}, "motor"), ({"Voltage Range": "4.8V–8.4V"}, None)):
        assert normalise_record(pairs, category) == ({}, pairs), (pairs, category)  # each was read as cells from volts / 3.7 before
    # the counts KDE's and T-Motor's saved pages state beside their voltages
    assert normalise_record({"Voltage Range": "25.2 V (6S LiPo) - 58.8 V (14S)"}, "motor")[0] == {"cells_min": 6, "cells_max": 14}
    assert normalise_record({"Rated Voltage(Lipo)": "12S(4.2V/pc) / 48-52V"}, "motor")[0] == {"cells_min": 12, "cells_max": 12}
    assert pack_count("6S") == 6 and pack_count("4S2P / 8 cells") == 4 and pack_count("22.2V / 6S") == 6
    assert pack_count("3S-6S") is pack_count("3S/4S") is pack_count("22.2V") is None
    assert pack_count("3-6S") is None  # a family range printed with one S ('LiPo input: 3-6S', a CNHL ESC page) names no pack's count
    # a bound names no count: 'LiPo / LiHV / LiFe, up to 4S' (CNHL's ISDT PD60 charger page, filed as a battery) is no 4S pack, and a
    # suggestion beside a supply voltage none either ('Power input: 7.4-16V (3S Lipoly suggested)', EMAX's TS832 VTX page)
    assert pack_count("LiPo / LiHV / LiFe, up to 4S") is None and cells_range("7.4-16V (3S Lipoly suggested)") is None
    assert normalise_record({"Supported Lithium Batteries": "LiPo / LiHV / LiFe, up to 4S"}, "battery")[0] == {}
    assert normalise_record({"Power input": "7.4-16V (3S Lipoly suggested)"}, "vtx")[0] == {}
    for value, (lo, hi) in (("6S", (6, 6)), ("3S-4S", (3, 4)), ("7-34V(2-8S)", (2, 8)), ("25.2V/2-4S", (2, 4)), ("8S", (8, 8))):  # 'Input Volts' as iFlight's pages print it
        assert normalise_record({"Input Volts": value}, "motor")[0] == {"cells_min": lo, "cells_max": hi}, value
    for value in ("24V", "16.8V", "32V", "24V / 16V"):
        assert normalise_record({"Input Volts": value}, "motor") == ({}, {"Input Volts": value}), value
        assert derive_fields("motor", {}, {"Input Volts": value}, XING_TITLE).fields == {}, value


def test_normalise_record_reads_the_flight_controller_power_input():
    """CAT-028, the normaliser's share: 'Power Input: 3S - 6S Lipo' is the cell range; a pad's voltage limit is not a cell count, nor is a
    regulated input on any part: 'Power Input: 12V' (or 8, 16, 20, 24 V) names no count on a VTX, camera, compute board, regulator, ESC,
    flight controller or motor, and derive_fields reads none."""
    f, un = normalise_record({"Power Input": "3S - 6S Lipo", "Max input voltage": "0V to 10V"}, "flight_controller")
    assert f == {"cells_min": 3, "cells_max": 6} and un == {"Max input voltage": "0V to 10V"}
    assert normalise_record({"Power Input": "3S - 6S Lipo"}, "esc")[0] == {"cells_min": 3, "cells_max": 6}
    for category in ("vtx", "camera", "compute", "regulator", "esc", "flight_controller", "motor"):
        for volts in ("5V", "8V", "12V", "16V", "20V", "24V"):
            assert normalise_record({"Power Input": volts}, category) == ({}, {"Power Input": volts}), (category, volts)
        assert derive_fields(category, {}, {"Power Input": "12V"}, "SpeedyBee TX800 2-6S").fields == {}
    assert normalise_record({"Input Volts": "25.2V", "Lipo Cells": "4-6S"}, "motor") == ({"cells_min": 4, "cells_max": 6}, {"Input Volts": "25.2V"})


def test_kv_variants_split_a_motor_page_that_covers_several_kv():
    """CAT-033: on a motor page 'KV: 1855KV / 2755KV' names two variants; a winding value with one part per variant, or parts tagged with
    their KV, is per variant; one value is shared; parts that cannot be told apart are kept raw. Read as one record the page types only its
    shared values. A variant's 'Input Volts: 24V' stays raw. Any part's page read as one record keeps its KV line and per-KV values raw
    (no record takes one variant's figures); only a motor gets one record per KV (`ingest_capture_variants`, KV_VARIANT_CATEGORIES)."""
    raw = {"KV": "1855KV / 2755KV", "Weight(included wire)": "31.6g", "Interphase Resistance": "50mΩ / 41.5mΩ", "Input Volts": "24V / 16V",
           "Peak Current": "35.08A / 40.35A", "Max Watt": "841.90W / 645.60W", "Lead": "160mm/20AWG", "Mounting Holes": "16*16 φ3mm"}
    variants = kv_variants(raw)
    assert [label for label, _ in variants] == ["1855KV", "2755KV"]
    (f1, u1), (f2, u2) = (normalise_record(r, "motor") for _, r in variants)
    assert f1 == {"kv": 1855.0, "mass_g": 31.6, "rm_ohm": 0.05, "max_current_a": 35.08, "max_power_w": 841.9, "mount_patterns": ["16x16"]} and u1["Input Volts"] == "24V"
    assert f2 == {"kv": 2755.0, "mass_g": 31.6, "rm_ohm": 0.0415, "max_current_a": 40.35, "max_power_w": 645.6, "mount_patterns": ["16x16"]} and u2["Input Volts"] == "16V"
    assert derive_fields("motor", f1, u1, XING_TITLE).fields == derive_fields("motor", f2, u2, XING_TITLE).fields == {}  # a voltage is no cell count
    assert variants[0][1]["Lead"] == variants[1][1]["Lead"] == "160mm/20AWG"
    shared, held = normalise_record(raw, "motor")
    assert shared == {"mass_g": 31.6, "mount_patterns": ["16x16"]} and {"KV", "Interphase Resistance", "Input Volts", "Peak Current", "Max Watt", "Lead"} <= set(held)
    assert KV_VARIANT_CATEGORIES == ("motor",)
    for category in ("powertrain", "esc", None):
        f_other, u_other = normalise_record(raw, category)
        assert "kv" not in f_other and "rm_ohm" not in f_other and {"KV", "Interphase Resistance", "Peak Current", "Max Watt"} <= set(u_other), category
        assert f_other.get("mass_g") == 31.6 and "Weight(included wire)" not in u_other, category  # the shared values read as on any page
    tagged = split_kv_variants({"KV": "1750KV / 2750KV / 2050KV", "Interphase Resistance": "74.23mΩ(1750KV/2750KV) / 56.3mΩ(2050KV)",
                                "Input Volts": "25.2V (1750KV/2050KV) / 16.8V (2750KV)", "Peak Current": "36.03A(1750KV)/ 46.05A (2750KV)/ 49.53A(2750KV)"})
    assert [own["Interphase Resistance"] for own in tagged.own] == ["74.23mΩ", "74.23mΩ", "56.3mΩ"] and [own["Input Volts"] for own in tagged.own] == ["25.2V", "16.8V", "25.2V"]
    assert tagged.unassigned == {"Peak Current": "36.03A(1750KV)/ 46.05A (2750KV)/ 49.53A(2750KV)"}  # 2750KV tagged twice, 2050KV never: not told apart
    assert split_kv_variants({"KV": "900KV/1250KV", "Peak Current": "35A/10s"}).unassigned == {"Peak Current": "35A/10s"}  # seconds are not a current
    # iFlight's XING2 2205 lines: a size tagged per KV is no shared size (read as one, its third figure would be the KV 2300); one variant's
    # 'Input Volts' states a count, the other's a voltage
    x2205 = split_kv_variants({"KV": "2300KV / 3200KV", "Dimension": "φ28.3*29.55mm(2300KV) / 28.3*29.5(3200KV)", "Input Volts": "25.2V/2-4S", "Lead": "160mm/22AWG"})
    assert x2205.unassigned == {"Dimension": "φ28.3*29.55mm(2300KV) / 28.3*29.5(3200KV)"} and x2205.shared == {"Lead": "160mm/22AWG"}
    assert [normalise_record({**x2205.shared, **own}, "motor")[0] for own in x2205.own] == [{"kv": 2300.0}, {"kv": 3200.0, "cells_min": 2, "cells_max": 4}]
    assert kv_variants({"KV": "1700KV", "Weight": "30g"}) == [(None, {"KV": "1700KV", "Weight": "30g"})]
    assert kv_variants({"Weight": "30g / 31g"}) == [(None, {"Weight": "30g / 31g"})]  # no KV key: nothing says these are variants
    assert kv_variants({"KV": "105RPM/V"}) == [(None, {"KV": "105RPM/V"})] and normalise_record({"KV": "105RPM/V"}, "motor")[0] == {"kv": 105.0}
    assert [label for label, _ in kv_variants({"KV": "1700 / 1900 / 2400", "Rm": "98mΩ / 80mΩ / 60mΩ"})] == ["1700KV", "1900KV", "2400KV"]
    # a KV as printed, decimals kept; each part read in the unit it is printed in (mA, kW), a weight in pounds too
    dec = kv_variants({"KV": "92.50KV / 120KV", "No load current": "500mA / 0.7A", "Max Watt": "1.2kW / 900W", "Weight": "1.2lb / 1.3lb"})
    assert [label for label, _ in dec] == ["92.5KV", "120KV"]
    assert [normalise_record(r, "motor")[0] for _, r in dec] == [{"kv": 92.5, "io_a": 0.5, "max_power_w": 1200.0, "mass_g": 544.31},
                                                                 {"kv": 120.0, "io_a": 0.7, "max_power_w": 900.0, "mass_g": 589.67}]


def test_a_kv_list_names_no_one_kv_whatever_marks_join_it():
    """CAT-033 (the review's problem 1): a KV line lists its variants with '/', ',', ';', '&', 'and' or 'or', any case, after an offer's
    'Choose' (the saved pages' 'KV: 900KV or 1050KV', 'KV: Choose 1800KV, 2400KV, OR 3200KV' and 'KV Options: 5000KV, 8000KV, 11000KV',
    Lumenier and EMAX; the other marks in tests/fixtures/ingest/normaliser_forms.json); a comma between digits groups thousands and lists
    nothing ('2,050 RPM/V', KDE). Such a line names no one KV: on any part read as one record it stays raw with the page's per-KV values,
    and so does a line that names several KVs no list reader splits. A key that names its variants belongs to them (EMAX's 'Battery cells
    - 5000KV', 'Recommended propeller - 8000KV / 11000KV'); one naming a KV the list does not give is no variant's, and so is a value the
    page says depends on the KV ('Propeller: 2-3.5 inch, KV dependent'). A page that states one listed KV alone beside its winding table
    ('KV Value: 90' beside 'KV: 90/108', T-Motor's MN1118 page) makes the table that variant's."""
    for value, labels in (("900KV or 1050KV", ["900KV", "1050KV"]), ("Choose 1800KV, 2400KV, OR 3200KV", ["1800KV", "2400KV", "3200KV"]),
                          ("5000KV, 8000KV, 11000KV", ["5000KV", "8000KV", "11000KV"]), ("2650 or 4600", ["2650KV", "4600KV"]), ("90/108", ["90KV", "108KV"])):
        assert split_kv_variants({"KV": value}).labels == labels, value
    for name, value in FORMS["kv_lists"].items():
        assert len(split_kv_variants({"KV": value}).labels) == (0 if name == "two_kv_not_a_list" else 2 if name != "choose_comma_or" else 3), name
        assert "kv" not in normalise_record({"KV": value}, "motor")[0] and "kv" not in normalise_record({"KV": value}, "powertrain")[0], name
    assert split_kv_variants({"Kv (Motor Velocity Constant)": "2,050 RPM/V"}).labels == [] and kv_figures("2,050 RPM/V") == {"2050KV"}
    assert normalise_record({"Kv (Motor Velocity Constant)": "2,050 RPM/V"}, "motor")[0] == {"kv": 2050.0}
    e3 = {"KV Options": "5000KV, 8000KV, 11000KV", "Battery cells - 5000KV": "2-4S", "Battery cells - 8000KV": "2-3S", "Battery cells - 11000KV": "1-2S",
          "Recommended propeller - 8000KV / 11000KV": "2-3 inch", "Weight": "6.6 g with wire", "Propeller": "2-3.5 inch, KV dependent"}  # the saved E3-1303 lines
    split = split_kv_variants(e3)
    assert [sorted(own) for own in split.own] == [["Battery cells - 5000KV", "KV Options"], ["Battery cells - 8000KV", "KV Options", "Recommended propeller - 8000KV / 11000KV"],
                                                ["Battery cells - 11000KV", "KV Options", "Recommended propeller - 8000KV / 11000KV"]]
    assert split.shared == {"Weight": "6.6 g with wire"} and split.unassigned == {"Propeller": "2-3.5 inch, KV dependent"}
    assert normalise_record(e3, "motor")[0] == {"mass_g": 6.6}  # read as one record: no KV, no cell count, no propeller range
    assert [normalise_record({**split.shared, **own}, "motor")[0] for own in split.own] == [
        {"mass_g": 6.6, "kv": 5000.0, "cells_min": 2, "cells_max": 4},
        {"mass_g": 6.6, "kv": 8000.0, "cells_min": 2, "cells_max": 3, "prop_min_in": 2.0, "prop_max_in": 3.0},
        {"mass_g": 6.6, "kv": 11000.0, "cells_min": 1, "cells_max": 2, "prop_min_in": 2.0, "prop_max_in": 3.0}]  # each variant its own values only
    stray = split_kv_variants({"KV": "1700KV / 2300KV", **FORMS["kv_page_naming_another_kv"]})
    assert stray.unassigned == FORMS["kv_page_naming_another_kv"] and all(len(own) == 1 for own in stray.own)
    mn1118 = {"KV Value": "90", "Internal Resistance": "18m Ω", "Max Power(180s)": "2281W", "Max Power (180s)": "2230W", "KV": "90/108"}  # the saved page's lines
    t = split_kv_variants(mn1118)
    assert t.labels == ["90KV", "108KV"] and set(t.own[0]) == {"KV", "KV Value", "Internal Resistance", "Max Power(180s)", "Max Power (180s)"} and t.own[1] == {"KV": "108KV"}
    assert normalise_record(mn1118, "motor") == ({}, mn1118)  # one record: no KV and no winding figure from either table


def test_a_resistance_reads_in_the_unit_it_prints():
    """A winding resistance is read in the unit the value prints, else the unit its key prints; a figure printed in ohms is never taken
    for milliohms (T-Motor's GB2208 gimbal motor prints 'Internal Resistance: 14.4Ω', read 0.0144 Ω before). A figure with no unit in the
    value or the key reads nothing, as mΩ and Ω differ a thousandfold, nor does one in another unit (T-Motor's U5 page prints '116mQ').
    A tolerance is no figure of its own, printed with its unit or without ('140mΩ±10mΩ' and '45mΩ ± 3mΩ', synthetic, are 0.14 and
    0.045 Ω, as the saved '140±10m Ω' is 0.14 Ω). The strings are the saved T-Motor, KDE and iFlight pages', but for those two
    (tests/fixtures/ingest/normaliser_forms.json)."""
    assert [resistance_ohms(v) for v in ("50mΩ", "18m Ω", "140±10m Ω (Lead Wire300mm）", "0.202 Ω", "14.4Ω", "0.22Ω")] == [0.05, 0.018, 0.14, 0.202, 14.4, 0.22]
    assert [resistance_ohms(v) for v in FORMS["resistance_tolerances"]] == [0.14, 0.045]
    assert key_unit("Internal Resistance（mΩ）") == "mω" and resistance_ohms("645", key_unit("Internal Resistance（mΩ）")) == 0.645
    assert resistance_ohms("645") is None and resistance_ohms("116mQ") is None
    assert normalise_record({"Internal Resistance": "14.4Ω"}, "motor")[0] == {"rm_ohm": 14.4}
    assert normalise_record({"Internal Resistance": "116mQ"}, "motor") == ({}, {"Internal Resistance": "116mQ"})


def test_a_weight_line_counts_pieces_and_units_in_its_key_too():
    """CAT-027 (the review's problem 5): a weight line's piece count is read from its key as from its value ('Weight(4pcs): 15.2g' and
    'Weight (per pair): 7.6g' weigh four and two propellers: one is 3.8 g, divided, computed), and a line that states one piece's weight is
    never divided, whatever count stands beside it ('4.5g/pc (2 pcs)' is 4.5 g, '3.8g (single), 15.2g (4pcs)' 3.8 g, '2.4g each (4 props)'
    2.4 g). A figure printed bare takes the unit its key prints ('Weight (kg): 2.95' is 2950 g; 'Diameter (mm): 127' is 5 in). The lines
    are synthetic (tests/fixtures/ingest/normaliser_forms.json): no saved capture prints these forms."""
    w = FORMS["weight_lines"]
    for name in ("pieces_in_the_key", "pair_in_the_key"):
        k, v = w[name]
        typed, raw = normalise_record({k: v}, "propeller")
        d = derive_fields("propeller", typed, raw, None, {k: v})
        assert typed == {} and d.fields == {"mass_g_each": 3.8} and d.derivation == {"mass_g_each": COMPUTED} and d.used == {k}, name
    for name, grams_each in (("per_piece_beside_a_count", 4.5), ("single_beside_a_pack", 3.8), ("each_beside_a_count", 2.4)):
        k, v = w[name]
        assert weight_pieces(k, v) is None and piece_grams(k, v) == grams_each and normalise_record({k: v}, "propeller") == ({"mass_g_each": grams_each}, {}), name
        assert derive_fields("propeller", *normalise_record({k: v}, "propeller"), None, {k: v}).fields == {}, name  # nothing divided
    k, v = w["unit_in_the_key"]
    assert key_unit(k) == "kg" and normalise_record({k: v}, "battery")[0] == {"mass_g": 2950.0} and grams(v) == 2.95
    k, v = FORMS["length_lines"]["unit_in_the_key"]
    assert normalise_record({k: v}, "propeller")[0] == {"diameter_in": 5.0} and inches_span(v, key_unit(k)) == (Fraction("126.5") / Fraction("25.4"), Fraction("127.5") / Fraction("25.4"))


def test_a_line_that_says_no_connector_is_fitted_names_none():
    """The review's problem 4: 'No connector' (CNHL's Hobbywing FlyFun V5 pages, under 'Input Connector' and 'Output Connector', a
    connector key) and 'not pre-installed' or 'not included' anywhere ('Battery and motor connectors are not pre-installed.', CNHL's
    QuicRun 10BL120 page; 'Not included or pre-installed') name no connector, as 'Without plug' (synthetic) does: the line stays raw, so
    a pack's page could never file 'NO CONNECTOR' as its connector. The saved pages are read through the CNHL adapter in
    tests_scrape/test_normalise.py."""
    for value in ("No connector", "Battery and motor connectors are not pre-installed.", "Not included or pre-installed", "Not pre-installed", FORMS["connector_lines"]["without"]):
        assert connector_name(value) is None, value
    assert normalise_record({"Output Connector": "No connector"}, "battery") == ({}, {"Output Connector": "No connector"})
    assert connector_name("XT60 Plug") == "XT60" and connector_name("XT150") == "XT150" and connector_name("AS150U") == "AS150U"


def test_a_packs_connector_lines_name_one_family_and_agree():
    """A connector's family is named whatever words follow it, so a pack's two connector lines agree: CNHL's Lightning LiHV packs print
    'Output Connector: QS8' beside 'Connector: QS8 high-current plug' (and 'QS8 with 8AWG wire for high-current systems'); read together
    the lines give QS8, where the second was filed in capitals as printed and, beside the first, two lines that disagree would file none.
    The strings are the saved pages'."""
    for value in ("QS8 high-current plug", "QS8 with 8AWG wire for high-current systems", "QS8 High-Current Plug"):
        assert connector_name(value) == "QS8", value
    assert normalise_record({"Output Connector": "QS8", "Connector": "QS8 high-current plug"}, "battery") == ({"connector": "QS8"}, {})


def test_no_figure_is_capped_at_a_number_of_digits():
    """CAT-047 (the review's problem 6, CLAUDE.md section 2): every reader of the shared normaliser reads a figure whole, behind no digit
    or point and ahead of none: '120x40' is a 120 x 40 propeller for the thrust tables, a motor's recommended propeller and a printed size
    ('120x40x3' with its 3 blades), '120 inch' 120 in, '100S' a 100-cell count, '120x120' a 120 mm mount pattern, '120x10' a 120 x 10 mm
    stator (the inputs are synthetic, tests/fixtures/ingest/normaliser_forms.json). The four-digit codes still read as codes where a code
    is read ('2306' a stator, '5146' a thrust table's propeller) and as nothing where a size is ('5146' prints no size); the saved boxes,
    whose third figure has mm or a tolerance and mm after it, stay boxes. A propeller line reads a size only from an inch mark or a 'DxP'
    form, whatever the figure: a motor's 'Prop Shaft: 5mm' (Lumenier) and 'Prop adapter shaft: 1.5 mm' (EMAX) are shafts, no propellers
    (they were read as 5 in and 1.5 in), and 'Recommended propeller: 13-17 inch' (EMAX's ECOII-5215) is 13 to 17 in."""
    u = FORMS["uncapped_figures"]
    assert prop_size(u["prop_size"]) == (120.0, 40.0, 2) and prop_inches(u["prop_inches"]) == [120.0] and cells_range(u["cells_range"]) == (100, 100)
    assert mount_pattern(u["mount_pattern"]) == ["120x120"] and printed_size(u["printed_size"]) == (120.0, 40.0, 3) and stator_from_code(u["stator"]) == (120.0, 10.0)
    assert normalise_record({"Propeller": u["motor_propeller"]}, "motor")[0] == {"prop_min_in": 120.0, "prop_max_in": 120.0}
    assert stator_from_code("2306") == (23.0, 6.0) and prop_size("5146") == (5.1, 4.6, 2) and printed_size("5146") is None
    assert printed_size("75.5*50*13mm") is None and printed_size("45*44*83±1.5mm") is None and printed_size("46.5*39*77±1.5mm") is None
    for k, v in (("Prop Shaft", "5mm"), ("Prop adapter shaft", "1.5 mm"), ("Prop Adapter Shaft Thread", "M5")):
        assert normalise_record({k: v}, "motor") == ({}, {k: v}), k
    assert normalise_record({"Recommended propeller": "13-17 inch"}, "motor")[0] == {"prop_min_in": 13.0, "prop_max_in": 17.0}


def test_a_figure_read_whole_is_read_for_what_it_states():
    """CAT-047's readers read each figure whole, and by what it states, never by how many digits it has. A count before a turning
    direction counts propellers only when the title counts every direction it names: EMAX's saved titles print the size code before
    the directions a propeller comes in ('1047 CW, CCW Carbon Fiber propellers(APC-SF)', 68 records) and count none, where '10 CW 10
    CCW' counts 20; a count printed apart from a lone direction ('SAMPLE 5030 CW Propeller', synthetic) is no count either, nor one
    printed against a direction beside another the title does not count ('SAMPLE 1047CW, CCW Propeller', synthetic). A motor's
    propeller line reads the diameter of every 'DxP' form it prints, whatever the case of its x, beside its inch marks, and a mark after
    the pitch is the form's ('P17-18"/T16*8"' and 'P12X4/P13X4.4', T-Motor's saved MN4110 and MN2806 lines: 17 and 18 in beside the
    T16, 12 and 13 in); a thread under a propeller key ('M5x0.8', synthetic) is no propeller."""
    assert pack_units("1047 CW, CCW Carbon Fiber propellers(APC-SF)") is None and pack_units("1038 CW CCW Carbon Fiber propellers(DJI)") is None
    assert pack_units("EMAX AVAN-S 5sets 10 CW 10 CCW 5 inch 2 blade FPV racing Propeller") == (20, False) and pack_units("(2CW+2CCW)") == (4, False)
    assert pack_units(FORMS["pack_titles"]["code_beside_one_direction"]) is None and pack_units("E-10X10 (2CCW)") == (2, True)
    assert pack_units(FORMS["pack_titles"]["code_against_one_of_two_directions"]) is None  # 'CCW' named, not counted: the 1047 counts nothing
    assert propeller_sizes('P17-18"/T16*8"') == [18.0, 17.0, 18.0, 16.0] and propeller_sizes('T16*8"') == [16.0] and prop_inches('T16*8"') == []
    assert propeller_sizes("P12X4/P13X4.4") == [12.0, 13.0] and propeller_sizes(FORMS["propeller_lines"]["thread"]) == []
    assert normalise_record({"Propeller Recommendation": "P12X4/P13X4.4"}, "motor")[0] == {"prop_min_in": 12.0, "prop_max_in": 13.0}


def test_a_frames_largest_propeller_reads_in_its_printed_unit():
    """A frame's largest propeller (`max_prop_in`) is read in the unit each figure prints, converted at the edge: the saved Happymodel
    frames' 'Max propeller: 40mm' and 'Propellers: 31mm 3blades or 4blades' and SpeedyBee's 'Propeller Size: 90mm' are 1.57, 1.22 and
    3.54 in (they were 40, 31 and 90 in, `number` taking the millimetres for inches), Tarot's 'Propeller: 22’’-24’’' (two apostrophes
    for the inch mark) is 24 in, the largest the line states (it was 22), and a 'DxP' form gives its diameter ('HQProp Juicy J40 5.1x4x3
    Propeller (Set of 4) - Grey', Lumenier's, 5.1 in; the bare-number reading glued '40 5.1' into 405.1). A bare figure is in the key's
    unit, else inches ('Max prop (mm): 127' and '127' under it, synthetic, 5 in). A shaft is no propeller ('Gemfan Hurricane 3020
    3-Blade Propeller (1.5mm Shaft - Set of 4)' states none: 3020 is a code), nor are dimensions ('45x45mm', synthetic), nor a blade's
    width ('Max Prop Width: 15mm', a key for no propeller)."""
    for value, inches in (("40mm", 1.57), ("45MM", 1.77), ("51MM", 2.01), ("31mm 3blades or 4blades", 1.22), ("90mm", 3.54), ("22’’-24’’", 24.0),
                          ("HQProp Juicy J40 5.1x4x3 Propeller (Set of 4) - Grey", 5.1), ("10x4.5 inch", 10.0), ("3.5 inches", 3.5), ("18 inch", 18.0),
                          ("2.5 inch", 2.5), (FORMS["frame_propeller_lines"]["metric_range"], 1.57)):
        assert largest_propeller(value) == inches, value
    assert largest_propeller("Gemfan Hurricane 3020 3-Blade Propeller (1.5mm Shaft - Set of 4)") is None
    assert largest_propeller(FORMS["frame_propeller_lines"]["dimensions"]) is None and largest_propeller("M3") is None
    k, v = FORMS["frame_propeller_lines"]["unit_in_the_key"]
    assert normalise_record({k: v}, "frame")[0] == {"max_prop_in": 5.0} and normalise_record({"Max propeller": "5"}, "frame")[0] == {"max_prop_in": 5.0}
    assert normalise_record({"Propellers": "31mm 3blades or 4blades"}, "frame")[0] == {"max_prop_in": 1.22}
    assert canonical_key("Max Prop Width", "frame") is None and canonical_key("Max propeller", "frame") == "max_prop_in"


def test_a_shaft_states_one_shaft_or_none():
    """A shaft is the one shaft its line states: T-Motor's 'Shaft Diameter: IN:6 OUT:4' labels the inner and the output shaft, and the
    propeller sits on the output one, 4 mm (6 was filed, the first figure); KDE's 'ф4 mm ( ф8 mm Internal)' is 4 mm and T-Motor's
    'IN ： 17mm' 17 mm. Figures offered as alternatives state no one value: Happymodel's motor pages print 'Shaft Diameter: 0.8mm or
    1mm' and 'Φ1mm or Φ1.5mm' (two shafts each; the first was filed), and '3.8g or 4g' names no mass, '2200mAh or 2600mAh' no
    charge (synthetic)."""
    for value, shaft in (("IN:6 OUT:4", 4.0), ("IN:4 OUT:4", 4.0), ("ф4 mm ( ф8 mm Internal)", 4.0), ("IN ： 17mm", 17.0), ("5mm", 5.0)):
        assert normalise_record({"Shaft Diameter": value}, "motor")[0] == {"shaft_mm": shaft}, value
    for value in ("0.8mm or 1mm", "Φ1mm or Φ1.5mm"):
        assert normalise_record({"Shaft Diameter": value}, "motor") == ({}, {"Shaft Diameter": value}), value
    assert normalise_record({"Wheelbase": "65mm"}, "frame")[0] == {"wheelbase_mm": 65.0}
    assert grams("3.8g or 4g") is None and capacity_mah("2200mAh or 2600mAh") is None


def test_weight_lines_are_read_together_never_by_their_place():
    """E1 (the cable weights): a weight stated without the part's cables, wires, leads or connectors is no part's mass, in its key or its
    value, and stays raw with a note: T-Motor's saved U3 store page prints 'Weight Including Cables: 128g' and 'Weight Excluding
    Cables: 97g' (the U5 'Weight Excluding Cabl es'), and the record filed the last line read, 97 g; it is 128 g now. The weight lines
    are read together, each statement of them as `grams` reads a value, and the part's mass is its weight as delivered (DECISIONS.md
    section 6): its weight with its own cables where the page states it, else the weight stated for the part; a weight with the
    packing never is; and statements that disagree file no mass, the note naming each, since none is picked by its place: TBS's Lucid
    stack prints its flight controller's 'Weight: 4.51g' and its ESC's '13.81g, 19g incl.
    brackets', RadioLink's MiniPix 'Weight: 16g(0.56oz) without wire' and 'Weight(With wires): 15g(0.53oz), 86g(3.03oz when all the
    connect wires included)'. A page that weighs the part only without its cables (EMAX's E3-2812: 'Weight: 72 g without silicone
    wire' and 'Weight (without silicone wire): 72 g') files no mass. One value that states the part's weight and its weight with its
    wires files the latter ('29 g (42 g with Wires/Bullets)', KDE's, 42 g), and the mass's note lists every weight the page states
    (29 g and 42 g), so a calculator's 29 g is no conflict (`page_weights`, `validate.cross_source_conflicts`). On a part that is no
    propeller one
    propeller's weight is a component's (T-Motor's Air Gear set: 'Weight (Single Propeller): 3.36g', filed as the set's mass before).
    The strings are the saved pages'; the two weight pages of tests/fixtures/ingest/normaliser_forms.json are synthetic."""
    u3 = {"Weight Including Cables": "128g", "Weight Excluding Cables": "97g"}
    assert canonical_key("Weight Excluding Cables", "motor") is None and canonical_key("Weight Excluding Cabl es", "motor") is None
    assert canonical_key("Weight (excluding cable)", "motor") is None and canonical_key("Weight Including Cables", "motor") == "mass_g"
    typed, raw = normalise_record(u3, "motor")
    assert typed == {"mass_g": 128.0} and raw == {"Weight Excluding Cables": "97g"}
    assert derive_fields("motor", typed, raw, None, u3).notes == {"mass_g": "mass_g 128 as printed in 'Weight Including Cables: 128g', the part's weight with its cables; "
                                                                             "'Weight Excluding Cables: 97g' weighs the part without its cables, no part's mass, and stays raw; "
                                                                             "weights the page states: 97 g, 128 g"}
    kde = {"Motor Weight": "29 g (42 g with Wires/Bullets)"}  # the saved KDE2306XF-2050 page
    typed, raw = normalise_record(kde, "motor")
    note = derive_fields("motor", typed, raw, None, kde).notes["mass_g"]
    assert typed == {"mass_g": 42.0} and note == ("mass_g 42 as printed in 'Motor Weight: 29 g (42 g with Wires/Bullets)', the part's weight with its cables; "
                                                  "the line's 29 g weighs it without them; weights the page states: 29 g, 42 g") and page_weights(note) == [("29", "g"), ("42", "g")]
    tbs = {"Weight": "4.51g", "Weight:": "13.81g, 19g incl. brackets"}
    typed, raw = normalise_record(tbs, "stack")
    assert typed == {} and raw == tbs and derive_fields("stack", typed, raw, None, tbs).left_out == {
        "mass_g": "mass_g left out: the page's line 'Weight: 4.51g' gives 4.51 g, the page's line 'Weight:: 13.81g, 19g incl. brackets' gives 13.81 g and 19 g, "
                  "which disagree beyond the rounding of their printed figures; none is picked"}
    mini = {"Weight": "16g(0.56oz) without wire", "Weight(With wires)": "15g(0.53oz), 86g(3.03oz when all the connect wires included)"}
    assert normalise_record(mini, "flight_controller") == ({}, mini)
    emax = {"Weight": "72 g without silicone wire", "Weight (without silicone wire)": "72 g"}
    typed, raw = normalise_record(emax, "motor")
    assert typed == {} and raw == emax and derive_fields("motor", typed, raw, None, emax).left_out == {
        "mass_g": "mass_g left out: the page weighs the part only without its cables ('Weight: 72 g without silicone wire' and 'Weight (without silicone wire): "
                  "72 g'), which is no part's mass"}
    hd = {"Net Weight": "5.2g (without cable)", "Weight": "22.3 g"}  # Lumenier's HDZero Freestyle V2 kit, which filed 5.2 g
    assert normalise_record(hd, "vtx") == ({"mass_g": 22.3}, {"Net Weight": "5.2g (without cable)"})
    combo = {"Weight (Incl. Cable)": "52±2g", "Weight (Single Propeller)": "3.36g"}
    assert normalise_record(combo, "powertrain") == ({"mass_g": 52.0}, {"Weight (Single Propeller)": "3.36g"})
    assert normalise_record({"Weight (Single Propeller)": "3.36g"}, "propeller")[0] == {"mass_g_each": 3.36}  # a propeller's own
    pages = FORMS["weight_pages"]
    plain = pages["plain_beside_with_cables"]
    assert normalise_record(plain, "motor") == ({"mass_g": 175.0}, {"Weight": "120 g"})
    assert normalise_record(pages["with_and_without_in_one_value"], "motor")[0] == {"mass_g": 40.0}
    for value, g in (("29 g (42 g with Wires/Bullets)", 42.0), ("300 g (325 g with Wire Leads)", 325.0), ("43g with cable, 18g without", 43.0),
                     ("3g (N.W.), 41g(G.W)", 3.0), ("5.3g (.19 oz)", 5.3),
                     ("315g / 0.69lb", 315.0), ("16g(0.56oz)", 16.0), ("52±2g", 52.0), ("120 g ± 1 g", 120.0), ("209g including wires and connector.", 209.0),
                     ("12.2g(0.43oz), 42.8g(1.5oz when all the connect wires included)", 42.8), ("46g Weight (incl. cables)", 46.0),
                     ("142.7 with 30cm SR wires", 142.7)):  # Lumenier's Avenger 3120 page: a bare figure, and 'with' is no unit
        assert grams(value) == g, value
    for value in ("16g(0.56oz) without wire", "Approx. 5g without wires", "222g excl. cables", "13.7g (W/O Silicone Wire)", "38g (1.31oz)",
                  "632g (not Including wire and connector)",
                  "253g/256g net version", "3.7g (Regular) / 5g (Long)", "PCB: 20g, Printed Shell: 32g", "101g（X7+ Pro：105g）",
                  "Excluding Anti-Vibration Board: 177 g Including Anti-Vibration Board: 197 g", "1.00g (without antennas), 3.30g (with antennas)"):
        assert grams(value) is None, value


def test_a_capacity_reads_in_its_printed_unit_and_its_statements_agree():
    """E2: a pack's charge is read in its printed unit, Ah times 1000: Lumenier's NAV Amprius packs print 'Capacity: 6.0Ah (6,000mAh) /
    133Wh' (the 6000mAh 6S page filed 6.0 mAh on main); the two statements agree, 6.0 Ah standing for 5.95 to 6.05 Ah, so the
    capacity is 6000 mAh; the energy in Wh is never a charge ('Battery Capacity: 48.84Wh' reads nothing). Two charges that disagree
    ('2200mAh / 2600mAh', synthetic) name none. The saved page is read through the Lumenier adapter in
    tests_scrape/test_normalise.py."""
    assert capacity_mah("6.0Ah (6,000mAh)\u00a0 / 133Wh") == 6000.0 and capacity_mah("12.0Ah (12,000mAh) / 266 Wh") == 12000.0
    assert capacity_mah("10200 mAh 7.4V 2S Li-ion 75.48 Wh") == 10200.0 and capacity_mah("10Ah") == 10000.0
    assert capacity_mah("48.84Wh") is None and capacity_mah("133.2 Wh") is None and capacity_mah(FORMS["capacity_lines"]["two_charges"]) is None
    assert normalise_record({"Capacity": "6.0Ah (6,000mAh)\u00a0 / 133Wh"}, "battery")[0] == {"capacity_mah": 6000.0}  # as printed, a no-break space


def test_values_are_read_in_their_printed_unit_and_what_is_not_read_stays_raw():
    """Currents in A or mA and powers in W or kW are read in the field's unit ('Maximum current: 72mA', an iFlight page's line, is 0.072
    A, not 72); a figure in another unit ('25mW') reads nothing and stays raw, as does a count before a multiplication sign and a figure,
    whatever the sign ('4x 60A', '4×60A', '4*60A': a 4-in-1 ESC's four channels, no 4 A; '2 × 15g' is no 2 g), and a 'Dimension' of two
    figures (a motor's diameter and height, no box), which was dropped. CNHL's 'Motor Output Wires: 3 × 18AWG × 100mm' (a saved ESC page)
    names wires, not motor outputs. Nothing a page states is lost. A figure reads as `number` reads it (CAT-036) in every unit: a comma
    before three digits groups thousands ('2,485 W (180 s)', KDE's peak power, is 2485 W), any other is a decimal comma ('1,5 A'). The
    no-load current keeps the test voltage its own value states ('0.6A@10V', CAT-037)."""
    assert normalise_record({"Maximum current": "72mA", "No load current": "0.6A@10V", "Max Power": "1.2kW"}, "motor") == \
        ({"max_current_a": 0.072, "io_a": 0.6, "io_at_v": 10.0, "max_power_w": 1200.0}, {})
    assert normalise_record({"Max Power": "2,485 W (180 s)", "Max Current": "1,5 A"}, "motor")[0] == {"max_power_w": 2485.0, "max_current_a": 1.5}
    assert normalise_record({"Rated current": "250 mA", "Burst Current": "35.08 A (10s)"}, "esc")[0] == {"cont_current_a": 0.25, "burst_current_a": 35.08}
    assert normalise_record({"Continuous Current": "30 Amperes", "Max Power": "2.2 kilowatts"}, "motor")[0] == {"max_current_a": 30.0, "max_power_w": 2200.0}
    for pairs, category in (({"Max Power": "25mW"}, "vtx"), ({"Continuous Current": "4x 60A"}, "esc"), ({"Dimension": "φ29.08*32.6mm"}, "motor"),
                            ({"Continuous Current": "4×60A"}, "esc"), ({"Continuous Current": "4*60A"}, "esc"), ({"Weight": "2 × 15g"}, "esc"),
                            ({"Weight": "2*15g"}, "motor"), ({"Capacity": "2 × 2200mAh"}, "battery"), ({"Max Power": "2 × 1200W"}, "motor"),
                            ({"Motor Output Wires": "3 × 18AWG × 100mm"}, "esc")):
        assert normalise_record(pairs, category) == ({}, pairs), pairs
    assert normalise_record({"Dimension": "117 × 38 × 36mm"}, "battery")[0] == {"dims": {"l_mm": 117.0, "w_mm": 38.0, "h_mm": 36.0}}


def test_a_field_every_kv_variant_states_alike_is_the_parts():
    """A page of several KV variants read as one record states a field for the part where every variant states it alike in a line of
    its own: EMAX's E3 2812 page prints 'Battery cells - 920KV: 3-6S' and 'Battery cells - 1150KV: 3-6S', the part's 3 to 6 cells; its E3
    1407 page 'Battery cells - 2800KV: 4S' beside 'Battery cells - 3300KV / 4100KV: 3-4S', no count of the part (the 2800KV variant takes
    4S alone). Each variant's own record reads its own line. The strings are the saved pages'."""
    e3_2812 = {"Battery cells - 920KV": "3-6S", "Battery cells - 1150KV": "3-6S", "KV Options": "920KV, 1150KV", "Battery": "3-6S"}
    f, u = normalise_record(e3_2812, "motor")
    assert (f["cells_min"], f["cells_max"]) == (3, 6) and "kv" not in f and u["Battery cells - 1150KV"] == "3-6S"
    e3_1407 = {"Battery cells - 2800KV": "4S", "Battery cells - 3300KV / 4100KV": "3-4S", "KV Options": "2800KV, 3300KV, 4100KV"}
    f, u = normalise_record(e3_1407, "motor")
    assert "cells_min" not in f and "cells_max" not in f and u == e3_1407
    assert [(lab, normalise_record(pairs, "motor")[0]) for lab, pairs in kv_variants(e3_1407)] == [
        ("2800KV", {"kv": 2800.0, "cells_min": 4, "cells_max": 4}), ("3300KV", {"kv": 3300.0, "cells_min": 3, "cells_max": 4}),
        ("4100KV", {"kv": 4100.0, "cells_min": 3, "cells_max": 4})]


def test_a_value_that_states_two_figures_of_one_quantity_files_none():
    """Review 3, P2: a current, a power and a resistance are read through their statements, as weights and charges are: two figures of
    one quantity that disagree, or a range, file none and the line stays raw. iFlight's Defender 16 page ('Model: Defender 16 1002
    Motor/ 1103 Motor') prints two motors' figures on each line; TBS's Podracer 1505 a range of peak currents; T-Motor's U8II Pro a
    range of resistances. A box is the one 'AxBxC' form a value prints, never read across a '/', a diameter (φ) or a tolerance: the
    Defender 16's two motors' sizes, iFlight's XING2 2405 ('φ31*31.9mm/31*16.9mm', two motors' diameter and height) and the 12 iFlight
    boards that print a tolerance where a height would stand ('52*45.5mm±1', the Borg 60 ESC's). The strings are the saved pages'."""
    for key, value, category in (("Interphase Resistance", "269mΩ/164.7mΩ", "motor"), ("Max Watt", "53.2W/121.6W", "motor"),
                                 ("Peak Current", "6.87A/10.58A", "motor"), ("Dimension", "12.5*12.5mm/13.3*13mm", "motor"),
                                 ("Peak Current", "12A - 15A", "motor"), ("Internal Resistance", "134-141mΩ", "motor"),
                                 ("Dimension", "φ31*31.9mm/31*16.9mm", "motor"), ("Dimensions", "52*45.5mm±1", "esc"),
                                 ("Dimensions", "34x28.5mm±1", "esc")):
        assert normalise_record({key: value}, category) == ({}, {key: value}), value
    # one figure of the quantity beside another quantity, or the same figure printed twice, is read
    assert normalise_record({"NO Load Current": "0.6A/22.2V"}, "motor")[0] == {"io_a": 0.6, "io_at_v": 22.2}  # iFlight's eX8108 105KV
    assert resistance_ohms("80±5mΩ") == 0.08 and resistance_ohms("140±10m Ω (Lead Wire300mm）") == 0.14  # T-Motor's U11 II and Air Gear 355
    assert normalise_record({"Max Power (180S)": "238W"}, "powertrain")[0] == {"max_power_w": 238.0}


def test_a_propeller_bound_sets_the_largest_size_alone():
    """Review 3, P3: a figure the page marks as a bound ('Up to', 'Maximum') sets prop_max_in only, and a figure rated under a condition
    ('5" Maximum on 6S') sets nothing: KDE's 'Propeller Size: Up to 8" ( 5" Maximum on 6S )' (the KDE2306XF-2050, filed 5 to 8 in
    before) and 'Propeller Blade Size: Up to 30.5"-TP ( 24.5"-DP Maximum on 14S)' (the KDE6213XF-108, filed 24.5 to 30.5 in) name
    motors for propellers up to 8 and 30.5 in and no smallest size, which the search and the compatibility rules would hold against
    every smaller propeller. A line with figures the reader cannot read reads nothing: T-Motor's MN501 S 'Propeller Recommendation:
    14-15 / 20-22"' (filed 20 to 22 in) and MN4112 'P15 17"/T16*8"' (filed 16 to 17 in). A motor's lines read together give the widest
    range they describe, so a bound beside the propeller the page recommends leaves no smallest size. The strings are the saved
    pages'."""
    for value in ('Up to 8" (5" Maximum on 6S)', 'Up to 8" ( 6" Maximum on 4S )'):
        assert normalise_record({"Propeller Size": value}, "motor") == ({"prop_max_in": 8.0}, {}), value
    assert normalise_record({"Propeller Blade Size": 'Up to 30.5"-TP ( 24.5"-DP Maximum on 14S)'}, "motor")[0] == {"prop_max_in": 30.5}
    for value in ('14-15 / 20-22"', 'P15 17"/T16*8"'):
        assert normalise_record({"Propeller Recommendation": value}, "motor") == ({}, {"Propeller Recommendation": value}), value
    both = {"Recommended Propeller": 'KDE Direct 27.5" x 8.9 Dual-Propeller Blades', "Propeller Blade Size": 'Up to 30.5"-TP ( 24.5"-DP Maximum on 14S)'}
    assert normalise_record(both, "motor") == ({"prop_max_in": 30.5}, {})
    assert normalise_record({"Propeller Recommendation": '20-22"'}, "motor")[0] == {"prop_min_in": 20.0, "prop_max_in": 22.0}  # a range is read


def test_a_current_is_read_for_the_window_it_is_rated_over():
    """E3: a burst current is the short one, rated over `BURST_WINDOW_S` (an ESC's or a pack's 10 s figure) or less; a current rated
    over a longer window is a sustained rating and never fills the burst field, and a burst never fills a sustained one. A key's window
    names its field: a combo set's 'Peak Current(180s): 15A' is the motor's rated maximum and its 'Peak Current(10s): 30A' the ESC's
    burst (T-Motor's Air Gear 355, read whole in tests_scrape/test_normalise.py); a value's window picks the statements a field takes:
    'Peak current: 70A x 4, 60 seconds' (Lumenier's and TBS's ESC pages) and 'Peak Current: 120A, 30 seconds' (TBS) name no burst and
    stay raw with a note, and SIYI's 'Max. Current: 150 A (Peak Current 3s)' no sustained maximum. Of a continuous current's statements,
    the one rated over the longest window: TBS's 'Rated current: 200A, 600 seconds, 580A 10 seconds (With airflow:33m/s)' is 200 A. The
    strings are the saved pages', but for a motor's 10 s figure, labels printed before their figures and a cell count in a key's bracket
    (synthetic, tests/fixtures/ingest/normaliser_forms.json): a time in seconds is a lower-case 's', so 'Max Current (6S): 35A' rates the
    motor on six cells, over no window, and is its rated maximum, never a burst."""
    assert normalise_record({"Peak Current(180s)": "15A", "Peak Current(10s)": "30A"}, "powertrain") == ({"max_current_a": 15.0, "burst_current_a": 30.0}, {})
    cells = dict([FORMS["current_lines"]["cells_in_the_key"]])
    assert normalise_record(cells, "motor") == ({"max_current_a": 35.0}, {}) and derive_fields("motor", {"max_current_a": 35.0}, {}, None, cells).left_out == {}
    assert normalise_record({"Peak Current(120s)": "135A", "Peak Current(10S)": "300A"}, "powertrain")[0] == {"max_current_a": 135.0, "burst_current_a": 300.0}
    assert normalise_record({"Peak Current（180s）": "55A"}, "motor")[0] == {"max_current_a": 55.0}  # T-Motor's MN505 S, a motor's own rating
    assert normalise_record({"Maximum Continuous Current*": "20 A (180 s)"}, "motor")[0] == {"max_current_a": 20.0}  # KDE's KDE6213XF-108
    for key, value, category in (("Peak current", "70A x 4, 60 seconds", "esc"), ("Peak Current:", "120A, 30 seconds", "esc"),
                                 ("Peak Current:", "85A x 4, 30 seconds", "stack"), ("Max. Current", "150 A (Peak Current 3s)", "powertrain")):
        assert normalise_record({key: value}, category) == ({}, {key: value}), value
    for key, value, category, field, amps in (("Peak Current:", "85A x 4, 10 seconds", "esc", "burst_current_a", 85.0),
                                              ("Burst Current", "45A(5seconds)", "flight_controller", "burst_current_a", 45.0),
                                              ("Peak Current", "70A per ESC / 10 seconds", "esc", "burst_current_a", 70.0),
                                              ("Peak current", "220A (3s/good cooling space)", "esc", "burst_current_a", 220.0),
                                              ("Rated Current", "60A x 4 (60 seconds)", "esc", "cont_current_a", 60.0),
                                              ("Rated current:", "200A, 600 seconds, 580A 10 seconds (With airflow:33m/s)", "esc", "cont_current_a", 200.0),
                                              ("Rated current:", "70A, 60 seconds, 90A 40 seconds", "esc", "cont_current_a", 70.0)):
        assert normalise_record({key: value}, category)[0] == {field: amps}, value
    motor_burst = FORMS["current_lines"]["burst_on_a_motor"]
    assert canonical_key(motor_burst[0], "motor") is None and normalise_record(dict([motor_burst]), "motor") == ({}, dict([motor_burst]))
    notes = {cat: derive_fields(cat, {}, {k: v}, None, {k: v}).left_out for k, v, cat in (
        ("Peak current", "70A x 4, 60 seconds", "esc"), ("Max. Current", "150 A (Peak Current 3s)", "powertrain"), (*motor_burst, "motor"))}
    assert notes["esc"] == {"burst_current_a": "burst_current_a left out: the page's line 'Peak current: 70A x 4, 60 seconds' rates the current "
                                                "over 60 s, a sustained rating, never a burst (a burst is rated over 10 s or less)"}
    assert notes["powertrain"] == {"max_current_a": "max_current_a left out: the page's line 'Max. Current: 150 A (Peak Current 3s)' rates the "
                                                    "current over 3 s, a burst, never a sustained rating"}
    assert notes["motor"]["max_current_a"].endswith("a burst, never a sustained rating, and the part's record holds no burst current")


def test_a_current_line_files_the_statement_its_field_means():
    """DECISIONS.md section 6: a field holds the page's statement of what the field means. A continuous current is the figure the line
    calls continuous, never the peak beside it (CNHL's 'Current Rating: 80A continuous / 520A peak.'), and an ESC's current is one
    channel's (`ESC.cont_current_a`), never the 4-in-1 total beside it (SpeedyBee's 'Continuous Current: 55A (per channel) / 220A
    (4-in-1)'; '50Ax4', Lumenier's SpeedyBee F7 V3 stack page, is 50 A a channel). Two versions' figures on one line name none (CNHL's
    'Continuous Current: 140A version: 140A 80A version: 80A', and its 'Peak Current: 140A version: 880A 80A version: 520A', whose
    first figure, the version's name, was filed as the burst). The strings are the saved pages', but for labels printed before their
    figures (synthetic)."""
    for key, value, amps in (("Current Rating", "80A continuous / 520A peak.", 80.0), ("Current rating", "25A continuous / 40A peak for 10 seconds.", 25.0),
                             ("Current Rating", "15A continuous, 30A peak.", 15.0), ("Current rating", "180A continuous / 260A burst.", 180.0),
                             (*FORMS["current_lines"]["labels_before_figures"], 25.0)):
        assert normalise_record({key: value}, "esc")[0] == {"cont_current_a": amps}, value
    assert normalise_record({"Continuous Current": "55A (per channel) / 220A (4-in-1)"}, "stack")[0] == {"cont_current_a": 55.0}
    assert normalise_record({"Continuous Current": "50Ax4"}, "stack")[0] == {"cont_current_a": 50.0}
    for key, value in (("Continuous Current", "140A version: 140A 80A version: 80A"), ("Peak Current", "140A version: 880A 80A version: 520A")):
        assert normalise_record({key: value}, "esc") == ({}, {key: value}), value


def test_a_key_names_the_processor_and_the_uarts_a_board_has_never_a_thing_beside_them():
    """E2: a key that names the processor's supply or another thing of it is never the processor: SpeedyBee's F405 V5 stack prints 'MCU
    & Gyro Power: Independent LDO' beside 'MCU: STM32F405' (the stack's processor was 'Independent LDO', the last line read; the page is
    read whole in tests_scrape/test_normalise.py), an ArduPilot board 'MCU PINS: DMA', a PX4 board 'mcuboot: MCUboot bootloader' and a TBS
    GPS module 'MCU header: 3V3, TXO, RXI, ...'. A UART count is the figure a value states first, else the UARTs it names: 'UART 1, UART
    2, UART 3 (For RX), UART 4(For VTX)' (Happymodel's X14) is 4 and TBS's 'UART1 / UART2 / UART3 / UART5(reserved)' 4, both read as 1
    before; counts for several variants ('Whoop: 3 AIO: 4 Toothpick: 4', ArduPilot's BETAFPV F405) name none; a key naming one port
    ('UART5: /dev/ttyS3', a PX4 port table) or the UART's logic level ('UART Interface: 3.3V UART') names no count. The strings are the
    saved pages'."""
    for key in ("MCU & Gyro Power", "MCU PINS", "mcuboot", "MCU header"):
        assert canonical_key(key, "flight_controller") is None, key
    assert normalise_record({"MCU": "STM32F405", "MCU & Gyro Power": "Independent LDO"}, "stack") == ({"mcu": "STM32F405"}, {"MCU & Gyro Power": "Independent LDO"})
    for value, count in (("UART 1, UART 2, UART 3 (For RX), UART 4(For VTX)", 4), ("UART1 / UART2 / UART3 / UART5(reserved)", 4),
                         ("6 sets(UART1, UART2, UART3, UART4(Dedicated for Bluetooth connection)), UART5 (Dedicated for ESC telemetry),UART6", 6),
                         ("7 total (1, 2, 3, 4, 6, 7, 8) signal inversion ready", 7), ("Full UART * 4(UART1, UART2, UART3,UART4)", 4),
                         ("6 sets. UART1-6 with dedicated purposes", 6), *((form, 6) for form in FORMS["uart_ranges"])):
        assert uart_count(value) == count, value  # a range of names, 'UART1-UART6' and 'UART1~6' (synthetic), is six
    assert uart_count("Whoop: 3 AIO: 4 Toothpick: 4") is None
    for key, value in (("UART5", "/dev/ttyS3"), ("UART 6", "ESC Telemetry"), ("UART Interface", "3.3V UART"), ("UART-USB Converter for Upgrading Rover", "x1")):
        assert canonical_key(key, "flight_controller") is None and normalise_record({key: value}, "flight_controller") == ({}, {key: value}), key


def test_a_box_names_its_axes_and_a_remark_beside_a_side():
    """A box's sides may carry their axis or a remark: SpeedyBee's '39mm (L) × 39mm (W) × 4.9mm (H)' and '41(L) x 38(W) x 8.1(H)mm', SIYI's
    'L274 * W190 * H100 mm', '33.0mm (length) x 33.0mm (width) x 8mm (height)' and an ArduPilot board's '50mm x 50mm (without SMA
    connector) x 15mm' are each one box; a value that prints two boxes, a module's and its carrier's (PX4's Cube Orange: 'Cube: 38.25mm x
    38.25mm x 22.3mm Carrier: 94.5mm x 44.3mm x 17.3mm'), states no one box. The strings are the saved pages'."""
    for value, box in (("39mm (L) × 39mm (W) × 4.9mm (H)", (39.0, 39.0, 4.9)), ("41(L) x 38(W) x 8.1(H)mm", (41.0, 38.0, 8.1)),
                       ("L274 * W190 * H100 mm", (274.0, 190.0, 100.0)), ("33.0mm (length) x 33.0mm (width) x 8mm (height)", (33.0, 33.0, 8.0)),
                       ("50mm x 50mm (without SMA connector) x 15mm", (50.0, 50.0, 15.0)), ("60mmx18mmx8mm", (60.0, 18.0, 8.0))):
        assert dims_mm(value) == box, value
    assert dims_mm("Cube: 38.25mm x 38.25mm x 22.3mm Carrier: 94.5mm x 44.3mm x 17.3mm") is None
    assert dims_mm("Size: 37.5mm x 37.5mm Weight: 8g") is None  # two sides and a weight, no box


def test_a_controllers_motor_outputs_are_the_outputs_named_for_motors():
    """DECISIONS.md section 6: a controller's motor_outputs counts the outputs the page names for motors, never an LED or servo output
    beside them ('9x PWM outputs (8 motor, 1 LED)' is 8); a total the page does not split is read as stated; two different totals with no
    split between them file none, with both statements kept (synthetic lines, tests/fixtures/ingest/normaliser_forms.json)."""
    lines = FORMS["motor_output_lines"]
    assert normalise_record(dict([lines["split"]]), "flight_controller")[0] == {"motor_outputs": 8}
    assert normalise_record({"Motor Outputs": "8"}, "flight_controller")[0] == {"motor_outputs": 8}
    assert normalise_record(lines["two_totals"], "flight_controller") == ({}, lines["two_totals"])


def test_a_weight_printed_in_pounds_first_reads_its_grams():
    """A weight printed in pounds beside grams states one mass: 315 g (synthetic '0.69lb / 315g'; CNHL's Speedy Pizza 2200mAh 6S page
    prints '315g / 0.69lb'), the grams' statement leading, never the pounds converted (312.978 g)."""
    assert normalise_record(dict([FORMS["pound_first"]]), "battery")[0] == {"mass_g": 315.0}
    assert normalise_record({"Approx. Weight": "315g / 0.69lb"}, "battery")[0] == {"mass_g": 315.0}


def test_a_mass_or_a_charge_printed_as_a_range_files_none():
    """Review 4, P2: a mass or a charge printed as a range files none, as a current, a power and a resistance do: the line stays raw
    with a note, and no end of the range is picked (the light end understated the part). Lumenier's Micro AXII 2 antennas print 'Weight:
    1g to 2.5g depending on configuration' (and '3.8g to 5.5g ...', '1.03g to 2.8g ...'), each filed 1.0, 3.8 and 1.03 g, and CNHL's
    QuicRun WP-1625 'Weight: Approx. 23.5–24g' (23.5 g). A range anywhere in the value counts: '29g (29-31g with cables)' would file
    the range's 31 g as the weight with the cables. A tolerance is no range ('52±2g' is 52 g; '52+-2g', synthetic, too). The strings are
    the saved pages', but for the '+-' tolerance, the range after a weight and a range of charges
    (tests/fixtures/ingest/normaliser_forms.json)."""
    for value in ("1g to 2.5g depending on configuration", "3.8g to 5.5g depending on configuration", "1.03g to 2.8g depending on configuration",
                  "Approx. 23.5–24g"):
        assert grams(value) is None and normalise_record({"Weight": value}, "antenna") == ({}, {"Weight": value}), value
        assert derive_fields("antenna", {}, {"Weight": value}, None, {"Weight": value}).left_out["mass_g"] == (
            f"mass_g left out: 'Weight: {value}' prints a range of weights, no one weight (a part's mass is never picked from the range)")
    later = dict([FORMS["range_lines"]["later_range"]])
    assert normalise_record(later, "motor") == ({}, later) and derive_fields("motor", {}, later, None, later).left_out["mass_g"] == (
        "mass_g left out: 'Weight: 29g (29-31g with cables)' prints a range of weights, no one weight (a part's mass is never picked from the range)")
    assert grams("52±2g") == 52.0 and grams(FORMS["range_lines"]["tolerance_plus_minus"][1]) == 52.0 and grams("120 g ± 1 g") == 120.0
    charges = dict([FORMS["range_lines"]["charge_range"]])
    assert capacity_mah(charges["Capacity"]) is None and normalise_record(charges, "battery") == ({}, charges)
    assert derive_fields("battery", {}, charges, None, charges).left_out["capacity_mah"].endswith("prints a range, no one value")


def test_every_weight_a_note_lists_is_printed_as_the_page_prints_it():
    """A mass's note lists the page's weights in the unit and to the digit each is printed (DECISIONS.md section 6), whichever line
    states them, so a calculator's figure is compared at the precision the page printed (`page_weights`, `weight_span`): a propeller's
    piece weight in ounces is '0.13 oz', and two piece lines that disagree are named as printed; a weight under a key that weighs the
    part without its cables, in kilograms, is '1.45 kg'; never the grams converted from them. Synthetic forms
    (tests/fixtures/ingest/normaliser_forms.json)."""
    forms = FORMS["weights_as_printed"]
    pieces = forms["piece_in_ounces"]
    typed, raw = normalise_record(pieces, "propeller")
    note = derive_fields("propeller", typed, raw, None, pieces).notes["mass_g_each"]
    assert typed == {"mass_g_each": 3.685} and raw == {} and note == (
        "mass_g_each 3.685 as printed in 'Weight per prop: 0.13oz' and 'Weight: 3.7g/pc (2 pcs)'; weights the page states: 0.13 oz, 3.7 g")
    assert page_weights(note) == [("0.13", "oz"), ("3.7", "g")]
    apart = forms["pieces_that_disagree"]
    assert normalise_record(apart, "propeller") == ({}, apart) and derive_fields("propeller", {}, apart, None, apart).left_out["mass_g_each"] == (
        "mass_g_each left out: the page's line 'Weight per prop: 0.13oz' gives 0.13 oz, the page's line 'Weight: 3.9g/pc (2 pcs)' gives 3.9 g, "
        "which disagree beyond the rounding of their printed figures; none is picked")
    bare = forms["without_cables_in_kilograms"]
    typed, raw = normalise_record(bare, "motor")
    assert typed == {"mass_g": 1520.0} and raw == {"Weight Excluding Cables": "1.45kg"} and derive_fields("motor", typed, raw, None, bare).notes["mass_g"] == (
        "mass_g 1520 as printed in 'Weight: 1.52kg'; 'Weight Excluding Cables: 1.45kg' weighs the part without its cables, no part's mass, and "
        "stays raw; weights the page states: 1.45 kg, 1.52 kg")


def test_two_weights_with_their_tolerances_are_two_weights():
    """Review 4, P3: a later figure whose unit follows its tolerance takes that unit, so iFlight's Nazgul Evoque F5 V2 frame kit's
    'Weight: 240±5g (Squashed X) /242±5g(DeadCat)' prints two weights, one per variant, that disagree: no mass is filed (it filed 240 g,
    the first variant's) and the note names both. The string is the saved page's."""
    line = {"Weight": "240±5g (Squashed X) /242±5g(DeadCat)"}
    assert normalise_record(line, "frame") == ({}, line)
    assert derive_fields("frame", {}, line, None, line).left_out["mass_g"] == (
        "mass_g left out: the page's line 'Weight: 240±5g (Squashed X) /242±5g(DeadCat)' gives 240 g and 242 g, which disagree beyond the "
        "rounding of their printed figures; none is picked")


def test_a_kv_list_printed_with_the_unit_before_each_figure_names_no_kv():
    """Review 4, P4: a KV list whose figures print their unit before them, offered ('KV5500 or KV6200') or set apart by spaces alone
    ('KV23000 KV26000 KV28000'), names no one KV, as '900KV or 1050KV' does: Happymodel's EX1203, EX1204, SE0702, EX1404 and EX1202.5
    pages filed 5500, 5000, 23000, 2750 and 6400. The line stays raw and the variants are told apart. The strings are the saved pages'."""
    for value, labels in (("KV5500 or KV6200", ["5500KV", "6200KV"]), ("KV5000 or KV6500", ["5000KV", "6500KV"]),
                          ("KV23000 KV26000 KV28000", ["23000KV", "26000KV", "28000KV"]), ("KV2750 KV3500 KV4800", ["2750KV", "3500KV", "4800KV"]),
                          ("KV6400 KV8000 KV11000", ["6400KV", "8000KV", "11000KV"])):
        assert normalise_record({"KV option": value}, "motor") == ({}, {"KV option": value}), value
        assert split_kv_variants({"KV option": value, "Weight(g)": "4.7g"}).labels == labels, value
    assert kv_figures("KV5500 or KV6200") == {"5500KV", "6200KV"} and normalise_record({"KV Value": "KV400"}, "motor")[0] == {"kv": 400.0}  # T-Motor's MN2806


def test_a_propeller_bound_a_window_a_split_and_a_diameter_read_as_stated():
    """Review 4, P5: the rules round 3's mutants left untested. A figure under a condition bounds nothing: 'Propellers: Up to 9"; over
    7" requires good airflow' (a saved Lumenier ESC line) is up to 9 in; a burst is never the figure called continuous and a window in
    minutes is minutes; a no-load voltage travels from any of the current's lines; a box is never read across a diameter; a range
    reaching a decimal is a range. The strings but the Lumenier line are synthetic (tests/fixtures/ingest/normaliser_forms.json)."""
    assert propeller_range('Up to 9"; over 7" requires good airflow') == (None, 9.0)
    lines = FORMS["current_lines"]
    assert current_a(lines["burst_beside_continuous"], "burst_current_a") == 45.0 and current_a(lines["burst_beside_continuous"], "cont_current_a") == 35.0
    assert current_a(lines["window_in_minutes"], "burst_current_a") is None and current_a(lines["window_in_minutes"], "cont_current_a") == 70.0
    ranged = {"Max Current": lines["range_to_a_decimal"]}
    assert normalise_record(ranged, "motor") == ({}, ranged)
    f, _ = normalise_record({"No load current": "0.5 A", "Io (@10V)": "0.5 A"}, "motor")  # constructed: the voltage on the second line
    assert (f["io_a"], f["io_at_v"]) == (0.5, 10.0)
    assert dims_mm(FORMS["range_lines"]["box_on_a_diameter"]) is None


def test_an_output_total_that_counts_an_led_names_no_motor_outputs():
    """Review 4, P6 (DECISIONS.md section 6: never an LED or servo output): TBS's LUCID H7 flight controller and stack print 'PWM Outputs:
    13 channels, including a dedicated “LED” pad.', a total that counts an LED output and names none for motors: no motor_outputs (it
    filed 13), the line raw, a note. A total that names its motors stands ('12x Motor/Servo Outputs LED Strip Control Buzzer Output',
    Lumenier's, is 12), and a connector's size is no count (CNHL's 'Motor Output: 8.0mm female gold connectors', 'Motor Output
    Connectors: 6.5mm Gold Female'). The strings are the saved pages'."""
    line = {"PWM Outputs": "13 channels, including a dedicated “LED” pad."}
    assert normalise_record(line, "flight_controller") == ({}, line)
    assert derive_fields("flight_controller", {}, line, None, line).left_out["motor_outputs"] == (
        "motor_outputs left out: the page's line 'PWM Outputs: 13 channels, including a dedicated “LED” pad.' counts an output for no "
        "motor (an LED, servo or buzzer output) in its total and names no count for motors")
    assert normalise_record({"Outputs": "12x Motor/Servo Outputs LED Strip Control Buzzer Output"}, "flight_controller")[0] == {"motor_outputs": 12}
    for key, value in (("Motor Output", "8.0mm female gold connectors"), ("Motor Output Connectors", "6.5mm Gold Female")):
        assert normalise_record({key: value}, "esc") == ({}, {key: value}), value
    connectors = dict([FORMS["motor_output_lines"]["connector_count"]])  # synthetic: a connector key names no outputs, whatever it prints
    assert canonical_key("Motor Output Connectors", "esc") is None and normalise_record(connectors, "esc") == ({}, connectors)


def test_a_c_rating_files_the_figure_its_statement_names_never_one_picked_by_place():
    """Review 5, P1: a C-rating line is read statement by statement (`c_ratings`): a bare figure takes the C its sibling prints
    ('80/160C' is 80C and 160C), a figure its statement calls burst or peak is the burst, and the one figure no statement names is the
    continuous rating ('75C (150C Burst)' is 75 beside a burst of 150). Two figures nothing on the line tells apart file no continuous
    rating, never the second: EMAX's 850mAh 4S page prints 'Continuous Discharge Rate: 80/160C' (filed 160C as continuous) and titles
    the pack '80-160C'. A range files none, a burst's beside a figure included ('25-50C', '25 to 50C', '75C (100-150C Burst)'), and a
    bare figure beside one in amps is a current ('60/150A'); each
    line stays raw with a note. The EMAX strings are the saved page's; the others are synthetic
    (tests/fixtures/ingest/normaliser_forms.json); the saved CNHL and iFlight forms read as before."""
    emax = {"Continuous Discharge Rate": "80/160C"}
    assert c_ratings("80/160C") == ([(80.0, None), (160.0, None)], False) and normalise_record(emax, "battery") == ({}, emax)
    assert derive_fields("battery", {}, emax, None, emax).left_out["c_rating_cont"] == (
        "c_rating_cont left out: the page's line 'Continuous Discharge Rate: 80/160C' prints 80C and 160C and says of none which rating it is; "
        "none is picked")
    forms = FORMS["c_rating_lines"]
    for value in ("80-160C", *forms["ranges"]):
        line = {"Discharge Rate": value}
        assert c_ratings(value)[1] and normalise_record(line, "battery") == ({}, line), value
        assert derive_fields("battery", {}, line, None, line).left_out["c_rating_cont"] == (
            f"c_rating_cont left out: the page's line 'Discharge Rate: {value}' prints a range, no one value"), value
    for value, (cont, burst) in forms["burst_beside"].items():
        assert normalise_record({"Discharge Rate": value}, "battery") == ({"c_rating_cont": cont, "c_rating_burst": burst}, {}), value
    amps = {"Discharge Rate": forms["beside_amps"]}
    assert c_ratings(forms["beside_amps"]) == ([], False) and normalise_record(amps, "battery") == ({}, amps)
    for key, value, typed in (("Discharge Rate (Continuous/Burst)", "130C / 260C", {"c_rating_cont": 130.0, "c_rating_burst": 260.0}),
                              ("Discharge Rate", "90C Continual / 180C Burst", {"c_rating_cont": 90.0, "c_rating_burst": 180.0}),
                              ("Discharge rate", "150C", {"c_rating_cont": 150.0}), ("Discharge Rating", "60A - Burst 150A", {})):
        assert normalise_record({key: value}, "battery")[0] == typed, value


def test_a_title_names_a_packs_chemistry_only_on_a_record_that_is_a_pack():
    """Review 5, P3: the title's chemistry is filed only where the record is a pack: it states a capacity or a cell count, or the title
    names a charge. CNHL files ISDT's chargers as batteries and EMAX its straps and plugs; their titles name the pack the part is made
    for ('ISDT P30 8S LiPo Smart Dual DC Charger ...', 'EMAX LiPo Battery Strap', '... Plugs For RC Lipo Battery'), each filed chemistry
    lipo: no chemistry, a note why. A pack's title stands ('CNHL Racing Series 6200mAh 11.1V 3S 90C Lipo Battery ...'), and so does a
    title beside a record that states its capacity (constructed: the charger's title on a record with a capacity). The titles are the
    saved pages'."""
    for title in ("ISDT P30 8S LiPo Smart Dual DC Charger – 1000W Per Channel, 1500W Max, 30A ×2",
                  "2pcs EMAX LiPo Battery Strap with Buckle 250mm for RC FPV Racing Drone Fixed 12x250MM",
                  "★ Amass XT90 Male-Female Bullet Connector Plugs For RC Lipo Battery 140300490"):
        d = derive_fields("battery", {}, {}, title)
        assert d.fields == {} and d.left_out["chemistry"] == (
            f"chemistry left out: the title '{title}' names lipo, and neither the title nor the record states a pack (a capacity, a cell "
            "count or a charge in mAh): the part may be made for such a pack, not be one"), title
    pack = "CNHL Racing Series 6200mAh 11.1V 3S 90C Lipo Battery with 8.0mm Bullet Plug"
    assert derive_fields("battery", {}, {}, pack).fields == {"chemistry": "lipo"} and derive_fields("battery", {}, {}, pack).left_out == {}
    stated = derive_fields("battery", {"capacity_mah": 2200.0}, {}, "ISDT P30 8S LiPo Smart Dual DC Charger – 1000W Per Channel, 1500W Max, 30A ×2")
    assert stated.fields == {"chemistry": "lipo"}


def test_a_range_is_named_only_when_it_is_of_the_fields_quantity():
    """A line whose first figure opens a range of another quantity names no range of its own (`prints_range`): 'Weight: 2-6S 25g' and
    'Max Current: 3-6S 45A' print a range of cells, so neither reads (the first figure is no weight or current) and no note says the
    line prints a range of weights or currents; a range of the field's own unit is one ('1g to 2.5g', '12A - 15A'). Synthetic forms
    (tests/fixtures/ingest/normaliser_forms.json)."""
    for (key, value), category, field in ((FORMS["range_lines"]["cells_range_before_a_weight"], "motor", "mass_g"),
                                          (FORMS["current_lines"]["cells_range_before_a_current"], "motor", "max_current_a")):
        line = {key: value}
        assert normalise_record(line, category) == ({}, line) and field not in derive_fields(category, {}, line, None, line).left_out, value
    assert prints_range("1g to 2.5g depending on configuration", {"": 1.0, "g": 1.0}) and not prints_range("2-6S 25g", {"": 1.0, "g": 1.0})


def test_a_count_of_pieces_after_a_dash_is_no_end_of_a_range():
    """A figure after a dash that counts pieces ('32g - 4pcs', '1300 mAh - 4 pcs') is no other end of a range of the quantity: the
    weight is that of the pieces counted, so a propeller's one piece weighs 8 g (computed), and the charge is each pack's. Synthetic
    forms (tests/fixtures/ingest/normaliser_forms.json)."""
    weight, charge = FORMS["pieces_after_a_dash"]["weight"], FORMS["pieces_after_a_dash"]["charge"]
    assert grams(weight[1]) == 32.0 and weight_pieces(*weight) == 4 and capacity_mah(charge[1]) == 1300.0
    line = dict([weight])
    d = derive_fields("propeller", {}, line, None, line)
    assert d.fields == {"mass_g_each": 8.0} and d.notes["mass_g_each"] == "mass_g_each 8: 'Weight: 32g - 4pcs' divided by its 4 pieces"
    assert normalise_record(dict([charge]), "battery")[0] == {"capacity_mah": 1300.0}


def test_figures_set_apart_by_a_space_are_two_figures_and_a_kv_line_of_two_names_no_kv():
    """Figures set apart by a space are two figures, never one ('KV16000 19000' read 1600019000 and '2300 2750' 23002750): a space
    groups thousands only between a leading group of one to three digits and groups of three ('1 350' is 1350). A KV line that prints
    two KV figures names no KV, marked or bare ('KV16000 19000', how Happymodel's SE0603 title names its two KVs; '2300 2750'; '1404
    KV4600', a stator code beside the KV), and a run whose first figure is marked lists its variants ('KV16000 19000' is 16000KV and
    19000KV); a figure in brackets, another unit or a tolerance is none ('KV4600 (1404)' is 4600, '920KV ±5%' is 920). Synthetic forms
    (tests/fixtures/ingest/normaliser_forms.json)."""
    kv = FORMS["kv_figures_apart"]
    assert number("KV16000 19000") == 16000.0 and number("2300 2750") == 2300.0 and number("1 350") == 1350.0 and grams("1 350 g") == 1350.0
    for value, statements in ((kv["bare_after_marked"], [16000.0, 19000.0]), (kv["two_bare"], [2300.0, 2750.0]), (kv["bare_before_marked"], [1404.0, 4600.0])):
        assert kv_statements(value) == statements and normalise_record({"KV": value}, "motor") == ({}, {"KV": value}), value
    assert split_kv_variants({"KV": kv["bare_after_marked"], "Weight": "1.7g"}).labels == ["16000KV", "19000KV"]
    assert normalise_record({"KV": "KV4600 (1404)"}, "motor")[0] == {"kv": 4600.0} and normalise_record({"KV": "920KV ±5%"}, "motor")[0] == {"kv": 920.0}


def test_a_tolerance_spelled_plus_minus_after_a_box_is_read_as_a_tolerance():
    """A box followed by its tolerance is dimensions however the tolerance is spelled: '45*44*83+-1.5mm', '45*44*83+/-1.5mm' and
    '52*45.5+-1mm' are no propeller size (they read 45 x 44 x 83 and 52 x 45.5), as '45*44*83±1.5mm' is none, and the box is the same box
    in the unit printed after its tolerance (`dims_mm`: '3.6x3.6x0.8+-0.1cm' is 36 x 36 x 8 mm, as '3.6x3.6x0.8±0.1cm' is). Synthetic
    forms (tests/fixtures/ingest/normaliser_forms.json)."""
    spelled = FORMS["tolerance_spellings"]
    assert [printed_size(v) for v in spelled] == [None, None, None, None] and printed_size("45*44*83±1.5mm") is None
    boxes = [(45.0, 44.0, 83.0), (45.0, 44.0, 83.0), None, (36.0, 36.0, 8.0)]
    assert [dims_mm(v) for v in spelled] == boxes == [dims_mm(v.replace("+-", "±").replace("+/-", "±")) for v in spelled]


def test_a_propeller_bound_per_pack_a_line_in_mm_and_a_shaft_key_read_as_stated():
    """A bound stated for one pack holds for the figures stated for the others: 'Up to 6" on 4S, 5" on 6S' is up to 6 in, no smallest
    (it read 5 to 6). A figure under a key that prints mm is read in mm ('Recommended Prop (mm): 127' is 5 in; it read nothing and
    left the group no range). A key that names a shaft, its thread or a propeller adapter is no propeller line: 'Prop Shaft (mm): 5'
    beside 'Recommended Prop: 5-6 inch' stays raw and the range stands (it read the shaft as a 0.2 in propeller and wiped the range).
    Synthetic forms (tests/fixtures/ingest/normaliser_forms.json)."""
    lines = FORMS["propeller_lines"]
    bound = dict([lines["bound_per_pack"]])
    assert propeller_range(lines["bound_per_pack"][1]) == (None, 6.0) and normalise_record(bound, "motor") == ({"prop_max_in": 6.0}, {})
    assert normalise_record(dict([lines["metric_key"]]), "motor") == ({"prop_min_in": 5.0, "prop_max_in": 5.0}, {})
    shaft = lines["shaft_key_beside_a_range"]
    assert canonical_key("Prop Shaft (mm)", "motor") is None and canonical_key("Propeller Adapter (Right-hand)", "motor") is None
    assert normalise_record(shaft, "motor") == ({"prop_min_in": 5.0, "prop_max_in": 6.0}, {"Prop Shaft (mm)": "5"})
    assert derive_fields("motor", {"prop_min_in": 5.0, "prop_max_in": 6.0}, {"Prop Shaft (mm)": "5"}, None, shaft).left_out == {}
    assert propeller_range('Up to 8" ( 5" Maximum on 6S )') == (None, 8.0) and propeller_range('5"-6" (5" on 6S, 6" on 4S)') == (5.0, 6.0)


def test_a_propeller_is_sourced_with_its_size_blades_and_pack_count_sourced():
    """CAT-027: a propeller requires its diameter, pitch and blades (REQUIRED_FIELDS), and every spec field it carries needs a
    source, model defaults included: a blade count nobody stated (two) leaves it unsourced. A pack count nobody stated is no figure at all
    (DECISIONS.md section 6): it stays None, the part stays sourced, and the parts list counts propellers. Its mass is required (ENG-146),
    in `mass_g_each` or in `mass_g` alike (the mass table reads either): without either it is not sourced. An ESC's one channel likewise
    needs a source."""
    assert REQUIRED_FIELDS[Category.PROPELLER] == ["diameter_in", "pitch_in", "blades"] and required_any_for(Category.PROPELLER) == [("mass_g_each", "mass_g")]
    d = {"id": "RF-PRP-TEST0001", "category": "propeller", "brand": "HQProp", "mpn": "T3.6X3X3", "name": HQ_TITLE, "diameter_in": 3.6, "pitch_in": 3.0, "blades": 3,
         "mass_g_each": 2.4, "units_per_pack": 4, "provenance": _prov("diameter_in", "pitch_in", "blades", "mass_g_each", "units_per_pack")}
    p = parse_component(d)
    assert p.unsourced_fields(PUB) == [] and p.is_sourced(PUB) and parse_component(p.model_dump(mode="json")).is_sourced(PUB)
    no_pack = parse_component({k: v for k, v in d.items() if k != "units_per_pack"} | {"provenance": _prov("diameter_in", "pitch_in", "blades", "mass_g_each")})
    assert no_pack.units_per_pack is None and no_pack.unsourced_fields(PUB) == [] and no_pack.is_sourced(PUB)
    no_blades = parse_component({k: v for k, v in d.items() if k != "blades"} | {"provenance": _prov("diameter_in", "pitch_in", "mass_g_each", "units_per_pack")})
    assert no_blades.blades == 2 and no_blades.unsourced_fields(PUB) == ["blades"] and not no_blades.is_sourced(PUB)
    in_mass_g = parse_component({k: v for k, v in d.items() if k != "mass_g_each"} | {"mass_g": 2.4, "provenance": _prov("diameter_in", "pitch_in", "blades", "mass_g", "units_per_pack")})
    no_mass = parse_component({k: v for k, v in d.items() if k != "mass_g_each"} | {"provenance": _prov("diameter_in", "pitch_in", "blades", "units_per_pack")})
    assert in_mass_g.is_sourced(PUB) and not validate_all([in_mass_g]).errors(in_mass_g.id) and not no_mass.is_sourced(PUB)
    esc = {"id": "RF-ESC-TEST0001", "category": "esc", "brand": "x", "mpn": "y", "name": "n", "cont_current_a": 40.0, "mass_g": 30.0, "provenance": _prov("cont_current_a", "mass_g")}
    assert not parse_component(esc).is_sourced(PUB) and parse_component({**esc, "channels": 1, "provenance": _prov("cont_current_a", "channels", "mass_g")}).is_sourced(PUB)
    weightless = {k: v for k, v in esc.items() if k != "mass_g"} | {"channels": 1, "provenance": _prov("cont_current_a", "channels")}
    assert not parse_component(weightless).is_sourced(PUB)  # an ESC states its mass too (ENG-146)


def test_ingest_capture_files_what_the_title_and_pack_weight_state_with_a_note():
    """CAT-027 and CAT-026 through `ingest_capture`: a size printed in the manufacturer's title or in a size line is stated, the pack count
    the title gives ('(2CW+2CCW)') is computed, a pack weight is divided; a battery's chemistry from its title is stated and its voltage
    gives no count. Each such field's provenance carries the note, and the record's notes say it once. Without a title nothing is read
    from the part number: the slug's T36X3X3 dropped its decimal point, and T19X3X3 is HQProp's T1.9X3X3; printed in a line beside the
    name 'HQProp T3.6X3X3 ...', T36X3X3 stays raw and the part is 3.6 x 3 x 3, as the name prints it (CAT-027's 'T36X3X3')."""
    page = b"<html><body><p>Weight: 2.4g</p></body></html>"
    cap = _html_capture("https://hqprop.com/hqprop-t36x3x3-grey-2cw2ccw-poly-carbonate-15mm-p0567.html")
    rec = ingest_capture(cap, page, "propeller", "HQProp", "T36X3X3", "HQProp", PublisherClass.MANUFACTURER, Licence.UNKNOWN, HQ_TITLE)
    assert rec.fields == {"mass_g_each": 2.4, "diameter_in": 3.6, "pitch_in": 3.0, "blades": 3, "units_per_pack": 4} and rec.derivation is Derivation.PARSED_HTML
    assert rec.field_derivation == {"diameter_in": STATED, "pitch_in": STATED, "blades": STATED, "units_per_pack": COMPUTED} and len(rec.notes) == 2
    d = rec.to_component_dict()
    assert d["provenance"]["mass_g_each"]["derivation"] == "parsed_html" and "note" not in d["provenance"]["mass_g_each"]
    assert d["provenance"]["blades"]["derivation"] == "stated" and d["provenance"]["blades"]["note"] == rec.field_note["blades"] and HQ_TITLE in d["notes"]
    assert d["provenance"]["units_per_pack"] == {"source_id": rec.source.id, "derivation": "computed", "retrieved_at": "2026-10-10", "note": rec.field_note["units_per_pack"]}
    comp = parse_component(d)
    assert comp.is_sourced({rec.source.id: PublisherClass.MANUFACTURER}) and not validate_all([comp]).errors(comp.id) and comp.units_per_pack == 4
    for mpn in ("T36X3X3", "T19X3X3", "TJ5045"):
        untitled = ingest_capture(cap, page, "propeller", "HQProp", mpn, "HQProp", PublisherClass.MANUFACTURER)
        assert untitled.fields == {"mass_g_each": 2.4} and untitled.notes == [] and untitled.field_derivation == {}, mpn  # a part number is no size
    ethix = ingest_capture(_html_capture("https://hqprop.com/ethix-p2-p0459.html"), b"<html><body></body></html>", "propeller", "HQProp", "ETHIX-P2", "HQProp",
                           PublisherClass.MANUFACTURER, Licence.UNKNOWN, "Ethix P2 Pickle Prop (2CW+2CCW)-Poly Carbonate")
    assert ethix.fields == {"units_per_pack": 4}  # the title counts the pack and states no size
    stated = ingest_capture(_html_capture("https://hqprop.com/x-p0001.html"), b"<html><body><p>Propeller Diameter: 5.1 inch</p><p>Pitch: 2.9</p></body></html>", "propeller",
                            "HQProp", "5X4X3", "HQProp", PublisherClass.MANUFACTURER, Licence.UNKNOWN, "HQProp 5X4X3 (2CW+2CCW)")
    # the typed 5.1 lies in the title's 5 and stays; the typed pitch 2.9 and the title's 4 disagree: no pitch, the line back among the raw pairs
    assert stated.fields == {"diameter_in": 5.1, "blades": 3, "units_per_pack": 4} and stated.field_derivation == {"blades": STATED, "units_per_pack": COMPUTED}
    assert stated.unmapped == {"Pitch": "2.9"} and "pitch_in" not in stated.field_note and any(n.startswith("pitch_in left out: the page's line 'Pitch: 2.9'") for n in stated.notes)
    pieces = ingest_capture(_html_capture("https://hqprop.com/y-p0002.html"), b"<html><body><p>Size: 5146</p><p>Weight: 15.2g (4pcs)</p></body></html>", "propeller",
                            "HQProp", "Y", "HQProp", PublisherClass.MANUFACTURER)
    assert pieces.fields == {"mass_g_each": 3.8} and pieces.unmapped == {"Size": "5146"} and pieces.field_derivation == {"mass_g_each": COMPUTED}
    slugged = ingest_capture(cap, b"<html><body><p>Size: T36X3X3</p><p>Weight: 2.4g</p></body></html>", "propeller", "HQProp", "T36X3X3", "HQProp",
                             PublisherClass.MANUFACTURER, Licence.UNKNOWN, HQ_TITLE)
    assert slugged.fields == rec.fields and slugged.unmapped == {"Size": "T36X3X3"} and slugged.field_note == rec.field_note
    lined = ingest_capture(_html_capture("https://hqprop.com/z-p0003.html"), b"<html><body><p>Prop Size: 5x4.3x3</p></body></html>", "propeller", "HQProp", "Z",
                           "HQProp", PublisherClass.MANUFACTURER)
    assert lined.fields == {"diameter_in": 5.0, "pitch_in": 4.3, "blades": 3} and lined.unmapped == {} and set(lined.field_derivation.values()) == {STATED}
    assert lined.to_component_dict()["provenance"]["pitch_in"]["note"] == "diameter_in 5, pitch_in 4.3, blades 3 as printed in the page's line 'Prop Size: 5x4.3x3'"
    bat = ingest_capture(_html_capture("https://chinahobbyline.com/products/x"), b"<html><body><p>Capacity: 2200mAh</p><p>Nominal Voltage: 22.2V</p></body></html>", "battery",
                         "CNHL", "2201206PZ", "CNHL", PublisherClass.MANUFACTURER, Licence.UNKNOWN, "CNHL Speedy Pizza Series 2200mAh 120C LiPo Battery with XT60 Plug")
    assert bat.fields == {"capacity_mah": 2200.0, "chemistry": "lipo"} and bat.field_derivation == {"chemistry": STATED} and bat.unmapped == {"Nominal Voltage": "22.2V"}


def test_ingest_capture_variants_gives_one_motor_candidate_per_kv():
    """CAT-033: a motor page whose values read 'a / b' per KV becomes one candidate per variant, MPN and name suffixed with the KV as
    written, the shared values on each. Each variant's 'Input Volts' is typed as printed: '6S / 4S' gives each its cells, '24V / 16V' names
    no count and stays raw, so those variants lack cells and are not sourced. The one-record view keeps the per-KV values raw and says so;
    one KV means one candidate, as does a page of another part, which keeps its KV and per-KV values raw likewise."""
    cap = _html_capture("https://shop.iflight.com/xing2-2207-pro1464")
    html = f"<html><body>{XING_LINES.format(volts='24V / 16V')}</body></html>".encode()
    recs = ingest_capture_variants(cap, html, "motor", "iFlight", "XING2 2207", "iFlight", PublisherClass.MANUFACTURER, Licence.UNKNOWN, XING_TITLE)
    assert [r.mpn for r in recs] == ["XING2 2207 1855KV", "XING2 2207 2755KV"] and [r.name for r in recs] == [f"{XING_TITLE} 1855KV", f"{XING_TITLE} 2755KV"]
    assert recs[0].fields["kv"] == 1855 and recs[1].fields["kv"] == 2755 and [r.unmapped["Input Volts"] for r in recs] == ["24V", "16V"]
    assert all("cells_min" not in r.fields and "cells_max" not in r.fields and r.field_derivation == {} for r in recs)
    assert recs[0].fields["max_power_w"] == 841.9 and recs[1].fields["rm_ohm"] == 0.0415 and all(r.fields["mass_g"] == 31.6 and r.unmapped["Lead"] == "160mm/20AWG" for r in recs)
    assert len({r.component_id() for r in recs}) == 2 and all(r.source.id == recs[0].source.id and r.derivation is Derivation.PARSED_HTML and r.capture is cap for r in recs)
    assert all(any("KV variants" in n and "1855KV" in n for n in r.notes) for r in recs)
    assert not any(parse_component(r.to_component_dict()).is_sourced({r.source.id: PublisherClass.MANUFACTURER}) for r in recs)  # cells_min, cells_max missing
    counted = ingest_capture_variants(cap, f"<html><body>{XING_LINES.format(volts='6S / 4S')}</body></html>".encode(), "motor", "iFlight", "XING2 2207", "iFlight",
                                      PublisherClass.MANUFACTURER)
    assert [(r.fields["cells_min"], r.fields["cells_max"]) for r in counted] == [(6, 6), (4, 4)] and all(r.field_derivation == {} and "Input Volts" not in r.unmapped for r in counted)
    assert all(parse_component(r.to_component_dict()).is_sourced({r.source.id: PublisherClass.MANUFACTURER}) for r in counted)
    one = ingest_capture(cap, html, "motor", "iFlight", "XING2 2207", "iFlight", PublisherClass.MANUFACTURER, Licence.UNKNOWN, XING_TITLE)
    assert "kv" not in one.fields and "cells_min" not in one.fields and one.unmapped["Input Volts"] == "24V / 16V" and any("2 KV variants" in n for n in one.notes)
    assert not any("ingest_capture_variants" in n for n in one.notes)  # the one record cannot tell whether its adapter splits the page
    single = ingest_capture_variants(cap, b"<html><body><p>KV: 1700KV</p><p>Weight: 30g</p></body></html>", "motor", "iFlight", "XING2 2306", "iFlight", PublisherClass.MANUFACTURER)
    assert len(single) == 1 and single[0].mpn == "XING2 2306" and single[0].fields == {"kv": 1700.0, "mass_g": 30.0} and single[0].notes == []
    other = ingest_capture_variants(cap, html, "powertrain", "iFlight", "XING2 2207", "iFlight", PublisherClass.MANUFACTURER)
    assert len(other) == 1 and other[0].mpn == "XING2 2207" and "kv" not in other[0].fields and "rm_ohm" not in other[0].fields
    assert any("2 KV variants" in n and "ingest_capture_variants" not in n for n in other[0].notes)


def test_promote_takes_a_propeller_that_states_its_size_blades_and_pack_count(tmp_path, capsys):
    """CAT-027 through the promote command: a propeller with its size and pack count from the title and its weight from the page becomes a
    sourced component with four propellers per pack, saved and loaded back with each provenance note; one whose page states no weight
    is held with the reason (a propeller states its mass, ENG-146); one whose title states no pack count promotes with no pack size
    (DECISIONS.md section 6)."""
    cap = _html_capture("https://hqprop.com/hqprop-t36x3x3-grey-2cw2ccw-poly-carbonate-15mm-p0567.html")
    weighed = b"<html><body><p>Weight: 2.4g</p></body></html>"
    rec = ingest_capture(cap, weighed, "propeller", "HQProp", "T36X3X3", "HQProp", PublisherClass.MANUFACTURER, Licence.UNKNOWN, HQ_TITLE)
    light = ingest_capture(_html_capture("https://hqprop.com/hqprop-5x4x3-p0001.html"), b"<html><body></body></html>", "propeller", "HQProp", "5X4X3", "HQProp",
                           PublisherClass.MANUFACTURER, Licence.UNKNOWN, "HQProp 5X4X3 (2CW+2CCW)-Poly Carbonate")
    uncounted = ingest_capture(_html_capture("https://hqprop.com/hqprop-7x45x3-p0324.html"), weighed, "propeller", "HQProp", "7X4.5X3", "HQProp",
                               PublisherClass.MANUFACTURER, Licence.UNKNOWN, "HQProp 7x4.5x3")  # states blades, no pack count
    (tmp_path / "cand").mkdir()
    write_candidates([rec, light, uncounted], tmp_path / "cand" / "props.json")
    assert ingest_main(["promote", "--candidates", str(tmp_path / "cand"), "--out", str(tmp_path / "sourced")]) == 0
    out = capsys.readouterr().out
    assert "promoted 2, held 1" in out and f"held {light.component_id()}: missing required field 'mass_g_each' or 'mass_g'" in out
    cat = Catalogue.load_dir(tmp_path / "sourced")
    prop = cat.get(rec.component_id())
    assert cat.is_sourced(prop) and prop.diameter_in == 3.6 and prop.blades == 3 and prop.mass_g_each == 2.4 and prop.units_per_pack == 4
    assert prop.provenance["units_per_pack"].derivation is COMPUTED and prop.provenance["units_per_pack"].note == rec.field_note["units_per_pack"]
    assert prop.provenance["diameter_in"].derivation is STATED and set(cat.components) == {rec.component_id(), uncounted.component_id()}
    assert cat.get(uncounted.component_id()).units_per_pack is None  # no pack size stated, none assumed
