"""APC Propellers (SCR-013 / SCR-016): the performance-data index page links one PER3 `.dat` file per propeller; the engine's
`.dat` parser turns each into static coefficients with provenance. One index page plus one small text file per propeller.
PER2 files on the same page are summaries in another layout and are not filed."""
from __future__ import annotations

import json
import re
from fractions import Fraction
from pathlib import Path

from rotorforge_engine.catalog.ingest.base import CandidateRecord, make_source
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, url_handle

# APC's store feed, its WooCommerce Store API (a structured endpoint, CLAUDE.md rule 11): one page of 100 products per request
FEED = "https://www.apcprop.com/wp-json/wc/store/v1/products?per_page=100&page="
_BLADED = re.compile(r"^(\d+) Bladed\b", re.I)  # APC's categories '3 Bladed (Electric Only)', '4 Bladed (for IC Engines)'
_SUFFIX = re.compile(r"-(\d)(?=-|$)")  # APC's own blade mark in a product name: '12x7E-3', '5x4E-4-B4'
OZ_G = 28.349523125  # grams in an ounce (avoirdupois): a conversion, no estimate


def per3_code(name: str) -> str:
    """APC's product name as the PER3 file code its performance file carries: '5.5x4.5E' -> '55X45E', '5.1x5.0E-3' -> '51X50E-3'."""
    return name.replace(".", "").upper().strip()


def _attr(product: dict, name: str) -> str | None:
    for a in product.get("attributes") or []:
        if (a.get("name") or "").strip().lower() == name.lower():
            terms = [t.get("name") for t in a.get("terms") or [] if t.get("name")]
            return terms[0] if len(terms) == 1 else None
    return None


def feed_fields(product: dict) -> tuple[dict, dict[str, str]]:
    """A propeller's diameter, pitch, blades and one propeller's weight as APC's feed states them, each with its note:
    diameter and pitch from the 'Propeller Diameter (in.)' and 'Pitch (inches)' attributes; the weight from 'Product Weight' in its
    printed unit ('0.14 oz.' is 3.97 g); the blades from APC's classification (DECISIONS.md section 6): a propeller in an 'N Bladed'
    category, named '-N', has N blades; one in none, whose name carries no blade mark, has two. A category and a name that disagree
    give no blade count."""
    fields: dict = {}
    notes: dict[str, str] = {}
    for f, key in (("diameter_in", "Propeller Diameter (in.)"), ("pitch_in", "Pitch (inches)")):
        v = _attr(product, key)
        if v is not None and re.fullmatch(r"\d+(?:\.\d+)?", v.strip()):
            fields[f] = float(v)
            notes[f] = f"{f} {float(v):g} as APC's feed states it: '{key}: {v}'"
    w = _attr(product, "Product Weight")
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*oz\.?\s*", w or "", re.I)
    if m:
        grams = round(float(Fraction(m.group(1)) * Fraction(str(OZ_G))), 2)
        fields["mass_g_each"] = grams
        notes["mass_g_each"] = f"mass_g_each {grams:g}: APC's feed states 'Product Weight: {w}', converted from ounces"
    cats = [c.get("name") or "" for c in product.get("categories") or []]
    by_cat = {int(mm.group(1)) for c in cats if (mm := _BLADED.match(c))}
    by_name = {int(mm.group(1)) for mm in _SUFFIX.finditer(product.get("name") or "")}
    if by_cat or by_name:
        if len(by_cat | by_name) == 1:
            n = (by_cat | by_name).pop()
            fields["blades"] = n
            said = [f"its category '{c}'" for c in cats if _BLADED.match(c)] + ([f"its name '{product.get('name')}'"] if by_name else [])
            notes["blades"] = f"blades {n} as APC states it in {' and '.join(said)}"
    else:
        fields["blades"] = 2
        notes["blades"] = ("blades 2: APC files every multi-blade propeller under its '3 Bladed' or '4 Bladed' categories and names it '-3' or '-4'; "
                           f"'{product.get('name')}' is in neither and carries no blade mark (DECISIONS.md section 6)")
    return fields, notes


class APCAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        return "propeller"

    def mpn_of(self, title, sku=None, handle=None):
        # PER3_10x45MR.dat → "10X45MR": the file stem is the part id APC itself uses; the engine's prop_from_filename reads D x P.
        # The file name is the URL's last path segment: a query or a fragment never names the file or stays in the MPN (SCR-047).
        for text in (title, handle, sku):
            name = (url_handle(text) or "").upper()
            if "PER3_" in name:
                return name.replace("PER3_", "").replace(".DAT", "")
        return None

    def feed_records(self, store) -> list[CandidateRecord]:
        """One propeller record per product of APC's saved store feed (the newest capture of each feed page in `store`), filed under
        the PER3 code its performance file carries (`per3_code`), so promote merges the two: the feed gives blades and weight, the
        file the coefficients. A product whose feed states no diameter or pitch gives no record."""
        newest: dict[str, dict] = {}
        for e in store.index("www.apcprop.com"):
            fresh = e.get("url", "") not in newest or e.get("fetched_at", "") > newest[e["url"]].get("fetched_at", "")
            if e.get("url", "").startswith(FEED) and e.get("status") == 200 and fresh:
                newest[e["url"]] = e
        out: list[CandidateRecord] = []
        for _url, e in sorted(newest.items()):
            cap = store.find(e["sha256"])
            if cap is None:
                continue
            raw = store.as_raw_capture(cap)
            try:
                out += self.feed_page_records(raw, Path(raw.path).read_bytes())
            except OSError:
                continue
        return out

    def is_feed_url(self, url: str | None) -> bool:
        return bool(url) and str(url).startswith(FEED)

    def feed_page_records(self, raw, content: bytes) -> list[CandidateRecord]:
        """The propeller records of one saved page of the store feed (`feed_fields` per product, filed under its PER3 code); [] for a
        body that is no product list."""
        try:
            products = json.loads(content)
        except ValueError:
            return []
        src = make_source(raw.url, self.publisher, self.publisher_class, self.licence, retrieved_at=raw.fetched_at)
        out: list[CandidateRecord] = []
        for product in products if isinstance(products, list) else []:
            fields, notes = feed_fields(product)
            if "diameter_in" not in fields or "pitch_in" not in fields:
                continue
            out.append(CandidateRecord(category="propeller", brand="APC", mpn=per3_code(product.get("name") or ""), name=f"APC {product.get('name')}",
                                       fields=fields, derivation=Derivation.STATED, field_note=notes, source=src, capture=raw))
        return out


APC = register(APCAdapter(
    name="apc", hosts=("apcprop.com",), publisher="APC Propellers", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="woocommerce",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=("https://www.apcprop.com/technical-information/performance-data/",),
    product_url_patterns=(r"(?i)/PER3_[^/]+\.dat$", r"apcprop\.com/product/"), brand="APC", status="built", note="terms silent, robots allowed (register 2026-10-10)"))
