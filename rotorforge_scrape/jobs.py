"""The acquisition jobs (SCR-029..031): `discover` fills a source's frontier, `refresh_specs` fetches what is due and hands captures
to the engine's parsers, `refresh_listings` reads a store's structured catalogue and writes matched listings, `refresh_fx`
fetches the day's exchange rates. Each returns a dict the CLI prints and the timers log; `dry_run=True` plans without the
network. Everything goes through `HttpFetcher` (register, robots, pacing, capture); nothing here opens a socket itself."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from rotorforge_engine.catalog.ingest.base import CandidateRecord, write_candidates
from rotorforge_engine.catalog.ingest.fetch import is_held
from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.schema.provenance import AccessRoute

from .access import AccessDenied, Register
from .adapters import REGISTRY, adapters, host_class_of
from .adapters.base import SourceAdapter
from .adapters.stores.shopify import ShopifyStore
from .browser import Blocked, BrowserSession, EmptyShell, make_browser
from .capture import CaptureStore
from .discovery import discover_sitemaps, file_urls, kind_for_url, linked_files, links
from .frontier import Frontier
from .http import FetchResult, HttpFetcher, RobotsDisallowed, apply_rule
from .listings.fx import ECB_URL, FxTable, parse_ecb
from .listings.match import match
from .listings.writer import ListingsWriter, to_listing
from .pacing import Pacer, PacingError
from .platforms import shopify_products, shopify_products_url
from .robots import RobotsCache, host_of
from .settings import ScrapeSettings

COMPONENT_ID = re.compile(r"RF-[A-Z]+-[A-Za-z0-9-]{4,}")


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


def _fetch_or_none(rt: Runtime, url: str) -> bytes | None:
    try:
        r = rt.fetcher.fetch(url)
    except (AccessDenied, RobotsDisallowed, PacingError, Blocked):
        return None
    return r.content if r.status < 400 and r.content else None


def browser_fetch(rt: Runtime, url: str, wait_for: str | None = None) -> FetchResult:
    """One page through the browser session (SCR-005) with the same gates as HTTP: register → robots → pacing → `get` → verbatim
    DOM and screenshot in the capture store. A challenge page raises `Blocked` after the host is stopped. The session is created on
    first use (`make_browser`, or the one a test put on `rt.browser`)."""
    host = host_of(url)
    rule = rt.register.check(url)
    if not rt.fetcher.robots.allowed(url) and not rt.register.robots_override(host):
        raise RobotsDisallowed(f"{url}: robots.txt disallows it for our user agent")
    rt.fetcher.pacer.acquire(host)
    if rt.browser is None:
        rt.browser = make_browser(rt.settings)
    try:
        page = rt.browser.get(url, wait_for=wait_for)
    except Blocked:
        rt.fetcher.pacer.block(host, "challenge page in the browser")
        raise
    rt.fetcher.pacer.record(host, 200)
    content = page.html.encode("utf-8")
    cap = rt.store.save(url, content, "text/html; charset=utf-8", 200, {"x-rotorforge-route": "browser", "x-final-url": page.final_url}, screenshot=page.screenshot_png)
    rt.fetcher.log.append({"url": url, "status": 200, "action": "browser", "elapsed_s": round(page.elapsed_s, 3)})
    return FetchResult(url, 200, content, "text/html; charset=utf-8", {}, cap, False, page.elapsed_s, rule)


def discover(source: str, settings: ScrapeSettings | None = None, rt: Runtime | None = None, dry_run: bool = False, max_json_pages: int = 40) -> dict:
    """Seeds → frontier. Shopify sources page through products.json; sitemap seeds walk indexes; other seeds are index pages whose
    product and file links are filed. Returns counts; `dry_run` lists the seeds without fetching."""
    a = _adapter(source)
    rt = rt or runtime(settings)
    out: dict = {"source": source, "kind": a.kind, "status": a.status, "seeds": list(a.seeds), "added": 0, "skipped": None, "errors": []}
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
                    url = shopify_products_url(base, page)
                    body = _fetch_or_none(rt, url)
                    if not body:
                        break
                    products = shopify_products(body, base)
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
                    if len(products) < 250:
                        break
            elif seed.endswith((".xml", ".xml.gz")) or "sitemap" in seed:
                host = seed.split("/")[2]
                urls = discover_sitemaps(seed, lambda u: _fetch_or_none(rt, u), seeds=[seed] + rt.fetcher.robots.sitemaps(host))
                file_urls(fr, urls, a.is_product_url, meta_for=lambda u: {"category": a.category_of(u), "mpn": a.mpn_of(None, None, u.rstrip("/").rsplit("/", 1)[-1])})
            else:
                body = _fetch_or_none(rt, seed)
                if body is None:
                    out["errors"].append(f"{seed}: not fetched")
                    continue
                html = body.decode("utf-8", "replace")
                index_entries = getattr(a, "index_entries", None)  # adapters that read their own index (board lists, JSON directory listings; SCR-016)
                if index_entries is not None:
                    for u, meta in index_entries(html, seed):
                        fr.add(u, kind_for_url(u), parent_url=None if u == seed else seed, meta=meta)
                    continue
                found = [u for u in links(html, seed) if a.is_product_url(u)] + [u for u in linked_files(html, seed, (".pdf", ".dat")) if a.is_product_url(u) or kind_for_url(u) == "pdf"]
                for u in found:
                    k = kind_for_url(u)
                    if k == "image":
                        continue
                    fr.add(u, k, parent_url=seed, meta={"category": a.category_of(u), "mpn": a.mpn_of(None, None, u.rstrip("/").rsplit("/", 1)[-1])})
        except (AccessDenied, RobotsDisallowed, PacingError, Blocked) as e:
            out["errors"].append(f"{seed}: {type(e).__name__}: {e}")
    fr.save()
    out["added"] = len(fr.records) - before
    out["frontier"] = fr.counts()
    out["log"] = rt.fetcher.log[-5:]
    return out


def refresh_specs(source: str, settings: ScrapeSettings | None = None, rt: Runtime | None = None, limit: int | None = None, dry_run: bool = False) -> dict:
    """Due product / PDF / .dat records → conditional GET → capture → the adapter's parser → candidate file. Linked datasheets and
    .dat files found on product pages join the frontier (SCR-018). Held records (no category or MPN) are listed, not guessed."""
    a = _adapter(source)
    rt = rt or runtime(settings)
    fr = Frontier(rt.settings.frontier_dir, source)
    due = fr.due(rt.now, limit=limit)
    due = [r for r in due if r.kind in ("product", "pdf", "dat", "json")]
    out: dict = {"source": source, "due": len(due), "fetched": 0, "unchanged": 0, "gone": 0, "blocked": 0, "failed": 0, "candidates": 0, "held": [], "linked": 0, "errors": []}
    if dry_run:
        out["would_fetch"] = [r.url for r in due[:20]]
        return out
    records: list[CandidateRecord] = []
    for rec in due:
        try:
            if a.route == AccessRoute.BROWSER and rec.kind == "product":
                res = browser_fetch(rt, rec.url, wait_for=a.wait_for)  # pages that need JavaScript: the UC session behind the same register, robots and pacing; files stay on HTTP
            else:
                res = rt.fetcher.fetch(rec.url, etag=rec.etag, last_modified=rec.last_modified)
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
        except (AccessDenied, RobotsDisallowed) as e:
            fr.mark_failed(rec.url, f"{type(e).__name__}: {e}", rt.now)
            out["failed"] += 1
            out["errors"].append(str(e))
            continue
        except PacingError as e:
            out["errors"].append(str(e))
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
        category, mpn = rec.meta.get("category"), rec.meta.get("mpn")
        if rec.kind == "product" and res.content_type and "html" in res.content_type:
            html = res.text
            for u in linked_files(html, rec.url, (".pdf", ".dat")):
                if rt.register.rule_for_host(u.split("/")[2]) is not None:
                    fr.add(u, kind_for_url(u), parent_url=rec.url, meta={"category": category, "mpn": mpn, "title": rec.meta.get("title")})
                    out["linked"] += 1
        if not category or not (mpn or rec.meta.get("list")):  # a list page (an index the adapter's parse_many splits into parts) has no MPN of its own
            out["held"].append({"url": rec.url, "why": "category or MPN unknown; capture saved, a human names the part"})
            continue
        images = _table_images(rt, a, rec, res, out)  # pictures of the page's tables (CAT-012), fetched behind the same register and pacing
        try:
            parse_many = getattr(a, "parse_many", None)  # adapters whose pages hold several parts define it (SCR-016); otherwise one candidate per page
            cap = CaptureStore.as_raw_capture(res.capture)
            if parse_many is not None:
                cands = parse_many(cap, res.content, category, mpn, rec.meta.get("title"))
            elif images is not None:
                cands = [a.parse_specs(cap, res.content, category, mpn, rec.meta.get("title"), images=images)]
            else:
                cands = [a.parse_specs(cap, res.content, category, mpn, rec.meta.get("title"))]
            for cand in cands:
                why = is_held(cand)
                if why:
                    out["held"].append({"url": rec.url, "why": why})
                    continue
                apply_rule(cand, res.rule)
                records.append(cand)
        except Exception as e:
            out["errors"].append(f"{rec.url}: parse failed: {type(e).__name__}: {e}")
    fr.save()
    if records:
        Path(rt.settings.candidates_dir).mkdir(parents=True, exist_ok=True)
        path = Path(rt.settings.candidates_dir) / f"{source}_{rt.now.strftime('%Y%m%dT%H%M%S')}.json"
        write_candidates(records, path)
        out["candidates"], out["candidates_file"] = len(records), str(path)
    out["frontier"] = fr.counts()
    return out


def _table_images(rt: Runtime, a: SourceAdapter, rec, res: FetchResult, out: dict) -> list[str] | None:
    """For an adapter that names the pictures of a product page's tables (`table_images`), fetch each through the fetcher (its host
    needs a register row: the adapter's `file_hosts`) and return the saved paths; None for adapters without the hook."""
    hook = getattr(a, "table_images", None)
    if hook is None or rec.kind != "product" or not res.content_type or "html" not in res.content_type:
        return None
    paths: list[str] = []
    for u in hook(res.text, rec.url):
        try:
            r = rt.fetcher.fetch(u)
        except (AccessDenied, RobotsDisallowed, PacingError, Blocked, EmptyShell) as e:
            out["errors"].append(f"{u}: {type(e).__name__}: {e}")
            continue
        if r.capture is not None and r.status < 400:
            paths.append(r.capture.path)
        else:
            out["errors"].append(f"{u}: HTTP {r.status}")
    return paths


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
    weekly otherwise; `force` ignores the schedule. Gated stores are reported, never fetched."""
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
        seed = fr.add(a.products_json_url(1), "listing")
        if not force and not seed.is_due(rt.now):
            out["skipped"].append({"store": a.name, "why": f"not due until {seed.next_due}"})
            continue
        if dry_run:
            out["stores"].append({"store": a.name, "would_fetch": a.products_json_url(1), "due": True})
            continue
        if not components:
            out["skipped"].append({"store": a.name, "why": f"no sourced catalogue at {s.catalogue_dir}; nothing to match against"})
            continue
        report: dict = {"store": a.name, "pages": 0, "candidates": 0, "attached": 0, "unmatched": 0, "unpriced": 0, "errors": []}
        listings = []
        matched_ids: set[str] = set()
        try:
            for page in range(1, 41):
                res = rt.fetcher.fetch(a.products_json_url(page))
                if res.status in (404, 410):
                    fr.mark_gone(seed.url, res.status) if page == 1 else None
                    break
                if res.status >= 400 or not res.content:
                    break
                products = a.products(res.content)
                if not products:
                    break
                report["pages"] += 1
                for cand in a.listings_from_products(products, rt.today):
                    report["candidates"] += 1
                    m = match(cand, components)
                    if not m.attached:
                        writer.record_unmatched(cand, m)
                        report["unmatched"] += 1
                        continue
                    listing, notes = to_listing(cand, m, fx, a.shipping, rt.today)
                    if listing is None:
                        writer.record_unpriced(cand, m, notes)
                        report["unpriced"] += 1
                        continue
                    listings.append(listing)
                    matched_ids.add(listing.component_id)
                    report["attached"] += 1
                if len(products) < 250:
                    break
        except Blocked as e:
            fr.mark_blocked(seed.url, str(e))
            report["errors"].append(str(e))
        except (AccessDenied, RobotsDisallowed, PacingError) as e:
            report["errors"].append(f"{type(e).__name__}: {e}")
        if report["pages"]:
            fr.mark_fetched(seed.url, None, now=rt.now, hot=bool(matched_ids & hot))
            report["write"] = writer.write(listings, rt.today, hot, stores_refreshed={a.name})
        fr.save()
        out["written"] += report["attached"]
        out["unmatched"] += report["unmatched"]
        out["unpriced"] += report["unpriced"]
        out["stores"].append(report)
    out["fx"] = {"date": fx.date.isoformat(), "stale": fx.is_stale(rt.today)} if fx else None
    out["hot_parts"] = len(hot)
    return out


def refresh_fx(dry_run: bool = False, settings: ScrapeSettings | None = None, rt: Runtime | None = None) -> dict:
    """The ECB daily file → `catalog_data/fx/ecb_<date>.json`. One small request per day; the register row for ecb.europa.eu applies."""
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
    except (AccessDenied, RobotsDisallowed, PacingError, Blocked) as e:
        out["error"] = f"{type(e).__name__}: {e}"
        return out
    if res.status >= 400:
        out["error"] = f"HTTP {res.status}"
        return out
    table = parse_ecb(res.content)
    out["path"] = str(table.save(rt.settings.fx_dir))
    out["date"], out["currencies"], out["usd_per_eur"] = table.date.isoformat(), len(table.rates), table.rates.get("USD")
    return out
