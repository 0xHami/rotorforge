"""Amazon listings (SCR-024): prices and stock by ASIN through Keepa, the paid product-data API.

Amazon's conditions of use prohibit automated access to the site itself, so the access register holds amazon.com at
`prohibits_automation` and this module is the only way Rotorforge reads Amazon. Keepa is the route (docs/SOURCES.md):
Amazon retired its own Product Advertising API 5.0 in 2026 (calls answer HTTP 403 "deprecated") and the successor
Creators API needs an Associates account with 10 qualifying sales in 30 days, which Rotorforge does not make, so nothing
here targets Amazon's own APIs. Specs never come from Amazon; this is the listing layer only (price, availability,
seller count, rating).
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date

from rotorforge_engine.schema.listings import Listing

from . import BY_KEY, GatedSourceError

STORE = "Amazon US"
KEEPA_ENDPOINT = "https://api.keepa.com/product"
KEEPA_DOMAIN_US = 1


def route(env: Mapping[str, str] | None = None) -> str:
    """'keepa' when KEEPA_API_KEY is set; GatedSourceError with the owner's to-do list otherwise."""
    if BY_KEY["keepa"].configured(env):
        return "keepa"
    raise GatedSourceError(BY_KEY["keepa"].todo(env))


def fetch_listing(asin: str, component_id: str, env: Mapping[str, str] | None = None) -> Listing:
    """One Listing for `component_id` from its ASIN. Placeholder until the gate opens.

    Keepa (SCR-024): GET KEEPA_ENDPOINT?key=...&domain=1&asin=...&stats=30 -> current price in cents in csv[0]/csv[1], offer
    count in stats; tokens per minute per the plan bought; items without a current price are 'unpriced', never guessed.
    Listing(store=STORE, url=https://www.amazon.com/dp/<asin>, retrieved_at=today, ships_to_us=True, raw capture = the JSON reply).
    """
    r = route(env)
    raise NotImplementedError(f"SCR-024: Amazon listing fetch via {r} for {asin} -> {component_id}; implement when the gate opens (docs/SOURCES.md)")


def example_listing(asin: str, component_id: str, price_usd: float, in_stock: bool = True) -> Listing:
    """The shape a fetched Listing will have (for tests and the docs). Not a fetch: no network, and the store name says so."""
    return Listing(component_id=component_id, store=f"{STORE} (example, not fetched)", url=f"https://www.amazon.com/dp/{asin}", price_usd=price_usd,
                   in_stock=in_stock, ships_to_us=True, retrieved_at=date.today())
