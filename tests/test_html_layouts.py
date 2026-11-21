"""Package html-layouts (CAT-025, CAT-032, the html_tables share of CAT-028, CAT-040): the HTML layouts the engine's page parser reads.
'Key: value' lines separated by <br> inside a <div>, a one-line <div> read only as one line of a run, nested lists read item by item,
a key whose value follows on the next line or in a list of one line read as one statement, a list item that is its heading, a form
control and its caption never read (in a line, a table row, a definition list, a caption or a heading) nor a line beside one, the
page's navigation, banner and footer no pairs, a value ending with a colon and a cell holding a table no values, a definition without
a term or a description no pair, thrust tables
named by the caption or heading above them, tables laid out as a browser lays them out, one table per throttle sweep at the lowest
voltage its rows state, a cell count never a voltage, the KV variants of one page read apart (a block, a test-table label or a <details>
section naming the KV) and one record reading the variant its name states, the two keys the normaliser no longer mistakes for typed
fields, the typing gates (a field the part does not carry, one figure read from a list of alternatives or of KVs, two pairs reading one
field differently) and a maximum current taken from the tables filed as computed. Inline HTML is synthetic; the T-Motor U8II
Pro table is the saved fixture under tests/fixtures/ingest. The adapters on saved pages are in tests_scrape/test_html_layouts.py."""
from datetime import date
from pathlib import Path

from rotorforge_engine.catalog.ingest.base import RawCapture
from rotorforge_engine.catalog.ingest.fetch import ingest_capture, ingest_variants, is_held
from rotorforge_engine.catalog.ingest.html_tables import (
    alternatives,
    kv_figures,
    name_kv,
    page_variants,
    parse_component_page,
    parse_variants,
    part_fields,
    repeated,
    spec_pairs,
    spec_statements,
    thrust_tables,
    typed_fields,
    with_kv,
)
from rotorforge_engine.catalog.ingest.normalise import canonical_key, normalise_record
from rotorforge_engine.physics import PropModel, match_table
from rotorforge_engine.schema import Derivation, PublisherClass, ThrustTable

FIX = Path(__file__).parent / "fixtures" / "ingest"
# synthetic load-test rows for the HTML page parser (CAT-025, CAT-032); the real layouts are the saved pages under tests_scrape/fixtures
HEAD = "<table><thead><tr><th>Voltage V</th><th>Current A</th><th>Thrust g</th><th>Power W</th><th>Speed RPM</th><th>Throttle %</th></tr></thead><tbody>"
SWEEP = ((16.8, 3.0, 300, 50.4, 12000, 40), (16.3, 20.0, 1100, 326.0, 23800, 100))


def rows(*trs: tuple) -> str:
    return "".join(f"<tr><td>{v}</td><td>{a}</td><td>{g}</td><td>{w}</td><td>{r}</td><td>{t}</td></tr>" for v, a, g, w, r, t in trs)


def table(*trs: tuple) -> str:
    return HEAD + rows(*(trs or SWEEP)) + "</tbody></table>"


def named(heading_html: str) -> tuple | None:
    """(diameter, pitch, blades, name) of the one table a heading names over a sweep without a propeller column, None when it names none."""
    tables = thrust_tables(heading_html + table())
    assert len(tables) <= 1
    return (tables[0]["prop_diameter_in"], tables[0]["prop_pitch_in"], tables[0]["prop_blades"], tables[0].get("prop_name")) if tables else None


def test_spec_pairs_reads_br_lines_in_a_div_and_nested_lists_item_by_item():
    """CAT-025 and CAT-028: 'Key: value' lines split at <br> inside a <div> (UEESHOP) or a <p>; each <li>, <p> and <div> is read for its
    own text only, so a nested list is read item by item and never as one run-on value, and a heading inside a list item (a store's
    option picker) is no part of the item's line. Scripts and comments are no text; a line without a colon or a value is no pair; the
    first statement of a key wins."""
    html = """<div class="desc editor_txt"><script>$('.item_specifics').remove();</script><!-- Weight: 9g -->
    Propeller Diameter: 5.1 inch &nbsp; &nbsp;<br />Pitch : 2.9&nbsp;<br />Blades : 3<br />Weight :3.8g<br />Hub Diameter :<br />Includes<br />2 x CW Pickle Prop</div>
    <ul class="attributes"><li class="attr_show"><h5>Shaft:</h5><span title="1.5MM">1.5MM</span><span title="2MM">2MM</span></li></ul>
    <ul><li>Voltage Ratings: <ul><li>Max input voltage: 6V</li><li>Servo Rail Input: 0~36V</li></ul></li>
    <li>FMU Processor: STM32H743 <ul><li>32 Bit Arm Cortex-M7, 480MHz</li></ul></li>
    <li>IO Processor: STM32F103 <ul><li>32 Bit Arm Cortex-M3, 72MHz</li></ul></li>
    <li>Dimensions: <b>84.8 * 44 * 12.4 mm</b></li></ul>
    <p>KV: 1855KV<br>Max Current: 35A</p><p>Weight: 31g</p>"""
    pairs = spec_pairs(html)
    assert pairs["Propeller Diameter"] == "5.1 inch" and pairs["Pitch"] == "2.9" and pairs["Blades"] == "3" and pairs["Weight"] == "3.8g"
    assert "Hub Diameter" not in pairs and "Includes" not in pairs and not any(k.startswith("2 x") for k in pairs)
    assert "Shaft" not in pairs and not any("1.5MM" in v for v in pairs.values())  # the picker's options are a variant's choices, not a statement
    assert "Voltage Ratings" not in pairs and pairs["Max input voltage"] == "6V" and pairs["Servo Rail Input"] == "0~36V"
    assert pairs["FMU Processor"] == "STM32H743" and pairs["IO Processor"] == "STM32F103" and pairs["Dimensions"] == "84.8 * 44 * 12.4 mm"
    assert pairs["KV"] == "1855KV" and pairs["Max Current"] == "35A"
    board = {k: pairs[k] for k in ("Max input voltage", "Servo Rail Input", "FMU Processor", "IO Processor", "Dimensions")}
    fields, unmapped = normalise_record(board, "flight_controller")
    assert fields["dims"] == {"l_mm": 84.8, "w_mm": 44.0, "h_mm": 12.4} and not {"cells_min", "cells_max", "io_a"} & set(fields)
    assert {"IO Processor", "Max input voltage", "Servo Rail Input"} <= set(unmapped)


def test_a_form_control_and_its_caption_are_no_specification_text():
    """CAT-025: a store's variant picker shows the shopper's current choice among alternatives, never a statement of the part. A <label>
    (a control's caption) and an <option> are never read, and an element that holds a control a shopper picks or types in (a <select>,
    a radio button, a text field, a <datalist>) has no line of its own, whatever its text says: 'KV: 730KV' over a <select> of 730KV and
    830KV, an 'Options:' caption over radio buttons, a picker's own 'Prop Size: 16x10' beside its <select>, a price in a <label>. A
    hidden input or a button is no control whose value a shopper picks: the lines around one are read. The saved EMAX pages are in
    tests_scrape."""
    picker = ('<div class="selector-wrapper KV"><label for="s0">KV:<span class="option-select-value">730KV</span></label>'
              '<select id="s0"><option value="730KV" selected>730KV</option><option value="830KV">830KV</option></select></div>'
              '<div class="form-field"><label class="form-label">Options: <small>Required</small></label><input type="radio" name="a" value="1">'
              '<label for="a1">1 PCS</label><input type="radio" name="a" value="2"><label for="a2">4 PCS</label></div>'
              '<div class="price"><label data-number="5800">Price：</label> 58 RMB</div>'
              '<div class="picker">Prop Size: <b>16x10</b><select><option>16x10</option><option>18x6</option></select></div>'
              '<div>Battery: <input type="text" value="2S"></div><div>Hole Diameter: 2.1mm<datalist><option>2.1mm</option></datalist></div>')
    assert spec_pairs(picker) == {}
    page = picker + ('<p>Weight: 31g<input type="hidden" name="id" value="7"><br>Shaft: 5mm</p><ul><li>Color: Black/Orange/Green</li></ul>'
                     '<div>Lead: 150mm<input type="submit" value="Add to cart"></div>')
    assert spec_pairs(page) == {"Weight": "31g", "Shaft": "5mm", "Color": "Black/Orange/Green", "Lead": "150mm"}  # the description's line, not the picker's choice
    fields, unmapped, _ = parse_component_page(page, "motor", "X", "X-2814", "X 2814 730KV 830KV")
    assert fields == {"mass_g": 31.0, "shaft_mm": 5.0} and unmapped == {"Color": "Black/Orange/Green", "Lead": "150mm"}  # no kv: the name names two


def test_a_picker_laid_out_in_a_table_or_a_definition_list_is_no_specification_text():
    """A store's variations table (WooCommerce's layout: a row per option, its <label> in one cell and its <select> or radio buttons in
    the next) shows the shopper's current choice, never a statement of the part, as the picker read in lines does: a table row or a
    <dt>/<dd> definition that holds a control a shopper picks or types in is no pair, and a cell, a <dt>, a <dd>, a caption or a heading
    is read without the text of a form control or its caption (a <label>, an <option>, a button), so 'KV | <select> 1700KV' files no kv
    and a picker row in a load-test table, or a picker in its heading, names no propeller. A definition, like a row, needs a term and a
    description: the UEESHOP header's currency switch (no term over 'USD') and sign-in link (over an empty <dd>) are no pairs (on every
    saved HQProp page, tests_scrape). A row with a hidden input is no picker: its pair is read."""
    variations = ('<table class="variations"><tbody>'
                  '<tr><th class="label"><label for="pa_kv">KV</label></th><td class="value"><select id="pa_kv" name="attribute_pa_kv">'
                  '<option value="1700kv" selected="selected">1700KV</option></select></td></tr>'
                  '<tr><td class="label"><label for="pa_color">Color</label></td><td class="value"><input type="radio" name="c" value="black" checked> Black</td></tr>'
                  '<tr><td>Note</td><td><textarea name="note">Weight: 99g</textarea></td></tr>'
                  '<tr><td>Weight</td><td>31g<input type="hidden" name="variation_id" value="7"></td></tr>'
                  '<tr><td>Manual</td><td><button type="button">Download</button></td></tr>'
                  '<tr><td><label>Shaft</label></td><td>5mm</td></tr></tbody></table>'
                  '<dl><dt><label for="pa_size">Size</label></dt><dd><select id="pa_size"><option selected>16x10</option></select></dd>'
                  '<dt>Lead</dt><dd>150mm</dd><dt><a href="/account/sign-in.html">Sign In</a> or <a href="/account/sign-up.html">Join Free</a></dt>'
                  '<dd class="login"><script src="/static/js/oauth/facebook.js"></script></dd><dt><strong id="currency"></strong></dt>'
                  '<dd class="currency"><a data="USD">USD</a></dd></dl>')
    assert spec_pairs(variations) == {"Weight": "31g", "Lead": "150mm"}
    fields, unmapped, _ = parse_component_page(variations, "motor", "X", "X-2207", "X 2207")
    assert fields == {"mass_g": 31.0} and unmapped == {"Lead": "150mm"}  # no kv: the picker's choice is no statement, and the name states none
    picked = HEAD + '<tr><td colspan="6">Propeller: <select><option selected>HQ5045 3-blade propeller</option></select></td></tr>' + rows(*SWEEP) + "</tbody></table>"
    assert thrust_tables(picked) == [] and thrust_tables(picked.replace("<select><option selected>HQ5045 3-blade propeller</option></select>", "HQ5045 3-blade propeller"))
    assert named("<h3>Propeller: <select><option selected>HQ5045 3-blade propeller</option></select></h3>") is None
    assert named("<h3>HQ5045 3-blade propeller <button>Compare</button></h3>") == (5.0, 4.5, 3, "HQ5045 3-blade propeller")


def test_a_line_beside_a_control_a_shopper_uses_is_that_controls_text():
    """CAT-025: an element whose sibling is a control a shopper picks or types in, or wraps one as its own child, is that control's
    caption, the choice it shows or its help text and gives no line, whatever it says ('Note: HTML is not translated!' beside a
    <textarea>, a theme's 'KV: 1700KV' caption beside its <select> wrapper, even in a run of such captions); so does an element that
    holds one anywhere inside it (a caption over a nested list of radio buttons). A control further away, or one beside the page's
    top-level blocks, silences no line. The saved iFlight question form is in tests_scrape."""
    help_text = '<div class="col-sm-12"><label>Your Question</label><textarea name="q"></textarea><p class="help-block">Note: HTML is not translated!</p></div>'
    captions = ('<div class="product-form__input"><div class="label">KV: <span>1700KV</span></div><div class="label">Color: <span>Black</span></div>'
                '<div class="select"><select><option>1700KV</option></select></div></div>')
    radios = '<ul><li>KV: <span>1700KV</span><ul><li><input type="radio" name="kv" value="1"><label>1700KV</label></li></ul></li></ul>'
    assert spec_pairs(help_text) == {} and spec_pairs(captions) == {} and spec_pairs(radios) == {}
    far = '<div class="product"><div class="desc"><p>Weight: 31g</p></div><div class="buy"><div class="row"><div class="cell"><select><option>1</option></select></div></div></div></div>'
    assert spec_pairs(far) == {"Weight": "31g"} and spec_pairs('<p>Weight: 31g</p><select><option>1</option></select>') == {"Weight": "31g"}


def test_a_div_of_one_line_is_read_only_as_one_line_of_a_run():
    """CAT-025: a <div> whose own text is split at <br> is read line by line (UEESHOP's description). A <div> whose own text is not, a
    block of the page's layout, is read only as one line of a run: a sibling <li>, <p> or <div>, or a block inside it, states a 'Key:
    value' line too (a specification written one line per <div>). Standing alone it is a breadcrumb, a stock or rating line, a coupon
    notice or a customer's question, never a statement of the part; a <div> split only by the blocks inside it is one line too. The
    saved iFlight and HQProp pages are in tests_scrape."""
    alone = ('<div class="a"><div id="location">Your position: <a href="/">Home</a> / <a href="/c/2">MultiRotor Prop</a></div></div>'
             '<div class="b"><div class="item"><span>Availability:</span><span>In Stock</span></div></div>'
             '<div class="c"><div class="top"><span>Average rating:</span><strong>5.0</strong></div><div class="sec">Share your thoughts</div></div>'
             '<div class="d"><img src="q.gif"><div><span>Customer: </span><span>Does this support ardupilot?</span></div></div>'
             '<div class="e"><img src="a.gif"><div><span>Answer: </span>Changes between them<table></table>1. Only Type-C</div></div>')
    assert spec_pairs(alone) == {}
    run = '<div class="tab-content"><div><b>Tech Specs:</b></div><div>Diameter: 40mm</div><div>Blades: 3</div><div>Weight: 0.5 g</div></div>'
    assert spec_pairs(run) == {"Diameter": "40mm", "Blades": "3", "Weight": "0.5 g"}
    holder = '<div id="tab-description">Lens: 2.5mm/2.8mm<p>Weight: 5g<br>Size: 19mm</p></div>'
    assert spec_pairs(holder) == {"Lens": "2.5mm/2.8mm", "Weight": "5g", "Size": "19mm"}
    assert spec_pairs('<div class="desc">Propeller Diameter: 5.1 inch<br>Pitch : 2.9<br>Blades : 3</div>') == {"Propeller Diameter": "5.1 inch", "Pitch": "2.9", "Blades": "3"}


def test_the_pages_navigation_banner_and_footer_give_no_pair():
    """Nothing inside the page's navigation, its banner, its footer or a form a shopper fills in is a pair, in a line, a definition or a
    table: a <nav>, a <header> or <footer> that no <article>, <aside>, <main>, <nav> or <section> holds, an element whose role is
    navigation, banner or contentinfo, a <form> that holds a control a shopper picks or types in (a store's contact block, a sidebar
    menu, a site header's product menu, a purchase form's loyalty points). A section's own header or footer is its content.
    A banner that holds the page's footer, or its <main>, is a theme's unclosed <header> holding the whole page, so the product's
    description inside it is read (the saved SpeedyBee page is in tests_scrape)."""
    chrome = ('<header><ul><li>Consumer: MASS2, EDGE</li></ul></header><nav><ul><li>Build: OMP Hobby ZMO FPV</li></ul></nav>'
              '<div role="contentinfo"><p>Tel: +86 752</p></div><footer class="footer"><ul class="link-list"><li>Mob: +86-18679051337</li>'
              '<li>E-mail: onlinesales@tmotor.com</li></ul><dl><dt>Address</dt><dd>Huizhou</dd></dl><table><tr><td>Fax</td><td>+86 1</td></tr></table></footer>')
    assert spec_pairs(chrome + "<p>Weight: 31g</p>") == {"Weight": "31g"}
    sections = '<main><section><header><p>Unit: mm</p></header><p>Weight: 31g</p><footer><p>Note: weighed with cable</p></footer></section></main>'
    assert spec_pairs(sections) == {"Unit": "mm", "Weight": "31g", "Note": "weighed with cable"}
    unclosed = ('<header class="header" role="banner"><nav><ul><li>Account: Sign in</li></ul></nav><div class="menu-container">'
                '<article class="productView-description"><table><tr><td>Wheelbase</td><td>120mm</td></tr></table></article>'
                '<footer class="footer" role="contentinfo"><p>Email: support@example.com</p></footer></div></header>')
    assert spec_pairs(unclosed) == {"Wheelbase": "120mm"}
    assert spec_pairs('<header role="banner"><main><p>Weight: 31g</p></main></header>') == {"Weight": "31g"}
    # a form that holds a control a shopper picks or types in is the shopper's form (T-Motor's purchase form, in tests_scrape); a form that
    # holds none, a theme wrapping the whole page in one (Tarot's), is no such form
    purchase = ('<form action="javascript:addToCart(723)" name="ECS_FORMBUY"><p class="points"><span>Available points: <em>270</em> Points</span></p>'
                '<input class="number-step" type="number" value="1" name="number"></form>')
    page_form = '<form name="product"><input type="hidden" name="id" value="7"><p>Weight: 117g</p></form>'
    assert spec_pairs(purchase + page_form) == {"Weight": "117g"}


def test_a_key_whose_value_follows_on_the_next_line_or_in_a_list_of_one_line_is_one_statement():
    """A list item or paragraph whose lines state no pair but open with a key and its colon is one statement, the key and the text after
    it: KDE's '<strong>Weight</strong>:<br/> 43.2 g/blade', Lumenier's 'Charging:' over a nested list of one line (split at the <br> or
    read item by item, both were lost). A nested list that states pairs of its own is read item by item ('Voltage Ratings:', CAT-028),
    and a <div> is no such statement (a footer's 'Email:<br/> support@...'). A list item whose only content is a heading reads the
    heading (Jumper's '<li><h6>Weight: 443g</h6></li>'); a heading beside other content in an item is a caption over that content, no
    part of the item's line (HQProp's option picker)."""
    page = ('<p><strong>Weight</strong>:<br>43.2 g/blade</p><ul><li>Charging:<ul><li>Use a 6S LiPo setting to charge up to <span>25.2v</span></li></ul></li>'
            '<li>Voltage Ratings:<ul><li>Max input voltage: 6V</li><li>Servo Rail Input: 0~36V</li></ul></li></ul>'
            '<div class="company"><div class="email"><strong>Email:</strong><br> support@example.com</div></div>')
    assert spec_pairs(page) == {"Weight": "43.2 g/blade", "Charging": "Use a 6S LiPo setting to charge up to 25.2v", "Max input voltage": "6V", "Servo Rail Input": "0~36V"}
    items = ('<ul><li><h6>Weight: 443g(battery not included)</h6></li><li><h6><span>MCU:STM32F407ZET6 </span></h6></li></ul>'
             '<ul class="attributes"><li class="attr_show"><h5>Shaft:</h5><span title="1.5MM">1.5MM</span><span title="2MM">2MM</span></li></ul>')
    assert spec_pairs(items) == {"Weight": "443g(battery not included)", "MCU": "STM32F407ZET6"}


def test_a_value_ending_with_a_colon_is_a_label_and_a_cell_holding_a_table_is_no_value():
    """A line whose value ends with a colon is a label, no value: a column of captions whose figures sit in another column ('Model: Input
    Voltage Range:'), a line that introduces a list ('NOTE: Use the pull-down menu above to select the shaft of your choice :'). A table
    row whose cell holds a table is a grid of its own, never one value: one figure per version in a nested table ('Weight | 122g±2g
    124g±2g 124g±2g', read whole it typed 122 g) is no pair, while the plain row beside it is."""
    labels = ('<div class="left"><span>Model:</span> <span>Input Voltage Range:</span><br/><span>Balancing Current:</span> <span>Weight:</span></div>'
              '<p>NOTE: Use the pull-down menu above to select the shaft of your choice :</p>')
    assert spec_pairs(labels) == {}
    versions = ('<table><tr><td>Weight</td><td><table><tr><td>122g±2g</td><td>124g±2g</td><td>124g±2g</td></tr></table></td></tr>'
                '<tr><td>Wheelbase</td><td>120mm</td></tr></table>')
    assert spec_pairs(versions) == {"Wheelbase": "120mm"}
    fields, _, _ = parse_component_page(versions, "frame", "X", "BEE25")
    assert "mass_g" not in fields and fields["wheelbase_mm"] == 120.0


def test_a_key_stated_twice_with_different_readings_is_typed_from_neither():
    """A page that states one key twice reads it twice: a stack page's flight-controller table and ESC table each state a 'Weight',
    an EMAX page states 'No. of cells' once per winding. When two statements read one of the part's fields differently, neither is
    the part's, so the field stays absent with both kept and named, never a silent pick of the first (`spec_statements`, `repeated`,
    `typed_fields`); two statements that read the same are typed. On a page of KV variants, a key two spec tables state differently
    with no KV row above either is raw for every variant."""
    stack = ("<table><tr><td>MCU</td><td>STM32F405</td></tr><tr><td>Weight</td><td>10.5g</td></tr></table>"
             "<table><tr><td>Continuous Current</td><td>60A</td></tr><tr><td>Weight</td><td>23.5g</td></tr></table>")  # no titles: the blocks below
    assert spec_pairs(stack)["Weight"] == "10.5g" and [v for k, v in spec_statements(stack) if k == "Weight"] == ["10.5g", "23.5g"]
    notes: list[str] = []
    fields, unmapped, _ = parse_component_page(stack, "stack", "X", "X STACK", notes=notes)
    assert "mass_g" not in fields and fields["cont_current_a"] == 60.0 and unmapped["Weight"] == "10.5g"
    assert "kept raw: 'Weight: 10.5g' and 'Weight: 23.5g' read as mass_g with different values, so none is typed" in notes
    same = stack.replace("23.5g", "10.5 g")
    assert parse_component_page(same, "stack", "X", "X STACK")[0]["mass_g"] == 10.5  # two statements that read the same: typed
    assert repeated([("A", "1"), ("A", "1"), ("B", "2"), ("B", "3")]) == {"B": ["2", "3"]}
    two = ("<table><tr><td>Weight</td><td>620g</td></tr><tr><td>Internal Resistance</td><td>48mΩ</td></tr></table>"
           "<table><tr><td>Weight</td><td>620g</td></tr><tr><td>Internal Resistance</td><td>32mΩ</td></tr></table>" + VARIANT_PAGE.split("</table>", 2)[2])
    for p in parse_variants(two, "motor"):
        assert "rm_ohm" not in p.fields and p.fields["mass_g"] == 620.0 and p.unmapped["Internal Resistance"] == "48mΩ"
        assert "kept raw: 'Internal Resistance: 48mΩ' and 'Internal Resistance: 32mΩ' read as rm_ohm with different values, so none is typed" in p.notes


def test_a_field_is_typed_from_the_block_of_the_part_the_record_files():
    """CAT-056: a page that describes several parts under block titles ('FC Specifications', 'ESC Specifications', 'SMD Receiver
    Specifications', a line 'ESC' or 'Flight controller：', a table row 'AIR 20A-Specifications') states each statement for the part
    its block names (`spec_statements` with blocks). A record types a field from the block of the part it files: a flight controller
    its MCU from its own block, never the ESC's or the receiver's; a stack its flight controller's MCU from the FC block and its ESC's
    current from the ESC block, and its own mass from no part's block. A statement of another part stays raw beside the record, named;
    two statements that disagree in one part's own block still file none. A page with fewer than two titled blocks that hold statements
    (a shop's sidebar of category names, a page of one part) reads as before."""
    stack = ("<h3>FC Specifications</h3><table><tr><td>MCU</td><td>STM32F405</td></tr><tr><td>Weight</td><td>10.5g</td></tr></table>"
             "<h3>ESC Specifications</h3><table><tr><td>MCU</td><td>BB51</td></tr><tr><td>Continuous Current</td><td>60A</td></tr><tr><td>Weight</td><td>23.5g</td></tr></table>")
    blocks: list = []
    st = spec_statements(stack, blocks)
    assert [(k, b.part, b.title) for (k, _), b in zip(st, blocks, strict=True)][1:3] == [("Weight", "flight_controller", "FC Specifications"), ("MCU", "esc", "ESC Specifications")]
    notes: list[str] = []
    fields, unmapped, _ = parse_component_page(stack, "stack", "X", "X STACK", notes=notes)
    assert fields == {"mcu": "STM32F405", "cont_current_a": 60.0} and unmapped["MCU (ESC Specifications)"] == "BB51" and unmapped["Weight"] == "10.5g"
    assert "kept raw: 'MCU: BB51' is the ESC's, in the 'ESC Specifications' block, and an ESC carries no mcu" in notes
    assert "kept raw: 'Weight: 10.5g' is the flight controller's, in the 'FC Specifications' block: a stack's own mass_g is never one part's" in notes
    fc = stack.replace("ESC Specifications", "SMD Receiver Specifications")
    notes = []
    fields, unmapped, _ = parse_component_page(fc, "flight_controller", "X", "X FC", notes=notes)
    assert fields["mcu"] == "STM32F405" and fields["mass_g"] == 10.5 and "cont_current_a" not in fields  # the board's own block; the receiver's stays raw
    assert "kept raw: 'MCU: BB51' is the receiver's, in the 'SMD Receiver Specifications' block, not this flight_controller's mcu" in notes
    own = stack.replace("<td>MCU</td><td>BB51</td>", "<td>MCU</td><td>STM32F722</td>").replace("ESC Specifications", "Flight Controller Specifications")
    assert "mcu" not in parse_component_page(own, "stack", "X", "X")[0]  # two statements in the flight controller's own blocks that disagree: none
    side = '<ul><li class="category">ESC</li><li class="category">Props</li></ul><p>MCU: STM32F405</p><p>Weight: 9g</p>'
    assert parse_component_page(side, "flight_controller", "X", "X")[0] == {"mcu": "STM32F405", "mass_g": 9.0}  # a sidebar of categories is no block
    listed = '<ul><li><p>ESC</p></li></ul><p>MCU: STM32F405</p><ul><li><p>Props</p></li></ul><p>Weight: 9g</p>'  # nothing inside a list titles a block
    assert parse_component_page(listed, "flight_controller", "X", "X")[0] == {"mcu": "STM32F405", "mass_g": 9.0}
    alone = "<h3>SpeedyBee 35A BLHeli_S Mini 4-in-1 ESC Specs</h3><p>MCU: STM32F405</p><p>Weight: 9g</p>"  # one titled block: the page reads as before
    assert parse_component_page(alone, "flight_controller", "X", "X")[0] == {"mcu": "STM32F405", "mass_g": 9.0}
    whole = "<p>Weight: 36g</p>" + stack  # the page states the whole stack's weight above both blocks
    assert parse_component_page(whole, "stack", "X", "X")[0]["mass_g"] == 36.0
    tested = ("<table><tr><td colspan='2'>Fixed wing Recommendation</td></tr><tr><td>Propeller</td><td>T16x8 propeller</td></tr></table>"
              "<table><tr><td colspan='2'>Multi-rotor Recommendation</td></tr><tr><td>Propeller</td><td>P17x5.8 propeller</td></tr></table>"
              '<p>Recommended prop: 16" - 18"</p>')  # a key whose statements differ beside one that states the range: the range stands
    assert parse_component_page(tested, "motor", "X", "X")[0] == {"prop_min_in": 16.0, "prop_max_in": 18.0}


def test_a_combo_runs_on_the_cells_all_its_parts_take():
    """CAT-057: a part made of parts (a motor and ESC combo, a stack) whose parts' blocks each state a cell range, while the page states
    none for the whole, runs on the cells all its parts take: from the highest of their lowest counts to the lowest of their highest,
    filed as computed with the statements it came from and a note. Ranges that share no count file none and say so; a range the page
    states outside the blocks is the record's own."""
    combo = ("<table><tr><td colspan='4'>AIR2216II-Specifications</td></tr><tr><td>KV</td><td>920</td><td>Rated Voltage(Lipo)</td><td>4S(4.2V/PC) / 16V</td></tr>"
             "<tr><td>Internal Resistance</td><td>115±10mΩ</td><td>Idle Current(10V)</td><td>0.8A</td></tr>"
             "<tr><td colspan='4'>AIR 20A-Specifications</td></tr><tr><td>Size(L x W x H)</td><td>53x22x7mm</td><td>Rated Voltage(Lipo)</td><td>3-4s</td></tr>"
             "<tr><td>Peak Current(10s)</td><td>30A</td><td>Weight (Incl. Cable)</td><td>21g</td></tr></table>")
    notes: list[str] = []
    derivation: dict = {}
    worked: dict = {}
    fields, _, _ = parse_component_page(combo, "powertrain", "T-Motor", "X", notes=notes, field_derivation=derivation, computed=worked)
    assert (fields["cells_min"], fields["cells_max"], fields["kv"], fields["burst_current_a"]) == (4, 4, 920.0, 30.0) and "mass_g" not in fields
    assert derivation["cells_min"] == derivation["cells_max"] == Derivation.COMPUTED
    stated = ["'Rated Voltage(Lipo): 4S(4.2V/PC) / 16V' (the motor's, in the 'AIR2216II-Specifications' block)",
              "'Rated Voltage(Lipo): 3-4s' (the ESC's, in the 'AIR 20A-Specifications' block)"]
    assert worked["cells_min"] == (stated, f"the cells all the powertrain's parts take: {' and '.join(stated)}")
    assert f"cells 4 to 4 computed, the cells all the powertrain's parts take: {' and '.join(stated)}" in notes
    apart, notes = combo.replace("4S(4.2V/PC) / 16V", "6S(4.2V/PC) / 25.2V"), []
    assert not {"cells_min", "cells_max"} & set(parse_component_page(apart, "powertrain", "T-Motor", "X", notes=notes)[0])
    assert any("share no cell count, so the powertrain has no range all its parts take" in n for n in notes)
    untitled = (combo.replace("<tr><td colspan='4'>AIR2216II-Specifications</td></tr>", "").replace("<td>Internal Resistance</td><td>115±10mΩ</td>",
                                                                                                     "<td>Weight (Incl. Cable)</td><td>64g</td>")
                .replace("</table>", "<tr><td colspan='4'>T1045-Specifications</td></tr><tr><td>Weight (Single Propeller)</td><td>13g</td></tr></table>"))
    fields = parse_component_page(untitled, "powertrain", "T-Motor", "X")[0]  # the rows above the table's first title row: the motor's block
    assert "mass_g" not in fields and fields["kv"] == 920.0 and (fields["cells_min"], fields["cells_max"]) == (4, 4)
    stated_whole = combo.replace("</table>", "</table><p>Rated Voltage: 3-4S</p>")  # the combo's own range, outside the parts' blocks
    assert (lambda f: (f["cells_min"], f["cells_max"]))(parse_component_page(stated_whole, "powertrain", "T-Motor", "X")[0]) == (3, 4)


def test_an_item_row_naming_a_labelled_kv_opens_that_variants_block():
    """CAT-040: T-Motor's MN4004 page heads each spec table with 'Test Item | 300' and 'Test Item | 400', bare figures, while its test
    table's labels name 'MN4004 KV300' and 'MN4004 KV400'. A row naming the item by a bare figure that a label (or a section) names as
    a KV opens that KV's block, so each variant reads its own table; a bare figure no label names opens nothing (the saved page is in
    tests_scrape)."""
    spec = ("<table><tr><td>Test Item</td><td>300</td><td>Weight</td><td>53g</td></tr><tr><td>Internal Resistance</td><td>452mΩ</td><td>Peak Current</td><td>9A</td></tr></table>"
            "<table><tr><td>Test Item</td><td>400</td><td>Weight</td><td>53g</td></tr><tr><td>Internal Resistance</td><td>359mΩ</td><td>Peak Current</td><td>12A</td></tr></table>")
    tests = ("<table><tr><th>Type</th><th>Propeller</th><th>Throttle</th><th>Voltage (V)</th><th>Thrust (g)</th><th>Current (A)</th></tr>"
             "<tr><td rowspan='2'>MN4004 KV300</td><td rowspan='2'>T-MOTOR 13*4.4 CF propeller</td><td>50%</td><td>24</td><td>358</td><td>0.9</td></tr>"
             "<tr><td>100%</td><td>24</td><td>895</td><td>4.2</td></tr>"
             "<tr><td rowspan='2'>MN4004 KV400</td><td rowspan='2'>T-MOTOR 13*4.4 CF propeller</td><td>50%</td><td>24</td><td>402</td><td>1.2</td></tr>"
             "<tr><td>100%</td><td>24</td><td>1050</td><td>6.1</td></tr></table>")
    got = [(p.kv, p.fields["rm_ohm"], p.fields["max_current_a"], len(p.tables)) for p in parse_variants(spec + tests, "motor")]
    assert got == [(300.0, 0.452, 9.0, 1), (400.0, 0.359, 12.0, 1)]
    assert page_variants(spec + tests, "motor").variants[1].named_by == "the row 'Test Item: 400', a figure a test-table label or section names as KV 400"
    unnamed = parse_variants(spec, "motor")  # no label names 300 or 400: no block, and the two tables' figures are raw
    assert [p.kv for p in unnamed] == [None] and "rm_ohm" not in unnamed[0].fields


def test_a_heading_over_a_nested_list_names_the_quantity_of_its_items():
    """A list item whose heading has no colon ('Weight', a leading <p> or the item's own text) over a nested list reads each nested pair
    again as '<heading> <key>: <value>' when the heading names the weight or the size the key leaves out: the key alone names no field
    and the two together name a mass or dimensions ('Weight Flight Controller Module: 110g'). One such item is typed; a module's and a
    baseboard's weights read differently and none is typed, with the note (typed_fields' third gate). A heading that adds no field
    ('On-board sensors' over 'Accel/Gyro: ICM-42688-P', a product code over its note), or names a field other than a weight or a size
    ('Processor' over another chip, 'Voltage Ratings' over a port's rating), adds nothing, and a heading with a colon ('Voltage
    Ratings:') keeps its nested list read item by item (CAT-028); 'Dimensions:' over a module's and a carrier's sizes reads both and
    types neither. The saved PX4 pages are in tests_scrape."""
    one = "<ul><li><p>Weight</p><ul><li>Flight Controller Module: 110g</li></ul></li></ul>"
    assert spec_pairs(one) == {"Flight Controller Module": "110g", "Weight Flight Controller Module": "110g"}
    assert parse_component_page(one, "flight_controller", "X", "X")[0] == {"mass_g": 110.0}
    three = "<ul><li>Weight <ul><li>Flight Controller Module: 23g</li><li>Standard Baseboard: 51g</li><li>Mini Baseboard: 26.5g</li></ul></li></ul>"
    notes: list[str] = []
    assert "mass_g" not in parse_component_page(three, "flight_controller", "X", "X", notes=notes)[0]
    assert ("kept raw: 'Weight Flight Controller Module: 23g' and 'Weight Standard Baseboard: 51g' and 'Weight Mini Baseboard: 26.5g' read as mass_g "
            "with different values, so none is typed") in notes
    whole = "<ul><li>Weight <ul><li>Flight Controller Module: 99g</li><li>Core module: 43g</li><li>Baseboard: 56g</li></ul></li></ul>"
    notes = []
    assert parse_component_page(whole, "flight_controller", "X", "X", notes=notes)[0] == {"mass_g": 99.0}  # the parts add up to it: the whole's weight
    assert ("kept raw: 'Weight Core module: 43g' and 'Weight Baseboard: 56g', the parts of 'Weight Flight Controller Module: 99g', whose weight they add "
            "up to") in notes
    sensors = "<ul><li>On-board sensors <ul><li>Accel/Gyro: ICM-42688-P</li><li>Mag: IST8310</li></ul></li><li>Voltage Ratings: <ul><li>Max input voltage: 6V</li></ul></li></ul>"
    assert spec_pairs(sensors) == {"Accel/Gyro": "ICM-42688-P", "Mag": "IST8310", "Max input voltage": "6V"}
    chips = ("<ul><li>Processor <ul><li>STM32F405 ARM (168MHz)</li><li>OSD: AT7456E</li></ul></li>"
             "<li><p>Voltage Ratings</p><ul><li>Max input voltage: 6V</li><li>Servo Rail Input: 0~36V</li></ul></li></ul>")
    assert spec_pairs(chips) == {"OSD": "AT7456E", "Max input voltage": "6V", "Servo Rail Input": "0~36V"}
    assert parse_component_page(chips, "flight_controller", "X", "X")[0] == {}
    uncased = "<ul><li><p>Weight and Dimensions (Uncased):</p><ul><li>Weight: 5.3g (0.19oz)</li><li>Width: 20mm (0.79&quot;)</li><li>Length: 32mm</li></ul></li></ul>"
    assert parse_component_page(uncased, "flight_controller", "X", "X")[0] == {"mass_g": 5.3}  # a width under 'Weight and Dimensions' states no weight
    cube = "<ul><li>Dimensions:<ul><li>Cube: 38.25mm x 38.25mm x 22.3mm</li><li>Carrier: 94.5mm x 44.3mm x 17.3mm</li></ul></li></ul>"
    notes = []
    assert "dims" not in parse_component_page(cube, "flight_controller", "X", "X", notes=notes)[0]
    assert ("kept raw: 'Dimensions Cube: 38.25mm x 38.25mm x 22.3mm' and 'Dimensions Carrier: 94.5mm x 44.3mm x 17.3mm' read as dims with different "
            "values, so none is typed") in notes
    code = '<ul><li><strong><a href="/kde-dpahl-ml">KDE-DPAHL-ML</a></strong><ul><li><em>Note: two adapters required for each set</em></li></ul></li></ul>'
    assert spec_pairs(code) == {"Note": "two adapters required for each set"}


def test_a_line_break_inside_a_key_and_a_value_of_invisible_characters():
    """A <br> inside an inline element whose whole text is one key ending in its colon only wraps the key for a narrow screen ('<span>
    Supported <br class="visible-xs"> Battery Series:</span>'): the key is read whole. A <br> that opens or closes such an element
    ('<strong><br/>Working Frequency: </strong>') breaks the line, and a <br> inside a <span> that holds two lines breaks them. A value
    made only of zero-width characters is no value. A <div> split at <br> is read line by line only when two or more of its lines state
    pairs, else as one line of a run (a customer's reply, 'Answer: ...' over its paragraphs, is none)."""
    isdt = '<p><span>Supported <br class="visible-xs"> Battery Series:</span> <span>2S-8S</span></p>'
    tbs = "<p><strong>Gain: </strong>2.5 - 3dBi<br /><strong>Polarization:</strong> Linear<strong><br />Working Frequency: </strong>2370MHz - 2510MHz</p>"
    lines = "<p><span>Weight: 31g<br>KV: 1700KV</span></p>"
    assert spec_pairs(isdt) == {"Supported Battery Series": "2S-8S"} and spec_pairs(lines) == {"Weight": "31g", "KV": "1700KV"}
    assert spec_pairs(tbs) == {"Gain": "2.5 - 3dBi", "Polarization": "Linear", "Working Frequency": "2370MHz - 2510MHz"}
    assert spec_pairs("<p>Compatible Brushless Motors: \u200b \ufeff \u2060</p><table><tr><td>Note</td><td>\u200b</td></tr></table>") == {}
    answer = '<div class="desc"><img src="a.gif"><div><span>Answer: </span>Changes between them<br>1. Only Type-C<br>2. New system</div></div>'
    assert spec_pairs(answer) == {} and spec_pairs(answer.replace("1. Only Type-C", "Weight: 3g")) == {"Answer": "Changes between them", "Weight": "3g"}


def test_a_name_listing_several_kvs_states_none():
    """A product name that lists windings names no KV: the KV figure that ends a run joined by '/' ('EX1102 8500/9000/10000/13500KV'),
    or one followed by figures without a unit ('EX1103 KV6000 7000 8000 12000', 'SE0603 KV16000 19000'); a unit after the KV is no
    list ('KV100 6S'). A KV line that names several figures, written as KVs or bare ('KV: 16000 or 19000'), stays raw (the normaliser
    reads a KV list as no one KV, `normalise.split_kv_variants`), and while it does the record takes no KV from its name (the saved
    Happymodel pages are in tests_scrape)."""
    assert [name_kv(n) for n in ("EX1102 8500/9000/10000/13500KV", "EX1103 KV6000 7000 8000 12000 brushless", "SE0603 KV16000 19000 brushless motor 1S")] == [None] * 3
    assert [name_kv(n) for n in ("U8 Lite KV100 6S", "XING2 2207 1750KV", "2207 1750KV, 2 pcs")] == [100.0, 1750.0, 1750.0]
    notes: list[str] = []
    fields, unmapped, _ = parse_component_page("<p>KV: 16000 or 19000<br>Weight: 1.7g</p>", "motor", "X", "SE0603", "SE0603 KV16000", notes=notes)
    assert "kv" not in fields and unmapped["KV"] == "16000 or 19000" and fields["mass_g"] == 1.7
    assert "kv 16000 not taken from the product name 'SE0603 KV16000': the page's 'KV: 16000 or 19000' states its KVs and is kept raw" in notes


def test_the_variant_and_picker_rules_each_decide_a_case():
    """Each rule of the variant reading decides a case of its own: a table row whose cell shows a choice beside a <select> ('KV |
    1700KV <select>') is a picker, never a pair; a spec row naming two KVs side by side opens no block; a row keyed by a KV figure (a
    per-KV table's row) opens no block even when its value ends in a KV; a test-table column whose cells each name two KVs is no
    label column, so the <details> section's KV stands for the table inside it."""
    picker = "<table><tr><td>KV</td><td>1700KV <select><option>1700KV</option><option>1900KV</option></select></td></tr><tr><td>Weight</td><td>31g</td></tr></table>"
    assert spec_pairs(picker) == {"Weight": "31g"} and "kv" not in parse_component_page(picker, "motor", "X", "X")[0]
    side = "<table><tr><td>KV</td><td>120</td><td>KV</td><td>150</td></tr><tr><td>Weight</td><td>620g</td></tr></table>"
    reading = page_variants(side, "motor")
    assert [v.kv for v in reading.variants] == [None] and reading.common["Weight"] == "620g"
    keyed = "<table><tr><td>800KV</td><td>8 in props, the 800KV</td></tr><tr><td>Weight</td><td>99g</td></tr></table>"
    assert [v.kv for v in page_variants(keyed, "motor").variants] == [None]
    rig = ("<table><tr><th>Rig</th><th>Voltage V</th><th>Thrust g</th><th>Current A</th></tr><tr><td>KV800/KV900 rig</td><td>22.2</td><td>300</td><td>3</td></tr>"
           "<tr><td>KV800/KV900 rig</td><td>22.0</td><td>1100</td><td>20</td></tr></table>")
    page = details("800KV", "<h3>HQ8045 3-blade propeller</h3>" + rig) + details("900KV", "<h3>GF9045 3-blade propeller</h3>" + table())
    assert [(v.kv, len(v.tables)) for v in page_variants(page, "motor").variants] == [(800.0, 1), (900.0, 1)]


def test_a_kv_reading_of_a_value_naming_several_kvs_stays_raw():
    """CAT-032: a KV line that names several KV figures, however they are joined ('KV Options: 1700KV, 1900KV, 2400KV' on the EMAX
    directory pages, 'KV option: KV5000 or KV6500' on Happymodel's), lists the windings a family offers: read as its first figure it is
    one the page never states for the part, so it stays raw. The normaliser reads the lists its KV split knows as no one KV
    (`normalise.split_kv_variants`), so the gate has no reading to judge; one it does not split ('1700KV,1900KV', no space after the
    comma) the normaliser reads as its first figure, and the gate keeps it raw and the notes say so. One KV figure is typed as before,
    and a comma that joins a figure to a word lists no windings."""
    for key, value in (("KV Options", "1700KV, 1900KV, 2400KV"), ("KV option", "KV5000 or KV6500"), ("KV options", "6000KV 7000KV 8000KV 12000KV"),
                       ("KV", "1700KV, 1900KV, 2400KV (option)")):
        notes: list[str] = []
        assert typed_fields({key: value}, "motor", notes) == ({}, {key: value}) and notes == []
    notes = []
    assert normalise_record({"KV": "1700KV,1900KV"}, "motor")[0] == {"kv": 1700.0}
    assert typed_fields({"KV": "1700KV,1900KV"}, "motor", notes) == ({}, {"KV": "1700KV,1900KV"})
    assert notes == ["kept raw: 'KV: 1700KV,1900KV' lists alternatives, not one figure"]
    assert typed_fields({"KV": "1750KV"}, "motor") == ({"kv": 1750.0}, {}) and typed_fields({"KV Options": "1700KV"}, "motor") == ({"kv": 1700.0}, {})
    assert typed_fields({"Weight": "30g, black"}, "motor") == ({"mass_g": 30.0}, {})  # a comma joins two things here: only KV figures list windings


def test_normaliser_keeps_the_prop_shaft_and_the_io_processor_out_of_the_typed_fields():
    """CAT-032 and CAT-028: 'Prop shaft: M5, clockwise thread' (EMAX) is the thread a propeller mounts on, not a propeller size, and
    'IO Processor: STM32F103' (PX4) is a chip, not the no-load current; the keys those synonyms are for still map."""
    assert canonical_key("Prop shaft", "motor") is None and canonical_key("Recommended Prop", "motor") == "prop_range"
    assert canonical_key("IO Processor", "flight_controller") is None and canonical_key("Io (@10V)", "motor") == "io_a"
    fields, unmapped = normalise_record({"Prop shaft": "M5, clockwise thread", "IO Processor": "STM32F103", "Recommended prop": "8–10″ prop"}, "motor")
    assert fields == {"prop_min_in": 8.0, "prop_max_in": 10.0} and set(unmapped) == {"Prop shaft", "IO Processor"}


def test_a_heading_names_the_propeller_of_the_table_below_it():
    """CAT-032: a load-test table without a propeller column is named by its caption or by the nearest heading above it with no other
    table in between, when that text names exactly one propeller size: a 'DxPxB' form, a 'DxP' form beside the word propeller (both
    read as written, figures of any length), or a compact code right next to that word. A heading that names a motor names a propeller
    only by a 'DxPxB' form (its model and stator codes read like size codes); a code read outside the validator's pitch band, two sizes
    or two blade counts name nothing, and a table nobody names is dropped, never guessed. A size written without a blade count is a
    two-blade propeller."""
    assert named("<h3>HQ8045 3-blade propeller</h3><p>ECO II 3210 Brushless Motor 800KV — HQ8045, 3-blade</p>") == (8.0, 4.5, 3, "HQ8045 3-blade propeller")
    assert named("<section><h4>Gemfan 5146 3 blade propeller</h4></section>") == (5.1, 4.6, 3, "Gemfan 5146 3 blade propeller")
    assert named("<h3>Propeller: HQ5045</h3>") == (5.0, 4.5, 2, "Propeller: HQ5045")
    assert named("<h3>T-MOTOR G28*9.2 propeller</h3>") == (28.0, 9.2, 2, "T-MOTOR G28*9.2 propeller")
    # a word that ends in 'motor' after a hyphen is a name, never the word for a motor, whoever's it is ('T-MOTOR G28*9.2 CF'); a heading
    # that names a motor by its KV or the word itself ('X-Motor 2207 1750KV motor') still names a propeller only by a 'DxPxB' form
    assert named("<h3>T-MOTOR G28*9.2 CF propeller</h3>") == (28.0, 9.2, 2, "T-MOTOR G28*9.2 CF propeller")
    assert named("<h3>X-Motor 2207 1750KV motor, 5x4.3 propeller</h3>") is None
    assert named("<h3>X-Motor 2207 1750KV motor, 5x4.3x3 propeller</h3>") == (5.0, 4.3, 3, "X-Motor 2207 1750KV motor, 5x4.3x3 propeller")
    assert named("<h3>HQ 7040 tri-blade (7x4x3) props</h3>") == (7.0, 4.0, 3, "HQ 7040 tri-blade (7x4x3) props")
    assert named("<h3>2207 1750KV motor on a 5.1x4.6x3 propeller</h3>") == (5.1, 4.6, 3, "2207 1750KV motor on a 5.1x4.6x3 propeller")
    # no figure is too long to name a propeller: a 100 in form reads as written, never cut to its last two digits ('120x40x2' is not 20 x 40); a
    # box size is no propeller, however long its figures, and none of its pairs of figures is read on its own ('180x40' inside '220x180x40')
    assert named("<h3>T-MOTOR G100*30 propeller</h3>") == (100.0, 30.0, 2, "T-MOTOR G100*30 propeller")
    assert named("<h3>120x40x2 propeller</h3>") == (120.0, 40.0, 2, "120x40x2 propeller")
    assert named("") is None and named("<h2>Specifications</h2>") is None
    for heading in ("MN3110 KV700 with HQ1245 propeller", "MN3110 thrust test with 12 inch props", "2207 for 5 inch props", "GF5001 3-blade propeller",
                    "HQ 5x4.3x3 or HQ 5x4.5x3 props", "19 × 19mm mount, 8 inch propeller", "5.1x4.6x3 2-blade propeller", "HQ5045 durable",
                    "220x180x40 frame, 5 inch props", "84 x 44 x 12 board for 5 inch props"):
        assert named(f"<h3>{heading}</h3>") is None, heading
    after = thrust_tables(f"<h3>HQ8045 3-blade propeller</h3>{table()}{table()}")
    assert len(after) == 1 and after[0]["prop_name"] == "HQ8045 3-blade propeller"  # the heading belongs to the table right after it, not to the next one
    long_name = "HQ8045 3-blade propeller, measured on a regulated bench supply in eight throttle steps from thirty to one hundred percent at twenty five degrees"
    assert len(long_name) > 120 and named(f"<h3>{long_name}</h3>") == (8.0, 4.5, 3, long_name)  # the name as the page writes it, never cut
    captioned = thrust_tables("<h3>Load tests</h3><table><caption>T-Motor T5147 tri-blade prop</caption>" + table()[len("<table>"):])
    assert [(t["prop_diameter_in"], t["prop_pitch_in"], t["prop_blades"], t["prop_name"]) for t in captioned] == [(5.1, 4.7, 3, "T-Motor T5147 tri-blade prop")]
    unread = ("<h3>HQ5045 propeller</h3><table><tr><th>Prop</th><th>Voltage</th><th>Thrust (g)</th><th>Current (A)</th></tr>"
              "<tr><td>Ethix S5</td><td>16.8</td><td>300</td><td>3.0</td></tr><tr><td></td><td>16.3</td><td>1100</td><td>20.0</td></tr></table>")
    assert thrust_tables(unread) == []  # the rows name their own propeller, whose size cannot be read: not the heading's


def test_one_thrust_table_per_throttle_sweep_at_its_lowest_stated_voltage():
    """CAT-032 and CAT-040: rows whose stated voltage sags as the throttle rises are one sweep, one table at the lowest voltage its rows
    state (the voltage under its heaviest load, where its maximum thrust, current and speed were measured), every point keeping the
    voltage its row states. Another propeller, or a throttle or thrust that falls back, starts a new sweep; a stated voltage above the
    row before it does not (a measured voltage wobbles by hundredths of a volt within one sweep, MN805-S in tests_scrape); sweeps on one
    propeller at one voltage are one table."""
    gemfan = thrust_tables("<h3>Gemfan 5146 3 blade propeller</h3>" + table((16.8, 2.9, 290, 48.7, 12300, 40), (16.2, 20.1, 1120, 325.6, 23900, 100),
                                                                           (22.4, 4.0, 420, 89.6, 15200, 40), (21.7, 29.8, 1710, 646.7, 30100, 100)))
    assert [(t["voltage_v"], [p["voltage_v"] for p in t["points"]]) for t in gemfan] == [(16.2, [16.8, 16.2]), (21.7, [22.4, 21.7])]
    sag = thrust_tables("<h3>HQ5045 3-blade propeller</h3>" + table(*[(v, a, g, round(v * a, 1), r, t) for v, a, g, r, t in
                                                                     ((25.2, 2.0, 200, 9000, 30), (24.6, 8.0, 600, 15000, 50), (23.5, 18.0, 1100, 21000, 70),
                                                                      (22.1, 30.0, 1600, 25000, 85), (20.6, 44.0, 2050, 28000, 100))]))
    assert len(sag) == 1 and sag[0]["voltage_v"] == 20.6 and [p["voltage_v"] for p in sag[0]["points"]] == [25.2, 24.6, 23.5, 22.1, 20.6]  # an 18 % sag is still one sweep
    assert sag[0]["points"][-1] == {"voltage_v": 20.6, "current_a": 44.0, "thrust_g": 2050, "power_w": 906.4, "rpm": 28000, "throttle_pct": 100}
    down = thrust_tables("<h3>HQ5045 3-blade propeller</h3>" + table((22.2, 30.0, 1600, 666.0, 25000, 100), (22.2, 12.0, 800, 266.4, 17000, 60), (22.2, 3.0, 250, 66.6, 9000, 30)))
    assert [(t["voltage_v"], [p["throttle_pct"] for p in t["points"]]) for t in down] == [(22.2, [100, 60, 30])]  # each row falls back; one voltage, one table
    rise = thrust_tables("<h3>HQ5045 3-blade propeller</h3>" + table((22.2, 3.0, 250, 66.6, 9000, 30), (22.2, 12.0, 800, 266.4, 17000, 60),
                                                                      (22.3, 30.0, 1600, 669.0, 25000, 100)))
    # the throttle and the thrust keep rising, so the 22.3 V row is the same sweep: no amount of voltage decides, a voltage that rises is no new supply setting
    assert [(t["voltage_v"], [p["voltage_v"] for p in t["points"]]) for t in rise] == [(22.2, [22.2, 22.2, 22.3])]
    again = thrust_tables("<h3>HQ5045 3-blade propeller</h3>" + table((22.2, 3.0, 250, 66.6, 9000, 30), (22.3, 30.0, 1600, 669.0, 25000, 100),
                                                                       (25.0, 3.5, 300, 87.5, 9800, 30), (24.8, 34.0, 1900, 843.2, 27000, 100)))
    assert [(t["voltage_v"], len(t["points"])) for t in again] == [(22.2, 2), (24.8, 2)]  # another supply setting starts its throttle again
    # the saved T-Motor U8II Pro table: the 27x8.8 sweep reads 48 V up to 55 % and 47 V from 60 %; the 28x9.2 rows that follow are a new sweep
    tm = thrust_tables((FIX / "tmotor_u8ii_pro_tables.html").read_text())
    assert [(t["voltage_v"], t["prop_diameter_in"], t["prop_pitch_in"], t["prop_name"], len(t["points"])) for t in tm] == [
        (47.0, 27.0, 8.8, "T-MOTO G27*8.8", 11), (47.0, 28.0, 9.2, "T-MOTOR G28*9.2", 11)]
    assert [p["voltage_v"] for p in tm[0]["points"]] == [48.0] * 4 + [47.0] * 7 and [p["throttle_pct"] for p in tm[1]["points"]][:2] == [40.0, 45.0]
    # the engine matches a 12S pack at its nominal 44.4 V to the 27 in sweep: 47 V is inside match_table's 6 % window, 48 V would not be
    schema_tables = [ThrustTable.model_validate(dict(t, provenance={"source_id": "src-0", "derivation": "parsed_html"})) for t in tm]
    hit = match_table(schema_tables, PropModel(27.0, 8.8, 2), 12 * 3.7)
    assert hit is not None and hit.prop_name == "T-MOTO G27*8.8" and len(hit.points) == 11 and abs(48.0 - 44.4) / 44.4 > 0.06
    _, _, sample = parse_component_page((FIX / "sample_motor_page.html").read_text(), "motor", "SAMPLE", "2306 1755KV")
    assert [(t["voltage_v"], t["prop_name"], len(t["points"])) for t in sample] == [(22.2, "5.1x4.6x3", 3), (14.8, "5.1x4.6x3", 1)]  # the prop cell as the page writes it


def test_typed_fields_keep_a_part_to_its_own_fields_and_a_reading_to_every_alternative():
    """The typing gates behind `parse_component_page`. A value listing figures joined by '/' in one unit states alternatives, and the
    pair is typed only when its reading holds every one: a figure holds itself, a range (a `_min` and `_max` pair) every alternative
    inside it; a key that names the parts ('Continuous/Burst') lists none. A pair whose every field is one the part does not carry stays
    raw (the shared synonyms are written for motors), and a field typed beside the part's own is left out. Every pair kept raw keeps its
    text and is named in the notes. A propeller's weight is its mass per unit: typed as `mass_g_each` where the normaliser has that
    synonym (CAT-027), never `mass_g`."""
    assert alternatives("2/1.5/2mm") == {2.0, 1.5} and alternatives("1855KV / 2755KV") == {1855.0, 2755.0} and alternatives("1/4 inch") == {1.0, 4.0}
    assert alternatives("35A/10s") == set() and alternatives("31.6g/1.11oz") == set() and alternatives("6S / 11.1-22.2V") == set() and alternatives("16x16/19x19") == set()
    motor = {"Shaft": "2/1.5/2mm", "Weight": "3.8g/4.2g", "Lipo Cells": "3/4S", "Recommended Prop": "5/6 inch",
             "Max Current": "35A/10s", "Voltage Range": "4S/6S", "Dimensions": "84.8/44/12.4mm", "Mounting holes": "16x16/19x19 M3"}
    notes: list[str] = []
    fields, unmapped = typed_fields(motor, "motor", notes)
    assert fields == {"cells_min": 4, "cells_max": 6, "mount_patterns": ["16x16", "19x19"], "mount_screw": "M3"}
    # 'Shaft' read as 2.0 and '3/4S' as 4 to 4 hold one alternative each: kept raw by the gate; the normaliser itself reads no figure from
    # the weights, the propeller sizes, a current rated over 10 s (a burst, which a motor's record holds none of) or the slashed sizes
    assert unmapped == {k: motor[k] for k in ("Shaft", "Weight", "Lipo Cells", "Recommended Prop", "Max Current", "Dimensions")}
    assert notes == [f"kept raw: '{k}: {motor[k]}' lists alternatives, not one figure" for k in ("Shaft", "Lipo Cells")]
    # three or more alternatives: the range read from them holds the ones between its ends; a range that misses one is no reading of the value
    assert typed_fields({"Lipo Cells": "3S/4S/6S"}, "motor") == ({"cells_min": 3, "cells_max": 6}, {})
    assert typed_fields({"Lipo Cells": "2S/3S/4S/6S"}, "motor") == ({"cells_min": 2, "cells_max": 6}, {})
    said: list[str] = []
    assert typed_fields({"Lipo Cells": "3-4S/6S"}, "motor", said) == ({}, {"Lipo Cells": "3-4S/6S"})  # read as 3 to 4: the 6S alternative lies outside
    assert said == ["kept raw: 'Lipo Cells: 3-4S/6S' lists alternatives, not one figure"]
    assert typed_fields({"KV": "1855KV / 2755KV"}, "motor") == ({}, {"KV": "1855KV / 2755KV"})  # two windings named: no KV is the part's
    # a key that names its parts gives each figure a name: the gate admits the normaliser's whole reading of the pair, every figure it types,
    # with no note; the same value under a key that names no parts lists alternatives, and a reading of one of them stays raw
    parts_named, said = {"Discharge Rate (Continuous/Burst)": "120C / 240C"}, []
    reading = normalise_record(parts_named, "battery")[0]
    assert reading["c_rating_cont"] == 120.0 and typed_fields(parts_named, "battery", said) == (reading, {}) and said == []
    assert typed_fields({"Discharge Rate": "120C / 240C"}, "battery") == ({}, {"Discharge Rate": "120C / 240C"})
    prop, said = {"Max Current": "50A", "Motor KV": "2300KV", "Stator Size": "2207"}, []
    assert typed_fields(prop, "propeller", said) == ({}, prop)
    assert said == ["kept raw: 'Max Current' reads as max_current_a, which a propeller does not carry", "kept raw: 'Motor KV' reads as kv, which a propeller does not carry",
                    "kept raw: 'Stator Size' reads as stator_dia_mm, stator_len_mm, which a propeller does not carry"]
    w_notes: list[str] = []  # a propeller's weight is one propeller's, as the normaliser reads it, unless the line names another unit
    assert typed_fields({"Weight": "3.8g"}, "propeller", w_notes) == ({"mass_g_each": 3.8}, {}) and w_notes == []
    assert typed_fields({"Weight": "16.8g/pc"}, "propeller")[0] == {"mass_g_each": 16.8}
    for line in ({"Weight(Single Blade)": "27.5g"}, {"Weight": "10.1 g/blade"}, {"Weight": "20g/pair"}, {"Weight (4pcs)": "16g"}):
        assert typed_fields(line, "propeller") == ({}, line), line  # the normaliser reads a blade's, a pair's or a pack's weight as no propeller's
    for line in ({"Weight per set": "12g"}, {"Weight": "8g per pack"}):  # read by the normaliser as one propeller's: the gate keeps them raw
        w_notes = []
        assert normalise_record(line, "propeller")[0] and typed_fields(line, "propeller", w_notes) == ({}, line)
        assert "names a unit other than one propeller" in w_notes[0], line
    assert w_notes == ["kept raw: 'Weight: 8g per pack' names a unit other than one propeller ('per pack'): a propeller states it per unit (mass_g_each)"]
    assert typed_fields({"Weight": "3.8g", "Net Weight": "4.1g"}, "propeller")[0] == {}  # two per-unit weights that differ: neither
    battery, said = {"Max Current": "50A", "Capacity": "2200mAh"}, []
    assert typed_fields(battery, "battery", said) == ({"capacity_mah": 2200.0}, {"Max Current": "50A"}) and said == ["kept raw: 'Max Current' reads as max_current_a, which a battery does not carry"]
    frame, said = {"Mounting holes": "16x16 M3", "Wheelbase": "225mm"}, []
    assert typed_fields(frame, "frame", said) == ({"motor_mount_patterns": ["16x16"], "wheelbase_mm": 225.0}, {})
    assert said == ["left out: mount_screw, which a frame does not carry"]
    # a part that nests others carries their fields: a stack's flight controller and ESC, a powertrain's propeller mass per unit
    assert typed_fields({"MCU": "STM32F722", "Constant Current": "55A", "Weight": "21g"}, "stack") == ({"mcu": "STM32F722", "cont_current_a": 55.0, "mass_g": 21.0}, {})
    assert {"mcu", "cont_current_a", "mass_g"} <= part_fields("stack") and {"kv", "mass_g", "mass_g_each"} <= part_fields("powertrain")
    assert "mass_g" not in part_fields("propeller") and "mass_g_each" in part_fields("propeller") and part_fields("not a category") is None
    page_notes: list[str] = []
    fields, unmapped, _ = parse_component_page("<p>Shaft: 2/1.5/2mm<br>Weight: 31g<br>KV: 1855KV / 2755KV</p>", "motor", "X", "Y", notes=page_notes)
    assert fields == {"mass_g": 31.0} and unmapped == {"Shaft": "2/1.5/2mm", "KV": "1855KV / 2755KV"}
    assert "kept raw: 'Shaft: 2/1.5/2mm' lists alternatives, not one figure" in page_notes


def test_a_maximum_current_taken_from_the_thrust_tables_is_computed():
    """A motor page that states no maximum current takes the largest current its own thrust tables show (`max_current_from_tables`).
    The page never states that value, so the record files it with derivation computed beside the fields parsed from the page, and the
    notes name the tables. A stated maximum current is kept as parsed, and nothing is computed."""
    page = "<p>KV: 1750KV<br>Weight: 31g</p><h3>HQ5045 3-blade propeller</h3>" + table()
    notes: list[str] = []
    derived: dict = {}
    fields, _, tables = parse_component_page(page, "motor", "X", "Y", notes=notes, field_derivation=derived)
    assert fields == {"kv": 1750.0, "mass_g": 31.0, "max_current_a": 20.0} and derived == {"max_current_a": Derivation.COMPUTED} and len(tables) == 1
    assert notes == ["max_current_a 20.0 A computed: the largest current in the page's thrust tables (no maximum current stated)"]
    cap = RawCapture(url="https://example.invalid/x-2207", fetched_at=date(2026, 11, 7), content_type="text/html", sha256="0" * 64, path="/tmp/x.html")
    rec = ingest_capture(cap, page.encode(), "motor", "X", "Y", "X", PublisherClass.MANUFACTURER)
    prov = rec.to_component_dict()["provenance"]
    assert prov["max_current_a"]["derivation"] == "computed" and prov["kv"]["derivation"] == prov["thrust_tables"]["derivation"] == "parsed_html"
    assert rec.notes == notes  # the record's notes carry the same line
    derived = {}
    fields, _, _ = parse_component_page(page.replace("Weight: 31g", "Weight: 31g<br>Max Current: 35A"), "motor", "X", "Y", field_derivation=derived)
    assert fields["max_current_a"] == 35.0 and derived == {}


# a page in the T-Motor store's layout (CAT-040): shared rows, then one block per KV in the same table, and a test table whose row-spanned
# 'Type' cell names the variant of each sweep; the saved store pages are in tests_scrape/test_html_layouts.py
VARIANT_PAGE = ("<table><tr><td>Motor Size</td><td>Φ89*44.4mm</td><td>Configuration</td><td>24N28P</td></tr>"
                "<tr><td>KV</td><td>120</td><td>Rated Voltage (Lipo)</td><td>6-12S</td></tr><tr><td>Weight</td><td>620g</td><td>Internal Resistance</td><td>48mΩ</td></tr>"
                "<tr><td>KV</td><td>150</td><td>Rated Voltage (Lipo)</td><td>6-12S</td></tr><tr><td>Weight</td><td>625g</td><td>Internal Resistance</td><td>32mΩ</td></tr></table>"
                "<table><tr><th>Type</th><th>Propeller</th><th>Throttle</th><th>Voltage (V)</th><th>Thrust (g)</th><th>Current (A)</th></tr>"
                "<tr><td rowspan='2'>X KV120</td><td rowspan='2'>G30*10.5</td><td>40%</td><td>47.99</td><td>3321</td><td>6.28</td></tr>"
                "<tr><td>100%</td><td>48.01</td><td>14300</td><td>64.69</td></tr>"
                "<tr><td rowspan='2'>X KV150</td><td rowspan='2'>G28*9.2</td><td>40%</td><td>47.92</td><td>3758</td><td>7.55</td></tr>"
                "<tr><td>100%</td><td>47.80</td><td>16028</td><td>75.17</td></tr></table>")


def test_a_page_of_several_kv_variants_is_read_one_variant_at_a_time():
    """CAT-040: a spec-table row that names a KV opens that variant's block, and the rows after it in that table are the block's; the
    rows before are shared. A test row's label ('X KV150', a row-spanned 'Type' cell) ties its sweep to that variant. Each variant reads
    its block, the shared rows and its own tables (`page_variants`, `parse_variants`); one record reads the variant its name states,
    and a name that states no KV, or a KV none of them is, holds the record with both sides named (`parse_component_page`).
    `ingest_variants` gives one candidate per variant, named by the record's MPN with the variant's KV."""
    reading = page_variants(VARIANT_PAGE, "motor")
    assert reading.common == {"Motor Size": "Φ89*44.4mm", "Configuration": "24N28P"} and reading.notes == []
    assert [(v.kv, v.named_by, v.pairs["Weight"], v.pairs["Motor Size"], [(t["voltage_v"], t["prop_diameter_in"], len(t["points"])) for t in v.tables])
            for v in reading.variants] == [(120.0, "the row 'KV: 120'", "620g", "Φ89*44.4mm", [(47.99, 30.0, 2)]), (150.0, "the row 'KV: 150'", "625g", "Φ89*44.4mm", [(47.8, 28.0, 2)])]
    assert [(p.kv, p.fields["kv"], p.fields["mass_g"], p.fields["rm_ohm"], p.fields["max_current_a"], p.field_derivation) for p in parse_variants(VARIANT_PAGE, "motor")] == [
        (120.0, 120.0, 620.0, 0.048, 64.69, {"max_current_a": Derivation.COMPUTED}), (150.0, 150.0, 625.0, 0.032, 75.17, {"max_current_a": Derivation.COMPUTED})]
    notes: list[str] = []
    fields, _, tables = parse_component_page(VARIANT_PAGE, "motor", "X", "X KV150", notes=notes)
    assert fields["kv"] == 150 and fields["mass_g"] == 625 and [t["prop_diameter_in"] for t in tables] == [28.0]
    assert notes[0] == "one of 2 KV variants the page lists (KV 120, 150): this record reads KV 150, named by the row 'KV: 150', its own rows and 1 thrust table(s)"
    for name, why in (("X", "states no KV, so no variant is this record's"), ("X KV170", "states KV 170, which none of them is")):
        notes = []
        fields, _, tables = parse_component_page(VARIANT_PAGE, "motor", "X", name, notes=notes)
        assert notes == [f"held: the page lists KV variants 120, 150; the name '{name}' {why}"] and "kv" not in fields and tables == []
    cap = RawCapture(url="https://example.invalid/x", fetched_at=date(2026, 11, 7), content_type="text/html", sha256="0" * 64, path="/tmp/x.html")
    recs = ingest_variants(cap, VARIANT_PAGE.encode(), "motor", "B", "X KV120", "B", PublisherClass.MANUFACTURER)
    assert [(r.mpn, r.name, r.fields["kv"], len(r.thrust_tables), is_held(r)) for r in recs] == [("X KV120", "B X KV120", 120.0, 1, None), ("X KV150", "B X KV150", 150.0, 1, None)]
    assert recs[1].notes[0] == "one of 2 KV variants the page lists (KV 120, 150): this record is KV 150, named by the row 'KV: 150', with its own rows and 1 thrust table(s)"
    assert recs[1].to_component_dict()["provenance"]["max_current_a"]["derivation"] == "computed" and recs[0].component_id() != recs[1].component_id()
    (held,) = ingest_variants(cap, VARIANT_PAGE.encode(), "motor", "B", "X KV170", "B", PublisherClass.MANUFACTURER)
    assert is_held(held) == "the page lists KV variants 120, 150; the name 'X KV170' states KV 170, which none of them is"
    # a row naming the item by its KV opens a block as a KV row does, and so does a label naming a KV no block names
    items = VARIANT_PAGE.replace("<td>KV</td><td>120</td>", "<td>Test Item</td><td>X KV120</td>").replace("<td>KV</td><td>150</td>", "<td>Model</td><td>X-KV150</td>")
    assert [(v.kv, v.named_by) for v in page_variants(items, "motor").variants] == [(120.0, "the row 'Test Item: X KV120'"), (150.0, "the row 'Model: X-KV150'")]
    assert [(p.fields["kv"], p.notes[-1]) for p in parse_variants(items, "motor")][0] == (120.0, "max_current_a 64.69 A computed: the largest current in the KV 120 thrust tables (no maximum current stated)")
    assert "kv 120 from the row 'Test Item: X KV120'" in parse_variants(items, "motor")[0].notes
    labels_only = VARIANT_PAGE.split("</table>", 1)[1]
    assert [(v.kv, v.named_by, v.pairs) for v in page_variants(labels_only, "motor").variants] == [(120.0, "the test-table label 'X KV120'", {}), (150.0, "the test-table label 'X KV150'", {})]
    # a part without a KV has one reading, whatever its rows name
    assert len(page_variants(VARIANT_PAGE, "esc").variants) == 1 and parse_variants(VARIANT_PAGE, "propeller")[0].tables == []


def details(summary: str, body: str) -> str:
    return f"<details><summary>{summary}</summary>{body}</details>"


def test_a_details_section_whose_summary_names_one_kv_ties_its_tables_to_that_kv():
    """CAT-032: a table in a <details> section whose <summary> names exactly one KV is that variant's (EMAX's load-test section per
    winding, the saved page in tests_scrape), as a test-table label ties a sweep: a <details> inside the section (a collapsible block of
    propellers) belongs to it, and a summary naming two KVs names no variant, so its table is not filed on a page of several. A label
    column names the variant of its rows over the section's."""
    page = (details("800KV", "<h3>HQ8045 3-blade propeller</h3>" + table())
            + details("900KV", details("Propellers", "<h3>GF9045 3-blade propeller</h3>" + table()))
            + details("800KV / 900KV", "<h3>HQ5045 3-blade propeller</h3>" + table()))
    reading = page_variants(page, "motor")
    assert [(v.kv, v.named_by, [t["prop_name"] for t in v.tables]) for v in reading.variants] == [
        (800.0, "the section '800KV'", ["HQ8045 3-blade propeller"]), (900.0, "the section '900KV'", ["GF9045 3-blade propeller"])]
    assert reading.notes == ["1 thrust table(s) on the page name no KV variant: not filed, the page lists KV 800, 900"]
    labelled = details("800KV", VARIANT_PAGE.split("</table>", 1)[1])  # the test table's 'Type' cells name X KV120 and X KV150
    assert [(v.kv, v.named_by) for v in page_variants(labelled, "motor").variants] == [(120.0, "the test-table label 'X KV120'"), (150.0, "the test-table label 'X KV150'")]


def test_the_kv_a_name_states_files_when_the_page_states_none_and_holds_the_record_when_they_differ():
    """CAT-040: a page of one variant whose rows and test-table labels state no KV takes the KV its product name states, the maker's own
    statement on its own page (derivation parsed_html), and the notes say it came from the name; a KV the name states that differs from
    the page's holds the record at ingest with both values (`normalise.kv_name_conflict`), never a silent pick. A name naming two KVs
    states none, and a part without a KV takes none from its name. `kv_figures` reads the forms makers write; `with_kv` names a variant
    from the record's MPN."""
    page = "<table><tr><td>Weight</td><td>148g</td></tr><tr><td>Rated Voltage</td><td>3-4S</td></tr></table>"
    notes: list[str] = []
    fields, _, _ = parse_component_page(page, "motor", "T-Motor", "U3 KV700", notes=notes)
    assert fields == {"kv": 700.0, "mass_g": 148.0, "cells_min": 3, "cells_max": 4}
    assert notes == ["kv 700 from the product name 'U3 KV700': no row or test-table label on the page states a KV"]
    cap = RawCapture(url="https://example.invalid/u3", fetched_at=date(2026, 11, 7), content_type="text/html", sha256="0" * 64, path="/tmp/u3.html")
    rec = ingest_capture(cap, page.encode(), "motor", "T-Motor", "U3", "T-Motor", PublisherClass.MANUFACTURER, name="U3 KV700 Industrial UAV Motor")
    assert rec.fields["kv"] == 700 and rec.to_component_dict()["provenance"]["kv"]["derivation"] == "parsed_html" and not is_held(rec)
    stated = page.replace("<tr><td>Weight", "<tr><td>KV</td><td>85</td></tr><tr><td>Weight")
    notes = []
    fields, _, _ = parse_component_page(stated, "motor", "T-Motor", "U8 LITE KV100", notes=notes)
    assert fields["kv"] == 85 and notes == []  # the page's own KV, never the name's
    held = ingest_capture(cap, stated.encode(), "motor", "T-Motor", "U8 LITE KV100", "T-Motor", PublisherClass.MANUFACTURER, name="U8 LITE KV100")
    assert is_held(held) == ("the name 'U8 LITE KV100' names 100KV and the page states KV 85: the record names one motor, and which one the two figures "
                             "describe is not told")
    assert parse_component_page(page.replace("<tr><td>Weight", "<tr><td>KV</td><td>700</td></tr><tr><td>Weight"), "motor", "T-Motor", "U3 KV700")[0]["kv"] == 700
    assert "kv" not in parse_component_page(page, "motor", "EMAX", "ECOII-3210", "ECOII 3210 800KV 900KV")[0]
    assert "kv" not in parse_component_page(page, "esc", "T-Motor", "FLAME 60A KV100")[0]  # an ESC carries no KV, whatever its name says
    assert kv_figures("MN805S KV120") == [120.0] and kv_figures("U12 II-KV60") == [60.0] and kv_figures("501-XKV240") == [240.0] and kv_figures("2207 1750KV") == [1750.0]
    assert kv_figures("1855KV / 2755KV") == [1855.0, 2755.0] and kv_figures("MN4116 KV340") == [340.0] and kv_figures("KV Value") == [] and kv_figures(None) == []
    assert name_kv("U8II Pro KV100") == 100 and name_kv(None, "MN805 S KV120") == 120 and name_kv("ECOII 3210 800KV 900KV", "X KV800") is None and name_kv("T-MOTOR001529") is None
    assert with_kv("MN805 S KV120", 150) == "MN805 S KV150" and with_kv("XING2 2207 1750KV", 2750) == "XING2 2207 2750KV" and with_kv("T-MOTOR001529", 110) == "T-MOTOR001529 KV110"


def test_a_cell_count_is_never_a_voltage():
    """CAT-040: a voltage cell reads the volts it prints, '12S (48V)' 48 V; a cell count alone ('12S') is no voltage, so its rows are not
    filed (a table needs its voltage, never a guessed one, nor the row above's) and the notes say which count they state."""
    tables = thrust_tables("<h3>HQ5045 3-blade propeller</h3>" + table(("12S (48V)", 3.0, 300, 144.0, 12000, 40), ("12S (48V)", 20.0, 1100, 960.0, 23800, 100)))
    assert [(t["voltage_v"], [p["voltage_v"] for p in t["points"]]) for t in tables] == [(48.0, [48.0, 48.0])]
    notes: list[str] = []
    assert thrust_tables("<h3>HQ5045 3-blade propeller</h3>" + table((22.2, 3.0, 300, 66.6, 12000, 40), ("6S", 20.0, 1100, 440.0, 23800, 100)), notes) == [
        {"voltage_v": 22.2, "prop_diameter_in": 5.0, "prop_pitch_in": 4.5, "prop_blades": 3, "prop_name": "HQ5045 3-blade propeller",
         "points": [{"voltage_v": 22.2, "current_a": 3.0, "thrust_g": 300, "power_w": 66.6, "rpm": 12000, "throttle_pct": 40}]}]
    assert notes == ["thrust rows on HQ5045 3-blade propeller state 6S and no voltage: a cell count is no voltage, so they are not filed"]


def test_a_table_is_laid_out_as_a_browser_lays_it_out():
    """CAT-040: a row-spanned cell holds in every row it spans, wherever it sits in the row: rows under one item and one propeller whose
    voltage cell opens a new span half way (the U15 II layout) are data rows, never section rows (the 60 V row's power '1494' was read
    as a 1.4 x 9.4 propeller); a single cell across the table is a section row. A row a row-spanned cell reaches into is no key/value
    line (a matching guide's 'KV320 | ALPHA 60A 6S'), and a four-cell row with an empty half states the half it fills."""
    u15 = ("<table><tr><th>Item No.</th><th>Voltage (V)</th><th>Prop</th><th>Throttle</th><th>Current (A)</th><th>Power (W)</th><th>Thrust (G)</th></tr>"
           "<tr><td rowspan='4'>U15 KV80</td><td rowspan='2'>50</td><td rowspan='4'>G40x13.1</td><td>50%</td><td>19.9</td><td>995</td><td>8900</td></tr>"
           "<tr><td>100%</td><td>110.4</td><td>5520</td><td>28900</td></tr>"
           "<tr><td rowspan='2'>60</td><td>50%</td><td>24.9</td><td>1494</td><td>12200</td></tr>"
           "<tr><td>100%</td><td>143</td><td>8580</td><td>36500</td></tr>"
           "<tr><td colspan='7'>Notes: motor temperature at 100% throttle after 1 min.</td></tr></table>")
    assert [(t["voltage_v"], t["prop_diameter_in"], t["prop_pitch_in"], [p["power_w"] for p in t["points"]]) for t in thrust_tables(u15)] == [
        (50.0, 40.0, 13.1, [995.0, 5520.0]), (60.0, 40.0, 13.1, [1494.0, 8580.0])]
    guide = ("<table><tr><td>Arm Set</td><td>Motor</td><td>KV</td><td>Default ESC</td><td>Propeller</td></tr>"
             "<tr><td rowspan='2'>601-X</td><td rowspan='2'>MN601-S</td><td>KV170</td><td>ALPHA 60A 12S</td><td rowspan='2'>MF2009</td></tr>"
             "<tr><td>KV320</td><td>ALPHA 60A 6S</td></tr></table>"
             "<table><tr><td>Lead Cable</td><td>14AWG*150mm</td><td></td><td></td></tr><tr><td>KV</td><td>120</td><td>Weight</td><td>620g</td></tr></table>")
    assert spec_pairs(guide) == {"Lead Cable": "14AWG*150mm", "KV": "120", "Weight": "620g"}
    assert [v.kv for v in page_variants(guide, "powertrain").variants] == [120.0]  # 'ALPHA 60A 6S' under 'KV320' names no KV 60


def test_two_pairs_that_read_one_field_differently_type_neither():
    """typed_fields' third gate (CAT-040): a combo page states its motor's and its ESC's weights under one key ('Weight (Incl. Cable)':
    52±2g and 21g); neither is the combo's mass, so neither is typed, the line stays raw and the notes name both, never a silent pick of
    the last; a motor weight beside the combo's 'Weight' does the same. Two statements of one value type it, and the propeller range
    is widened over every key that states one, as the normaliser does. A mass is read as DECISIONS.md section 6 has it: a weight
    without the part's own cables or with its packing is no part's mass (the normaliser keeps such a line raw itself), a weight with
    its own cables is the mass over a line that does not say what it weighs, and statements that stand must agree; a value printing
    masses that disagree, in such a conflict, leaves the choice to the normaliser and none is typed."""
    combo = {"KV": "1000", "Weight (Incl. Cable)": "52±2g", "Weight (Single Propeller)": "3.36g", "Rated Voltage(Lipo)": "3S-4S"}
    said: list[str] = []
    assert typed_fields(combo, "powertrain", said, {"Weight (Incl. Cable)": ["52±2g", "21g"]}) == (
        {"kv": 1000.0, "cells_min": 3, "cells_max": 4}, {"Weight (Incl. Cable)": "52±2g", "Weight (Single Propeller)": "3.36g"})
    assert said == ["kept raw: 'Weight (Incl. Cable): 52±2g' and 'Weight (Incl. Cable): 21g' read as mass_g with different values, so none is typed"]
    said = []
    assert typed_fields({"Weight": "260g", "Motor Weight": "52±2g"}, "powertrain", said) == ({}, {"Weight": "260g", "Motor Weight": "52±2g"})
    assert said == ["kept raw: 'Weight: 260g' and 'Motor Weight: 52±2g' read as mass_g with different values, so none is typed"]
    assert typed_fields({"Weight": "31g", "Motor Weight": "31 g"}, "motor") == ({"mass_g": 31.0}, {})
    cables, said = {"Weight Including Cables": "375g", "Weight Excluding Cables": "345g"}, []
    assert typed_fields(cables, "motor", said) == ({"mass_g": 375.0}, {"Weight Excluding Cables": "345g"}) and said == []
    said = []
    assert typed_fields({"Weight": "30g", "Weight (incl. cable)": "33g"}, "motor", said) == ({"mass_g": 33.0}, {"Weight": "30g"})
    assert said == ["kept raw: 'Weight: 30g' beside 'Weight (incl. cable): 33g', its weight with its own cables: a part's mass is its weight as delivered"]
    assert typed_fields({"Weight": "72 g without silicone wire"}, "motor") == ({}, {"Weight": "72 g without silicone wire"})
    assert typed_fields({"Weight": "38g(PIXHAWK only)"}, "flight_controller", None, {"Weight": ["38g(PIXHAWK only)", "24.5g(0.86oz) without wire"]})[0] == {"mass_g": 38.0}
    assert typed_fields({"Weight": "16g without wire"}, "flight_controller", None, {"Weight": ["16g without wire", "18g"]})[0] == {"mass_g": 18.0}  # the statement that stands
    # the normaliser reads a value that prints the part's weight and its weight with its wires as the latter, 54 g; beside a weight without
    # the wires, no mass, it stands; beside another mass the readings disagree, and a value printing masses that disagree types none
    several = {"Weight": ["16.5g(0.58oz), 54g(1.9oz when all the connect wires included)", "16g(0.56oz) without wire"]}
    assert typed_fields({"Weight": several["Weight"][0]}, "flight_controller", None, several)[0] == {"mass_g": 54.0}
    several = {"Weight": [several["Weight"][0], "18g"]}
    assert typed_fields({"Weight": several["Weight"][0]}, "flight_controller", None, several)[0] == {}
    assert typed_fields({"Recommended Prop": "5 inch", "Prop": "5.1 inch"}, "motor")[0] == {"prop_min_in": 5.0, "prop_max_in": 5.1}
