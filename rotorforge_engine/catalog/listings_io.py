"""Listing loader (CAT-019): JSON lines of `Listing` as the acquisition layer (SCR-029) writes them -> the catalogue.

One `Listing` per line. The latest capture per (component_id, store, url) becomes the current
listing; every earlier capture of the same key moves to the history (which feeds price stability,
ENG-092); listings for component ids the catalogue does not hold are reported, not invented into
it; `stale` is respected as written by the writer. `apply_listings` rebuilds the summaries. With `whole`, the lines are every
current listing: a listing the catalogue holds that they do not carry was withdrawn by the writer (its page no longer gives it
for that part), and it leaves the catalogue with its history.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..schema.listings import Listing
from .store import Catalogue


def load_listing_lines(path: str | Path) -> list[Listing]:
    out: list[Listing] = []
    for n, line in enumerate(Path(path).read_text().splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            out.append(Listing.model_validate(json.loads(line)))
        except (ValueError, TypeError) as e:
            raise ValueError(f"{path}:{n}: {e}") from e
    return out


def write_listing_lines(listings: list[Listing], path: str | Path) -> None:
    Path(path).write_text("\n".join(json.dumps(l.model_dump(mode="json")) for l in listings) + ("\n" if listings else ""))


def apply_listings(cat: Catalogue, listings: list[Listing], whole: bool = False) -> dict:
    """Merge listings into the catalogue: newest per key current, older captures to history. Returns counts.

    `whole` takes the lines as every current listing (the writer's latest file): a current listing whose (component, store, URL)
    they do not carry is dropped with the history of that key, counted under `withdrawn`. A price that was another product's is
    not kept as a record. No lines at all is refused: a whole state of nothing would drop every price."""
    if whole and not listings:
        raise ValueError("no listing lines: a whole state of no listing is not applied")
    counts = {"current": 0, "history": 0, "unknown_component": 0, "stale": 0, "withdrawn": 0}
    unknown: list[str] = []
    if whole:
        carried = {(l.component_id, l.store, l.url) for l in listings}
        for cid, current in cat.listings.items():
            gone = {(c.store, c.url) for c in current if (cid, c.store, c.url) not in carried}
            if gone:
                counts["withdrawn"] += sum(1 for c in current if (c.store, c.url) in gone)
                current[:] = [c for c in current if (c.store, c.url) not in gone]
                past = cat.listing_history.get(cid)
                if past:
                    past[:] = [h for h in past if (h.store, h.url) not in gone]
    for l in listings:
        if l.component_id not in cat.components:
            counts["unknown_component"] += 1
            unknown.append(f"{l.component_id} @ {l.store}")
            continue
        current = cat.listings.get(l.component_id, [])
        same = [c for c in current if c.store == l.store and c.url == l.url]
        if same:
            newest = max(same, key=lambda x: x.retrieved_at)
            if l.retrieved_at >= newest.retrieved_at:
                for c in same:
                    cat.listings[l.component_id].remove(c)
                    cat.add_listing_history(c)
                    counts["history"] += 1
                cat.add_listing(l)
                counts["current"] += 1
            else:
                cat.add_listing_history(l)
                counts["history"] += 1
        else:
            cat.add_listing(l)
            counts["current"] += 1
        if l.stale:
            counts["stale"] += 1
    cat.rebuild_summaries()
    counts["unknown"] = unknown[:20]
    return counts
