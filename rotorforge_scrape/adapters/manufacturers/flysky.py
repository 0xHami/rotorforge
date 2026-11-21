"""FlySky (www.flysky-cn.com): FlySky's own site, on Squarespace. It publishes no terms of use and robots.txt allows the pages and
the sitemap for our agent (register row read 2026-11-09: silent, robots allowed, access http); no licence is published either, so
the licence is unknown. robots.txt bars Squarespace's structured page view (`?format=json`), so the pages are read as HTML.

Discovery is the sitemap (919 entries on 2026-11-09, 918 pages: /r7p-specifications-1-5 is listed twice). A product's
specification is a page of its own whose slug holds 'specification' or 'canshu' (pinyin for 参数, parameters); the English ones
are titled '<model>-SPECIFICATIONS' (on some with a space, no separator or the singular), the Chinese ones '<model>-CANSHU'.
Slugs do not name the part: the FTr12B's page is /ftr8bspecifications-1, a T6 overview sits at /t6-canshu and six pages (seven
sitemap entries) are titled 'R7P-SPECIFICATIONS (Copy)'. So discovery files every such page with no category and no MPN, and
the page names itself when it is fetched (`name_from_page`):

* MPN: the 'Product Model' line of the specification block (FlySky's model number, 'FS-A8S'), which must agree with the model
  the page title names, the 'FS-' prefix and punctuation aside ('A8S-SPECIFICATIONS'). A page without the line is named by its
  title unless the title marks a copy; a title and a line that disagree hold the page for a human.
* Category: the specification lines, in the publisher's words. A receiver: a 'Wireless protocol' row naming a FlySky link
  (AFHDS, AFHDS 2A, AFHDS 3 or ANT), a 'Data port' row naming a receiver output (PWM, i.bus or s.bus) and no 'RF Power' row,
  which is a transmitter's. A radio, the drone handset of a ground kit: a 'Model Type' row naming multirotors ('multi-axis',
  FlySky's word; 'crossing machine', its rendering of 穿越机, the FPV racing quad) and an 'RF Power' row, and no receiver output
  port. Anything else names no part and is held: the FRM302 RF module (its 'Model Type' lists the radios it fits), a handset
  whose model types name no multirotor, sensors, servos and the Chinese pages.

`parse_specs` hands the specification block to the engine's HTML parser (mass from 'Weight' or 'Body weight', dimensions), then
reads what the normaliser does not: the link protocol ('AFHDS3' and 'AFHDS 3' are one name, filed 'AFHDS 3', so a handset and a
receiver of one protocol compare equal), the band (2.4G or 2.4GHz, filed in MHz: `band_mhz` on a receiver, `bands_mhz` on a
radio), a radio's channel count and a receiver's 'Data port' as its output protocols, each parsed_html with the printed row in
the notes. A record without a field its category's sourced gate requires (a receiver's protocol, band or mass; a radio's
protocol) is held with the reason. The link-range figures are printed only as bounds, and a bound is no value: a handset's
transmit power ('RF Power: < 20 dBm') gives no `power_mw_max` and a receiver's range ('Range: > 3500m (air)') no `max_range_km`;
both lines stay unmapped. No page read prints a power draw in watts, a receive sensitivity or an antenna gain."""
from __future__ import annotations

import html as htmllib
import re
from collections.abc import Iterable
from dataclasses import dataclass

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX, ingest_capture
from rotorforge_engine.schema.components import REQUIRED_FIELDS, Category
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

SITE = "https://www.flysky-cn.com/"
SITEMAP = SITE + "sitemap.xml"
# a specification page: one path segment holding 'specification' or 'canshu'; the same page with a query (Squarespace's ?format=
# views, barred by robots.txt) or a fragment is not another product
SPEC_PAGE = r"(?i)^https?://(?:www\.)?flysky-cn\.com/[a-z0-9-]*(?:specification|canshu)[a-z0-9-]*/?$"
HUMAN_NAMES_IT = "capture saved, a human names the part"
NO_SPEC_BLOCK = "the page carries no specification block (a Squarespace text block with a 'Product Model' or 'Product Name' line)"

_TEXT_BLOCK = re.compile(r'<div\b[^>]*\bclass="[^"]*\bsqs-html-content\b[^"]*"[^>]*>(.*?)</div>', re.S | re.I)
_LINE = re.compile(r"<(p|li|h[1-6])\b[^>]*>(.*?)</\1\s*>", re.S | re.I)
_BR = re.compile(r"<br\s*/?>", re.I)
_TAG = re.compile(r"<[^>]+>")
_PAIR = re.compile(r"^(?P<key>[^:：]{1,60}?)\s*[:：]\s*(?P<value>.+)$")
_TITLE = re.compile(r"<title\b[^>]*>(.*?)</title>", re.S | re.I)
_SITE_SUFFIX = re.compile(r"\s*\|\s*Flysky\s*$", re.I)
_SPEC_TITLE = re.compile(r"^(?P<model>.+?)[\s-]*specifications?(?P<copy>\s*\(copy\))?$", re.I)
# FlySky's link protocols as its pages print them: 'AFHDS3', 'AFHDS 3', 'AFHDS 2A', 'AFHDS 2', 'AFHDS', 'ANT'; 'AFHDS' followed by
# a version not among them names nothing (never the first-generation 'AFHDS')
_PROTOCOL = re.compile(r"\b(?i:afhds)(?:\s*(?P<version>(?i:2a)|2|3)(?![A-Za-z0-9])|(?!\s*\d)(?![A-Za-z0-9]))|\bANT\b")
_FREQUENCY = re.compile(r"(\d+(?:\.\d+)?)\s*(GHz|G|MHz|M)(?![A-Za-z])", re.I)
# what a receiver puts out to a flight controller or servos; an RF module's port takes PPM or UART in from a radio
_RECEIVER_OUTPUT = re.compile(r"\b(?:pwm|i[.\-]?bus|s[.\-]?bus)\b", re.I)
_MULTIROTOR = re.compile(r"\bmulti[\s-]?(?:axis|rotors?|copters?)\b|\bquad(?:copter|rotor)s?\b|\bdrones?\b|\bcrossing machines?\b", re.I)


def _norm(key: str) -> str:
    return re.sub(r"\s+", " ", key).strip().lower()


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(_TAG.sub(" ", fragment))).strip()


@dataclass(frozen=True)
class SpecBlock:
    """A specification page's text block: its markup as the page has it and its 'Key: value' lines in page order."""

    html: str
    rows: tuple[tuple[str, str], ...]

    def row(self, *keys: str) -> tuple[str, str] | None:
        """The first line whose key, whitespace and case aside, is one of `keys`: (the printed key, the value)."""
        return next(((k, v) for k, v in self.rows if _norm(k) in keys), None)

    def row_ending(self, *suffixes: str) -> tuple[str, str] | None:
        """The first line whose key ends with one of `suffixes` ('2.4GHz Protocol' and 'Wireless protocol' both end 'protocol')."""
        return next(((k, v) for k, v in self.rows if _norm(k).endswith(suffixes)), None)


def spec_block(html: str) -> SpecBlock | None:
    """The page's specification block: the first Squarespace text block holding a 'Product Model' or 'Product Name' line, its
    paragraphs split at line breaks and read as 'Key: value' (an ASCII or a full-width colon); None when the page has none."""
    for m in _TEXT_BLOCK.finditer(html):
        rows: list[tuple[str, str]] = []
        for line in _LINE.finditer(m.group(1)):
            for piece in _BR.split(line.group(2)):
                pair = _PAIR.match(_text(piece))
                if pair:
                    rows.append((pair.group("key").strip(), pair.group("value").strip()))
        if any(_norm(k) in ("product model", "product name") for k, _ in rows):
            return SpecBlock(m.group(0), tuple(rows))
    return None


def page_title(html: str) -> str | None:
    """The page's `<title>` without the site's '| Flysky'."""
    m = _TITLE.search(html)
    title = _SITE_SUFFIX.sub("", _text(m.group(1))) if m else ""
    return title or None


def title_model(title: str | None) -> tuple[str, bool] | None:
    """(model, the title marks a copy) from a specification page's title, with or without the site's '| Flysky':
    'PL18-SPECIFICATIONS', 'INR4-GYB SPECIFICATIONS', 'FBr12-specifications', 'R7P-SPECIFICATIONS (Copy)'. None for any other
    title, a Chinese page's '<model>-CANSHU' among them."""
    m = _SPEC_TITLE.match(_SITE_SUFFIX.sub("", (title or "").strip()))
    if not m:
        return None
    model = m.group("model").strip(" -")
    return (model, bool(m.group("copy"))) if model else None


def model_key(model: str) -> str:
    """A model number for comparison: the 'FS-' prefix, case, spaces and punctuation aside, '+' kept ('NB4+' is not 'NB4')."""
    return re.sub(r"[^A-Z0-9+]", "", re.sub(r"^FS-", "", model.strip(), flags=re.I).upper())


def protocols(text: str) -> list[str]:
    """The FlySky link protocols a line names, each once, in the order printed: 'AFHDS 3', 'AFHDS 2A', 'AFHDS' or 'ANT'."""
    out: list[str] = []
    for m in _PROTOCOL.finditer(text):
        name = "ANT" if m.group(0) == "ANT" else ("AFHDS " + m.group("version").upper() if m.group("version") else "AFHDS")
        if name not in out:
            out.append(name)
    return out


def frequency_mhz(text: str) -> float | None:
    """The one frequency a line prints, in MHz ('2.4G' and '2.4GHz' are 2400); None when the line holds any other number (a
    range such as '2.400-2.483GHz' names no single band figure) or no unit."""
    m = _FREQUENCY.search(text)
    if m is None or len(re.findall(r"\d+(?:\.\d+)?", text)) != 1:
        return None
    value, unit = float(m.group(1)), m.group(2).lower()
    return round(value * 1000.0, 3) if unit.startswith("g") else value


def category_from_specs(block: SpecBlock) -> tuple[str | None, str | None]:
    """(category, the lines that name it) from the specification lines, as the module docstring sets out; (None, None) when the
    lines make neither a receiver nor a multirotor handset."""
    wireless = block.row("wireless protocol")
    port = block.row("data port", "data ports")
    model_type = block.row("model type")
    rf_power = block.row("rf power")
    outputs = port is not None and _RECEIVER_OUTPUT.search(port[1]) is not None
    if wireless and port and protocols(wireless[1]) and outputs and rf_power is None:
        return "receiver", f"specification lines ({wireless[0]}, {port[0]})"
    if model_type and rf_power and _MULTIROTOR.search(model_type[1]) and not outputs:
        return "radio", f"specification lines ({model_type[0]}, {rf_power[0]})"
    return None, None


def _shown(value: object) -> str:
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, list):
        return "[" + ", ".join(_shown(v) for v in value) + "]"
    return repr(value) if isinstance(value, str) else str(value)


class FlySkyAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """None for every input: FlySky's URLs, slugs and titles name no category (a page title names a model, a slug not even
        that), and its pages state no product type. The category comes from the page's specification lines
        (`category_from_specs`, through `name_from_page`). Overrides the shared keyword guess, which files the FS-R4D-ESC
        receiver's page (/fsr4descspecifications, 'FS-R4D-ESC-SPECIFICATIONS') as an ESC for the letters 'esc' in its slug and
        its title."""
        return None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """`sku` is the page's 'Product Model' line, `title` its title. The line's model number, upper-cased, when the title names
        the same model or none ('FS-A8S' with 'A8S-SPECIFICATIONS'); else the title's model, unless the title marks a copy; None
        when the two disagree. A handle (a URL slug) never names a part: '/ftr8bspecifications-1' is the FTr12B's page."""
        printed = re.sub(r"\s+", " ", sku or "").strip()
        named = title_model(title)
        if printed and named and model_key(printed) != model_key(named[0]):
            return None
        if printed:
            return printed.upper()
        if named and not named[1]:
            return re.sub(r"\s+", " ", named[0]).upper()
        return None

    def display_name(self, block: SpecBlock | None, mpn: str, title: str | None = None) -> str:
        """'FlySky Paladin PL18': the brand, the 'Product Name' line when it is not the model itself, and the model as printed (the
        'Product Model' line, else the title's model, else the MPN)."""
        line = block.row("product model") if block else None
        named = title_model(title)
        model = line[1] if line else (named[0] if named else mpn)
        product = block.row("product name") if block else None
        parts = [self.brand or self.publisher]
        if product and model_key(product[1]) != model_key(model):
            parts.append(product[1])
        return " ".join([*parts, model])

    def name_from_page(self, html: str, url: str) -> dict:
        """The category and MPN a fetched specification page states (SCR-040): the MPN from its 'Product Model' line and its
        title (`mpn_of`), the category from its specification lines (`category_from_specs`). A title and a line naming two
        different models hold the page; a value nothing names stays None, and the job holds the record for a human."""
        title = page_title(html)
        block = spec_block(html)
        line = block.row("product model") if block else None
        named = title_model(title)
        mpn = self.mpn_of(title, line[1] if line else None)
        if line and named and mpn is None:
            return {"title": title, "category": None, "mpn": None, "named_by": {},
                    "held": f"the page title names {named[0]!r} and its Product Model line {line[1]!r}; {HUMAN_NAMES_IT}"}
        category, lines = category_from_specs(block) if block else (None, None)
        named_by: dict[str, str] = {}
        if category and lines:
            named_by["category"] = lines
        if mpn:
            named_by["mpn"] = "Product Model line and the page title together" if line and named else ("Product Model line" if line else "page title")
        return {"title": self.display_name(block, mpn, title) if mpn else title, "category": category, "mpn": mpn, "named_by": named_by, "held": None}

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """The specification block through the engine's HTML parser, then the link readings above. Assumes an HTML page of
        FlySky's Squarespace site. Held (a `held:` note) when the page has no specification block or a field the category's
        sourced gate requires is not read."""
        html = content.decode("utf-8", "replace")
        block = spec_block(html)
        if block is not None and not name:
            name = self.display_name(block, mpn, page_title(html))
        rec = ingest_capture(cap, (block.html if block else "").encode("utf-8"), category, self.brand or self.publisher, mpn, self.publisher,
                             self.publisher_class, self.licence, name)
        if block is None:
            rec.notes.append(HELD_PREFIX + NO_SPEC_BLOCK)
            return rec
        if category in ("radio", "receiver"):
            self._link_readings(rec, block, category)
        missing = [f for f in REQUIRED_FIELDS.get(Category(category), ["mass_g"]) if f not in rec.fields]
        if missing:
            rec.notes.append(f"{HELD_PREFIX}no {', '.join(missing)} read from the specification lines, which a {category} needs before a build may use it")
        return rec

    @staticmethod
    def _file(rec: CandidateRecord, field: str, value: object, row: tuple[str, str]) -> None:
        """One field from one printed line, parsed_html with the line in the notes; a field the engine's parser filled stays."""
        if field in rec.fields:
            return
        rec.fields[field] = value
        rec.field_derivation[field] = Derivation.PARSED_HTML
        rec.notes.append(f"{field} {_shown(value)} from '{row[0]}: {row[1]}'")
        rec.unmapped.pop(row[0], None)

    def _link_readings(self, rec: CandidateRecord, block: SpecBlock, category: str) -> None:
        """Protocol and band for both categories; a radio's channel count, a receiver's output protocols. A receiver's protocol is
        its 'Wireless protocol' line; a radio's, the first line whose key ends 'protocol' and that names a FlySky link."""
        if category == "receiver":
            row = block.row("wireless protocol")
        else:
            row = next(((k, v) for k, v in block.rows if _norm(k).endswith("protocol") and protocols(v)), None)
        if row:
            names = protocols(row[1])
            if len(names) == 1:
                self._file(rec, "protocol", names[0], row)
            elif names:
                rec.notes.append(f"'{row[0]}: {row[1]}' names more than one link protocol ({', '.join(names)}); the {category} schema keeps one, so none is filed")
        band = block.row("rf") or block.row_ending("frequency")
        mhz = frequency_mhz(band[1]) if band else None
        if band and mhz is not None:
            self._file(rec, "band_mhz" if category == "receiver" else "bands_mhz", mhz if category == "receiver" else [mhz], band)
        elif band:
            rec.notes.append(f"'{band[0]}: {band[1]}' prints no single frequency; no band is filed")
        if category == "radio":
            channels = block.row("channels")
            if channels and re.fullmatch(r"\d{1,3}", channels[1]):
                self._file(rec, "channels", int(channels[1]), channels)
        else:
            port = block.row("data port", "data ports")
            if port:
                self._file(rec, "output_protocol", port[1], port)


FLYSKY = register(FlySkyAdapter(
    name="flysky", hosts=("flysky-cn.com",), publisher="FlySky", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(SITEMAP,), product_url_patterns=(SPEC_PAGE,), brand="FlySky", status="built",
    extra={"platform_detail": "squarespace", "spec_block": "div.sqs-html-content holding a 'Product Model' or 'Product Name' line",
           "online_shop": "shop.flysky-cn.com (the navigation's 'Online Shop'; its row says terms unknown: not read)",
           "chinese_site": "www.flyskytech.com (the navigation's '中文'; no row: not read)"},
    note="Squarespace site; terms: none published (no terms, privacy or legal page linked or listed in the sitemap; store settings "
         "'termsOfService':null), no licence published (licence unknown), robots allow the pages and the sitemap (register 2026-11-09). "
         "Discovery is the sitemap's specification pages (slugs holding 'specification' or 'canshu'), unnamed: slugs do not name parts. "
         "Each page names itself: the MPN from its 'Product Model' line and its title together, the category from its specification "
         "lines (receiver: 'Wireless protocol', a 'Data port' naming PWM, i.bus or s.bus, no 'RF Power'; radio: a 'Model Type' naming "
         "multirotors and an 'RF Power' row). parse_specs reads mass and dimensions through the engine, then protocol ('AFHDS 3', "
         "'AFHDS 2A'), band in MHz, a radio's channels and a receiver's data port (parsed_html, the printed line in the notes). "
         "RF modules, surface handsets, sensors and the Chinese pages are held."))

ADAPTERS = (FLYSKY,)
