"""Matching listings to catalogue parts (SCR-021), docs/ACQUISITION.md. Evidence in descending strength: an identifier (the store's
GTIN equals the part's published GTIN, or the store SKU is a known alias) scores 1.00; brand plus manufacturer part number
0.95; the MPN in the title with the variant resolved 0.90; the MPN in the title alone 0.85. A listing attaches when the
best score is at least 0.85 and the second-best is below 0.85, or when the best is an identifier or the part's own page and the
second only the title, or when the best is the store's own part number and the second a part whose shorter code the title holds
as part of that number ('B14X10E' in the listing of 'B14X10E-T');
otherwise it goes to the unmatched file with its candidates. A contradiction (another category, another brand, a different KV in
the variant than the part's) removes a candidate outright. A store SKU names the part only when it equals the MPN, and the MPN
counts in a title only as a whole code: inside a longer one ('8X10E' in '8X10EP') it scores 0.80, so it neither attaches nor
stands as a runner-up (SCR-066). A size printed with a star or a times sign is the size ('G26*8.5' names G26X8.5).

The part's own page (SCR-067): a part read from a product page of a store is sold on that page. On any other page of that
store it is excluded, whatever the title names (a combo's page names its motor, the 4PCS page of separated blades the one-piece
propeller of the same size); the page's only listing, with no variant, attaches to the only part read from it at 1.00, whatever
its title prints ('P21*6.3' on the page of the part 21X6.3). `own_pages` reads those pages from the sources the parts' fields
cite."""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from functools import cache
from typing import Any
from urllib.parse import urlsplit

from rotorforge_engine.catalog.ingest.calc_match import BRAND_ALIASES

from .extract import ListingCandidate
from .variants import split_variant_fields

SCORES = {"identifier": 1.00, "own_page": 1.00, "brand_mpn": 0.95, "title_variant": 0.90, "title": 0.85, "inside": 0.80}
ATTACH_MIN = 0.85
SECOND_MAX = 0.85  # the runner-up must score below this
# BRAND_ALIASES (imported above) is the engine's table of brand spellings, shared with calculator matching (CAT-035).


def norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def norm_brand(s: str | None, aliases: Mapping[str, str] | None = None) -> str:
    low = re.sub(r"\s+", " ", (s or "").lower().strip())
    low = (aliases or BRAND_ALIASES).get(low, low)
    return norm(low)


def digits(s: str | None) -> str:
    return re.sub(r"\D", "", s or "")


@cache
def _whole(mpn: str) -> re.Pattern[str]:
    """A normalised MPN as a whole code in a lower-case text: its letters and digits in order with any separators between them,
    no letter or digit just before or after, and never a start or an end inside a number ('8x10e' is in '8x10e thin electric',
    not in '8x10ep'; '475x4' is not in '4.75x4.5ec', whose 4.5 goes on past the 4)."""
    return re.compile(r"(?<![a-z0-9])(?<!\d[.,])" + r"[^a-z0-9]*".join(map(re.escape, mpn)) + r"(?![a-z0-9]|[.,]\d)")


_TIMES = re.compile(r"(?<=\d)\s*[*×]\s*(?=\d)")  # 'G26*8.5', '21×6.3': a size printed with a star or a times sign


def _sized(text: str | None) -> str | None:
    """The text with a star or a times sign between two numbers read as the x of a size code."""
    return _TIMES.sub("x", text) if text else text


def _names(mpn: str, blob: str, text: str | None) -> tuple[bool, bool]:
    """(the text names the MPN as a whole code, the MPN sits only inside a longer code of it)."""
    if mpn not in blob:
        return False, False
    whole = _whole(mpn).search((text or "").lower()) is not None
    return whole, not whole


def page_key(url: str | None) -> str:
    """A page's URL as the key its spellings share: the host in lower case without 'www.', the path without a trailing slash, the
    query without Shopify's `variant` parameter, which picks an option on the same page
    ('/products/kde-cf305-tp?variant=26558927875'); no scheme, no fragment. A query that names the product stays
    ('index.php?route=product/product&product_id=2155')."""
    p = urlsplit(url or "")
    host = (p.hostname or "").lower()
    query = "&".join(q for q in p.query.split("&") if q and not q.lower().startswith("variant="))
    return (host[4:] if host.startswith("www.") else host) + (p.path.rstrip("/") or "/") + (f"?{query}" if query else "")


@dataclass(frozen=True)
class OwnPages:
    """One store's product pages the catalogue's parts were read from, by `page_key`: the pages of each part and the parts of each
    page."""
    of_part: Mapping[str, frozenset[str]] = field(default_factory=dict)
    parts_of: Mapping[str, frozenset[str]] = field(default_factory=dict)


def own_pages(components: Iterable[Any], sources: Mapping[str, Any], is_page: Callable[[str], bool]) -> OwnPages:
    """Every part's own pages on one store: the URLs of the sources its fields cite (`provenance`) that the store calls a product
    page (`is_page`, the store adapter's `is_product_url`). A part read from a file, a feed or another host has none."""
    of_part: dict[str, set[str]] = {}
    parts_of: dict[str, set[str]] = {}
    for comp in components:
        cid = getattr(comp, "id", None)
        for prov in (getattr(comp, "provenance", None) or {}).values():
            url = getattr(sources.get(getattr(prov, "source_id", None) or ""), "url", None)
            if cid and url and is_page(url):
                of_part.setdefault(cid, set()).add(page_key(url))
                parts_of.setdefault(page_key(url), set()).add(cid)
    return OwnPages({k: frozenset(v) for k, v in of_part.items()}, {k: frozenset(v) for k, v in parts_of.items()})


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


def _kv_differs(cand: ListingCandidate, comp: Any, vf: Mapping[str, str]) -> bool:
    """The listing states another KV than the part's (KV is the usual disambiguator between siblings)."""
    comp_kv = getattr(comp, "kv", None)
    return bool(comp_kv and vf.get("kv") and abs(float(vf["kv"]) - float(comp_kv)) > 1)


def _evidence(cand: ListingCandidate, comp: Any, aliases: Mapping[str, str] | None, pages: OwnPages | None = None, here: str = "",
              sole: str | None = None) -> Considered | None:
    """What the listing says for this part, or None. `here` is the listing's page (`page_key`); `sole` the id of the one part read
    from that page when the listing is the page's only one and names no variant, else None."""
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
    # the part's own page on this store: any other page of the store sells another product, whatever its title names
    mine = pages.of_part.get(cid) if pages else None
    if mine and here not in mine:
        return None
    mpn = norm(getattr(comp, "mpn", None))
    own = bool(mine) and sole == cid
    if not own and (not mpn or len(mpn) < 3):
        return None
    in_mpn_field = bool(mpn) and bool(cand.mpn) and norm(cand.mpn) == mpn
    in_sku = bool(mpn) and bool(cand.sku) and norm(cand.sku) == mpn  # a SKU that only contains the MPN ('AWD11010056' and '10056') names another part
    title, variant = _sized(cand.title), _sized(cand.variant)
    in_title, title_inside = _names(mpn, norm(title), title) if mpn else (False, False)
    in_variant, variant_inside = _names(mpn, norm(variant), variant) if mpn else (False, False)
    inside = (title_inside or variant_inside) and not (in_title or in_variant)
    if not (own or in_mpn_field or in_sku or in_title or in_variant or inside):
        return None
    # the variant must not contradict the part
    vf = split_variant_fields(cand.variant) | split_variant_fields(cand.title)
    if _kv_differs(cand, comp, vf):
        return None
    cand_brand = norm_brand(cand.brand, aliases)
    comp_brand = norm_brand(getattr(comp, "brand", None), aliases)
    brand_agrees = bool(cand_brand) and (cand_brand == comp_brand or cand_brand in comp_brand or comp_brand in cand_brand)
    if cand_brand and not brand_agrees:
        return None
    if own:
        return Considered(cid, SCORES["own_page"], "own_page", "the listing is the page the part was read from, the only part read from it")
    if (in_mpn_field or in_sku) and brand_agrees:
        return Considered(cid, SCORES["brand_mpn"], "brand_mpn", "brand agrees and MPN equals the store's part number")
    if (in_mpn_field or in_sku) and not cand_brand:
        return Considered(cid, SCORES["brand_mpn"], "brand_mpn", "MPN equals the store's part number (brand not shown)")
    resolved = not cand.variant or in_variant or bool(vf.get("kv")) or bool(vf.get("pitch_in"))
    if in_title or in_variant:
        if resolved:
            return Considered(cid, SCORES["title_variant"], "title_variant", "MPN in title; variant consistent" if cand.variant else "MPN in title; single variant")
        return Considered(cid, SCORES["title"], "title", "MPN in title; variant not resolved")
    return Considered(cid, SCORES["inside"], "inside", "MPN only inside a longer code in the title")


def _code_inside(components: Iterable[Any], shorter_id: str, longer_id: str) -> bool:
    """The first part's normalised MPN is a proper part of the second's ('b14x10e' of 'b14x10et')."""
    codes = {getattr(c, "id", None): norm(getattr(c, "mpn", None)) for c in components if getattr(c, "id", None) in (shorter_id, longer_id)}
    shorter, longer = codes.get(shorter_id, ""), codes.get(longer_id, "")
    return bool(shorter) and shorter != longer and shorter in longer


def match(cand: ListingCandidate, components: Iterable[Any], aliases: Mapping[str, str] | None = None, pages: OwnPages | None = None,
          alone: bool = True) -> MatchResult:
    """The part a listing names, or none with the candidates considered. `pages` are the store's product pages the parts were read
    from (`own_pages`); `alone` says the listing is the only one its page gave, so the page's price is that of the page's part."""
    here = page_key(cand.url) if pages else ""
    read_here = pages.parts_of.get(here, frozenset()) if pages else frozenset()
    sole = next(iter(read_here)) if alone and not cand.variant and len(read_here) == 1 else None
    components = list(components)
    considered = [e for e in (_evidence(cand, c, aliases, pages, here, sole) for c in components) if e is not None]
    considered.sort(key=lambda e: (-e.score, e.component_id))
    if not considered:
        return MatchResult(None, None, 0.0, [], "no catalogue part shares an identifier or part number with this listing")
    best = considered[0]
    if best.score < ATTACH_MIN:
        return MatchResult(None, None, best.score, considered[:5], f"best evidence {best.score:.2f} below {ATTACH_MIN:.2f}")

    def no_rival(e: Considered) -> bool:
        """A part only the title names is no rival of an identifier or of the part's own page, nor of the store's own part number
        when its shorter code is part of that number."""
        if e.method not in ("title", "title_variant"):
            return False
        return best.method in ("identifier", "own_page") or (best.method == "brand_mpn" and _code_inside(components, e.component_id, best.component_id))

    rival = next((e for e in considered[1:] if e.score >= SECOND_MAX and not no_rival(e)), None)
    if rival is not None:
        return MatchResult(None, None, best.score, considered[:5], f"ambiguous: {best.component_id} ({best.score:.2f}) and {rival.component_id} ({rival.score:.2f}) both qualify")
    return MatchResult(best.component_id, best.method, best.score, considered[:5], best.why)
