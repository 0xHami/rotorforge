"""Shipping estimates (SCR-026): a per-store rule read from the store's shipping policy page (flat, free above a threshold, per
item, or unknown). The estimate is a number with the rule that produced it, or None with the reason; never a guess."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ShippingRule:
    kind: str = "unknown"  # flat | free_threshold | per_item | free | unknown
    flat_usd: float | None = None
    free_above_usd: float | None = None
    per_item_usd: float | None = None
    ships_to_us: bool = True
    ships_from: str | None = None
    policy_url: str | None = None
    read_on: str | None = None

    def estimate(self, price_usd: float | None, units: int = 1) -> tuple[float | None, str]:
        if not self.ships_to_us:
            return None, "store does not ship to the US"
        if self.kind == "free":
            return 0.0, "free shipping per policy"
        if self.kind == "free_threshold":
            if price_usd is None:
                return None, "price unknown; free-shipping threshold cannot be applied"
            if self.free_above_usd is not None and price_usd >= self.free_above_usd:
                return 0.0, f"free above ${self.free_above_usd:.0f} per policy"
            if self.flat_usd is not None:
                return self.flat_usd, f"flat ${self.flat_usd:.2f} below the free-shipping threshold"
            return None, "below the free-shipping threshold; flat rate not stated"
        if self.kind == "flat" and self.flat_usd is not None:
            return self.flat_usd, f"flat ${self.flat_usd:.2f} per policy"
        if self.kind == "per_item" and self.per_item_usd is not None:
            return self.per_item_usd * max(1, units), f"${self.per_item_usd:.2f} per item per policy"
        return None, "shipping policy not read; estimate unavailable"
