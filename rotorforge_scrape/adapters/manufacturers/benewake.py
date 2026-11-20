"""Benewake (en.benewake.com), package pub-benewake: the English site of Benewake (Beijing) Co., Ltd., maker of single-point LiDAR
rangefinders (TF-Luna, TFmini-S, TF02-Pro, TF03 ...) and of 2D and 3D scanning LiDARs. Server-rendered HTML pages of a Chinese CMS
(Tengine server); product pages are /<Model>/index.html (/TFLuna/index.html) or /<slug> (/tf-nova). Terms: none published, the
footer's legal links are 'Website map', 'Privacy Terms' and 'Warranty terms', and 'Privacy Terms' is the 'Privacy Policy of
Benewake', which covers personal information only and is silent on automated access; licence: none published (the footer's
'Benewake (Beijing) Co., Ltd. All Rights Reserved.' only), so unknown; robots.txt allows everything (register row read 2026-11-09).

What a page publishes: every page carries the same server-rendered product menu, one card per product (`div.pro2_ci`) under a
family heading ('Single-point..', '2D Series..', '3D Series..') and a group heading ('Short Distance Series Product Model'), each
card a list of labelled rows (`<div class="pro3_item">Weight<span>50 g</span></div>`): Dimensions (L*W*H), Interface, Protection
Level, Range, Frame Rate, Power Consumption, Weight. A product page's own body is marketing copy whose figures are unlabelled
('≤ 5 g' beside a sentence on lightness) or belong to another variant (TF03: 'a custom version without an outer shell that is
lighter (10 g)'), and its JSON-LD is not this adapter's input either: on the TFmini-S page it is not valid JSON and gives a
'weight' of 11 GRM beside its own 'Weight: 5 g', where the card prints '5 ± 0.3 g'. So the adapter takes its values from one
thing: the menu card that links the page itself (by the page's URL or its canonical link). The engine's normaliser reads that
card's Weight (mass_g) and Dimensions (dims); the adapter reads, from the same card, a sensor's kind (rangefinder: the card sits
under 'Single-point..', a LiDAR that measures the distance along one beam; filed as computed), range (the far end of the printed
span, '0.2 ~ 8 m' -> 8), interface (the printed list as it stands, 'UART, I/O, I²C') and power ('≤ 0.35 W' -> 0.35; '550 mW' ->
0.55), each with the printed row in the notes. A printed figure qualified by a bound is filed only in the direction that never
flatters the part (a mass or power at most the figure, a range at least the figure) and the note says it is a bound; a weight in
kilograms is filed in grams; a figure the rules do not read ('TBD', '＜ 5V × 100mA', '30 m @10%') stays absent. The page's own text
(`page_text`: the body without the menu's cards, scripts and styles) is read only to withhold a range, never for a value: the
card's range is not filed when the page states the same figure under a condition (TF02-Pro: '0.1 ~ 40 m @ 90% reflectivity', a
best case the schema's single range cannot carry, so it is treated as '30 m @10%' is), nor when the page names the card's model in
variants (TF03: the heading 'TF03-100/180') that one printed Range does not describe each of, since the MPN covers every variant;
the notes say which, and a filed range's note says that no condition follows the figure on the page. A page whose menu has no
card for it, or whose card's title names another model than the frontier entry, is held with the reason, and so is a card under
a family that names no sensor kind.

Discovery reads the product menu of /IndustrialProduct/index.html (`index_entries`): its product grid is a Vue template filled
by a POST to /Ajax/AjaxData.ashx, which this adapter does not use, while the menu lists every product in the server's HTML. The
URL shape is shared by section pages (/About/index.html, /Robot/index.html), so a URL is filed as a product only because a menu
card links it. Category comes from the card's family: 'Single-point..' is a sensor; the 2D and 3D scanning LiDARs (NOVA20, VLS-H5,
TR series, SR18, LR10, AD2-S-X3, Horn-X2 Pro, Horn-RT) have no kind in the engine's sensor vocabulary that a build uses, so they
name no part and are held. The MPN is the card's title as Benewake prints it ('TF-Luna', 'TFmini-S', 'TF02-Pro', 'TF03'); the URL
does not spell the model ('/TFLuna/' for TF-Luna, '/TFminiS/' for TFmini-S), so a URL alone names nothing. The product pages'
'Download documents' button opens /DataDownload/index.aspx, which this package did not read (the privacy policy names 'file
download' among the services its account registration serves), so no datasheet is filed."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, make_source
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX
from rotorforge_engine.catalog.ingest.normalise import normalise_record
from rotorforge_engine.schema.components import CATEGORY_MODEL, Category
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from ...discovery import document_base
from .. import register
from ..base import SourceAdapter

SITE = "https://en.benewake.com/"
INDEX = SITE + "IndustrialProduct/index.html"  # 'Products' in the site's navigation: the product menu in the server's HTML
# the URL shape of a product page, which section pages share: the menu card that links a URL is what makes it a product
PRODUCT_URL = r"en\.benewake\.com/[A-Za-z0-9][A-Za-z0-9-]*(?:/index\.html)?/?$"
HUMAN = "capture saved, a human names the part"

# the menu family that names a part, and the sensor kind its products are: a single-point LiDAR measures the distance along one beam
FAMILY_CATEGORY = {"single-point": "sensor"}
FAMILY_KIND = {"single-point": "rangefinder"}
# a card's title: Benewake's model name, one code with hyphens and at most one more word ('TF-Luna', 'TFmini Plus', 'TFA300 Series');
# a text with a comma, a slash, a bar or more words is a page title or a heading, not a card's title
MODEL_NAME = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*(?: [A-Za-z][A-Za-z0-9]*)?")

_NUM = r"\d+(?:[.,]\d+)?"
_UP = "≤<＜"  # an upper bound as printed: the value is at most the figure
_LOW = "≥>＞"  # a lower bound: the value is at least the figure
_ABOUT = "~≈～"  # an approximate figure
RANGE = re.compile(rf"^(?:(?P<low>[{_LOW}])\s*)?(?:(?P<lo>{_NUM})\s*(?:~|～|-|–|to)\s*)?(?P<hi>{_NUM})\s*m$", re.I)
# a condition printed after a figure: the publisher's '@' ('0.1 ~ 40 m @ 90% reflectivity', as its cards print '30 m @10%') up to the
# end of the clause, or a bracket holding a percentage ('40 m (90% reflectivity)')
CONDITION = r"\s*(?:@(?:[^.;!?,]|\.(?=\d)|,(?=\S)){1,80}|\([^()]{0,80}%[^()]{0,80}\))"
POWER = re.compile(rf"^(?:(?P<up>[{_UP}])\s*)?(?P<v>{_NUM})\s*(?P<unit>mW|W)(?:\s*@\s*(?P<at>{_NUM})\s*V)?$")
WEIGHT = re.compile(rf"^(?:(?P<q>[{_UP}{_LOW}{_ABOUT}])\s*)?(?P<v>{_NUM})(?:\s*(?:~|～)\s*(?P<hi>{_NUM}))?(?:\s*±\s*(?P<tol>{_NUM}))?\s*(?P<unit>kg|g)$")


@dataclass(frozen=True)
class Card:
    """One product card of the site's product menu, as printed: the card's title, the page it links (absolute), the family and
    group headings above it, and its labelled rows in card order (whitespace collapsed; '' where the card prints no value)."""

    name: str
    url: str
    family: str | None
    group: str | None
    rows: tuple[tuple[str, str], ...]


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _num(text: str) -> float:
    return float(text.replace(",", "."))


def family_key(family: str | None) -> str:
    """'Single-point..' -> 'single-point': the heading without its trailing dots, in lower case."""
    return re.sub(r"[.\s…]+$", "", (family or "").strip()).lower()


def _soup(html: str) -> Any:
    from bs4 import BeautifulSoup  # the scrape extra; imported here so the registry loads without it, as the engine's parsers do

    return BeautifulSoup(html, "lxml")


def _url_key(url: str) -> str:
    """A page's identity for matching a card's link: the host without www. and the path without a trailing slash; the scheme, the
    query and the fragment aside. Nothing looser: a page fetched under another spelling of its URL is known by its canonical link."""
    parts = urlsplit(url)
    return parts.netloc.lower().removeprefix("www.") + parts.path.rstrip("/")


def _cards(soup: Any, base: str) -> list[Card]:
    out: list[Card] = []
    for ci in soup.select("div.pro2_ci"):
        link = ci.select_one("a.pro2_l[href]") or ci.select_one("div.pro3_tit a[href]")
        title = ci.select_one("div.pro2_ct") or ci.select_one("div.pro3_tit a")
        if link is None or title is None or not _clean(title.get_text(" ")):
            continue
        fam = ci.find_parent("div", class_="pro1")
        fam_title = fam.select_one("div.pro1_tit") if fam is not None else None
        grp = ci.find_parent("div", class_="pro2_item")
        grp_title = grp.select_one("div.pr2_tit") if grp is not None else None
        rows = []
        for item in ci.select("div.pro3_item"):
            span = item.find("span")
            label = _clean(" ".join(str(s) for s in item.find_all(string=True, recursive=False)))
            rows.append((label, _clean(span.get_text(" ")) if span is not None else ""))
        out.append(Card(name=_clean(title.get_text(" ")), url=urljoin(base, link["href"]), family=_clean(fam_title.get_text(" ")) if fam_title is not None else None,
                        group=_clean(grp_title.get_text(" ")) if grp_title is not None else None, rows=tuple(rows)))
    return out


def menu_cards(html: str, page_url: str) -> list[Card]:
    """Every product card of a page's product menu, in page order, its link resolved against the document's base. Assumes Benewake's
    2026 theme (`div.pro2_ci` cards under `div.pro1` families and `div.pro2_item` groups); a page without that menu gives []."""
    return _cards(_soup(html), document_base(html, page_url))


def own_card(html: str, page_url: str) -> Card | str:
    """The menu card that links this page (by the page's URL or its canonical link), or the reason there is none to read."""
    soup = _soup(html)
    keys = {_url_key(page_url)}
    canonical = soup.find("link", rel="canonical")
    if canonical is not None and canonical.get("href"):
        keys.add(_url_key(urljoin(page_url, canonical["href"])))
    mine = [c for c in _cards(soup, document_base(html, page_url)) if _url_key(c.url) in keys]
    if not mine:
        return "the page's product menu has no card that links this page, and the page body's figures are unlabelled"
    if len(mine) > 1:
        return f"several menu cards link this page ({', '.join(repr(c.name) for c in mine)}): which one is this product is not stated"
    return mine[0]


def page_title(html: str) -> str | None:
    m = re.search(r"<title\b[^>]*>(.*?)</title>", html, re.S | re.I)
    return (_clean(m.group(1)) or None) if m else None


def page_text(html: str) -> str:
    """The text a reader sees in the page's body, whitespace collapsed, without the product menu's cards (their rows are every
    product's, on every page) and without scripts, styles and comments; the head and the JSON-LD are not part of it. Assumes
    Benewake's 2026 theme. Read only to withhold a card's range (`range_condition`, `model_variants`), never for a value."""
    soup = _soup(html)
    for el in soup.select("script, style, noscript, template, div.pro2_ci"):
        el.decompose()
    return _clean((soup.body or soup).get_text(" "))


def _figure(text: str) -> str:
    """A printed number as a pattern that also finds it with the other decimal mark ('0.1' finds '0,1')."""
    return "[.,]".join(re.escape(part) for part in re.split(r"[.,]", text))


def range_condition(text: str, printed: str) -> str | None:
    """The passage of the page's text (`page_text`) that states the card's printed range under a condition: the same far end, with
    or without the near end, followed by '@' and the condition ('0.1 ~ 40 m @ 90% reflectivity') or by a bracket holding a
    percentage ('40 m (90% reflectivity)'). None when the page states the figure under no condition, or the Range is no figure."""
    m = RANGE.match(_clean(printed))
    if not m:
        return None
    near = rf"(?:{_figure(m.group('lo'))}\s*(?:~|～|-|–|to)\s*)?" if m.group("lo") else ""
    found = re.search(rf"(?<![\d.,]){near}{_figure(m.group('hi'))}\s*m(?![a-z]){CONDITION}", text, re.I)
    return _clean(found.group(0)) if found else None


def model_variants(text: str, model: str) -> tuple[str, list[str]] | None:
    """The passage of the page's text (`page_text`) that names the card's model in variants, and the variants it names: the model, a
    hyphen and two or more suffixes joined by '/', each with or without the model again ('TF03-100/180' -> ['TF03-100',
    'TF03-180']; 'TF03-100 / TF03-180' the same). None when the page names the model in no variants."""
    name = re.escape(model)
    m = re.search(rf"(?<![\w-]){name}-(?P<s>[A-Za-z0-9]+(?:\s*/\s*(?:{name}-)?[A-Za-z0-9]+)+)(?![\w/-])", text)
    if not m:
        return None
    return m.group(0), [f"{model}-{s.strip().removeprefix(f'{model}-')}" for s in m.group("s").split("/")]


def model_required(category: str) -> list[str]:
    """Spec fields the category's schema model requires (no default): a candidate without one is refused by `parse_component`."""
    model = CATEGORY_MODEL[Category(category)]
    return [n for n, f in model.model_fields.items() if f.is_required() and n not in ("id", "category", "brand", "mpn", "name")]


def range_of(printed: str) -> tuple[float, str | None] | None:
    """(metres, qualifier) from a card's Range: the far end of a span ('0.2 ~ 8 m' -> 8), a bare figure ('14 m'), or a lower bound
    ('＞ 5 m' -> 5, 'a lower bound'); None for a figure under a condition ('30 m @10%') or anything else."""
    m = RANGE.match(_clean(printed))
    if not m:
        return None
    return _num(m.group("hi")), ("a lower bound" if m.group("low") else "the far end of the printed span" if m.group("lo") else None)


def power_of(printed: str) -> tuple[float, str | None] | None:
    """(watts, qualifier) from a card's Power Consumption: '≤ 0.35 W' -> (0.35, 'an upper bound'), '550 mW' -> (0.55, None), '≤ 0.8 W @
    12 V' -> 0.8 at 12 V; None for 'TBD', a voltage and current ('＜ 5V × 100mA') or a lower bound."""
    m = POWER.match(_clean(printed))
    if not m:
        return None
    watts = _num(m.group("v")) / (1000.0 if m.group("unit") == "mW" else 1.0)
    quals = [q for q in ("an upper bound" if m.group("up") else None, f"at {m.group('at')} V" if m.group("at") else None) if q]
    return round(watts, 6), ", ".join(quals) or None


def weight_of(printed: str) -> tuple[float | None, str | None] | None:
    """(grams or None, qualifier) from a card's Weight; None when the row is no single weight the rules read. A lower bound gives no
    grams (a mass at least the figure would flatter the part); kilograms are given in grams; a span gives its upper end."""
    m = WEIGHT.match(_clean(printed))
    if not m:
        return None
    scale = 1000.0 if m.group("unit") == "kg" else 1.0
    q = m.group("q") or ""
    if q and q in _LOW:
        return None, "a lower bound"
    if m.group("hi"):
        return _num(m.group("hi")) * scale, "the upper end of the printed span"
    qual = "an upper bound" if q and q in _UP else "approximately" if q else "the nominal figure" if m.group("tol") else None
    if scale != 1.0:
        qual = ", ".join(x for x in (qual, "kilograms in grams") if x)
    return _num(m.group("v")) * scale, qual


class BenewakeAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """The category the card's family names (`product_type`: 'Single-point..' is a sensor); None for the 2D and 3D families and
        whenever no family is given: neither the URL nor the card's title states one."""
        return FAMILY_CATEGORY.get(family_key(product_type)) if product_type else None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """The card's title as Benewake prints it ('TF-Luna'), whitespace collapsed. Assumes a card's title (`index_entries`,
        `name_from_page`); a page title or heading ('TF-Luna LiDAR, Low Cost Distance Sensor - Benewake', 'TF03-100/180') gives None.
        The pages carry no SKU, and the URL does not spell the model ('/TFLuna/index.html'), so neither names one."""
        text = _clean(title or "")
        return text if text and MODEL_NAME.fullmatch(text) else None

    def index_entries(self, body: str, seed: str, base: str | None = None) -> list[tuple[str, dict]]:
        """Every product the index page's menu lists: its page, the card's title, family and group, and the category and MPN they
        name. A card that links off this site is not filed. Relative links resolve against `base`, the URL that served the page (the seed when None: the page was not redirected); the seed names the page."""
        seen: dict[str, dict] = {}
        for card in menu_cards(body, base or seed):
            if card.url in seen or not self.claims(card.url):
                continue
            seen[card.url] = {"title": card.name, "product_type": card.family, "group": card.group,
                              "category": self.category_of(card.url, card.family, card.name), "mpn": self.mpn_of(card.name)}
        return list(seen.items())

    def name_from_page(self, html: str, url: str) -> dict:
        """The category and MPN the page's own menu card states (its family and its title), for a record whose frontier entry lacks
        one. A page without its card, or whose card sits under a family that names no part, is held with the reason."""
        card = own_card(html, url)
        if isinstance(card, str):
            return {"title": page_title(html), "category": None, "mpn": None, "named_by": {}, "held": f"{card}; {HUMAN}"}
        category, mpn = self.category_of(url, card.family, card.name), self.mpn_of(card.name)
        if category is None:
            return {"title": card.name, "category": None, "mpn": mpn, "named_by": {},
                    "held": f"the page's own menu card sits under {card.family!r}, a family that names no part (only 'Single-point..' does: sensor); {HUMAN}"}
        named_by = {"category": f"product menu card's family heading {card.family!r}"}
        if mpn:
            named_by["mpn"] = f"product menu card's title {card.name!r}"
        return {"title": card.name, "category": category, "mpn": mpn, "named_by": named_by, "held": None}

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """The page's own menu card through the engine's normaliser (Weight, Dimensions), then the sensor readings of the module
        docstring from the same card, the page's own text read only to withhold a range. Assumes an HTML page of Benewake's 2026
        theme. Held (a `held:` note) when the menu has no card for the page, when the card's title names another model than `mpn`,
        or when a field the category's schema requires is absent."""
        html = content.decode("utf-8", "replace")
        src = make_source(cap.url, self.publisher, self.publisher_class, self.licence, title=page_title(html), retrieved_at=cap.fetched_at)
        card = own_card(html, cap.url)
        title = name or (card.name if isinstance(card, Card) else mpn)
        brand = self.brand or self.publisher
        rec = CandidateRecord(category=category, brand=brand, mpn=mpn, name=title if title.lower().startswith(brand.lower()) else f"{brand} {title}",
                              derivation=Derivation.PARSED_HTML, source=src, capture=cap)
        if isinstance(card, str):
            rec.notes.append(HELD_PREFIX + card)
            return rec
        if self.mpn_of(card.name) != mpn:
            rec.notes.append(f"{HELD_PREFIX}the page's own menu card is titled {card.name!r}, which names {self.mpn_of(card.name)!r}, not {mpn!r}")
            return rec
        printed = {label: value for label, value in card.rows if label and value}
        rec.fields, rec.unmapped = normalise_record(printed, category)
        rec.notes.append(f"read from the page's own product menu card {card.name!r} ({card.family} / {card.group}); the page body's figures are not read")
        text = page_text(html)
        variants = model_variants(text, card.name)
        if variants:
            rec.notes.append(f"the page names {card.name!r} in variants, '{variants[0]}' ({', '.join(variants[1])}): the MPN {card.name!r} covers each "
                             "of them, and the card prints its figures once for the model")
        if category == "sensor":
            self._sensor_readings(rec, card, printed, text, variants)
        missing = [f for f in model_required(category) if f not in rec.fields]
        if missing:
            why = (f"the card sits under {card.family!r}, and only 'Single-point..' names a sensor kind (rangefinder)" if missing == ["kind"] and category == "sensor"
                   else f"the card prints no {', '.join(missing)}")
            rec.notes.append(f"{HELD_PREFIX}{why}, which the {category} schema requires")
        return rec

    @staticmethod
    def _sensor_readings(rec: CandidateRecord, card: Card, printed: dict[str, str], text: str, variants: tuple[str, list[str]] | None) -> None:
        """Kind, range, interface and power from the card, and the weight checked against the rules of the module docstring. The
        range is withheld when the page's text (`text`) states it under a condition or names the model in `variants`."""
        kind = FAMILY_KIND.get(family_key(card.family))
        if kind:
            rec.fields["kind"] = kind
            rec.field_derivation["kind"] = Derivation.COMPUTED
            rec.notes.append(f"kind '{kind}' from the menu family {card.family!r} (a single-point LiDAR measures the distance along one beam)")
        if "Range" in printed:
            got = range_of(printed["Range"])
            condition = range_condition(text, printed["Range"]) if got else None
            if got is None:
                rec.notes.append(f"range_m not read: 'Range: {printed['Range']}' is no span or single figure in metres")
            elif condition:
                rec.notes.append(f"range_m not read: the page states 'Range: {printed['Range']}' under a condition, '{condition}'; a range under a "
                                 "condition is not filed")
            elif variants:
                rec.notes.append(f"range_m not read: the card prints one Range, '{printed['Range']}', for the variants {' and '.join(variants[1])}, "
                                 f"so the figure is not stated for each part the MPN {card.name!r} covers")
            else:
                rec.fields["range_m"] = got[0]
                rec.notes.append(f"range_m {got[0]:g} from 'Range: {printed['Range']}' ({'; '.join(q for q in (got[1], 'no condition follows it on the page') if q)})")
                rec.unmapped.pop("Range", None)
        if "Interface" in printed:
            rec.fields["interface"] = printed["Interface"]
            rec.notes.append(f"interface '{printed['Interface']}' from 'Interface: {printed['Interface']}', the interfaces as printed")
            rec.unmapped.pop("Interface", None)
        if "Power Consumption" in printed:
            got_w = power_of(printed["Power Consumption"])
            if got_w:
                rec.fields["power_w"] = got_w[0]
                rec.notes.append(f"power_w {got_w[0]:g} from 'Power Consumption: {printed['Power Consumption']}'" + (f" ({got_w[1]})" if got_w[1] else ""))
                rec.unmapped.pop("Power Consumption", None)
            else:
                rec.notes.append(f"power_w not read: 'Power Consumption: {printed['Power Consumption']}' states no power in W or mW")
        if "Weight" in printed:
            got_g = weight_of(printed["Weight"])
            if got_g is None or got_g[0] is None:
                rec.fields.pop("mass_g", None)
                why = "a lower bound" if got_g else "no single weight in g or kg"
                rec.notes.append(f"mass_g not read: 'Weight: {printed['Weight']}' is {why}")
            else:
                rec.fields["mass_g"] = got_g[0]
                rec.unmapped.pop("Weight", None)  # a span the normaliser keeps raw is read here, at its upper end
                if got_g[1]:
                    rec.notes.append(f"mass_g {got_g[0]:g} from 'Weight: {printed['Weight']}' ({got_g[1]})")


BENEWAKE = register(BenewakeAdapter(
    name="benewake", hosts=("en.benewake.com",), publisher="Benewake", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(INDEX,), product_url_patterns=(PRODUCT_URL,), brand="Benewake", status="built",
    extra={"privacy_terms": SITE + "Privacyclause/index.html", "sitemap": SITE + "sitemap.xml (named by robots.txt; not the route: the product menu names the products)",
           "product_grid": SITE + "Ajax/AjaxData.ashx (a POST behind the product grid's Vue template; not used)",
           "documents": SITE + "DataDownload/index.aspx (the 'Download documents' button; not read)"},
    note="custom CMS site; terms: none published (the footer's 'Privacy Terms' is a privacy policy on personal information, silent on automated "
         "access), no licence published (footer 'Benewake (Beijing) Co., Ltd. All Rights Reserved.' only: licence unknown), robots allow all "
         "(register 2026-11-09). Discovery reads the server-rendered product menu of /IndustrialProduct/index.html: 'Single-point..' cards are "
         "sensors, the 2D and 3D scanning LiDARs name no part. Each page's own menu card gives mass_g and dims (the engine's normaliser) and kind "
         "rangefinder (computed from the family), range_m, interface and power_w (the adapter), each with the printed row in the notes; a range "
         "the page states under a condition (TF02-Pro, '@ 90% reflectivity') or for several variants of the model (TF03-100/180) is not filed"))
