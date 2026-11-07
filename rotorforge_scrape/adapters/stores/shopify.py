"""The Shopify store adapter (SCR-022): `products.json` gives every product with variants, SKU, barcode, price and availability in
pages of 250, so a store needs no HTML at all. `listings_from_products` turns one page of products into listing candidates
(one per variant), the matcher attaches them to catalogue parts, the shipping rule estimates delivery."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from ...listings.extract import ListingCandidate, availability_from
from ...listings.shipping import ShippingRule
from ...listings.variants import units_from_text, variant_label
from ...platforms import PlatformProduct, shopify_products, shopify_products_url
from .. import register
from ..base import SourceAdapter


@dataclass
class ShopifyStore(SourceAdapter):
    currency: str = "USD"
    # the manufacturer adapter's category rule when the store is the manufacturer's own (one products.json, one taxonomy), so a
    # listing never contradicts its part's category; None = the shared keyword rule
    category_rule: Callable[..., str | None] | None = None

    def category_of(self, url=None, product_type=None, title=None, tags=()):
        if self.category_rule is not None:
            return self.category_rule(url, product_type, title, tags)
        return super().category_of(url, product_type, title, tags)

    def products_json_url(self, page: int = 1, limit: int = 250) -> str:
        return shopify_products_url(f"https://www.{self.hosts[0]}/", page, limit)

    def products(self, data: bytes | str | dict) -> list[PlatformProduct]:
        return shopify_products(data, f"https://www.{self.hosts[0]}/")

    def listings_from_products(self, products: list[PlatformProduct], retrieved_at: date | None = None) -> list[ListingCandidate]:
        today = retrieved_at or date.today()
        out: list[ListingCandidate] = []
        for p in products:
            category = self.category_of(p.url, p.product_type, p.title, p.tags)
            for v in p.variants:
                label = variant_label(v.options) or (v.title if v.title and v.title.lower() != "default title" else None)
                units, matched = units_from_text(p.title, label)
                out.append(ListingCandidate(
                    store=self.name, url=p.url + (f"?variant={v.id}" if v.id and len(p.variants) > 1 else ""), title=p.title, brand=p.vendor, sku=v.sku, barcode=v.barcode,
                    mpn=self.mpn_of(p.title, v.sku, p.handle), price=v.price, currency=self.currency, availability=availability_from(v.available),
                    variant=label, units=units, units_inferred=matched is not None, category=category, retrieved_at=today, method="platform",
                    raw={"handle": p.handle, "variant_id": v.id, "product_type": p.product_type, "grams": v.grams, "updated_at": p.updated_at}))
        return out


def shopify_store(name: str, host: str, publisher: str, ships_from: str = "US", flat_usd: float | None = None, free_above_usd: float | None = None,
                  policy_url: str | None = None, status: str = "built", note: str | None = None, seeds: tuple[str, ...] | None = None, currency: str = "USD",
                  category_rule: Callable[..., str | None] | None = None) -> ShopifyStore:
    kind = "flat" if flat_usd is not None else ("free_threshold" if free_above_usd is not None else "unknown")
    rule = ShippingRule(kind=kind, flat_usd=flat_usd, free_above_usd=free_above_usd, ships_to_us=True, ships_from=ships_from, policy_url=policy_url)
    default_seeds = (shopify_products_url(f"https://www.{host}/"),) if status == "built" else ()
    return register(ShopifyStore(name=name, hosts=(host,), publisher=publisher, kind="store", publisher_class=PublisherClass.UNSOURCED, platform="shopify",
                                 licence=Licence.UNKNOWN, route=AccessRoute.STRUCTURED, seeds=default_seeds if seeds is None else seeds,
                                 product_url_patterns=(rf"{host.replace('.', r'\.')}/products/",), shipping=rule, status=status, note=note, currency=currency,
                                 category_rule=category_rule))
