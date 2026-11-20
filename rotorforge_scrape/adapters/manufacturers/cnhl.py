"""CNHL / ChinaHobbyLine (SCR-013, batch B): a Shopify store, so discovery is `products.json` (structured) and a product page
carries the specification tables the engine's HTML parser reads (Capacity, Nominal Voltage, Cell Count, Discharge Rating,
Output Connector, Dimensions, Approx. Weight, Stock Number): the normaliser maps capacity, cells, C rating, connector,
dimensions and mass, and the chemistry comes from a chemistry row or, filed as stated with a note, the product title
(`normalise.derive_fields`); the nominal voltage stays raw beside a stated cell count. The
pages also carry column tables, whose first row names columns ('Version | Nominal Energy | Dimensions | Approx. Weight'):
their rows are records, not key/value pairs, and the engine's pair reader would read a four-cell header row as two pairs,
so `parse_specs` drops them before the engine reads the page (`without_column_tables`). Variants are warehouses (US /
Global / EU / AU) and the SKU is CNHL's stock number plus the warehouse token ('2201206PZ US'): the MPN is the stock number
alone. The store also sells other makers' parts under their own names (Hobbywing ESCs and BECs, ISDT chargers): a page whose maker
line names another maker ('Brand: Hobbywing'), or whose title opens with one (`OTHER_MAKERS`), is held as a reseller copy, never filed
as CNHL's part (`resold_maker`). Terms silent (two documents, both CNHL's own text), robots allow (register 2026-10-10)."""
from __future__ import annotations

import re

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX, ingest_capture
from rotorforge_engine.catalog.ingest.html_tables import spec_pairs
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, page_text

PRODUCT_TYPE_TO_CATEGORY = {"lipo": "battery", "li-ion": "battery", "liion": "battery", "lihv": "battery", "battery": "battery", "charger": "charger"}
NOT_PARTS = ("toys", "toy", "rc models", "cars", "car", "boat", "accessor")  # CNHL also sells RC cars and boats: not catalogue parts
STOCK_NUMBER = re.compile(r"^\s*([0-9]{4,}[A-Z0-9]*)(?:\s+(?:US|GL|EU|AU|CA|UK|CN\d?))?\s*$", re.I)
# the makers whose parts CNHL's store sells under their own names, as its titles open (products.json, 2026-11-07: 116 Hobbywing, 27 ISDT,
# 4 Hstar, 1 ZOHD); CNHL resells them, and a reseller page is no source (DECISIONS.md section 6): the maker's own documentation is
OTHER_MAKERS = ("Hobbywing", "ISDT", "Hstar", "ZOHD")
_OTHER_MAKER_TITLE = re.compile(r"^\s*(" + "|".join(OTHER_MAKERS) + r")\b", re.I)
_OWN_NAMES = re.compile(r"\b(?:CNHL|China\s*Hobby\s*Line)\b", re.I)  # CNHL's own names, alone or beside a partner's ('CNHL / AviNationRC')
_MAKER_KEYS = ("brand", "brand name", "manufacturer")
_TITLE_TAG = re.compile(r"<title\b[^>]*>(.*?)</title>", re.S | re.I)


def page_title(page: str) -> str | None:
    """The page's <title> as text ('Hobbywing FlyFun 110A 14S HV OPTO V5 ESC for RC Aircraft — ChinaHobbyLine'), None without one."""
    m = _TITLE_TAG.search(page)
    return page_text(m.group(1)) if m else None


def resold_maker(title: str | None, pairs: dict[str, str]) -> str | None:
    """Why a CNHL page is another maker's part, quoting the page: its own maker line naming a maker without CNHL ('Brand: Hobbywing',
    'Brand: Wen Nan Feng / WNF'), else a title that opens with a maker CNHL's store resells ('Hobbywing FlyFun 110A ...'); None for a
    page of CNHL's own part ('Brand: CNHL / AviNationRC' names CNHL beside its partner)."""
    for k, v in pairs.items():
        if re.sub(r"\s+", " ", k.strip().lower().rstrip(":")) in _MAKER_KEYS and v.strip() and not _OWN_NAMES.search(v):
            return f"the page's maker line '{k.strip()}: {v.strip()}' names another maker than CNHL"
    m = _OTHER_MAKER_TITLE.match(title or "")
    if m:
        return f"the title '{title}' names {m.group(1)} as the part's maker"
    return None


def without_column_tables(html: str) -> tuple[str, int]:
    """(the page without its column tables, how many were dropped). A table whose first row is a header row (inside <thead>, or all
    <th>) of three or more column names holds records, not pairs; a header that repeats a pair of columns ('Item | Value | Item |
    Value') heads pair rows, so only that row is dropped. Two-column tables are kept as they are."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    dropped = 0
    for table in soup.find_all("table"):
        head = table.find("thead")
        first = (head or table).find("tr")
        if first is None:
            continue
        cells = first.find_all(["td", "th"])
        if len(cells) < 3 or not (head is not None or all(c.name == "th" for c in cells)):
            continue
        texts = [c.get_text(" ", strip=True).lower() for c in cells]
        if len(texts) == 4 and texts[0] == texts[2] and texts[1] == texts[3]:
            first.decompose()
        else:
            table.decompose()
            dropped += 1
    return str(soup), dropped


class CNHLAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        if product_type:
            key = product_type.strip().lower()
            if any(k in key for k in NOT_PARTS):
                return None
            for k, v in PRODUCT_TYPE_TO_CATEGORY.items():
                if k in key:
                    return v
        return super().category_of(url, product_type, title, tags)

    def mpn_of(self, title, sku=None, handle=None):
        if sku:
            m = STOCK_NUMBER.match(sku)
            if m:
                return m.group(1).upper()
        return super().mpn_of(title, sku, handle)

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """A product page without its column tables through the engine's parsers (the saved capture stays verbatim); other captures as they
        are. A page of another maker's part (`resold_maker`: its maker line, else its title) is held: CNHL resells it, and the record
        would file another maker's part under CNHL's name from a reseller's copy."""
        if cap.content_type.split(";")[0] == "application/pdf" or cap.path.endswith((".pdf", ".dat")):
            return super().parse_specs(cap, content, category, mpn, name)
        page = content.decode("utf-8", "replace")
        html, dropped = without_column_tables(page)
        rec = ingest_capture(cap, html.encode(), category, self.brand or self.publisher, mpn, self.publisher, self.publisher_class, self.licence, name)
        if dropped:
            rec.notes.append(f"{dropped} column tables (a first row of column names) not read as key/value pairs")
        resold = resold_maker(name or page_title(page), spec_pairs(html))
        if resold:
            rec.notes.append(f"{HELD_PREFIX}{resold}: CNHL's store resells it, and a reseller page is no source (DECISIONS.md section 6); "
                             "the maker's own documentation is")
        return rec


CNHL = register(CNHLAdapter(
    name="cnhl", hosts=("chinahobbyline.com",), publisher="CNHL (ChinaHobbyLine)", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="shopify",
    licence=Licence.UNKNOWN, route=AccessRoute.STRUCTURED, seeds=("https://chinahobbyline.com/products.json",),
    product_url_patterns=(r"chinahobbyline\.com/products/[a-z0-9-]+",), brand="CNHL", status="built",
    note="Shopify store; terms silent (own text, read 2026-10-10), robots allow. Parser reads the spec table; fields found: capacity_mah, cells, "
         "c_rating_cont, connector, dims, mass_g, chemistry from the title (stated, noted); column tables are dropped before the pair reader; unmapped: "
         "Stock Number, Nominal Voltage, Nominal Energy, Fully Charged Voltage, Main Wire; another maker's part (Hobbywing, ISDT, Hstar, ZOHD by "
         "the maker line or the title) held as a reseller copy"))
