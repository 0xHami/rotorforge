"""Tarot (tarotrc.com), package pub-tarot: the site of 温州飞越航空科技有限公司, the maker of the TAROT multirotor frames, throwers,
gimbals and motors, on IIS 7.5 and ASP.NET 4.0 over plain HTTP (port 443 does not answer). Terms: none published (the English home
page's menu and footer carry no terms of use, privacy policy or licence; read 2026-11-09), robots.txt answers 404 (no file, so every
path is allowed), licence unknown (the footer's '版权所有' reserves rights and grants none). The register row holds the evidence.

The address without a language (`/`) answers 500 to a client that names none (an unhandled exception in the home page's code), so
every address here carries `Lang=en`, as the site's own links do. Discovery reads category listings (`/Product/?Lang=en&CategoryId=<id>`,
20 product cards a page). The pager is an ASP.NET postback (`javascript:__doPostBack`), which a GET client does not follow, so each
category is seeded with its first page under the site's seven orderings (the default and the sort menu's six: hits, price and
publish date, each ascending and descending); a product that none of them shows is not discovered. Seeded categories: Multi-copter
Frame (whole frames) and Drone App Expansion (the throwers). `index_entries` files each card under the canonical address of its
English page (`/Product/Detail.aspx?Lang=en&Id=<guid>`) with the card's title, the listing's category as the product type, and the
category and MPN the rules below make; a page in another language is the same product and no product URL here.

Naming, on Tarot's own texts only: a product name that does not name Tarot names no part (the site also sells other makers' parts
under its own TL stock codes, and a seller's page is no source for another maker's part); a name with 'thrower' or 'dropper' is a
release ('quick release' names prop adapters and landing gear, not a payload release); a product of the site's 'Multi-copter Frame'
category is a frame unless its name makes it an octorotor (quad and hexa only), a complete aircraft or a bundle ('Ready to fly',
'RTF', 'combo', 'kit', 'set', a frame 'With special battery'); everything else names no part. The MPN is the stock code that ends
the product name (TL6X001, M690B, H720B), upper-cased; a name that ends otherwise, or in a quantity ('5KG'), gives none. A product
page whose frontier entry lacks a name is named from its own 'Product：' and 'Category：' lines.

What a product page publishes and what `parse_specs` reads: the description block (`div#detail`) holds the specification lines,
'Key: value' between `<br>` tags or one to a paragraph, often with a leading '·'. The adapter splits the block into lines, keeps
those under a 'Specifications' or 'Parameters' heading (the 'Related accessories reference number' and 'Relation item' lists name
other parts, 'Rotor specifications: Tarot T-series 1855 ... TL2848' among them), and hands them to the engine's HTML parser. Then:
a mass printed in kilograms is read in grams ('Net weight: 2.0KG' is 2000 g); a field the category's schema has no place for goes
back to the unmapped pairs; a frame's arms come from the rotor count its name states ('Hexarotor': six rotors, one to an arm;
computed, the word in the notes), its wheelbase only from a value printed in mm and its largest propeller only from one printed in
inches, its maximum take-off weight from the 'Max takeoff weight' line; a frame whose motor-to-motor distance exceeds the frame
diameter it also prints is held with both figures (the T960 page prints 9600MM beside a 1000MM frame diameter); a release's rated
load is the one kg figure of its name ('Large Load 20KG'), and a release whose name names several stages or throws is held, since
its figure may be their sum. A record without a field the category's schema requires is held with the reason."""
from __future__ import annotations

import html as htmllib
import re
from collections.abc import Iterable
from urllib.parse import parse_qsl, urljoin, urlsplit

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX, ingest_capture
from rotorforge_engine.catalog.ingest.html_tables import spec_pairs
from rotorforge_engine.catalog.ingest.normalise import canonical_key, prop_inches
from rotorforge_engine.schema.components import CATEGORY_MODEL, Category
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, _named_by, page_text

SITE = "http://www.tarotrc.com/"
FRAME_TYPE = "Multi-copter Frame"  # the site's category of whole frames: a product page's 'Category：' line, a listing's heading
RELEASE_TYPE = "Drone App Expansion"  # the site's category of the throwers (and other mission devices)
CATEGORY_IDS = {FRAME_TYPE: "5a531110-420e-421e-b99c-10265983987d", RELEASE_TYPE: "e8c7012f-c290-4794-bdcc-d4a06fa62338"}
# the listing's default order and the six of its sort menu ('Click', 'Price', 'Publish', each up and down), as the menu links them
ORDERINGS: tuple[tuple[str, str] | None, ...] = (None, ("Hits", "Ascending"), ("Hits", "Descending"), ("PriceNumber_en", "Ascending"),
                                                 ("PriceNumber_en", "Descending"), ("PublishDate", "Ascending"), ("PublishDate", "Descending"))
NO_DETAIL = "the page carries no description block (div#detail), where Tarot prints a product's specification lines"

_GUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
PRODUCT_URL = rf"^http://(?:www\.)?tarotrc\.com/Product/Detail\.aspx\?Lang=en&Id={_GUID}$"

_LISTING_TYPE = re.compile(r'<div class="body clearfix">\s*([^<]+?)\s*<div id="sort-menu"', re.S)
_CARD_TEXT = re.compile(r'<a\s+class="text"\s+href="([^"]+)"[^>]*>(.*?)</a>', re.S | re.I)
_INFO = re.compile(r"<p><b>(Product|Category)：</b>(.*?)</p>", re.S)
_DETAIL = re.compile(r'<div id="detail">(.*?)</div>\s*</td>', re.S)
_BREAKS = re.compile(r"<br\s*/?>|</?(?:p|li|div|ul|ol|tr|td|table|h[1-6])\b[^>]*>", re.I)
_BULLETS = "·•●▪◦*-–— \u00a0"  # bullets, dashes, spaces and the no-break space a line may open with
_HEADING = re.compile(r"^([^:：]{1,100}?)\s*[:：]$")  # a line that ends in a colon and holds no other: a heading, not a pair
SPEC_HEADINGS = frozenset({"specifications", "specification", "product specifications", "product specification", "parameters", "parameter",
                           "product parameters", "product parameter", "technical parameters", "technical specifications"})

_RELEASE = re.compile(r"\b(?:thrower|dropper)s?\b", re.I)
_OCTO = re.compile(r"\boct[oa]?-?(?:copter|rotor)s?\b", re.I)
_NOT_A_FRAME = re.compile(r"\b(?:rtf|ready to fly|combo|kit|set|special battery)\b", re.I)  # a whole aircraft, or a frame sold with its battery
_QUAD = re.compile(r"\bquad-?(?:copter|rotor)s?\b", re.I)
_HEXA = re.compile(r"\bhexa?-?(?:copter|rotor)s?\b", re.I)
_SITE_SUFFIX = re.compile(r"\s+-\s+[^\x00-\x7f]+\s*$")  # ' - 温州飞越航空科技有限公司', the site's name on the end of a <title>
_CODE = re.compile(r"^(?=[A-Za-z0-9-]*\d)(?=[A-Za-z0-9-]*[A-Za-z])[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*$")
_QUANTITY = re.compile(r"^\d+(?:\.\d+)?(?:kg|g|mm|cm|m|v|a|w|mah|s|kv|mhz|ghz|in|inch|min)$", re.I)
_MASS = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|g)\b", re.I)
_MM = re.compile(r"(\d+(?:\.\d+)?)\s*mm\b", re.I)
_MTOW = re.compile(r"^max(?:imum)?\.?\s*take[\s-]?off\s+weight\s*[:：]\s*(.+)$", re.I)
_LOAD = re.compile(r"(\d+(?:\.\d+)?)\s*kg\b", re.I)
_STAGES = re.compile(r"\b(?:\d+|two|three|four|five|six|double|dual|multi)[\s-]*(?:stages?|throws?)\b", re.I)


def listing_url(category_id: str, ordering: tuple[str, str] | None = None) -> str:
    """The first page of a category listing in English, in the site's default order or one of its sort menu's."""
    url = f"{SITE}Product/?Lang=en&CategoryId={category_id}"
    return url + (f"&Ordering={ordering[0]}&OrderingType={ordering[1]}" if ordering else "")


SEEDS = tuple(listing_url(cid, o) for cid in CATEGORY_IDS.values() for o in ORDERINGS)


def product_url(href: str, base: str = SITE) -> str | None:
    """The canonical address of the English product page an href names ('/Product/Detail.aspx?Lang=en&amp;Id=<id>', its query in
    either order, the bare host or www), or None: a page in another language (Lang=zh and the rest) or anything else."""
    u = urlsplit(urljoin(base, htmllib.unescape(href.strip())))
    if (u.hostname or "").removeprefix("www.") != "tarotrc.com" or u.path.lower() != "/product/detail.aspx":
        return None
    query = {k.lower(): v for k, v in parse_qsl(u.query)}
    guid = query.get("id", "").lower()
    if query.get("lang", "").lower() != "en" or not re.fullmatch(_GUID, guid):
        return None
    return f"{SITE}Product/Detail.aspx?Lang=en&Id={guid}"


def page_info(html: str) -> dict[str, str]:
    """The product page's own 'Product：' and 'Category：' lines: the product's name and the site's category for it."""
    out: dict[str, str] = {}
    for label, value in _INFO.findall(html):
        text = page_text(value)
        if text:
            out.setdefault(label, text)
    return out


def detail_html(html: str) -> str | None:
    """The product's description block (`div#detail`), where the specification lines are; None when the page has none."""
    m = _DETAIL.search(html)
    return m.group(1) if m else None


def text_lines(fragment: str) -> list[str]:
    """The block's text, one entry per line as the page breaks it (`<br>`, paragraphs, list items), tags dropped, entities decoded,
    whitespace collapsed and a leading bullet ('·') removed."""
    lines: list[str] = []
    for chunk in _BREAKS.split(fragment):
        text = (page_text(chunk) or "").lstrip(_BULLETS).strip()
        if text:
            lines.append(text)
    return lines


def spec_lines(lines: Iterable[str]) -> list[str]:
    """The lines under a 'Specifications' or 'Parameters' heading, up to the next heading ('Relation item :', 'Packing List:')."""
    out: list[str] = []
    inside = False
    for line in lines:
        m = _HEADING.match(line)
        if m:
            inside = m.group(1).strip().lower() in SPEC_HEADINGS
            continue
        if inside:
            out.append(line)
    return out


def mass_figure(value: str) -> tuple[float, str] | None:
    """(grams, the printed unit) of the first mass a value states with its unit: '2.0KG' -> (2000, 'kg'), '1050G' -> (1050, 'g'); None
    without one."""
    m = _MASS.search(value)
    if not m:
        return None
    n, unit = float(m.group(1)), m.group(2).lower()
    return (round(n * 1000.0, 3) if unit == "kg" else n), unit


def grams_of(value: str) -> float | None:
    """The first mass a value states with its unit, in grams: '2.0KG' -> 2000, '1050G' -> 1050, '9 KG.' -> 9000; None without one."""
    fig = mass_figure(value)
    return fig[0] if fig else None


def mm_of(value: str) -> float | None:
    """The first length a value states in millimetres ('1000MM' -> 1000); None when it states none in mm."""
    m = _MM.search(value)
    return float(m.group(1)) if m else None


def rotor_count(name: str | None) -> tuple[int, str] | None:
    """(4 or 6, the word) when the name states one rotor count ('Quadrotor', 'Hexacopter', 'Hexarotor'); None for neither or both."""
    q, h = _QUAD.search(name or ""), _HEXA.search(name or "")
    if q and not h:
        return 4, q.group(0)
    if h and not q:
        return 6, h.group(0)
    return None


def model_required(category: str) -> list[str]:
    """Spec fields the category's schema model requires (no default): a candidate without one is refused by `parse_component`."""
    model = CATEGORY_MODEL[Category(category)]
    return [n for n, f in model.model_fields.items() if f.is_required() and n not in ("id", "category", "brand", "mpn", "name")]


def _quote(key: str, value: str) -> str:
    return f"'{key}: {value}'"


class TarotAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """The category Tarot's own texts give: the product name (a listing card's title, a page's 'Product：' line or its <title>) and
        the site's category for it ('Multi-copter Frame'). Assumes nothing from the URL, which carries a page id only."""
        name = title or ""
        if "tarot" not in re.findall(r"[a-z0-9]+", name.lower()):
            return None  # another maker's part under a TL stock code, or a name that names no maker
        if _RELEASE.search(name):
            return "release"
        if (product_type or "").strip().lower() == FRAME_TYPE.lower() and not _OCTO.search(name) and not _NOT_A_FRAME.search(name):
            return "frame"
        return None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """The stock code that ends the product name, upper-cased ('... X6 TL6X001' -> TL6X001); the site's name after a <title> is
        dropped first. Tarot publishes no SKU and its URLs carry a page id, so `sku` and `handle` give nothing."""
        if not title:
            return None
        name = _SITE_SUFFIX.sub("", title).strip()
        last = re.split(r"[\s/\\]+", name)[-1] if name else ""
        return last.upper() if _CODE.match(last) and not _QUANTITY.match(last) else None

    def index_entries(self, body: str, seed: str, base: str | None = None) -> list[tuple[str, dict]]:
        """Every product card of a category listing, under its English page's canonical address, with the card's title, the listing's
        category as the product type, and the category and MPN the rules make. Relative links resolve against `base`, the URL that served the page (the seed when None: the page was not redirected); the seed names the page."""
        m = _LISTING_TYPE.search(body)
        product_type = page_text(m.group(1)) if m else None
        seen: dict[str, dict] = {}
        for href, inner in _CARD_TEXT.findall(body):
            url, title = product_url(href, base or seed), page_text(inner)
            if url is None or url in seen or not title:
                continue
            seen[url] = {"title": title, "product_type": product_type, "category": self.category_of(url, product_type, title), "mpn": self.mpn_of(title)}
        return list(seen.items())

    def name_from_page(self, html: str, url: str) -> dict:
        """The page's own 'Product：' and 'Category：' lines name the part, through `category_of` and `mpn_of`; a page without a
        'Product：' line falls back to the shared reading of its titles."""
        info = page_info(html)
        title, product_type = info.get("Product"), info.get("Category")
        if not title:
            return super().name_from_page(html, url)
        category, mpn = self.category_of(url, product_type, title), self.mpn_of(title)
        named_by: dict[str, str] = {}
        if category:
            named_by["category"] = _named_by(category, ("Product line", "Category line", "URL"), (title, product_type, url),
                                             lambda t, pt, u: self.category_of(u, pt, t))
        if mpn:
            named_by["mpn"] = "Product line"
        return {"title": title, "category": category, "mpn": mpn, "named_by": named_by, "held": None}

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """The specification lines of the page's description block through the engine's HTML parser, then the readings in the module
        docstring. Assumes a product page of the site's ASP.NET template (a 'Product：' line, a `div#detail`). Held (a `held:` note)
        when the block is absent, a field the category's schema requires is missing, or the page contradicts itself."""
        html = content.decode("utf-8", "replace")
        detail = detail_html(html)
        product = page_info(html).get("Product") or name
        lines = text_lines(detail) if detail is not None else []
        markup = "".join(f"<p>{htmllib.escape(line)}</p>" for line in spec_lines(lines))
        rec = ingest_capture(cap, markup.encode("utf-8"), category, self.brand or self.publisher, mpn, self.publisher, self.publisher_class,
                             self.licence, name)
        if detail is None:
            rec.notes.append(HELD_PREFIX + NO_DETAIL)
            return rec
        pairs = spec_pairs(markup) if markup else {}
        holds: list[str] = []
        explained: set[str] = set()  # required fields a hold below already accounts for
        self._schema_fields_only(rec, pairs, category)
        self._mass(rec, pairs, category, holds)
        if category == "frame":
            self._frame_readings(rec, pairs, lines, product, holds, explained)
        elif category == "release":
            self._release_readings(rec, product, holds, explained)
        missing = [f for f in model_required(category) if f not in rec.fields and f not in explained]
        if missing:
            holds.insert(0, f"the page prints no {', '.join(missing)}, which the {category} schema requires")
        if holds:
            rec.notes.append(HELD_PREFIX + "; ".join(holds))
        return rec

    @staticmethod
    def _schema_fields_only(rec: CandidateRecord, pairs: dict[str, str], category: str) -> None:
        """A field the category's schema has no place for ('Maximum power consumption' read as max_power_w on a frame, an operating
        voltage read as a cell count on a release) leaves the record; its printed pair goes back to the unmapped ones."""
        model = CATEGORY_MODEL[Category(category)].model_fields
        stray = [f for f in rec.fields if f not in model]
        for f in stray:
            rec.fields.pop(f)
            rec.field_derivation.pop(f, None)
        if not stray:
            return
        back = {k: v for k, v in pairs.items() if canonical_key(k, category) is not None and canonical_key(k, category) not in rec.fields}
        rec.unmapped.update(back)
        rec.notes.append(f"not filed, the {category} schema has no field for them: " + ", ".join(_quote(k, v) for k, v in back.items()))

    @staticmethod
    def _mass(rec: CandidateRecord, pairs: dict[str, str], category: str, holds: list[str]) -> None:
        """The weight in its printed unit: 'Net weight: 2.0KG' is 2000 g, whatever figure the normaliser took from it (the bare number,
        2.0, on a normaliser that reads no unit). Two weights that differ hold the record."""
        rows = [(k, v) for k, v in pairs.items() if canonical_key(k, category) == "mass_g"]
        read = [(k, v, mass_figure(v)) for k, v in rows]
        if len({fig[0] for _, _, fig in read if fig is not None}) > 1:
            rec.fields.pop("mass_g", None)
            holds.append("the page prints different weights: " + ", ".join(_quote(k, v) for k, v in rows))
            return
        for k, v, fig in read:
            if fig is not None and (rec.fields.get("mass_g") != fig[0] or fig[1] != "g"):
                rec.fields["mass_g"] = fig[0]
                rec.notes.append(f"mass_g {fig[0]:g} from {_quote(k, v)}, read in its printed unit")

    @staticmethod
    def _frame_readings(rec: CandidateRecord, pairs: dict[str, str], lines: list[str], product: str | None, holds: list[str], explained: set[str]) -> None:
        """Arms from the name's rotor count; wheelbase in mm and the largest propeller in inches as printed, else not filed; the
        frame diameter cross-check; the maximum take-off weight."""
        count = rotor_count(product)
        if count:
            n, word = count
            rec.fields["arms"] = n
            rec.field_derivation["arms"] = Derivation.COMPUTED
            rec.notes.append(f"arms {n} from the product name '{product}' ('{word}': {n} rotors, one to an arm)")
        for field, unit, ok in (("wheelbase_mm", "mm", lambda v, x: mm_of(v) == x), ("max_prop_in", "inches", lambda v, x: prop_inches(v) == [x])):
            rows = [(k, v) for k, v in pairs.items() if canonical_key(k, "frame") == field]
            if field in rec.fields and not all(ok(v, rec.fields[field]) for _, v in rows):
                rec.fields.pop(field)
                rec.unmapped.update(dict(rows))
                explained.add(field)
                holds.append(f"{field} not filed: {', '.join(_quote(k, v) for k, v in rows)} states no single figure in {unit}")
        diameter = next(((k, v) for k, v in pairs.items() if re.sub(r"\s+", " ", k.strip().lower()) == "frame diameter"), None)
        if "wheelbase_mm" in rec.fields and diameter is not None:
            d = mm_of(diameter[1])
            if d is not None and rec.fields["wheelbase_mm"] > d:
                row = next((k, v) for k, v in pairs.items() if canonical_key(k, "frame") == "wheelbase_mm")
                rec.fields.pop("wheelbase_mm")
                rec.unmapped[row[0]] = row[1]
                explained.add("wheelbase_mm")
                holds.append(f"its motor-to-motor distance {_quote(*row)} exceeds its {_quote(*diameter)}; the page contradicts itself and "
                             "neither figure is filed")
        mtow = [(line, grams_of(m.group(1))) for line in lines if (m := _MTOW.match(line))]
        values = {g for _, g in mtow if g is not None}
        if len(values) == 1:
            g = values.pop()
            rec.fields["max_takeoff_mass_g"] = g
            rec.notes.append(f"max_takeoff_mass_g {g:g} from '{next(line for line, x in mtow if x == g)}'")

    @staticmethod
    def _release_readings(rec: CandidateRecord, product: str | None, holds: list[str], explained: set[str]) -> None:
        """The rated load is the one kg figure of the product name ('Large Load 20KG'); a name that names several stages or throws
        holds the record: its figure may be their sum and no load per release is printed."""
        if not product:
            return
        stages = _STAGES.search(product)
        if stages:
            explained.add("rated_load_kg")
            holds.append(f"the product name '{product}' names several stages or throws ('{stages.group(0)}'): its load figure may be their sum, "
                         "and no load per release is printed")
            return
        loads = {float(x) for x in _LOAD.findall(product)}
        if len(loads) == 1:
            kg = loads.pop()
            rec.fields["rated_load_kg"] = kg
            phrase = next((s.strip() for s in re.split(r"[/\\]", product) if _LOAD.search(s)), product)
            rec.notes.append(f"rated_load_kg {kg:g} from the product name '{product}' ('{phrase}')")


TAROT = register(TarotAdapter(
    name="tarot", hosts=("tarotrc.com",), publisher="Tarot", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=SEEDS, product_url_patterns=(PRODUCT_URL,), brand="Tarot", status="built",
    extra={"category_ids": dict(CATEGORY_IDS), "orderings": [o for o in ORDERINGS if o],
           "pager": "ASP.NET postback (javascript:__doPostBack): not followed by a GET client; each category is seeded under seven orderings",
           "language": "English pages (Lang=en); the address without a language answers 500"},
    note="ASP.NET site over plain HTTP; terms: none published (the English home page's menu and footer carry no terms, privacy policy "
         "or licence; licence unknown), robots.txt 404 (register 2026-11-09). Category listings under the site's seven orderings (the pager is "
         "a postback); product pages /Product/Detail.aspx?Lang=en&Id=<guid>. The parser reads the description block's lines under a "
         "'Specifications' or 'Parameters' heading; the adapter reads a mass in kg as grams, a frame's arms from the rotor count its name "
         "states (computed), its maximum take-off weight, and a release's rated load from its name ('Large Load 20KG'). Frames and throwers "
         "only; a name that does not name Tarot names no part. The T960 page is held: it prints no propeller size and a 9600MM "
         "motor-to-motor distance beside a 1000MM frame diameter"))

ADAPTERS = (TAROT,)
