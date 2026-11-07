# Acquisition (`rotorforge_scrape/`)

Everything that touches the network to get data. Two jobs share one machinery: spec acquisition (find every
product page, datasheet, table image, `.dat` file and database row at the publishers in docs/SOURCES.md, fetch
it politely, save it verbatim, hand it to the engine's parsers) and listing acquisition (find every store page
that sells a catalogued part, extract price, stock, shipping, rating and review count, attach it to the right
component, convert the currency, keep the history, refresh on a schedule). Runs on KRC machines; tested on
saved pages, never on the network.

## Rules

| Rule | Meaning |
|---|---|
| Order of access | official API, structured endpoint (sitemap, Shopify `products.json`, WooCommerce Store API, JSON-LD), plain HTTP, browser. A block on one route is a stop, never a reason to try the next. |
| The browser | undetected-chromedriver on a real Chrome or Chromium with a persistent profile. Playwright is for UI tests only. |
| Paid sources | fine and flagged: cost class on the register row and on every record's `Source.cost`; the status report lists them; a paid source without a row fails the run. |
| robots.txt | honoured per RFC 9309 (longest match, `Allow` wins ties, `*` and `$`, `Crawl-delay`); an exception is the owner's `robots_override` on the row. |
| Terms | `permits` and `silent`: read at the robots pacing inside the daily budget, nobody asked. `prohibits_automation`: API or paid route, or an owner override. `unknown`: no bulk fetch until read. `api_only`: the API. |
| Blocks | 403, CAPTCHA or JavaScript challenge: stop the host, keep the body or a screenshot as evidence, mark `blocked`, report. No CAPTCHA services, no proxy pools. A page that is only a JavaScript shell marks that one record `blocked` for the browser route and the run goes on; the detector always reads the whole body. |
| Verbatim | every fetched body under `catalog_data/raw/<host>/<sha256>.<ext>` with `index.jsonl` (url, sha, time, status, content type, caching headers, screenshot); parsers run on captures. |
| Matching | identifier or brand + MPN with variant agreement only; ambiguity leaves a listing unattached and logged. |
| Units | one unit unless the title or option text states a count; no per-category defaults. |
| Tests | `tests_scrape/` on saved fixtures; the conftest blocks sockets and clears every gated variable; `--live` lifts it for the three live tests. |

## Package

```
settings.py    ScrapeSettings.from_env(): RAW_DIR, FRONTIER_DIR, LISTINGS_DIR, FX_DIR, CANDIDATES_DIR, STATUS_DIR, CATALOG_DIR,
               DATABASE_URL (hot parts), ACCESS_REGISTER, UC_PROFILE_DIR, CHROME_BINARY, UC_HEADLESS, SCRAPE_CONTACT,
               SCRAPE_WINDOW (22-06), FX_SOURCE (ecb), SCRAPE_BUDGET_MANUFACTURER / _STORE / _DATABASE; delays, backoff, user agent
access.py      Register: the engine's register as the fetch run sees it: check(url), cost_flag, paid_rows, robots_override, require_row_for_paid
robots.py      Robots (RFC 9309 matcher), RobotsCache (24 h, on disk under catalog_data/raw/<host>/robots.txt)
pacing.py      Pacer: per-host lock, jittered delay never shorter than Crawl-delay, backoff 1 / 4 / 16 min then a 24 h pause,
               daily budget per host class, block on 403 or challenge; injectable clock
http.py        HttpFetcher: register, robots, pacing, conditional GET (ETag, If-Modified-Since), block detection, capture;
               fetch_and_ingest (one URL to one candidate through the engine's parsers)
browser.py     UCSession (persistent profile, version from the binary), SeleniumBaseSession fallback, FakeBrowser, detect_block
capture.py     CaptureStore (dedupe by sha256; as_raw_capture for the engine)
frontier.py    Frontier: JSON lines per source; kinds sitemap | category | product | pdf | image | json | dat | database | listing | fx;
               statuses discovered | fetched | blocked | gone; next_due from the cadence table; meta (title, type, handle, sku, category, mpn)
discovery.py   parse_sitemap (index, gzip), discover_sitemaps, file_urls, paginate (browser pagination), links, linked_files,
               document_base (the `<base href>` relative links resolve against)
platforms.py   detect (shopify | woocommerce | magento | docs | custom), shopify_products, woocommerce_products, jsonld, opengraph
adapters/      SourceAdapter + REGISTRY: name, hosts, publisher, kind (pacing class), platform, route, seeds, product_url_patterns,
               brand, mpn_of, category_of, pager, parse_specs, status built | placeholder | gated, note
  manufacturers/   kde, tmotor, tmotor_uav (table pictures, `table_images` hook), apc, hqprop, cnhl, speedybee, iflight, emax (built); the placeholders of docs/SOURCES.md
  databases/       ardupilot, px4, betaflight (built); uiuc, mqtb (placeholders); ecalc (gated)
  stores/          shopify.py (ShopifyStore; `category_rule` for a manufacturer's own store), kde_store (live; names listings by the KDE
                   adapter's rule, so a listing agrees with its part); the gated and placeholder stores of docs/SOURCES.md; amazon, aliexpress (API routes)
listings/      extract.py (JSON-LD, platform JSON, selectors, Open Graph), variants.py (units from text, variant fields),
               match.py, fx.py (ECB), shipping.py, writer.py (history, latest, stale, gone, unmatched, unpriced)
jobs.py        runtime(), discover(source), refresh_specs(source), refresh_listings(store, dry_run, force), refresh_fx, hot_component_ids
status.py      status() and render(): per source frontier, captures, due, blocked; candidates; listings; fx; paid sources; gated; refused hosts
cli.py         python -m rotorforge_scrape.cli discover | specs | fetch | listings | fx | match | status | robots | sources | browser; --dry-run
gated/         ecalc (reader on the browser interface), anthropic_api (image tables), amazon (Keepa), aliexpress; status and steps commands
```

The engine keeps the parsers, the validator and promote; `ingest/fetch.py` only parses a capture.

## Access and cost register

`catalog_data/access_register.json`: one row per publisher host with the date the terms were read and the
decisive clause in the note; enforced by `check_access` before any fetch; a built adapter's hosts must all have
rows and a gated store's host must be refused (the registry consistency test).

| Field | Values |
|---|---|
| `access` | `api`, `structured`, `http`, `browser`, `manual_capture` (a person saved the page; last resort) |
| `cost` | `free`, `account_required`, `membership`, `paid_api`, `paid_data`, `paid_proxy`; anything but free is flagged; `cost_note` is the publisher's own price basis |
| `terms` | `permits`, `silent`, `api_only`, `prohibits_automation`, `unknown` (rules above) |
| `robots` | `allowed`, `disallowed`, `none`, from the live robots.txt for our user agent |
| `robots_override`, `override` | `{by, date, reason}`: the owner's recorded exception |
| `licence` | `commercial_ok`, `private_use`, `unknown`; private-use sources leave the public view |

## Pacing

| Setting | Manufacturer and docs sites | Stores | Databases |
|---|---|---|---|
| Concurrency per host | 1 | 1 | 1 |
| Delay between requests | 3 to 8 s | 8 to 20 s | 5 to 10 s or the site's stated limit |
| Daily page budget per host | 500 | 300 | 200 |
| Window on the KRC machine | 22:00 to 06:00 local | same | same |
| Conditional GET | ETag / If-Modified-Since; an unchanged body is not re-parsed | same | same |
| 429 / 503 | backoff 1, 4, 16 min, then pause the host 24 h | same | same |
| 403 / CAPTCHA / challenge | stop the host, evidence saved, `blocked`, report; no retry that day | same | same |
| User agent | `Rotorforge/<version> (+contact email; catalogue research)`; the browser's own under UC | same | same |

`Crawl-delay` overrides the delay when longer. A host that is both a manufacturer site and a store is paced as a
store. The budget spreads a big site over nights; it is not a cap on the catalogue.

## Browser sessions

One persistent profile per machine (`UC_PROFILE_DIR`) holds cookies and logins; headed once for a login or a
challenge, headless for the night runs. `UCSession.get(url, wait_for)` waits for a selector or a settled
document, scrolls, returns the DOM with a screenshot, raises `Blocked` on a challenge. `detect_block` is two-tier:
challenge-platform markers anywhere; the words CAPTCHA, access denied, verify you are human, unusual traffic only
in the title or on a page under 200 visible words; an empty JavaScript shell. On Python 3.12+ the driver needs
`setuptools`; a snap Chromium needs its profile under `~/snap/chromium/common/`; the driver version comes from
`CHROME_BINARY --version`. Not for Amazon, not for a `prohibits_automation` host without an override, not for a
host that challenged the HTTP client.

## Discovery and the frontier

Sitemaps (index and gzip), platform JSON (Shopify `products.json` with variants, WooCommerce Store API), index
pages (product links and linked `.pdf` / `.dat` files filed with the index as parent), browser pagination through
the adapter's pager. A sitemap walk reads the adapter's sitemap seed and the `Sitemap:` lines of robots.txt, then
every child of their indexes; `&amp;` in a `<loc>` is the XML escape of `&`, so children that share one path
(BigCommerce `xmlsitemap.php?type=products&page=1`) are distinct URLs. The conventional `/sitemap.xml` is asked
only when none of them gave a sitemap, and after them. Relative links on index and product pages (`links`,
`linked_files`) resolve against the document's first `<base href>`, itself resolved against the page URL, when that
gives an http(s) URL, else against the page URL (T-Motor's category pages declare the site root and link
`product/<slug>.html`). Category and MPN come from product type, title, URL slug or file name through the adapter;
a record without both is held, never guessed. An accessory or a complete aircraft names no category (KDE's shaft
and bearing kits, propeller adapters and programming adapter; SpeedyBee's drones, ducts, cables and spare arms), so
its record is held. Linked files on a product page are filed with the parent's category and MPN so their fields
land on the same component id.

Cadence (`frontier.CADENCE_DAYS`): sitemaps weekly; category and index pages monthly; spec pages, PDFs, images and
`.dat` monthly, re-parsed only when the content hash changes; bench databases quarterly; listings for parts in
any saved build daily (`hot_component_ids` from the builds table), every other sourced part weekly; FX daily;
captures kept forever. A 404 or 410 marks a record `gone`; a block stops the source for the run; a parse failure
is reported and the capture kept.

`jobs.discover(source)` fills the frontier from the adapter's seeds; `jobs.refresh_specs(source)` takes due
records through the HTTP fetcher or, for a `browser` route, the rendered DOM, calls `adapter.parse_specs`
(`parse_many` for index pages), copies the row's terms, cost and robots onto the candidate's source and writes
`catalog_data/candidates/<source>_<timestamp>.json`. An adapter whose pages publish their tables as pictures
defines `table_images(html, url)`: the pictures are fetched through the same fetcher (their host is one of the
adapter's `file_hosts`, with its own register row), saved, and handed to `parse_specs(..., images=paths)`, which
reads them through the gated transcriber (docs/SOURCES.md `anthropic_api`); with the gate closed the record is
held and the run report says so (`held`, the reason).

## Listings

`ListingCandidate` per variant: store, url, title, brand, sku, barcode, mpn, price, currency, availability,
variant, units, units_inferred, category, rating, review_count, retrieved_at, method. Extraction order: JSON-LD
Product / Offer / AggregateRating; platform JSON; adapter selectors; Open Graph. One listing per variant; `units`
from patterns in the title and options (`4 pcs`, `set of 4`, `3 pairs`, `2 CW + 2 CCW`, `x2`, `4-pack`, `qty 10`,
word numbers), else 1.

Matching (`listings/match.py`): identifier (barcode equals the component's GTIN, or the SKU is in `sku_aliases`)
1.00; normalised brand + MPN 0.95; MPN in the title with the variant resolved 0.90, unresolved 0.85; a
contradicting category, brand or variant KV excludes. Attach at ≥ 0.85 with the runner-up below 0.85; otherwise
`listings_unmatched.jsonl` with the candidates and why. `match_method` and `match_score` go on the listing.

Currency: ECB daily reference rates (EUR-based cross rates; `fx_rate`, `fx_date`, `fx_source`; a table older than
five days is used and noted; a missing currency leaves the listing in `listings_unpriced.jsonl`). Shipping from
the store's rule (flat, free above a threshold, per item) with its policy URL, else `None` with the reason.
Files under `catalog_data/listings/`: `listings_history.jsonl`, `listings_latest.jsonl` (what the engine loads),
`listings_unmatched.jsonl`, `listings_unpriced.jsonl`, `listings_gone.jsonl`. A listing a refreshed store did not
show for two cycles is `stale` and leaves the best price; a 404 or 410 sets it out of stock with quantity 0.

## Operating on the KRC machine

Chrome or Chromium installed (`CHROME_BINARY`); `UC_PROFILE_DIR` created by one headed `python -m
rotorforge_scrape.cli browser` run where the operator logs in to the membership sources; the window set; the
timers (docs/SERVICE.md) run `discover`, `specs`, `listings` and `fx`; `python -m rotorforge_scrape.cli status`
before and after each night. On a block: read the evidence under `catalog_data/raw/<host>/`, decide API, paid
route or wait, record the decision on the register row, never retry blindly; a blocked frontier record stays
blocked until a human clears it. Captures, frontier, candidates and listings live in `catalog_data/` and reach
the server by rsync or `POST /api/ingest/candidates`.

## Gated sources (`gated/`)

A source is gated only when its publisher demands money, an API key or a reviewed registration. `REGISTRY`
holds per source the plan, the environment variables that open the gate, the owner's steps and the items that
wait; `python -m rotorforge_scrape.gated status` shows which gates are open on this machine, `steps <key>`
prints one source's to-do list; a closed gate refuses with that list (`GatedSourceError`). The sources, their
prices and the owner's actions are in docs/SOURCES.md and docs/TODO.md. Secrets go in `.env` on the KRC
machine; `.env.example` lists every variable by name and a test keeps it complete.
