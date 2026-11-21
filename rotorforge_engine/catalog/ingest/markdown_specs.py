"""Read specification statements, tables and thrust tables out of a Markdown page (CAT-031).

Documentation sites built on GitBook (docs.holybro.com) render the document body in the browser: their HTML holds the table of
contents only, and every page is also served as Markdown at `<path>.md`. This module reads that Markdown the way `html_tables`
reads a product page and hands the pairs to `normalise.normalise_record`, the mapping every parser shares:

* "Key: value" statements on list items at every nesting level (each item on its own, never joined with its sub-items), paragraph
  lines, block quotes and hint blocks; bold and italic markers, links, inline code, HTML tags, entities and backslash escapes
  are removed first
* tables: Markdown tables and HTML tables embedded in the Markdown; a two-cell row is one pair and a four-cell row two pairs side
  by side (no cell ending in '%'), as `html_tables.spec_pairs` reads rows
* thrust tables (motors): a table whose header names a thrust column goes to `html_tables.thrust_tables`, with the voltage and the
  propeller stated by the heading above it, read as written at any size ('Thrust test: 100.8V 120x40')
* count lines: '6x UARTs', '3 general purpose serial ports', '16- PWM servo outputs', '2 CAN Buses', at any count

Reading rules (`normalise_statements`, `port_counts`): a field is read only from plain statements that agree, and nothing is chosen
by its place on the page. A statement whose key carries a qualifier in brackets speaks of a variant or a condition, never of the
part itself ('Weight (Plastic Case)', 'Weight (with packaging)', 'Weight (Mini)'); only a unit, a rating time, a temperature or the
axis order of a size in brackets is no qualifier ('Weight (g)', 'Max Current (180s)', 'Size (L x W x H)'). A qualifier names a
variant only in the words a publisher uses for one, a closed list (`variant_of`: 'v2', 'Rev 8', 'Mini', 'Pro', 'Aluminum Case',
'Standard Version'), and never when it names a condition or a role (`is_condition`: 'with case', 'approx.', 'primary', '4S', '@10V',
'LiPo'); any other qualifier ('FC', 'front', 'F405') makes no variant either. A field the page states per variant (two or more
variants, no plain statement of it) is read for each variant, and the page then gives one record per variant (`Statements.variants`,
`fetch.ingest_variants`): 'Weight (Aluminum Case): 59.3g' and 'Weight (Plastic Case): 34.6g' are the masses of two records, every
other field shared. Every other qualified statement is never read, whether or not a plain statement stands beside it. When the
plain statements disagree the field is not read. Every statement not read for the part stays in unmapped and a note names it. IMU
statements are read together (each names sensors on the board), and only when every one of them can be read, so the list is never
incomplete; propeller statements give the widest range. A count is read only as the page states it and none is added to another:
'6x UARTs' is the UART count, and without it '3 general purpose serial ports' is (the serial ports a peripheral can take, as the
board-page parser reads the phrase); the page's '2 GPS ports' are not added to it. A motor's largest tabulated current stands in for
a missing maximum current, as on HTML pages, recorded as computed from the thrust tables. The module's own readings cap no figure: a
count line, and the voltage and the propeller a heading states, are read at any length, and a figure is never read from inside a
longer one ('120x40' is no '20x40'). A statement's value and a thrust table's cells are read by the readers every parser shares
(`normalise_record`, `html_tables.thrust_tables`).

GitBook puts a preamble line on every page ('For the complete documentation index, see llms.txt') and appends an 'Agent
Instructions' section; neither is the publisher's page and both are cut. Code blocks are not read. Nothing here touches the
network.
"""
from __future__ import annotations

import re
from html import escape, unescape
from typing import NamedTuple
from urllib.parse import urlsplit

from . import html_tables
from .normalise import canonical_key, category_fields, normalise_record, thrust_column

MARKDOWN_TYPES = frozenset({"text/markdown", "text/x-markdown"})

_PREAMBLE = re.compile(r"^\s*>.*\bllms\.txt\b", re.IGNORECASE)  # GitBook's first line, a block quote pointing at llms.txt
_AGENT = re.compile(r"^#[ \t]+Agent Instructions[ \t]*$", re.MULTILINE)
_FENCE = re.compile(r"^\s*(?:```|~~~)")
_LIQUID = re.compile(r"\{%.*?%\}", re.DOTALL)  # GitBook blocks: {% hint %}, {% tabs %}, {% embed %}; their text stays
_HTML_TABLE = re.compile(r"<table\b.*?</table\s*>", re.IGNORECASE | re.DOTALL)
_STASHED = re.compile(r"^\ue100(\d+)\ue101$")
_TAG = re.compile(r"<[^>]+>")
_ESCAPE = re.compile(r"\\([!-/:-@\[-`{-~])")  # a backslash before ASCII punctuation: GitBook writes '84.8 \* 44', '4.75\~5.25V'
_ESCAPED = re.compile("[\ue000-\ue07f]")
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_CODE = re.compile(r"`([^`]*)`")
_BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
_ITALIC = re.compile(r"(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\w*])")  # '16*16' and '84.8 * 44' are not emphasis
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$")
_ITEM = re.compile(r"^\s*(?:[*+-]|\d+[.)])\s+(.*)$")
_QUOTE = re.compile(r"^\s*>\s?")
_RULE = re.compile(r"^\s*(?:[-*_]\s*){3,}$")
_SEPARATOR_CELL = re.compile(r"^\s*:?-+:?\s*$")
_PAIR = re.compile(r"^(?P<k>[A-Za-z][^:：]{0,59}?)\s*[:：]\s*(?P<v>\S.*)$")

# count lines: the count (any number of digits, the whole number), an optional 'x' or dash, then what is counted
_COUNT = re.compile(r"^(?P<n>\d+)(?![\d.])\s*(?:[x×]\s*|-\s*)?(?P<what>[A-Za-z].*)$")
_UART_TOTAL = re.compile(r"^(?:hardware\s+)?(?:UARTs?|USARTs?)\b", re.IGNORECASE)
_SERIAL = re.compile(r"^(?:general[- ]purpose\s+)?serial\s+(?:ports?|interfaces?)\b", re.IGNORECASE)
_GPS_PORT = re.compile(r"^GPS\s+ports?\b", re.IGNORECASE)
_OUTPUTS = re.compile(r"^(?:PWM|DShot|motor|servo|ESC)(?:[ /]+(?:PWM|DShot|servo|motor|ESC))*\s+(?:outputs?|channels?)\b", re.IGNORECASE)
_CAN = re.compile(r"^CAN(?:[- ]?FD)?\s+(?:bus(?:es|ses)?|ports?|interfaces?)\b", re.IGNORECASE)
_COUNTED = (("uart_total", _UART_TOTAL), ("serial", _SERIAL), ("gps", _GPS_PORT), ("motor_outputs", _OUTPUTS), ("can_ports", _CAN))

# the voltage and the propeller a heading above a thrust table states: 'Thrust test: 16.8V 5.1x4.6x3', 'Thrust test: 100.8V 120x40'. No
# figure is capped and none starts or ends inside another number: a figure is bounded by what is no digit and no decimal point, so
# '1000V' is 1000 V and '120x40' is no '20x40', while a maker's letters may touch it ('P15x5', 'HQ5.1x4.6x3', '10x5E')
_VOLTS = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*V\b")
_PROP = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)(?![\d.])(?:\s*[x×*]\s*(\d+)(?![\d.]))?")

_ACCUMULATE = frozenset({"prop_range", "prop_max_only"})  # normalise_record keeps the widest range all propeller statements describe
_COMBINE = frozenset({"imus"})  # pages name one sensor per statement ('Accel/Gyro: ICM-42688-P', 'Accel/Gyro: BMI088'): read together

_BRACKETS = re.compile(r"\(([^()]*)\)")
# what in brackets qualifies nothing, a closed list: a unit ('Weight (g)', 'Internal Resistance (mΩ)', 'KV (rpm/V)'), a rating time
# ('Max Current (180s)'), a temperature ('(25°C)') or the axis order of a size ('Size (L x W x H)'); a single-letter unit only in its
# own case ('g', 'A', 'V', 'W', 'C'), so a size variant 'S', 'M' or 'L' is a qualifier. Every other word names a variant or a condition.
_UNIT_LETTERS = frozenset({"g", "m", "s", "h", "A", "V", "W", "N", "C", "%", "°", "Ω"})
_UNIT_WORDS = frozenset({
    "kg", "mg", "gram", "grams", "oz", "lb", "lbs", "mm", "cm", "in", "inch", "inches", "ft", "ma", "amp", "amps", "mv", "vdc", "vac", "kw", "mw",
    "mω", "kω", "ohm", "ohms", "mohm", "kv", "rpm", "rpm/v", "r/min", "mah", "ah", "wh", "kgf", "gf", "lbf", "g/w", "hz", "khz",
    "mhz", "ghz", "deg", "°c", "℃", "°f", "ms", "µs", "us", "sec", "min", "mm²", "mm2", "km/h", "m/s", "mph", "kb", "mb", "gb", "awg", "dbi",
    "dbm"})
# a rating time or a temperature; a time in seconds is a lower-case 's' (a single-letter unit counts only in its own case), so '(6S)' is a
# cell count, never six seconds
_RATING =re.compile(r"\d+(?:\.\d+)?\s*(?:s|[Ss]ecs?|[Ss]econds?|[Mm]ins?|[Mm]inutes?)|\d+(?:\.\d+)?\s*(?:°\s*[CcFf]|℃)")
_AXES = re.compile(r"[lwhd](?:\s*[x×*]\s*[lwhd]){1,2}(?:\s*(?:mm|cm|in))?", re.IGNORECASE)
# a qualifier that names a condition of the figure, never a variant of the part (a closed list): it opens with one of these words, what
# the figure includes or leaves out, how it was obtained, a limit, a share, a quantity or a part's role on the board ('with packaging',
# 'incl. cable', 'bare', 'approx.', 'max', 'per arm', 'pair', 'primary', 'internal')
_CONDITION_WORDS = frozenset({
    "with", "without", "w/", "w/o", "incl", "including", "included", "includes", "excl", "excluding", "excluded", "excludes", "not", "no", "bare",
    "naked", "only", "packed", "packaged", "packaging", "approx", "approximately", "about", "around", "ca", "typ", "typical", "nominal", "rated",
    "max", "maximum", "min", "minimum", "peak", "burst", "continuous", "cont", "average", "avg", "worst", "best", "theoretical", "measured",
    "tested", "estimated", "calculated", "hover", "idle", "at", "in", "on", "for", "from", "to", "under", "over", "up", "below",
    "above", "when", "per", "each", "single", "dual", "double", "triple", "pair", "set", "total", "net", "gross", "internal", "external",
    "onboard", "on-board", "built-in", "primary", "secondary", "tertiary", "main", "backup", "redundant", "optional", "default", "recommended"})
# ... or it holds a measurement figure (a voltage, a current, a power, a cell count, a frequency, a speed, a temperature, a time, a
# percentage, a count of pieces) or a battery chemistry ('@10V', '10A', '4S', '6S LiPo', '2.4GHz', '100%', '2 pcs', 'x2', 'LiPo')
_CONDITION_FIGURE = re.compile(r"@|\d\s*(?:v|vdc|a|w|s|[kmg]?hz|rpm|°|℃|%|pcs?|pieces?|x)(?![a-z\d])|\bx\s*\d|\b(?:lipo|li-?po|li-?ion|li-?hv|lifepo4|nimh)\b",
                               re.IGNORECASE)
# a qualifier names a variant only in the words a publisher uses for one (a closed list): a version mark ('v2', 'V1.5', 'Version 2', 'Gen 2',
# 'MK2'), a revision, version, type or model letter ('Rev 8', 'Rev A', 'Type B'), a size or grade word ('Mini', 'Pro', 'Lite V2'), or a name
# ending in a word for a build of the part ('Aluminum Case', 'Plastic Case', 'Standard Version', 'CAN Edition', 'Full Kit'). Any other
# qualifier, a sub-part ('FC', 'ESC'), a position ('front'), an interface ('SPI') or a model code alone ('F405'), makes no variant.
_VARIANT_NAME = re.compile(
    r"^(?:v|ver\.?|version|gen\.?|generation|mk)\s*\d[\w.]*$"
    r"|^(?:rev\.?|revision|version|type|model)\s+[a-z0-9][\w.-]*$"
    r"|^(?:mini|micro|nano|lite|pro|plus|standard|basic|ultra|analog|digital|hd)(?:\s+v?\d[\w.]*)?$"
    r"|^[\w.+-]+(?:\s+[\w.+-]+)*\s+(?:case|housing|shell|enclosure|version|edition|variant|model|type|kit)$", re.IGNORECASE)

Block = tuple[str, str | list[list[str]], str | None]  # (kind, text or rows or embedded HTML, the heading above it)


class Variant(NamedTuple):
    """What a page states for one variant of the part (`normalise_statements`): the fields read for it alone and, per field, the
    statements (key, value) it was read from, in page order."""

    fields: dict
    read_from: dict[str, list[tuple[str, str]]]


class Statements(NamedTuple):
    """What a page's statements give (`normalise_statements`)."""

    fields: dict
    unmapped: dict[str, str]
    notes: list[str]
    read_from: dict[str, list[tuple[str, str]]]  # field -> the statements (key, value) it was read from, in page order
    disputed: frozenset[str]  # fields not read because the page's statements of them disagree; nothing else fills them
    variants: dict[str, Variant]  # variant as printed -> its own fields, when the page states fields per variant; empty otherwise


class Count(NamedTuple):
    """One count read from count lines (`port_counts`), as the page states it."""

    n: int
    phrase: str  # the line's words the count was read from
    note: str


class MarkdownPage(NamedTuple):
    """What `parse_markdown_page` reads from one page."""

    fields: dict
    unmapped: dict[str, str]
    tables: list[dict]
    notes: list[str]
    computed: dict[str, tuple[list[str], str]]  # field -> (what it was derived from, how): recorded with derivation computed
    variants: dict[str, Variant]  # the page states these fields per variant: one record per variant (`fetch.ingest_variants`)


def is_markdown(content_type: str | None, *locations: str | None) -> bool:
    """A capture is Markdown when its content type says so (text/markdown), or when the content type is not HTML and its URL or saved
    path ends in '.md' (raw file hosts serve Markdown as text/plain). An HTML answer at a '.md' URL is HTML."""
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct in MARKDOWN_TYPES:
        return True
    if "html" in ct:
        return False
    return any(loc is not None and urlsplit(loc).path.lower().endswith(".md") for loc in locations)


def page_body(text: str) -> str:
    """The page as its publisher wrote it: GitBook's preamble line (a block quote pointing at llms.txt) and the 'Agent Instructions'
    section GitBook appends to every page are cut, with the horizontal rule before that section."""
    m = _AGENT.search(text)
    if m:
        text = text[: m.start()]
    lines = [ln for ln in text.splitlines() if not _PREAMBLE.match(ln)]
    while lines and (not lines[-1].strip() or _RULE.match(lines[-1])):
        lines.pop()
    return "\n".join(lines)


def _protect(s: str) -> str:
    return _ESCAPE.sub(lambda m: chr(0xE000 + ord(m.group(1))), s)


def _restore(s: str) -> str:
    return _ESCAPED.sub(lambda m: chr(ord(m.group(0)) - 0xE000), s)


def clean(text: str) -> str:
    """One line or cell of Markdown as plain text: images dropped; links, inline code, bold and italic reduced to their text; HTML tags
    dropped; entities decoded ('&#x20;'); backslash escapes resolved ('\\*' is a literal asterisk); whitespace collapsed."""
    s = _protect(text)
    s = _IMAGE.sub(" ", s)
    s = _LINK.sub(r"\1", s)
    s = _CODE.sub(r"\1", s)
    s = _BOLD.sub(r"\1", s)
    s = _ITALIC.sub(r"\1", s)
    s = _TAG.sub(" ", s)
    s = _restore(unescape(s))
    return re.sub(r"\s+", " ", s).strip()


def _split_row(line: str) -> list[str]:
    cells = re.split(r"(?<!\\)\|", line.strip())
    if cells and not cells[0].strip():
        cells = cells[1:]
    if cells and not cells[-1].strip():
        cells = cells[:-1]
    return cells


def _blocks(body: str) -> list[Block]:
    """The page body as blocks in page order: ('heading', text), ('line', text) for every list item, paragraph line and block-quote line,
    ('table', rows) for a Markdown table (header row first, separator rows dropped) and ('html', fragment) for an embedded HTML table;
    each block carries the last heading above it. Code blocks are skipped."""
    stashed: list[str] = []

    def stash(m: re.Match[str]) -> str:
        stashed.append(m.group(0))
        return f"\n\ue100{len(stashed) - 1}\ue101\n"

    body = _LIQUID.sub("\n", _HTML_TABLE.sub(stash, body))
    out: list[Block] = []
    heading: str | None = None
    rows: list[list[str]] = []
    fence = False

    def flush() -> None:
        if rows:
            out.append(("table", list(rows), heading))
            rows.clear()

    for raw in body.splitlines():
        if _FENCE.match(raw):
            flush()
            fence = not fence
            continue
        if fence:
            continue
        line = raw.strip()
        if line.startswith("|"):
            cells = _split_row(line)
            if cells and not all(_SEPARATOR_CELL.match(c) for c in cells):
                rows.append([clean(c) for c in cells])
            continue
        flush()
        m = _STASHED.match(line)
        if m:
            out.append(("html", stashed[int(m.group(1))], heading))
            continue
        if not line or _RULE.match(line):
            continue
        h = _HEADING.match(line)
        if h:
            heading = clean(h.group(1))
            out.append(("heading", heading, heading))
            continue
        item = _ITEM.match(line)
        text = clean(item.group(1) if item else _QUOTE.sub("", line))
        if text:
            out.append(("line", text, heading))
    flush()
    return out


def _pair(line: str) -> tuple[str, str] | None:
    m = _PAIR.match(line)
    if not m:
        return None
    k, v = m.group("k").strip(), m.group("v").strip()
    if "http" in k.lower() or "//" in k:  # a bare URL is not a key
        return None
    return k, v


def _row_pairs(cells: list[str]) -> list[tuple[str, str]]:
    """A table row as pairs, the rule `html_tables.spec_pairs` applies: two cells are one pair; four cells, none a percentage, are two."""
    if len(cells) == 2 and cells[0] and cells[1]:
        return [(cells[0], cells[1])]
    if len(cells) == 4 and all(cells) and not any(c.endswith("%") for c in cells):
        return [(cells[0], cells[1]), (cells[2], cells[3])]
    return []


def _statements(blocks: list[Block]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for kind, content, _heading in blocks:
        if kind == "line" and isinstance(content, str):
            p = _pair(content)
            if p:
                out.append(p)
        elif kind == "table" and isinstance(content, list):
            for cells in content:
                out += _row_pairs(cells)
        elif kind == "html" and isinstance(content, str):
            out += list(html_tables.spec_pairs(content).items())
    return out


def _join(old: str | None, new: str) -> str:
    return new if not old or old == new else f"{old} / {new}"


def statements(text: str) -> list[tuple[str, str]]:
    """Every 'Key: value' statement and table pair of the page, in page order; a key stated twice appears twice."""
    return _statements(_blocks(page_body(text)))


def spec_pairs_md(text: str) -> dict[str, str]:
    """The page's statements as a key → value dict, the shape `html_tables.spec_pairs` returns; a key stated twice keeps both values,
    joined with ' / '."""
    pairs: dict[str, str] = {}
    for k, v in statements(text):
        pairs[k] = _join(pairs.get(k), v)
    return pairs


def markdown_tables(text: str) -> list[list[list[str]]]:
    """The page's Markdown tables as rows of cell texts, the header row first; separator rows are not rows."""
    return [content for kind, content, _ in _blocks(page_body(text)) if kind == "table" and isinstance(content, list)]


def is_unit(text: str) -> bool:
    """Whether a key's bracket holds only what qualifies nothing: a unit of the closed list, a rating time, a temperature or the axis
    order of a size, optionally after 'in' ('in mm')."""
    t = re.sub(r"\s+", " ", text).strip()
    t = re.sub(r"^in (?=\S)", "", t, flags=re.IGNORECASE)
    return t in _UNIT_LETTERS or t.lower() in _UNIT_WORDS or bool(_RATING.fullmatch(t) or _AXES.fullmatch(t))


def key_qualifier(key: str) -> str | None:
    """What a key's brackets say beyond a unit: 'Weight (Plastic Case)' → 'Plastic Case', 'Weight (with packaging)' → 'with packaging',
    'Weight (Mini)' → 'Mini'; None for 'Weight', 'Weight (g)', 'Max Current (180s)' and 'Size (L x W x H)' (`is_unit`). A qualified
    statement speaks of a variant or a condition of the part, never of the part itself."""
    for m in _BRACKETS.finditer(key):
        q = re.sub(r"\s+", " ", m.group(1)).strip()
        if q and not is_unit(q):
            return q
    return None


def is_condition(qualifier: str) -> bool:
    """Whether a key's qualifier names a condition of the figure or a part's role, never a variant of the part: it opens with a word of
    the closed list (`_CONDITION_WORDS`: 'with packaging', 'incl. cable', 'w/o case', 'bare', 'approx.', 'max', 'per arm', 'worst case',
    'primary', 'internal'), or it holds a measurement figure or a battery chemistry ('@10V', '10A', '4S', '6S LiPo', '2.4GHz', '100%',
    '2 pcs', 'x2', 'LiPo')."""
    q = re.sub(r"\s+", " ", qualifier).strip().lower()
    if q.startswith(("w/", "@")):
        return True
    first = re.split(r"[\s,;:]+", q, maxsplit=1)[0].rstrip(".")
    return first in _CONDITION_WORDS or bool(_CONDITION_FIGURE.search(q))


def variant_of(key: str) -> str | None:
    """The variant a key names in brackets, as printed ('Weight (Aluminum Case)' → 'Aluminum Case'): only in the words a publisher uses
    for one (`_VARIANT_NAME`: 'v2', 'Rev 8', 'Mini', 'Pro', 'Aluminum Case', 'Standard Version') and never when it names a condition
    (`is_condition`: 'with case', 'worst case'). None for a plain key, a unit in brackets, a condition, and any other qualifier ('FC',
    'ESC', 'front', 'SPI', 'F405'): a qualifier that could be either makes no variant, so a page is never split into records it does not
    describe, and at worst a variant's figure stays unread."""
    q = key_qualifier(key)
    return q if q is not None and _VARIANT_NAME.match(q) and not is_condition(q) else None


def _agree(readings: list[dict]) -> dict | None:
    """The readings together when they agree on every field they share ('Mounting holes: 16x16mm, M3' and 'Mount pattern: 16x16'); None
    when two of them give one field different values."""
    merged: dict = {}
    for r in readings:
        for name, x in r.items():
            if name in merged and merged[name] != x:
                return None
            merged[name] = x
    return merged


def _listed(stmts: list[tuple[str, str, dict]] | list[tuple[str, str]]) -> str:
    return "; ".join(f"{s[0]}: {s[1]}" for s in stmts)


def _group_reading(gid: str, said: list[tuple[str, str, dict]], category: str) -> dict | None:
    """What statements of one field group give together, or None when they disagree: propeller statements the widest range they give,
    as normalise_record keeps it; IMU statements every sensor each names; any other group the readings when they agree (`_agree`)."""
    if gid == "prop":
        raw: dict[str, str] = {}
        for k, v, _ in said:
            raw[k] = _join(raw.get(k), v)
        return normalise_record(raw, category)[0]
    if gid in _COMBINE:
        return {"imus": [x for _, _, r in said for x in r.get("imus", [])]}
    return _agree([r for _, _, r in said])


def normalise_statements(stmts: list[tuple[str, str]], category: str) -> Statements:
    """Fields, unmapped statements, notes, the statements each field was read from and the variants, for statements in page order, every
    value through `normalise_record`. The reading rules: a field is read only from plain statements that agree, never by position on the
    page; plain statements that disagree leave the field unread. A statement qualified in brackets (`key_qualifier`) speaks of a variant
    or a condition, never of the part: 'Weight (with packaging): 999g' is no mass of the part. A field the page states per variant, two or
    more variants (`variant_of`) and no plain statement of it, is read for each variant from that variant's statements when they agree
    ('Weight (Aluminum Case): 59.3g' and 'Weight (Plastic Case): 34.6g' are the masses of two variants, `Statements.variants`); every
    field the page states per variant must name the same variants, otherwise none is read per variant. Every other qualified statement,
    a condition or a lone variant, alone or beside a plain statement, is never read. IMU statements are read together, each sensor as
    often as it is named, and only when every one of them can be read (one the normaliser cannot read would leave the list incomplete);
    propeller statements give the widest range; a statement naming a field the category's model does not have stays in unmapped ('IO
    Processor: STM32F103' is no flight controller's no-load current; a PDB reads only the maximum of 'Input voltage: 2S-12S'); a value the
    normaliser cannot read stays in unmapped. Every statement not read for the part, or read only in part, stays in unmapped and a note
    names it; a statement read for a variant is no figure of the part either and stays in unmapped (`fetch.ingest_capture` notes that
    the page states fields per variant, `fetch.ingest_variants` files each on its variant's record)."""
    allowed = category_fields(category)
    kept: dict[str, str] = {}

    def keep(k: str, v: str) -> None:
        kept[k] = _join(kept.get(k), v)

    groups: dict[str, list[tuple[str, str, dict]]] = {}  # field group -> readable statements (key, value, readings) in page order
    foreign: list[str] = []
    unread: list[str] = []
    incomplete: set[tuple[str, str | None]] = set()  # (IMU group, variant or None for the part) with a statement the normaliser cannot read
    for k, v in stmts:
        f = canonical_key(k, category)
        if f is None:
            keep(k, v)
            continue
        gid = "prop" if f in _ACCUMULATE else f
        out, rest = normalise_record({k: v}, category)
        for rk, rv in rest.items():  # what the fields cannot hold: a barometer's part name, a remark on an IMU, an unreadable value
            keep(rk, rv)
        if allowed is not None and set(out) - allowed:
            foreign.append(k)
            keep(k, v)
            out = {name: x for name, x in out.items() if name in allowed}
        if not out:
            if k not in foreign:
                unread.append(k)
                keep(k, v)
                if gid in _COMBINE:
                    name = variant_of(k)
                    if key_qualifier(k) is None or name is not None:
                        incomplete.add((gid, name.casefold() if name else None))
            continue
        groups.setdefault(gid, []).append((k, v, out))
    # the fields stated per variant: two or more variants and no plain statement of the field (a plain statement speaks of the part)
    labels: dict[str, str] = {}  # variant, case folded -> as first printed
    per_variant: dict[str, dict[str, list[tuple[str, str, dict]]]] = {}  # field group -> variant -> its statements
    for gid, group in groups.items():
        if any(key_qualifier(k) is None for k, _, _ in group):
            continue
        by_variant: dict[str, list[tuple[str, str, dict]]] = {}
        for s in group:
            name = variant_of(s[0])
            if name is not None:
                labels.setdefault(name.casefold(), name)
                by_variant.setdefault(name.casefold(), []).append(s)
        if len(by_variant) >= 2:
            per_variant[gid] = by_variant
    notes: list[str] = []
    if len({frozenset(b) for b in per_variant.values()}) > 1:  # fields stated for different sets of variants: none is read per variant
        notes.append("statements per variant name different variants, so no field is read per variant (kept in unmapped): "
                     + "; ".join(f"{gid} for {', '.join(labels[lk] for lk in b)}" for gid, b in per_variant.items()))
        per_variant = {}
    order = list(dict.fromkeys(lk for b in per_variant.values() for lk in b))  # the variants in page order
    own: dict[str, dict] = {lk: {} for lk in order}
    own_from: dict[str, dict[str, list[tuple[str, str]]]] = {lk: {} for lk in order}
    fields: dict = {}
    read_from: dict[str, list[tuple[str, str]]] = {}
    disputed: set[str] = set()
    set_aside: list[str] = []
    disagree: list[str] = []
    partial: list[str] = []  # IMU statements not read because another of them cannot be read
    for gid, group in groups.items():
        by_variant = per_variant.get(gid, {})
        for_variant = {(k, v) for said in by_variant.values() for k, v, _ in said}
        for k, v, _ in group:
            if key_qualifier(k) is not None:  # a variant or a condition of the part: never its own figure, so it stays in unmapped
                keep(k, v)
                if (k, v) not in for_variant:
                    set_aside.append(k)
        for lk, said in by_variant.items():
            if (gid, lk) in incomplete:
                partial.append(f"{gid} for {labels[lk]} ({_listed(said)})")
                continue
            got = _group_reading(gid, said, category)
            if got is None:
                disagree.append(f"{gid} for {labels[lk]} ({_listed(said)})")
                continue
            own[lk].update(got)
            for name in got:
                own_from[lk][name] = own_from[lk].get(name, []) + [(k, v) for k, v, _ in said]
        use = [s for s in group if key_qualifier(s[0]) is None]  # the plain statements speak of the part
        if not use:
            continue
        if (gid, None) in incomplete:
            for k, v, _ in use:
                keep(k, v)
            disputed |= {name for _, _, r in use for name in r}
            partial.append(f"{gid} ({_listed(use)})")
            continue
        reading = _group_reading(gid, use, category)  # None: the group's statements disagree
        clash = [name for name, x in (reading or {}).items() if name in fields and fields[name] != x]
        if clash:  # another field group gave one of these fields a different value: neither is read
            for name in clash:
                for k, v in read_from.pop(name, []):
                    keep(k, v)
                del fields[name]
                disputed.add(name)
            reading = None
        if reading is None:
            for k, v, _ in use:
                keep(k, v)
            disputed |= {name for _, _, r in use for name in r}
            disagree.append(f"{gid} ({_listed(use)})")
            continue
        fields.update(reading)
        for name in reading:
            read_from[name] = read_from.get(name, []) + [(k, v) for k, v, _ in use]
    for name in sorted({n for got in own.values() for n in got} & set(fields)):  # a field both of the part and of a variant: neither is read
        said = read_from.pop(name, []) + [s for lk in order for s in own_from[lk].pop(name, [])]
        del fields[name]
        for got in own.values():
            got.pop(name, None)
        disputed.add(name)
        disagree.append(f"{name} ({_listed(said)})")
    if set_aside:
        notes.append("statements qualified in brackets speak of a variant or a condition, not of the part: not read, kept in unmapped: " + ", ".join(dict.fromkeys(set_aside)))
    notes += [f"not read, the page's statements disagree (kept in unmapped): {d}" for d in disagree]
    notes += [f"not read, another statement of the sensors cannot be read, so the list would be incomplete (kept in unmapped): {p}" for p in partial]
    if foreign:
        notes.append(f"statements naming fields a {category} does not have, kept in unmapped: " + ", ".join(dict.fromkeys(foreign)))
    if unread:
        notes.append("values the normaliser cannot read, kept in unmapped: " + ", ".join(dict.fromkeys(unread)))
    unmapped = {k: kept[k] for k in dict.fromkeys(k for k, _ in stmts) if k in kept}
    variants = {labels[lk]: Variant(own[lk], own_from[lk]) for lk in order} if any(own.values()) else {}
    return Statements(fields, unmapped, notes, read_from, frozenset(disputed), variants)


def port_counts(lines: list[str]) -> tuple[dict[str, Count], list[str]]:
    """({field: Count}, notes) from count lines, every count as the page states it and none added to another. 'n UARTs' is the UART
    count; without it, 'n serial ports' or 'n general purpose serial ports' is, the serial ports a peripheral can take, as
    `firmware_targets.board_page_facts` reads the same phrases on the board pages; the page's GPS ports are never added to them, and the
    note says so. 'n PWM servo outputs' (or PWM, DShot, motor, ESC outputs) is `motor_outputs`; 'n CAN buses' is `can_ports`. A kind
    stated on several lines is counted only when the lines agree; otherwise a note names them and nothing is counted from them."""
    found: dict[str, list[tuple[int, str]]] = {}
    for line in lines:
        m = _COUNT.match(line)
        if not m:
            continue
        for kind, rx in _COUNTED:
            mm = rx.match(m.group("what"))
            if mm:
                found.setdefault(kind, []).append((int(m.group("n")), (line[: m.start("what")] + mm.group(0)).strip()))
                break
    notes: list[str] = []
    one: dict[str, tuple[int, str]] = {}
    for kind, entries in found.items():
        if len({n for n, _ in entries}) == 1:
            one[kind] = entries[0]
        else:
            notes.append("count lines that disagree, nothing counted from them: " + "; ".join(f"'{p}'" for _, p in entries))
    out: dict[str, Count] = {}
    if "uart_total" in one:
        n, phrase = one["uart_total"]
        out["uarts"] = Count(n, phrase, f"uarts {n} from '{phrase}'")
    elif "uart_total" not in found and "serial" in one:
        n, phrase = one["serial"]
        gps = f" (the page's '{one['gps'][1]}' not added: a count is read as stated, never added to another)" if "gps" in one else ""
        out["uarts"] = Count(n, phrase, f"uarts {n} from '{phrase}'{gps}")
    for field in ("motor_outputs", "can_ports"):
        if field in one:
            n, phrase = one[field]
            out[field] = Count(n, phrase, f"{field} {n} from '{phrase}'")
    return out, notes


def heading_setting(heading: str | None) -> tuple[float | None, tuple[float, float, int | None] | None]:
    """(voltage, (diameter, pitch, blades or None)) a heading above a thrust table states, each as written at any size, None where it
    states none: 'Thrust test: 16.8V 5.1x4.6x3' → (16.8, (5.1, 4.6, 3)); 'Thrust test: 100.8V 120x40' → (100.8, (120.0, 40.0, None));
    '1000V 30x10' → (1000.0, (30.0, 10.0, None)). A figure is never read from inside a longer number ('120x40' is no '20x40')."""
    if not heading:
        return None, None
    v = _VOLTS.search(heading)
    p = _PROP.search(heading)
    prop = (float(p.group(1)), float(p.group(2)), int(p.group(3)) if p.group(3) else None) if p else None
    return (float(v.group(1)) if v else None), prop


def _section_row(heading: str | None) -> str | None:
    """The voltage and the propeller a heading states ('Thrust test: 16.8V 5.1x4.6x3' → '16.8V 5.1x4.6x3 propeller'), as the single-cell
    section row `html_tables.thrust_tables` reads. The size is named a propeller, as `heading_setting` reads it over a thrust table: the
    HTML parser reads a bare 'DxP' ('100.8V 120x40') as a propeller only beside that word, so a motor's stator or a box size on an HTML
    page is never taken for one. None when the heading states neither."""
    if not heading:
        return None
    parts = []
    v = _VOLTS.search(heading)
    if v:
        parts.append(f"{v.group(1)}V")
    p = _PROP.search(heading)
    if p:
        parts.append(re.sub(r"\s+", "", p.group(0)) + " propeller")
    return " ".join(parts) or None


def _table_html(rows: list[list[str]], heading: str | None) -> str:
    """A Markdown table as the HTML table it denotes, the heading above it first and its voltage and propeller as a section row."""
    section = _section_row(heading)
    body = [rows[0]] + ([[section]] if section else []) + rows[1:]
    head = f"<h3>{escape(heading)}</h3>" if heading else ""
    return head + "<table>" + "".join("<tr>" + "".join(f"<td>{escape(c)}</td>" for c in r) + "</tr>" for r in body) + "</table>"


def _thrust_tables(blocks: list[Block]) -> list[dict]:
    """The page's thrust tables through `html_tables.thrust_tables`. A Markdown table without a propeller column takes its propeller
    from the heading above it as `heading_setting` reads it, at any size; the section row alone would pass through the HTML parser's
    propeller reading, which this module does not set. A propeller column is read by the HTML parser, as on an HTML page."""
    out: list[dict] = []
    for kind, content, heading in blocks:
        if kind == "table" and isinstance(content, list) and content and any(thrust_column(h) == "thrust_g" for h in content[0]):
            tables = html_tables.thrust_tables(_table_html(content, heading))
            _, prop = heading_setting(heading)
            if prop is not None and not any(thrust_column(h) == "prop" for h in content[0]):
                for t in tables:
                    t["prop_diameter_in"], t["prop_pitch_in"] = prop[0], prop[1]
                    if prop[2] is not None:
                        t["prop_blades"] = prop[2]
            out += tables
        elif kind == "html" and isinstance(content, str) and re.search(r"thrust", content, re.IGNORECASE):
            out += html_tables.thrust_tables((f"<h3>{escape(heading)}</h3>" if heading else "") + content)
    return out


def parse_markdown_page(text: str, category: str, brand: str, mpn: str, name: str | None = None) -> MarkdownPage:
    """Typed fields, unmapped statements, thrust tables, notes, computed fields and variants for one Markdown page: what
    `html_tables.parse_component_page` gives for an HTML page, read by the rules of `normalise_statements` and `port_counts`. A count the
    page states fills a field no statement gives, and where a statement gives the field the two must agree or neither is read; nothing
    fills a field whose statements disagree. A count line speaks of the part, as a plain statement does: a field it states is not read
    per variant. A motor's largest tabulated current stands in for a missing maximum current, as for HTML pages, and is the one value
    recorded as computed (from the thrust tables); never where a variant states its own. The notes name the phrase every count was read
    from and every statement kept aside."""
    blocks = _blocks(page_body(text))
    st = normalise_statements(_statements(blocks), category)
    fields, unmapped, notes = st.fields, st.unmapped, list(st.notes)
    variants = dict(st.variants)
    computed: dict[str, tuple[list[str], str]] = {}
    allowed = category_fields(category)
    lines = [content for kind, content, _ in blocks if kind == "line" and isinstance(content, str)]
    counts, count_notes = port_counts(lines)
    notes += count_notes
    for field, c in counts.items():
        if allowed is not None and field not in allowed:
            continue
        if any(field in var.fields for var in variants.values()):  # the count speaks of the part: the field is not read per variant
            said = [s for var in variants.values() for s in var.read_from.get(field, [])]
            notes.append(f"{field} not read per variant, the count line '{c.phrase}' states it for the part (kept in unmapped): {_listed(said)}")
            variants = {label: Variant({f: x for f, x in var.fields.items() if f != field}, {f: s for f, s in var.read_from.items() if f != field})
                        for label, var in variants.items()}
        if field in st.disputed:
            notes.append(f"{c.note}: not used, the page's statements of {field} disagree")
        elif field not in fields:
            fields[field] = c.n
            notes.append(c.note)
        elif fields[field] != c.n:  # two statements of the page disagree: neither is read
            for k, v in st.read_from.get(field, []):
                unmapped[k] = _join(unmapped.get(k), v)
            del fields[field]
            notes.append(f"not read, the page's statements disagree (kept in unmapped): {field} ({_listed(st.read_from.get(field, []))}; '{c.phrase}')")
    if not any(var.fields for var in variants.values()):
        variants = {}
    tables = _thrust_tables(blocks) if category == "motor" else []
    if (category == "motor" and tables and "max_current_a" not in fields and "max_current_a" not in st.disputed
            and not any("max_current_a" in var.fields for var in variants.values())):
        cur = [p["current_a"] for t in tables for p in t["points"] if "current_a" in p]
        if cur:
            fields["max_current_a"] = max(cur)
            note = f"max_current_a {max(cur):g} computed: the largest current in the page's thrust tables; the page states no maximum current"
            notes.append(note)
            computed["max_current_a"] = (["thrust_tables"], note)
    return MarkdownPage(fields, unmapped, tables, notes, computed, variants)
