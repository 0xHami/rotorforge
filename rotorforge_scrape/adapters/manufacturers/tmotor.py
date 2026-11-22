"""T-Motor (SCR-013, CAT-012): two hosts, one publisher.

The store (store.tmotor.com) publishes the specification and test tables as HTML on product pages `/product/<slug>.html`,
listed on category pages (`/categorys/<slug>`) whose `<base href>` is the site root and whose product links are relative
('product/<slug>.html'; discovery resolves them against the base, SCR-041); the engine's HTML parser reads them (verified on
the U8II Pro KV100 page, 2026-10-10). Most motor and propulsion pages list the KV variants of one motor, a specification block
per KV and test sweeps whose 'Type' cell names the variant (MN805-S: KV120, 150, 170): `parse_many` files one candidate per
variant through the engine's variant reading (CAT-040). Product titles are the part numbers T-Motor itself uses ("U8II Pro
KV100", "NS17x5.8", "FLAME 60A 12S"), so the MPN is read from the title, never invented; a variant's MPN is the page's with
the variant's KV in place of the one it states.

The UAV site (uav-en.tmotor.com) is server-rendered PHPCMS: listing pages (`/Multirotor/Motors/<series>/`) link product
pages `/<year>/<series>_<mmdd>/<n>.html` with the product name in the anchor's title. A product page's "Parameter" tab holds
a technical drawing, a "Test Data" box and a packing list; on pages rewritten since 2024 (U8II Pro) the test box is an HTML
table the engine parser reads, on the older pages (MN601-S, MN805-S, P80III, U8 Lite L; read 2026-11-07) it is a run of
pictures on en.tmotor.com: specification blocks, one test table per propeller, graphs. `table_images` lists those pictures,
`jobs.refresh_specs` fetches them through the same register and pacing, and `parse_specs` hands them to the engine with the
gated transcriber (`rotorforge_scrape.gated.anthropic_api.transcribe`) when ANTHROPIC_API_KEY is set; otherwise the record
is held with that reason. Tables read from pictures carry derivation extracted_image; the route opens only after its validation (CAT-012, docs/SOURCES.md).
Terms silent on both hosts; the store's robots.txt (ECShop's) bars CMS, search, goods.php and sort-order paths, uav-en has no
robots.txt, en.tmotor.com's bars only the CMS paths (register rows)."""
from __future__ import annotations

import os
import re
from collections.abc import Callable
from urllib.parse import urljoin

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX, capture_format, ingest_capture, ingest_variants
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, page_product, page_text, url_handle

STORE = "https://store.tmotor.com/categorys/"
MULTIROTOR_CATEGORIES = ("uav-motor-u-type", "uav-motor-u-power", "uav-motor-u-efficiency", "uav-mult-motor-antigravity-type", "uav-multi-motor-navigator-type",
                         "multi-rotor-drone-motor", "agricultural-uav-motor-p-type", "uav-esc", "flame-series-bldc-esc", "alpha-series-foc-esc", "thunder-series-bldc-esc",
                         "uav-propeller", "ns-series-carbon-fiber-propeller", "polish-carbon-fiber-propeller", "hep-s-series-heavy-lift-carbon-fiber-uav-propeller",
                         "folding-carbon-fiber-propeller", "integrated-propulsion-system-uav-power", "standard-integrated-propulsion-system", "coaxial-integrated-propulsion",
                         "multi-rotor-uav-power")
KV_RULE = re.compile(r"^(.*?\bKV\s?\d{2,})\b", re.I)  # a KV of two digits or more, read whole
PROP_RULE = re.compile(r"\b((?:[A-Z]{1,4}\s?)?\d+(?:[.]\d+)?\s?[x×]\s?\d+(?:[.]\d+)?[A-Z]*)\b", re.I)  # each figure whole
# an ESC's name: its series and its current, two digits or more and read whole ('FLAME 60A 12S', 'ALPHA 120A'; a 'V2' version mark is none)
ESC_RULE = re.compile(r"\b((?:FLAME|ALPHA|AIR|THUNDER|AT|F|V)[\s-]?\d{2,}A?(?:[\s-]?(?:\d+S|HV|LV|PRO|V\d+|LITE))*)\b", re.I)
# a title that opens with its model code ('MN1325 120kg MTOW Heavy Lifting Industrial Drone Motor'): T-Motor's store prints one JSON-LD
# sku on several products' pages (AWD01010267 on the MN1325's and the MN1330's), so the code the title opens with names the product
MODEL_RULE = re.compile(r"^([A-Z]{1,4}\d{2,5}[A-Z]*(?:-[A-Z0-9]+)?)(?=\s)", re.I)
SERIES_INCH = re.compile(r'^([A-Z][A-Z-]*[A-Z])\s+(\d+(?:\.\d+)?)\s*(?:"|”|inch\b)', re.I)  # 'HEP-S 18" Carbon Propeller' is the HEP-S 18
COMBO = re.compile(r"\bcombo\b", re.I)  # 'U15XL KV38 Combo Pack': the motor's code with its combo, another part than the motor

UAV = "https://uav-en.tmotor.com/"
UAV_MOTOR_LISTS = ("Multirotor/Motors/u/", "Multirotor/Motors/p/", "Multirotor/Motors/navigato/", "Multirotor/Motors/Antigravity/")
UAV_PRODUCT = re.compile(r"uav-en\.tmotor\.com/\d{4}/[A-Za-z_-]+_\d{4}/\d+\.html")
UAV_SERIES = {"motor": ("u", "p", "navigato", "antigravity", "motor", "qad"), "esc": ("flame", "alpha", "thunder", "air", "at", "v-series", "esc"),
              "propeller": ("glossy", "polish", "folding", "ns", "hep", "straight", "polymer_folding", "polymer", "prop"), "powertrain": ("combo", "air-gear", "propulsion", "manned")}
UAV_LIST_ANCHOR = re.compile(r'<a href="(https?://uav-en\.tmotor\.com/\d{4}/[^"]+\.html)"\s+title="([^"]*)"', re.I)
UAV_PARAMETER_TAB = re.compile(r'id="b_news11"(.*?)(?:id="d_news11"|$)', re.S)  # the Parameter tab, up to the Download tab
UAV_DRAWING_BOXES = re.compile(r'<div class="(?:projectPictureBox|packBox)"[^>]*>.*?</div>', re.S)  # the technical drawing and the packing list
IMG_TAG = re.compile(r"<img\b[^>]*>", re.I)
IMG_SRC = re.compile(r'\ssrc="([^"]+)"', re.I)
IMG_DRAWING = re.compile(r'alt="[^"]*(?:draw|工程图)[^"]*"', re.I)
ROMAN = {"Ⅰ": "I", "Ⅱ": "II", "Ⅲ": "III", "Ⅳ": "IV", "Ⅴ": "V"}


def _from_slug(text: str) -> str:
    """The words of a URL's or a path's last segment ('product/U8II-Pro-KV100.html?x=1' → 'U8II Pro KV100'), never its query or fragment
    (SCR-047) nor its host (`url_handle`, SCR-052): a site root, full or protocol-relative ('//store.tmotor.com/'), gives ''."""
    return re.sub(r"\.html?$", "", url_handle(text) or "").replace("_", ".").replace("-", " ").strip()


def uav_title(text: str) -> str:
    """T-Motor's page titles with the Unicode roman numerals the site uses ('U8Ⅱ PRO') as the store spells them ('U8II PRO')."""
    for k, v in ROMAN.items():
        text = text.replace(k, v)
    return re.sub(r"\s+", " ", text).strip()


# T-Motor's words for a product that is no aircraft part: its V LINK data logger ('V LINK 2.0 Data Box | ESC Data Acquisition & Storage
# Device', the store page of 2026-11-07) names an ESC only as the device it records (SCR-059)
NOT_PARTS = ("data box", "data acquisition")


def no_part_word(*texts: str | None) -> str | None:
    """The first of T-Motor's no-part words (`NOT_PARTS`) the texts hold, case aside; None when none does."""
    blob = " ".join(t.lower() for t in texts if t)
    return next((w for w in NOT_PARTS if w in blob), None)


def keyword_category(url: str | None, product_type: str | None, title: str | None) -> str | None:
    """T-Motor's own words for its product kinds (store and UAV site alike) in the product type, the title and the last segment of
    the URL's path (`_from_slug`, never the host); None when none of them is present, so the caller falls through to the shared
    keyword rule. A module function, not a method, so both adapters use it without one calling the other's method on a foreign
    object (that raised TypeError through super(), found by the acquisition round on 2026-11-07)."""
    blob = " ".join(x for x in (product_type, title, _from_slug(url) if url else None) if x).lower()
    if any(k in blob for k in ("combo", "integrated", "propulsion", "power system", "air gear", "airgear")):
        return "powertrain"
    if any(k in blob for k in ("prop", "blade")):
        return "propeller"
    if any(k in blob for k in (" esc", "esc ", "flame", "alpha", "thunder", "speed controller")) or blob.startswith("esc"):
        return "esc"
    if re.search(r"\bkv\s?\d{2,}\b", blob) or "motor" in blob:
        return "motor"
    return None


_BLADES_LINE = re.compile(r"^\s*(\d+)\s*-?\s*blades?\b", re.I)  # 'T-MOTOR Series: 2blades-separated' (the G27*8.8 page)
_PCS_PER_PAIR = re.compile(r"(?<![\d.])(\d+)\s*pcs\s*/\s*pair\b", re.I)  # 'G27*8.8 UAV Propellers 4PCS/Pair'


def propeller_counts(fields: dict, unmapped: dict[str, str], title: str | None) -> tuple[dict[str, int], dict[str, str]]:
    """A T-Motor propeller's blades and propellers per pack as its page prints them, with a note each: the blades from a line whose
    value opens with the count ('T-MOTOR Series: 2blades-separated' gives 2), one count every such line agrees on; the pack from the
    title's pieces per pair ('4PCS/Pair') when the pieces are the pair's blades (4 pieces of 2-blade propellers is one pair, 2
    propellers). A field the parse typed stands; nothing else is read."""
    out: dict[str, int] = {}
    notes: dict[str, str] = {}
    blades = fields.get("blades")
    if blades is None:
        said = {(k, v, int(m.group(1))) for k, v in unmapped.items() if (m := _BLADES_LINE.match(v))}
        counts = {n for *_, n in said}
        if len(counts) == 1:
            blades = counts.pop()
            out["blades"] = blades
            notes["blades"] = "blades {} as printed in {}".format(blades, " and ".join(sorted(f"'{k}: {v}'" for k, v, _ in said)))
    pieces = {int(m.group(1)) for m in _PCS_PER_PAIR.finditer(title or "")}
    if fields.get("units_per_pack") is None and blades and len(pieces) == 1 and pieces == {2 * int(blades)}:
        out["units_per_pack"] = 2
        notes["units_per_pack"] = f"units_per_pack 2: the title '{title}' sells one pair, {2 * int(blades)} pieces of {int(blades)}-blade propellers"
    return out, notes


def _counted(rec: CandidateRecord, category: str, name: str | None) -> CandidateRecord:
    """The record with a propeller page's blades and propellers per pack as the page prints them (`propeller_counts`), each with its note;
    any other part as it is."""
    if category == "propeller":
        values, notes = propeller_counts(rec.fields, rec.unmapped, name)
        for f, v in values.items():
            rec.fields[f] = v
            rec.field_note[f] = notes[f]
    return rec


def _held_if_no_part(rec: CandidateRecord, cap: RawCapture, content: bytes, category: str, name: str | None) -> CandidateRecord:
    """The record held when the product's name names no aircraft part (`NOT_PARTS`), whatever category it was filed under: an entry named
    before the rule ('motor' from the host), or a manual the page passed its name to ('esc'). The name is the one handed over (the
    frontier's title, a linked file's page title), else, on an HTML page, the page's own JSON-LD Product name."""
    label = name
    if label is None and capture_format(cap) == "html":
        label = page_text(page_product(content.decode("utf-8", "replace"), cap.url).get("name"))
    word = no_part_word(label)
    if word:
        rec.notes.append(f"{HELD_PREFIX}the product name '{label}' names no aircraft part ('{word}'), whatever the category it was filed "
                         f"under ({category}); capture saved, a human names the part")
    return rec


class TMotorAdapter(SourceAdapter):
    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """The engine's parse, and on a propeller page the blades and the propellers per pack the page prints (`propeller_counts`). A
        product whose name names no aircraft part (`NOT_PARTS`: the V LINK data box) is held whatever category it was filed under
        (`_held_if_no_part`)."""
        return _held_if_no_part(_counted(super().parse_specs(cap, content, category, mpn, name), category, name), cap, content, category, name)

    def category_of(self, url=None, product_type=None, title=None, tags=()):
        """T-Motor's own words (`keyword_category`: product type, title, the URL's last path segment), else the shared guess (the
        URL's path, `url_text`). Neither reads the host, of a full or a protocol-relative URL, so the 'motor' in store.tmotor.com
        names no part (SCR-052). A product type, title or slug that holds a no-part word (`NOT_PARTS`: 'data box', 'data
        acquisition') names no category, whatever part it names beside it (the V LINK data box's 'ESC'), so the record is held."""
        if no_part_word(product_type, title, _from_slug(url) if url else None):
            return None
        return keyword_category(url, product_type, title) or super().category_of(url, product_type, title, tags)

    def parse_many(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> list[CandidateRecord]:
        """A store page lists the KV variants of one motor (MN805-S: KV120, 150, 170), each with its own specification block and its
        own test sweeps, the 'Type' cell naming the variant: one candidate per variant through the engine (`ingest_variants`), named
        by the page's MPN with the variant's KV. A page of one variant, or of a part without a KV, gives the one record `parse_specs`
        gives. `jobs.refresh_specs` and `jobs.reparse` call this."""
        return [_held_if_no_part(_counted(r, category, name), cap, content, category, name)
                for r in ingest_variants(cap, content, category, self.brand or self.publisher, mpn, self.publisher, self.publisher_class, self.licence, name)]

    def mpn_of(self, title, sku=None, handle=None):
        """The code a title, else the handle, prints (its KV name, propeller size or ESC name), else the model code the title opens
        with ('MN1325 ...') or its series and inch size ('HEP-S 18" ...'), else the SKU's: the store prints one SKU on several
        products' pages, so the SKU comes last. A combo's title keeps 'Combo' after the code ('U15XL KV38 Combo'), another part
        than its motor."""
        combo = bool(title and COMBO.search(title))

        def named(val: str) -> str:
            return f"{val} Combo" if combo and not COMBO.search(val) else val

        for text, from_slug in ((title, False), (handle, True)):
            if not text:
                continue
            t = _from_slug(text) if from_slug or text.endswith(".html") else text.strip()
            m = KV_RULE.search(t) or PROP_RULE.search(t) or ESC_RULE.search(t)
            if m:
                val = named(re.sub(r"\s+", " ", m.group(1)).strip())
                return val.upper() if from_slug else val
        if title and (code := MODEL_RULE.match(title.strip())) is not None:
            return named(code.group(1))
        if title and (series := SERIES_INCH.match(title.strip())) is not None:
            return named(f"{series.group(1)} {series.group(2)}")
        if sku:
            m = KV_RULE.search(sku) or PROP_RULE.search(sku) or ESC_RULE.search(sku)
            if m:
                return re.sub(r"\s+", " ", m.group(1)).strip()
        return sku or None


class TMotorUavAdapter(SourceAdapter):
    """uav-en.tmotor.com: listing pages name the products; product pages hold pictures of the tables (see the module docstring)."""

    transcriber: Callable[[str], dict] | None = None  # injected in tests; None = the gated transcriber when ANTHROPIC_API_KEY is set

    def category_of(self, url=None, product_type=None, title=None, tags=()):
        if no_part_word(product_type, title):  # T-Motor's no-part words, as on the store (SCR-059)
            return None
        if url:
            m = re.search(r"/\d{4}/([A-Za-z_-]+)_\d{4}/\d+\.html", url)
            if m:
                series = m.group(1).lower()
                for cat, names in UAV_SERIES.items():
                    if series in names:
                        return cat
        # the numeric URL names nothing, so the words come from the product type and title only
        return keyword_category(None, product_type, title) or super().category_of(None, product_type, title, tags)

    def mpn_of(self, title, sku=None, handle=None):
        """The listing's product name ('MN601-S', 'U8II PRO') is T-Motor's own part family name; the numeric URL names nothing."""
        return uav_title(title) if title and title.strip() else (sku or None)

    def index_entries(self, body: str, seed: str, base: str | None = None) -> list[tuple[str, dict]]:
        """Every UAV product of a category listing with its title, MPN and category. `base` is not read: the listing's anchors are
        matched as full URLs (`UAV_LIST_ANCHOR`), so no link of the page is relative."""
        seen: dict[str, dict] = {}
        for m in UAV_LIST_ANCHOR.finditer(body):
            url, title = urljoin(seed, m.group(1)), uav_title(m.group(2))
            if url in seen or not self.is_product_url(url):
                continue
            seen[url] = {"title": title, "mpn": self.mpn_of(title), "category": self.category_of(url, title=title)}
        return list(seen.items())

    def table_images(self, html: str, url: str) -> list[str]:
        """The pictures of the page's Parameter tab (specification blocks, test tables, graphs), in page order, without the
        technical drawing and the packing list; empty when the tab carries an HTML table (the parser reads it) or is absent."""
        m = UAV_PARAMETER_TAB.search(html)
        if not m or "<table" in m.group(1):
            return []
        tab = UAV_DRAWING_BOXES.sub("", m.group(1))
        out: list[str] = []
        for tag in IMG_TAG.findall(tab):
            src = IMG_SRC.search(tag)
            if src and not IMG_DRAWING.search(tag):
                u = urljoin(url, src.group(1))
                if u not in out:
                    out.append(u)
        return out

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None, images=()) -> CandidateRecord:
        transcriber = self.transcriber
        if transcriber is None and os.environ.get("ANTHROPIC_API_KEY"):
            from ...gated.anthropic_api import transcribe

            transcriber = transcribe
        return ingest_capture(cap, content, category, self.brand or self.publisher, mpn, self.publisher, self.publisher_class, self.licence, name,
                              table_images=list(images), transcriber=transcriber)


TMOTOR = register(TMotorAdapter(
    name="tmotor", hosts=("store.tmotor.com",), publisher="T-Motor", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=tuple(STORE + c for c in MULTIROTOR_CATEGORIES),
    product_url_patterns=(r"store\.tmotor\.com/product/[A-Za-z0-9_.-]+\.html", r"store\.tmotor\.com/goods\.php\?id=\d+"), brand="T-Motor", status="built",
    note="terms silent, robots allowed (CMS, search, goods.php and sort-order paths barred; read 2026-11-07); HTML spec and test tables on the store pages "
         "(verified 2026-10-10); 20 multirotor category seeds, single-page categories, relative product links under <base href>; one candidate per KV "
         "variant a page lists (parse_many)"))

TMOTOR_UAV = register(TMotorUavAdapter(
    name="tmotor_uav", hosts=("uav-en.tmotor.com",), file_hosts=("en.tmotor.com",), publisher="T-Motor", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER,
    platform="custom", licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(UAV_PRODUCT.pattern,),
    brand="T-Motor", status="placeholder",
    note="terms silent, no robots.txt; server-rendered listing and product pages; test tables are pictures on en.tmotor.com read through the Anthropic API "
         "(derivation extracted_image) or HTML tables on the newer pages; no seeds until the image route passes its validation (CAT-012)",
    extra={"seeds_when_validated": tuple(UAV + p for p in UAV_MOTOR_LISTS)}))
