"""EMAX (SCR-014): two hosts of EMAX YINYAN MODEL LTD. shop.emaxmodel.com is a Shopify store (products.json: vendor 'Emax', motors typed
'Motor', one variant per KV with EMAX's product code as SKU) whose motor pages carry a 'Shared mechanical specification' table (weight,
dimensions, mounting, shaft, lead), a 'By KV option' table whose row keys are the KV values ('800KV': '6–8S · 8–10″ prop · 58mΩ · 1.5A
idle at 10V') and, per KV, a <details> load-test section (its <summary> names the KV) that opens with label/value facts (battery cells,
recommended prop, idle current, resistance, peak current, max power) and holds one table per propeller, the propeller named in the <h3>
above each table (18 tables on the ECO II 3210 page, 2026-10-10). `parse_many` gives one candidate per KV: the shared fields, the KV row
typed through the engine's `typed_fields`, the section's facts for what the row leaves out (peak current, max power) and the section's
thrust tables; a table outside every section is filed only when the page has a single KV. `parse_specs` is the one-record view of the
page outside its KV sections: it picks no KV, so no winding's tables or facts are filed on it, and a note names the sections left out.
A shop page that sells several variants carries a variant picker ('<label>KV:<span>730KV</span></label><select>' offering 730KV and
830KV on the ECO II 2814 page, 'Color', 'Prop Size: 16x10' elsewhere, and the pickers of the related products below): the shopper's
current choice among alternatives, never read (the engine's `spec_pairs` reads no form control or its caption). Above the picker the
theme prints the product code and stock of the variant the page has selected ('Product Code: 0101096182' and 'Availability: In stock'
under a picker showing 800KV on the ECO II 3210 page, whose 900KV is 0101096183), and its script rewrites both when a shopper picks
another variant. A sold-out page has no product form and no picker, so the variants are read from the storefront's analytics line,
which lists every variant with its SKU on every product page (`selected_variant`): only a record that is the selected variant carries
those lines (`SelectedVariant`), and every other record of the page leaves them out with a note naming each line. The shop sells
each winding of some series on its own page ('E3 Series 0702B-30000KV' and '-27000KV'), so `mpn_of` keeps the one KV a title names in
the MPN ('E3-0702B-30000KV'), and `parse_specs` files a motor whose frontier MPN predates that rule under the MPN with its name's KV
(`kv_mpn`).
emaxmodel.com is a static product directory (sitemap on 2026-10-10: 59 motor, 52 control, 37 propeller detail pages) whose
pages are server-rendered shells (name, KV options, SKUs, a four-row <dl>) that load their tables from data/motor-<slug>.js (a structured
route for a later round). Terms silent on both hosts (custom terms, no automation or copying clause), robots allowed."""
from __future__ import annotations

import json
import re
from typing import NamedTuple
from urllib.parse import parse_qs, urlsplit

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, make_source
from rotorforge_engine.catalog.ingest.html_tables import (
    first_statements,
    kv_figures,
    max_current_from_tables,
    name_kv,
    repeated,
    spec_pairs,
    spec_statements,
    thrust_tables,
    typed_fields,
)
from rotorforge_engine.catalog.ingest.normalise import canonical_key
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

# series + stator code: 'ECOII 3210', 'ECO II 2207', 'eco-ii-2004', 'E3 Series 0702B', 'e3-series-0702b', 'MT2213', 'gtii-2212t', 'RSII 2306'
SERIES_CODE = re.compile(r"\b(ECO\s*-?\s*(?:III|II|I)?|E3|RS\s*-?\s*(?:II)?|MT|GT\s*-?\s*(?:II)?|XA|LS|AVAN)\s*-?\s*(?:series\s*-?\s*)?(\d{4}[A-Z]{0,2})\b", re.I)
SERIES_MPN = re.compile(r"[A-Z0-9]+-\d{4}[A-Z]{0,2}")  # the MPN `mpn_of` makes from a series code ('ECOII-3210', 'E3-0702B'), without a KV
DETAIL_PAGES = {"motor-detail-dark.html": "motor", "propeller-detail-dark.html": "propeller", "control-detail-dark.html": "control"}
# the figures below take any number of digits: a heavy-lift winding below 100 KV, an idle current stated at 100 V or more
KV_ROW = re.compile(r"^(\d+)\s*KV$", re.I)  # the row keys of the 'By KV option' table
KV_IN_TEXT = re.compile(r"(?<![\d.])(\d+)\s*KV\b", re.I)
PIECES = re.compile(r"\s*[·|;]\s*")  # the separators inside a 'By KV option' cell
AT_VOLTS = re.compile(r"(?:@|\bat)\s*(\d+(?:\.\d+)?)\s*V\b", re.I)
# the shop theme's lines that state the variant the page has selected: its product code ('Product Code: 0101096182', the variant's SKU) and
# its stock ('Availability: In stock'); the theme's script rewrites both when a shopper picks another variant
VARIANT_LINES = "#product_sku, .variant-sku, .variation-availability"
VARIANT_SKU = "#product_sku [itemprop=sku], .variant-sku .sku"  # the product code those lines print
# the storefront's analytics line, on every product page in stock or sold out: every variant of the page's product with its title and SKU
# ('var meta = {"product": {..., "variants": [{..., "public_title": "800KV", "sku": "0101096182"}, ...]}, ...};')
STOREFRONT_META = re.compile(r"^\s*var meta = ", re.M)
# the product form's variant select: one <option> per variant, the selected one marked; the theme leaves the form out of a sold-out page
VARIANT_SELECT = "#product-form select[name=id]"


def detail_page(url: str | None) -> tuple[str, str] | None:
    """(kind, slug) for an emaxmodel.com detail page URL; None for anything else."""
    if not url or "emaxmodel.com" not in url or "shop.emaxmodel.com" in url:
        return None
    parts = urlsplit(url)
    page = parts.path.rsplit("/", 1)[-1]
    if page not in DETAIL_PAGES:
        return None
    values = [v[0] for v in parse_qs(parts.query).values() if v]
    return DETAIL_PAGES[page], (values[0] if values else "")


def kv_mpn(code: str, text: str | None) -> str:
    """`code` with the one KV `text` names after it ('E3-0702B' and 'EMAX E3 Series 0702B-30000KV Brushless Motors' give
    'E3-0702B-30000KV'): the shop sells each winding of a series and stator on its own page, and two windings are two parts. A text
    naming several KVs or none, and a code that already names a KV, leave the code as it is."""
    kv = name_kv(text)
    return code if kv is None or kv_figures(code) else f"{code}-{kv:g}KV"


def kv_rows(pairs: dict[str, str]) -> dict[int, tuple[str, str]]:
    """The 'By KV option' rows among a page's key/value pairs, by KV: {800: ('800KV', '6–8S · 8–10″ prop · 58mΩ · 1.5A idle at 10V'), ...}."""
    out: dict[int, tuple[str, str]] = {}
    for k, v in pairs.items():
        m = KV_ROW.match(k.strip())
        if m:
            out.setdefault(int(m.group(1)), (k.strip(), v))
    return out


def kv_row_pairs(kv_label: str, text: str) -> tuple[dict[str, str], list[str]]:
    """One 'By KV option' row as key/value strings the engine's normaliser knows, each piece told by its unit: resistance (Ω), idle current
    ('idle', 'no load'), propeller (″, inch or 'prop'), cells (a count followed by S). Pieces with no recognisable unit come back raw."""
    raw = {"KV": kv_label}
    left: list[str] = []
    for piece in PIECES.split(text):
        p = piece.strip()
        if not p:
            continue
        low = p.lower()
        if "ω" in low or "ohm" in low:
            key = "Internal Resistance"
        elif "idle" in low or "no load" in low or "no-load" in low:
            key = "No Load Current"
        elif "″" in p or '"' in p or "inch" in low or "prop" in low:
            key = "Recommended Prop"
        elif re.search(r"\d\s*s\b", low):
            key = "Lipo Cells"
        else:
            left.append(p)
            continue
        raw.setdefault(key, p)
    return raw, left


def kv_sections(soup) -> dict[int, str]:
    """{KV: the HTML of the <details> sections whose own <summary> names that one KV}, taken out of the parsed page `soup`. The shop theme
    puts each KV's load-test block in a <details>; a <details> inside a KV section belongs to that section, a <summary> that names several
    KVs heads no KV's section, and a section an excerpt cuts off runs to the end of the document."""
    sections: dict[int, str] = {}
    taken: list = []
    for d in soup.find_all("details"):
        if any(p is t for p in d.parents for t in taken):
            continue
        summary = d.find("summary", recursive=False)
        kvs = {int(k) for k in KV_IN_TEXT.findall(summary.get_text(" ", strip=True))} if summary is not None else set()
        if len(kvs) == 1:
            kv = kvs.pop()
            sections[kv] = sections.get(kv, "") + str(d)
            taken.append(d)
    for d in taken:
        d.extract()
    return sections


class SelectedVariant(NamedTuple):
    """The variant a shop page has selected and the lines that state it (`selected_variant`): the variants of the page's product as
    (title, SKU), the selected one's title (None when the page does not show which), the product code the lines print, and the lines as
    raw pairs (`VARIANT_LINES`: 'Product Code': '0101096182', 'Availability': 'In stock')."""

    variants: list[tuple[str | None, str | None]]
    title: str | None
    code: str | None
    lines: dict[str, str]

    def owns(self, kv: float | None, records: int, mpn: str | None = None) -> bool:
        """True when a record read from the page is the selected variant, so the lines are its: the page sells one variant and gives that
        one record; or the record's MPN is the product code the lines print (a record named by that variant's code); or the record's KV
        is the one KV the selected variant's title names, and no other variant names it."""
        if len(self.variants) <= 1:
            return records == 1
        if mpn and self.code and mpn == self.code:
            return True
        titles = [t for t, _ in self.variants]
        return kv is not None and kv_figures(self.title) == [kv] and sum(kv in kv_figures(t) for t in titles) == 1

    def left_out(self) -> list[str]:
        """One note per line a record that is not the selected variant leaves out."""
        titles = ", ".join(t or "untitled" for t, _ in self.variants)
        if len(self.variants) <= 1:
            whose = "the one product the page sells"
        elif self.title:
            whose = f"the variant the page has selected ({self.title}; it sells {titles})"
        else:
            whose = f"one of the variants the page sells ({titles})"
        return [f"left out: the '{k}' line states {whose}, not this record" for k in self.lines]


def selected_variant(soup, html: str) -> SelectedVariant:
    """The variant the page `soup` (parsed from `html`) has selected and the lines that state it. The variants come from the storefront's
    analytics line (`STOREFRONT_META`), which lists every variant with its title and SKU on a sold-out page too, else from the product
    form's variant select (titles only), else the page sells one product. The selected variant is the one whose SKU is the product code
    the lines print, when exactly one variant has it, else the option the variant select marks selected (the first when none is marked,
    as a browser shows it), else unknown. The lines (`VARIANT_LINES`) are read through the engine's `spec_pairs`."""
    variants: list[tuple[str | None, str | None]] = []
    m = STOREFRONT_META.search(html)
    if m:
        try:
            meta, _ = json.JSONDecoder().raw_decode(html, m.end())
            listed = meta["product"]["variants"]
            variants = [(v.get("public_title") or None, v.get("sku") or None) for v in listed if isinstance(v, dict)]
        except (ValueError, KeyError, TypeError):
            variants = []
    select = soup.select_one(VARIANT_SELECT)
    options = select.find_all("option") if select is not None else []
    if not variants:
        variants = [(o.get_text(" ", strip=True), None) for o in options]
    shown = soup.select_one(VARIANT_SKU)
    code = (shown.get_text(strip=True) or None) if shown is not None else None
    hits = [t for t, sku in variants if code and sku == code]
    chosen = next((o for o in options if o.has_attr("selected")), options[0] if options else None)
    title = hits[0] if len(hits) == 1 else chosen.get_text(" ", strip=True) if chosen is not None else None
    lines: dict[str, str] = {}
    for el in soup.select(VARIANT_LINES):
        for k, v in spec_pairs(str(el)).items():
            lines.setdefault(k, v)
    return SelectedVariant(variants, title, code, lines)


class ShopPage(NamedTuple):
    """A shop page split for reading (`shop_page`): its KV load-test sections, the variant it has selected with that variant's lines
    (`SelectedVariant`), the page without its sections (`shared`: the page itself when it has none) and the page without its sections
    and without the selected variant's lines (`bare`)."""

    sections: dict[int, str]
    selected: SelectedVariant
    shared: str
    bare: str


def shop_page(html: str) -> ShopPage:
    """The shop page `html` split for reading (`ShopPage`): the KV sections (`kv_sections`), the selected variant and its lines
    (`selected_variant`), the lines taken out of `bare`."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    sections = kv_sections(soup)
    shared = str(soup) if sections else html
    selected = selected_variant(soup, html)
    found = soup.select(VARIANT_LINES)
    ids = {id(el) for el in found}
    for el in [el for el in found if not any(id(p) in ids for p in el.parents)]:
        el.decompose()
    return ShopPage(sections, selected, shared, str(soup) if found else shared)


def section_facts(section_html: str) -> dict[str, str]:
    """The label/value facts that open a KV's load-test section, as raw pairs: '<div class="lt-meta"><small>Peak current (spec)</small>
    <strong>59.4A</strong></div>' → {'Peak current (spec)': '59.4A'} (battery cells, recommended prop, idle current, resistance, peak
    current, max power on the ECO II 3210 page). The first statement of a label wins."""
    from bs4 import BeautifulSoup

    facts: dict[str, str] = {}
    for meta in BeautifulSoup(section_html, "lxml").select(".lt-meta"):
        label, value = meta.find("small"), meta.find("strong")
        if label is not None and value is not None and label.get_text(strip=True) and value.get_text(strip=True):
            facts.setdefault(label.get_text(" ", strip=True), value.get_text(" ", strip=True))
    return facts


def io_voltage(raw: dict[str, str]) -> float | None:
    """The voltage a no-load current is stated at ('1.5A idle at 10V', '1.5A @ 10V'), read from the raw pair the normaliser types as io_a."""
    for k, v in raw.items():
        m = AT_VOLTS.search(v) if canonical_key(k, "motor") == "io_a" else None
        if m:
            return float(m.group(1))
    return None


class EMAXAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        pt = (product_type or "").strip().lower()
        if pt in ("motor", "motors", "brushless motor"):
            return "motor"
        if pt in ("propeller", "propellers", "props"):
            return "propeller"
        hit = detail_page(url)
        if hit:
            kind, slug = hit
            if kind != "control":
                return kind
            words = set(slug.split("-"))
            if "aio" in words or "all-in-one" in slug or ("flight" in words and "esc" in words) or ("blheli32" in slug and "f4" in words):
                return "stack"
            if "vtx" in words:
                return "vtx"
            if "flight-controller" in slug or words & {"f4", "f7", "f405", "f722", "h7"}:
                return "flight_controller"
            if "esc" in words:
                return "esc"
            return None
        if url and "emaxmodel.com/" in url and "shop.emaxmodel.com" not in url:
            return None  # servo, fpv (finished aircraft), openipc, txrx detail pages and category pages are not parts
        return super().category_of(url, product_type, title, tags)

    def handle_from_url(self, url: str) -> str | None:
        """A directory page names its product in the query ('motor-detail-dark.html?motor=eco-ii-2207' gives 'eco-ii-2207', SCR-047);
        any other URL is named by its path's last segment without the query (`url_handle`)."""
        hit = detail_page(url)
        return (hit[1] or None) if hit else super().handle_from_url(url)

    def mpn_of(self, title, sku=None, handle=None):
        for text in (title, handle):
            if text:
                m = SERIES_CODE.search(text)
                if m:
                    return kv_mpn(f"{re.sub(r'[\s-]+', '', m.group(1)).upper()}-{m.group(2).upper()}", text)
        return sku or None  # EMAX's own product code (e.g. 0112012047) when the title names no motor series

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """One record for the page through the engine's parsers, read without its KV load-test sections (`kv_sections`): a section
        holds one winding's tables and facts, and this record carries no KV to give them, so they are left out and a note names them
        (one candidate per KV is `parse_many`'s). A page without such sections is read whole. The product code and stock lines state
        the variant the page has selected (`SelectedVariant`): the record takes them only when it is that variant (the page sells one,
        the record's MPN is the code the lines print, or the KV the record's name states is the selected variant's alone), else the page
        is read without them and a note names each line left out. A motor whose series-code MPN names no KV while its name names one
        ('E3-0702B' for 'EMAX E3 Series 0702B-30000KV Brushless Motors', a frontier entry named before `mpn_of` kept the KV) is filed
        under the MPN with that KV (`kv_mpn`), so the shop's pages of two windings are two parts; an MPN that is EMAX's product code (one
        per product) stays as it is."""
        if category == "motor" and SERIES_MPN.fullmatch(mpn or ""):
            mpn = kv_mpn(mpn, name)
        html = content.decode("utf-8", "replace")
        page = shop_page(html)
        owns = page.selected.owns(name_kv(name, mpn), 1, mpn)
        body = page.shared if owns else page.bare
        rec = super().parse_specs(cap, content if body is html else body.encode(), category, mpn, name)
        if page.sections:
            n = sum(len(thrust_tables(s)) for s in page.sections.values())
            rec.notes.append(f"load-test sections of {', '.join(f'{kv}KV' for kv in page.sections)} not read ({n} thrust table(s)): this one record carries "
                             "no KV to give them; parse_many gives one candidate per KV")
        if not owns:
            rec.notes += page.selected.left_out()
        return rec

    def parse_many(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> list[CandidateRecord]:
        """A shop motor page with a 'By KV option' table → one candidate per KV, named `<mpn>-<KV>` (an MPN that names the KV already is
        kept as it is): the fields of the page outside the KV
        sections (the shared mechanical table), the KV row (kv, cells, propeller range, Rm, Io at its stated voltage), the facts of the KV's
        own <details> section for what the row leaves out (peak current, max power) and that section's thrust tables, every value typed
        through `typed_fields`. The product code and stock lines state the variant the page has selected (`SelectedVariant`): they join
        the shared pairs of that variant's candidate alone, and every other candidate leaves them out with a note naming each line. A
        variant whose section states no maximum current gets the largest current its own tables show, filed as computed
        (`max_current_from_tables`, as `parse_component_page` does). Any other page → the one record `parse_specs` gives.
        `jobs.refresh_specs` calls this."""
        if category != "motor":
            return [self.parse_specs(cap, content, category, mpn, name)]
        page = shop_page(content.decode("utf-8", "replace"))
        statements = spec_statements(page.bare)
        pairs, repeats = first_statements(statements), repeated(statements)  # a key stated twice with different readings is typed from neither
        variants = kv_rows(pairs)
        if not variants:
            return [self.parse_specs(cap, content, category, mpn, name)]
        shared_pairs = {k: v for k, v in pairs.items() if not KV_ROW.match(k.strip())}
        shared_notes: list[str] = []
        shared, shared_unmapped = typed_fields(shared_pairs, "motor", shared_notes, repeats)
        loose = thrust_tables(page.bare)
        src = make_source(cap.url, self.publisher, self.publisher_class, self.licence, retrieved_at=cap.fetched_at)
        brand = self.brand or self.publisher
        out: list[CandidateRecord] = []
        for kv, (label, text) in variants.items():
            named = name_kv(mpn) == kv  # an MPN that already names this KV (`kv_mpn`) is the variant's own
            own_mpn = mpn if named else f"{mpn}-{label.upper().replace(' ', '')}"
            owns = bool(page.selected.lines) and page.selected.owns(kv, len(variants), own_mpn)
            typing_notes: list[str] = []
            if owns:  # the selected variant's lines are this candidate's, read with the shared pairs (a key the shared pairs state keeps their value)
                base, base_unmapped = typed_fields(shared_pairs | {k: v for k, v in page.selected.lines.items() if k not in shared_pairs}, "motor", typing_notes,
                                                   repeats)
            else:
                base, base_unmapped, typing_notes = shared, shared_unmapped, list(shared_notes)
            raw, left = kv_row_pairs(label, text)
            own, own_unmapped = typed_fields(raw, "motor", typing_notes)
            section = page.sections.get(kv)
            facts = section_facts(section) if section else {}
            stated, stated_unmapped = typed_fields(facts, "motor", typing_notes)
            fields = dict(base) | stated | own  # the KV row wins; the section's facts fill what the row leaves out
            at = io_voltage(raw) if "io_a" in own else io_voltage(facts) if "io_a" in stated else None
            if at is not None:
                fields["io_at_v"] = at
            tables = thrust_tables(section) if section else (loose if len(variants) == 1 else [])
            unmapped = dict(base_unmapped) | stated_unmapped | own_unmapped
            if left:
                unmapped[f"{label} option"] = " · ".join(left)
            rec = CandidateRecord(category="motor", brand=brand, mpn=own_mpn, name=f"{brand} {mpn}" + ("" if named else f" {label}"),
                                  fields=fields, derivation=Derivation.PARSED_HTML, thrust_tables=tables, unmapped=unmapped, source=src, capture=cap)
            rec.notes.append(f"EMAX shop page: shared mechanical table gave {', '.join(sorted(shared)) or 'no typed field'}; the 'By KV option' row {label} gave "
                             f"{', '.join(sorted(own)) or 'no typed field'}")
            if section:
                added = sorted(set(stated) - set(own) - set(base))
                rec.notes.append(f"the {label} load-test section gave {len(tables)} thrust table(s), the propeller named in the heading above each table, and its facts "
                                 f"added {', '.join(added) or 'nothing the row lacks'}")
            elif len(variants) == 1 and loose:
                rec.notes.append(f"{len(tables)} thrust table(s) from the page's single-KV load tests, the propeller named in the heading above each table")
            else:
                rec.notes.append(f"no load-test section for {label} on this capture: no thrust tables")
            max_current_from_tables(rec.fields, tables, rec.field_derivation, rec.notes, f"the {label}")
            if loose and len(variants) > 1:
                rec.notes.append(f"{len(loose)} thrust table(s) outside every KV section: not filed, no KV to attach them to")
            rec.notes += typing_notes
            if not owns:
                rec.notes += page.selected.left_out()
            out.append(rec)
        return out


EMAX = register(EMAXAdapter(
    name="emax", hosts=("shop.emaxmodel.com", "emaxmodel.com"), publisher="EMAX", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="shopify",
    licence=Licence.UNKNOWN, route=AccessRoute.STRUCTURED, seeds=("https://shop.emaxmodel.com/products.json", "https://emaxmodel.com/sitemap.xml"), file_hosts=("cdn.shopify.com",),
    product_url_patterns=(r"shop\.emaxmodel\.com/(?:collections/[a-z0-9-]+/)?products/[a-z0-9-]+", r"(?<!shop\.)emaxmodel\.com/(?:motor|control|propeller)-detail-dark\.html\?[a-z]+=[a-z0-9-]+"),
    brand="EMAX", status="built", extra={"directory_host": "emaxmodel.com", "directory_data": "data/motor-<slug>.js"},
    note="terms silent on both hosts, robots allowed (register 2026-10-10); shop motor pages: one candidate per KV (parse_many) with mass_g, mount_patterns and mount_screw from the "
         "shared table, kv, cells, prop range, rm_ohm, io_a and io_at_v from the 'By KV option' row, max_current_a and max_power_w from the facts of the KV's <details> section and "
         "that section's thrust tables, the propeller named in the <h3> above each table; 'Prop shaft', 'Bearing shaft', 'Motor dimensions', 'Framework' and 'Motor lead' stay raw; "
         "the one-record view (parse_specs) reads the page outside its KV sections; a shop page's variant picker ('KV: 730KV' over a <select>) is never read, and "
         "the product code and stock lines printed for the variant the page has selected (the storefront's analytics line lists every variant with its SKU, on a sold-out "
         "page too) go to that variant's record alone; an "
         "MPN keeps the one KV its title names ('E3-0702B-30000KV'); the directory pages load their tables from data/motor-<slug>.js (a structured route for a "
         "later round) and their 'KV Options' line lists every KV and stays raw"))

ADAPTERS = (EMAX,)
