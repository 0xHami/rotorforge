"""Matching listings to catalogue parts (SCR-021), docs/ACQUISITION.md. Evidence in descending strength: an identifier (the store's
GTIN equals the part's published GTIN, or the store SKU is a known alias) scores 1.00; brand plus manufacturer part number
0.95; the MPN in the title with the variant resolved 0.90; the MPN in the title alone 0.85. A listing attaches when the
best score is at least 0.85 and the second-best is below 0.85; otherwise it goes to the unmatched file with its candidates.
A contradiction (another category, a different KV in the variant than the part's) removes a candidate outright."""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .extract import ListingCandidate
from .variants import split_variant_fields

SCORES = {"identifier": 1.00, "brand_mpn": 0.95, "title_variant": 0.90, "title": 0.85}
ATTACH_MIN = 0.85
SECOND_MAX = 0.85  # the runner-up must score below this

BRAND_ALIASES: dict[str, str] = {"kde": "kde direct", "kdedirect": "kde direct", "t-motor": "t-motor", "tmotor": "t-motor", "t motor": "t-motor", "apc propellers": "apc", "apc props": "apc"}


def norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def norm_brand(s: str | None, aliases: Mapping[str, str] | None = None) -> str:
    low = re.sub(r"\s+", " ", (s or "").lower().strip())
    low = (aliases or BRAND_ALIASES).get(low, low)
    return norm(low)


def digits(s: str | None) -> str:
    return re.sub(r"\D", "", s or "")


@dataclass
class Considered:
    component_id: str
    score: float
    method: str
    why: str


@dataclass
class MatchResult:
    component_id: str | None
    method: str | None
    score: float
    considered: list[Considered] = field(default_factory=list)
    reason: str = ""

    @property
    def attached(self) -> bool:
        return self.component_id is not None


def _evidence(cand: ListingCandidate, comp: Any, aliases: Mapping[str, str] | None) -> Considered | None:
    cid = getattr(comp, "id", None) or ""
    comp_cat = getattr(comp, "category", None)
    comp_cat = getattr(comp_cat, "value", comp_cat)
    if cand.category and comp_cat and cand.category != comp_cat:
        return None
    gtin = digits(getattr(comp, "gtin", None))
    if gtin and cand.barcode and digits(cand.barcode) == gtin:
        return Considered(cid, SCORES["identifier"], "identifier", "GTIN equal")
    skus = {norm(x) for x in getattr(comp, "sku_aliases", []) or []}
    if cand.sku and norm(cand.sku) in skus:
        return Considered(cid, SCORES["identifier"], "identifier", "store SKU is a known alias")
    mpn = norm(getattr(comp, "mpn", None))
    if not mpn or len(mpn) < 3:
        return None
    cand_brand = norm_brand(cand.brand, aliases)
    comp_brand = norm_brand(getattr(comp, "brand", None), aliases)
    brand_agrees = bool(cand_brand) and (cand_brand == comp_brand or cand_brand in comp_brand or comp_brand in cand_brand)
    brand_contradicts = bool(cand_brand) and not brand_agrees
    in_mpn_field = bool(cand.mpn) and norm(cand.mpn) == mpn
    in_sku = bool(cand.sku) and (norm(cand.sku) == mpn or mpn in norm(cand.sku))
    title_blob = norm(cand.title)
    variant_blob = norm(cand.variant)
    in_title = mpn in title_blob
    in_variant = mpn in variant_blob
    if not (in_mpn_field or in_sku or in_title or in_variant):
        return None
    # the variant must not contradict the part (KV is the usual disambiguator between siblings)
    vf = split_variant_fields(cand.variant) | split_variant_fields(cand.title)
    comp_kv = getattr(comp, "kv", None)
    if comp_kv and vf.get("kv") and abs(float(vf["kv"]) - float(comp_kv)) > 1:
        return None
    if brand_contradicts and not (in_mpn_field or in_sku):
        return None
    if (in_mpn_field or in_sku) and brand_agrees:
        return Considered(cid, SCORES["brand_mpn"], "brand_mpn", "brand agrees and MPN equals the store's part number")
    if (in_mpn_field or in_sku) and not cand_brand:
        return Considered(cid, SCORES["brand_mpn"], "brand_mpn", "MPN equals the store's part number (brand not shown)")
    resolved = not cand.variant or in_variant or bool(vf.get("kv")) or bool(vf.get("pitch_in"))
    if in_title or in_variant:
        if resolved:
            return Considered(cid, SCORES["title_variant"], "title_variant", "MPN in title; variant consistent" if cand.variant else "MPN in title; single variant")
        return Considered(cid, SCORES["title"], "title", "MPN in title; variant not resolved")
    return Considered(cid, SCORES["title"], "title", "MPN in the store's part number, brand unclear")


def match(cand: ListingCandidate, components: Iterable[Any], aliases: Mapping[str, str] | None = None) -> MatchResult:
    considered = [e for e in (_evidence(cand, c, aliases) for c in components) if e is not None]
    considered.sort(key=lambda e: (-e.score, e.component_id))
    if not considered:
        return MatchResult(None, None, 0.0, [], "no catalogue part shares an identifier or part number with this listing")
    best = considered[0]
    second = considered[1] if len(considered) > 1 else None
    if best.score < ATTACH_MIN:
        return MatchResult(None, None, best.score, considered[:5], f"best evidence {best.score:.2f} below {ATTACH_MIN:.2f}")
    if second is not None and second.score >= SECOND_MAX:
        return MatchResult(None, None, best.score, considered[:5], f"ambiguous: {best.component_id} ({best.score:.2f}) and {second.component_id} ({second.score:.2f}) both qualify")
    return MatchResult(best.component_id, best.method, best.score, considered[:5], best.why)
