"""Store listings: the second data layer. Many listings attach to one spec record.

Acquisition (docs/ACQUISITION.md) writes one listing per store variant with the
identifiers it matched on, the currency conversion it applied and a staleness flag. The
catalogue aggregates listings into a `ListingSummary` at load time; price history feeds the
price-stability input of the reliability index (ENG-092).
"""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class Listing(BaseModel):
    component_id: str
    store: str
    url: str
    price_usd: float
    currency_original: str = "USD"
    price_original: float | None = None
    stock: int | None = None  # None = "in stock, quantity not shown"
    in_stock: bool = True
    ships_to_us: bool = True
    ships_from: str | None = None  # US / CN / EU ...
    shipping_estimate_usd: float | None = None
    lead_days_min: int | None = None
    lead_days_max: int | None = None
    rating: float | None = Field(None, ge=0, le=5)
    review_count: int | None = None
    units_per_listing: int = 1  # e.g. motors sold in packs of 4
    retrieved_at: date
    # --- acquisition fields (DAT-023) ---
    variant: str | None = Field(None, description="Option text of the store variant this listing is for (KV, pitch, pack size ...).")
    sku: str | None = Field(None, description="The store's own SKU.")
    barcode: str | None = Field(None, description="GTIN / UPC / EAN shown by the store; the strongest matching evidence.")
    fx_rate: float | None = Field(None, description="Rate used to convert price_original to USD; 1 for USD listings.")
    fx_date: date | None = None
    fx_source: str | None = Field(None, description="Where the rate came from, e.g. 'ecb'.")
    match_method: str | None = Field(None, description="How the listing was attached: identifier | own_page | brand_mpn | title_variant | title | manual.")
    match_score: float | None = Field(None, ge=0, le=1)
    stale: bool = Field(False, description="Not seen for two refresh cycles; excluded from the best price.")


class FailureReport(BaseModel):
    """An owner-maintained field failure record for a component (ENG-091). Not a failure rate: a count with its source."""

    component_id: str
    count: int = Field(..., ge=1)
    source: str = Field(..., description="Who reported it: KRC bench, KRC fleet, a named operator.")
    note: str | None = None
    reported_at: date | None = None


class ListingSummary(BaseModel):
    """Aggregated at catalogue load time; feeds price and the reliability index."""

    component_id: str
    best_price_usd: float | None = None  # cheapest listing that ships to the US, per unit
    best_listing_url: str | None = None
    best_store: str | None = None
    seller_count: int = 0
    us_seller_count: int = 0
    total_stock: int | None = None
    weighted_rating: float | None = None
    review_count: int = 0
    price_stability: float | None = Field(None, description="1 - coefficient of variation of the unit price across the listing history; None without history.")
    newest_retrieved_at: date | None = None
    oldest_retrieved_at: date | None = None
