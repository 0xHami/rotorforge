"""The acquisition CLI (SCR-031/034): `python -m rotorforge_scrape.cli discover|specs|reparse|rename|fetch|listings|fx|match|status|robots|sources|browser|verify`.
Runs on KRC machines; `--dry-run` plans without the network; `status`, `sources`, `match`, `reparse`, `rename` and `verify` without
`--online` never fetch; `browser` opens the persistent profile headed for a one-time login. Every job command ends with its
report, never a traceback for a refusal, a block or a request that got no response. Exit codes: 0 done, 2 refused by the
register / robots / a block, a URL discovery could not read, or a host that sat out the run after requests in a row got no
response (the report says which and why), 3 nothing could run; `verify` exits 1 when a field did not verify (CAT-042)."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from rotorforge_engine.catalog.ingest.base import write_candidates
from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.schema.provenance import Licence, PublisherClass

from . import jobs, verify
from .access import AccessDenied
from .adapters import REGISTRY, adapter_for_url
from .browser import Blocked, describe_driver_error
from .http import NetworkError, RedirectError, RequestFailed, RobotsDisallowed, fetch_and_ingest_variants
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
    return 2 if rep.get("blocked") or rep.get("paused_hosts") or rep.get("no_browser") else 0


def cmd_reparse(a) -> int:
    """The source's saved captures through its parser again (SCR-042); 3 when the source has no saved capture to parse."""
    rep = jobs.reparse(a.source, dry_run=a.dry_run)
    _print(rep, True)
    return 0 if rep["captures"] else 3


def cmd_rename(a) -> int:
    """The source's frontier names its categories again under the adapter's current rules (`jobs.rename`), without the network; run
    once after a naming rule changed, then `reparse`. 3 when the adapter's names come from its index reader (a discovery restates them)."""
    rep = jobs.rename(a.source, dry_run=a.dry_run)
    _print(rep, True)
    return 3 if rep["skipped"] else 0


def cmd_fetch(a) -> int:
    rt = jobs.runtime()
    adapter = adapter_for_url(a.url)
    url = adapter.spec_url(a.url) if adapter is not None else a.url  # where the adapter says the page's specification is served (GitBook: <path>.md)
    try:  # one candidate per variant when the page states fields per variant, else one
        recs = fetch_and_ingest_variants(rt.fetcher, url, a.category, a.brand, a.mpn, a.publisher, PublisherClass(a.publisher_class), Licence(a.licence), a.name,
                                         own_hosts=adapter.hosts + adapter.file_hosts if adapter is not None else ())  # the hosts that speak for the page's publisher
    except (AccessDenied, RobotsDisallowed, RedirectError, PacingError, Blocked) as e:
        print(f"refused: {e}")
        return 2
    except NetworkError as e:
        print(f"no response: {e}")
        return 2
    except RequestFailed as e:  # logged by the fetcher; never retried (SCR-058)
        print(f"request failed: {e}")
        return 2
    write_candidates(recs, a.out)
    for rec in recs:
        print(f"{rec.component_id()} {rec.mpn}: {len(rec.fields)} fields, {len(rec.thrust_tables)} thrust tables, {len(rec.unmapped)} unmapped -> {a.out}"
              + (f"; notes: {'; '.join(rec.notes)}" if rec.notes else ""))
    return 0


def cmd_listings(a) -> int:
    if a.saved:  # the stores' pages already saved: no request (SCR-066)
        rep = jobs.listings_from_captures(store=a.store, dry_run=a.dry_run)
        _print(rep, True)
        return 3 if "error" in rep else 0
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
    out = {"host": a.host, "status": e.status, "exists": e.exists, "unreachable": e.why_unreachable() if e.unreachable else None,  # RFC 9309: every path disallowed
           "crawl_delay": rc.crawl_delay(a.host), "sitemaps": e.sitemaps, "verdicts": {u: rc.verdict(u).value for u in (a.url or [f"https://{a.host}/"])}}
    _print(out, True)
    return 0


def cmd_sources(a) -> int:
    _print([ad.describe() for ad in REGISTRY.values()], True)
    return 0


def cmd_browser(a) -> int:
    """Open the persistent profile headed so the operator logs in once (docs/ACQUISITION.md); the night runs reuse the session.
    The window is behind the acquisition checks as every page a session loads is (SCR-049): `--url` passes the register,
    robots.txt and pacing before Chrome starts, and every navigation the page makes or the operator starts waits for the same
    checks (`UCSession.hold`), a refused one never requested; a window or tab opened in it is closed before it loads. 2 when a
    page was refused (the refusal is printed, a refused redirect of the first page included) or the first page did not load
    (the browser's error is printed), 3 when no browser could start; never a traceback for either."""
    from .browser import UCSession

    rt = jobs.runtime()
    try:
        rt.fetcher.gate(a.url)
    except (AccessDenied, RobotsDisallowed, RedirectError, PacingError) as e:
        print(f"refused: {e}")
        return 2
    try:
        sess = UCSession(rt.settings, headed=True)
    except RuntimeError as e:
        print(f"no browser: {e}")
        return 3
    try:
        guard = sess.hold(lambda u: rt.fetcher.gate_next(u, f"the login window was sent on to {u}, which was not requested"), a.url)
    except RedirectError as e:
        sess.close()
        print(f"refused: {e}")
        return 2
    failed: BaseException | None = None
    try:
        try:
            sess.driver.get(a.url)
        except Exception as e:  # the first page did not load: a navigation the guard refused shows as Chrome's blocked-by-client error
            failed = e
        else:
            input(f"Chrome is open on the profile {rt.settings.uc_profile_dir}, behind the register, robots.txt and pacing: each page waits for its "
                  "host's turn and a refused one is not loaded. Log in where needed, then press Enter here to close it: ")
    finally:
        refusal = sess.release(guard)
        sess.close()
    if refusal is not None:
        print(f"refused: {refusal}")
        return 2
    if failed is not None:
        print(f"the page did not load: {describe_driver_error(failed)}")
        return 2
    return 0


def cmd_verify(a) -> int:
    """Every field of a catalogue against its source (CAT-042): the saved capture re-parsed, or with `--online` the source read again
    on its own route. Prints the report without its list of fields (the report file holds it). 0 every field verified, 1 a field did
    not, 2 an online block, a host that sat out the run or no browser session, 3 nothing to check (no catalogue there, or no field)."""
    try:
        rep = verify.verify(a.catalogue, source=a.source, online=a.online, dry_run=a.dry_run, reports_dir=a.reports_dir)
    except (OSError, ValueError) as e:
        print(f"no catalogue to verify: {type(e).__name__}: {e}")
        return 3
    _print({k: (len(v) if k == "not_verified" else v) for k, v in rep.items()}, True)
    if not rep["fields"]:
        return 3
    if a.dry_run:
        return 0
    if rep.get("blocked_hosts") or rep.get("paused_hosts") or rep.get("browser_unavailable"):
        return 2
    return 1 if rep["not_verified"] else 0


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
    p = sub.add_parser("rename", help="name a source's frontier entries again under the adapter's current category rules, without the network (once after a rule changed, then reparse)")
    p.add_argument("--source", required=True, choices=sorted(REGISTRY))
    p.add_argument("--dry-run", action="store_true", help="list the changes, save nothing")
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
    p.add_argument("--saved", action="store_true", help="price parts from the store pages already saved; no request is made")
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
    p = sub.add_parser("browser", help="open the persistent browser profile headed for a one-time login (KRC machine), every page behind the register, robots.txt and pacing")
    p.add_argument("--url", default="https://www.ecalc.ch/")
    p = sub.add_parser("verify", help="check every field of a catalogue against its source: the saved capture re-parsed, or with --online the source read again")
    p.add_argument("--catalogue", default=None, help="a catalogue directory or a candidates file (default: CATALOG_DIR, catalog_data/sourced)")
    p.add_argument("--source", default=None, choices=sorted(REGISTRY), help="only the fields whose source this adapter re-parses")
    p.add_argument("--online", action="store_true", help="read every source again on its own route through the register, robots and pacing (acquisition, KRC machine)")
    p.add_argument("--reports-dir", default=None, help="where the report is written (default: STATUS_DIR, catalog_data/reports)")
    p.add_argument("--dry-run", action="store_true", help="list what would be checked and on which route; read and write nothing")
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    return {"discover": cmd_discover, "specs": cmd_specs, "reparse": cmd_reparse, "rename": cmd_rename, "fetch": cmd_fetch, "listings": cmd_listings,
            "fx": cmd_fx, "match": cmd_match, "status": cmd_status, "robots": cmd_robots, "sources": cmd_sources, "browser": cmd_browser,
            "verify": cmd_verify}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
