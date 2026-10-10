"""Store listings: the second data layer. Many listings attach to one spec record."""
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
