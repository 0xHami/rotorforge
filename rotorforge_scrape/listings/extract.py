"""Listing extraction (SCR-019): structured data first. Order per page: JSON-LD `Product`/`Offer` → platform JSON (Shopify variants,
handled by the store adapter) → the adapter's CSS selectors → Open Graph `product:` tags. Every candidate records which path
produced it (`method`), so the matcher and the status report can say how a price was read."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from ..platforms import jsonld_products, opengraph
from .variants import units_from_text

AVAILABILITY = {
    "instock": "in_stock", "in_stock": "in_stock", "instoreonly": "in_stock", "onlineonly": "in_stock", "limitedavailability": "in_stock",
    "outofstock": "out_of_stock", "out_of_stock": "out_of_stock", "soldout": "out_of_stock", "discontinued": "discontinued",
    "preorder": "preorder", "presale": "preorder", "backorder": "backorder",
}


def availability_from(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "in_stock" if value else "out_of_stock"
    key = str(value).rsplit("/", 1)[-1].strip().lower().replace(" ", "").replace("-", "")
    return AVAILABILITY.get(key, "unknown")


@dataclass
class ListingCandidate:
    store: str
    url: str
    title: str
    brand: str | None = None
    sku: str | None = None
    barcode: str | None = None  # GTIN / UPC / EAN
    mpn: str | None = None
    price: float | None = None
    currency: str = "USD"
    availability: str | None = None  # in_stock | out_of_stock | preorder | backorder | discontinued | unknown
    variant: str | None = None
    units: int = 1
    units_inferred: bool = False
    category: str | None = None
    rating: float | None = None
    review_count: int | None = None
    retrieved_at: date = field(default_factory=date.today)
    method: str = "jsonld"  # jsonld | platform | selectors | og
    raw: dict = field(default_factory=dict)

    @property
    def in_stock(self) -> bool | None:
        if self.availability is None or self.availability == "unknown":
            return None
        return self.availability in ("in_stock", "preorder", "backorder") if self.availability != "preorder" else False

    def as_dict(self) -> dict:
        d = asdict(self)
        d["retrieved_at"] = self.retrieved_at.isoformat()
        return d


def _num(v: Any) -> float | None:
    if v is None:
        return None
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", str(v))
    return float(m.group(0).replace(",", "")) if m else None


def _first(d: dict, *keys: str) -> Any:
    for k in keys:
        if d.get(k) not in (None, "", []):
            return d[k]
    return None


def _brand(p: dict) -> str | None:
    b = p.get("brand")
    if isinstance(b, dict):
        return b.get("name")
    return str(b) if b else None


def _offers(p: dict) -> list[dict]:
    offers = p.get("offers")
    if offers is None:
        return []
    if isinstance(offers, dict):
        if offers.get("@type") == "AggregateOffer" and isinstance(offers.get("offers"), list):
            return [o for o in offers["offers"] if isinstance(o, dict)] or [offers]
        return [offers]
    return [o for o in offers if isinstance(o, dict)]


def from_jsonld(html: str, url: str, store: str, retrieved_at: date | None = None) -> list[ListingCandidate]:
    today = retrieved_at or date.today()
    out: list[ListingCandidate] = []
    for p in jsonld_products(html):
        title = str(p.get("name") or "").strip()
        if not title:
            continue
        rating = p.get("aggregateRating") if isinstance(p.get("aggregateRating"), dict) else {}
        offers = _offers(p) or [{}]
        for o in offers:
            if o.get("@type") == "AggregateOffer" and not o.get("price"):
                price = _num(_first(o, "lowPrice", "highPrice"))
            else:
                price = _num(_first(o, "price", "lowPrice"))
            spec = o.get("priceSpecification") if isinstance(o.get("priceSpecification"), dict) else {}
            if price is None and spec:
                price = _num(spec.get("price"))
            currency = str(_first(o, "priceCurrency") or spec.get("priceCurrency") or "USD").upper()
            variant = o.get("name") if o.get("name") and o.get("name") != title else None
            units, matched = units_from_text(title, variant)
            out.append(ListingCandidate(
                store=store, url=str(o.get("url") or url), title=title, brand=_brand(p), sku=str(_first(o, "sku") or _first(p, "sku") or "") or None,
                barcode=str(_first(o, "gtin13", "gtin", "gtin12", "gtin14", "gtin8") or _first(p, "gtin13", "gtin", "gtin12", "gtin14", "gtin8") or "") or None,
                mpn=str(_first(o, "mpn") or _first(p, "mpn") or "") or None, price=price, currency=currency, availability=availability_from(o.get("availability")),
                variant=variant, units=units, units_inferred=matched is not None, rating=_num(rating.get("ratingValue")) if rating else None,
                review_count=int(_num(rating.get("reviewCount") or rating.get("ratingCount")) or 0) or None if rating else None, retrieved_at=today, method="jsonld",
                raw={"offer": {k: v for k, v in o.items() if k in ("@type", "itemCondition", "seller", "priceValidUntil")}}))
    return out


def from_opengraph(html: str, url: str, store: str, retrieved_at: date | None = None) -> list[ListingCandidate]:
    og = opengraph(html)
    title = og.get("og:title")
    if not title or not (og.get("product:price:amount") or og.get("og:price:amount")):
        return []
    units, matched = units_from_text(title)
    return [ListingCandidate(store=store, url=og.get("og:url") or url, title=title, price=_num(og.get("product:price:amount") or og.get("og:price:amount")),
                             currency=(og.get("product:price:currency") or og.get("og:price:currency") or "USD").upper(), availability=availability_from(og.get("product:availability")),
                             brand=og.get("product:brand"), units=units, units_inferred=matched is not None, retrieved_at=retrieved_at or date.today(), method="og")]


def from_selectors(html: str, url: str, store: str, selectors: dict[str, str], retrieved_at: date | None = None) -> list[ListingCandidate]:
    """CSS selectors supplied by the adapter: {'title': ..., 'price': ..., 'availability': ..., 'sku': ...}. Needs beautifulsoup4."""
    try:
        from bs4 import BeautifulSoup
    except ImportError:  # pragma: no cover
        return []
    soup = BeautifulSoup(html, "html.parser")

    def text(sel: str | None) -> str | None:
        if not sel:
            return None
        el = soup.select_one(sel)
        if el is None:
            return None
        return (el.get("content") or el.get_text(" ", strip=True) or "").strip() or None

    title = text(selectors.get("title"))
    if not title:
        return []
    units, matched = units_from_text(title)
    return [ListingCandidate(store=store, url=url, title=title, price=_num(text(selectors.get("price"))), currency=(text(selectors.get("currency")) or "USD").upper(),
                             availability=availability_from(text(selectors.get("availability"))), sku=text(selectors.get("sku")), brand=text(selectors.get("brand")),
                             units=units, units_inferred=matched is not None, retrieved_at=retrieved_at or date.today(), method="selectors")]


def extract(html: str, url: str, store: str, selectors: dict[str, str] | None = None, retrieved_at: date | None = None) -> list[ListingCandidate]:
    """JSON-LD → selectors → Open Graph; the first path that yields a candidate wins (platform JSON is handled by the store adapter)."""
    found = from_jsonld(html, url, store, retrieved_at)
    if found:
        return found
    if selectors:
        found = from_selectors(html, url, store, selectors, retrieved_at)
        if found:
            return found
    return from_opengraph(html, url, store, retrieved_at)
