"""Store adapters (SCR-022, SCR-066). A Shopify store's `products.json` gives every product with variants, SKU, barcode, price and
availability in pages of 250, so a store needs no HTML at all; a WooCommerce store's Store API gives the same in pages of 100; a
page store reads each product page's JSON-LD offer. `listings_from_products` turns one page of products into listing candidates
(one per variant), the matcher attaches them to catalogue parts, the shipping rule estimates delivery. `listings_from_capture`
reads one saved capture the same way, so the listings job can price parts from the pages already saved (`capture_hosts`)
without a request."""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from ...listings.extract import ListingCandidate, availability_from, extract
from ...listings.shipping import ShippingRule
from ...listings.variants import units_from_text, variant_label
from ...platforms import PlatformProduct, shopify_products, shopify_products_url, woocommerce_products
from .. import register
from ..base import SourceAdapter


@dataclass
class ShopifyStore(SourceAdapter):
    currency: str = "USD"
    # the manufacturer adapter's category rule when the store is the manufacturer's own (one products.json, one taxonomy), so a
    # listing never contradicts its part's category; None = the shared keyword rule
    category_rule: Callable[..., str | None] | None = None
    # the manufacturer adapter's naming rule, so a listing carries the MPN the catalogue files its part under (CNHL's stock number
    # without its warehouse, APC's PER3 code); None = the shared rule
    mpn_rule: Callable[..., str | None] | None = None
    www: bool = True  # the store answers at www.<host> (CNHL's at the bare host)
    page_size: int | None = None  # products per page; None = the listings job's Shopify page size
    # which variants the store prices for the US: a variant label the filter rejects gives no listing (CNHL's warehouses)
    variant_filter: Callable[[str | None], bool] | None = None
    capture_hosts: tuple[str, ...] = ()  # where the spec readers save this store's pages: the listings job reads them with no request
    # the brand of a listing from its product title, for a store whose vendor field names something else (CNHL's names its series)
    brand_rule: Callable[[str | None], str | None] | None = None

    def category_of(self, url=None, product_type=None, title=None, tags=()):
        if self.category_rule is not None:
            return self.category_rule(url, product_type, title, tags)
        return super().category_of(url, product_type, title, tags)

    def mpn_of(self, title, sku=None, handle=None):
        if self.mpn_rule is not None:
            return self.mpn_rule(title, sku, handle)
        return super().mpn_of(title, sku, handle)

    def base_url(self) -> str:
        return f"https://www.{self.hosts[0]}/" if self.www else f"https://{self.hosts[0]}/"

    def products_json_url(self, page: int = 1, limit: int = 250) -> str:
        return shopify_products_url(self.base_url(), page, limit)

    def products(self, data: bytes | str | dict) -> list[PlatformProduct]:
        return shopify_products(data, self.base_url())

    def reads_capture(self, url: str) -> bool:
        """Whether a saved capture at `url` holds this store's listings: a `products.json` page."""
        return "/products.json" in url

    def listings_from_capture(self, content: bytes, url: str, retrieved_at: date) -> list[ListingCandidate]:
        return self.listings_from_products(self.products(content), retrieved_at)

    def listings_from_products(self, products: list[PlatformProduct], retrieved_at: date | None = None) -> list[ListingCandidate]:
        today = retrieved_at or date.today()
        out: list[ListingCandidate] = []
        for p in products:
            category = self.category_of(p.url, p.product_type, p.title, p.tags)
            for v in p.variants:
                label = variant_label(v.options) or (v.title if v.title and v.title.lower() != "default title" else None)
                if self.variant_filter is not None and not self.variant_filter(label):
                    continue
                units, matched = units_from_text(p.title, label)
                out.append(ListingCandidate(
                    store=self.name, url=p.url + (f"?variant={v.id}" if v.id and len(p.variants) > 1 else ""), title=p.title,
                    brand=self.brand_rule(p.title) if self.brand_rule is not None else p.vendor, sku=v.sku, barcode=v.barcode,
                    mpn=self.mpn_of(p.title, v.sku, p.handle), price=v.price, currency=self.currency, availability=availability_from(v.available),
                    variant=label, units=units, units_inferred=matched is not None, category=category, retrieved_at=today, method="platform",
                    raw={"handle": p.handle, "variant_id": v.id, "product_type": p.product_type, "grams": v.grams, "updated_at": p.updated_at}))
        return out


def shopify_store(name: str, host: str, publisher: str, ships_from: str = "US", flat_usd: float | None = None, free_above_usd: float | None = None,
                  policy_url: str | None = None, status: str = "built", note: str | None = None, seeds: tuple[str, ...] | None = None, currency: str = "USD",
                  category_rule: Callable[..., str | None] | None = None, mpn_rule: Callable[..., str | None] | None = None, www: bool = True,
                  variant_filter: Callable[[str | None], bool] | None = None, capture_hosts: tuple[str, ...] = (), cls: type[ShopifyStore] = ShopifyStore,
                  platform: str = "shopify", product_url_patterns: tuple[str, ...] | None = None,
                  brand_rule: Callable[[str | None], str | None] | None = None) -> ShopifyStore:
    kind = "flat" if flat_usd is not None else ("free_threshold" if free_above_usd is not None else "unknown")
    rule = ShippingRule(kind=kind, flat_usd=flat_usd, free_above_usd=free_above_usd, ships_to_us=True, ships_from=ships_from, policy_url=policy_url)
    base = f"https://www.{host}/" if www else f"https://{host}/"
    default_seeds = (shopify_products_url(base),) if status == "built" and cls is ShopifyStore else ()
    patterns = product_url_patterns if product_url_patterns is not None else (rf"{host.replace('.', r'\.')}/products/",)
    return register(cls(name=name, hosts=(host,), publisher=publisher, kind="store", publisher_class=PublisherClass.UNSOURCED, platform=platform,
                        licence=Licence.UNKNOWN, route=AccessRoute.STRUCTURED, seeds=default_seeds if seeds is None else seeds,
                        product_url_patterns=patterns, shipping=rule, status=status, note=note, currency=currency, category_rule=category_rule,
                        mpn_rule=mpn_rule, www=www, variant_filter=variant_filter, capture_hosts=capture_hosts, brand_rule=brand_rule))


@dataclass
class WooCommerceStore(ShopifyStore):
    """A WooCommerce store read through its Store API (`/wp-json/wc/store/v1/products`, a structured endpoint): the same products
    and variants as a Shopify page, the price from its minor units (`woocommerce_products`)."""

    page_size: int = 100

    def products_json_url(self, page: int = 1, limit: int = 100) -> str:
        return f"{self.base_url()}wp-json/wc/store/v1/products?per_page={limit}&page={page}"

    def products(self, data: bytes | str | dict) -> list[PlatformProduct]:
        return woocommerce_products(data, self.base_url())  # type: ignore[arg-type]

    def reads_capture(self, url: str) -> bool:
        return "/wp-json/wc/store/v1/products" in url


@dataclass
class PageStore(ShopifyStore):
    """A store read from its product pages: each page's JSON-LD offer (`extract`). The live route waits on a page refresh of its
    own (SCR-066); the listings job reads the pages the maker's spec reader saved."""

    def reads_capture(self, url: str) -> bool:
        return any(re.search(p, url) for p in self.product_url_patterns)

    def listings_from_capture(self, content: bytes, url: str, retrieved_at: date) -> list[ListingCandidate]:
        return extract(content.decode("utf-8", "replace"), url, self.name, retrieved_at=retrieved_at)
