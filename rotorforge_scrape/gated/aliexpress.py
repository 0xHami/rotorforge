"""AliExpress listings (SCR-024) through the Affiliate API on the AliExpress open platform; gated by an approved affiliate app.

The store criterion is 'ships to the US' only (DECISIONS.md §1). The affiliate API returns price, shipping options,
rating and order count for affiliate-eligible products; items outside the programme stay 'unpriced'. No browser is
pointed at aliexpress.com: their anti-bot layer and terms make the API the only reliable route (docs/SOURCES.md).
"""
from __future__ import annotations

from collections.abc import Mapping

from rotorforge_engine.schema.listings import Listing

from . import require

STORE = "AliExpress"
API_ENDPOINT = "https://api-sg.aliexpress.com/sync"  # the open platform gateway; method names below
METHOD_DETAIL = "aliexpress.affiliate.productdetail.get"
METHOD_QUERY = "aliexpress.affiliate.product.query"


def fetch_listing(product_id: str, component_id: str, ship_to_country: str = "US", env: Mapping[str, str] | None = None) -> Listing:
    """One Listing from an AliExpress product id. Placeholder until the gate opens.

    Implementation (SCR-024): sign the request with ALIEXPRESS_APP_KEY / ALIEXPRESS_APP_SECRET (HMAC-SHA256 over the sorted
    parameters, as the open platform documents), call METHOD_DETAIL with product_ids, target_currency=USD,
    target_language=EN, ship_to_country=US, tracking_id=ALIEXPRESS_TRACKING_ID; map target_sale_price -> price_usd,
    evaluate_rate -> rating, lastest_volume -> review_count proxy (recorded as orders, not reviews), the shipping block ->
    ships_to_us; save the JSON reply as the raw capture; one request per second.
    """
    require("aliexpress", env)
    raise NotImplementedError(f"SCR-024: AliExpress affiliate fetch for {product_id} -> {component_id}; implement when the gate opens (docs/SOURCES.md)")


def search_products(keywords: str, env: Mapping[str, str] | None = None) -> list[dict]:
    """Candidate product ids for a part name (METHOD_QUERY), to be matched by brand + MPN by hand or by the listing matcher. Placeholder."""
    require("aliexpress", env)
    raise NotImplementedError("SCR-024: AliExpress product query; implement when the gate opens (docs/SOURCES.md)")
