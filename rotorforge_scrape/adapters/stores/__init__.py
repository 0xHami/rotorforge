"""Store adapters (SCR-022..024). A Shopify store is one factory call; each store's terms decide whether it has seeds.
Stores whose terms prohibit crawling (the Shopify template clause) are registered as `gated` with no seeds: the register
refuses them until the owner records a permission or an override (docs/SOURCES.md GAT-014). Amazon and AliExpress are API
routes behind the owner's accounts (`rotorforge_scrape.gated`), listed here so the status report shows every store."""
from __future__ import annotations

from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Licence, PublisherClass

from ...listings.shipping import ShippingRule
from .. import register
from ..base import SourceAdapter
from ..manufacturers.kde import KDE
from .shopify import ShopifyStore, shopify_store  # noqa: F401

# manufacturer-direct store with terms read 2026-10-10 (silent) and robots allowed: the live reference for the Shopify path; its
# listings take the KDE adapter's categories (the same products.json), so a listing never contradicts its part
KDE_STORE = shopify_store(name="kde_store", host="kdedirect.com", publisher="KDE Direct", ships_from="US", flat_usd=None, free_above_usd=None,
                          policy_url="https://www.kdedirect.com/pages/shipping", status="built", note="terms silent; manufacturer direct store",
                          category_rule=KDE.category_of)

# US FPV stores: Shopify template terms §12(i) 'spider, crawl, or scrape' prohibited (read 2026-10-10) → gated on the owner's decision
for key, host, publisher in (("racedayquads", "racedayquads.com", "RaceDayQuads"), ("newbeedrone", "newbeedrone.com", "NewBeeDrone"), ("rotorriot", "rotorriot.com", "Rotor Riot")):
    shopify_store(name=key, host=host, publisher=publisher, ships_from="US", status="gated", seeds=(),
                  note="terms prohibit spidering/scraping (Shopify template §12(i), read 2026-10-10); permission or owner override needed (GAT-014)")

shopify_store(name="pyrodrone", host="pyrodrone.com", publisher="Pyrodrone", ships_from="US", status="gated", seeds=(),
              note="custom terms: site content for shopping use only, no copying (read 2026-10-10); permission or owner override needed (GAT-014)")

GETFPV = register(SourceAdapter(
    name="getfpv", hosts=("getfpv.com",), publisher="GetFPV", kind="store", publisher_class=PublisherClass.UNSOURCED, platform="magento", licence=Licence.UNKNOWN,
    route=AccessRoute.HTTP, seeds=(), product_url_patterns=(r"getfpv\.com/[a-z0-9-]+\.html",), shipping=ShippingRule(ships_from="US", policy_url="https://www.getfpv.com/shipping-policy"),
    status="gated", note="terms unread: the terms pages refused an automated fetch with HTTP 403 (2026-10-10); the owner reads them in a browser and sets the register row (GAT-014)"))

READYMADERC = register(SourceAdapter(
    name="readymaderc", hosts=("readymaderc.com",), publisher="ReadyMadeRC", kind="store", publisher_class=PublisherClass.UNSOURCED, platform="custom", licence=Licence.UNKNOWN,
    route=AccessRoute.HTTP, seeds=(), product_url_patterns=(r"readymaderc\.com/products/details/[a-z0-9-]+",), shipping=ShippingRule(ships_from="US", policy_url="https://www.readymaderc.com/pages/shipping-returns"),
    status="placeholder", note="no terms published; sitemap.xml.gz (4,440 URLs) fetched 2026-10-10, but the first product page answered with a CAPTCHA challenge: "
                               "stopped and flagged, never fought; the owner asks the store or decides (GAT-014)"))

for key, host, publisher, cost, note in (
    ("amazon", "amazon.com", "Amazon", CostClass.PAID_DATA, "terms prohibit automation; Keepa API (paid; Amazon retired its PA-API 5 in 2026), never a browser (docs/SOURCES.md GAT-009)"),
    ("aliexpress", "aliexpress.com", "AliExpress", CostClass.ACCOUNT_REQUIRED, "Affiliate API behind the owner's open-platform app; listings labelled by ships_from (docs/SOURCES.md GAT-010)"),
):
    register(SourceAdapter(name=key, hosts=(host,), publisher=publisher, kind="store", publisher_class=PublisherClass.UNSOURCED, platform="custom", licence=Licence.UNKNOWN,
                           route=AccessRoute.API, seeds=(), product_url_patterns=(r"/dp/[A-Z0-9]{10}",) if key == "amazon" else (r"/item/\d+\.html",),
                           shipping=ShippingRule(ships_from="US" if key == "amazon" else None), status="gated", note=note, extra={"cost": cost.value, "gated_module": f"rotorforge_scrape.gated.{key}"}))
