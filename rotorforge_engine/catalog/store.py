"""In-memory indexed catalogue: spec records, sources, listings, summaries.

File layout of a catalogue directory:
    sources.json      list[Source]
    components.json   list[component dict]   (or components/*.json, one list per file)
    listings.json     list[Listing]
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path

from ..schema.components import Category, ComponentBase, parse_component
from ..schema.listings import Listing, ListingSummary
from ..schema.provenance import PublisherClass, Source


class Catalogue:
    def __init__(self) -> None:
        self.components: dict[str, ComponentBase] = {}
        self.sources: dict[str, Source] = {}
        self.listings: dict[str, list[Listing]] = defaultdict(list)
        self.summaries: dict[str, ListingSummary] = {}
        self._by_cat: dict[Category, list[ComponentBase]] = defaultdict(list)
        self.allow_unsourced: bool = False  # tests only

    # ------------------------------------------------------------------ loading
    def add_source(self, s: Source) -> None:
        self.sources[s.id] = s

    def add_component(self, c: ComponentBase) -> None:
        self.components[c.id] = c
        self._by_cat[c.category].append(c)

    def add_listing(self, l: Listing) -> None:
        self.listings[l.component_id].append(l)

    @classmethod
    def load_dir(cls, path: str | Path, allow_unsourced: bool = False) -> "Catalogue":
        p = Path(path)
        cat = cls()
        cat.allow_unsourced = allow_unsourced
        if (p / "sources.json").exists():
            for s in json.loads((p / "sources.json").read_text()):
                cat.add_source(Source.model_validate(s))
        files = []
        if (p / "components.json").exists():
            files.append(p / "components.json")
        files += sorted((p / "components").glob("*.json")) if (p / "components").exists() else []
        for f in files:
            for d in json.loads(f.read_text()):
                cat.add_component(parse_component(d))
        if (p / "listings.json").exists():
            for l in json.loads((p / "listings.json").read_text()):
                cat.add_listing(Listing.model_validate(l))
        cat.rebuild_summaries()
        return cat

    def rebuild_summaries(self) -> None:
        self.summaries = {}
        for cid, ls in self.listings.items():
            us = [l for l in ls if l.ships_to_us and l.in_stock]
            best = min(us, key=lambda l: l.price_usd / max(l.units_per_listing, 1)) if us else None
            rated = [l for l in ls if l.rating is not None and l.review_count]
            wr = (sum(l.rating * l.review_count for l in rated) / sum(l.review_count for l in rated)) if rated else None
            stocks = [l.stock for l in us if l.stock is not None]
            self.summaries[cid] = ListingSummary(
                component_id=cid,
                best_price_usd=(best.price_usd / max(best.units_per_listing, 1)) if best else None,
                best_listing_url=best.url if best else None,
                best_store=best.store if best else None,
                seller_count=len(us),
                us_seller_count=sum(1 for l in us if (l.ships_from or "").upper() in ("US", "USA")),
                total_stock=sum(stocks) if stocks else None,
                weighted_rating=wr,
                review_count=sum(l.review_count or 0 for l in ls),
            )

    # ------------------------------------------------------------------ queries
    @property
    def publisher_of(self) -> dict[str, PublisherClass]:
        return {sid: s.publisher_class for sid, s in self.sources.items()}

    def is_sourced(self, c: ComponentBase) -> bool:
        return self.allow_unsourced or c.is_sourced(self.publisher_of)

    def of(self, category: Category, sourced_only: bool = True) -> list[ComponentBase]:
        items = self._by_cat.get(category, [])
        if sourced_only:
            items = [c for c in items if self.is_sourced(c)]
        return items

    def get(self, cid: str) -> ComponentBase:
        return self.components[cid]

    def unit_price(self, cid: str) -> float | None:
        s = self.summaries.get(cid)
        return s.best_price_usd if s else None

    def summary(self, cid: str) -> ListingSummary:
        return self.summaries.get(cid) or ListingSummary(component_id=cid)

    def source_licence_flags(self, cid: str) -> set[str]:
        c = self.components[cid]
        return {self.sources[p.source_id].licence.value for p in c.provenance.values() if p.source_id in self.sources}

    def stats(self) -> dict:
        out = {"components": len(self.components), "sources": len(self.sources),
               "listings": sum(len(v) for v in self.listings.values()), "by_category": {}}
        for cat, items in self._by_cat.items():
            out["by_category"][cat.value] = {"total": len(items), "sourced": sum(1 for c in items if self.is_sourced(c))}
        return out

    def save_dir(self, path: str | Path) -> None:
        p = Path(path)
        p.mkdir(parents=True, exist_ok=True)
        (p / "sources.json").write_text(json.dumps([s.model_dump(mode="json") for s in self.sources.values()], indent=1))
        (p / "components.json").write_text(json.dumps([c.model_dump(mode="json") for c in self.components.values()], indent=1))
        (p / "listings.json").write_text(json.dumps([l.model_dump(mode="json") for ls in self.listings.values() for l in ls], indent=1))


def nan_safe(x: float | None) -> float | None:
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else x
