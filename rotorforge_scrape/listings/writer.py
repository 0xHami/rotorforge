"""The listings writer (SCR-027): candidates + match + rates + shipping → engine `Listing` records. Files under
`catalog_data/listings/`: `listings_history.jsonl` (every observation, append-only), `listings_latest.jsonl` (one row per
component × store × URL, what the engine loads), `listings_unmatched.jsonl` (candidates with their considered parts, for a
human), `listings_unpriced.jsonl` (matched but no USD price), `listings_gone.jsonl` (404/410). A listing not seen for two
refresh cycles is marked `stale`; a gone one is out of stock with quantity 0 and stays for the record; one whose page was read
again and no longer gives it is withdrawn from the latest file (SCR-067)."""
from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path

from rotorforge_engine.catalog.listings_io import load_listing_lines, write_listing_lines
from rotorforge_engine.schema.listings import Listing

from .extract import ListingCandidate
from .fx import FxTable, convert
from .match import MatchResult, page_key
from .shipping import ShippingRule

STALE_CYCLES = 2


def _key(l: Listing) -> tuple[str, str, str]:
    return (l.component_id, l.store, l.url)


def listing_packs(units: int, stated: bool, pack: int | None) -> tuple[int | None, str | None]:
    """How many of the part's packs one listing sells (SCR-065). A propeller is sold and counted in packs (DECISIONS.md section
    6), so a listing of a part with a stated pack size counts packs: a listing that states no count, or states the pack's own
    count ('(CW/CCW Pair)' of a pair), is one pack; a whole multiple of the pack is that many packs; any other count names no whole
    number of packs, (None, the reason), and the listing stays unpriced. A part without a pack size counts the listing's units."""
    if not pack:
        return units, None
    n = units if stated else pack
    if n % pack:
        return None, f"the listing sells {n} and the part's pack holds {pack}: no whole number of packs"
    return n // pack, None


def to_listing(cand: ListingCandidate, m: MatchResult, fx: FxTable | None, shipping: ShippingRule | None, today: date | None = None,
               pack: int | None = None) -> tuple[Listing | None, list[str]]:
    """A matched candidate → a `Listing`, or (None, reasons) when it cannot be priced in USD. `pack` is the matched propeller's
    `units_per_pack`: the listing's `units_per_listing` then counts packs (`listing_packs`)."""
    today = today or cand.retrieved_at
    notes: list[str] = []
    if not m.attached:
        return None, [m.reason]
    units, why = listing_packs(cand.units, cand.units_inferred, pack)
    if units is None:
        return None, [why or "no whole number of packs"]
    usd, fxn = convert(cand.price, cand.currency, fx, today)
    notes += fxn.notes
    if usd is None:
        return None, notes or ["no USD price"]
    est, ship_note = shipping.estimate(usd, cand.units) if shipping else (None, "no shipping rule for this store")
    notes.append(ship_note)
    in_stock = cand.availability in (None, "unknown", "in_stock")
    stock = 0 if cand.availability in ("out_of_stock", "discontinued") else None
    listing = Listing(
        component_id=m.component_id or "", store=cand.store, url=cand.url, price_usd=usd, currency_original=cand.currency.upper(), price_original=cand.price,
        stock=stock, in_stock=in_stock, ships_to_us=shipping.ships_to_us if shipping else True, ships_from=shipping.ships_from if shipping else None,
        shipping_estimate_usd=est, rating=cand.rating if cand.rating is not None and 0 <= cand.rating <= 5 else None, review_count=cand.review_count,
        units_per_listing=units, retrieved_at=cand.retrieved_at, variant=cand.variant, sku=cand.sku, barcode=cand.barcode,
        fx_rate=fxn.rate, fx_date=date.fromisoformat(fxn.fx_date) if fxn.fx_date else None, fx_source=fxn.source, match_method=m.method, match_score=m.score, stale=False)
    return listing, notes


class ListingsWriter:
    def __init__(self, listings_dir: str | Path) -> None:
        self.dir = Path(listings_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.history = self.dir / "listings_history.jsonl"
        self.latest_path = self.dir / "listings_latest.jsonl"
        self.unmatched_path = self.dir / "listings_unmatched.jsonl"
        self.unpriced_path = self.dir / "listings_unpriced.jsonl"
        self.gone_path = self.dir / "listings_gone.jsonl"

    def latest(self) -> list[Listing]:
        return load_listing_lines(self.latest_path) if self.latest_path.exists() else []

    def _append(self, path: Path, rows: list[dict]) -> None:
        if rows:
            with path.open("a") as fh:
                for r in rows:
                    fh.write(json.dumps(r, default=str) + "\n")

    def write(self, listings: list[Listing], today: date | None = None, hot_ids: set[str] | None = None, cycle_days: float = 7.0, hot_cycle_days: float = 1.0,
              stores_refreshed: set[str] | None = None, reread: set[tuple[str, str]] | None = None) -> dict:
        """Append observations to history, rebuild latest, and mark stale what a refreshed store did not show again. Only the
        stores refreshed in this run are judged for staleness (a store that was not fetched cannot have lost a listing).
        `reread` names the pages this run read, as (store, `page_key`): a latest row on one of them that the run did not write
        again is withdrawn, since its page no longer gives that listing for that part."""
        today = today or date.today()
        hot_ids = hot_ids or set()
        stores_refreshed = stores_refreshed if stores_refreshed is not None else {l.store for l in listings}
        self._append(self.history, [json.loads(l.model_dump_json()) for l in listings])
        current = {_key(l): l for l in self.latest()}
        seen_now = set()
        for l in listings:
            current[_key(l)] = l
            seen_now.add(_key(l))
        withdrawn = [k for k, l in current.items() if k not in seen_now and reread and (l.store, page_key(l.url)) in reread]
        for k in withdrawn:
            del current[k]
        stale_n = 0
        for k, l in current.items():
            if k in seen_now or l.store not in stores_refreshed:
                continue
            cycle = hot_cycle_days if l.component_id in hot_ids else cycle_days
            if today - l.retrieved_at > timedelta(days=STALE_CYCLES * cycle) and not l.stale:
                l.stale = True
                stale_n += 1
        rows = sorted(current.values(), key=lambda l: (l.component_id, l.store, l.url))
        write_listing_lines(rows, self.latest_path)
        return {"written": len(listings), "latest": len(rows), "newly_stale": stale_n, "stale_total": sum(1 for l in rows if l.stale), "withdrawn": len(withdrawn)}

    def record_unmatched(self, cand: ListingCandidate, m: MatchResult) -> None:
        self._append(self.unmatched_path, [{"store": cand.store, "url": cand.url, "title": cand.title, "brand": cand.brand, "sku": cand.sku, "barcode": cand.barcode,
                                             "variant": cand.variant, "price": cand.price, "currency": cand.currency, "retrieved_at": cand.retrieved_at.isoformat(),
                                             "reason": m.reason, "candidates": [asdict(c) for c in m.considered]}])

    def record_unpriced(self, cand: ListingCandidate, m: MatchResult, notes: list[str]) -> None:
        self._append(self.unpriced_path, [{"store": cand.store, "url": cand.url, "component_id": m.component_id, "title": cand.title, "price": cand.price,
                                            "currency": cand.currency, "retrieved_at": cand.retrieved_at.isoformat(), "notes": notes}])

    def mark_gone(self, store: str, url: str, status: int, today: date | None = None) -> int:
        """A 404/410 for a listing URL: the latest row goes out of stock with quantity 0 and the event is logged. Returns rows touched."""
        today = today or date.today()
        rows = self.latest()
        n = 0
        for l in rows:
            if l.store == store and l.url == url:
                l.in_stock, l.stock, l.retrieved_at = False, 0, today
                n += 1
        if n:
            write_listing_lines(rows, self.latest_path)
        self._append(self.gone_path, [{"store": store, "url": url, "status": status, "date": today.isoformat(), "rows": n}])
        return n

    def counts(self) -> dict:
        rows = self.latest()

        def lines(p: Path) -> int:
            return sum(1 for line in p.read_text().splitlines() if line.strip()) if p.exists() else 0

        return {"latest": len(rows), "stale": sum(1 for l in rows if l.stale), "out_of_stock": sum(1 for l in rows if not l.in_stock), "stores": sorted({l.store for l in rows}),
                "history": lines(self.history), "unmatched": lines(self.unmatched_path), "unpriced": lines(self.unpriced_path), "gone": lines(self.gone_path)}
