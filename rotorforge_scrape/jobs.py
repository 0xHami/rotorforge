"""The acquisition jobs (SCR-029..031): `discover` fills a source's frontier, `refresh_specs` fetches what is due and hands captures
to the engine's parsers, `reparse` runs the parsers again over the saved captures (SCR-042), `refresh_listings` reads a store's
structured catalogue and writes matched listings, `refresh_fx` fetches the day's exchange rates. Each returns a dict the CLI
prints and the timers log; `dry_run=True` plans without the network. Everything goes through `HttpFetcher` (register, robots,
pacing, capture); nothing here opens a socket itself. A request that gets no response fails one record, never the run; a host
that stops answering sits out the rest of the run and every report names it under `paused_hosts` (SCR-039)."""
from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, fields
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, NamedTuple

from rotorforge_engine.catalog.access import AccessRule
from rotorforge_engine.catalog.ingest.base import CandidateRecord, write_candidates
from rotorforge_engine.catalog.ingest.fetch import for_variants, is_held, variant_names
from rotorforge_engine.catalog.ingest.markdown_specs import is_markdown
from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.schema.listings import Listing
from rotorforge_engine.schema.provenance import AccessRoute

from .access import AccessDenied, Register
from .adapters import REGISTRY, adapters, host_class_of
from .adapters.base import SourceAdapter
from .adapters.stores.shopify import ShopifyStore
from .browser import Blocked, BrowserSession, EmptyShell, NoBrowser, NoPage, describe_driver_error, driver_errors, driver_timeouts, make_browser, same_document
from .capture import Capture, CaptureStore, attribute_redirect, capture_host, served_from
from .discovery import discover_sitemaps, file_urls, kind_for_url, linked_files, links
from .frontier import Frontier, FrontierRecord
from .http import FetchResult, HttpFetcher, NetworkError, RedirectError, RequestFailed, RobotsDisallowed, apply_rule, describe, redirect_refusal
from .listings.fx import ECB_URL, FxTable, parse_ecb
from .listings.match import match, own_pages, page_key
from .listings.writer import ListingsWriter, to_listing
from .pacing import Pacer, PacingError
from .platforms import shopify_products, shopify_products_url
from .robots import RobotsCache, host_of
from .settings import ScrapeSettings

COMPONENT_ID = re.compile(r"RF-[A-Z]+-[A-Za-z0-9-]{4,}")
SPEC_KINDS = ("product", "pdf", "dat", "json")  # the frontier kinds whose captures the parsers read
READ_AS = ("category", "mpn", "title", "list", "held", "variants")  # the frontier meta the spec refresh reads a body under
SHOPIFY_PAGE_SIZE = 250  # the largest `products.json` page Shopify serves; a shorter page is the last one
HUMAN_NAMES_IT = "capture saved, a human names the part"
# the note on a candidate whose category or MPN a page's markup gave (SCR-040): its own page's, or the page that links the file
NAMED_PREFIX = "Named from the page"
PAGE_NOTE = NAMED_PREFIX + ": {found}"
LINKED_NOTE = NAMED_PREFIX + " that links it ({url}): {found}"
CAPTURE_FIELDS = frozenset(f.name for f in fields(Capture))
# a reparse makes no request (SCR-042), and the gated transcriber that reads table pictures is a paid one per picture
PICTURES_HELD = ("{n} table pictures are read only through the gated transcriber, a paid request each (docs/SOURCES.md anthropic_api); "
                 "a reparse makes none: `specs` reads them when it fetches the page")


@dataclass
class Runtime:
    settings: ScrapeSettings
    register: Register
    store: CaptureStore
    fetcher: HttpFetcher
    now: datetime = field(default_factory=lambda: datetime.now(UTC))
    browser: BrowserSession | None = None  # created on first use by `browser_fetch` (undetected-chromedriver), or a FakeBrowser in tests

    @property
    def today(self) -> date:
        return self.now.date()

    def close(self) -> None:
        if self.browser is not None:
            self.browser.close()
            self.browser = None


def runtime(settings: ScrapeSettings | None = None, session=None, now: datetime | None = None) -> Runtime:
    s = settings or ScrapeSettings.from_env()
    reg = Register(s.register_path)
    store = CaptureStore(s.raw_dir)
    fetcher = HttpFetcher(s, store, register=reg, session=session)
    fetcher.robots = RobotsCache(fetcher.text_no_checks, cache_dir=s.raw_dir)  # one robots.txt read per host per day across the timers' processes
    fetcher.pacer = Pacer(s, fetcher.robots, host_class_of)
    return Runtime(s, reg, store, fetcher, now or datetime.now(UTC))


def _adapter(source: str) -> SourceAdapter:
    if source not in REGISTRY:
        raise KeyError(f"unknown source {source!r}; known: {', '.join(sorted(REGISTRY))}")
    return REGISTRY[source]


def _paused_hosts(rt: Runtime) -> dict[str, str]:
    """The hosts that sat out the rest of this run after requests in a row got no response, with the reason (SCR-039)."""
    return {st.host: st.run_paused for st in rt.fetcher.pacer.hosts.values() if st.run_paused}


class Fetched(NamedTuple):
    """One discovery read: the body, or why there is none (the exception's type and message, or the HTTP status); `status` is
    the HTTP status when a response came back at all; `final_url` the URL that served the body (where a redirect ended), which
    its relative links resolve against."""

    body: bytes | None
    why: str | None = None
    status: int | None = None
    final_url: str | None = None


def _own_hosts(a: SourceAdapter) -> tuple[str, ...]:
    """The hosts an adapter reads for its publisher: its hosts and its file hosts (`redirect_refusal`)."""
    return a.hosts + a.file_hosts


def _fetch_body(rt: Runtime, url: str, own_hosts: tuple[str, ...] = ()) -> Fetched:
    """A URL through the fetcher with every refusal, block and network error turned into the reason it was not read, so
    discovery reports why instead of "not fetched" (SCR-039). A body the request found on a host that does not speak for the
    publisher of `url` (`redirect_refusal`, with `own_hosts`, the adapter's) is not read either: what another publisher's page
    lists is never filed under this one (SCR-049)."""
    try:
        r = rt.fetcher.fetch(url)
    except (AccessDenied, RobotsDisallowed, RedirectError, PacingError, Blocked, NetworkError, RequestFailed) as e:
        return Fetched(None, describe(e))
    foreign = r.refusal(own_hosts)
    if foreign:
        return Fetched(None, foreign, r.status, r.final_url)
    if r.status >= 400:
        return Fetched(None, f"HTTP {r.status}", r.status, r.final_url)
    if not r.content:
        return Fetched(None, f"HTTP {r.status} with an empty body", r.status, r.final_url)
    return Fetched(r.content, None, r.status, r.final_url)


def _url_names(a: SourceAdapter, url: str) -> dict:
    """What the adapter names from a discovered URL alone: `category_of(url)` and `mpn_of` on the URL's handle (`handle_from_url`,
    the last path segment without the query or fragment unless the adapter reads the product's name in the query), so a query or
    a fragment never reaches an MPN (SCR-047)."""
    return {"category": a.category_of(url), "mpn": a.mpn_of(None, None, a.handle_from_url(url))}


def _reason(url: str, why: str | None) -> str:
    """The report line for a URL that was not read: the reason, prefixed with the URL unless the reason already names it."""
    why = why or "not read"
    return why if url in why else f"{url}: {why}"


def browser_fetch(rt: Runtime, url: str, wait_for: str | None = None) -> FetchResult:
    """One page through the browser session (SCR-005) with the same gates as HTTP: `HttpFetcher.gate` (register, robots or the
    row's override) → the session → the host's pacing turn → `get` → verbatim DOM and screenshot in the capture store. The
    session is created on first use (`make_browser`, or the one a test put on `rt.browser`) before the turn is taken, so with no
    Chrome to drive (`NoBrowser`, SCR-056) nothing is requested or paced. The browser follows redirects, refreshes and scripts
    by itself, so every navigation after the URL asked passes the same gate before it is requested (SCR-049): a refused one is
    not requested and the fetch stops with the refusal. The final URL is checked again before anything is kept, so a page that
    ended where the register or robots.txt refuses is never saved. The page carries its document's HTTP status (SCR-055): a
    401, 403 or 429 is a block, as a challenge page is, which stops the host that served it (`Blocked.url`, where the browser
    ended) and raises `Blocked`; the response is recorded with the pacer of the host where it ended (a 429 or 503 backs it off)
    and of the host asked, and logged, before anything is saved; an error status returns without a capture, as `HttpFetcher`
    does; a page that cannot tell its status is not kept (`RequestFailed`, no host charged), since a not-found page would read
    as content. A page that never comes back (the driver's page-load timeout, a net:: error, a crashed tab: `NoPage`, or one of
    `driver_errors()` from a session that does not say where) is a request without a response from the host whose request was
    out (SCR-039), and `NetworkError` fails this one record, so the run goes on. A timeout during which a navigation of the
    page waited for its pacing turn, or that came while the guard still held a navigation for its checks, ran out on
    Rotorforge's side, not evidence that a host did not answer: the record fails and no host is counted. The capture records
    the route and the browser's user agent (SCR-054); the result carries the register row of the host where the page ended
    (`final_rule`)."""
    rule = rt.fetcher.gate(url, pace=False)
    if rt.browser is None:
        rt.browser = make_browser(rt.settings)  # NoBrowser propagates: nothing was requested, no turn was taken
    rt.fetcher.pacer.acquire(host_of(url))
    waited = rt.fetcher.pacer.waited_s  # what the pacer adds from here are the turns of the navigations after `url`
    try:
        page = rt.browser.get(url, wait_for=wait_for, gate=lambda hop: rt.fetcher.gate_next(hop, f"the browser was sent on from {url} to {hop}, which was not requested"))
    except Blocked as e:
        rt.fetcher.pacer.block(host_of(e.url or url), _block_reason(e, url))
        raise
    except NoPage as e:
        raise _no_page(rt, url, e.url, e.cause, rt.fetcher.pacer.waited_s - waited, e.held) from e
    except driver_errors() as e:  # a session that does not say which request was out: the URL asked
        raise _no_page(rt, url, url, e, rt.fetcher.pacer.waited_s - waited) from e
    final = page.final_url or url
    final_rule = rule if final == url else rt.fetcher.gate_next(final, f"the browser ended at {final} from {url}; nothing it read was kept", pace=False)
    status = page.status
    for answered in dict.fromkeys((host_of(url), host_of(final))):  # the host asked answered (a redirect, when it is not where the page ended)
        rt.fetcher.pacer.record(answered, status if answered == host_of(final) else None)
    content = page.html.encode("utf-8")
    ctype = "text/html; charset=utf-8"
    headers = {"x-rotorforge-route": "browser", "x-final-url": final}
    rt.fetcher.log.append({"url": url, "status": status, "action": "browser" if status is not None else "no status", "elapsed_s": round(page.elapsed_s, 3),
                           **({"final_url": final} if final != url else {})})
    if status is None:
        error = "the browser gave no HTTP status for the page (Navigation Timing has none)"
        raise RequestFailed(f"{url}: {error}; nothing was kept", url, host_of(final), error)
    if status >= 400:
        return FetchResult(url, status, content, ctype, headers, None, False, page.elapsed_s, rule, final, final_rule=final_rule)
    cap = rt.store.save(url, content, ctype, status, headers, screenshot=page.screenshot_png, route="browser", user_agent=page.user_agent)
    return FetchResult(url, status, content, ctype, headers, cap, False, page.elapsed_s, rule, final, final_rule=final_rule)


def _block_reason(e: Blocked, url: str) -> str:
    """The pacer's reason for a block met in the browser at `url`: what `detect_block` named (an HTTP status, a challenge, a
    CAPTCHA), without the URLs the message names, with the route named."""
    text = str(e).removeprefix(f"{url}: ")
    if e.url and e.url != url:
        text = text.removesuffix(f" at {e.url}")
    return f"{text or 'challenge page'} in the browser"


def _no_page(rt: Runtime, url: str, where: str, cause: BaseException, held_s: float, holding: bool = False) -> NetworkError:
    """The `NetworkError` of a browser page asked at `url` that never came back, with the pacer and the log told: `where` is the
    main-frame request that was out, `held_s` the seconds the pacer made the navigations after `url` wait for their turns,
    `holding` whether the guard was still holding a navigation for its checks when the driver gave up. A timeout after such a
    wait, or during such a hold, ran out on Rotorforge's side of the page-load timeout and counts for no host; anything else is
    a request without a response from the host of `where` (SCR-039)."""
    error, host = describe_driver_error(cause), host_of(where)
    at = f" at {where}" if where != url else ""
    entry = {"url": url, "status": None, "route": "browser", "error": error, **({"at": where} if where != url else {})}
    if (held_s > 0 or holding) and isinstance(cause, driver_timeouts()):
        rt.fetcher.log.append({**entry, "action": "held by the guard", "held_s": round(held_s, 3), "holding": holding})
        held = " and ".join(([f"{held_s:.1f} s of pacing waits"] if held_s > 0 else []) + (["a navigation still held for its checks when the time ran out"] if holding else []))
        return NetworkError(f"{url}: {error}{at} (the browser brought no page back after the guard held its navigations inside the page-load timeout: {held}; "
                            f"{host} is not counted for it)", url, host, None)
    paused = rt.fetcher.pacer.network_failure(host, error)
    rt.fetcher.log.append({**entry, "action": "paused" if paused else "network error"})
    tail = f"; {host} sits out the rest of this run: {paused}" if paused else ""
    return NetworkError(f"{url}: {error}{at} (the browser brought no page back){tail}", url, host, paused)


def _file_index_page(a: SourceAdapter, fr: Frontier, html: str, url: str, out: dict, served: str | None = None) -> None:
    """One index page into the frontier: the adapter's own `index_entries` when it has one (board lists, JSON directory listings,
    SCR-016; the motors index, SCR-038; a GitBook site's llms.txt, CAT-031), else every product link and linked datasheet or .dat
    on the page. Either way the page's relative links resolve against `served`, the URL that served the page (`url`, the URL
    filed, when none is given; SCR-049): `index_entries` gets it as `base`, and its own rules keep naming the page by `url`.
    Entries other than the page itself are filed with the page as their parent. A hold an index reader gives an entry
    (Holybro: no category, several products) is its statement on each reading: one its latest reading no longer gives is lifted.
    An entry whose names a reading changes is fetched whole and read under the new names at the next refresh (`_renamed`)."""
    base = served or url
    index_entries = getattr(a, "index_entries", None)
    if index_entries is not None:
        replaces = getattr(a, "reads_frontier_meta", False)  # its parser reads these lines: this reading replaces the last, None included
        for u, meta in index_entries(html, url, base=base):  # the page's links read where it was served; its entry is the URL filed
            read_as = _read_as(fr.records.get(u))
            rec = fr.add(u, kind_for_url(u), parent_url=None if u == url else url, meta=meta)
            if replaces:
                rec.meta.update(meta)
            if not meta.get("held"):
                rec.meta.pop("held", None)
            _renamed(rec, read_as, out)
        return
    found = [u for u in links(html, base) if a.is_product_url(u)] + [u for u in linked_files(html, base, (".pdf", ".dat")) if a.is_product_url(u) or kind_for_url(u) == "pdf"]
    for u in found:
        k = kind_for_url(u)
        if k == "image":
            continue
        fr.add(u, k, parent_url=url, meta=_url_names(a, u))


def discover(source: str, settings: ScrapeSettings | None = None, rt: Runtime | None = None, dry_run: bool = False, max_json_pages: int = 40) -> dict:
    """Seeds → frontier. Shopify sources page through products.json; sitemap seeds walk indexes; other seeds are index pages whose
    product and file links are filed, each named by what the adapter reads off the URL alone (`_url_names`: no query or fragment in
    an MPN, SCR-047), page after page while the adapter's `pager` names a next page that was not read in this run (the motors
    index of miniquadtestbench, SCR-038; the default pager names none). The frontier keeps what an earlier discovery knew where a
    new one states nothing, except for
    an adapter whose parser reads the frontier meta (`reads_frontier_meta`, the UIUC volume page's lines for a data file, CAT-039):
    there the index's new reading of each entry it lists replaces the last one key by key, None included, so an entry never mixes
    a line its page no longer states with the page's current lines. A seed, sitemap or index page the request found on a host that
    does not speak for the adapter's publisher (`redirect_refusal`) is reported and nothing on it is filed (SCR-049); one found
    within the publisher's hosts is read against the URL that served it. An index reader's holds are its statement on each reading: a
    hold its latest reading no longer gives is lifted. An entry whose names a reading changes is fetched whole and read under the
    new names at the next refresh (`_renamed`; `renamed` counts them). Returns counts; `dry_run` lists the seeds without fetching. A
    URL that was not read is reported with the reason (the refusal's, the block's or the network error's type and message, or the
    HTTP status) and the run goes on with the next one; a sitemap other than the seed that answers 404 or 410 (the conventional
    /sitemap.xml probe) is not an error."""
    a = _adapter(source)
    rt = rt or runtime(settings)
    out: dict = {"source": source, "kind": a.kind, "status": a.status, "seeds": list(a.seeds), "added": 0, "skipped": None, "renamed": 0, "errors": []}
    if a.status != "built" or not a.seeds:
        out["skipped"] = f"adapter is {a.status} with {len(a.seeds)} seeds: no discovery until the register row and terms allow it ({a.note})"
        return out
    if dry_run:
        out["skipped"] = "dry run: seeds listed, nothing fetched"
        return out
    fr = Frontier(rt.settings.frontier_dir, source)
    before = len(fr.records)
    for seed in a.seeds:
        try:
            if "/products.json" in seed:
                base = seed.split("/products.json")[0] + "/"
                for page in range(1, max_json_pages + 1):
                    url = shopify_products_url(base, page, SHOPIFY_PAGE_SIZE)
                    got = _fetch_body(rt, url, _own_hosts(a))
                    if got.body is None:
                        out["errors"].append(_reason(url, got.why))
                        break
                    try:
                        products = shopify_products(got.body, base)
                    except ValueError as e:  # an HTML page, a bare list, a null list: no products.json page (SCR-057); the walk stops here
                        out["errors"].append(f"{url}: not a products.json page ({type(e).__name__}: {e})")
                        break
                    if not products:
                        break
                    if a.kind == "store":
                        fr.add(url, "listing", meta={"page": page})
                    for p in products:
                        v = p.variants[0] if p.variants else None
                        meta = {"title": p.title, "product_type": p.product_type, "handle": p.handle, "sku": v.sku if v else None, "vendor": p.vendor,
                                "category": a.category_of(p.url, p.product_type, p.title, p.tags), "mpn": a.mpn_of(p.title, v.sku if v else None, p.handle)}
                        if a.kind != "store":
                            fr.add(p.url, "product", meta=meta)
                    if len(products) < SHOPIFY_PAGE_SIZE:
                        break
            elif seed.endswith((".xml", ".xml.gz")) or "sitemap" in seed:
                host = host_of(seed)

                def sitemap_body(u: str, seed: str = seed) -> bytes | None:
                    got = _fetch_body(rt, u, _own_hosts(a))
                    if got.body is None and (u == seed or got.status not in (404, 410)):  # a probe that does not exist is no error
                        out["errors"].append(_reason(u, got.why))
                    return got.body

                urls = discover_sitemaps(seed, sitemap_body, seeds=[seed] + rt.fetcher.robots.sitemaps(host))
                file_urls(fr, urls, a.is_product_url, meta_for=lambda u: _url_names(a, u))
            else:
                page_url: str | None = seed
                seen: set[str] = set()
                while page_url is not None and page_url not in seen:  # an index printed over pages: the adapter's `pager` names the next one
                    seen.add(page_url)
                    got = _fetch_body(rt, page_url, _own_hosts(a))
                    if got.body is None:
                        out["errors"].append(_reason(page_url, got.why))
                        break
                    html = got.body.decode("utf-8", "replace")
                    served = got.final_url or page_url  # the page's relative links resolve against the URL that served it (SCR-049)
                    _file_index_page(a, fr, html, page_url, out, served)
                    page_url = a.pager(html, served, len(seen))
        except (AccessDenied, RobotsDisallowed, RedirectError, PacingError, Blocked, NetworkError, RequestFailed) as e:
            out["errors"].append(_reason(seed, describe(e)))
    fr.save()
    out["added"] = len(fr.records) - before
    out["frontier"] = fr.counts()
    out["paused_hosts"] = _paused_hosts(rt)
    out["log"] = rt.fetcher.log[-5:]
    return out


# ----------------------------------------------------------------------------- naming and parsing a capture (refresh_specs, reparse)
@dataclass
class Naming:
    """What names the part a capture belongs to."""

    category: str | None
    mpn: str | None
    title: str | None
    note: str | None = None  # the candidate's note on which page and page fields named the part, when a page's markup did (SCR-040)
    held: str | None = None  # why the record is held instead: nothing names it, the page is another maker's, the naming code failed, or its entry holds it
    error: str | None = None  # the line for the report's `errors` when the adapter's naming code raised on this page
    found: str | None = None  # what this capture's own markup named ("category motor from the page title, ..."), counted as `named_from_page`
    entry_held: bool = False  # `held` is the frontier entry's own hold (an index reader's, or the one a page passed to a file it links)


def _missing(category: str | None, mpn: str | None, needs_mpn: bool) -> str:
    return " and ".join(k for k, have in (("category", category), ("MPN", mpn or not needs_mpn)) if not have)


def _adapter_failed(url: str, step: str, e: Exception) -> tuple[str, str]:
    """The `errors` line and the `held` reason for an exception in an adapter's own code on one page: the record is held, the
    capture stays for a reparse once the adapter is fixed, and the run goes on (SCR-039)."""
    why = describe(e)
    return f"{url}: {step} failed: {why}", f"{step} failed ({why}); the capture is saved for a reparse"


def _same_part(a: str, b: str) -> bool:
    """Two part numbers with case, spacing and punctuation aside ('KDE6213XF-108' and 'kde6213xf 108'); nothing looser."""
    def key(text: str) -> str:
        return re.sub(r"[^a-z0-9]", "", text.lower())

    return bool(key(a)) and key(a) == key(b)


def name_record(a: SourceAdapter, rec: FrontierRecord, content_type: str | None, content: bytes, served: str | None = None) -> Naming:
    """The frontier meta names the part (discovery read it off the URL, the product type or a listing; a linked file has the
    name of the page that links it, with that page's note when its markup named the part). A product page whose meta lacks
    the category or the MPN is named from the page itself through the adapter's `name_from_page` (SCR-040), which fills only
    what is missing; a list page (an index the adapter's `parse_many` splits into parts) needs no MPN of its own. Never
    guessed: what nothing names, or a page whose JSON-LD brand is another maker's, leaves the record held with the reason. A
    frontier entry that holds the record holds it with its reason before anything is read: an index reader's statement (Holybro's
    llms.txt reader for a section without a category or a part documenting several products) or the hold a page passed to a file
    it links (`entry_held`). A product page whose request ended at another document (`served`, the URL that served the body,
    SCR-049) is read as that document: it names itself by the URL that served it, and where its entry names the part, an MPN the
    page names that is not the entry's holds the record with both, since the entry named the page asked for and the body is
    another page's. Never raises for the adapter: an exception in its `name_from_page` (or in the `category_of` / `mpn_of` that
    it calls) holds the record and comes back as `error`, so one page never ends a run."""
    category, mpn, title = rec.meta.get("category"), rec.meta.get("mpn"), rec.meta.get("title")
    if rec.meta.get("held"):
        return Naming(category, mpn, title, held=rec.meta["held"], entry_held=True)
    needs_mpn = not rec.meta.get("list")
    html = rec.kind == "product" and bool(content_type) and "html" in (content_type or "")
    moved = served if served is not None and not same_document(served, rec.url) else None  # the body is another document's
    if category and (mpn or not needs_mpn):
        if moved is None or not html or not mpn:
            return Naming(category, mpn, title, note=rec.meta.get("named_from"))
        try:
            other = a.name_from_page(content.decode("utf-8", "replace"), moved).get("mpn")
        except Exception as e:
            error, held = _adapter_failed(rec.url, "naming the part from the page", e)
            return Naming(category, mpn, title, held=held, error=error)
        if other and not _same_part(other, mpn):
            return Naming(category, mpn, title, held=f"the request ended at {moved}, whose page names {other}, not the {mpn} its frontier entry names; {HUMAN_NAMES_IT}")
        return Naming(category, mpn, title, note=rec.meta.get("named_from"))
    if not html:
        return Naming(category, mpn, title, held=f"{_missing(category, mpn, needs_mpn)} unknown; {HUMAN_NAMES_IT}")
    try:
        page = a.name_from_page(content.decode("utf-8", "replace"), moved or rec.url)
    except Exception as e:
        error, held = _adapter_failed(rec.url, "naming the part from the page", e)
        return Naming(category, mpn, title, held=held, error=error)
    if page.get("held"):
        return Naming(category, mpn, title, held=page["held"])
    found: dict[str, str] = {}
    if not category and page.get("category"):
        category = found["category"] = page["category"]
    if needs_mpn and not mpn and page.get("mpn"):
        mpn = found["MPN"] = page["mpn"]
    if not category or (needs_mpn and not mpn):
        return Naming(category, mpn, title, held=f"{_missing(category, mpn, needs_mpn)} unknown to the frontier entry and to the page; {HUMAN_NAMES_IT}")
    by = page.get("named_by") or {}
    what = ", ".join(f"{label} {value} from the {by.get(label.lower(), 'page')}" for label, value in found.items())
    return Naming(category, mpn, title or page.get("title"), note=PAGE_NOTE.format(found=what), found=what)


def _spec_url(a: SourceAdapter, rec: FrontierRecord) -> str:
    """Where a record's body is read and its capture saved: a product page at the adapter's `spec_url` (GitBook serves a page's
    specification at <path>.md, CAT-031), a file at its own URL."""
    return a.spec_url(rec.url) if rec.kind == "product" else rec.url


def _read_as(rec: FrontierRecord | None) -> dict | None:
    """The names a record's body is read under (`READ_AS`); None for a URL the frontier does not hold yet."""
    return None if rec is None else {k: rec.meta.get(k) for k in READ_AS}


def _renamed(rec: FrontierRecord, read_as: dict | None, out: dict) -> None:
    """A record whose names changed after its body was fetched (`read_as`, from `_read_as` ahead of the change) is read again under the
    new ones: its ETag and Last-Modified are dropped, so its next fetch is unconditional (a conditional GET would answer 304, and the
    spec refresh reads nothing on a 304, which would leave its records under the old names), and it is due at once. A blocked or gone
    record stays so and a record in its failure backoff keeps its retry time; each is fetched whole when it is next fetched. A new
    record, or one whose names did not change, is left as it is. Counted under `renamed`."""
    if read_as is None or read_as == _read_as(rec):
        return
    rec.etag = rec.last_modified = None
    if rec.status not in ("blocked", "gone") and not rec.failures:
        rec.next_due = None
    out["renamed"] += 1


def _file_linked(fr: Frontier, urls: list[str], page_url: str, name: dict, out: dict, held: str | None = None, variants: list[dict] | None = None,
                 named_from: str | None = None) -> None:
    """A product page's datasheets, .dat files and data pages join the frontier under the page's name (SCR-018), so their fields land
    on the page's component ids: with a hold reason when the page is held by its entry or gave no record the files could be named
    by, with its variants when it gave one record per variant (`fetch.variant_names`), so a file is read once per variant, and with
    the note its candidate will carry when the page's markup named the part (`named_from`, SCR-040). The hold, the variants and the
    note follow the page's latest reading: one the page no longer gives is removed, and a file whose names this changes is fetched
    whole and read under the new ones at its next fetch, never answered 304 under the old ones (`_renamed`)."""
    for u in urls:
        read_as = _read_as(fr.records.get(u))
        r = fr.add(u, kind_for_url(u), parent_url=page_url, meta=name)
        for key, value in (("held", held), ("variants", variants), ("named_from", named_from)):
            if value:
                r.meta[key] = value
            else:
                r.meta.pop(key, None)
        _renamed(r, read_as, out)
        out["linked"] += 1


def _file_from_page(fr: Frontier, urls: list[str], rec: FrontierRecord, naming: Naming, out: dict, held: str | None = None,
                    variants: list[dict] | None = None) -> None:
    """What a product page passes on to the files and pages it links (`_file_linked`). A named page passes its name, with the note
    when its markup named the part (SCR-040), the variants it gave records of, and `held` when it gave no record its files could be
    named by. A page its frontier entry holds (an index reader's statement) passes its entry's name and that hold, so what it links
    is held with the same reason. A page nothing names passes nothing on: the file is filed without a name, and a name another page
    gave it stays."""
    if naming.held and not naming.entry_held:
        for u in urls:
            fr.add(u, kind_for_url(u), parent_url=rec.url)
            out["linked"] += 1
        return
    named_from = LINKED_NOTE.format(url=rec.url, found=naming.found) if naming.found else None
    _file_linked(fr, urls, rec.url, {"category": naming.category, "mpn": naming.mpn, "title": naming.title}, out, held=naming.held or held,
                 variants=variants, named_from=named_from)


def _linked_page_urls(a: SourceAdapter, rt: Runtime, rec: FrontierRecord, html: str, out: dict, base: str | None = None) -> list[str]:
    """The pages a product page links that hold its data, as the adapter's `linked_pages(html, url)` names them (a motor test page's
    full results page on miniquadtestbench, SCR-038), read against `base`, the URL that served the page (the record's URL when none
    is given, SCR-049), each on a host with a register row: they join the frontier under the page's name, as a linked datasheet
    does (SCR-018), and the next refresh reads them. An exception in the hook is listed under `errors` and names none; the page
    itself is still parsed."""
    hook = getattr(a, "linked_pages", None)
    if hook is None:
        return []
    try:
        urls = list(hook(html, base or rec.url))
    except Exception as e:
        out["errors"].append(f"{rec.url}: listing the linked pages failed: {describe(e)}")
        return []
    return [u for u in urls if rt.register.rule_for_host(host_of(u)) is not None]


def table_picture_urls(a: SourceAdapter, rec: FrontierRecord, content_type: str | None, html: str, base: str | None = None) -> list[str] | None:
    """The pictures of a product page's tables the adapter names through its `table_images` hook (CAT-012), in page order, read
    against `base`, the URL that served the page (the record's URL when none is given); None for an adapter without the hook
    and for anything but an HTML product page. Raises what the hook raises."""
    hook = getattr(a, "table_images", None)
    if hook is None or rec.kind != "product" or not content_type or "html" not in content_type:
        return None
    return list(hook(html, base or rec.url))


def _note_naming(naming: Naming, url: str, out: dict) -> bool:
    """Count and report one record's naming in the run report; False when the record is held and goes no further."""
    if naming.error:
        out["errors"].append(naming.error)
    if naming.found:
        out["named_from_page"] += 1
    if naming.held:
        out["held"].append({"url": url, "why": naming.held})
        return False
    return True


@dataclass
class Parsed:
    """What the adapter's parser made of one capture (`_parse_capture`)."""

    kept: list[CandidateRecord] = field(default_factory=list)  # the candidates to write: held ones left out, the rest with the naming note and the row's terms
    variants: list[dict] = field(default_factory=list)  # the variants the records describe (`fetch.variant_names`); [] for records of whole parts
    failed: str | None = None  # the exception's type when the page was not parsed: it gave no record


def _parse_capture(a: SourceAdapter, rec: FrontierRecord, naming: Naming, cap: Capture, content: bytes, rule: AccessRule | None, images: list[str] | None,
                   out: dict) -> Parsed:
    """The adapter's parser on one capture, shared by `refresh_specs` and `reparse` so both give the same candidates: `parse_many`
    for pages that hold several parts or variants, `parse_specs` with the table pictures when the adapter names them, else
    `parse_specs`. An adapter whose parser reads what discovery wrote into the frontier entry (`reads_frontier_meta`: the UIUC
    volume page's lines for a data file, CAT-039) gets a copy of that meta. A file a page with variants links (its entry carries
    the page's `variants`) states its figures for the whole part, so its record is given once per variant (`fetch.for_variants`),
    never under the part's bare MPN that no record of the page has. A redirected page's record names the URL that served it as
    its source and notes the URL asked (`attribute_redirect`, SCR-049); `rule` is the register row of the host that served the
    body, whose terms, cost, robots, route and (where the adapter leaves it unknown) licence the record carries, and the caller
    has made sure that host speaks for the adapter's publisher (`redirect_refusal`). Held candidates are listed with the reason;
    the rest carry the page's naming note. A parse failure is reported, never fatal (`failed`); the capture stays for the next
    parser."""
    try:
        raw = CaptureStore.as_raw_capture(cap)
        extra = {"meta": dict(rec.meta)} if getattr(a, "reads_frontier_meta", False) else {}
        parse_many = getattr(a, "parse_many", None)  # adapters whose pages hold several parts define it (SCR-016); otherwise one candidate per page
        if parse_many is not None:
            cands = parse_many(raw, content, naming.category, naming.mpn, naming.title, **extra)
        elif images is not None:
            cands = [a.parse_specs(raw, content, naming.category, naming.mpn, naming.title, images=images, **extra)]
        else:
            cands = [a.parse_specs(raw, content, naming.category, naming.mpn, naming.title, **extra)]
        if rec.kind != "product" and rec.meta.get("variants"):
            cands = [v for c in cands for v in for_variants(c, rec.meta["variants"], rec.parent_url)]
    except Exception as e:
        out["errors"].append(f"{rec.url}: parse failed: {describe(e)}")
        return Parsed(failed=type(e).__name__)
    kept: list[CandidateRecord] = []
    for cand in cands:
        why = is_held(cand)
        if why:
            out["held"].append({"url": rec.url, "why": why})
            continue
        if naming.note:
            cand.notes.insert(0, naming.note)  # the naming note heads the candidate's notes
        attribute_redirect(cand, cap)
        apply_rule(cand, rule)
        kept.append(cand)
    return Parsed(kept, variant_names(cands))


def _unparsed_hold(a: SourceAdapter, parsed: Parsed) -> str | None:
    """The hold on the files of a page that was not parsed, when the adapter may split such a page into several records
    (`parse_many`): the records their figures belong to are unknown. None for a parsed page, and for a page the adapter reads as
    one record, which its frontier entry names."""
    if parsed.failed is None or getattr(a, "parse_many", None) is None:
        return None
    return f"the page that links it was not parsed ({parsed.failed}), so the part its figures belong to is unknown: held for a human"


def _candidates_path(rt: Runtime, source: str, suffix: str = "") -> Path:
    d = Path(rt.settings.candidates_dir)
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{source}_{rt.now.strftime('%Y%m%dT%H%M%S')}{suffix}.json"


def _write_candidates(records: list[CandidateRecord], path: Path) -> None:
    """The engine's candidates file, with the naming note of each record a page's markup named (SCR-040: its own page, or the
    page that links the file) at the head of the component's `notes`, once: the file must say which page and which page
    field named the part, whether the engine's writer puts the record's notes in that field or only the unmapped keys."""
    write_candidates(records, path)
    named = [next((n for n in r.notes if n.startswith(NAMED_PREFIX)), None) for r in records]
    if not any(named):
        return
    data = json.loads(path.read_text())
    missing = False
    for comp, note in zip(data["components"], named, strict=True):
        have = comp.get("notes") or ""
        if note and note not in have:
            comp["notes"] = f"{note}; {have}" if have else note
            missing = True
    if missing:
        path.write_text(json.dumps(data, indent=1))


def refresh_specs(source: str, settings: ScrapeSettings | None = None, rt: Runtime | None = None, limit: int | None = None, dry_run: bool = False) -> dict:
    """Due product / PDF / .dat records → conditional GET → capture → the adapter's parser → candidate file. A product page is read
    where its adapter serves the specification (`spec_url`: GitBook's <path>.md). A page whose frontier entry lacks the category or
    the MPN is named from the page (SCR-040, `named_from_page` counts them); what nothing names is held, not guessed, and so is a
    record its entry holds, with the entry's reason. Linked datasheets and .dat files found on a product page, HTML or Markdown,
    join the frontier (SCR-018) after the page is parsed, under the names of the page's records: a page that gave one record per
    variant files them with its variants, and such a file gives one record per variant (`fetch.for_variants`), never one under the
    part's bare MPN that no record of the page has; a page its markup named gives them the same note. When the page is not
    parsed, a page the adapter reads as one record still names its files; a page the adapter may split into several records
    (`parse_many`) files them held, since the records their figures belong to are unknown. A page its entry holds files them
    with that hold; a page nothing names files them without a name. The pages that hold a product page's data, where the adapter
    names them (`linked_pages`, SCR-038), join the frontier under the page's name the same way. A file whose names a page's
    reading changes (a hold set or lifted, variants given or taken away, another name) loses its ETag and Last-Modified and is
    due at once (`renamed` counts them), so its next fetch is unconditional and it is read under the new names, later in this
    run when it is due here after the page, else at the next run.
    A request that gets no response fails that one record on the frontier's backoff and the run goes on; a host that fails
    `max_network_failures` times in a row sits out the rest of the run, its records stay due (`left_due`) and `paused_hosts`
    names it (SCR-039). When no browser session can be started (`NoBrowser`), the browser-route records stay due at once for
    the next run (`left_due`), none is failed, the session is not tried again in the run and `no_browser` names why (SCR-056).
    An exception in the adapter's naming or picture hook holds that record and is listed under `errors`.
    However the loop ends, the frontier and the candidates read so far are saved together."""
    a = _adapter(source)
    rt = rt or runtime(settings)
    fr = Frontier(rt.settings.frontier_dir, source)
    due = fr.due(rt.now, limit=limit)
    due = [r for r in due if r.kind in SPEC_KINDS]
    out: dict = {"source": source, "due": len(due), "fetched": 0, "unchanged": 0, "gone": 0, "blocked": 0, "failed": 0, "candidates": 0, "named_from_page": 0,
                 "held": [], "linked": 0, "renamed": 0, "left_due": 0, "errors": []}
    if dry_run:
        out["would_fetch"] = [_spec_url(a, r) for r in due[:20]]
        return out
    records: list[CandidateRecord] = []
    try:
        for rec in due:
            if rt.fetcher.pacer.state(host_of(rec.url)).run_paused:
                out["left_due"] += 1  # its host stopped answering earlier in this run; the record waits for the next run
                continue
            url = _spec_url(a, rec)
            browser = a.route == AccessRoute.BROWSER and rec.kind == "product"  # pages that need JavaScript; files stay on HTTP
            if browser and "no_browser" in out:
                out["left_due"] += 1  # no browser could be started earlier in this run: the record waits for the next run
                continue
            try:
                if browser:
                    res = browser_fetch(rt, url, wait_for=a.wait_for)  # the UC session behind the same register, robots and pacing
                else:
                    res = rt.fetcher.fetch(url, etag=rec.etag, last_modified=rec.last_modified)
            except NoBrowser as e:  # no Chrome to drive (SCR-056): nothing was requested; this and every later browser record stay due
                out["no_browser"] = describe(e)
                out["left_due"] += 1
                continue
            except EmptyShell as e:
                fr.mark_blocked(rec.url, str(e))  # this page needs the browser route; the host is fine and the run goes on
                out["blocked"] += 1
                out["errors"].append(str(e))
                continue
            except Blocked as e:
                fr.mark_blocked(rec.url, str(e))
                out["blocked"] += 1
                out["errors"].append(str(e))
                break  # a block stops the host for this run; a human decides (docs/ACQUISITION.md)
            except (AccessDenied, RobotsDisallowed, RedirectError) as e:
                fr.mark_failed(rec.url, f"{type(e).__name__}: {e}", rt.now)
                out["failed"] += 1
                out["errors"].append(str(e))
                continue
            except (NetworkError, RequestFailed) as e:  # a request that failed past the network errors fails the record too (SCR-058)
                fr.mark_failed(rec.url, describe(e), rt.now)  # the frontier's backoff: due again after 24 h, then 48 h, ...
                out["failed"] += 1
                out["errors"].append(describe(e))
                continue
            except PacingError as e:
                out["errors"].append(str(e))
                if e.host is not None and e.host != host_of(url):  # a redirect or navigation led to a host that must wait; the record's own goes on
                    fr.mark_failed(rec.url, f"{type(e).__name__}: {e}", rt.now)
                    out["failed"] += 1
                    continue
                break
            if res.unchanged:
                fr.mark_unchanged(rec.url, rt.now)
                out["unchanged"] += 1
                continue
            if res.status in (404, 410):
                fr.mark_gone(rec.url, res.status)
                out["gone"] += 1
                continue
            if res.status >= 400 or res.capture is None:
                fr.mark_failed(rec.url, f"HTTP {res.status}", rt.now)
                out["failed"] += 1
                continue
            fr.mark_fetched(rec.url, res.capture.sha256, res.headers.get("ETag") or res.headers.get("etag"), res.headers.get("Last-Modified") or res.headers.get("last-modified"), rt.now)
            out["fetched"] += 1
            foreign = res.refusal(_own_hosts(a))
            if foreign:  # another publisher's host served it: nothing it says or links is this adapter's (SCR-049)
                out["held"].append({"url": rec.url, "why": foreign})
                continue
            naming = name_record(a, rec, res.content_type, res.content, res.final_url if res.final_url != res.url else None)
            html = bool(res.content_type) and "html" in res.content_type
            md = is_markdown(res.content_type, res.url)  # a Markdown page (GitBook's <path>.md): its link targets are read as well as its HTML links
            files: list[str] = []
            if rec.kind == "product" and (html or md):
                # relative links resolve against the URL that served the page (SCR-049)
                files = [u for u in linked_files(res.text, res.final_url, (".pdf", ".dat"), markdown=md) if rt.register.rule_for_host(host_of(u)) is not None]
            if rec.kind == "product" and html:
                _file_from_page(fr, _linked_page_urls(a, rt, rec, res.text, out, res.final_url), rec, naming, out)
            if not _note_naming(naming, rec.url, out):
                _file_from_page(fr, files, rec, naming, out)  # its entry's hold, or no name when nothing names the page
                continue
            try:
                pictures = table_picture_urls(a, rec, res.content_type, res.text, res.final_url)
            except Exception as e:
                error, held = _adapter_failed(rec.url, "listing the table pictures", e)
                out["errors"].append(error)
                out["held"].append({"url": rec.url, "why": held})
                parsed = Parsed(failed=type(e).__name__)
            else:
                images = _fetch_pictures(rt, pictures, out, _own_hosts(a)) if pictures is not None else None  # CAT-012: behind the same register and pacing
                parsed = _parse_capture(a, rec, naming, res.capture, res.content, res.final_rule, images, out)
                records += parsed.kept
            _file_from_page(fr, files, rec, naming, out, held=_unparsed_hold(a, parsed), variants=parsed.variants)  # under the names of the page's records
    finally:  # a crash in this loop still keeps every record already read: the frontier and its candidates are saved together
        fr.save()
        if records:
            path = _candidates_path(rt, source)
            _write_candidates(records, path)
            out["candidates"], out["candidates_file"] = len(records), str(path)
    out["frontier"] = fr.counts()
    out["paused_hosts"] = _paused_hosts(rt)
    return out


def _fetch_pictures(rt: Runtime, urls: list[str], out: dict, own_hosts: tuple[str, ...] = ()) -> list[str]:
    """The pictures of a page's tables, each through the fetcher (its host needs a register row: the adapter's `file_hosts`); the
    saved paths in page order. A picture that could not be fetched is reported and left out, and so is one the request found on
    a host that does not speak for the page's publisher (`redirect_refusal` with `own_hosts`, SCR-049)."""
    paths: list[str] = []
    for u in urls:
        try:
            r = rt.fetcher.fetch(u)
        except (AccessDenied, RobotsDisallowed, RedirectError, PacingError, Blocked, EmptyShell, NetworkError, RequestFailed) as e:
            out["errors"].append(f"{u}: {type(e).__name__}: {e}")
            continue
        foreign = r.refusal(own_hosts)
        if foreign:
            out["errors"].append(foreign)
            continue
        if r.capture is not None and r.status < 400:
            paths.append(r.capture.path)
        else:
            out["errors"].append(f"{u}: HTTP {r.status}")
    return paths


# ----------------------------------------------------------------------------- reparse (SCR-042)
def _capture_host(url: str) -> str:
    """The capture store's directory name for a URL's host (as `CaptureStore.save` names it)."""
    return capture_host(url)


class Served(NamedTuple):
    """Where a saved capture's body came from and the register rows it is read under, as the register stands (SCR-049)."""

    url: str  # the URL that served the body: where a redirected request ended (`served_from`), else the URL asked
    rule: AccessRule  # the row of the URL asked
    served_rule: AccessRule  # the row of the host that served the body: `rule` when the request ended where it was asked
    foreign: str | None  # why the body is not the adapter's publisher's (`redirect_refusal`), None when it is


def served_capture(rt: Runtime, a: SourceAdapter, cap: Capture) -> Served:
    """A saved capture against the register as it stands: the row of the URL asked and of the host that served the body, and
    whether that host speaks for the adapter's publisher (`redirect_refusal` with the adapter's hosts and file hosts). Raises
    AccessDenied when either row refuses, so a host refused since the fetch gives no candidate. `reparse` and the provenance
    check (`verify.reparse_capture`) read every capture through it, so both attribute a redirected body as the spec run did."""
    served = served_from(cap)
    rule = rt.register.check(cap.url)
    served_rule = rule if served == cap.url else rt.register.check(served)
    return Served(served, rule, served_rule, redirect_refusal(cap.url, served, rule, served_rule, _own_hosts(a)))


def newest_captures(store: CaptureStore, urls: Iterable[str]) -> dict[str, Capture]:
    """The newest usable capture of each URL from its host's index (the store appends, so a later line of the same second is
    newer): a body that came back below HTTP 400, never the evidence kept of a block (`x-rotorforge-blocked`). The file is
    taken where the index says, else from this store's host directory (a raw directory copied from another machine)."""
    wanted = set(urls)
    found: dict[str, Capture] = {}
    for host in sorted({_capture_host(u) for u in wanted}):
        for row in store.index(host):
            url = row.get("url")
            if url not in wanted or (row.get("status") or 200) >= 400 or "x-rotorforge-blocked" in (row.get("headers") or {}):
                continue
            prev = found.get(url)
            if prev is not None and str(row.get("fetched_at") or "") < prev.fetched_at:
                continue
            path = Path(row["path"])
            if not path.exists():
                path = store.raw_dir / host / path.name
            found[url] = Capture(**{**{k: v for k, v in row.items() if k in CAPTURE_FIELDS}, "path": str(path)})
    return found


def reparse(source: str, settings: ScrapeSettings | None = None, rt: Runtime | None = None, dry_run: bool = False) -> dict:
    """The adapter's parser again over the newest saved capture of every product, PDF, .dat and JSON record of the source
    (SCR-042), so a parser fix reaches the candidates without a refetch. The captures come from the capture store's index for
    the URLs the spec refresh reads the source's frontier records at (a product page at the adapter's `spec_url`: GitBook's
    <path>.md); each is named and parsed as `refresh_specs` does it (frontier meta, else the page; the entry's hold; a linked
    file once per variant of the page that links it; the register rows as they stand now, of the URL asked and of the host that
    served the body when a redirect ended elsewhere, SCR-049: a row refused since gives no candidate, and a body from a host that
    does not speak for the adapter's publisher is held) into a fresh
    `<source>_<timestamp>_reparse.json`. No request is made, paid or not, and the frontier is not changed: a page whose adapter
    names pictures of its tables is held, because only the gated transcriber reads them, at one paid request per picture. A
    record without a usable capture (never fetched, gone before it was read, only the evidence of a block) is counted under
    `no_capture`, never guessed. `dry_run` lists the URLs whose captures would be parsed and writes nothing."""
    a = _adapter(source)
    rt = rt or runtime(settings)
    fr = Frontier(rt.settings.frontier_dir, source)
    recs = [r for r in fr.records.values() if r.kind in SPEC_KINDS]
    read_at = {r.url: _spec_url(a, r) for r in recs}
    newest = newest_captures(rt.store, read_at.values())
    todo = [(r, newest[read_at[r.url]]) for r in recs if read_at[r.url] in newest]
    out: dict = {"source": source, "records": len(recs), "captures": len(todo), "no_capture": len(recs) - len(todo), "reparsed": 0, "candidates": 0,
                 "named_from_page": 0, "held": [], "errors": [], "dry_run": dry_run}
    if dry_run:
        out["would_parse"] = [cap.url for _, cap in todo[:20]]
        return out
    records: list[CandidateRecord] = []
    for rec, cap in todo:
        try:
            seen = served_capture(rt, a, cap)  # the rows as they stand, of the URL asked and of the host that served the body (SCR-049)
            content = Path(cap.path).read_bytes()
        except AccessDenied as e:
            out["errors"].append(_reason(rec.url, describe(e)))
            continue
        except OSError as e:
            out["errors"].append(f"{rec.url}: the saved capture is not readable: {describe(e)}")
            continue
        out["reparsed"] += 1
        if seen.foreign:  # as in refresh_specs: another publisher's host served it
            out["held"].append({"url": rec.url, "why": seen.foreign})
            continue
        served = seen.url
        naming = name_record(a, rec, cap.content_type, content, served if served != cap.url else None)
        if not _note_naming(naming, rec.url, out):
            continue
        try:
            pictures = table_picture_urls(a, rec, cap.content_type, content.decode("utf-8", "replace"), served)
        except Exception as e:
            error, held = _adapter_failed(rec.url, "listing the table pictures", e)
            out["errors"].append(error)
            out["held"].append({"url": rec.url, "why": held})
            continue
        if pictures:
            out["held"].append({"url": rec.url, "why": PICTURES_HELD.format(n=len(pictures))})
            continue
        records += _parse_capture(a, rec, naming, cap, content, seen.served_rule, pictures, out).kept  # [] when the hook named no picture, as in refresh_specs
    feed = getattr(a, "feed_records", None)  # records an adapter reads from its saved structured feed (APC's store feed)
    if feed is not None:
        got = feed(rt.fetcher.store)
        records += got
        out["feed_records"] = len(got)
    if records:
        path = _candidates_path(rt, source, "_reparse")
        _write_candidates(records, path)
        out["candidates"], out["candidates_file"] = len(records), str(path)
    return out


# ----------------------------------------------------------------------------- renaming the frontier under the current rules
def _tag_sensitive(a: SourceAdapter, rec: FrontierRecord, now: str | None) -> bool:
    """Whether the entry came from a `products.json` discovery (its meta carries the product's handle), which hands the rule the
    product's tags, and the adapter's rule would answer otherwise for it had the product carried a tag (any word of the shared keyword
    table, `CATEGORY_KEYWORDS`): the frontier does not keep the tags, so such an entry cannot be renamed from what the frontier holds. An
    entry discovered from a sitemap, an index page or a link was named without tags."""
    from .adapters.base import CATEGORY_KEYWORDS

    if "handle" not in rec.meta:
        return False
    pt, title = rec.meta.get("product_type"), rec.meta.get("title")
    return any(a.category_of(rec.url, pt, title, (word,)) != now for word, _cat in CATEGORY_KEYWORDS)


def rename(source: str, settings: ScrapeSettings | None = None, rt: Runtime | None = None, dry_run: bool = False) -> dict:
    """The source's frontier names its categories again under the adapter's current rules (SCR-059, SCR-060): the repair to run once
    after a naming rule changed, since a discovery keeps what an earlier one knew wherever the new one names nothing (`Frontier.add`),
    so a category the old rule gave (T-Motor's 'motor' and HQProp's 'prop' read off the host) outlives the rule. No request is made.

    A product entry the adapter's own rules named (no `named_from`: no page's markup named it; no hold; no list page) takes the category
    `category_of` gives from what the entry holds (its URL, product type and title): another category replaces the old one, none drops
    it, so the next refresh or reparse names the page from the page. An entry whose answer would change with a product tag the frontier
    does not keep is left as it is (`_tag_sensitive`). A file or data page linked from an entry this run renamed, and not named by a
    page's markup, takes its page's new category, as the page passes its name on (`_file_from_page`). Each renamed entry loses its ETag
    and Last-Modified and is due at once (`_renamed`), so its next fetch is read whole under the new name. An adapter with its own index
    reader (`index_entries`) or a parser that reads the frontier meta is not renamed here: each discovery restates those names. Returns
    the counts and one line per change; `dry_run` saves nothing."""
    a = _adapter(source)
    rt = rt or runtime(settings)
    out: dict = {"source": source, "records": 0, "renamed": 0, "changes": [], "left": [], "skipped": None, "dry_run": dry_run}
    if getattr(a, "index_entries", None) is not None or getattr(a, "reads_frontier_meta", False):
        out["skipped"] = f"{source}'s entries are named by its index reader on each discovery; a discovery restates them"
        return out
    fr = Frontier(rt.settings.frontier_dir, source)
    out["records"] = len(fr.records)
    moved: dict[str, str | None] = {}  # product entries renamed: url -> the new category

    def change(rec: FrontierRecord, new: str | None, why: str) -> None:
        read_as = _read_as(rec)
        old = rec.meta.get("category")
        if new is None:
            rec.meta.pop("category", None)
        else:
            rec.meta["category"] = new
        out["changes"].append({"url": rec.url, "kind": rec.kind, "from": old, "to": new, "why": why})
        _renamed(rec, read_as, out)

    for rec in fr.records.values():
        if rec.kind != "product":
            continue
        meta = rec.meta
        if meta.get("named_from") or meta.get("held") or meta.get("list"):
            continue
        product_type, title = meta.get("product_type"), meta.get("title")
        now = a.category_of(rec.url, product_type, title)
        if now == meta.get("category"):
            continue
        if _tag_sensitive(a, rec, now):
            out["left"].append({"url": rec.url, "why": "the rule reads the product's tags, which the frontier does not keep; a discovery renames it"})
            continue
        moved[rec.url] = now
        change(rec, now, "the adapter's rule gives " + (f"'{now}'" if now else "no category") + " from the entry's URL, product type and title")
    for rec in fr.records.values():
        if rec.kind == "product" or rec.parent_url not in moved or rec.meta.get("named_from") or rec.meta.get("held"):
            continue
        new = moved[rec.parent_url]
        if rec.meta.get("category") != new:
            change(rec, new, f"its page {rec.parent_url} was renamed: a page passes its name to the files it links")
    if not dry_run and out["changes"]:
        fr.save()
    return out


# ----------------------------------------------------------------------------- listings and exchange rates
def hot_component_ids(settings: ScrapeSettings) -> set[str]:
    """Parts in saved builds (the database's builds table) are refreshed daily (docs/ACQUISITION.md). Without a database: none."""
    if not settings.database_url:
        return set()
    try:
        import asyncio

        from rotorforge_db.engine import make_engine, session_factory
        from rotorforge_db.repo.builds import BuildRepo

        async def _ids() -> set[str]:
            engine = make_engine(settings.database_url)
            factory = session_factory(engine)
            async with factory() as session:
                rows = await BuildRepo(session).list(limit=500)
            await engine.dispose()
            found: set[str] = set()
            for row in rows:
                found.update(COMPONENT_ID.findall(json.dumps(row.result, default=str)))
            return found

        return asyncio.run(_ids())
    except Exception:
        return set()


def _catalogue(settings: ScrapeSettings) -> Catalogue | None:
    try:
        return Catalogue.load_dir(settings.catalogue_dir)
    except Exception:
        return None


def refresh_listings(store: str | None = None, dry_run: bool = False, settings: ScrapeSettings | None = None, rt: Runtime | None = None, force: bool = False) -> dict:
    """Store adapters with seeds → products.json pages → candidates → match → listings files. Daily for stores holding a hot part,
    weekly otherwise; `force` ignores the schedule. Gated stores are reported, never fetched. A store whose catalogue could not be
    read to the end (no response, a block, a refusal, a page the request found on a host that does not speak for the store,
    SCR-049) keeps the listings of the pages read, judges none stale and is not marked fetched; after a network error its seed
    waits out the frontier's backoff and the next store is read (SCR-039)."""
    rt = rt or runtime(settings)
    s = rt.settings
    wanted = [a for a in adapters(kind="store") if store is None or a.name == store]
    out: dict = {"stores": [], "skipped": [], "written": 0, "unmatched": 0, "unpriced": 0, "dry_run": dry_run}
    if store is not None and not wanted:
        out["error"] = f"unknown store {store!r}; known: {', '.join(a.name for a in adapters(kind='store'))}"
        return out
    hot = hot_component_ids(s) if not dry_run else set()
    cat = _catalogue(s) if not dry_run else None
    components = list(cat.components.values()) if cat else []
    by_id = {c.id: c for c in components}
    fx = FxTable.load_latest(s.fx_dir)
    writer = ListingsWriter(s.listings_dir) if not dry_run else None
    for a in wanted:
        if a.status != "built" or not a.seeds:
            out["skipped"].append({"store": a.name, "why": f"{a.status}: {a.note}"})
            continue
        if not isinstance(a, ShopifyStore):
            out["skipped"].append({"store": a.name, "why": "no structured listing path for this platform yet"})
            continue
        fr = Frontier(s.frontier_dir, a.name)
        size = getattr(a, "page_size", None) or SHOPIFY_PAGE_SIZE
        seed = fr.add(a.products_json_url(1, size), "listing")
        if not force and not seed.is_due(rt.now):
            out["skipped"].append({"store": a.name, "why": f"not due until {seed.next_due}"})
            continue
        if dry_run:
            out["stores"].append({"store": a.name, "would_fetch": a.products_json_url(1, size), "due": True})
            continue
        if not components:
            out["skipped"].append({"store": a.name, "why": f"no sourced catalogue at {s.catalogue_dir}; nothing to match against"})
            continue
        report: dict = {"store": a.name, "pages": 0, "candidates": 0, "attached": 0, "unmatched": 0, "unpriced": 0, "errors": []}
        listings = []
        matched_ids: set[str] = set()
        complete = True
        pages = own_pages(components, cat.sources if cat else {}, a.is_product_url)
        reread: set[tuple[str, str]] = set()  # the product pages read in this run: a listing one of them no longer gives is withdrawn
        try:
            for page in range(1, 41):
                res = rt.fetcher.fetch(a.products_json_url(page, size))
                foreign = res.refusal(_own_hosts(a))
                if foreign:  # another publisher's catalogue: none of its prices is this store's (SCR-049)
                    complete = False
                    report["errors"].append(foreign)
                    break
                if res.status in (404, 410):
                    fr.mark_gone(seed.url, res.status) if page == 1 else None
                    break
                if res.status >= 400 or not res.content:
                    break
                try:
                    products = a.products(res.content)
                except ValueError as e:  # no products.json page (SCR-057): the store's walk stops with the reason
                    report["errors"].append(f"{a.products_json_url(page, size)}: not a products.json page ({type(e).__name__}: {e})")
                    break
                if not products:
                    break
                report["pages"] += 1
                cands = list(a.listings_from_products(products, rt.today))
                shared = Counter(page_key(c.url) for c in cands)
                reread.update((a.name, key) for key in shared)
                for cand in cands:
                    report["candidates"] += 1
                    m = match(cand, components, pages=pages, alone=shared[page_key(cand.url)] == 1)
                    if not m.attached:
                        writer.record_unmatched(cand, m)
                        report["unmatched"] += 1
                        continue
                    listing, notes = to_listing(cand, m, fx, a.shipping, rt.today, pack=_pack_of(by_id.get(m.component_id or "")))
                    if listing is None:
                        writer.record_unpriced(cand, m, notes)
                        report["unpriced"] += 1
                        continue
                    listings.append(listing)
                    matched_ids.add(listing.component_id)
                    report["attached"] += 1
                if len(products) < size:
                    break
        except Blocked as e:
            complete = False
            fr.mark_blocked(seed.url, str(e))
            report["errors"].append(str(e))
        except (NetworkError, RequestFailed) as e:
            complete = False
            fr.mark_failed(seed.url, describe(e), rt.now)  # the frontier's backoff; the next store is read meanwhile
            report["errors"].append(describe(e))
        except (AccessDenied, RobotsDisallowed, RedirectError, PacingError) as e:
            complete = False
            report["errors"].append(f"{type(e).__name__}: {e}")
        if report["pages"]:
            if complete:
                fr.mark_fetched(seed.url, None, now=rt.now, hot=bool(matched_ids & hot))
            # a catalogue read in part judges no listing stale: the pages not read may still show it
            report["write"] = writer.write(listings, rt.today, hot, stores_refreshed={a.name} if complete else set(), reread=reread)
        fr.save()
        out["written"] += report["attached"]
        out["unmatched"] += report["unmatched"]
        out["unpriced"] += report["unpriced"]
        out["stores"].append(report)
    out["fx"] = {"date": fx.date.isoformat(), "stale": fx.is_stale(rt.today)} if fx else None
    out["hot_parts"] = len(hot)
    out["paused_hosts"] = _paused_hosts(rt)
    return out


def _pack_of(comp: Any) -> int | None:
    """A matched propeller's pack size, the count its listings are priced in (SCR-065); None for any other part."""
    cat = getattr(getattr(comp, "category", None), "value", getattr(comp, "category", None))
    return getattr(comp, "units_per_pack", None) if cat == "propeller" else None


def listings_from_captures(store: str | None = None, settings: ScrapeSettings | None = None, rt: Runtime | None = None, dry_run: bool = False) -> dict:
    """Listings from the store pages already saved (SCR-065, SCR-066): for every built store that names `capture_hosts`, the
    newest saved capture of each of its listing pages (a `products.json` page, a WooCommerce Store API page, a product page with
    a JSON-LD offer) is read, matched and priced as `refresh_listings` does it, and written through the same writer. No request is
    made. Each listing is dated by the capture it was read from; a capture whose register row refuses since, or whose body came
    from a host that does not speak for the store, gives none. No store is judged stale: a page not saved may still sell a part.
    A part is matched on its own page (`own_pages`, SCR-067), and a latest row on a page read here that the run did not write
    again is withdrawn (`reread`)."""
    rt = rt or runtime(settings)
    s = rt.settings
    wanted = [a for a in adapters(kind="store") if getattr(a, "capture_hosts", ()) and a.status == "built" and (store is None or a.name == store)]
    out: dict = {"stores": [], "written": 0, "unmatched": 0, "unpriced": 0, "dry_run": dry_run}
    if store is not None and not wanted:
        known = [a.name for a in adapters(kind="store") if getattr(a, "capture_hosts", ())]
        out["error"] = f"no saved-page route for store {store!r}; known: {', '.join(known)}"
        return out
    cat = _catalogue(s)
    components = list(cat.components.values()) if cat else []
    by_id = {c.id: c for c in components}
    fx = FxTable.load_latest(s.fx_dir)
    writer = ListingsWriter(s.listings_dir) if not dry_run else None
    for a in wanted:
        newest: dict[str, Capture] = {}
        for host in a.capture_hosts:  # type: ignore[attr-defined]
            for row in rt.store.index(host):
                url = str(row.get("url") or "")
                if not a.reads_capture(url) or (row.get("status") or 200) >= 400 or "x-rotorforge-blocked" in (row.get("headers") or {}):  # type: ignore[attr-defined]
                    continue
                prev = newest.get(url)
                if prev is not None and str(row.get("fetched_at") or "") < prev.fetched_at:
                    continue
                path = Path(row["path"])
                if not path.exists():
                    path = rt.store.raw_dir / host / path.name
                newest[url] = Capture(**{**{k: v for k, v in row.items() if k in CAPTURE_FIELDS}, "path": str(path)})
        report: dict = {"store": a.name, "captures": len(newest), "candidates": 0, "attached": 0, "unmatched": 0, "unpriced": 0, "refused": 0}
        if dry_run or not components:
            if not components and not dry_run:
                report["error"] = f"no sourced catalogue at {s.catalogue_dir}; nothing to match against"
            out["stores"].append(report)
            continue
        kept: dict[tuple[str, str, str], Listing] = {}
        pages = own_pages(components, cat.sources if cat else {}, a.is_product_url)
        reread: set[tuple[str, str]] = set()  # the pages read in this run: a listing one of them no longer gives is withdrawn
        for url, cap in sorted(newest.items()):
            try:
                served = served_capture(rt, a, cap)
            except AccessDenied:
                report["refused"] += 1
                continue
            if served.foreign or not Path(cap.path).exists():
                report["refused"] += 1
                continue
            day = date.fromisoformat(cap.fetched_at[:10])
            cands = list(a.listings_from_capture(Path(cap.path).read_bytes(), url, day))  # type: ignore[attr-defined]
            shared = Counter(page_key(c.url) for c in cands)
            reread.update((a.name, key) for key in (*shared, page_key(url)))
            for cand in cands:
                report["candidates"] += 1
                m = match(cand, components, pages=pages, alone=shared[page_key(cand.url)] == 1)
                if not m.attached:
                    writer.record_unmatched(cand, m)  # type: ignore[union-attr]
                    report["unmatched"] += 1
                    continue
                listing, notes = to_listing(cand, m, fx, a.shipping, day, pack=_pack_of(by_id.get(m.component_id or "")))
                if listing is None:
                    writer.record_unpriced(cand, m, notes)  # type: ignore[union-attr]
                    report["unpriced"] += 1
                    continue
                key = (listing.component_id, listing.store, listing.url)
                if key not in kept or kept[key].retrieved_at <= listing.retrieved_at:
                    kept[key] = listing
                report["attached"] += 1
        report["write"] = writer.write(list(kept.values()), rt.today, set(), stores_refreshed=set(), reread=reread)  # type: ignore[union-attr]
        report["withdrawn"] = report["write"]["withdrawn"]
        out["written"] += len(kept)
        out["unmatched"] += report["unmatched"]
        out["unpriced"] += report["unpriced"]
        out["stores"].append(report)
    out["fx"] = {"date": fx.date.isoformat(), "stale": fx.is_stale(rt.today)} if fx else None
    return out


def refresh_fx(dry_run: bool = False, settings: ScrapeSettings | None = None, rt: Runtime | None = None) -> dict:
    """The ECB daily file → `catalog_data/fx/ecb_<date>.json`. One small request per day; the register row for ecb.europa.eu applies,
    and a file the request found on a host of another row is not the ECB's and is not kept as rates (SCR-049)."""
    rt = rt or runtime(settings)
    latest = FxTable.load_latest(rt.settings.fx_dir)
    out: dict = {"source": rt.settings.fx_source, "latest": latest.date.isoformat() if latest else None, "dry_run": dry_run}
    if rt.settings.fx_source != "ecb":
        out["error"] = f"FX_SOURCE {rt.settings.fx_source!r} is not supported; only 'ecb' is wired (docs/ACQUISITION.md)"
        return out
    if dry_run:
        out["would_fetch"] = ECB_URL
        return out
    try:
        res = rt.fetcher.fetch(ECB_URL)
    except (AccessDenied, RobotsDisallowed, RedirectError, PacingError, Blocked, NetworkError, RequestFailed) as e:
        out["error"] = f"{type(e).__name__}: {e}"
        return out
    foreign = res.refusal()
    if foreign:
        out["error"] = foreign
        return out
    if res.status >= 400:
        out["error"] = f"HTTP {res.status}"
        return out
    table = parse_ecb(res.content)
    out["path"] = str(table.save(rt.settings.fx_dir))
    out["date"], out["currencies"], out["usd_per_eur"] = table.date.isoformat(), len(table.rates), table.rates.get("USD")
    return out
