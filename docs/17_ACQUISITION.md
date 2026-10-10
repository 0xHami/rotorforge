# 17 — Acquisition: discovery, crawling, browser sessions and store listings (`rotorforge_scrape/`) — designed

Everything that touches the network to get data lives here. Two jobs share one
machinery:

1. **Spec acquisition** — find every product page, datasheet, thrust-table image, `.dat`
   file and database row at the publishers in `SOURCES.md`, fetch it politely, save it
   verbatim, and hand it to the parsers in `06_CATALOGUE_INGESTION.md`.
2. **Listing acquisition** — find every store page that sells a catalogued part, extract
   price, stock, shipping, rating and review count, attach it to the right component id,
   convert the currency, keep the history, and refresh it on a schedule.

Until now the second job was an assumption ("KRC's scrapers"). It is owned work from this
document on: the reliability index, the budget check and every BOM price depend on it.
Everything here runs on KRC machines (the build sandbox cannot reach the sites) and is
tested on saved pages, never on the network.

## 17.1 Decisions (DECISIONS §8, 2026-10-09)

| Decision | Meaning |
|---|---|
| Order of access | official API → structured endpoint (sitemap, Shopify `products.json`, WooCommerce Store API, JSON-LD) → plain HTTP (`requests`) → browser. Each step is tried only when the one before it does not exist for that source. |
| The browser is UC | `undetected-chromedriver` driving a real Chrome/Chromium with a persistent profile. Playwright is **not** used for acquisition; it is the UI test tool (13). The eCalc extractor is ported from Playwright to the UC session (SCR-017). |
| Paid sources are fine, flagged | KRC pays for reliability. Any source that needs a membership, an account with conditions, a paid API or paid data is marked in the **access and cost register** in `SOURCES.md` and in its `Source.cost`; the status report sums what was spent (SCR-032). Money is never a reason to prefer a worse source; an unflagged cost is a defect. |
| robots.txt honoured by default | Fetch and cache it per host; obey `Disallow` and `Crawl-delay` for our user agent. An exception is the owner's decision, recorded in `SOURCES.md` with who, when and why (`robots_override`). |
| Terms are read, not guessed | Every source carries `terms`: `permits` / `silent` / `api_only` / `prohibits_automation` / `unknown`. `prohibits_automation` means use the API or paid route, or the owner records an override. `unknown` blocks bulk fetching until resolved (SCR-002). |
| Polite by construction | One request at a time per host, jittered delays, conditional GETs, a daily page budget per host, a night window on the KRC machine, exponential backoff on 429/503. |
| A block is stopped, never fought | 403, CAPTCHA or JavaScript challenge → stop that host, save a screenshot, mark `blocked`, notify. No CAPTCHA-solving services. No proxy pools by default; if a source ever needs one it is a flagged cost and an owner decision. |
| Everything verbatim | Every fetched body (HTML, JSON, PDF, image, `.dat`) is saved under `catalog_data/raw/` with its sha256, URL, time, headers and, for browser fetches, a screenshot. Parsers run on captures, so a parser fix never needs a refetch. |
| Matching never guesses | A listing is attached to a component only by identifier (GTIN/UPC/EAN) or by normalised brand + MPN with variant agreement. Ambiguity leaves it unattached and logged. No fuzzy-title matches, no LLM matches, in v1. |
| No network in tests | `tests_scrape/` runs on saved fixtures; a conftest guard fails any test that opens a socket unless it is marked `live` (SCR-033). |

## 17.2 Package layout

```
rotorforge_scrape/                 depends on rotorforge_engine (schema, parsers); the engine never imports it
  settings.py        RAW_DIR, UC_PROFILE_DIR, CHROME_BINARY, delays per host class, daily budgets, window, FX source
  access.py          the access and cost register: load from SOURCES.md front matter / JSON; check_access(source)
  robots.py          robots.txt fetch, cache (24 h), allowed(url), crawl_delay(host)
  pacing.py          per-host serial lock, jittered delay, backoff, pause, daily budget, block counter
  http.py            requests session: descriptive UA, conditional GET (ETag / Last-Modified), content hash → capture
  browser.py         UC session: persistent profile, headed/headless, get(url, wait_for), block detection, screenshot
  capture.py         raw capture store: catalog_data/raw/<host>/<sha256>.<ext> + index.jsonl (DAT-019 later)
  frontier.py        URL frontier: discovered → due → fetched / blocked / gone; next_due from cadence (DAT-024 later)
  discovery.py       sitemap.xml (+ index, gz) → platform JSON → category pagination (UC) → product URLs + category guess
  platforms.py       detect shopify / woocommerce / magento / docs / custom; structured endpoints per platform
  adapters/          one module per publisher or store (SourceAdapter): seeds, is_product_url, category_of,
                     mpn_patterns, parse(capture) → CandidateRecord | ListingCandidate, terms, cost, platform
    manufacturers/   tmotor.py hobbywing.py kde.py iflight.py geprc.py hqprop.py gemfan.py apc.py tattu.py holybro.py …
    databases/       ecalc.py tyto.py miniquadtestbench.py uiuc.py betaflight_targets.py ardupilot_hw.py
    stores/          getfpv.py racedayquads.py pyrodrone.py readymaderc.py newbeedrone.py rotorriot.py amazon.py aliexpress.py …
  listings/
    extract.py       capture → ListingCandidate: JSON-LD Product/Offer/AggregateRating first, platform JSON, selectors last
    variants.py      one listing per variant; units_per_listing from title/option patterns
    match.py         ListingCandidate → component_id by the rules in 17.9; unmatched log
    fx.py            currency → USD with rate, date and source recorded on the listing
    shipping.py      per-store shipping rules (flat / free threshold / per listing) → shipping_estimate_usd
    writer.py        listings JSON lines: dedupe key, latest view, history; CAT-019 loads them
  jobs.py            discover(source), refresh_specs(source), refresh_listings(store|all), status()
  cli.py             python -m rotorforge_scrape.cli discover|fetch|listings|match|status|robots
tests_scrape/        saved pages, sitemaps, JSON, robots files under fixtures/<host>/; no network
```

What stays in the engine: the parsers (`catalog/ingest/html_tables.py`, `pdf_tables.py`,
`apc_dat.py`, `image_table.py`, `normalise.py`, `base.py`), the validator and `promote`.
What moves out: the network parts of `catalog/ingest/fetch.py` (SCR-006) and the eCalc
Playwright script (SCR-017). The engine package stays free of browsers and HTTP clients.

## 17.3 The access and cost register

Every `Source` carries these fields (DAT-025); `SOURCES.md` is where they are decided and
read; `access.check_access()` enforces them before any fetch.

| Field | Values | Rule |
|---|---|---|
| `access` | `api` · `structured` · `http` · `browser` · `manual_capture` | the route actually used; `manual_capture` = a person saved the page (URL recorded) for login-walled files, last resort |
| `cost` | `free` · `account_required` · `membership` · `paid_api` · `paid_data` · `paid_proxy` | anything but `free` is **flagged** in the register and in the status report; `cost_note` holds the publisher's own price basis, never an invented figure |
| `terms` | `permits` · `silent` · `api_only` · `prohibits_automation` · `unknown` | `prohibits_automation` → API/paid route or owner override; `unknown` → no bulk fetch until read |
| `robots` | `allowed` · `disallowed` · `none` | from the live robots.txt for our UA, refreshed daily |
| `robots_override` | `{by, date, reason}` or empty | the owner's recorded exception; absent = obey |
| `licence` | `commercial_ok` · `private_use` · `unknown` | already in the schema (04); `private_use` sources are excluded from a public Rotorforge (CAT-022) |

## 17.4 Politeness and pacing (defaults in `settings.py`; per-adapter overrides allowed, never tighter than robots)

| Setting | Manufacturer / docs sites | Stores | Databases |
|---|---|---|---|
| Concurrency per host | 1 | 1 | 1 |
| Delay between requests | uniform 3–8 s | uniform 8–20 s | uniform 5–10 s or the site's stated limit |
| Daily page budget per host | 500 | 300 | 200 |
| Window on the KRC machine | 22:00–06:00 local | same | same |
| Conditional GET | yes (ETag / If-Modified-Since); unchanged body → no re-parse | yes | yes |
| On 429 / 503 | backoff 1, 4, 16 min; then pause the host 24 h | same | same |
| On 403 / CAPTCHA / challenge | stop host, screenshot, `blocked`, notify; no retry that day | same | same |
| User agent | `requests`: `Rotorforge/<version> (+contact email)`; UC: the browser's own | same | same |

`Crawl-delay` in robots.txt overrides the delay when it is longer. The budget stops a
runaway crawl; it is not a cap on the catalogue — it just spreads a big site over nights.

## 17.5 Browser sessions (UC)

- One persistent Chrome profile per KRC machine (`UC_PROFILE_DIR`): cookies, logins
  (eCalc membership, store accounts if ever needed) survive restarts. Headed on the KRC
  machine when a login or a challenge page needs a human once; headless for the night runs.
- `browser.get(url, wait_for)` waits for a selector or network idle, scrolls to trigger lazy
  tables, saves the final DOM as the capture plus a screenshot, and returns the capture id.
- **Block detection** inspects status, title and body for the usual challenge markers
  (interstitials, CAPTCHA frames, "verify you are human", empty shells) and raises
  `Blocked`; `pacing` then stops the host. A blocked host is a status-report line and a
  human decision: API, paid data, manual capture, or wait.
- Risk, recorded: `undetected-chromedriver` latest release is 3.5.5 and the project is
  low-activity; it installs on Python 3.14 (checked 2026-10-09). If it fails to drive the
  installed Chrome, the fallbacks are SeleniumBase's UC mode or `nodriver` (same author,
  same technique) behind the same `browser.py` interface — an adapter never talks to the
  driver directly. The snap Chromium on the dev machine may need `CHROME_BINARY` set.
- What UC is **not** for: Amazon (terms prohibit; use the API route, 17.9), anything marked
  `prohibits_automation` without an override, and UI tests (Playwright, 13).

## 17.6 Discovery and the frontier

Discovery finds the URLs; the frontier remembers them and decides when each is due.

1. **Sitemaps** (`/sitemap.xml`, sitemap indexes, `.gz`): the cheapest and most complete
   list on most sites; product URLs filtered by the adapter's `is_product_url`.
2. **Platform JSON**: Shopify `/products.json?limit=250&page=N` (and per collection) gives
   title, vendor, product type, variants with `sku`, `barcode`, `price`, `available`, images
   — enough for a listing and often for the brand/MPN of a spec page. WooCommerce exposes
   `/wp-json/wc/store/v1/products`. `platforms.detect()` picks these up before any HTML.
3. **Category pagination** through UC when neither exists (thin custom sites, docs sites
   that need JavaScript); the adapter supplies the seeds and the pager rule.
4. **Category guess** from URL path, breadcrumb, product type or JSON-LD `category`; the
   parser's required-field check (06 §6.3) is the final word on the category.

Frontier record: `source, url, kind (sitemap | category | product | pdf | image | json),
status (discovered | due | fetched | blocked | gone), last_fetched, next_due, etag,
last_modified, content_sha, failures`. JSON lines per source under
`catalog_data/frontier/` until the `crawl_frontier` table (DAT-024).

**Refresh cadence** (defaults; the frontier computes `next_due` from them):

| What | Cadence | Why |
|---|---|---|
| Sitemaps | weekly | cheap; finds new products |
| Full discovery crawl per source | monthly | catches sites without sitemaps |
| Spec pages, PDFs, images | monthly, re-parsed only when the content hash changes | specs rarely change; provenance date moves when they do |
| Bench databases | quarterly | slow-moving, polite |
| Listings for parts in any saved build or profile | daily | these prices are on screen |
| Listings for every other sourced part | weekly | keeps "unpriced" rare |
| FX rates | daily | one small request |
| Raw captures | kept forever, sha256-deduplicated | re-parse without refetch |

## 17.7 Spec acquisition flow

`discover(source)` fills the frontier → `fetch` takes due URLs through `check_access`,
`robots`, `pacing`, then `http` or `browser` → `capture.save` → the adapter's `parse()`
calls the engine parsers (HTML tables, PDF, `.dat`, image transcription, calculator read)
→ `CandidateRecord` → `write_candidates` → `promote` (06 §6.3). Linked files on a product
page (datasheet PDF, thrust-table image, `.dat`) are enqueued as `pdf`/`image` frontier
rows with the parent product so their fields land on the same candidate (SCR-018).

Re-fetch of a changed page produces a new candidate for the same component id; CAT-018's
merge keeps per-field best provenance and flags numeric disagreement > 8 % as a conflict.

## 17.8 Listing acquisition — what a store adapter must deliver

A `ListingCandidate` per variant: `store, url, title, brand_guess, mpn_guess, sku, barcode,
variant (option text), price_original, currency_original, in_stock, stock, lead_days,
shipping_text, rating, review_count, ships_to_us, ships_from, units_text, captured_at,
capture_sha`. Extraction order, platform-agnostic first:

1. **JSON-LD** `Product` / `Offer` / `AggregateRating` in the page (`brand`, `mpn`, `gtin13`,
   `sku`, `price`, `priceCurrency`, `availability`, `ratingValue`, `reviewCount`) — most
   modern stores emit it; it is also the best matching input.
2. **Platform JSON** (Shopify variants: `sku`, `barcode`, `price`, `available`, option names).
3. **Adapter selectors** for the rest (shipping text, stock counts, "ships from").
4. Open Graph / microdata as a fallback for title and price.

Variants: one listing per variant (KV option, pitch, colour, pack size). `units_per_listing`
from patterns in title and option text — `(4 pcs)`, `set of 4`, `2 pairs` (= 4), `x2`,
`1PC` — with per-category defaults supplied by the adapter (props are usually sold in
sets; motors singly unless the title says otherwise) and `units_inferred = true` when a
default was used. Price per unit = price / units.

## 17.9 Attaching a listing to a component (deterministic)

| Rule | Evidence | Score |
|---|---|---|
| Identifier | listing `barcode` (GTIN/UPC/EAN) equals a component's `gtin` | 1.00 |
| Brand + MPN exact | normalised brand (alias table: T-Motor / TMotor / T Motor …) and normalised MPN (upper-case, strip spaces, hyphens, dots) equal | 0.95 |
| Brand + MPN from title + variant agreement | MPN found in the title by the brand's `mpn_patterns`; every numeric token in the variant (KV, pitch, cells, length) agrees with the component spec within 1 % | 0.90 |
| Brand + MPN from title, no variant to check | | 0.85 |
| Anything else | title similarity, image hash, price proximity, an LLM's opinion | **not a match** |

Attach when the best score ≥ 0.85 **and** the second-best component is below 0.85.
Otherwise the listing is written to `listings_unmatched.jsonl` with the candidates it
considered and why — data for fixing an adapter or adding a `sku_alias`, never for the
catalogue. `match_method` and `match_score` are recorded on the listing (DAT-023).
Components gain optional `gtin` and `sku_aliases` (sourced like any field; a store's own
SKU is a listing fact, not a spec) so that identifier matches grow over time (SCR-026).

**Currency.** `price_usd` is computed from `price_original` with a daily rate from a
free official source (ECB reference rates by default; cross rate for non-EUR pairs), and
`fx_rate`, `fx_date`, `fx_source` are stored on the listing. USD listings carry rate 1.
**Shipping.** `shipping_estimate_usd` from the store's published shipping policy (flat
rate, free above a threshold, by weight class) kept in the adapter with its source URL;
AliExpress-style per-listing shipping is read from the page. **Stock and lead time** from
availability text; `lead_days_min/max` only when the store states them. **Ratings** feed
the reliability index as weighted averages across listings (ENG-090).

**Dedupe and history.** Key `(component_id, store, variant_url)`; the writer appends every
capture to history and maintains a latest view; `Catalogue.rebuild_summaries` (CAT-019)
reads the latest view. A listing not seen for two refresh cycles is `stale` and leaves
the best-price computation; one that returns 404/410 is `gone` and stays in history.

**Stores and routes.** The store table in `SOURCES.md` (platform to confirm at adapter
time, access route, cost, terms). Amazon's terms prohibit scraping: the route is the
Product Advertising API (an Associates account with its sales condition) or a **paid**
product-data API — flagged. AliExpress: the Affiliate API with an account, else UC with
`ships_from` labelling per DECISIONS §1. Manufacturer direct stores are listing sources
only; their spec pages feed the spec layer separately so the two layers never mix.

## 17.10 Paid sources — how a cost is flagged

- In `SOURCES.md` "Access and cost register": one row per non-free source with the cost
  class, what it buys, the account that holds it, and the publisher's price page.
- In `Source.cost` / `cost_note` on every record from it, so the licence audit (CAT-022)
  and a future public build can filter.
- In `status` (SCR-032): calls per paid API × its unit price when the publisher states one,
  memberships listed; a `paid_*` source without a register row fails the run.

## 17.11 Operating on the KRC machine (runbook, SCR-034)

Chrome or Chromium installed; `UC_PROFILE_DIR` created by a first headed run where the
operator logs in to membership sources; the window set; `python -m rotorforge_scrape.cli
status` before and after each night. On a block: read the screenshot, decide API / paid /
manual / wait, record the decision in `SOURCES.md`, never retry blindly. Captures and
frontier files are synced to the shared `catalog_data/` (or pushed to the api's ingest
endpoints, API-011) so promote and the web admin see them.

## 17.12 Tests

`tests_scrape/fixtures/<host>/` holds saved pages, `products.json` pages, sitemaps,
robots.txt files, JSON-LD samples and challenge pages. Each adapter has at least one
saved page per category it claims and one test asserting the fields it extracts. Pacing
and frontier tests use a fake clock. Matching tests cover the identifier path, exact MPN,
title + variant agreement, a variant disagreement, an ambiguity and an alias. `live` tests
(UC against a real site, eCalc login) are skipped unless `--live` is passed on the KRC
machine. The no-network guard is on by default.

## Checklist

- [ ] SCR-001 `rotorforge_scrape` package skeleton and `settings.py` (RAW_DIR, UC_PROFILE_DIR, CHROME_BINARY, delays, budgets, window, FX source) from env with defaults — test: settings load; defaults match 17.4
- [ ] SCR-002 Access and cost register: `Source` fields `access/cost/cost_note/terms/robots/robots_override` (DAT-025), loader from `SOURCES.md`, `check_access()` refuses `prohibits_automation` and `unknown` without a recorded override and flags any `cost != free` — tests: refused; accepted with override; paid source flagged
- [ ] SCR-003 `robots.py`: fetch, cache 24 h, `allowed(url)`, `crawl_delay(host)` for our UA — test: saved robots.txt with Disallow and Crawl-delay honoured
- [ ] SCR-004 `pacing.py`: per-host serial lock, jittered delay, backoff 1/4/16 min on 429/503, 24 h pause, daily budget, block counter — test: fake clock; budget stops at N; backoff sequence
- [ ] SCR-005 `browser.py` UC session: persistent profile, headed/headless, `get(url, wait_for)`, DOM + screenshot capture, `Blocked` detection, driver behind an interface with SeleniumBase-UC / nodriver fallbacks — tests: block detector on saved challenge pages; a `live` test on the KRC machine
- [ ] SCR-006 `http.py`: requests session with descriptive UA, conditional GET, content hash, capture save; the network half of `catalog/ingest/fetch.py` moves here — test: unchanged ETag → no re-parse
- [ ] SCR-007 `capture.py`: `catalog_data/raw/<host>/<sha256>.<ext>` + `index.jsonl` (url, sha, fetched_at, status, content type, headers, screenshot) — test: sha and index written; duplicate body deduplicated (pairs with DAT-019)
- [ ] SCR-008 `frontier.py`: records and transitions, `next_due` from the cadence table, JSON lines per source — test: a fetched product is due again in 30 days; a blocked one is not due
- [ ] SCR-009 Sitemap discovery incl. sitemap index and gzip — test: saved sitemap → product URLs filtered by `is_product_url`
- [ ] SCR-010 `platforms.py`: detect Shopify / WooCommerce / Magento / docs / custom; Shopify `products.json` paging; WooCommerce Store API — tests: saved JSON pages → products with variants
- [ ] SCR-011 Category pagination discovery through UC with adapter-supplied seeds and pager rule — test: saved category pages → URLs, stops at the last page
- [ ] SCR-012 `SourceAdapter` interface (`name, publisher_class, licence, cost, terms, platform, seeds, is_product_url, category_of, mpn_patterns, parse`) and the registry — test: a fake adapter runs discover → fetch (fixture) → parse → CandidateRecord
- [ ] SCR-013 Manufacturer adapters batch 1: T-Motor (HTML spec, thrust images, test-report PDFs), Hobbywing (PDF), Holybro docs — tests on saved pages (fulfils CAT-014 part 1)
- [ ] SCR-014 Manufacturer adapters batch 2: Tattu/Grepow, iFlight, GEPRC, HQProp, Gemfan, APC `.dat` index — tests on saved pages (fulfils CAT-014 part 2)
- [ ] SCR-015 Adapters batch 3: Lumenier/GetFPV fibre kits, Matek, SpeedyBee, Foxeer/Caddx/RunCam, RadioMaster/TBS, NVIDIA Jetson, Benewake/Arducam, Tarot/Foxtech — tests on saved pages
- [ ] SCR-016 Database adapters: Tyto Robotics, miniquadtestbench, UIUC props, Betaflight unified targets, ArduPilot hardware pages — tests on saved pages (fulfils CAT-015; feeds CAT-016/017)
- [ ] SCR-017 eCalc extractor ported from Playwright to the UC session (membership login once, headed; `READ_CALCULATOR`, `private_use`); `catalog/ingest/ecalc_playwright.py` retired — tests: saved DOM → fields; `live` test on the KRC machine (CAT-013)
- [ ] SCR-018 Linked files: datasheet PDFs, thrust-table images and `.dat` files enqueued from a product page and merged onto the same candidate — test: fixture page with a PDF link → one candidate with both provenances
- [ ] SCR-019 Spec refresh job: monthly due, hash compare, re-parse on change, provenance date updated, merge with conflict flag (CAT-018) — test: changed fixture → new candidate, conflict flagged at 10 % disagreement
- [ ] SCR-020 `listings/extract.py`: JSON-LD → platform JSON → selectors → Open Graph; `ListingCandidate` — tests: saved pages from three platforms give the same fields
- [ ] SCR-021 `listings/variants.py`: one listing per variant; `units_per_listing` from patterns with per-category defaults and `units_inferred` — tests: "4 pcs" → 4; "2 pairs" → 4; a prop with no pack text → category default, inferred flag
- [ ] SCR-022 Store adapters batch 1 (Shopify-class stores; platform confirmed at adapter time): RaceDayQuads, Pyrodrone, NewBeeDrone, Rotor Riot — tests on saved `products.json` and product pages
- [ ] SCR-023 Store adapters batch 2: GetFPV, ReadyMadeRC, manufacturer direct stores (T-Motor, iFlight, GEPRC, Holybro, KDE, Foxtech, Tattu) — tests on saved pages
- [ ] SCR-024 Amazon through the Product Advertising API or a paid product-data API (**flagged cost**, no UC) and AliExpress through the Affiliate API or UC with `ships_from` labelling — tests on saved API responses and pages
- [ ] SCR-025 `listings/match.py`: identifier, brand + MPN, title + variant agreement; thresholds 0.85 / second-best rule; `listings_unmatched.jsonl` with reasons; `match_method`/`match_score` on the listing — tests: six cases including an ambiguity and a variant disagreement
- [ ] SCR-026 Components gain optional `gtin` and `sku_aliases` (sourced); brand alias table — test: an alias attaches a listing that exact MPN missed
- [ ] SCR-027 `listings/fx.py`: daily rates from a free official source (ECB) with `fx_rate/fx_date/fx_source` on the listing; cross rates — test: saved rates file; CAD → USD within the rate; USD rate 1
- [ ] SCR-028 `listings/shipping.py`: per-store rules (flat, free threshold, weight class) with the policy URL; per-listing shipping text when present — test: under and over the free threshold
- [ ] SCR-029 `listings/writer.py`: JSON lines, dedupe key `(component_id, store, variant_url)`, latest view + history, `stale` after two missed cycles, `gone` on 404/410 — test: two captures → history 2, latest 1; stale excluded from best price (CAT-019 loads the result)
- [ ] SCR-030 Listing refresh job: daily for parts in saved builds/profiles, weekly otherwise; FX daily; budgets respected — test: fake clock schedules the right URLs
- [ ] SCR-031 CLI `discover | fetch | listings | match | status | robots` with `--dry-run` and `--live` — test: `--help`; dry run on fixtures produces the expected frontier
- [ ] SCR-032 Status report: per source pages fetched / unchanged / blocked, candidates held and why, listings attached / unmatched / stale, **paid calls and memberships with cost** — test: report from fixture runs; a `paid_api` source without a register row fails
- [ ] SCR-033 `tests_scrape/conftest.py` no-network guard (socket connect raises unless `live`), fixtures layout — test: a test that opens a socket fails (same as TST-012)
- [ ] SCR-034 Runbook for the KRC machine (Chrome, UC profile, logins, window, what to do on a block, sync to `catalog_data/`) — doc; smoke test: `cli status` runs on a fresh checkout
