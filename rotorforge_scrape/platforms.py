"""Platform detection and structured endpoints (SCR-010): Shopify `products.json`, WooCommerce Store API, JSON-LD in any page.
Structured data comes before HTML because it is complete, cheap and the best matching input (docs/ACQUISITION.md)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin


def detect(html: str, url: str = "") -> str:
    """shopify | woocommerce | magento | docs | custom, from markers in the page."""
    h = html[:400000].lower()
    if "cdn.shopify.com" in h or "shopify.theme" in h or "/products.json" in h or "x-shopify" in h:
        return "shopify"
    if "woocommerce" in h or "wp-content/plugins/woocommerce" in h or "wc-block" in h:
        return "woocommerce"
    if "magento" in h or "mage/cookies" in h or 'data-mage-init' in h or ("/static/version" in h and "frontend/" in h):
        return "magento"
    if any(m in h for m in ("sphinx", "mkdocs", "docusaurus", "gitbook", "readthedocs", "docsify", "vuepress")):
        return "docs"
    return "custom"


@dataclass
class PlatformVariant:
    id: str | None
    title: str | None
    sku: str | None
    barcode: str | None
    price: float | None
    available: bool | None
    options: list[str] = field(default_factory=list)
    grams: float | None = None


@dataclass
class PlatformProduct:
    handle: str
    title: str
    vendor: str | None
    product_type: str | None
    url: str
    variants: list[PlatformVariant]
    tags: list[str] = field(default_factory=list)
    body_html: str | None = None
    images: list[str] = field(default_factory=list)
    updated_at: str | None = None
    raw: dict = field(default_factory=dict)


def _price(v: Any) -> float | None:
    try:
        return float(str(v).replace(",", "")) if v not in (None, "") else None
    except ValueError:
        return None


def shopify_products_url(base: str, page: int = 1, limit: int = 250, collection: str | None = None) -> str:
    path = f"/collections/{collection}/products.json" if collection else "/products.json"
    return urljoin(base if base.endswith("/") else base + "/", path.lstrip("/")) + f"?limit={limit}&page={page}"


def shopify_products(data: bytes | str | dict, base: str) -> list[PlatformProduct]:
    """Products of one `products.json` page with their variants (sku, barcode, price, availability, option values). An answer that
    is no products.json page (no JSON, JSON without a products list, or a list holding anything but product objects) raises
    ValueError (`json.JSONDecodeError` for no JSON) with what it holds, so a caller can say so and stop (SCR-057)."""
    d = json.loads(data) if not isinstance(data, dict) else data
    if not isinstance(d, dict) or not isinstance(d.get("products"), list):
        raise ValueError(f"the JSON holds {type(d).__name__ if not isinstance(d, dict) else 'products: ' + type(d.get('products')).__name__}, not a products list")
    other = next((p for p in d["products"] if not isinstance(p, dict)), None)
    if other is not None:
        raise ValueError(f"the products list holds a {type(other).__name__}, not a product object")
    out: list[PlatformProduct] = []
    for p in d["products"]:
        variants = [PlatformVariant(str(v.get("id")) if v.get("id") is not None else None, v.get("title"), (v.get("sku") or None), (v.get("barcode") or None),
                                    _price(v.get("price")), v.get("available"), [x for x in (v.get("option1"), v.get("option2"), v.get("option3")) if x], v.get("grams"))
                    for v in p.get("variants", [])]
        tags = p.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        out.append(PlatformProduct(p.get("handle", ""), p.get("title", ""), p.get("vendor"), p.get("product_type"), urljoin(base, f"/products/{p.get('handle', '')}"),
                                   variants, tags, p.get("body_html"), [i.get("src") for i in p.get("images", []) if isinstance(i, dict) and i.get("src")], p.get("updated_at"), p))
    return out


def woocommerce_products(data: bytes | str | list, base: str) -> list[PlatformProduct]:
    """Products of a WooCommerce Store API page (`/wp-json/wc/store/v1/products`)."""
    d = json.loads(data) if not isinstance(data, list) else data
    out: list[PlatformProduct] = []
    for p in d:
        prices = p.get("prices") or {}
        divisor = 10 ** int(prices.get("currency_minor_unit", 2))
        price = _price(prices.get("price"))
        price = price / divisor if price is not None else None
        variants = [PlatformVariant(str(p.get("id")), p.get("name"), p.get("sku") or None, None, price, bool(p.get("is_in_stock", True)), [], None)]
        out.append(PlatformProduct(p.get("slug", ""), p.get("name", ""), None, (p.get("categories") or [{}])[0].get("name") if p.get("categories") else None,
                                   p.get("permalink") or urljoin(base, f"/product/{p.get('slug', '')}"), variants, [t.get("name") for t in p.get("tags", []) if isinstance(t, dict)],
                                   p.get("description"), [i.get("src") for i in p.get("images", []) if isinstance(i, dict) and i.get("src")], None, p))
    return out


_LD = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)


def jsonld_blocks(html: str) -> list[dict]:
    """Every JSON-LD object in the page, `@graph` arrays flattened; malformed blocks skipped."""
    out: list[dict] = []
    for m in _LD.finditer(html):
        raw = m.group(1).strip()
        try:
            data = json.loads(raw)
        except ValueError:
            try:
                data = json.loads(raw.replace("\n", " ").replace("\t", " "))
            except ValueError:
                continue
        items = data if isinstance(data, list) else [data]
        for it in items:
            if isinstance(it, dict):
                if "@graph" in it and isinstance(it["@graph"], list):
                    out.extend(x for x in it["@graph"] if isinstance(x, dict))
                else:
                    out.append(it)
    return out


def jsonld_products(html: str) -> list[dict]:
    """The `Product` objects (type Product or a list containing Product) with their offers and ratings as found."""
    prods = []
    for b in jsonld_blocks(html):
        t = b.get("@type")
        types = t if isinstance(t, list) else [t]
        if "Product" in types or "ProductGroup" in types:
            prods.append(b)
    return prods


def opengraph(html: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in re.finditer(r'<meta[^>]+property=["\'](og:[a-z:_]+|product:[a-z:_]+)["\'][^>]+content=["\']([^"\']*)["\']', html, re.I):
        out[m.group(1).lower()] = m.group(2)
    for m in re.finditer(r'<meta[^>]+content=["\']([^"\']*)["\'][^>]+property=["\'](og:[a-z:_]+|product:[a-z:_]+)["\']', html, re.I):
        out.setdefault(m.group(2).lower(), m.group(1))
    return out
