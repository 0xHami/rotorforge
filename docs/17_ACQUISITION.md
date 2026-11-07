# 17 — Acquisition: discovery, crawling, browser sessions and store listings (`rotorforge_scrape/`) — built 2026-10-10

Everything that touches the network to get data lives here. Two jobs share one
machinery:

1. **Spec acquisition** — find every product page, datasheet, thrust-table image, `.dat`
   file and database row at the publishers in `SOURCES.md`, fetch it politely, save it
   verbatim, and hand it to the parsers in `06_CATALOGUE_INGESTION.md`.
2. **Listing acquisition** — find every store page that sells a catalogued part, extract
   price, stock, shipping, rating and review count, attach it to the right component id,
   convert the currency, keep the history, and refresh it on a schedule.

The framework, the reference adapters, the listings pipeline, the jobs, the status report
and the CLI were built in the 14–18 round (2026-10-10) and run live, politely, against the
hosts the register permits (KDE Direct, T-Motor, APC, the ECB). Everything here runs on
KRC machines and is tested on saved pages, never on the network (§17.12); `--live` tests
exist for the KRC machine. What the first live runs taught is in §17.13.

## 17.1 Decisions (DECISIONS §8, 2026-10-09; amended 2026-10-10)

| Decision | Meaning |
|---|---|
| Order of access | official API → structured endpoint (sitemap, Shopify `products.json`, WooCommerce Store API, JSON-LD) → plain HTTP (`requests`) → browser. Each step is tried only when the one before it does not exist for that source. A block on one route is **not** a reason to try the next: it is a stop (below). |
| The browser is UC | `undetected-chromedriver` driving a real Chrome/Chromium with a persistent profile. Playwright is **not** used for acquisition; it is the UI test tool (13). The eCalc extractor was ported from Playwright to the browser interface (SCR-017) and the Playwright script deleted. |
| Paid sources are fine, flagged | KRC pays for reliability. Any source that needs a membership, an account with conditions, a paid API or paid data is marked in the **access and cost register** in `SOURCES.md` and in its `Source.cost`; the status report lists them with their cost (SCR-032). Money is never a reason to prefer a worse source; an unflagged cost is a defect. |
| robots.txt honoured by default | Fetch and cache it per host; obey `Disallow`, `Allow` and `Crawl-delay` for our user agent **with RFC 9309 longest-match semantics** (our own matcher; see §17.13 for why not `urllib.robotparser`). An exception is the owner's decision, recorded in `SOURCES.md` and on the register row (`robots_override`). |
| Terms are read, not guessed | Every source carries `terms`: `permits` / `silent` / `api_only` / `prohibits_automation` / `unknown`. `prohibits_automation` means use the API or paid route, or the owner records an override. `unknown` blocks bulk fetching until resolved (SCR-002); `silent` is read at the robots pacing and is never a reason to ask a site for permission (owner's ruling 2026-11-06). Four US FPV stores turned out to prohibit crawling and are the owner's decision (docs/18 GAT-014). |
| Polite by construction | One request at a time per host, jittered delays, conditional GETs, a daily page budget per host, a night window on the KRC machine, exponential backoff on 429/503. |
| A block is stopped, never fought | 403, CAPTCHA or JavaScript challenge → stop that host, save a screenshot (browser) or the reason (HTTP), mark `blocked`, report. No CAPTCHA-solving services. No proxy pools by default; if a source ever needs one it is a flagged cost and an owner decision. |
| Everything verbatim | Every fetched body (HTML, JSON, PDF, image, `.dat`, XML) is saved under `catalog_data/raw/<host>/` with its sha256, URL, time, headers and, for browser fetches, a screenshot. Parsers run on captures, so a parser fix never needs a refetch. |
| Matching never guesses | A listing is attached to a component only by identifier (GTIN or a known store SKU) or by normalised brand + MPN with variant agreement. Ambiguity leaves it unattached and logged. No fuzzy-title matches, no LLM matches, in v1. |
| Units are never assumed | A listing sells one unit unless its title or option text states a count ("set of 4", "2 pcs", "pair"); there are no per-category pack defaults (amended 2026-10-10: the designed "props are usually sold in sets" default would have been an invented number). |
| No network in tests | `tests_scrape/` runs on saved fixtures; a conftest guard fails any test that opens a socket unless it is marked `live` (SCR-033). |

## 17.2 Package layout (as built)

```
rotorforge_scrape/                 depends on rotorforge_engine (schema, parsers); the engine never imports it
  settings.py        ScrapeSettings.from_env(): RAW_DIR, FRONTIER_DIR, LISTINGS_DIR, FX_DIR, CANDIDATES_DIR, CATALOG_DIR, DATABASE_URL (hot parts),
                     UC_PROFILE_DIR, CHROME_BINARY, UC_HEADLESS, SCRAPE_CONTACT, SCRAPE_WINDOW (22-06), FX_SOURCE (ecb), SCRAPE_BUDGET_<class>;
                     delays and budgets per host class (17.4), backoff 60/240/960 s, 24 h pause, user agent Rotorforge/<version> (+contact)
  access.py          Register: the engine's register (catalog_data/access_register.json) as the fetch run sees it: check(url), cost_flag, paid_rows,
                     robots_override, require_row_for_paid (a paid source without a row fails the run)
  robots.py          Robots (RFC 9309 matcher: groups, Allow/Disallow with * and $, longest match, Allow wins ties, Crawl-delay, Sitemap:), RobotsCache (24 h TTL)
  pacing.py          Pacer: per-host lock, jittered delay never shorter than Crawl-delay, 429/503 backoff then 24 h pause, daily budget per host class,
                     block on 403/challenge; injectable clock, sleep and random source
  http.py            HttpFetcher: requests session, register → robots → pacing → conditional GET (ETag / If-Modified-Since) → block detection → capture;
                     fetch_and_ingest (one URL → one candidate through the engine's parsers); the network half of the engine's ingest/fetch.py (SCR-006)
  browser.py         UCSession (undetected-chromedriver, persistent profile, version_main from the binary), SeleniumBaseSession fallback, FakeBrowser,
                     detect_block (strong markers anywhere; title markers; CAPTCHA/"access denied" words only on near-empty pages; empty JS shells), make_browser
  capture.py         CaptureStore: catalog_data/raw/<host>/<sha256>.<ext> + index.jsonl per host (url, sha, time, status, content type, caching headers,
                     screenshot); same body stored once; as_raw_capture for the engine
  frontier.py        Frontier: JSON lines per source under catalog_data/frontier/; kinds sitemap|category|product|pdf|image|json|dat|database|listing|fx;
                     statuses discovered|fetched|blocked|gone; next_due from the cadence table; meta (title, product type, handle, sku, category, mpn)
  discovery.py       parse_sitemap (index, gzip), discover_sitemaps, file_urls, paginate (browser pagination with an adapter pager), links, linked_files
  platforms.py       detect (shopify|woocommerce|magento|docs|custom), shopify_products(.json) with variants, woocommerce_products, jsonld_blocks/products, opengraph
  adapters/          SourceAdapter (base.py) + REGISTRY (__init__.py): name, hosts, publisher, kind (pacing class), platform, route, seeds, product_url_patterns,
                     brand, mpn_pattern / mpn_of, category_of, pager, parse_specs (→ engine parsers), status built|placeholder|gated, note
    manufacturers/   kde.py (Shopify products.json + HTML tables + PDFs on cdn.shopify.com), tmotor.py (store HTML tables; uav-en images gated), apc.py (PER3 .dat index),
                     plus the batch adapters of this round (SOURCES.md manufacturer table says which are built and which are placeholders and why)
    databases/       ardupilot, px4, betaflight (firmware board lists through the engine's parsers), uiuc, mqtb (placeholder, reader SCR-038); ecalc gated placeholder
    stores/          shopify.py (ShopifyStore: products.json → ListingCandidates), kde_store (live), racedayquads / newbeedrone / rotorriot / pyrodrone (gated: terms),
                     getfpv (gated: terms unread, 403), readymaderc (placeholder: CAPTCHA), amazon / aliexpress (gated API routes, docs/18)
  listings/
    extract.py       ListingCandidate; from_jsonld → from_selectors → from_opengraph; availability_from
    variants.py      units_from_text (pcs, set of N, N-pack, xN, qty, N CW + N CCW, pairs, twin/quad pack, word numbers), variant_label, split_variant_fields (KV, rotation, D x P)
    match.py         match(candidate, components): identifier 1.00 · brand_mpn 0.95 · title_variant 0.90 · title 0.85; attach ≥ 0.85 with the runner-up < 0.85; contradictions exclude
    fx.py            parse_ecb, FxTable (EUR-based cross rates → USD, stale after 5 days), convert with provenance notes
    shipping.py      ShippingRule (flat | free_threshold | per_item | free | unknown) → (estimate, reason)
    writer.py        to_listing (candidate + match + rates + shipping → engine Listing), ListingsWriter (history, latest, stale after two cycles, gone, unmatched, unpriced)
  jobs.py            runtime(), discover(source), refresh_specs(source), refresh_listings(store=None, dry_run=False, force=False), refresh_fx(dry_run=False), hot_component_ids
  status.py          status() (per source frontier / captures / due / blocked; candidates; listings; fx; paid sources; paid calls; gated; refused hosts), render()
  cli.py             python -m rotorforge_scrape.cli discover | specs | fetch | listings | fx | match | status | robots | sources   (--dry-run plans without the network)
  gated/             docs/18: ecalc (SCR-017 reader on the browser interface), anthropic_api, amazon (Keepa), aliexpress
tests_scrape/        fixtures/<host>/ saved excerpts (README.md lists each with date and method); fakes.py (FakeSession, FakeClock, make_runtime); no network
```

What stays in the engine: the parsers (`catalog/ingest/html_tables.py`, `pdf_tables.py`,
`apc_dat.py`, `image_table.py`, `firmware_targets.py`, `normalise.py`, `base.py`), the
validator and `promote`. The engine's `ingest/fetch.py` keeps `ingest_capture` only; its
`url` CLI command consults the register and points to `rotorforge_scrape.cli fetch`.

## 17.3 The access and cost register

Every `Source` carries these fields (DAT-025); `catalog_data/access_register.json` is where
they are decided (one row per publisher host, with the date the terms were read and the
decisive clause in the note), `SOURCES.md` explains them, and `access.check_access()` /
`Register.check()` enforce them before any fetch.

| Field | Values | Rule |
|---|---|---|
| `access` | `api` · `structured` · `http` · `browser` · `manual_capture` | the route actually used; `manual_capture` = a person saved the page (URL recorded) for login-walled files, last resort |
| `cost` | `free` · `account_required` · `membership` · `paid_api` · `paid_data` · `paid_proxy` | anything but `free` is **flagged** in the register and in the status report; `cost_note` holds the publisher's own price basis, never an invented figure |
| `terms` | `permits` · `silent` · `api_only` · `prohibits_automation` · `unknown` | `permits` and `silent` → read at the robots pacing inside the daily budget, nobody is asked (owner's ruling 2026-11-06: a silent site is not a permission gate); `prohibits_automation` → API/paid route or owner override; `unknown` → no bulk fetch until read |
| `robots` | `allowed` · `disallowed` · `none` | from the live robots.txt for our UA, refreshed daily |
| `robots_override` | `{by, date, reason}` or empty | the owner's recorded exception; absent = obey |
| `licence` | `commercial_ok` · `private_use` · `unknown` | already in the schema (04); `private_use` sources are excluded from a public Rotorforge (CAT-022) |

A built adapter's hosts must all have rows and a gated store's host must be refused: the
registry consistency test (`test_adapters.py::test_registry_is_consistent_with_the_access_register`)
holds the two files together.

## 17.4 Politeness and pacing (defaults in `settings.py`; per-adapter overrides allowed, never tighter than robots)

| Setting | Manufacturer / docs sites | Stores | Databases |
|---|---|---|---|
| Concurrency per host | 1 | 1 | 1 |
| Delay between requests | uniform 3–8 s | uniform 8–20 s | uniform 5–10 s or the site's stated limit |
| Daily page budget per host | 500 | 300 | 200 |
| Window on the KRC machine | 22:00–06:00 local | same | same |
| Conditional GET | yes (ETag / If-Modified-Since); unchanged body → no re-parse | yes | yes |
| On 429 / 503 | backoff 1, 4, 16 min; then pause the host 24 h | same | same |
| On 403 / CAPTCHA / challenge | stop host, screenshot, `blocked`, report; no retry that day | same | same |
| User agent | `requests`: `Rotorforge/<version> (+contact email; catalogue research)`; UC: the browser's own | same | same |

`Crawl-delay` in robots.txt overrides the delay when it is longer. A host that is both a
manufacturer site and a store (kdedirect.com) is paced as a store. The budget stops a
runaway crawl; it is not a cap on the catalogue — it just spreads a big site over nights.
The timers (docs/14) decide when jobs run; `status` shows whether the window is open.

## 17.5 Browser sessions (UC) — as built and run

- One persistent Chrome profile per KRC machine (`UC_PROFILE_DIR`): cookies and logins
  (eCalc membership) survive restarts. Headed when a login or a challenge page needs a
  human once; headless for the night runs.
- `UCSession.get(url, wait_for)` waits for a selector or a settled document, scrolls to
  trigger lazy tables, returns the final DOM with a screenshot, and raises `Blocked` on a
  challenge page; `jobs`/`pacing` then stop the host.
- **Block detection** (`detect_block`) is deliberately two-tier: challenge-platform
  markers anywhere in the page; the words "CAPTCHA", "access denied", "verify you are
  human", "unusual traffic" only in the `<title>` or on a page with fewer than 200 visible
  words; and an empty JavaScript shell. The first run flagged a normal Shopify product page
  as a CAPTCHA because it loads a reCAPTCHA script for its contact form (§17.13).
- **Run on 2026-10-10 on the dev machine:** undetected-chromedriver 3.5.5 drove the snap
  Chromium 154 headless; the KDE6213XF-108 page came back in 6 s with the same twelve
  specification fields the HTTP path parses, plus a screenshot. Two facts to keep: on
  Python 3.12+ the package needs `setuptools` (it imports `distutils`; the `scrape` extra
  lists it), and the snap Chromium cannot read a profile under a hidden home directory, so
  `UC_PROFILE_DIR` must be under `~/snap/chromium/common/` on such a machine. The driver
  version is picked from `CHROME_BINARY --version`.
- Fallbacks behind the same interface: SeleniumBase's UC mode (`SeleniumBaseSession`),
  then `nodriver` (named in the error, not wired). An adapter never talks to the driver.
- What UC is **not** for: Amazon (terms prohibit; use the API route, 17.9), anything marked
  `prohibits_automation` without an override, a host that answered a challenge to the HTTP
  client (that is a block, not a reason to switch tools), and UI tests (Playwright, 13).

## 17.6 Discovery and the frontier

Discovery finds the URLs; the frontier remembers them and decides when each is due.

1. **Sitemaps** (`/sitemap.xml`, sitemap indexes, `.gz`; the `Sitemap:` lines of robots.txt
   are the first seeds): product URLs filtered by the adapter's `is_product_url`.
2. **Platform JSON**: Shopify `/products.json?limit=250&page=N` gives title, vendor, product
   type, variants with `sku`, `barcode`, `price`, `available` — enough for a listing and for
   the category and MPN of a spec page (the frontier record's `meta`). WooCommerce exposes
   `/wp-json/wc/store/v1/products`. `platforms.detect()` picks these up before any HTML.
3. **Index pages** (APC's performance-data page, T-Motor's category pages): product links
   and linked `.pdf` / `.dat` files filed with the index as `parent_url`.
4. **Category pagination** through the browser when neither exists; the adapter supplies
   the seeds and the pager rule (`paginate` stops at the last page and on a repeated URL).
5. **Category and MPN** from product type, title, URL slug or file name, through the
   adapter; a record without both is **held** (capture saved, listed in the status report),
   never guessed; the parser's required-field check (06 §6.3) is the final word.

Frontier record: `source, url, kind (sitemap | category | product | pdf | image | json | dat |
database | listing | fx), status (discovered | fetched | blocked | gone), last_fetched,
next_due, etag, last_modified, content_sha, failures, parent_url, note, meta`. JSON lines
per source under `catalog_data/frontier/<source>.jsonl` (the `crawl_frontier` table,
DAT-024, mirrors it when a database is present).

**Refresh cadence** (`frontier.CADENCE_DAYS`; the frontier computes `next_due` from them):

| What | Cadence | Why |
|---|---|---|
| Sitemaps | weekly | cheap; finds new products |
| Category / index pages | monthly | catches sites without sitemaps |
| Spec pages, PDFs, images, `.dat` | monthly, re-parsed only when the content hash changes (304 or same sha → `unchanged`) | specs rarely change; provenance date moves when they do |
| Bench databases | quarterly | slow-moving, polite |
| Listings for parts in any saved build | daily (`hot_component_ids` from the builds table when `DATABASE_URL` is set) | these prices are on screen |
| Listings for every other sourced part | weekly | keeps "unpriced" rare |
| FX rates | daily | one small request |
| Raw captures | kept forever, sha256-deduplicated | re-parse without refetch |

## 17.7 Spec acquisition flow (as built)

`jobs.discover(source)` fills the frontier from the adapter's seeds (sitemap, products.json
and index-page URLs are named with the category and MPN the adapter reads from the URL or the
listing, so nothing is held for want of a name it had) → `jobs.refresh_specs(source)` takes
due product / PDF / `.dat` records through `HttpFetcher.fetch` (register → robots → pacing →
conditional GET → capture), or, for an adapter whose `route` is `browser`, its product pages
through `jobs.browser_fetch` (the same register, robots and pacing, then the UC session's
rendered DOM and screenshot as the capture; files stay on HTTP) → `adapter.parse_specs(capture)` calls the engine
parsers (HTML tables, PDF, `.dat`; `parse_many` when a page lists several boards) →
`CandidateRecord` with the register row's terms, cost and robots copied onto its source →
`write_candidates` to `catalog_data/candidates/<source>_<timestamp>.json` → `promote` (06 §6.3).
Linked files on a product page (datasheet PDF, `.dat`) are filed as `pdf` / `dat` records with
the parent product and its category and MPN, so their fields land on the same component id
(SCR-018; CAT-018's merge keeps per-field best provenance and flags disagreement > 8 %).
A 404/410 marks the record `gone`; a block stops the source for the run; a parse failure is
reported and the capture kept for a parser fix.

## 17.8 Listing acquisition — what a store adapter delivers

A `ListingCandidate` per variant: `store, url, title, brand, sku, barcode, mpn, price,
currency, availability (in_stock | out_of_stock | preorder | backorder | discontinued |
unknown), variant, units, units_inferred, category, rating, review_count, retrieved_at,
method (jsonld | platform | selectors | og), raw`. Extraction order, platform-agnostic first:

1. **JSON-LD** `Product` / `Offer` / `AggregateOffer` / `AggregateRating` (`brand`, `mpn`,
   `gtin*`, `sku`, `price`, `priceCurrency`, `availability`, `ratingValue`, `reviewCount`).
2. **Platform JSON** (Shopify variants: `sku`, `barcode`, `price`, `available`, option values;
   `ShopifyStore.listings_from_products`).
3. **Adapter selectors** (CSS, through BeautifulSoup) for custom pages.
4. Open Graph `product:` tags as the fallback for title, price and availability.

Variants: one listing per variant (`?variant=<id>` on Shopify when a product has several).
`units` from patterns in title and option text — `(4 pcs)`, `set of 4`, `3 pairs` (= 6),
`2 CW + 2 CCW` (= 4), `x2`, `4-pack`, `qty 10`, `twin pack`, word numbers — with
`units_inferred = true` when a pattern matched and **1 otherwise, never a category default**.

## 17.9 Attaching a listing to a component (deterministic, `listings/match.py`)

| Rule | Evidence | Score |
|---|---|---|
| Identifier | listing `barcode` (GTIN/UPC/EAN) equals the component's `gtin`, or the store SKU is in its `sku_aliases` | 1.00 |
| Brand + MPN exact | normalised brand (alias table: KDE / KDE Direct, T-Motor / TMotor / T Motor, APC …) agrees — or the store shows no brand — and the normalised MPN equals the store's part number (`mpn` or `sku`) | 0.95 |
| MPN in title, variant resolved | the component's MPN appears in the title and the variant is absent, names the MPN, or carries a KV / pitch consistent with the part | 0.90 |
| MPN in title, variant not resolved | | 0.85 |
| Contradiction | another category; a brand that disagrees without an identifier; a variant KV that differs from the part's by more than 1 KV | **excluded** |
| Anything else | title similarity, image hash, price proximity, an LLM's opinion | **not a match** |

Attach when the best score ≥ 0.85 **and** the second-best component is below 0.85.
Otherwise the listing goes to `listings_unmatched.jsonl` with the candidates it considered
and why. `match_method` and `match_score` are recorded on the listing (DAT-023). Proven on
real identifiers: the saved KDE `products.json` attaches the KDE6213XF-108 motor by brand
+ MPN and leaves the KDECAN wiring kit unmatched (`test_listings.py`).

**Currency.** `price_usd` from `price_original` with the ECB daily reference rates (EUR-based
cross rates; `fx_rate`, `fx_date`, `fx_source` on the listing; USD listings rate 1; a table
older than 5 days is used and noted; a currency the table lacks leaves the listing in
`listings_unpriced.jsonl`). **Shipping.** `shipping_estimate_usd` from the store's rule
(flat, free above a threshold, per item) kept in the adapter with its policy URL, or `None`
with the reason. **Stock** from availability; `lead_days` only when stated. **Ratings**
feed the reliability index (ENG-090).

**Files and history** (`catalog_data/listings/`): `listings_history.jsonl` (every
observation), `listings_latest.jsonl` (one row per component × store × URL; what the
engine loads, CAT-019), `listings_unmatched.jsonl`, `listings_unpriced.jsonl`,
`listings_gone.jsonl`. A listing a refreshed store did not show for two cycles (14 days,
or 2 days for a hot part) is `stale` and leaves the best price; a 404/410 sets it out of
stock with quantity 0 and logs the event.

**Stores and routes.** The store table in `SOURCES.md` now records each store's platform,
terms and adapter status. KDE Direct's store is the live Shopify source; RaceDayQuads,
NewBeeDrone, Rotor Riot and Pyrodrone prohibit crawling in their terms, GetFPV's terms could
not be fetched (403) and ReadyMadeRC answered the first product request with a CAPTCHA —
all six are the owner's decision (docs/18 GAT-014). Amazon is Keepa (paid, flagged; Amazon retired
its own PA-API 5 in 2026); AliExpress the Affiliate API (docs/18). Manufacturer direct stores are
listing sources only; their spec pages feed the spec layer separately.

## 17.10 Paid sources — how a cost is flagged

- In the register (one row per non-free source: cost class, note, route) and `SOURCES.md`.
- In `Source.cost` / `cost_note` on every record from it, so the licence audit (CAT-022)
  and a future public build can filter.
- In `status` (SCR-032): the paid rows with their cost note, the gated modules' open/closed
  state, and the `paid_calls.jsonl` ledger (`catalog_data/reports/`) the gated modules append
  to; `Register.require_row_for_paid` fails a run on a paid source without a row.

## 17.11 Operating on the KRC machine (runbook, SCR-034; deployment in docs/14 and `deploy/`)

Chrome or Chromium installed (`CHROME_BINARY`; snap Chromium needs the profile under
`~/snap/chromium/common/`); `UC_PROFILE_DIR` created by a first headed run where the
operator logs in to membership sources; the window set; the timers call `discover`,
`specs`, `listings` and `fx`; `python -m rotorforge_scrape.cli status` before and after
each night (the `--json` form for the dashboard). On a block: read the reason or the
screenshot in `catalog_data/raw/<host>/`, decide API / paid / permission / wait, record the
decision on the register row and in `SOURCES.md`, never retry blindly; a blocked frontier
record stays blocked until a human clears it. Captures, frontier files, candidates and
listings live in `catalog_data/` (gitignored raw and frontier; committed candidates and
sourced records), synced to the shared copy or pushed through the api's ingest endpoints.

## 17.12 Tests (`tests_scrape/`, no network; `pytest tests_scrape --live` on the KRC machine for the three live tests)

`fixtures/<host>/` holds saved excerpts (its README lists each file with the date, the
method and the test it serves): KDE robots, sitemap index, three-product `products.json`,
the UC-captured product DOM (seven spec tables and the datasheet links); APC robots and
the PER3 index; T-Motor store product and category pages; ReadyMadeRC robots and sitemap;
the ECB rates file; and the batch adapters' excerpts. `fakes.py` supplies the canned HTTP
session, the fake clock and a runtime on temporary directories. Test files: `test_core.py`
(settings, register, robots, pacing, capture, HTTP, block detection, frontier, discovery,
platforms), `test_adapters.py` (registry ↔ register consistency, KDE, APC, Shopify store),
`test_tmotor.py`, `test_listings.py` (extraction, units, FX, shipping, matching incl. the
real catalogue, writer), `test_jobs_cli.py` (discover, specs with conditional GET and
linked PDFs, a block stopping a run, listings against the sourced catalogue, FX, status,
CLI), `test_ecalc_port.py`, `test_gated.py`, the batch adapters' files, `test_live.py`.

## 17.13 What the first live runs taught (2026-10-10)

1. **`urllib.robotparser` would have ignored every Disallow on a Shopify store.** Shopify's
   2026 robots.txt opens the `*` group with `Allow: /`; Python's parser applies rules in
   file order, so `/checkout` and `/cart/` read as allowed. The matcher is now RFC 9309
   (longest match, Allow wins ties) and the KDE fixture proves `/checkout` disallowed and
   `/products.json` allowed.
2. **A reCAPTCHA script tag is not a CAPTCHA page.** The first block detector flagged the
   KDE category page; the word rules now apply to the title or to near-empty pages only,
   while challenge-platform markers still count anywhere.
3. **UC runs on Python 3.14** once `setuptools` is installed (it imports `distutils`);
   the snap Chromium needs its profile outside hidden directories. The browser path parsed
   the same twelve KDE fields as HTTP.
4. **Most US FPV stores prohibit crawling in their Shopify-template terms**; ReadyMadeRC
   challenges the first product request; GetFPV refuses even its terms page to a
   non-browser client. Listing coverage beyond KDE Direct is therefore the owner's
   permissions (docs/18 GAT-014), not engineering.
5. **The ECB file has 30 currencies** (29 quoted plus EUR); CAD, GBP, CNY, JPY are covered.
6. **T-Motor's store** lists products at `/categorys/product/<slug>.html` on single-page
   categories, and its titles are the part numbers; APC's index links 381 PER3 files and
   6 PER2 summaries (filed only the PER3 ones).
7. **Firmware board pages are prose, not tables.** The ArduPilot and PX4 adapters take what
   the pages state as lists (outputs, MCU, IMUs, mass, dimensions) and leave the rest
   unverified; firmware-only records carry no `mass_g` on most boards, so `promote` holds them
   until a manufacturer record merges with them (by design). Betaflight's current
   `betaflight/config` repository publishes `config.h` headers the engine parser does not read;
   the adapter uses the `unified-targets` archive (Betaflight 4.4 format) until a `config.h`
   parser exists (a CAT item when newer boards are needed). GitHub's API and raw hosts have
   no robots.txt (register rows corrected to `none`).
8. **Terms are the bottleneck, not code.** Of the twenty-one manufacturers and stores read in
   the round, nine prohibit automation (mostly the Shopify template clause, also on a
   WooCommerce site that pasted it), three could not be read (a 403 to the terms reader, a
   parked domain), two answered the first request with a CAPTCHA (ReadyMadeRC, the Tattu
   store), and one serves JavaScript shells (Axisflying, now the browser route). The platforms
   met: Shopify, WooCommerce, Magento, BigCommerce, UEESHOP and corporate sites; the 2026
   Shopify storefront robots.txt advertises an `agents.md` and a UCP/MCP endpoint ("Agents
   should use UCP/MCP for catalog"), a structured route worth reading for the listing layer.
9. **Sitemap-discovered pages need a name too.** The first discovery filed sitemap URLs
   without category or MPN, so the refresh would have held every HQProp and SpeedyBee page;
   the adapter now names them from the URL, as it does for index-page links. The engine's
   parsers miss several real layouts (`<br>`-separated spec lines, battery synonyms, propeller
   sizes, flight-controller prose, EMAX's per-KV and per-propeller tables, GitBook's
   client-rendered body): docs/06 §6.6 lists them as candidate items with the saved excerpts as their
   test inputs.
10. **Three more robustness fixes from the batches.** One Shopify store spells `User‑agent`
    with a non-breaking hyphen, which left its file without a group (now normalised; its
    `/checkout` is disallowed again); each job process re-read robots.txt, so the cache now
    lives on disk under `catalog_data/raw/<host>/robots.txt` inside the 24 h TTL; the HTTP path
    discarded a block page's body, so it is now saved with an `x-rotorforge-blocked` header as
    the evidence a human reads (the browser path already kept a screenshot); and image links
    with CDN query strings are linked files too.

## Checklist

- [x] SCR-001 `rotorforge_scrape` package skeleton and `settings.py` (RAW_DIR, UC_PROFILE_DIR, CHROME_BINARY, delays, budgets, window, FX source) from env with defaults — test: `test_core.py::test_settings_from_env_and_night_window`
- [x] SCR-002 Access and cost register: `Source` fields `access/cost/cost_note/terms/robots/robots_override` (DAT-025), the register file, `Register.check()` refuses `prohibits_automation` and `unknown` without a recorded override and flags any `cost != free` — tests: `test_core.py::test_register_flags_cost_and_refuses_unread_or_prohibiting_stores`, `test_adapters.py::test_registry_is_consistent_with_the_access_register`
- [x] SCR-003 `robots.py`: fetch, cache 24 h, `allowed(url)`, `crawl_delay(host)` for our UA, RFC 9309 matching — test: `test_core.py::test_robots_verdicts_crawl_delay_sitemaps_and_ttl` (saved KDE, APC and ReadyMadeRC files)
- [x] SCR-004 `pacing.py`: per-host serial lock, jittered delay, backoff 1/4/16 min on 429/503, 24 h pause, daily budget, block counter — test: `test_core.py::test_pacing_serialises_jitters_backs_off_blocks_and_budgets` (fake clock)
- [x] SCR-005 `browser.py` UC session: persistent profile, headed/headless, `get(url, wait_for)`, DOM + screenshot capture, `Blocked` detection, driver behind an interface with SeleniumBase-UC / nodriver fallbacks — tests: `test_core.py::test_block_detection_on_saved_pages`, `test_fake_browser_raises_on_challenge_and_make_browser_names_fallbacks`; live: `test_live.py::test_live_uc_session_reads_the_same_spec_tables` (ran 2026-10-10 on snap Chromium 154)
- [x] SCR-006 `http.py`: requests session with descriptive UA, conditional GET, content hash, capture save; the network half of `catalog/ingest/fetch.py` moved here — tests: `test_core.py::test_http_fetch_goes_register_robots_pacing_capture` (304 → unchanged), `test_fetch_and_ingest_hands_the_capture_to_the_engine_parsers`; `tests/test_catalogue_round.py` proves the engine CLI no longer fetches
- [x] SCR-007 `capture.py`: `catalog_data/raw/<host>/<sha256>.<ext>` + `index.jsonl` (url, sha, fetched_at, status, content type, headers, screenshot) — test: `test_core.py::test_capture_store_dedupes_bodies_and_indexes_every_fetch`
- [x] SCR-008 `frontier.py`: records and transitions, `next_due` from the cadence table, JSON lines per source — test: `test_core.py::test_frontier_cadence_states_and_roundtrip` (product due in 30 days, listing hot in 1, blocked never)
- [x] SCR-009 Sitemap discovery incl. sitemap index and gzip — test: `test_core.py::test_sitemap_index_gzip_and_filing` (KDE index, gzip urlset, ReadyMadeRC sitemap excerpt)
- [x] SCR-010 `platforms.py`: detect Shopify / WooCommerce / Magento / docs / custom; Shopify `products.json` paging; WooCommerce Store API; JSON-LD; Open Graph — test: `test_core.py::test_platform_detection_and_structured_products`
- [x] SCR-011 Category pagination discovery through the browser with adapter-supplied seeds and pager rule — test: `test_core.py::test_category_pagination_stops_at_the_last_page_and_on_loops`
- [x] SCR-012 `SourceAdapter` interface and the registry — tests: `test_adapters.py::test_lookups_by_host_url_and_pacing_class`, `test_jobs_cli.py::test_discover_files_products_and_dat_links` and `test_refresh_specs_conditional_get_candidates_and_linked_pdfs` (discover → fetch → parse → candidate file on the KDE fixtures)
- [x] SCR-013 Manufacturer adapters batch 1: T-Motor (store HTML spec and test tables; the uav-en image tables are a placeholder behind GAT-008), KDE Direct (reference: products.json, HTML, PDFs), APC `.dat` index — tests: `test_tmotor.py`, `test_adapters.py::test_kde_adapter_classifies_and_names_parts`, `test_apc_adapter_names_dat_files`
- [x] SCR-014 Manufacturer adapters batch 2 (propellers, batteries, frames, video): **built** HQProp (sitemap discovery; spec layout is docs/06 §6.6 item 1), CNHL (Shopify `products.json`), SpeedyBee (BigCommerce sitemap index; FC spec table fully read); **placeholders with the reason in the note and the register row** Grepow, Foxeer, GEPRC, Diatone (terms prohibit crawling), Gemfan (terms page 403), Tattu store (CAPTCHA on the first product page), Axisflying (JavaScript pages → browser route; copying clause for the owner), DALPROP (domain parked) — eleven register rows; tests: `test_manufacturers_b.py` (12, on the saved excerpts of the three built sites and the robots files)
- [x] SCR-015 Manufacturer adapters batch 3 (motors, ESCs, flight controllers): **built** iFlight (OpenCart; flat sitemap; `Key: value` spec lines and JSON-LD read; `Crawl-delay: 10` honoured), EMAX (Shopify `products.json` plus the static directory's sitemap; shared spec table read, the per-KV and thrust layouts are docs/06 §6.6 item 8); **placeholders with the reason in the note and the register row** Hobbywing (copying and retrieval-system clause), MAD Components and the SunnySky US store (Shopify-template clause), SunnySky's own site (HTTP-only, terms unreadable; www robots `Disallow: /`), BrotherHobby (HTTP 403 on the first product page), Matek (JavaScript shell → browser route), Holybro docs (GitBook shell: discovery proven, body needs the `.md` route, docs/06 §6.6 item 7; the store prohibits) — fourteen register rows; tests: `test_manufacturers_a.py` (14). Struck from the original list as not catalogue publishers in this round: Lumenier/GetFPV fibre kits (store, GAT-014), RadioMaster/TBS, NVIDIA, Benewake/Arducam, Tarot/Foxtech — they return as adapters when the catalogue needs their categories (an adapter is one module; the framework is done)
- [x] SCR-016 Database adapters: Betaflight unified targets (GitHub contents API → `.config` files), ArduPilot and PX4 board lists (index pages → board pages through the engine's firmware parsers; `index_entries` and `parse_many` hooks on the adapter), UIUC props (terms read, register row added, **placeholder** until the engine has a parser for the UIUC file layout); miniquadtestbench is an ungated placeholder whose reader is SCR-038; Tyto was dropped on 2026-11-06 (docs/18 §18.3.5) — tests: `test_databases.py` (7 tests on the saved excerpts: 171 ArduPilot and 62 PX4 boards filed, 304 fixture-run candidates, ETag round-trip)
- [x] SCR-017 eCalc extractor ported from Playwright to the browser interface (`gated/ecalc.py`: `CalculatorPage`, `UCCalculatorPage`, `FakeCalculatorPage`, `read_motor_records`, targeted lists only, headed first login); `catalog/ingest/ecalc_playwright.py` deleted — tests: `test_ecalc_port.py`; the live read is CAT-013 behind GAT-007
- [x] SCR-018 Linked files: datasheet PDFs and `.dat` files filed from a product page with the parent's category and MPN, parsed onto the same component id — test: `test_jobs_cli.py::test_refresh_specs_conditional_get_candidates_and_linked_pdfs` (KDE page → cdn.shopify.com PDFs), `test_core.py::test_linked_files_from_a_product_page`
- [x] SCR-019 Spec refresh job: due by cadence, conditional GET and content-hash compare, re-parse on change, `gone` on 404/410, held records listed, candidates written — test: `test_jobs_cli.py::test_refresh_specs_conditional_get_candidates_and_linked_pdfs`, `test_refresh_specs_stops_the_host_on_a_block`; the merge-with-conflict rule is CAT-018's test
- [x] SCR-020 `listings/extract.py`: JSON-LD → selectors → Open Graph; `ListingCandidate`; platform JSON through the store adapter — tests: `test_listings.py::test_jsonld_offers_become_candidates_with_identifiers_and_ratings`, `test_opengraph_and_selector_paths_and_the_order`, `test_adapters.py::test_shopify_store_yields_listing_candidates_from_products_json`
- [x] SCR-021 `listings/variants.py`: one listing per variant; `units` from patterns with `units_inferred`; **no per-category default** (amended, 17.1) — tests: `test_listings.py::test_units_from_text` (14 cases), `test_variant_labels_and_fields`
- [x] SCR-022 Store adapters batch 1 (Shopify-class): `ShopifyStore` factory; RaceDayQuads, Pyrodrone, NewBeeDrone, Rotor Riot registered **gated** because their terms prohibit crawling (read 2026-10-10; docs/18 GAT-014); KDE Direct's store is the live Shopify source — tests: `test_adapters.py::test_shopify_store_yields_listing_candidates_from_products_json`, `test_jobs_cli.py::test_refresh_listings_matches_the_kde_store_against_the_sourced_catalogue`
- [x] SCR-023 Store adapters batch 2: GetFPV (gated: terms unread, HTTP 403), ReadyMadeRC (placeholder: CAPTCHA on the first product page; sitemap fixture saved), manufacturer direct stores (KDE live; T-Motor's store is a spec source) — tests: `test_adapters.py::test_registry_is_consistent_with_the_access_register`; the live half waits on GAT-014
- [x] SCR-024 Amazon through Keepa (**flagged cost**, no UC; Amazon retired its PA-API 5, and the placeholder for it was removed on 2026-11-06) and AliExpress through the Affiliate API — adapters registered as gated API routes; the request/response code is the gated placeholders of docs/18 (GAT-009/010), tested in `test_gated.py` on the example listing and the route choice
- [x] SCR-025 `listings/match.py`: identifier, brand + MPN, title + variant agreement; thresholds 0.85 / second-best rule; `listings_unmatched.jsonl` with reasons; `match_method`/`match_score` on the listing — tests: `test_listings.py::test_match_thresholds_methods_and_ambiguity` (nine cases incl. ambiguity, KV disagreement, alias), `test_real_catalogue_attaches_the_kde_motor_from_products_json`
- [x] SCR-026 Components' optional `gtin` and `sku_aliases` used by the matcher; brand alias table — test: `test_listings.py::test_match_thresholds_methods_and_ambiguity` (a store SKU alias attaches at 1.00)
- [x] SCR-027 `listings/fx.py`: daily ECB rates with `fx_rate/fx_date/fx_source`; cross rates; stale note — tests: `test_listings.py::test_ecb_rates_convert_to_usd_with_provenance` (GBP → USD within the rate; USD rate 1; a missing currency stays unpriced), `test_jobs_cli.py::test_refresh_fx_saves_the_days_table`
- [x] SCR-028 `listings/shipping.py`: per-store rules (flat, free threshold, per item) with the policy URL — test: `test_listings.py::test_shipping_rules_give_a_number_or_a_reason`
- [x] SCR-029 `listings/writer.py`: JSON lines, dedupe key `(component_id, store, url)`, latest view + history, `stale` after two missed cycles, `gone` on 404/410 — test: `test_listings.py::test_writer_keeps_history_latest_stale_and_gone`, `test_to_listing_prices_in_usd_with_fx_and_shipping`
- [x] SCR-030 Listing refresh job: daily for parts in saved builds (`hot_component_ids`), weekly otherwise; FX daily; budgets respected; gated stores skipped — test: `test_jobs_cli.py::test_refresh_listings_matches_the_kde_store_against_the_sourced_catalogue` (due / not due / force)
- [x] SCR-031 CLI `discover | specs | fetch | listings | fx | match | status | robots | sources` with `--dry-run` (plans without the network; the tests' `--live` option runs the live tests) — test: `test_jobs_cli.py::test_cli_commands_that_never_fetch`
- [x] SCR-032 Status report: per source frontier counts / due / blocked, captures, candidates, listings attached / unmatched / stale / gone, FX, **paid sources and memberships with cost**, paid-call ledger, gated state, refused hosts — tests: `test_jobs_cli.py::test_status_report_and_render`, `test_core.py::test_register_flags_cost_and_refuses_unread_or_prohibiting_stores` (a paid source without a row fails)
- [x] SCR-033 `tests_scrape/conftest.py` no-network guard (socket connect raises unless `live`), `--live` option, fixtures layout and README — test: `test_gated.py::test_network_is_blocked_here`
- [x] SCR-034 Runbook for the KRC machine (17.11, docs/14, `deploy/`) — smoke test: `test_jobs_cli.py::test_cli_commands_that_never_fetch` runs `cli status` on temporary directories; DEP-008 runs it on a fresh checkout
- [x] SCR-035 RFC 9309 robots matcher (longest match, `Allow` wins ties, `*` and `$`, `%`-decoding) replacing `urllib.robotparser`, which read Shopify's `Allow: /`-first files as allow-all — test: `test_core.py::test_robots_verdicts_crawl_delay_sitemaps_and_ttl`
- [x] SCR-036 Block detector tiers (challenge markers anywhere; word markers only in the title or on near-empty pages; empty shells) after the reCAPTCHA false positive — test: `test_core.py::test_block_detection_on_saved_pages`
- [x] SCR-037 Status `sources` command and `specs` / `fx` CLI commands; `Register.require_row_for_paid`; stricter pacing class for dual-role hosts — tests: `test_jobs_cli.py::test_cli_commands_that_never_fetch`, `test_adapters.py::test_lookups_by_host_url_and_pacing_class`
- [ ] SCR-038 miniquadtestbench reader (`adapters/databases/mqtb.py`, an ungated placeholder since 2026-11-06, docs/18 §18.3.6): the motor index page → each test page → the thrust / current / RPM table per propeller at the robots crawl delay of 10 s; pages saved verbatim under `catalog_data/raw/miniquadtestbench.com/`; CandidateRecords with publisher class `professional_database`, derivation `parsed_html`, the licence the register row says; then the tables join `physics.validation.residual_report` so PHY-002 covers 3 to 7 inch propellers — tests: on saved pages under `tests_scrape/fixtures/miniquadtestbench.com/` (index → test pages → tables, no network); until then `test_databases.py::test_mqtb_is_ungated_and_stops_at_its_reader_gap` guards the placeholder
