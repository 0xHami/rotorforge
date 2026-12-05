"""Store adapters (SCR-022..024). A Shopify store is one factory call; each store's terms decide whether it has seeds.
Stores whose terms prohibit crawling (the Shopify template clause) are registered as `gated` with no seeds: the register
refuses them until the owner records a permission or an override (docs/SOURCES.md GAT-014). Amazon and AliExpress are API
routes behind the owner's accounts (`rotorforge_scrape.gated`), listed here so the status report shows every store."""
from __future__ import annotations

import re

from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Licence, PublisherClass

from ...listings.shipping import ShippingRule
from .. import register
from ..base import SourceAdapter
from ..manufacturers.apc import APC, per3_code
from ..manufacturers.cnhl import CNHL, OTHER_MAKERS
from ..manufacturers.iflight import IFLIGHT
from ..manufacturers.kde import KDE
from ..manufacturers.tmotor import TMOTOR
from .shopify import PageStore, ShopifyStore, WooCommerceStore, shopify_store  # noqa: F401

# manufacturer-direct store with terms read 2026-10-10 (silent) and robots allowed: the live reference for the Shopify path; its
# listings take the KDE adapter's categories (the same products.json), so a listing never contradicts its part
KDE_STORE = shopify_store(name="kde_store", host="kdedirect.com", publisher="KDE Direct", ships_from="US", flat_usd=None, free_above_usd=None,
                          policy_url="https://www.kdedirect.com/pages/shipping-policy", status="built", note="terms silent; manufacturer direct store",
                          category_rule=KDE.category_of, capture_hosts=("www.kdedirect.com",))

# Manufacturer-direct US stores whose pages the spec readers already save (SCR-066): the listings job prices their parts from those
# saved pages with no request (`listings --saved`); no live route yet, so no seeds. Each ships from the US.
SAVED_ONLY = "listings read from the pages the spec reader saved (listings --saved); the live route waits on its own refresh (SCR-066)"


def _apc_code(title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
    """APC's product name as the PER3 code the catalogue files the propeller under ('5.5x4.5E' -> '55X45E')."""
    return per3_code(title) if title else None


def _us_warehouse(label: str | None) -> bool:
    """A CNHL variant shipped from a US warehouse ('US', 'US (US2)'); the others ship from abroad on terms not read here."""
    return bool(label) and re.search(r"(?<![A-Za-z])US(?![A-Za-z])", label or "") is not None


_RESOLD = re.compile(r"^\s*(" + "|".join(OTHER_MAKERS) + r")\b", re.I)


def _cnhl_brand(title: str | None) -> str:
    """The maker of a CNHL listing: the maker its title opens with when CNHL resells another's part (Hobbywing, ISDT), else CNHL.
    CNHL's `products.json` vendor field names a series ('Pizza Series', 'Racing'), never a brand."""
    m = _RESOLD.match(title or "")
    return next((x for x in OTHER_MAKERS if x.lower() == m.group(1).lower()), m.group(1)) if m else "CNHL"


def _apc_brand(title: str | None) -> str:
    """The maker of an APC store listing: APC. The store sells APC's own propellers and accessories, and its Store API names no
    brand, so without this a part of another maker with the same code (T-Motor's '12X4') would rival APC's."""
    return "APC"


APC_STORE = shopify_store(name="apc_store", host="apcprop.com", publisher="APC Propellers", ships_from="US", policy_url="https://www.apcprop.com/shipping-faq/",
                          status="built", seeds=(), note=SAVED_ONLY, cls=WooCommerceStore, platform="woocommerce", mpn_rule=_apc_code,
                          category_rule=APC.category_of, capture_hosts=("www.apcprop.com",), product_url_patterns=(r"apcprop\.com/product/",),
                          brand_rule=_apc_brand)
CNHL_STORE = shopify_store(name="cnhl_store", host="chinahobbyline.com", publisher="CNHL", ships_from="US",
                           policy_url="https://chinahobbyline.com/pages/shipping-policy", status="built", seeds=(), note=SAVED_ONLY, www=False,
                           mpn_rule=CNHL.mpn_of, category_rule=CNHL.category_of, variant_filter=_us_warehouse, capture_hosts=("chinahobbyline.com",),
                           brand_rule=_cnhl_brand)
# Stores abroad whose every saved page states how it sells to the US: T-Motor's store prints 'Free Shipping By International Express
# if Consumption USD200' (international express from China, free from USD 200), iFlight's shop is its United States storefront
# ('United States (English / $ USD)'). Saved-only too; HQProp and Team BlackSheep state nothing of the kind and wait on their policy
# pages (SCR-066).
TMOTOR_STORE = shopify_store(name="tmotor_store", host="store.tmotor.com", publisher="T-Motor", ships_from="CN", free_above_usd=200.0,
                             policy_url="https://store.tmotor.com/shipping-information.html", status="built", seeds=(), note=SAVED_ONLY, cls=PageStore,
                             capture_hosts=("store.tmotor.com",), product_url_patterns=TMOTOR.product_url_patterns)
IFLIGHT_STORE = shopify_store(name="iflight_store", host="shop.iflight.com", publisher="iFlight", ships_from="CN",
                              policy_url="https://shop.iflight.com/help-center-shipping.html", status="built", seeds=(), note=SAVED_ONLY, cls=PageStore,
                              capture_hosts=("shop.iflight.com",), product_url_patterns=IFLIGHT.product_url_patterns)
LUMENIER_STORE = shopify_store(name="lumenier_store", host="lumenier.com", publisher="Lumenier", ships_from="US", policy_url="https://www.lumenier.com/shipping",
                               status="built", seeds=(), note=SAVED_ONLY, cls=PageStore, capture_hosts=("www.lumenier.com",),
                               product_url_patterns=(r"lumenier\.com/products/",))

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
