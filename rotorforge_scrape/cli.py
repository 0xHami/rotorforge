"""The acquisition CLI (SCR-031/034): `python -m rotorforge_scrape.cli discover|specs|reparse|fetch|listings|fx|match|status|robots|sources|browser`.
Runs on KRC machines; `--dry-run` plans without the network; `status`, `sources`, `match` and `reparse` never fetch; `browser`
opens the persistent profile headed for a one-time login. Every job command ends with its report, never a traceback for a
refusal, a block or a request that got no response. Exit codes: 0 done, 2 refused by the register / robots / a block, a URL
discovery could not read, or a host that sat out the run after requests in a row got no response (the report says which and
why), 3 nothing could run."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from rotorforge_engine.catalog.ingest.base import write_candidates
from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.schema.provenance import Licence, PublisherClass

from . import jobs
from .access import AccessDenied
from .adapters import REGISTRY, adapter_for_url
from .browser import Blocked
from .http import NetworkError, RobotsDisallowed, fetch_and_ingest_variants
from .listings.extract import ListingCandidate
from .listings.match import match
from .pacing import PacingError
from .robots import RobotsCache
from .settings import ScrapeSettings
from .status import render, status


def _print(obj, as_json: bool) -> None:
    print(json.dumps(obj, indent=1, default=str) if as_json else obj)


def cmd_discover(a) -> int:
    rep = jobs.discover(a.source, dry_run=a.dry_run)
    _print(rep, True)
    return 0 if not rep.get("errors") else 2


def cmd_specs(a) -> int:
    rep = jobs.refresh_specs(a.source, limit=a.limit, dry_run=a.dry_run)
    _print(rep, True)
    return 2 if rep.get("blocked") or rep.get("paused_hosts") else 0


def cmd_reparse(a) -> int:
    """The source's saved captures through its parser again (SCR-042); 3 when the source has no saved capture to parse."""
    rep = jobs.reparse(a.source, dry_run=a.dry_run)
    _print(rep, True)
    return 0 if rep["captures"] else 3


def cmd_fetch(a) -> int:
    rt = jobs.runtime()
    adapter = adapter_for_url(a.url)
    url = adapter.spec_url(a.url) if adapter is not None else a.url  # where the adapter says the page's specification is served (GitBook: <path>.md)
    try:  # one candidate per variant when the page states fields per variant, else one
        recs = fetch_and_ingest_variants(rt.fetcher, url, a.category, a.brand, a.mpn, a.publisher, PublisherClass(a.publisher_class), Licence(a.licence), a.name)
    except (AccessDenied, RobotsDisallowed, PacingError, Blocked) as e:
        print(f"refused: {e}")
        return 2
    except NetworkError as e:
        print(f"no response: {e}")
        return 2
    write_candidates(recs, a.out)
    for rec in recs:
        print(f"{rec.component_id()} {rec.mpn}: {len(rec.fields)} fields, {len(rec.thrust_tables)} thrust tables, {len(rec.unmapped)} unmapped -> {a.out}"
              + (f"; notes: {'; '.join(rec.notes)}" if rec.notes else ""))
    return 0


def cmd_listings(a) -> int:
    rep = jobs.refresh_listings(store=a.store, dry_run=a.dry_run, force=a.force)
    _print(rep, True)
    return 3 if "error" in rep else 2 if rep.get("paused_hosts") else 0


def cmd_fx(a) -> int:
    rep = jobs.refresh_fx(dry_run=a.dry_run)
    _print(rep, True)
    return 0 if "error" not in rep else 2


def cmd_match(a) -> int:
    s = ScrapeSettings.from_env()
    cat = Catalogue.load_dir(a.catalogue or s.catalogue_dir)
    cand = ListingCandidate(store=a.store, url=a.url or "", title=a.title, brand=a.brand, sku=a.sku, barcode=a.barcode, mpn=a.mpn, variant=a.variant, category=a.category, retrieved_at=date.today())
    m = match(cand, list(cat.components.values()))
    _print({"attached": m.attached, "component_id": m.component_id, "method": m.method, "score": m.score, "reason": m.reason,
            "considered": [c.__dict__ for c in m.considered]}, True)
    return 0 if m.attached else 1


def cmd_status(a) -> int:
    rep = status()
    print(json.dumps(rep, indent=1, default=str) if a.json else render(rep))
    return 0


def cmd_robots(a) -> int:
    rc = RobotsCache(None)
    if a.file:
        rc.load_text(a.host, Path(a.file).read_text())
    else:
        rt = jobs.runtime()
        rc = rt.fetcher.robots
    e = rc.entry(a.host)
    out = {"host": a.host, "status": e.status, "exists": e.exists, "crawl_delay": rc.crawl_delay(a.host), "sitemaps": e.sitemaps,
           "verdicts": {u: rc.verdict(u).value for u in (a.url or [f"https://{a.host}/"])}}
    _print(out, True)
    return 0


def cmd_sources(a) -> int:
    _print([ad.describe() for ad in REGISTRY.values()], True)
    return 0


def cmd_browser(a) -> int:
    """Open the persistent profile headed so the operator logs in once (docs/ACQUISITION.md); the night runs reuse the session."""
    from .browser import UCSession

    s = ScrapeSettings.from_env()
    sess = UCSession(s, headed=True)
    try:
        sess.driver.get(a.url)
        input(f"Chrome is open on the profile {s.uc_profile_dir}. Log in where needed, then press Enter here to close it: ")
    finally:
        sess.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m rotorforge_scrape.cli", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("discover", help="seeds → frontier for one source")
    p.add_argument("--source", required=True, choices=sorted(REGISTRY))
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("specs", help="fetch due product pages / PDFs / .dat files of a source and parse them into candidates")
    p.add_argument("--source", required=True, choices=sorted(REGISTRY))
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("reparse", help="parse the newest saved capture of every product page / PDF / .dat file of a source again, without the network, into a fresh candidates file")
    p.add_argument("--source", required=True, choices=sorted(REGISTRY))
    p.add_argument("--dry-run", action="store_true", help="list what would be parsed, write nothing")
    p = sub.add_parser("fetch", help="one URL → one candidate file (register, robots, pacing, capture, parse)")
    p.add_argument("--url", required=True)
    p.add_argument("--category", required=True)
    p.add_argument("--brand", required=True)
    p.add_argument("--mpn", required=True)
    p.add_argument("--name")
    p.add_argument("--publisher", required=True)
    p.add_argument("--publisher-class", default="manufacturer", choices=[c.value for c in PublisherClass])
    p.add_argument("--licence", default="unknown", choices=[c.value for c in Licence])
    p.add_argument("--out", required=True)
    p = sub.add_parser("listings", help="refresh store listings (daily for hot parts, weekly otherwise)")
    p.add_argument("--store", default=None)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--force", action="store_true", help="ignore the schedule")
    p = sub.add_parser("fx", help="fetch the day's ECB exchange rates")
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("match", help="match one listing title against the catalogue without fetching")
    p.add_argument("--title", required=True)
    p.add_argument("--store", default="manual")
    p.add_argument("--url")
    p.add_argument("--brand")
    p.add_argument("--sku")
    p.add_argument("--barcode")
    p.add_argument("--mpn")
    p.add_argument("--variant")
    p.add_argument("--category")
    p.add_argument("--catalogue")
    p = sub.add_parser("status", help="what was fetched, blocked, held, matched; paid sources and memberships")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("robots", help="robots.txt verdicts for a host")
    p.add_argument("--host", required=True)
    p.add_argument("--url", action="append")
    p.add_argument("--file", help="a saved robots.txt instead of fetching")
    sub.add_parser("sources", help="list the adapters")
    p = sub.add_parser("browser", help="open the persistent browser profile headed for a one-time login (KRC machine)")
    p.add_argument("--url", default="https://www.ecalc.ch/")
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    return {"discover": cmd_discover, "specs": cmd_specs, "reparse": cmd_reparse, "fetch": cmd_fetch, "listings": cmd_listings, "fx": cmd_fx, "match": cmd_match,
            "status": cmd_status, "robots": cmd_robots, "sources": cmd_sources, "browser": cmd_browser}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
