"""In-memory indexed catalogue: spec records, sources, listings, summaries.

File layout of a catalogue directory:
    sources.json          list[Source]
    components.json       list[component dict]   (or components/*.json, one list per file)
    listings.json         list[Listing]          current listings (latest per store and variant)
    listing_history.json  list[Listing]          every past capture (optional; price stability, ENG-092)
    failure_reports.json  list[FailureReport]    owner-maintained field failures (optional; ENG-091)
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

from ..schema.components import Category, ComponentBase, parse_component
from ..schema.listings import FailureReport, Listing, ListingSummary
from ..schema.provenance import PublisherClass, Source


class Catalogue:
    def __init__(self) -> None:
        self.components: dict[str, ComponentBase] = {}
        self.sources: dict[str, Source] = {}
        self.listings: dict[str, list[Listing]] = defaultdict(list)
        self.listing_history: dict[str, list[Listing]] = defaultdict(list)
        self.failure_reports: dict[str, list[FailureReport]] = defaultdict(list)
        self.summaries: dict[str, ListingSummary] = {}
        self._by_cat: dict[Category, list[ComponentBase]] = defaultdict(list)
        self.allow_unsourced: bool = False  # tests only
        self.kind: str = "sourced"  # "sourced" | "synthetic_fixture": what the UI banner says (API-017 / WEB-019)
        self._rel_cache: dict = {}  # reliability_index memo for one run (ENG-103); cleared on any change
        self._hash_cache: str | None = None
        self._sourced_cache: dict[str, bool] = {}  # the sourcing gate is pure per component; recomputing it per query dominated large searches (ENG-103)
        self._of_cache: dict[tuple, list[ComponentBase]] = {}

    def _changed(self) -> None:
        self._rel_cache.clear()
        self._hash_cache = None
        self._sourced_cache.clear()
        self._of_cache.clear()

    # ------------------------------------------------------------------ loading
    def add_source(self, s: Source) -> None:
        self.sources[s.id] = s
        self._changed()

    def add_component(self, c: ComponentBase) -> None:
        """File a component under its id. A record already filed under that id is replaced, in its place in its category's list
        when the category is the same, so a part is listed once whatever the times it is added."""
        old = self.components.get(c.id)
        self.components[c.id] = c
        if old is not None and old.category == c.category and any(x is old for x in self._by_cat[c.category]):
            rows = self._by_cat[c.category]
            rows[next(i for i, x in enumerate(rows) if x is old)] = c
        else:
            if old is not None and any(x is old for x in self._by_cat[old.category]):
                self._by_cat[old.category].remove(old)
            self._by_cat[c.category].append(c)
        self._changed()

    def remove_component(self, cid: str) -> None:
        """Drop a component and its listings (admin and tests); summaries are rebuilt lazily by the caches."""
        c = self.components.pop(cid)
        self._by_cat[c.category].remove(c)
        self.listings.pop(cid, None)
        self.summaries.pop(cid, None)
        self._changed()

    def add_listing(self, l: Listing) -> None:
        self.listings[l.component_id].append(l)
        self._changed()

    def add_listing_history(self, l: Listing) -> None:
        self.listing_history[l.component_id].append(l)
        self._changed()

    def add_failure_report(self, r: FailureReport) -> None:
        self.failure_reports[r.component_id].append(r)
        self._changed()

    @classmethod
    def load_dir(cls, path: str | Path, allow_unsourced: bool = False) -> Catalogue:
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
        if (p / "listing_history.json").exists():
            for l in json.loads((p / "listing_history.json").read_text()):
                cat.add_listing_history(Listing.model_validate(l))
        if (p / "failure_reports.json").exists():
            for r in json.loads((p / "failure_reports.json").read_text()):
                cat.add_failure_report(FailureReport.model_validate(r))
        cat.rebuild_summaries()
        return cat

    @staticmethod
    def price_stability(prices: list[float]) -> float | None:
        """1 - coefficient of variation of unit prices over the history; None with fewer than three points (ENG-092)."""
        pts = [p for p in prices if p is not None and p > 0]
        if len(pts) < 3:
            return None
        mean = sum(pts) / len(pts)
        var = sum((x - mean) ** 2 for x in pts) / len(pts)
        return max(0.0, 1.0 - math.sqrt(var) / mean)

    def rebuild_summaries(self) -> None:
        self._changed()
        self.summaries = {}
        for cid, ls in self.listings.items():
            live = [l for l in ls if not l.stale]
            us = [l for l in live if l.ships_to_us and l.in_stock]
            best = min(us, key=lambda l: l.price_usd / max(l.units_per_listing, 1)) if us else None
            rated = [l for l in live if l.rating is not None and l.review_count]
            wr = (sum(l.rating * l.review_count for l in rated) / sum(l.review_count for l in rated)) if rated else None
            stocks = [l.stock for l in us if l.stock is not None]
            hist = [l.price_usd / max(l.units_per_listing, 1) for l in self.listing_history.get(cid, []) if l.ships_to_us] + \
                   [l.price_usd / max(l.units_per_listing, 1) for l in us]
            dates = [l.retrieved_at for l in ls]
            self.summaries[cid] = ListingSummary(
                component_id=cid,
                best_price_usd=(best.price_usd / max(best.units_per_listing, 1)) if best else None,
                best_listing_url=best.url if best else None,
                best_store=best.store if best else None,
                seller_count=len(us),
                us_seller_count=sum(1 for l in us if (l.ships_from or "").upper() in ("US", "USA")),
                total_stock=sum(stocks) if stocks else None,
                weighted_rating=wr,
                review_count=sum(l.review_count or 0 for l in live),
                price_stability=self.price_stability(hist) if self.listing_history.get(cid) else None,
                newest_retrieved_at=max(dates) if dates else None,
                oldest_retrieved_at=min(dates) if dates else None,
            )

    # ------------------------------------------------------------------ queries
    @property
    def publisher_of(self) -> dict[str, PublisherClass]:
        return {sid: s.publisher_class for sid, s in self.sources.items()}

    def is_sourced(self, c: ComponentBase) -> bool:
        if self.allow_unsourced:
            return True
        hit = self._sourced_cache.get(c.id)
        if hit is None:
            hit = c.is_sourced(self.publisher_of)
            self._sourced_cache[c.id] = hit
        return hit

    def of(self, category: Category, sourced_only: bool = True) -> list[ComponentBase]:
        key = (category, sourced_only, self.allow_unsourced)
        hit = self._of_cache.get(key)
        if hit is None:
            items = self._by_cat.get(category, [])
            if sourced_only:
                items = [c for c in items if self.is_sourced(c)]
            hit = list(items)
            self._of_cache[key] = hit
        return hit

    def get(self, cid: str) -> ComponentBase:
        return self.components[cid]

    def unit_price(self, cid: str) -> float | None:
        s = self.summaries.get(cid)
        return s.best_price_usd if s else None

    def best_listing(self, cid: str) -> Listing | None:
        """The listing behind unit_price(): cheapest live US-shipping unit price."""
        us = [l for l in self.listings.get(cid, []) if not l.stale and l.ships_to_us and l.in_stock]
        return min(us, key=lambda l: l.price_usd / max(l.units_per_listing, 1)) if us else None

    def out_of_stock_listing(self, cid: str) -> Listing | None:
        """When the part has no live in-stock US listing but has live US listings that were out of stock when read: the newest of
        them, whose price is the part's last price (the parts line stays unpriced and says so). None otherwise."""
        if self.best_listing(cid) is not None:
            return None
        us = [l for l in self.listings.get(cid, []) if not l.stale and l.ships_to_us and not l.in_stock]
        return max(us, key=lambda l: (l.retrieved_at, -l.price_usd)) if us else None

    def summary(self, cid: str) -> ListingSummary:
        return self.summaries.get(cid) or ListingSummary(component_id=cid)

    def source_licence_flags(self, cid: str) -> set[str]:
        c = self.components[cid]
        return {self.sources[p.source_id].licence.value for p in c.provenance.values() if p.source_id in self.sources}

    def paid_sources(self) -> list[Source]:
        """Sources that cost money (CAT-022 audit input; docs/ACQUISITION.md)."""
        return [s for s in self.sources.values() if s.is_paid]

    def licence_audit(self) -> dict[str, list[str]]:
        """CAT-022: component id -> the flags that keep it out of a public Rotorforge: 'private_use:<source>' for a private-use
        licence on any of its fields, 'paid:<source>:<cost>' for a paid source. Empty when nothing is flagged."""
        out: dict[str, list[str]] = {}
        for cid, c in self.components.items():
            flags: list[str] = []
            sids = {p.source_id for p in c.provenance.values()} | {t.provenance.source_id for t in getattr(c, "thrust_tables", [])}
            for sid in sorted(sids):
                s = self.sources.get(sid)
                if s is None:
                    continue
                if s.licence.value == "private_use":
                    flags.append(f"private_use:{sid}")
                if s.is_paid:
                    flags.append(f"paid:{sid}:{s.cost.value}")
            if flags:
                out[cid] = flags
        return out

    def public_view(self) -> Catalogue:
        """A copy without the components the licence audit flags: what a public Rotorforge may ship (CAT-022)."""
        flagged = set(self.licence_audit())
        pub = Catalogue()
        pub.kind = self.kind
        pub.allow_unsourced = self.allow_unsourced
        for s in self.sources.values():
            pub.add_source(s)
        for cid, c in self.components.items():
            if cid in flagged:
                continue
            pub.add_component(c)
            for l in self.listings.get(cid, []):
                pub.add_listing(l)
            for l in self.listing_history.get(cid, []):
                pub.add_listing_history(l)
            for r in self.failure_reports.get(cid, []):
                pub.add_failure_report(r)
        pub.rebuild_summaries()
        return pub

    def listing_freshness(self) -> tuple[str | None, str | None]:
        """(oldest, newest) retrieved_at across all listings as ISO dates, for the UI banner (API-017)."""
        dates = [l.retrieved_at for ls in self.listings.values() for l in ls]
        if not dates:
            return None, None
        return min(dates).isoformat(), max(dates).isoformat()

    def hash(self) -> str:
        """sha256 (16 hex) over the sorted sources (each id, publisher class and licence: what the sourced gate and the licence audit
        read, CAT-050), components and listings: changes when any source's class or licence, any part or any price changes (DAT-021)."""
        if self._hash_cache is not None:
            return self._hash_cache
        h = hashlib.sha256()
        for sid in sorted(self.sources):
            src = self.sources[sid]
            h.update(json.dumps([sid, src.publisher_class.value, src.licence.value], sort_keys=True).encode())
        for cid in sorted(self.components):
            h.update(cid.encode())
            h.update(json.dumps(self.components[cid].model_dump(mode="json"), sort_keys=True).encode())
        for cid in sorted(self.listings):
            for l in sorted(self.listings[cid], key=lambda x: (x.store, x.url, x.retrieved_at.isoformat())):
                h.update(json.dumps(l.model_dump(mode="json"), sort_keys=True).encode())
        self._hash_cache = h.hexdigest()[:16]
        return self._hash_cache

    def stats(self) -> dict:
        out = {"components": len(self.components), "sources": len(self.sources), "paid_sources": len(self.paid_sources()),
               "listings": sum(len(v) for v in self.listings.values()), "listing_history": sum(len(v) for v in self.listing_history.values()),
               "failure_reports": sum(len(v) for v in self.failure_reports.values()), "kind": self.kind, "hash": self.hash(), "by_category": {}}
        for cat, items in self._by_cat.items():
            out["by_category"][cat.value] = {"total": len(items), "sourced": sum(1 for c in items if self.is_sourced(c))}
        return out

    def save_dir(self, path: str | Path) -> None:
        p = Path(path)
        p.mkdir(parents=True, exist_ok=True)
        (p / "sources.json").write_text(json.dumps([s.model_dump(mode="json") for s in self.sources.values()], indent=1))
        (p / "components.json").write_text(json.dumps([c.model_dump(mode="json") for c in self.components.values()], indent=1))
        (p / "listings.json").write_text(json.dumps([l.model_dump(mode="json") for ls in self.listings.values() for l in ls], indent=1))
        if self.listing_history:
            (p / "listing_history.json").write_text(json.dumps([l.model_dump(mode="json") for ls in self.listing_history.values() for l in ls], indent=1))
        if self.failure_reports:
            (p / "failure_reports.json").write_text(json.dumps([r.model_dump(mode="json") for rs in self.failure_reports.values() for r in rs], indent=1))


def nan_safe(x: float | None) -> float | None:
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else x
