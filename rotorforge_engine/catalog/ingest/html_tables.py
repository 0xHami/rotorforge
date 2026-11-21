"""Read specification tables and thrust tables out of a manufacturer's HTML page.

Works on the shapes manufacturers actually use:
  * key/value spec tables (two columns, two pairs side by side, <dt>/<dd>; a pair needs a key and a value)
  * "Key: value" lines in <li>, <p> and <div> elements, one line per <br>, each element's own text only: a nested list is
    read item by item, never as one run-on value, and a heading inside a list item (a store's option picker) is no part of
    the item's line (an item whose only content is a heading reads the heading); a key whose value follows on the next
    line or in a nested list of one line ('Weight:<br/> 43.2 g/blade') is one statement; a <div> whose own text is not split
    at <br> is read only as one line of a run of such lines (a specification written one line per <div>), never on its own
    (a breadcrumb, a stock or rating line, a customer's question, a coupon notice), and one split at <br> is read line by line
    when two or more of its lines state pairs (a customer's reply is not); a <br> that only wraps a key inside an inline element
    ('Supported <br class="visible-xs"> Battery Series:') is no break; a value made only of zero-width characters is no value;
    a heading over a nested list of a product's parts ('Weight' over 'Flight Controller Module: 110g') gives each item its
    weight or size; a value that ends with a colon is a label, and a table cell that holds a table is a grid of its own, never
    one value
  * never a form control or its caption, in a line, a table row, a definition list, a caption or a heading: a store's variant
    picker ('KV: 730KV' in the <label> of a <select> offering 730KV and 830KV, or a variations table whose row is '<label>KV</label>
    | <select>') shows the shopper's current choice among alternatives, not a statement of the part, so the text of a control or
    its caption (a <label>, an <option>, a button) is never read, and a line, a table row or a definition that holds a control a
    shopper picks or types in is no pair, nor is a line beside one (its caption, the choice it shows, its help text)
  * never the page's navigation, banner or footer (a <nav>, a page-level <header> or <footer>, their ARIA roles) nor a form a
    shopper fills in: a store's contact block, a sidebar menu, a site header's product menu, a purchase form's loyalty points
  * thrust tables with a header row (throttle, thrust, current, power, rpm, efficiency), laid out as a browser lays them out
    (a row-spanned cell fills its column in the rows below); the propeller comes from a prop column, a section row inside the
    table, or the table's caption or the heading above it; one throttle sweep is one table at the lowest voltage its rows
    state, every point keeping the voltage its row states; a cell count is never a voltage
  * pages that list several KV variants of one motor: a spec block per KV, and test rows labelled with the KV they were
    measured on or tables in a <details> section whose <summary> names that KV (`page_variants`); each variant is read on its
    own (`parse_variants`), without the shared line that lists the page's KVs ('KV: 90/108'), and one record's reading is the
    variant its name states (`parse_component_page`)
The pairs are typed by the normaliser behind three gates (`typed_fields`): a field the part's schema model does not carry, a
reading that does not hold every alternative its value lists, and statements that read one field differently, under one key
or two (a combo page's motor and ESC weights, a stack page's two 'Weight' rows) stay raw; a figure the normaliser reads per unit
(a propeller's weight is its mass_g_each) stays raw where the line names another unit, and a mass is the part's weight as delivered
(DECISIONS.md section 6: with its own cables where the page states it, never a weight without them). On a page that describes
several parts under block titles ('FC Specifications', 'ESC Specifications', a combo table's rows naming each part), a field is typed
from the block of the part the record files and another part's statement stays raw, named (`_Blocks`, `_block_wants`); a part made of
parts runs on the cells all its parts take, computed (`_combo_cells`). A motor's maximum current taken from its tables is
filed as computed (`max_current_from_tables`), never on a page whose one reading lists several KV variants in its lines
('KV: 1855KV / 2755KV', `normalise.split_kv_variants`). The pairs a record is read from go back to the caller (`typed_from`), so
`normalise.derive_fields` notes the record's own lines and never another part's. No site-specific code: a site adapter only
decides which URL to fetch and which category the page is, then calls these functions.
"""
from __future__ import annotations

import re
from functools import cache
from typing import NamedTuple, get_args

from ...schema.components import CATEGORY_MODEL, Category, ComponentBase
from ...schema.provenance import Derivation
from ..validate import PITCH_RATIO_BAND
from .normalise import canonical_key, normalise_record, number, prop_size, split_kv_variants, thrust_column

# the note of a KV a page of one variant takes from the record's name (`parse_component_page`); an adapter that reads the KV from a
# line of its own page (Happymodel's model line) knows the name gave it by this note
NAME_KV_NOTE = "kv {kv:g} from the product name '{who}': no row or test-table label on the page states a KV"

HELD_PREFIX = "held: "  # a note that starts so keeps the record out of the candidates (`fetch.is_held`)

# elements whose text is a form control's caption, the choices it offers or the value it shows, never a statement of the part: they are
# never read, whether in a line, a table cell, a definition, a caption or a heading
_CONTROL_TEXT = frozenset({"button", "datalist", "label", "legend", "optgroup", "option", "output", "select", "textarea"})
# elements whose text is never part of a parent's "Key: value" line: list items, paragraphs and divisions are read on their own, tables
# and definition lists by their own rules; headings, forms, scripts and the other block containers end the parent's line; a form control
# and its caption (`_CONTROL_TEXT`) are no specification text and are never read
_BLOCK = _CONTROL_TEXT | frozenset({"address", "article", "aside", "blockquote", "dd", "details", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer",
                                    "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "input", "li", "main", "meter", "nav", "noscript", "ol", "p", "pre",
                                    "progress", "script", "section", "style", "summary", "svg", "table", "template", "ul"})
# controls whose value a shopper picks or types in: the text of an element that holds one is that control's caption or the choice it shows
_CHOICE = frozenset({"datalist", "select", "textarea"})
_HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
# the page's navigation, its banner and its footer, by HTML semantics (a store's contact block, a sidebar menu, a site header's product
# menu): nothing inside them is a statement of the part. A <header> or <footer> inside one of the sectioning elements is that section's
# (an article's byline, a section's intro), not the page's, as HTML-AAM maps them
_CHROME_ROLES = frozenset({"banner", "contentinfo", "navigation"})
_SECTIONING = frozenset({"article", "aside", "main", "nav", "section"})
_PAIR = re.compile(r"^([A-Za-z][A-Za-z .()/%-]{1,40}?)\s*[:：]\s*(.{1,80})$")
_BARE_KEY = re.compile(r"^[A-Za-z][A-Za-z .()/%-]{1,40}?\s*[:：]$")  # a key with nothing after its colon ('Weight:')
# the measures a heading over a list of a product's parts gives each part ('Weight' over 'Flight Controller Module: 110g' and
# 'Baseboard: 56g'): its weight and its size. Under any other heading the items name things of their own, another chip
# ('Processor' over 'OSD: AT7456E') or a port's rating ('Voltage Ratings' over 'Max input voltage: 6V'), never the heading's field
_PER_PART = frozenset({"mass_g", "dims"})
# a propeller size written out in a caption or heading: 'DxP' or 'DxPxB' ('5.1x4.6x3', 'G28*9.2', 'G100*30'), diameter and pitch of any length;
# never a dimension in mm or cm, and never part of a box size: a third figure that is no one-digit blade count ('220x180x40', '84x44x12')
# makes the whole a box, and no form starts inside another
_SIZE_FORM = re.compile(r"(?<![\d.x×*])(?<![x×*]\s)(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)(?![\d.])(?:\s*[x×*]\s*(\d)(?![\d.]))?"
                        r"(?!\s*[x×*]\s*\d)(?!\s*(?:mm|cm)\b)", re.I)
_BLADE_NAMES = r"\d|bi|two|tri|three|quad|four"
_BLADE_WORDS = {"bi": 2, "two": 2, "tri": 3, "three": 3, "quad": 4, "four": 4}
_BLADES = re.compile(rf"\b({_BLADE_NAMES})\s*-?\s*blades?\b", re.I)  # '3-blade', 'tri-blade', '3 blades'
# a compact size code right next to the word for a propeller: 'HQ8045 3-blade propeller', 'Gemfan 5146 3 blade', 'Propeller: HQ5045'
_CODE_BY_PROP = re.compile(rf"(?<![\w.])[A-Za-z]{{0,4}}(\d{{4,5}})(?![\d.])[A-Za-z]{{0,3}},?\s*(?:(?:{_BLADE_NAMES})\s*-?\s*blades?\b|prop(?:eller)?s?\b)"
                           rf"|\bprop(?:eller)?s?\s*[:：]?\s*[A-Za-z]{{0,4}}(\d{{4,5}})(?![\d.])", re.I)
_PROP_WORD = re.compile(r"\bprop(?:eller)?s?\b|\bblades?\b", re.I)
_INVISIBLE = re.compile(r"[\u200b\ufeff\u2060]")  # zero-width space, byte-order mark, word joiner: characters that print nothing
# a heading that names a motor ('2207 1750KV motor', 'MN3110 KV700'): its model and stator codes read like propeller sizes; a word that only
# ends in 'motor' after a hyphen is a name ('T-MOTOR G28*9.2 CF'), never the word for a motor
_NAMES_MOTOR = re.compile(r"(?<![\w-])motors?\b|\bstators?\b|\d\s*kv\b|\bkv\s*\d", re.I)
# figures joined by '/' ('2/1.5/2mm', '1855KV / 2755KV'): a run of figures, each with the letters of its unit, if any
_FIGURE = r"\d+(?:[.,]\d+)?"
_SLASH_RUN = re.compile(rf"(?<![\w.,]){_FIGURE}\s*[^\W\d_]*(?:\s*/\s*{_FIGURE}\s*[^\W\d_]*)+")
_SLASH_TERM = re.compile(rf"\s*({_FIGURE})\s*([^\W\d_]*)\s*$")
# a KV figure as makers write it: 'KV120', 'KV 120', '120KV', 'MN805S KV120', 'U12 II-KV60', '501-XKV240' (a model code may run into
# it), never inside a lower-case word; the figure takes any number of digits
_KV_FORMS = r"(?<![a-z])[Kk][Vv]\s?(\d+(?:\.\d+)?)(?![\d.])|(?<![\d.])(\d+(?:\.\d+)?)\s?[Kk][Vv](?![A-Za-z\d])"
_KV_FIGURE = re.compile(_KV_FORMS)
_ITEM_KV = re.compile(rf"(?:{_KV_FORMS})\s*$")  # an item named by its KV: the value ends with the figure ('Test Item: KV100')
# a voltage the page prints: a figure written with V ('48V', '12S (48V)', '22.2 V'), never a per-cell figure ('4.2V/pc')
_VOLTS = re.compile(r"(?<![\d.])(\d+(?:[.,]\d+)?)\s*V\b(?!\s*/\s*(?:pc|cell))", re.I)
_CELL_COUNT = re.compile(r"(?<![\d.])\d+\s*S\b", re.I)  # '12S', '6S': a pack's cell count, never a voltage


def _soup(html: str):
    try:
        from bs4 import BeautifulSoup
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("pip install beautifulsoup4 lxml") from e
    return BeautifulSoup(html, "lxml")


def _cell_text(el) -> str:
    """The text of a table cell, a <dt> or <dd>, a caption, a heading or a <summary>, whitespace normalised, without the text of a form
    control or its caption (`_CONTROL_TEXT`: a <label>, the <option>s of a <select>, a button's caption). Comments, scripts and styles
    are no text, as in `get_text`."""
    from bs4.element import CData, NavigableString, Tag

    parts: list[str] = []
    stack = list(reversed(el.contents))
    while stack:
        node = stack.pop()
        if isinstance(node, Tag):
            if node.name not in _CONTROL_TEXT:
                stack.extend(reversed(node.contents))
        elif type(node) in (NavigableString, CData) and _visible(node).strip():
            parts.append(_visible(node).strip())
    return re.sub(r"\s+", " ", " ".join(parts))


def _is_choice(node) -> bool:
    """True for a control whose value a shopper picks or types in: a <select>, a <textarea>, a <datalist> or an <input> that is neither
    hidden nor a button (a radio button, a check box, a text field)."""
    if node.name in _CHOICE:
        return True
    return node.name == "input" and str(node.get("type") or "text").strip().lower() not in ("hidden", "submit", "button", "reset", "image")


def _holds_choice(el) -> bool:
    """True when the element holds a control a shopper picks or types in (`_is_choice`) anywhere inside it."""
    return el.find(_is_choice) is not None


def _span(cell, attr: str) -> int:
    """A cell's rowspan or colspan: a whole number above one, else one (absent, zero or unreadable)."""
    try:
        n = int(str(cell.get(attr) or "1").strip())
    except ValueError:
        return 1
    return n if n > 1 else 1


class _Row(NamedTuple):
    """One table row as a browser lays it out: `cells` by column, a row-spanned cell from a row above repeated in the column it
    fills; `own` the cells the row itself writes; `covered` when a cell from a row above reaches into it; `nested` when one of its
    own cells holds a table of its own."""

    cells: list[str]
    own: list[str]
    covered: bool
    nested: bool = False
    tr: object = None  # the row's <tr>, for its place on the page (`_Blocks`)


def _grid(table) -> list[_Row]:
    """The table's own rows (not those of a table nested in a cell) laid out as a browser lays them out: a cell with rowspan N fills
    its column in the N-1 rows below, one with colspan N fills N columns, and a row's own cells take the columns no cell from above
    covers, left to right. A cell is read without the text of a form control or its caption (`_cell_text`), and a row whose own cell
    holds a control a shopper picks or types in (`_is_choice`) is a picker, never a statement of the part (a store's variations table,
    '<label>KV</label> | <select>' showing 1700KV): it is left out, its cells still taking their place in the layout."""
    rows: list[_Row] = []
    above: dict[int, tuple[str, int]] = {}  # column -> (text, rows below it still covers)
    for tr in table.find_all("tr"):
        if tr.find_parent("table") is not table:
            continue
        cells = tr.find_all(["td", "th"], recursive=False)
        own = [(c, _cell_text(c)) for c in cells]
        laid: dict[int, str] = {}
        below: dict[int, tuple[str, int]] = {}
        col = 0
        for cell, text in own:
            while col in above:
                laid[col] = above[col][0]
                col += 1
            down, across = _span(cell, "rowspan"), _span(cell, "colspan")
            for c in range(col, col + across):
                laid[c] = text
                if down > 1:
                    below[c] = (text, down - 1)
            col += across
        for c, (text, _) in above.items():
            laid.setdefault(c, text)
        if not any(_holds_choice(c) for c in cells):
            rows.append(_Row([laid.get(c, "") for c in range(max(laid) + 1 if laid else 0)], [t for _, t in own], bool(above),
                             any(c.find("table") is not None for c in cells), tr))
        above = {c: (t, n - 1) for c, (t, n) in above.items() if n > 1} | below
    return rows


def _row_pairs(row: _Row) -> list[tuple[str, str]]:
    """The key/value pairs one table row states: two cells are one pair, four cells two pairs side by side (each half that has a key
    and a value; a cell ending in '%' marks a data row). A row a row-spanned cell from above reaches into is part of a grid, never a
    key/value line: a matching guide's 'KV320 | ALPHA 60A 6S' under a row-spanned arm set names no KV of the part. Nor is a row whose
    cell holds a table: that cell is a grid of its own (a comparison of versions, 'Weight | 122g±2g 124g±2g 124g±2g' one figure per
    version in a nested table), read as its own table, never one value."""
    if row.covered or row.nested:
        return []
    cells = row.own
    if len(cells) == 2 and cells[0] and cells[1]:
        return [(cells[0], cells[1])]
    if len(cells) == 4 and not any(c.endswith("%") for c in cells):
        return [(k, v) for k, v in ((cells[0], cells[1]), (cells[2], cells[3])) if k and v]
    return []


def _soft_break(br, el) -> bool:
    """True when a <br> inside the element `el` only wraps a key: it sits inside an inline element (not `el` itself) whose whole text
    is one key ending in its colon, with text on both sides of the break ('<span>Supported <br class="visible-xs"> Battery
    Series:</span>', a break for narrow screens). A <br> that opens or closes such an element ('<strong><br/>Working Frequency:
    </strong>'), or one between lines, breaks the line."""
    from bs4.element import NavigableString, PreformattedString

    parent = br.parent
    if parent is None or parent is el or parent.name in _BLOCK:
        return False
    before: list[str] = []
    after: list[str] = []
    seen = False
    for d in parent.descendants:
        if d is br:
            seen = True
        elif isinstance(d, NavigableString) and not isinstance(d, PreformattedString):
            (after if seen else before).append(str(d))
    b, a = "".join(before).strip(), "".join(after).strip()
    whole = f"{b} {a}"
    return bool(b) and bool(a) and whole.endswith((":", "：")) and whole.count(":") + whole.count("：") == 1


def _visible(text: str) -> str:
    """The text without zero-width characters (U+200B, U+FEFF, U+2060), which print nothing: a value made only of them is empty."""
    return _INVISIBLE.sub("", text)


def _own_lines(el) -> list[str]:
    """The element's own text as lines: split at <br>, inline children (b, strong, span, a, small) included, nested block
    elements left out because they are read on their own (or hold no specification text, as a form control and its caption,
    `_CONTROL_TEXT`). An element that holds a control a shopper picks or types in (`_is_choice`) has no lines: its text is the control's
    caption or the choice it shows (a store's variant picker, 'KV: 730KV' beside a <select> of 730KV and 830KV, or 'Options' over
    radio buttons). Comments are no text. Whitespace is normalised and empty lines dropped."""
    from bs4.element import NavigableString, PreformattedString

    lines: list[str] = []
    buf: list[str] = []

    def flush() -> None:
        t = re.sub(r"\s+", " ", _visible("".join(buf))).strip()
        if t:
            lines.append(t)
        buf.clear()

    stack = list(reversed(el.contents))
    while stack:
        node = stack.pop()
        if isinstance(node, NavigableString):
            if not isinstance(node, PreformattedString):  # comments, CDATA, declarations
                buf.append(str(node))
        elif _is_choice(node):
            return []
        elif node.name == "br" and _soft_break(node, el):
            buf.append(" ")
        elif node.name == "br" or node.name in _BLOCK:
            flush()
        else:
            stack.extend(reversed(node.contents))
    flush()
    return lines


def _split_at_br(el) -> bool:
    """True when a <br> in the element's own text (the inline content `_own_lines` reads) stands between two lines of text."""
    from bs4.element import NavigableString, PreformattedString

    text_before, broken = False, False
    stack = list(reversed(el.contents))
    while stack:
        node = stack.pop()
        if isinstance(node, NavigableString):
            if not isinstance(node, PreformattedString) and _visible(node).strip():
                if broken:
                    return True
                text_before = True
        elif node.name == "br":
            broken = broken or (text_before and not _soft_break(node, el))
        elif node.name not in _BLOCK and not _is_choice(node):
            stack.extend(reversed(node.contents))
    return False


def _role(el) -> str:
    return str(el.get("role") or "").strip().lower()


def _main_content(el) -> bool:
    """True for the page's main content landmark: a <main> or an element whose ARIA role is main."""
    return el.name == "main" or _role(el) == "main"


def _chrome_roots(soup) -> set[int]:
    """The ids of the page's navigation, banner and footer and of the shopper's forms: every <nav>, every <header> or <footer> that no
    <article>, <aside>, <main>, <nav> or <section> holds (the page's, not a section's, as HTML-AAM maps them), every element whose ARIA
    role is navigation, banner or contentinfo (`_CHROME_ROLES`), and every <form> that holds a control a shopper picks or types in
    (`_is_choice`: a purchase, search or question form, whose text is its prices, loyalty points, quantities and captions, 'Available
    points: 100 Points' on T-Motor's store). Never a landmark that holds the page's main content (`_main_content`), nor a banner that
    holds the page's footer: that is a theme's unclosed <header role="banner"> holding the whole page, the product's description with
    it."""
    def landmark(t) -> bool:
        if t.name == "nav" or _role(t) in _CHROME_ROLES:
            return True
        return t.name in ("header", "footer") and not any(p.name in _SECTIONING for p in t.parents)

    marks = soup.find_all(landmark)
    footers = [t for t in marks if t.name == "footer" or _role(t) == "contentinfo"]
    out: set[int] = {id(f) for f in soup.find_all("form") if f.find(_is_choice) is not None}
    for t in marks:
        if t.find(_main_content) is not None:
            continue
        if (t.name == "header" or _role(t) == "banner") and any(f is not t and any(p is t for p in f.parents) for f in footers):
            continue
        out.add(id(t))
    return out


def _in_chrome(el, roots: set[int]) -> bool:
    """True when the element is, or sits inside, the page's navigation, its banner, its footer or a form a shopper fills in
    (`_chrome_roots`)."""
    return any(id(a) in roots for a in (el, *el.parents))


def _ancestors_of(nodes) -> set[int]:
    """The ids of every ancestor of the given nodes."""
    out: set[int] = set()
    for node in nodes:
        for a in node.parents:
            if id(a) in out:
                break  # its ancestors are in already
            out.add(id(a))
    return out


class _Lines:
    """The 'Key: value' lines of a page's <li>, <p> and <div> elements as `_loose_pairs` reads them (`lines`), from one pass over the
    parsed page: each element's own lines (`_own_lines`), the elements that state a pair of their own, the elements that hold one of
    those or a control a shopper picks or types in, the elements beside such a control, and the page's navigation, banner, footer and
    shopper's forms (`roots`, `_chrome_roots` when not given)."""

    def __init__(self, soup, roots: set[int] | None = None) -> None:
        self.roots = _chrome_roots(soup) if roots is None else roots
        self.elements = soup.find_all(["li", "p", "div"])
        self.own = {id(el): _own_lines(el) for el in self.elements}
        stating = [el for el in self.elements if any(_PAIR.match(x) for x in self.own[id(el)])]
        self.stating = {id(el) for el in stating}
        self.holds_stating = _ancestors_of(stating)
        choices = soup.find_all(_is_choice)
        self.holds_choice = _ancestors_of(choices)
        # parent id -> ids of its children that are a control or hold one as their own child (a control's wrapper, '<div class=select><select>')
        self.beside: dict[int, set[int]] = {}
        for c in choices:
            for child, parent in ((c, c.parent), (c.parent, c.parent.parent if c.parent is not None else None)):
                if child is not None and parent is not None and parent.name not in ("body", "html", "[document]"):
                    self.beside.setdefault(id(parent), set()).add(id(child))

    def companion(self, el) -> bool:
        """True when the element's text belongs to a control a shopper picks or types in (`_is_choice`): it holds one anywhere inside
        it, or a sibling is one or holds one as its own child, so the element is that control's caption, the choice it shows or its help
        text (iFlight's question form, '<label>Your Question</label><textarea/><div class="help-block">Note: HTML is not
        translated!</div>'; a theme's '<div class=label>KV: <span>1700KV</span></div><div class=select><select>'; a caption over a list
        of radio buttons). A control further away, or one beside the page's top-level blocks, is no companion's."""
        if id(el) in self.holds_choice:
            return True
        return el.parent is not None and bool(self.beside.get(id(el.parent), set()) - {id(el)})

    def in_run(self, el) -> bool:
        """True when a sibling <li>, <p> or <div> states a 'Key: value' line of its own, or a block inside the element does: the element
        is one line of a specification written one line per block."""
        if id(el) in self.holds_stating:
            return True
        return el.parent is not None and any(id(s) in self.stating for s in el.parent.find_all(["li", "p", "div"], recursive=False) if s is not el)

    def heading(self, el) -> str | None:
        """The heading a list item puts over a nested list, when it is one line, a closing colon dropped: the item's own text ('Weight'
        in '<li>Weight <ul>...', 'Dimensions' in '<li>Dimensions:<ul>...'), or, when it has none, its leading <p>, <strong> or <b>
        ('<li><p>Weight</p><ul>...'). None for an item without a nested list or without such a heading. A nested pair is read again
        under the heading only when the heading names the
        weight or the size its key leaves out (`_PER_PART`): the key alone names no field and the heading and the key together name the
        part's mass or dimensions ('Weight Flight Controller Module: 110g'); 'On-board sensors' over 'Accel/Gyro: ICM-42688-P', a product
        code over its note, 'Processor' over 'OSD: AT7456E' and 'Voltage Ratings' over 'Max input voltage: 6V' add no field."""
        if el.name != "li" or el.find(["ul", "ol"]) is None:
            return None
        own = self.own[id(el)]
        if not own:
            first = el.find(True, recursive=False)
            own = [_cell_text(first)] if first is not None and first.name in ("p", "strong", "b") else []
        text = own[0].rstrip(":： ") if len(own) == 1 else ""
        return text if text and ":" not in text and "：" not in text and len(text) <= 40 else None

    def lines(self, el) -> list[str]:
        """The element's lines as `_loose_pairs` reads them (see there)."""
        if self.companion(el) or _in_chrome(el, self.roots):
            return []
        own = self.own[id(el)]
        if el.name == "div":  # lines of a block that states several, or one line of a run ('Answer: ...' over the lines of a reply is neither)
            return own if (_split_at_br(el) and sum(1 for x in own if _PAIR.match(x)) > 1) or self.in_run(el) else []
        heading = self.heading(el)
        if heading is not None:  # a nested pair read again under the heading that names its quantity ('Weight' over 'Flight Controller Module: 110g')
            nested = [x for x in el.find_all(["li", "p", "div"]) if (lst := x.find_parent(["ul", "ol"])) is not None and any(p is el for p in lst.parents)]
            derived = [f"{heading} {m.group(1)}: {m.group(2)}" for x in nested for line in self.lines(x)
                       if (m := _PAIR.match(line)) and canonical_key(m.group(1)) is None and (f := canonical_key(f"{heading} {m.group(1)}")) in _PER_PART
                       and (f != "mass_g" or _MASS_FIGURE.search(m.group(2)))]  # 'Weight and Dimensions' over 'Width: 20mm' states no weight
            if derived:
                return own + derived
        if el.name == "li" and not own:
            children = el.find_all(True, recursive=False)
            if children and all(c.name in _HEADINGS for c in children):
                own = [t for t in (_cell_text(c) for c in children) if t]  # the item is its heading ('<li><h6>Weight: 443g</h6></li>')
        if own and _BARE_KEY.match(own[0]) and not any(_PAIR.match(x) for x in own) and id(el) not in self.holds_stating:
            return [_cell_text(el)]  # one statement over several lines: the key, then its value
        return own


def _loose_pairs(soup, roots: set[int] | None = None, anchors: list | None = None, reading: _Lines | None = None) -> list[tuple[str, str]]:
    """The pairs outside tables: definition lists, then 'Key: value' lines in <li>, <p> and <div> elements, one line per <br>, each
    element's own text only (`_own_lines`: never a form control's caption or the choice a picker shows); a line without a colon or
    without a value is no pair. A <dt>/<dd> definition is a pair when both hold text (`_cell_text`, never a control's caption or
    choice) and neither holds a control a shopper picks or types in: a store's picker laid out as a definition list ('<dt><label>Size
    </label></dt><dd><select>') is no pair, nor is a term over an empty description or a description under an empty term (a site
    header's sign-in link, its currency switch). Nothing inside the page's navigation, its banner, its footer or a form a shopper
    fills in is a pair (`_in_chrome`: a store's contact block, a sidebar menu, a site header's product menu, a purchase form's loyalty
    points). An element gives no lines when its text
    belongs to a control a shopper picks or types in (`_Lines.companion`: it holds one, or a sibling is one or wraps one, so its text
    is the control's caption, the choice it shows or its help text). A <div> whose own text is not split at <br> is a block of the
    page's layout (a breadcrumb, a stock or rating line, a customer's question, a coupon notice) and is read only as one line of a run
    (`_Lines.in_run`: a sibling, or a block inside it, states a 'Key: value' line too, a specification written one line per <div>);
    a <div> whose own text is split at <br> is read line by line (UEESHOP's description). A list item whose only content is a heading
    reads the heading ('<li><h6>Weight: 443g</h6></li>'). A list item or paragraph whose lines state no pair but open with a key and
    its colon reads as one statement, the key and the text after it ('<strong>Weight</strong>:<br/> 43.2 g/blade', 'Charging:' over
    a nested list of one line), unless a block inside it states pairs of its own (a nested list is then read item by item). A value
    that ends with a colon is a label, no value ('Model: Input Voltage Range:', a column of captions). `roots`: the page's chrome
    (`_chrome_roots`), when the caller has it; `anchors`, when given, receives for each pair the element it was read from and the
    line of that element's own text it sits on (0 when it is no one line of it), for its place on the page (`_Blocks`)."""
    out: list[tuple[str, str]] = []
    reading = reading if reading is not None else _Lines(soup, roots)
    for dl in soup.find_all("dl"):
        if _in_chrome(dl, reading.roots):
            continue
        for dt, dd in zip(dl.find_all("dt"), dl.find_all("dd")):
            if not (_holds_choice(dt) or _holds_choice(dd)) and (k := _cell_text(dt)) and (v := _cell_text(dd)):
                out.append((k, v))
                if anchors is not None:
                    anchors.append((dt, 0))
    for el in reading.elements:
        own = reading.own[id(el)]
        for line in reading.lines(el):
            if (m := _PAIR.match(line)) and not m.group(2).rstrip().endswith((":", "：")):
                out.append((m.group(1), m.group(2)))
                if anchors is not None:
                    anchors.append((el, own.index(line) if line in own else 0))
    return out


# a block title that names the part its statements describe, as the saved pages print it: iFlight's 'FC Specifications', 'Flight
# Controller Specifications', 'SMD Receiver Specifications' and 'ESC Specifications', Happymodel's 'Flight controller：' and 'ESC' lines
_PART_NAMES = {
    "flight_controller": r"fc|flight[\s-]*control(?:ler)?(?:\s+board)?",
    "esc": r"(?:\d[\s-]*in[\s-]*1\s+)?esc",
    "receiver": r"(?:smd\s+|elrs\s+|built[\s-]*in\s+|on[\s-]*board\s+)?(?:receiver|rx)",
    "vtx": r"vtx|video\s+transmitter",
    "motor": r"motor",
    "propeller": r"prop(?:eller)?s?",
    "camera": r"camera",
}
_PART_ALT = "|".join(f"(?P<{part}>{names})" for part, names in _PART_NAMES.items())
_SPEC_WORD = r"(?:specifications?|specs?|parameters?)"
_PART_TITLE = re.compile(rf"^\s*(?:{_PART_ALT})(?:\s+{_SPEC_WORD})?\s*[:：]?\s*$", re.I)
# a title naming a part by its model ('AIR2216II-Specifications', 'AIR 20A-Specifications', 'T1045-Specifications' on T-Motor's combo
# tables, 'SpeedyBee 35A BLHeli_S Mini 4-in-1 ESC Specs'): its part is the one its words name, else the one its statements show
_NAMED_TITLE = re.compile(rf"^\s*(?P<name>[^:：]{{1,48}}?)\s*(?:[-–]\s*|\s+){_SPEC_WORD}\s*[:：]?\s*$", re.I)
_PART_WORD = re.compile(rf"(?<![\w-])(?:{_PART_ALT})(?![\w-])", re.I)
_TITLE_TAGS = ("h1", "h2", "h3", "h4", "h5", "h6", "p", "div", "strong", "b", "caption")
_PART_SAYS = {"flight_controller": "flight controller", "esc": "ESC", "receiver": "receiver", "vtx": "VTX", "motor": "motor", "propeller": "propeller",
              "camera": "camera"}
_PART_A = {"esc": "an ESC"}  # the article before a part's name, where it is not 'a'



class Block(NamedTuple):
    """A titled block of a page (`_Blocks`): `part` the part its title names (`_PART_TITLE`, or the words of a title naming a part by
    its model, `_NAMED_TITLE`), None when the title names no part or the block is a table's rows above its first title row; `title` as
    printed (None for those rows); `id` the block's place among the page's blocks."""

    id: int
    part: str | None
    title: str | None


def _title_part(text: str) -> tuple[str | None] | None:
    """(the part a block title names, or None) when `text` is a block title, else None."""
    m = _PART_TITLE.match(text)
    if m:
        return (m.lastgroup,)
    m = _NAMED_TITLE.match(text)
    if m:
        parts = {w.lastgroup for w in _PART_WORD.finditer(m.group("name"))}
        return (parts.pop() if len(parts) == 1 else None,)
    return None


class _Blocks:
    """The titled blocks of a parsed page and the block each statement sits in. A title is an element whose whole text is a block title
    (`_title_part`), a line of an element's own text that names a part (`_PART_TITLE`), or a table row of one cell that is a block title
    or spans the table's columns ('U15L KV43', 'Thunder 300A 24S', 'NS47*18 Inch Propeller' over a combo's three parts);
    nothing inside the page's chrome, a link, a form control or a list is a title (a shop's sidebar of categories, '<li class=category>
    Props</li>', names no block of the page). A page title starts a block that runs to the next page title;
    a table's title rows split that table into blocks, the rows above its first title row a block of their own, a table without title
    rows beside or around a table of titled blocks a block of its own, and any other table sits in the page block it falls in."""

    def __init__(self, soup, roots: set[int], reading: _Lines) -> None:
        self.order = {id(n): i for i, n in enumerate(soup.find_all(True))}
        titles: list[tuple[tuple[int, int], Block]] = []
        n = 0
        for el in soup.find_all(_TITLE_TAGS):
            if el.find_parent(["table", "a", "ul", "ol", *_CONTROL_TEXT]) is not None or _in_chrome(el, roots):
                continue
            text = _cell_text(el)
            if 0 < len(text) <= 60 and (found := _title_part(text)) is not None:
                titles.append(((self.order[id(el)], -1), Block(n, found[0], text)))
                n += 1
        for el in reading.elements:
            own = reading.own[id(el)]
            if len(own) > 1 and el.name != "li" and el.find_parent(["table", "ul", "ol"]) is None and not _in_chrome(el, roots):
                for i, line in enumerate(own):
                    if (m := _PART_TITLE.match(line)) is not None:
                        titles.append(((self.order[id(el)], i), Block(n, m.lastgroup, line)))
                        n += 1
        self.titles = sorted(titles, key=lambda x: x[0])
        self.tables: dict[int, list[tuple[int, Block]]] = {}
        for table in soup.find_all("table"):
            if _in_chrome(table, roots):
                continue
            rows = [tr for tr in table.find_all("tr") if tr.find_parent("table") is table]
            heads: list[tuple[int, Block]] = []
            wide = any(len(tr.find_all(["td", "th"], recursive=False)) >= 2 for tr in rows)
            for tr in rows:
                cells = tr.find_all(["td", "th"], recursive=False)
                text = _cell_text(cells[0]) if len(cells) == 1 else ""
                if not 0 < len(text) <= 60 or _PAIR.match(text):
                    continue
                found = _title_part(text)
                if found is None and wide and _span(cells[0], "colspan") >= 2:  # a row of one cell across the table heads a block: 'U15L KV43', 'Thunder 300A 24S'
                    parts = {w.lastgroup for w in _PART_WORD.finditer(text)}
                    found = (parts.pop() if len(parts) == 1 else None,)
                if found is not None:
                    heads.append((self.order[id(tr)], Block(n, found[0], text)))
                    n += 1
            if heads:
                if self.order[id(rows[0])] < heads[0][0]:  # the rows above the first title row: a block of their own
                    heads.insert(0, (self.order[id(rows[0])], Block(n, None, None)))
                    n += 1
                self.tables[id(table)] = heads
        # a table of no title rows beside or around tables of titled blocks is a block of its own (T-Motor's Quick-Release page writes
        # its motor's rows as a table that holds the ESC's and the propeller's titled tables)
        for table in [x for x in soup.find_all("table") if id(x) in self.tables]:
            near = [a for a in table.parents if a.name == "table"][:1] + [s for s in table.find_next_siblings("table") + table.find_previous_siblings("table")]
            for other in near:
                rows = [tr for tr in other.find_all("tr") if tr.find_parent("table") is other]
                if id(other) not in self.tables and rows and not _in_chrome(other, roots):
                    self.tables[id(other)] = [(self.order[id(rows[0])], Block(n, None, None))]
                    n += 1

    def of(self, table, el, line: int) -> Block | None:
        """The block a statement read from `el` (a table row of `table`, or an element and the line of its own text) sits in."""
        found: Block | None = None
        if table is not None and id(table) in self.tables:
            for at, b in self.tables[id(table)]:
                if at <= self.order[id(el)]:
                    found = b
            return found
        pos = (self.order[id(table)], 0) if table is not None else (self.order[id(el)], line)
        for at2, b in self.titles:
            if at2 < pos:
                found = b
        return found


def _statements(soup, blocks: list | None = None) -> list[tuple[str, str]]:
    """Every key/value statement of the parsed page in reading order, a key stated twice kept twice: the table rows (`_row_pairs`),
    then the definitions and lines (`_loose_pairs`); nothing inside the page's chrome (`_in_chrome`). `blocks`, when given, receives
    the block each statement sits in (`_Blocks.of`), or None for each when fewer than two titled blocks hold a statement (a page of one
    part reads as before)."""
    roots = _chrome_roots(soup)
    out: list[tuple[str, str]] = []
    where: list[tuple] = []
    for table in soup.find_all("table"):
        if not _in_chrome(table, roots):
            for row in _grid(table):
                for kv in _row_pairs(row):
                    out.append(kv)
                    where.append((table, row.tr, 0))
    reading = _Lines(soup, roots)
    anchors: list[tuple] = []
    out += _loose_pairs(soup, roots, anchors, reading)
    if blocks is not None:
        found = _Blocks(soup, roots, reading)
        where += [(None, el, i) for el, i in anchors]
        sits = [found.of(*w) for w in where]
        titled = {b.id for b in sits if b is not None and b.title is not None}
        blocks.extend(sits if len(titled) >= 2 else [None] * len(out))
    return out


def statement_blocks(statements: list[tuple[str, str]], blocks: list) -> dict[tuple[str, str], list] | None:
    """The blocks each statement sits in, by statement (one statement may stand in several); None when no statement sits in one."""
    if not any(b is not None for b in blocks):
        return None
    out: dict[tuple[str, str], list] = {}
    for s, b in zip(statements, blocks, strict=True):
        out.setdefault(s, []).append(b)
    return out


def first_statements(statements: list[tuple[str, str]]) -> dict[str, str]:
    """The first statement of each key, in order."""
    out: dict[str, str] = {}
    for k, v in statements:
        out.setdefault(k, v)
    return out


def repeated(statements: list[tuple[str, str]]) -> dict[str, list[str]]:
    """The keys stated more than once with different values, each with its values in order, every one once ('Weight': ['10.5g',
    '23.5g'] on a stack page whose flight controller's and ESC's tables each state a weight)."""
    values: dict[str, list[str]] = {}
    for k, v in statements:
        if v not in values.setdefault(k, []):
            values[k].append(v)
    return {k: vs for k, vs in values.items() if len(vs) > 1}


def spec_statements(html: str, blocks: list | None = None) -> list[tuple[str, str]]:
    """Every key/value statement of the page in reading order (`spec_pairs` describes what is read), a key the page states twice kept
    twice: `typed_fields` takes its repeats (`repeated`), so no reading is a silent pick of one statement of several. `blocks`, when
    given, receives the titled block each statement sits in (`_statements`)."""
    return _statements(_soup(html), blocks)


def spec_pairs(html: str) -> dict[str, str]:
    """Collect key/value pairs from table rows (two cells a pair, four cells two pairs side by side; a row under a row-spanned cell is
    a grid's, never a pair: `_row_pairs`; a row that holds a control a shopper picks is a picker, never a pair: `_grid`), definition
    lists (a term and a description, `_loose_pairs`) and 'Key: value' lines in <li>, <p> and <div> elements, one line per <br>, each
    element's own text only (`_own_lines`), never a form control's caption, the choice a store's variant picker shows or a control's
    help text, and a <div> not split at <br> only as one line of a run (`_loose_pairs`); a row whose cell holds a table is no pair
    (`_row_pairs`). Nothing inside the page's navigation, its banner, its footer or a form a shopper fills in is a pair (`_in_chrome`).
    A line without a colon or without a value, or whose value ends with a colon, is no pair. The first statement of a key is its
    pair; every statement, repeats included, is `spec_statements`."""
    return first_statements(spec_statements(html))


def _model_fields(model: type[ComponentBase]) -> set[str]:
    """The model's fields and those of every part it nests (a stack's `fc` and `esc`, a powertrain's `motor`, `esc` and `prop`)."""
    out = set(model.model_fields)
    for f in model.model_fields.values():
        for t in (f.annotation, *get_args(f.annotation)):
            if isinstance(t, type) and issubclass(t, ComponentBase):
                out |= _model_fields(t)
    return out


@cache
def part_fields(category: str) -> frozenset[str] | None:
    """The spec fields a part of this category carries: its schema model's fields and those of the parts it nests, less a field the
    model states per unit instead (`<field>_each`: a propeller's mass is `mass_g_each`, which the normaliser types for a propeller
    page's weight, `normalise.CATEGORY_FIELDS`). None for a category the schema does not know."""
    try:
        model = CATEGORY_MODEL[Category(category)]
    except (KeyError, ValueError):
        return None
    own = set(model.model_fields)
    return frozenset(_model_fields(model) - {f for f in own if f"{f}_each" in own})


# a unit other than one piece, named in a statement of a figure the part states per unit ('Weight(Single Blade): 27.5g', '10.1 g/blade',
# '20g/pair', 'Weight (4pcs): 16g'): the figure is a blade's, a pair's or a pack's, never one propeller's
_OTHER_UNIT = re.compile(r"(?:/|\bper\s+|\bsingle\s*|\beach\s+|\(\s*)(?:blades?|pairs?|sets?|packs?|packages?|bags?|box(?:es)?|kits?)\b"
                         r"|\b(?:[2-9]|\d{2,})\s*(?:pcs|pieces|props?|propellers?)\b|\btotal\b", re.I)


def alternatives(value: str) -> set[float]:
    """The figures a value lists as alternatives: two or more figures joined by '/', each bare or in the unit of the last
    ('2/1.5/2mm', '1855KV / 2755KV', '3.8g/4.2g', '1/4 inch'). Figures in different units state one thing two ways or two
    things ('31.6g/1.11oz', '35A/10s', '6S / 11.1-22.2V') and list no alternatives. Empty when the value lists none."""
    out: set[float] = set()
    for run in _SLASH_RUN.finditer(value):
        terms = [_SLASH_TERM.match(t) for t in run.group(0).split("/")]
        figs = [(float(m.group(1).replace(",", ".")), m.group(2).lower()) for m in terms if m]
        if len(figs) == len(terms) and all(u in ("", figs[-1][1]) for _, u in figs[:-1]):
            out |= {f for f, _ in figs}
    return out


def _holds(typed: dict, alt: float) -> bool:
    """True when a numeric reading holds one alternative its value lists: one of its figures is that alternative, or the alternative lies
    inside a range the reading types, a `<name>_min` and `<name>_max` pair ('Lipo Cells: 3S/4S/6S' read as cells 3 to 6 holds 4)."""
    if alt in typed.values():
        return True
    ranges = ((lo, typed.get(k.replace("_min", "_max", 1))) for k, lo in typed.items() if "_min" in k)
    return any(hi is not None and lo <= alt <= hi for lo, hi in ranges)


def _held(key: str, value: str, typed: dict, allowed: frozenset[str] | None, category: str) -> str | None:
    """Why one pair is not typed, or None when the normaliser's reading of it stands (`typed_fields`). A key that names its parts with
    '/' ('Discharge Rate (Continuous/Burst): 120C / 240C') gives each figure a name: they are no alternatives. A KV reading of a value
    that names several KV figures, however they are joined ('KV Options: 1700KV, 1900KV, 2400KV', 'KV option: KV5000 or KV6500'), lists
    the windings a family offers: each figure is an alternative. A figure the normaliser reads per unit (a propeller's weight as its
    `mass_g_each`) is one piece's unless the line names another unit (`_OTHER_UNIT`: a pair, a set, a pack, several pieces)."""
    if not typed:
        return None
    numeric = all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in typed.values())
    alts = alternatives(value)
    kvs = set(kv_figures(value)) | {float(m.group(1)) for m in _BARE_FIGURES.finditer(value)}  # 'KV: 16000 or 19000' names two windings
    if "kv" in typed and len(kvs) > 1:
        alts |= kvs
    if "/" not in key and numeric and not all(_holds(typed, a) for a in alts):
        return f"kept raw: '{key}: {value}' lists alternatives, not one figure"
    each = {f: x for f, x in typed.items() if f.endswith("_each")}
    other = _OTHER_UNIT.search(f"{key} {value}") if each else None
    if other is not None:
        return (f"kept raw: '{key}: {value}' names a unit other than one {category} ('{other.group(0).strip('/( ')}'): a {category} states it "
                f"per unit ({', '.join(sorted(each))})")
    if allowed is None or any(f in allowed for f in typed) or each:
        return None
    return f"kept raw: '{key}' reads as {', '.join(sorted(typed))}, which a {category} does not carry"


_ACROSS_KEYS = frozenset({"prop_min_in", "prop_max_in"})  # fields the normaliser builds from every key that states them (the widest range)
_MASS_FIELDS = frozenset({"mass_g", "mass_g_each"})
# what a weight statement weighs (DECISIONS.md section 6: a part's mass is its weight as delivered, with its own cables, leads and
# connectors where the page states that weight), in the words the normaliser reads: without them ('Weight Excluding Cables: 97g', '72 g
# without silicone wire', '632g (not Including wire and connector)'), with them ('Weight Including Cables', 'Weight (Incl. Cable)',
# '175 g with Wires/Bullets', 'Weight(included wire)'), with the packing ('41g(G.W)', 'Package Weight')
_WITHOUT_LEADS = re.compile(r"\b(?:excl(?:uding\b|\.|\b)|without\b|w/o|not\s+incl(?:uding\b|uded\b|\.|\b))\s*(?:the\s+)?(?:[\w-]+\s+){0,2}?"
                            r"(?:cabl|wire|lead|connector|plug|bullet)", re.I)
_WITH_LEADS = re.compile(r"\b(?:with|incl(?:uding|uded)?\.?|included)\s*(?:[\w/-]+\s+){0,3}?(?:silicone\s+)?(?:cabl|wire|lead|connector|plug|bullet)"
                         r"|\b(?:cables?|wires?|leads?|connectors?|plugs?)\s+included\b", re.I)
_PACKED = re.compile(r"\bG\.\s?W\b\.?|\bgross\s+weight\b|\bpackag(?:e|ing)\b|\bshipping\s+weight\b", re.I)
_MASS_FIGURE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(kg|grams?|g|oz|lbs?)\b", re.I)
_GRAMS = {"kg": 1000.0, "g": 1.0, "gram": 1.0, "grams": 1.0, "oz": 28.349523125, "lb": 453.59237, "lbs": 453.59237}


def several_masses(value: str) -> bool:
    """True when a value prints masses that disagree ('16.5g(0.58oz), 54g(1.9oz when all the connect wires included)', '13.81g, 19g
    incl. brackets'): the printed span of one figure in grams misses another's. '16g(0.56oz)' prints one mass (0.56 oz is 15.73 to
    16.02 g, inside 15.5 to 16.5 g)."""
    spans = []
    for m in _MASS_FIGURE.finditer(value):
        x, per = m.group(1), _GRAMS[m.group(2).lower()]
        half = 0.5 * 10.0 ** -(len(x) - x.index(".") - 1 if "." in x else 0)
        spans.append(((float(x) - half) * per, (float(x) + half) * per))
    return len(spans) > 1 and max(lo for lo, _ in spans) >= min(hi for _, hi in spans)


def mass_kind(key: str, value: str) -> str:
    """What a weight statement weighs: 'without' the part's own cables, leads or connectors, 'packed' with its packing, 'with' them, or
    'plain' when the line does not say (`_WITHOUT_LEADS`, `_PACKED`, `_WITH_LEADS`, read in that order). A value that prints masses that
    disagree (`several_masses`) is told by its key alone: which of its figures its words go with is the normaliser's to read."""
    text = key if several_masses(value) else f"{key} {value}"
    return "without" if _WITHOUT_LEADS.search(text) else "packed" if _PACKED.search(text) else "with" if _WITH_LEADS.search(text) else "plain"


def _quoted(statements: list[tuple[str, str]]) -> str:
    return " and ".join(f"'{k}: {v}'" for k, v in statements)


def _mass_decision(field: str, statements: list[tuple[str, str, object]], category: str) -> tuple[list[int], list[str], list[int]]:
    """Which statements of a part's mass stand (their indexes), the notes for the others and the statements set aside for what they
    weigh (without the cables, with the packing, a plain weight beside the weight with the cables), as DECISIONS.md section 6 reads a mass: a
    weight without the part's own cables or with its packing is no part's mass and stays raw, named; a weight with its own cables is
    the mass over one that does not say what it weighs (`mass_kind`); the statements that stand must agree, else none does, unless one
    of three or more is the sum of the others, the whole they are the parts of (`_whole_of`). When the
    readings disagree and one value prints masses that disagree, none stands: which of its figures was read is the normaliser's
    choice, never a pick of this gate. `statements` holds (key, value, reading)."""
    differ = len({repr(x) for *_, x in statements}) > 1
    if differ and any(several_masses(v) for _, v, _ in statements):
        return [], [f"kept raw: {_quoted([(k, v) for k, v, _ in statements])} read as {field} with different values, so none is typed"], []
    kinds = [mass_kind(k, v) for k, v, _ in statements]
    said = [f"kept raw: '{k}: {v}' weighs the {category} {'without its own cables' if kind == 'without' else 'with its packing'}: no part's mass"
            for (k, v, _), kind in zip(statements, kinds) if kind in ("without", "packed")]
    weighed = [i for i, kind in enumerate(kinds) if kind in ("without", "packed")]
    keep = [i for i, kind in enumerate(kinds) if kind in ("with", "plain")]
    if any(kinds[i] == "with" for i in keep):
        plain = [i for i in keep if kinds[i] == "plain"]
        keep = [i for i in keep if kinds[i] == "with"]
        if plain:
            said.append(f"kept raw: {_quoted([statements[i][:2] for i in plain])} beside {_quoted([statements[i][:2] for i in keep])}, its weight with its "
                        "own cables: a part's mass is its weight as delivered")
            weighed += plain
    if len({repr(statements[i][2]) for i in keep}) > 1:
        whole = _whole_of(keep, statements)
        if whole is not None:  # the weights listed beside it add up to it: they are its parts' ('Weight Core module: 43g', 'Weight Baseboard: 56g')
            parts = [statements[i][:2] for i in keep if i != whole]
            said.append(f"kept raw: {_quoted(parts)}, the parts of '{statements[whole][0]}: {statements[whole][1]}', whose weight they add up to")
            return [whole], said, weighed
        return [], said + [f"kept raw: {_quoted([statements[i][:2] for i in keep])} read as {field} with different values, so none is typed"], weighed
    return keep, said, weighed


def _whole_of(keep: list[int], statements: list[tuple[str, str, object]]) -> int | None:
    """The one statement of three or more weights that the others add up to (a flight controller module of 99 g beside its core module
    of 43 g and its baseboard of 56 g), within half a gram or one per cent; None when no single statement is their sum."""
    grams = {i: float(x) for i in keep if isinstance(x := statements[i][2], (int, float))}
    if len(keep) < 3 or len(grams) != len(keep):
        return None
    hits = [i for i, x in grams.items() if abs(x - sum(y for j, y in grams.items() if j != i)) <= max(0.5, 0.01 * x)]
    return hits[0] if len(hits) == 1 else None


_NO_READING = object()  # a field no statement of the record's own part states (`typed_fields`)
_CELL_RANGE = ("cells_min", "cells_max")


def _nests(f) -> list[type[ComponentBase]]:
    """The part models a model field holds (a stack's `fc`, a powertrain's `prop`)."""
    return [t for t in (f.annotation, *get_args(f.annotation)) if isinstance(t, type) and issubclass(t, ComponentBase)]


@cache
def nested_parts(category: str) -> dict[str, frozenset[str]]:
    """The parts a part of this category is made of, each by its category with the fields its model carries (a stack's flight
    controller and ESC, a powertrain's motor, ESC and propeller); empty for a part made of none or a category the schema does not know."""
    try:
        model = CATEGORY_MODEL[Category(category)]
    except (KeyError, ValueError):
        return {}
    out: dict[str, frozenset[str]] = {}
    for f in model.model_fields.values():
        for sub in _nests(f):
            out[Category(sub.model_fields["category"].default).value] = frozenset(_model_fields(sub))
    return out


@cache
def own_fields(category: str) -> frozenset[str]:
    """The fields of the category's model itself, not those of the parts it nests: a stack's mass and dimensions, a powertrain's mass,
    dimensions, tube diameter and cell range."""
    try:
        model = CATEGORY_MODEL[Category(category)]
    except (KeyError, ValueError):
        return frozenset()
    return frozenset(name for name, f in model.model_fields.items() if not _nests(f))


def _block_wants(b, part: str | None, f: str, category: str, parts: dict[str, frozenset[str]], own: frozenset[str]) -> bool:
    """Whether a statement in block `b` (None: in no titled block), whose part is `part`, is read for the record's field `f`. For a part
    made of no parts: a block of the record's own part, or of none known. For one made of parts (`parts`): a block of one of them for a
    field of that part's model, a block of none known for any field of its parts, and no block for the record's own field (a stack's
    mass and dimensions are no part's); a block of a part the record is not made of (a stack's receiver) for none."""
    if b is None:
        return True
    if not parts:
        return part is None or part == category
    if part is not None and part not in parts:
        return False
    if f in own:
        return False
    return part is None or f in parts[part]


def _resolve_blocks(readings: dict[str, list[dict]], blocks_of, parts: dict[str, frozenset[str]]) -> dict[int, str]:
    """The part of each block whose title names none ('AIR2216II-Specifications', a table's rows above its first title), from what its
    statements read: each statement counts for every part of the record whose model alone of theirs carries a field it reads (a KV, an
    internal resistance and an idle current are a motor's, a continuous or burst current an ESC's, a material a propeller's); the part
    that most statements show is the block's, and a block no single part leads stays unknown."""
    alone = {p: fs - set().union(*(o for q, o in parts.items() if q != p)) for p, fs in parts.items()}
    score: dict[int, dict[str, int]] = {}
    for k, found in readings.items():
        for i, r in enumerate(found):
            for b in blocks_of(k, i):
                if b is not None and b.part is None:
                    for p, fs in alone.items():
                        if fs & set(r):
                            score.setdefault(b.id, {}).setdefault(p, 0)
                            score[b.id][p] += 1
    out: dict[int, str] = {}
    for bid, by_part in score.items():
        ranked = sorted(by_part.items(), key=lambda pn: -pn[1])
        if len(ranked) == 1 or ranked[0][1] > ranked[1][1]:
            out[bid] = ranked[0][0]
    return out


def _whose(b, part: str | None) -> str:
    """Whose a statement in block `b` is, as a note says it: "the ESC's, in the 'ESC Specifications' block", or the block's when it
    names no known part ("the 'MF9545-Specifications' block's")."""
    if part is not None:
        return f"the {_PART_SAYS.get(part, part)}'s" + (f", in the '{b.title}' block" if b is not None and b.title else "")
    return f"the '{b.title}' block's" if b is not None and b.title else "the block's above the table's first title"


def _combo_cells(readings: dict[str, list[dict]], statements: dict[str, list[str]], blocks_of, part_of, parts: dict[str, frozenset[str]],
                 category: str, said: list[str], computed: dict | None) -> tuple[dict, set[tuple[str, int]]]:
    """The cell range of a part made of parts (`parts`) and the statements it is read from. A range the page states outside every titled
    block is the record's own (two that differ give none). Else each block of the record's parts that states a range is one part's
    (two that differ in one block give none): one alone is read as the record's, and two or more give the cells all of them take, from
    the highest of their lowest counts to the lowest of their highest, filed in `computed` with the statements they came from and
    noted, or none, noted, when they share no count. A block of a part the record is not made of gives no range."""
    own_sts: list[tuple[str, int, dict]] = []
    groups: dict[object, list[tuple[str, int, dict]]] = {}
    for k, found in readings.items():
        for i, r in enumerate(found):
            if not any(f in r for f in _CELL_RANGE):
                continue
            bs = blocks_of(k, i)
            if any(b is None for b in bs):
                own_sts.append((k, i, r))
                continue
            b = bs[0]
            part = part_of(b)
            if part is None or part in parts:
                groups.setdefault(part if part is not None else ("block", b.id), []).append((k, i, r))
    def one(sts: list[tuple[str, int, dict]], where: str) -> tuple | None:
        ranges = {(r.get("cells_min"), r.get("cells_max")) for _, _, r in sts}
        if len(ranges) > 1:
            said.append(f"kept raw: {_quoted([(k, statements[k][i]) for k, i, _ in sts])} read as cells with different values{where}, so none is typed")
            return None
        return ranges.pop()

    if own_sts:
        got = one(own_sts, "")
        return ({} if got is None else {f: x for f, x in zip(_CELL_RANGE, got, strict=True) if x is not None}), {(k, i) for k, i, _ in own_sts}
    if not groups:
        return {}, set()
    ranges: dict[object, tuple] = {}
    for g, sts in groups.items():
        b = blocks_of(*sts[0][:2])[0]
        got = one(sts, f" in {_whose(b, part_of(b))} block")
        if got is None:
            return {}, set()
        ranges[g] = got
    used = {(k, i) for sts in groups.values() for k, i, _ in sts}
    if len(ranges) == 1:
        (lo, hi), = ranges.values()
        return {f: x for f, x in zip(_CELL_RANGE, (lo, hi), strict=True) if x is not None}, used
    los = [lo for lo, _ in ranges.values() if lo is not None]
    his = [hi for _, hi in ranges.values() if hi is not None]
    lo, hi = (max(los) if los else None), (min(his) if his else None)
    stated = [f"'{k}: {statements[k][i]}' ({_whose(blocks_of(k, i)[0], part_of(blocks_of(k, i)[0]))})" for sts in groups.values() for k, i, _ in sts]
    if lo is not None and hi is not None and lo > hi:
        said.append(f"kept raw: {' and '.join(stated)} share no cell count, so the {category} has no range all its parts take")
        return {}, used
    cells = {f: x for f, x in zip(_CELL_RANGE, (lo, hi), strict=True) if x is not None}
    how = f"the cells all the {category}'s parts take: {' and '.join(stated)}"
    said.append(f"cells {lo if lo is not None else '?'} to {hi if hi is not None else '?'} computed, {how}")
    if computed is not None:
        for f in cells:
            computed[f] = ([s for s in stated], how)
    return cells, used


def _aside_notes(aside: dict[tuple[str, int], list[str]], statements: dict[str, list[str]], blocks_of, part_of, parts: dict[str, frozenset[str]],
                 own: frozenset[str], category: str) -> list[str]:
    """One note per statement of another part (`typed_fields`): whose it is, by its block, and why the record does not read it."""
    out: list[str] = []
    for (k, i), fs in aside.items():
        b = next((b for b in blocks_of(k, i) if b is not None), None)
        part = part_of(b)
        whose = _whose(b, part)
        if parts and (part is None or part in parts) and all(f in own for f in fs):
            why = f": a {category}'s own {', '.join(fs)} is never one part's"
        elif parts and part in parts:
            why = f", and {_PART_A.get(part, 'a ' + _PART_SAYS.get(part, part))} carries no {', '.join(fs)}"
        else:
            why = f", not this {category}'s {', '.join(fs)}"
        out.append(f"kept raw: '{k}: {statements[k][i]}' is {whose}{why}")
    return out


def typed_fields(pairs: dict[str, str], category: str, notes: list[str] | None = None, repeats: dict[str, list[str]] | None = None,
                 blocks: dict[tuple[str, str], list] | None = None, computed: dict | None = None,
                 typed_from: dict[str, str] | None = None) -> tuple[dict, dict[str, str]]:
    """(typed fields, unmapped raw pairs) for one page's pairs: the normaliser's reading behind three gates. Every statement counts:
    `pairs` holds each key's first statement and `repeats` (from `repeated` over the page's statements) every value of a key the page
    states more than once. A pair is kept raw, with its text, when (1) its reading does not hold every alternative its value lists
    (`alternatives`): a figure holds itself and a range, a `_min` and `_max` pair, every alternative inside it, so 'Lipo Cells:
    3S/4S/6S' read as cells 3 to 6 is typed, while 'Shaft: 2/1.5/2mm' read as 2.0 and 'Lipo Cells: 3/4S' read as 4 are a single value
    the page never states (a key that names the parts, 'Continuous/Burst', lists none; a KV reading lists every KV figure the value
    names, so 'KV: 1700KV,1900KV' read as 1700 stays raw too, and the KV lists the normaliser splits, 'KV: 1855KV / 2755KV', it reads as
    no one KV itself, `normalise.split_kv_variants`), or (2) every field it types is one the part does
    not carry (`part_fields`: the shared synonyms are written for motors, so on a propeller page 'Motor KV: 2300KV' reads as a motor's
    KV and 'Max Current: 50A' as a motor's current); a figure the normaliser reads per unit (a propeller page's 'Weight: 3.90 grams' is
    its mass_g_each, one propeller's) stays raw when the line names another unit ('Weight per set: 12g', '8g per pack'), or (3) two
    statements read one of the part's fields differently, under one key or two: a stack page's flight-controller and ESC tables each
    state a 'Weight' ('10.5g', '23.5g'), a combo page its motor's and its ESC's ('Weight (Incl. Cable): 52±2g' and '21g'), none of them
    the part's, so none is typed, never a silent pick of the first or the last (the propeller range, which the normaliser widens over
    every key that states one, is compared only between the statements of one key). A mass is read as DECISIONS.md section 6 has it
    (`_mass_decision`): a weight without the part's own cables or with its packing is no part's mass, and a weight with its own cables
    is the mass over one that does not say what it weighs ('Weight (incl. cable): 33g' beside 'Weight: 30g' is 33 g; a weight the
    normaliser reads as no part's mass, 'Weight Excluding Cables: 345g', it keeps raw itself). A field typed beside a field of the part
    is left out of the result. Each
    statement is judged on its own reading (`normalise_record` of that pair); the admitted pairs are then typed together, so the
    normaliser's rules across pairs still apply. On a page of titled blocks (`blocks`, from `statement_blocks`: a stack's 'FC
    Specifications' and 'ESC Specifications', a combo's motor, ESC and propeller tables) a field is typed from the block of the part the
    record files (`_block_wants`): a flight controller's MCU from its own block, never the ESC's or the receiver's; a stack's or
    combo's own mass and dimensions from no part's block; a statement for another part stays raw beside the record, named, and two
    statements in one part's own block that disagree still file none. A part made of parts runs on the cells all of them take: when
    two or more of its parts' blocks state a cell range and the page states none for the whole, its range is theirs in common, filed in
    `computed` (field -> (the statements, how)) and noted, and none when they share no cell count (`_combo_cells`). `notes`, when given,
    receives one line per pair kept raw, per field two statements read differently, per weight set aside, per statement of another
    part, per range computed and per field left out. `typed_from`, when given, receives the pairs the record
    is read from, each key's statement as typed: the pairs the normaliser typed and the weights set aside for what they weigh, never a
    pair kept raw by the first two gates, statements that read one field differently or another part's statement, so the normaliser's
    notes on them (`normalise.derive_fields`) speak of the record's own lines and name every weight its part is given."""
    allowed = part_fields(category)
    held: dict[str, str] = {}
    said: list[str] = []
    statements: dict[str, list[str]] = {}  # every statement of each key the first two gates admit, in page order
    readings: dict[str, list[dict]] = {}  # each statement's reading
    for k, v in pairs.items():
        reading = normalise_record({k: v}, category)[0]
        why = _held(k, v, reading, allowed, category)
        if why:
            held[k] = v
            said.append(why)
            continue
        values = [v, *(x for x in (repeats or {}).get(k, []) if x != v)]
        found = [reading] + [normalise_record({k: x}, category)[0] for x in values[1:]]
        statements[k], readings[k] = values, found
    by_field: dict[str, list[tuple[str, int, object]]] = {}
    for k, found in readings.items():
        for i, r in enumerate(found):
            for f, x in r.items():
                if allowed is None or f in allowed:
                    by_field.setdefault(f, []).append((k, i, x))
    parts = nested_parts(category) if blocks else {}
    own = own_fields(category) if blocks else frozenset()

    def blocks_of(k: str, i: int) -> list:
        return (blocks or {}).get((k, statements[k][i])) or [None]

    resolved = _resolve_blocks(readings, blocks_of, parts) if parts else {}

    def part_of(b) -> str | None:
        return None if b is None else (b.part or resolved.get(b.id))

    def wants(k: str, i: int, f: str) -> bool:
        return blocks is None or any(_block_wants(b, part_of(b), f, category, parts, own) for b in blocks_of(k, i))

    combo = bool(parts) and any(f in by_field for f in _CELL_RANGE)
    chosen: dict[str, int] = {}  # the statement a key is typed from when it is not its first
    out: set[str] = set()
    used: set[tuple[str, int]] = set()  # statements some field is read from
    aside: dict[tuple[str, int], list[str]] = {}  # statements of another part, with the fields they are not read for
    decided: dict[str, object] = {}  # fields a statement of another part states: the reading that stands, or _NO_READING
    weighed: dict[str, str] = {}  # weights set aside for what they weigh (without the cables, with the packing): the record's own lines
    for f, sts in by_field.items():
        if combo and f in _CELL_RANGE:
            continue  # the cell range of a part made of parts: `_combo_cells`
        keep_sts = [s for s in sts if wants(s[0], s[1], f)]
        for k, i, _ in sts:
            if (k, i, _) not in keep_sts:
                aside.setdefault((k, i), []).append(f)
        if len(keep_sts) < len(sts):
            decided[f] = _NO_READING
        if not keep_sts:
            continue
        if f in _MASS_FIELDS:
            keep, why_f, by_kind = _mass_decision(f, [(k, statements[k][i], x) for k, i, x in keep_sts], category)
            said += why_f
            for j in by_kind:
                weighed.setdefault(keep_sts[j][0], statements[keep_sts[j][0]][keep_sts[j][1]])
            kept = {keep_sts[j][0]: keep_sts[j][1] for j in reversed(keep)}  # each key's first statement that stands
            chosen.update({k: i for k, i in kept.items() if i})
            out |= {k for k, _, _ in keep_sts} - set(kept)
            used |= {(keep_sts[j][0], keep_sts[j][1]) for j in keep}
            if keep and f in decided:
                decided[f] = keep_sts[keep[0]][2]
            continue
        groups = [keep_sts] if f not in _ACROSS_KEYS else [[s for s in keep_sts if s[0] == k] for k in dict.fromkeys(s[0] for s in keep_sts)]
        agree = True
        for g in groups:
            if len({repr(x) for *_, x in g}) > 1:
                said.append(f"kept raw: {_quoted([(k, statements[k][i]) for k, i, _ in g])} read as {f} with different values, so none is typed")
                out |= {k for k, _, _ in g}
                agree = False
            else:
                used |= {(k, i) for k, i, _ in g}
        if agree and f in decided:
            decided[f] = keep_sts[0][2]
    if combo:
        cells, cell_used = _combo_cells(readings, statements, blocks_of, part_of, parts, category, said, computed)
        used |= cell_used
        for f in _CELL_RANGE:
            decided[f] = cells.get(f, _NO_READING)
    if blocks is not None:
        for k, found in readings.items():
            taken = [i for i in range(len(found)) if (k, i) in used]
            if taken and taken[0]:
                chosen[k] = taken[0]
            elif not taken and any(found):  # every statement of the key is another part's, or a range read for the whole
                out.add(k)
        said += _aside_notes(aside, statements, blocks_of, part_of, parts, own, category)
    held.update({k: pairs[k] for k in statements if k in out})
    admitted = {k: values[chosen.get(k, 0)] for k, values in statements.items() if k not in out}
    fields, unmapped = normalise_record(admitted, category)
    for f, x in decided.items():  # a field a statement of another part states: the reading of those that stand, or none
        if x is _NO_READING:
            fields.pop(f, None)
        else:
            fields[f] = x
    stray = sorted(f for f in fields if allowed is not None and f not in allowed)
    for f in stray:
        del fields[f]
    if stray:
        said.append(f"left out: {', '.join(stray)}, which a {category} does not carry")
    unmapped.update(held)
    for (k, i) in aside:  # a statement of another part stays raw beside the record, named by its block
        v = statements[k][i]
        b = next((b for b in blocks_of(k, i) if b is not None), None)
        if b is not None and unmapped.get(k) != v and admitted.get(k) != v:
            unmapped.setdefault(f"{k} ({b.title or 'the rows above the first title'})", v)
    if notes is not None:
        notes.extend(said)
    if typed_from is not None:
        typed_from.update(admitted)
        typed_from.update({k: v for k, v in weighed.items() if k not in admitted})
    return fields, unmapped


def _heading_prop(text: str) -> tuple[float, float, int] | None:
    """(diameter_in, pitch_in, blades) when a caption or heading names exactly one propeller size, else None. A size is a 'DxPxB'
    form ('5.1x4.6x3'), a 'DxP' form ('G28*9.2') when the text speaks of a propeller and names no motor, or a compact code right
    next to the word for a propeller ('HQ8045 3-blade propeller', 'Gemfan 5146 3 blade', 'Propeller: HQ5045') when the text names no
    motor: a motor's model and stator codes ('MN3110', '2207') read like size codes. A written form is read as written, whatever the
    length of its figures ('G100*30' is 100 x 30), and one with a further figure that is no blade count is a box size ('220x180x40');
    a code is read by `normalise.prop_size`, and a code whose reading falls outside the validator's pitch band is no size. Two different sizes, or two different blade counts, name nothing. The blade count is the one
    the text writes ('3-blade', 'tri-blade'), else the form's third figure, else two (a size written without a blade count is a
    two-blade propeller)."""
    names_motor = _NAMES_MOTOR.search(text) is not None
    speaks_of_prop = _PROP_WORD.search(text) is not None
    sizes: set[tuple[float, float]] = set()
    counts: set[int] = set()
    for m in _SIZE_FORM.finditer(text):
        if not m.group(3) and (names_motor or not speaks_of_prop):
            continue  # a bare 'DxP' beside a motor may be its stator ('22x07'); without the word propeller it may be anything
        sizes.add((float(m.group(1)), float(m.group(2))))
        if m.group(3):
            counts.add(int(m.group(3)))
    if not names_motor:
        for m in _CODE_BY_PROP.finditer(text):
            r = prop_size(m.group(1) or m.group(2))
            if r and r[0] > 0 and PITCH_RATIO_BAND[0] <= r[1] / r[0] <= PITCH_RATIO_BAND[1]:
                sizes.add((r[0], r[1]))
    counts |= {int(c) if c.isdigit() else _BLADE_WORDS[c.lower()] for c in _BLADES.findall(text)}
    if len(sizes) != 1 or len(counts) > 1:
        return None
    d, p = sizes.pop()
    return d, p, counts.pop() if counts else 2


def _table_heading(table) -> str | None:
    """The table's caption, else the nearest heading above it with no other table in between (that heading belongs to this table)."""
    caption = table.find("caption")
    if caption is not None and _cell_text(caption):
        return _cell_text(caption)
    heading = table.find_previous(_HEADINGS)
    if heading is None:
        return None
    previous_table = table.find_previous("table")
    if previous_table is not None and heading.find_previous("table") is not previous_table:
        return None
    return _cell_text(heading)


def kv_figures(text: str | None) -> list[float]:
    """The KV figures a text names, in order, each once: 'MN805S KV120' [120], 'U12 II-KV60' [60], '501-XKV240' [240], '2207 1750KV'
    [1750], '1855KV / 2755KV' [1855, 2755]; empty for none."""
    out: list[float] = []
    for m in _KV_FIGURE.finditer(text or ""):
        kv = float(m.group(1) or m.group(2))
        if kv not in out:
            out.append(kv)
    return out


# the unit after a figure: a token of one to four letters ('6S', 'mAh', '2 pcs') or a sign; a word ('brushless') or a word that joins
# figures (or, and, to) is no unit
_UNIT_AFTER = r"\s*(?!(?:or|and|to)\b)(?:[A-Za-z]{1,4}\b|[%°\"″±(])"
_BARE_FIGURES = re.compile(rf"(?<![\w.])(\d+(?:\.\d+)?)(?![\d.]|{_UNIT_AFTER})", re.I)  # figures written without a unit ('16000 or 19000')
_SLASH_BEFORE = re.compile(r"\d\s*/\s*$")  # a figure and a slash right before a KV figure: the KV ends a run ('8500/9000/10000/13500KV')
_BARE_AFTER = re.compile(rf"\s*[,/]?\s*\d+(?:\.\d+)?(?![\d.]|{_UNIT_AFTER})", re.I)  # a figure without a unit right after it ('KV6000 7000 8000')


def name_kv(*names: str | None) -> float | None:
    """The KV a product name states ('U8II Pro KV100', 'XING2 2207 1750KV'): from the first name given that names a KV figure, when it
    names exactly one and lists no others with it; None when no name names one, that name names two, or its KV figure is one of a
    list of windings: the last of a run joined by '/' ('EX1102 8500/9000/10000/13500KV') or followed by figures without a unit
    ('EX1103 KV6000 7000 8000 12000', 'SE0603 KV16000 19000'). A unit after it is no list ('KV100 6S')."""
    for text in names:
        figs = kv_figures(text)
        if figs:
            if len(figs) != 1:
                return None
            m = next(_KV_FIGURE.finditer(text or ""))
            listed = _SLASH_BEFORE.search((text or "")[:m.start()]) is not None or _BARE_AFTER.match((text or "")[m.end():]) is not None
            return None if listed else figs[0]
    return None


def with_kv(text: str, kv: float) -> str:
    """`text` naming the KV variant `kv`: the one KV figure it states replaced by `kv` as it is written ('MN805 S KV120' to 'MN805 S
    KV150', '2207 1750KV' to '2207 2750KV'), else ' KV<kv>' after it (a store SKU, a model code, a text naming two KVs)."""
    if len(kv_figures(text)) != 1:
        return f"{text} KV{kv:g}"
    return _KV_FIGURE.sub(lambda m: m.group(0).replace(m.group(1) or m.group(2), f"{kv:g}"), text)


def _volts(cell: str) -> float | None:
    """The voltage a voltage cell prints: a figure written with V ('48V', '12S (48V)', '22.2 V'), else the cell's bare figure ('47.99',
    the column being volts). A cell count ('12S') is never a voltage: a cell that states one and no volts gives None."""
    m = _VOLTS.search(cell)
    if m:
        return float(m.group(1).replace(",", "."))
    return None if _CELL_COUNT.search(cell) else number(cell)


class _Point(NamedTuple):
    """One test row in table order: the voltage it states, its propeller (size and name), the KV variant its label or section names
    and what named it ("the test-table label 'MN805S KV150'", "the section '800KV'")."""

    volts: float | None
    prop: tuple | None
    name: str | None
    kv: float | None
    named_by: str | None
    point: dict


class _Table(NamedTuple):
    """A schema-shaped thrust table with the KV variant its rows' label or its section names (`kv`, None when nothing names one) and
    what named it."""

    kv: float | None
    named_by: str | None
    table: dict


def _section_kv(table) -> tuple[float, str] | None:
    """(KV, the summary's text) when the table sits in a <details> section whose own <summary> names exactly one KV: a store's
    load-test section per winding ('<details><summary>800KV</summary> ... <table>', EMAX). The nearest enclosing section whose
    summary names a KV figure decides; one naming several names no variant. None when no such section holds the table."""
    for details in table.find_parents("details"):
        summary = details.find("summary", recursive=False)
        text = _cell_text(summary) if summary is not None else ""
        figs = kv_figures(text)
        if figs:
            return (figs[0], text) if len(figs) == 1 else None
    return None


def _new_sweep(prev: _Point, row: _Point) -> bool:
    """True when `row` cannot continue the sweep `prev` belongs to: another propeller, another KV variant on the rows' label, or a
    throttle or thrust that falls back. The stated voltage plays no part: a supply sags as the load rises and a measured voltage
    wobbles by hundredths of a volt (MN805-S KV120: 47.99, 47.98, 48.00 V at 40, 42, 44 %), so a voltage above the row before is no
    sign of another sweep; a sweep on another supply setting starts its throttle or thrust again."""
    if row.prop != prev.prop or (row.name and prev.name and row.name != prev.name) or row.kv != prev.kv:
        return True
    p, pp = row.point, prev.point
    if "throttle_pct" in p and "throttle_pct" in pp and p["throttle_pct"] < pp["throttle_pct"]:
        return True
    return bool(p["thrust_g"] < pp["thrust_g"])


def _series_tables(rows: list[_Point]) -> list[_Table]:
    """Rows in table order → tables. A sweep is a run of consecutive rows on one propeller and one labelled KV variant whose throttle
    and thrust never fall back (`_new_sweep`); it becomes one table at the lowest voltage its rows state, the voltage under its
    heaviest load, where its maximum thrust, current and speed were measured; every point keeps the voltage its row states. Sweeps on
    the same propeller and variant at the same voltage are one table. A row without a stated voltage or propeller is never filed."""
    sweeps: list[list[_Point]] = []
    for row in rows:
        if row.volts is None or row.prop is None:
            continue
        if not sweeps or _new_sweep(sweeps[-1][-1], row):
            sweeps.append([])
        sweeps[-1].append(row)
    groups: dict[tuple, list[dict]] = {}
    named: dict[tuple, str | None] = {}
    for sweep in sweeps:
        key = (min(r.volts for r in sweep if r.volts is not None), sweep[0].prop, next((r.name for r in sweep if r.name), None), sweep[0].kv)
        groups.setdefault(key, []).extend(r.point for r in sweep)
        named.setdefault(key, sweep[0].named_by)
    out: list[_Table] = []
    for (v, ps, name, kv), points in groups.items():
        t = {"voltage_v": v, "prop_diameter_in": ps[0], "prop_pitch_in": ps[1], "prop_blades": ps[2], "points": points}
        if name:
            t["prop_name"] = name
        out.append(_Table(kv, named[(v, ps, name, kv)], t))
    return out


def _labelled_tables(soup, notes: list[str] | None = None) -> list[_Table]:
    """Every thrust table of the page with the KV variant its rows' label or its section names (`thrust_tables` describes the
    reading). The label column is the first column the header gives no thrust meaning ('Type', 'Item No.') whose cells name a KV
    figure ('MN805S KV150'); a row-spanned label holds for the rows it spans, and a label naming no single KV names no variant. A
    table in a <details> section whose <summary> names one KV (`_section_kv`) is that variant's, unless its rows' label says
    otherwise."""
    out: list[_Table] = []
    for table in soup.find_all("table"):
        grid = [r for r in _grid(table) if any(r.cells)]
        if len(grid) < 3:
            continue
        header = grid[0].cells
        cols = [thrust_column(h) for h in header]
        if "thrust_g" not in cols:
            continue
        heading = _table_heading(table)
        heading_prop = _heading_prop(heading) if heading else None
        label_col = next((i for i, c in enumerate(cols) if c is None and any(i < len(r.cells) and len(kv_figures(r.cells[i])) == 1 for r in grid[1:])), None)
        section = _section_kv(table)
        current_v: float | None = None
        current_prop, current_name = heading_prop, (heading if heading_prop else None)
        current_kv: float | None = section[0] if section else None
        current_by: str | None = f"the section '{section[1]}'" if section else None
        current_label: str | None = None
        collected: list[_Point] = []
        counts_only: dict[tuple[str, str | None, str | None], None] = {}
        for row in grid[1:]:
            cells = row.cells
            if len(row.own) == 1 and not row.covered:
                # a section row across the table ('22.2V 5.1x4.6x3'): the voltage it prints and the propeller it names hold below
                m = _VOLTS.search(cells[0])
                if m:
                    current_v = float(m.group(1).replace(",", "."))
                ps = _heading_prop(cells[0])
                if ps:
                    current_prop, current_name = ps, None
                continue
            label = cells[label_col] if label_col is not None and label_col < len(cells) else ""
            point: dict = {}
            v, ps, name = current_v, current_prop, current_name
            count: str | None = None
            for c, val in zip(cols, cells):
                if c == "voltage_v":
                    n = _volts(val)
                    if n:
                        v = n
                        point["voltage_v"] = n
                    elif _CELL_COUNT.search(val):
                        v, count = None, val  # a cell count is no voltage, nor is the voltage of the row above
                elif c == "prop":
                    p = prop_size(val)
                    if p:
                        ps, name = p, val
                        current_prop, current_name = p, val
                    elif val.strip():  # the row names a propeller whose size cannot be read: not the heading's, not the row above's
                        ps, name = None, val
                        current_prop, current_name = None, val
                elif c is not None:
                    n = number(val)
                    if n is not None:
                        point[c] = n
            if "thrust_g" not in point:
                continue  # a header repeated inside the table, a note: no test row, nor a label for the rows below
            if label.strip():
                figs = kv_figures(label)
                current_kv, current_label = (figs[0] if len(figs) == 1 else None), label
                current_by = f"the test-table label '{label}'"
            if count is not None:
                counts_only[(count, name, current_label)] = None
            if "power_w" not in point and "current_a" in point and v:
                point["power_w"] = round(v * point["current_a"], 1)
            if v is not None:
                current_v = v
            collected.append(_Point(v, ps, name, current_kv, current_by, point))
        if notes is not None:
            notes += [f"thrust rows on {name or 'an unnamed propeller'}{f' ({label})' if label else ''} state {count} and no voltage: a cell count is no "
                      "voltage, so they are not filed" for count, name, label in counts_only]
        out += _series_tables(collected)
    return out


def thrust_tables(html: str, notes: list[str] | None = None) -> list[dict]:
    """Find tables whose header names thrust columns; return schema-shaped tables (voltage_v, prop_diameter_in, prop_pitch_in, prop_blades,
    prop_name when the page names the propeller, points), every table of the page whatever KV variant its rows' label or its section
    names (`page_variants` sorts them by variant). A table is laid out as a browser lays it out (`_grid`): a row-spanned cell (a type, a
    propeller, a voltage written once for a run of rows) holds for every row it spans. The propeller comes from a prop column (a cell
    that names a propeller without a readable size leaves its rows unfiled), a section row ('22.2V 5.1x4.6x3', a size written out) or
    the table's caption or nearest heading (`_heading_prop`); the voltage from a voltage column, the volts it prints ('12S (48V)' is
    48 V; a cell count alone is no voltage, its rows are not filed and `notes`, when given, says which count they state), or a section
    row. One throttle sweep is one table (`_series_tables`). A table without a stated voltage or propeller is dropped, never guessed."""
    return [t.table for t in _labelled_tables(_soup(html), notes)]


_ITEM_KEY = re.compile(r"\bitem\b|\bmodel\b", re.I)  # a key naming the item a block describes ('Test Item', 'Motor Item', 'Product Model')
_BARE_FIGURE = re.compile(r"\s*(\d+(?:\.\d+)?)\s*")


def _row_kv(key: str, value: str, category: str, labelled: frozenset[float] = frozenset()) -> float | None:
    """The KV variant a spec row names, or None: a KV row ('KV: 120', 'KV Value: KV400', 'KV: MN4116 KV340': the figure written as a
    KV, else the row's number), a row naming an item by its KV, its value ending in the figure ('Test Item: KV100', 'Motor: MN1118
    KV90', 'Product Model: 501-XKV240'), or a row naming the item by a bare figure that a test-table label or a section names as a KV
    (`labelled`: 'Test Item: 300' on a page whose test table names 'MN4004 KV300'). A key that is itself a KV figure ('800KV', the row
    key of a per-KV table) names no variant here, nor does a value naming two KVs ('KV: 110/130', a shared row of a page of two), nor
    a bare figure no label names."""
    if kv_figures(key):
        return None
    figs = kv_figures(value)
    if canonical_key(key, category) == "kv":
        if len(set(figs) | {float(m.group(1)) for m in _BARE_FIGURES.finditer(value)}) > 1:
            return None  # 'KV: 16000 or 19000' names two windings
        n = figs[0] if len(figs) == 1 else None if figs or alternatives(value) else number(value)  # 'KV: 110/130' names two
        return n if n is not None and n > 0 else None
    m = _ITEM_KV.search(value)
    if m and len(figs) == 1:
        return float(m.group(1) or m.group(2))
    bare = _BARE_FIGURE.fullmatch(value)
    return float(bare.group(1)) if bare and _ITEM_KEY.search(key) and float(bare.group(1)) in labelled else None


class Variant(NamedTuple):
    """One KV variant a page lists (`page_variants`): its KV (None on a page that names none), the row, test-table label or section that
    named it, its raw pairs (the page's shared pairs and its own block, the block's statement winning), its thrust tables and the keys
    its statements repeat with different values (`repeated`, for `typed_fields`)."""

    kv: float | None
    named_by: str | None
    pairs: dict[str, str]
    tables: list[dict]
    repeats: dict[str, list[str]] | None = None
    blocks: dict[tuple[str, str], list] | None = None  # the titled block each statement sits in (`statement_blocks`)


class PageReading(NamedTuple):
    """`page_variants`: the pairs every variant shares, the variants, the notes on what the page holds that no variant takes, and the
    keys the shared statements repeat with different values."""

    common: dict[str, str]
    variants: list[Variant]
    notes: list[str]
    repeats: dict[str, list[str]] | None = None
    blocks: dict[tuple[str, str], list] | None = None


def _variant_statements(common: list[tuple[str, str]], block: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """A variant's statements: the shared ones whose key its own block does not state, then its block's."""
    own = {k for k, _ in block}
    return [s for s in common if s[0] not in own] + block


def page_variants(html: str, category: str) -> PageReading:
    """The KV variants a page lists for a part that carries a KV (a motor, a powertrain's motor; any other part has one reading). A
    spec table row that names a KV (`_row_kv`) opens that variant's block, and the rows after it in that table are the block's; rows
    before the first such row, the other tables' rows and the lines outside tables are shared. A block of the same KV in another
    table (a store's per-variant tab repeating the block) adds to it, the first statement of a key winning. A test-table row's label
    ('MN805S KV150') ties its sweep to that variant, and so does a <details> section whose <summary> names one KV (EMAX's load-test
    section per winding, `_labelled_tables`); a KV only a label or a section names is a variant too (its rows the shared ones). Each
    variant takes its block and the shared pairs, and its own tables; on a page of one variant (or none) every table is its, while on
    a page of several a table no label or section ties to a variant is not filed and the notes say so. A row that names the item by a
    bare figure opens that KV's block when a test-table label or a section names it as a KV (`_row_kv`). Every statement is kept: a
    key the shared statements, or a variant's own, repeat with different values ('Internal Resistance' in two spec tables no KV row
    opens, a stack's flight-controller and ESC weights) goes to `typed_fields` as a repeat, which keeps it raw for every variant. On
    a page of several variants a variant's own statement of a key stands in for the shared one; on a page of one, every statement is
    that variant's, so a combo page's motor block and its ESC table both state 'Weight (Incl. Cable)' (52±2g and 21g)."""
    soup = _soup(html)
    roots = _chrome_roots(soup)
    allowed = part_fields(category)
    splits = allowed is not None and "kv" in allowed
    notes: list[str] = []
    tables = _labelled_tables(soup, notes)
    labelled = frozenset(t.kv for t in tables if t.kv is not None) if splits else frozenset()
    common: list[tuple[str, str]] = []
    blocks: dict[float, list[tuple[str, str]]] = {}
    named_by: dict[float, str] = {}
    for table in soup.find_all("table"):
        if _in_chrome(table, roots):
            continue
        current: float | None = None
        for row in _grid(table):
            pairs = _row_pairs(row)
            named = [(kv, k, v) for k, v in pairs if splits and (kv := _row_kv(k, v, category, labelled)) is not None]
            if len({kv for kv, _, _ in named}) == 1:
                current, k, v = named[0]
                by_label = not kv_figures(v) and canonical_key(k, category) != "kv"
                named_by.setdefault(current, f"the row '{k}: {v}'" + (f", a figure a test-table label or section names as KV {current:g}" if by_label else ""))
            (common if current is None else blocks.setdefault(current, [])).extend(pairs)
    common += _loose_pairs(soup, roots)
    kvs = list(dict.fromkeys([*blocks, *(t.kv for t in tables if splits and t.kv is not None)]))
    for t in tables:
        if t.kv is not None and t.kv in kvs and t.named_by:
            named_by.setdefault(t.kv, t.named_by)
    shared, shared_repeats = first_statements(common), repeated(common)
    where: list = []
    titled = statement_blocks(_statements(soup, where), where)

    def variant(kv: float | None, tabs: list[dict], alone: bool = False) -> Variant:
        block = blocks.get(kv, []) if kv is not None else []
        said = common + block if alone else _variant_statements(common, block)  # the one variant of a page: every statement is its
        return Variant(kv, named_by.get(kv) if kv is not None else None, shared | first_statements(block), tabs, repeated(said), titled)

    if len(kvs) <= 1:
        return PageReading(shared, [variant(kvs[0] if kvs else None, [t.table for t in tables], alone=True)], notes, shared_repeats, titled)
    loose = [t for t in tables if t.kv is None]
    if loose:
        notes.append(f"{len(loose)} thrust table(s) on the page name no KV variant: not filed, the page lists KV {', '.join(f'{kv:g}' for kv in kvs)}")
    return PageReading(shared, [variant(kv, [t.table for t in tables if t.kv == kv]) for kv in kvs], notes, shared_repeats, titled)


def max_current_from_tables(fields: dict, tables: list[dict], field_derivation: dict | None = None, notes: list[str] | None = None,
                            whose: str = "the page's") -> None:
    """A motor whose fields state no maximum current gets the largest current its own thrust tables show. The page never states that
    value: the engine takes it over measured points, so `field_derivation` (a record's per-field overrides), when given, files it as
    `computed`, and `notes`, when given, names the tables it came from (`whose`: "the page's", "the 800KV"). Nothing changes when the
    fields state a maximum current or the tables show no current."""
    if "max_current_a" in fields:
        return
    cur = [p["current_a"] for t in tables for p in t["points"] if "current_a" in p]
    if not cur:
        return
    fields["max_current_a"] = max(cur)
    if field_derivation is not None:
        field_derivation["max_current_a"] = Derivation.COMPUTED
    if notes is not None:
        notes.append(f"max_current_a {fields['max_current_a']} A computed: the largest current in {whose} thrust tables (no maximum current stated)")


class ParsedVariant(NamedTuple):
    """One KV variant of a page read for a record (`parse_variants`): typed fields, raw pairs, thrust tables, the notes for the record,
    its per-field derivations (`computed` for a maximum current taken from the tables) and the pairs it was read from (`typed_fields`'
    `typed_from`, which `normalise.derive_fields` reads beside the typed fields)."""

    kv: float | None
    named_by: str | None
    fields: dict
    unmapped: dict[str, str]
    tables: list[dict]
    notes: list[str]
    field_derivation: dict
    computed: dict | None = None  # field -> (the statements it was worked out from, how): a combo's cell range (`typed_fields`)
    pairs: dict[str, str] | None = None


def _read_variant(v: Variant, category: str, several: bool, page_notes: list[str]) -> ParsedVariant:
    """One variant typed through `typed_fields`, its KV the one its row or label names (a row of the normaliser's KV synonyms reads the
    same figure; a row naming the item, 'Test Item: KV100', is read here and the notes say so). A motor's tables are its own, and a
    motor stating no maximum current takes the largest current they show, computed, unless it is the page's one reading and its raw
    pairs list several KV variants ('KV: 1855KV / 2755KV', `split_kv_variants`): the page's tables then name no KV, so no variant's
    current stands in for the part's. On a page of several variants a shared line that lists the page's KVs ('KV: 90/108' over
    T-Motor's MN1118 winding tables) states the variants, no figure of this one: it stays raw beside the record and the variant's
    pairs are typed without it, so the normaliser reads them as one variant's (`split_kv_variants` would take the variant's own
    winding figures for one of several)."""
    notes = list(page_notes)
    derived: dict = {}
    computed: dict = {}
    listing = {k: x for k, x in v.pairs.items() if several and len(split_kv_variants({k: x}).labels) > 1}
    pairs = {k: x for k, x in v.pairs.items() if k not in listing}
    typed: dict[str, str] = {}
    fields, unmapped = typed_fields(pairs, category, notes, v.repeats, v.blocks, computed, typed)
    unmapped.update(listing)
    derived.update({f: Derivation.COMPUTED for f in computed})
    if v.kv is not None:
        read = fields.get("kv")
        fields["kv"] = v.kv
        if read != v.kv:
            notes.append(f"kv {v.kv:g} from {v.named_by}" + (f" (its rows read as {read:g} by number)" if read is not None else ""))
    tables = v.tables if category == "motor" else []
    if category == "motor" and (several or len(split_kv_variants(unmapped).labels) < 2):
        max_current_from_tables(fields, tables, derived, notes, f"the KV {v.kv:g}" if several and v.kv is not None else "the page's")
    return ParsedVariant(v.kv, v.named_by, fields, unmapped, tables, notes, derived, computed, typed)


def parse_variants(html: str, category: str) -> list[ParsedVariant]:
    """One typed reading per KV variant the page lists (`page_variants`), each with its own fields, raw pairs, thrust tables and notes
    (what the page holds that no variant takes heads every variant's notes). A page that lists one variant, or a part without a KV,
    gives one reading."""
    reading = page_variants(html, category)
    return [_read_variant(v, category, len(reading.variants) > 1, reading.notes) for v in reading.variants]


def parse_component_page(html: str, category: str, brand: str, mpn: str, name: str | None = None, notes: list[str] | None = None,
                         field_derivation: dict | None = None, computed: dict | None = None, pairs: dict[str, str] | None = None,
                         typed_from: dict[str, str] | None = None) -> tuple[dict, dict[str, str], list[dict]]:
    """(typed fields, unmapped raw pairs, thrust tables) for one record of a product page, the pairs typed through `typed_fields`. On a
    page that lists several KV variants (`page_variants`) the record reads the variant whose KV its name (else its MPN) states
    (`name_kv`): that variant's rows and tables only. A name that states no KV, or one no variant has, gives no variant: the record is
    held with the KVs on both sides and carries only the shared fields. On a page of one variant a page that states no KV anywhere (no
    row, no test-table label or section, and never the choice a store's variant picker shows) takes the KV the name states, the maker's
    own statement on its own page, and the notes say it came from the name; a KV the name states that differs from the page's holds the
    record at ingest (`normalise.kv_name_conflict`). A motor page that states no maximum current gets the largest current its own
    thrust tables show (`max_current_from_tables`), unless its raw pairs list several KV variants.
    `notes`, when given, receives the typing gates' lines, the variant read, a KV taken from a row or the name, a maximum current
    taken from the tables and the reason a record is held (`HELD_PREFIX`); `field_derivation`, when given (the record's per-field
    overrides), receives `computed` for that maximum current and for a combo's cell range, the rest being parsed from the page, and
    `computed`, when given, the statements each such range was worked out from and how (`typed_fields`). `pairs`, when given, are the
    record's pairs in place of the page's statements (the page then gives only its thrust tables); `typed_from`, when given, receives
    the pairs the record was read from, which `normalise.derive_fields` reads beside the typed fields."""
    said: list[str] = notes if notes is not None else []
    if pairs is None:
        reading = page_variants(html, category)
    else:
        table_notes: list[str] = []
        tabs = [t.table for t in _labelled_tables(_soup(html), table_notes)]
        reading = PageReading(dict(pairs), [Variant(None, None, dict(pairs), tabs)], table_notes)
    who = name or mpn
    named = name_kv(name, mpn)
    allowed = part_fields(category)
    if len(reading.variants) > 1:
        listed = ", ".join(f"{v.kv:g}" for v in reading.variants)
        pick = next((v for v in reading.variants if v.kv == named), None)
        if pick is None:
            said.append(f"{HELD_PREFIX}the page lists KV variants {listed}; the name '{who}' "
                        + (f"states KV {named:g}, which none of them is" if named is not None else "states no KV, so no variant is this record's"))
            fields, unmapped = typed_fields(reading.common, category, said, reading.repeats, reading.blocks, computed, typed_from)
            if field_derivation is not None and computed:
                field_derivation.update({f: Derivation.COMPUTED for f in computed})
            return fields, unmapped, []
        read = _read_variant(pick, category, True, reading.notes)
        said.append(f"one of {len(reading.variants)} KV variants the page lists (KV {listed}): this record reads KV {pick.kv:g}, named by {pick.named_by}, "
                    f"its own rows and {len(read.tables)} thrust table(s)")
        said += read.notes
    else:
        read = _read_variant(reading.variants[0], category, False, reading.notes)
        said += read.notes
        page_kv = read.fields.get("kv")
        raw_kv = next(((k, v) for k, v in read.unmapped.items() if canonical_key(k, category) == "kv"), None)  # a KV line kept raw
        if named is not None and allowed is not None and "kv" in allowed:
            if page_kv is None and raw_kv is not None:
                said.append(f"kv {named:g} not taken from the product name '{who}': the page's '{raw_kv[0]}: {raw_kv[1]}' states its KVs and is kept raw")
            elif page_kv is None:
                read.fields["kv"] = named
                said.append(NAME_KV_NOTE.format(kv=named, who=who))
    if field_derivation is not None:
        field_derivation.update(read.field_derivation)
    if computed is not None and read.computed:
        computed.update(read.computed)
    if typed_from is not None:
        typed_from.update(read.pairs or {})
    return read.fields, read.unmapped, read.tables
