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
| robots.txt | honoured per RFC 9309 (the groups for our product token, else the `*` groups, combined when a file splits them, keeping the longest `Crawl-delay`; longest match, `Allow` wins ties; `*` matches any character, a decoded newline included, a final `$` only the very end). A URL is allowed only when every reading of its path is, for the URL as written and as requests sends it: as the request names it (non-ASCII percent-encoded, only unreserved escapes decoded) and decoded, each with its dot segments kept and resolved and with runs of `/` merged, as nginx serves a path. A 2xx body is the file; a 404 or 410 means there is none; a 5xx or a read with no response refuses the host until the next read (section 2.3.1.4); a 401, 403 or 429 is a block. An exception is the owner's `robots_override` on the row. |
| Redirects | a redirect is a new request: its target, as the session will send it, passes the register row, robots.txt or the row's override and its own host's pacing turn before it is requested, on HTTP and in the browser; a refused target is never requested. A URL with user info, one requests would send to another host than the checks read, or one it cannot send is never requested. |
| Terms | `permits` and `silent`: read at the robots pacing inside the daily budget, nobody asked. `prohibits_automation`: API or paid route, or an owner override. `unknown`: no bulk fetch until read. `api_only`: the API. |
| Blocks | 403, CAPTCHA or JavaScript challenge: stop the host, keep the body or a screenshot as evidence, mark `blocked`, report. No CAPTCHA services, no proxy pools. A page that is only a JavaScript shell marks that one record `blocked` for the browser route and the run goes on; the detector always reads the whole body. |
| Verbatim | every fetched body under `catalog_data/raw/<host>/<sha256>.<ext>` with `index.jsonl` (url, sha, time, status, content type, caching headers, screenshot, the route the request went out on, `http` or `browser`, and the User-Agent it carried: Rotorforge's own on HTTP, the browser's `navigator.userAgent` on the browser route; older lines without the two load with neither); parsers run on captures. The raw directory's root holds no capture: provenance verification reads a file only under its host's directory. |
| Matching | identifier or brand + MPN with variant agreement only; ambiguity leaves a listing unattached and logged. |
| Units | one unit unless the title or option text states a count; no per-category defaults. |
| Tests | `tests_scrape/` on saved fixtures; the conftest blocks sockets and clears every gated variable; `--live` lifts it for the three live tests. |

## Package

```
settings.py    ScrapeSettings.from_env(): RAW_DIR, FRONTIER_DIR, LISTINGS_DIR, FX_DIR, CANDIDATES_DIR, STATUS_DIR, CATALOG_DIR,
               DATABASE_URL (hot parts), ACCESS_REGISTER, UC_PROFILE_DIR, CHROME_BINARY, UC_HEADLESS, SCRAPE_CONTACT,
               SCRAPE_WINDOW (22-06), FX_SOURCE (ecb), SCRAPE_BUDGET_MANUFACTURER / _STORE / _DATABASE,
               SCRAPE_MAX_NETWORK_FAILURES (5); delays, backoff, user agent
access.py      Register: the engine's register as the fetch run sees it: check(url), cost_flag, paid_rows, robots_override, require_row_for_paid
robots.py      Robots (RFC 9309 matcher on every reading of the path, for the URL as written and as requests sends it),
               RobotsCache (24 h; on disk under catalog_data/raw/<host>/ as robots.txt and robots.status.json: the read's
               status, error and body sha256)
pacing.py      Pacer: per-host lock, jittered delay never shorter than Crawl-delay, backoff 1 / 4 / 16 min then a 24 h pause,
               daily budget per host class, block on 403 or challenge, requests in a row without a response counted per host
               and the host paused for the run at SCRAPE_MAX_NETWORK_FAILURES; injectable clock and sleep
http.py        HttpFetcher: register, robots, pacing, each redirect followed through the same checks on its own session
               (`FetcherSession`, requests' limit of 30 hops), conditional GET (ETag, If-Modified-Since), one retry when no
               response comes back then NetworkError, RequestFailed for any other request error (logged, never retried),
               block detection, capture; redirect_refusal; fetch_and_ingest (one URL to one candidate through the engine's
               parsers)
browser.py     UCSession (persistent profile, version from the binary, network prediction off; NavigationGuard and PopupGuard
               hold every navigation of a page for the checks), SeleniumBaseSession fallback, FakeBrowser, detect_block
capture.py     CaptureStore (dedupe by sha256; each index line names the route and the user agent; as_raw_capture for the engine)
frontier.py    Frontier: JSON lines per source; kinds sitemap | category | product | pdf | image | json | dat | database | listing | fx;
               statuses discovered | fetched | blocked | gone; next_due from the cadence table or the failure backoff, which a
               record waits out even before its first fetch; meta (title, type, handle, sku, category, mpn; on a linked
               file the page's name for the part and `named_from`, the note of the page whose markup named it)
discovery.py   parse_sitemap (index, gzip), discover_sitemaps, file_urls, paginate (browser pagination), links, linked_files,
               document_base (the `<base href>` relative links resolve against)
platforms.py   detect (shopify | woocommerce | magento | docs | custom), shopify_products, woocommerce_products, jsonld, opengraph
adapters/      SourceAdapter + REGISTRY: name, hosts, publisher, kind (pacing class), platform, route, seeds, product_url_patterns,
               brand, mpn_of, category_of, name_from_page, pager, spec_url (where a page's specification is served: the page URL or
               GitBook's `<path>.md`), parse_specs, status built | placeholder | gated, note
  manufacturers/   kde, tmotor, tmotor_uav (table pictures, `table_images` hook), apc, hqprop, cnhl, speedybee, iflight, emax, runcam, siyi, tbs, radiolink, tarot, cubepilot, isdt, happymodel, jumper, lumenier, benewake, orqa, matek, holybro (Markdown route: `llms.txt` and `<path>.md`) (built); caddx, betafpv, radiomaster, flywoo, toolkitrc, skyzone (placeholders, terms prohibit); hdzero, nvidia (placeholders, terms prohibit); arducam, frsky (placeholders, robots.txt disallows every page); raspberrypi, foxtech (placeholders, a Cloudflare challenge to the client); the placeholders of docs/SOURCES.md
  databases/       ardupilot, px4, betaflight (built; a board page gives what `board_page_facts` reads plus mass and
                   dimensions, the generic parser's other readings left out with their statements in unmapped), uiuc, mqtb
                   (built); ecalc (gated)
  stores/          shopify.py (ShopifyStore; `category_rule` for a manufacturer's own store), kde_store (live; names listings by the KDE
                   adapter's rule, so a listing agrees with its part); the gated and placeholder stores of docs/SOURCES.md; amazon, aliexpress (API routes)
listings/      extract.py (JSON-LD, platform JSON, selectors, Open Graph), variants.py (units from text, variant fields),
               match.py, fx.py (ECB), shipping.py, writer.py (history, latest, stale, gone, unmatched, unpriced)
jobs.py        runtime(), discover(source), refresh_specs(source), reparse(source), rename(source), refresh_listings(store, dry_run, force), refresh_fx,
               hot_component_ids
status.py      status() and render(): per source frontier, captures, due, blocked; candidates; listings; fx; paid sources; gated; refused hosts
cli.py         python -m rotorforge_scrape.cli discover | specs | reparse | rename | fetch | listings | fx | match | status | robots | sources |
               browser | verify; --dry-run
verify.py      provenance re-verification: every sourced field against its source, offline (the saved capture re-parsed) or
               online (read again on its own route); one report per run
gated/         ecalc (reader on the browser interface; calculator driver `run_calculation` for the calculator check), anthropic_api (image tables), amazon (Keepa), aliexpress; status and steps commands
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
| `licence` | `commercial_ok`, `private_use`, `unknown`; `commercial_ok` only with the publisher's saved grant on record (below); private-use sources leave the public view |

A row reads `commercial_ok` only when its terms do not prohibit automation and its grant is on record. `GRANT_EVIDENCE` in
`tests_scrape/test_adapters.py` holds one entry per such row: the passage the note quotes, the committed excerpt of a capture of
the row's own host that holds it (named by its line in `tests_scrape/fixtures/README.md`), the note as it was read, and the words
the link's parent element holds beside it, which the note also quotes. The check reads no word for or against a grant. A passage
is a grant only when it reads whole as an HTML licence link (`rel="license"`, the licence of the page's main content) to CC BY,
CC BY-SA or CC0 by the licence's own URL, with the badge's alt text at most. In the excerpt the link stands as quoted, outside any
comment, and every licence link on the page holds nothing but its licence and names the same one. Anything else leaves the grant
in doubt: the answer is no grant, with the passage quoted, and the row reads `unknown`. The licence is read from the publisher's
own text; nobody is asked. ardupilot.org reads `commercial_ok` (CC BY-SA 3.0, linked from every saved page's footer). ecalc.ch and
nvidia.com read `private_use`. Every other row reads `unknown`.

A source takes its row's licence when a catalogue registers it: at promote, at the ingest upload, and when the service merges its
database sources at startup. A row that reads `unknown`, or no row, gives `unknown`; a source filed as `private_use` keeps it.
KRC's own measurement keeps its filed licence only at a file URL that names no host (`file:///<path>`, as `ingest measured` writes
it). A candidates file keeps the licence each source was filed with. An adapter or a gated source declares its own row's licence,
or `unknown` when it names none.

## Pacing

| Setting | Manufacturer and docs sites | Stores | Databases |
|---|---|---|---|
| Concurrency per host | 1 | 1 | 1 |
| Delay between requests | 3 to 8 s | 8 to 20 s | 5 to 10 s or the site's stated limit |
| Daily page budget per host | 500 | 300 | 200 |
| Window on the KRC machine | 22:00 to 06:00 local | same | same |
| Conditional GET | ETag / If-Modified-Since; an unchanged body is not re-parsed | same | same |
| 429 / 503 | backoff 1, 4, 16 min, then pause the host 24 h | same | same |
| No response (refused, dropped, reset, timed out) | one retry after the host's delay; then that record fails on the frontier backoff and the run goes on; `SCRAPE_MAX_NETWORK_FAILURES` (5) in a row pause the host for the rest of the run, named under `paused_hosts` | same | same |
| A request that fails otherwise (requests' ContentDecodingError, InvalidURL and any other RequestException) | logged `request failed` with requests' own words, raised as `RequestFailed`; no retry, no count against the host; the record fails on the frontier backoff and the run goes on | same | same |
| 403 / CAPTCHA / challenge | stop the host, evidence saved, `blocked`, report; no retry that day | same | same |
| User agent | `Rotorforge/<version> (+contact email; catalogue research)`; the browser's own under UC | same | same |

`Crawl-delay` overrides the delay when longer. A host that is both a manufacturer site and a store is paced as a
store. The budget spreads a big site over nights; it is not a cap on the catalogue. A host is the URL's host name
in lower case, never its user info or port, for robots.txt, pacing, budgets, backoff, blocks, the register and the
capture store.

## Redirects

`HttpFetcher.fetch` never lets the session follow a redirect, the retry included, and follows a 301, 302, 303, 307
or 308 itself. The target, resolved against the URL that answered and prepared as the session sends it, passes
`HttpFetcher.gate` before it is requested: the register row, robots.txt or the row's `robots_override`, and a
pacing turn of its own host. A refusal keeps its class (`AccessDenied`, `RobotsDisallowed`, a `PacingError` naming
its host), names the chain and requests nothing more; a chain past 30 hops, a Location that is not http(s) or
cannot be read raises `RedirectError`. Each response is counted by the pacer of the host that gave it, and a block
stops the host that served it. A server never supplies Rotorforge's own header names (`x-final-url`,
`x-redirect-chain`, `x-rotorforge-blocked`, `x-rotorforge-route`); the capture is filed under the URL asked with the
final URL and the chain, and `FetchResult` carries the register row of the host that served the body. robots.txt
itself is read following redirects, as RFC 9309 asks.

A redirected body is the asked publisher's only when the request ended on the host asked, on a host under the same
register row, or on one of the adapter's hosts and file hosts or a subdomain of one at a dot boundary. Such a record
names the URL that served it as its source, notes the URL asked and takes the served host's row; its links and
pictures resolve against the URL that served it. Any other body is saved as it came and attributed to nobody: the
spec refresh and reparse hold the record and file nothing it links, the one-URL paths refuse it (`ForeignBody`),
discovery files nothing from it and a store catalogue gives no listing.

Known limits: no reading covers a server that decodes twice (`%252e`), Tomcat's `..;` path parameters, a backslash
as a path separator (IIS) or full-width dots; robots.txt is read once per host name, not per scheme and port.

## Browser sessions

One persistent profile per machine (`UC_PROFILE_DIR`) holds cookies and logins; headed once for a login or a
challenge, headless for the night runs. `UCSession.get(url, wait_for)` waits for a selector or a settled
document, scrolls, returns the DOM with a screenshot and the document's HTTP status (Navigation Timing
`responseStatus`), raises `Blocked` on a 401, 403 or 429 or a challenge. `jobs.browser_fetch` runs the register and
robots.txt checks, starts the session, then takes the host's pacing turn, so with no Chrome to drive (`NoBrowser`)
nothing is requested or paced. It records the response with the pacer (a 429 or 503 backs the host off) and in the
log before anything is saved; a 404 or 410 is gone and any error status returns without a capture, as on HTTP; a
page that cannot tell its status is not kept (`RequestFailed`, no host charged). `detect_block` is two-tier:
challenge-platform markers anywhere; the words CAPTCHA, access denied, verify you are human, unusual traffic only
in the title or on a page under 200 visible words (a page with text of its own, 15 visible words or more, is read in its visible text and its markup outside inline script bodies, so a site runtime that names `captcha` in its code is not a challenge; a near-empty page is read whole); a CAPTCHA vendor's script or widget (reCAPTCHA, hCaptcha, Cloudflare Turnstile); an empty JavaScript shell. On Python 3.12+ the driver needs
`setuptools`; a snap Chromium needs its profile under `~/snap/chromium/common/`; the driver version comes from
`CHROME_BINARY --version`. Not for Amazon, not for a `prohibits_automation` host without an override, not for a
host that challenged the HTTP client.

The browser follows redirects, refreshes and scripts by itself, so `UCSession.get(url, gate=)` holds every document
request of the page on its DevTools Fetch domain (`NavigationGuard`) until the page is left for about:blank. The
first main-frame request for `url` goes on; every other main-frame one (a redirect, a form's submission, a refresh, a
script) goes on only once `HttpFetcher.gate_next` passes it, and a refused one is failed unsent. A frame's document is
never requested (the capture is the main document's DOM); a request whose Sec-Purpose is prefetch or prerender is
failed, the page's own fetch and XHR go on. The guard takes the page's requests off service workers first, the
sessions start Chrome with network prediction off, and `PopupGuard` closes every page the guarded page opens, holding
a `<link rel=prerender>` at the browser's own Fetch domain. A page is kept only when it is the same document at the
same origin before and after its DOM, title and screenshot are read and the guard let no main-frame navigation
through in between; a page whose own script rewrites its address keeps it. Without the page's DevTools the session
requests nothing. A page's own subresources (fetch, XHR, images) are not gated (SCR-061).

## Discovery and the frontier

Sitemaps (index and gzip), platform JSON (Shopify `products.json` with variants, WooCommerce Store API), index
pages (product links and linked `.pdf` / `.dat` files filed with the index as parent), browser pagination through
the adapter's pager. A sitemap walk reads the adapter's sitemap seed and the `Sitemap:` lines of robots.txt, then
every child of their indexes; `&amp;` in a `<loc>` is the XML escape of `&`, so children that share one path
(BigCommerce `xmlsitemap.php?type=products&page=1`) are distinct URLs. The conventional `/sitemap.xml` is asked
only when none of them gave a sitemap, and after them. Relative links on index and product pages (`links`,
`linked_files`) resolve against the document's first `<base href>`, itself resolved against the page URL, when that
gives an http(s) URL, else against the page URL (T-Motor's category pages declare the site root and link
`product/<slug>.html`). A URL discovery could not read (a seed, a child sitemap, a `products.json` page) is
reported with the reason: the type and message of the refusal, block, network error or failed request, or the HTTP
status. A child sitemap that answers 404 or 410 is not an error. A `products.json` page that answers with no
products list (an HTML page, a bare list, a null list, a list holding anything but product objects) is the line
`<url>: not a products.json page (<type>: <message>)`; that walk stops there, the products of the pages before it
stay filed, and `cli discover` exits 2. The listings walk of a store stops on such a page the same way.

An index printed over several pages is read page after page while the adapter's `pager` names a page not yet read in the run (the miniquadtestbench motors index, ten tests a page). A product page also files the pages that hold its data where the adapter names them (`linked_pages`: a miniquadtestbench test page's full results page); the next refresh reads them. Discovery keeps what an earlier discovery knew wherever a new one states nothing, except for an adapter whose parser reads the frontier meta (`reads_frontier_meta`, UIUC): there each discovery's reading of an entry replaces the last one key by key, None included, so a record never keeps a size line its page has dropped. Category and MPN come from product type, title, tags, URL path or file name through the adapter. A category rule reads only a URL's words (`SourceAdapter.url_text`): its path, plus the handle an adapter reads off the query (EMAX's `?motor=<slug>`, Matek's `?portfolio=<slug>`), never the scheme, the host, the rest of the query or the fragment, so `motor` in store.tmotor.com and `prop` in hqprop.com name no part; a T-Motor store page whose path names none is named from its page (the JSON-LD Product name). Every adapter rule that reads a URL itself reads the same words. The slug `mpn_of` reads is the URL's handle (`handle_from_url`): the last path segment without the query, the fragment or a trailing slash, so `/products/<h>?variant=1` names `<h>`; EMAX's directory pages (`?motor=<slug>`) and Matek's portfolio pages (`?portfolio=<slug>`) name the product in the query and take the handle from there. A URL keeps its query on the frontier (it names the page on those sites) and never its fragment; a link that is only a fragment is not followed, and a datasheet linked at a page (`sheet.pdf#page=3`) is filed as the file. A fetched product page
whose frontier entry lacks one is named from the page: `name_from_page` reads the JSON-LD Product (name, sku, mpn,
brand, category), `og:title`, `<title>` and the first `<h1>` through the same `category_of` and `mpn_of`, fills
only what the entry lacks, and the candidate's notes name the page field behind each value: the field from which
the adapter's rule makes the value by itself (SpeedyBee's MPN comes from the URL slug, though the title holds the
same words), or the fields the value needs, together. A JSON-LD brand that is not the adapter's `brand` holds the
page with that reason. CNHL's pages carry the Shopify vendor as their brand: a product line ("Pizza Series"), the
long company name ("ChinaHobbyLine") or a category as often as "CNHL", so a CNHL record is named by `products.json`
or by a person. A record nothing names is held, never guessed. An accessory or a complete aircraft names no
category (KDE's shaft and bearing kits, propeller adapters and programming adapter; SpeedyBee's drones, ducts,
cables and spare arms), so its record is held. Linked files on a named product page are filed with the part's
category and MPN so their fields land on the same component id; when the page's markup named the part, the file's
candidate carries the same note with the page's URL. A held page files its links without a name.

An adapter's own index reader (`index_entries`) includes a GitBook site's `llms.txt`. A record without category
and MPN, or whose frontier entry carries `held`, is fetched and saved, then held with the reason. An index
reader's holds are its statement on each reading: a hold its latest reading no longer gives is lifted at the next
discovery. Holybro holds the pages of a section without a category (radios, kits, carrier boards, root pages) and
of a part whose pages document several products (CAT-046). An entry or linked file whose names change (category,
MPN, title, list, hold, variants) loses its ETag and Last-Modified and is due at once, so its next fetch is
unconditional and read under the new names; the discover and specs reports count these under `renamed`. Linked
files are filed after the page is parsed, under the names of the page's records: a named page passes its name
(and the naming note when its markup named the part); a page that gave one record per variant passes its
variants and the file is read once per variant (`fetch.for_variants`); a page the adapter may split into several
records (`parse_many`) that was not parsed files them held; a page its frontier entry holds passes that hold with
its entry's name; a page nothing names files them without a name, and a name another page gave them stays. On a
Markdown page its Markdown link targets are read too (`linked_files(markdown=True)`, resolved against the page URL,
without the fragment); never on an HTML page. Data pages (`linked_pages`) are filed the same way.

Cadence (`frontier.CADENCE_DAYS`): sitemaps weekly; category and index pages monthly; spec pages, PDFs, images and
`.dat` monthly, re-parsed only when the content hash changes; bench databases quarterly; listings for parts in
any saved build daily (`hot_component_ids` from the builds table), every other sourced part weekly; FX daily;
captures kept forever. A 404 or 410 marks a record `gone`; a block stops the source for the run; a parse failure
is reported and the capture kept. A record that failed (a refusal, another error status, no response) is due
again 24 h times its failure count later, also before its first fetch, as in the `crawl_frontier` table.

`jobs.discover(source)` fills the frontier from the adapter's seeds; `jobs.refresh_specs(source)` takes due
records through the HTTP fetcher or, for a `browser` route, the rendered DOM, calls `adapter.parse_specs`
(`parse_many` for index pages), copies the row's terms, cost and robots onto the candidate's source and writes
`catalog_data/candidates/<source>_<timestamp>.json`. An adapter whose pages publish their tables as pictures
defines `table_images(html, url)`: the pictures are fetched through the same fetcher (their host is one of the
adapter's `file_hosts`, with its own register row), saved, and handed to `parse_specs(..., images=paths)`, which
reads them through the gated transcriber (docs/SOURCES.md `anthropic_api`); with the gate closed the record is
held and the run report says so (`held`, the reason). When no browser session can be started (`NoBrowser`), every
browser-route record stays due at once for the next run (`left_due`), none is failed, the session is not tried again
in the run and `no_browser` names why. A request that gets no response, or fails otherwise (`RequestFailed`), fails
that record and the run goes on; a host that fails `SCRAPE_MAX_NETWORK_FAILURES` times in a row sits out the rest of the run, its
records stay due (`left_due`) and the report names it under `paused_hosts`. An exception in an adapter's
`name_from_page` or `table_images` holds that record and is listed under `errors`. The frontier and the
candidates read so far are saved however the run ends. `jobs.refresh_listings` keeps the listings of a store
catalogue read in part, judges none of them stale and leaves the store's seed on the failure backoff.

`jobs.reparse(source)` runs the adapter's parser again over the newest usable capture (never the evidence of a
block) of every product, PDF, `.dat` and JSON record in the source's frontier, so a parser fix reaches the
catalogue without a refetch. It reads a product page's capture at the adapter's `spec_url`, as `refresh_specs`
fetches it, applies the entry's hold, reads a linked file once per variant, names the parts as `refresh_specs`
does, applies the register rows as they stand (of the URL asked and of the host that served a redirected body,
holding a body another publisher's host served),
writes `<source>_<timestamp>_reparse.json`, makes no request and leaves the frontier unchanged. A page whose
adapter names table pictures is held: each picture costs a paid transcription request, which only `refresh_specs`
makes. `--dry-run` lists what would be parsed. It runs by hand after a parser fix (`cli reparse --source`,
`scripts/jobs.py reparse`), never on a timer.

`jobs.rename(source)` names the source's frontier entries again under the adapter's current category rules, with no request: an
entry its rules named takes the category they give now (none drops it), the files a renamed page names follow it, and each renamed
entry is due at once; entries named from a page's markup, held entries and those a `products.json` tag decided are left. It runs once
after a naming rule changed (`cli rename --source`, `--dry-run` lists the changes), then `reparse`.

## Provenance re-verification

`python -m rotorforge_scrape.cli verify [--catalogue DIR|FILE] [--source S] [--online] [--reports-dir DIR] [--dry-run]`
checks every sourced field of a catalogue (default `CATALOG_DIR`, or a candidates file) against the source its
provenance names. Offline, the default, it makes no request: a field's source URL and read date lead to one capture,
the one a candidates record names by sha256, else the store's capture of that URL on the read date (the day's newest),
else the newest before it (the note says so); a block's evidence or an answer of 400 or above is never a capture. The
capture is re-parsed as `jobs.reparse` parses it: the frontier entry, register row and hold as they stand, table
pictures held and never transcribed.

| Verdict | Meaning |
|---|---|
| `verified` | equal (numbers as floats, no tolerance) |
| `different` | the stored and re-read values, both kept |
| `absent` | the re-parse does not give the field; never a pass |
| `no_capture` | no capture of the source |
| `not_reparsed` | a gate stopped the re-parse, or the parser held, failed or gave no record of the part; the reason is kept |
| `unknown_source` | the provenance names no known source |
| `not_a_field` | the provenance names a field the component's category does not carry (an ESC current read on an AIO flight controller's page); nothing of it is served, so nothing differs; the value read is kept |

A record read from a structured feed (APC's store feed) is re-read from its saved feed page through the adapter's feed reader, every product of the page at once. Thrust tables are compared per source as multisets of tables. A calculator readout and a computed field are checked
through their inputs (`no_inputs`, `input_not_verified`). A redirected record's capture is found by the URL that served it, and re-parsed with the frontier entry of the URL
asked. Online (`--online`, a KRC machine) reads each source URL once
on its own route through the register, robots and pacing (a Shopify store's `products.json` first, the browser for a
browser-route page, else `HttpFetcher` conditional on the stored ETag and Last-Modified), saves the body and compares
again: a 404 or 410 is `gone`; a 403, CAPTCHA or challenge is `blocked` and stops the host; a shell, a refusal, a missing
response or an error status is `not_reread` with the reason, on the browser route as on HTTP. Each run writes
`<reports>/provenance_<date>_<catalogue>_<digest>[_<source>][_online].json` (default `STATUS_DIR`) with the counts in all
and per source, every field that did not verify with its capture and reason, and online the requests, captures saved,
blocked and paused hosts and gone URLs. Exit codes: 0 all verified; 1 a field did not; 2 a block, a paused host or no
browser; 3 no catalogue or field.

## Listings

`ListingCandidate` per variant: store, url, title, brand, sku, barcode, mpn, price, currency, availability,
variant, units, units_inferred, category, rating, review_count, retrieved_at, method. Extraction order: JSON-LD
Product / Offer / AggregateRating; platform JSON; adapter selectors; Open Graph. One listing per variant; `units`
from patterns in the title and options (`4 pcs`, `set of 4`, `3 pairs`, `2 CW + 2 CCW`, `2CCW+2CW`, `x2`, `4-pack`,
`qty 10`, word numbers), else 1; a size (`24.5" x 8.1`, `5x4.3x3`) and a part bundled with the listing (`& 2x
KDE-TPAHL-ML`) are set apart first and state no count, and `4PCS/Pair` is one pair (2), the pieces being what the pair
is made of. A propeller listing counts the matched part's packs
(`listing_packs`): no count, or the pack's own count (`(CW/CCW Pair)` of a pair), is one pack, a whole multiple is that
many packs, any other count goes to `listings_unpriced.jsonl` with both numbers.

Matching (`listings/match.py`): identifier (barcode equals the component's GTIN, or the SKU is in `sku_aliases`)
1.00; normalised brand + MPN 0.95, where the MPN is the store's own part-number field or a SKU equal to it (a SKU that
only contains it names another part); MPN in the title with the variant resolved 0.90, unresolved 0.85, counted only as
a whole code, never inside a longer code or number (`8X10E` is not in `8x10EP`, `475X4` not in `4.75x4.5EC`: such a hit
scores 0.80 and neither attaches nor stands as runner-up), a size printed with a star or a times sign read as the size
(`G26*8.5` names `G26X8.5`); a contradicting category, brand or variant KV excludes.
The part's own page (`own_pages`, `page_key`): the store's product pages each part's fields cite as their source. A part
read from one page of the store is excluded on every other page of it (a combo's page names its motor, a stack's page
its flight controller, the 4PCS page of separated blades the one-piece propeller of the same size); a page's only
listing, with no variant, attaches to the only part read from that page at 1.00 (`own_page`), whatever its title prints
(`P21*6.3` on the page of the part `21X6.3`). Two spellings of a page are one: `www.`, the scheme, a trailing slash and
Shopify's `variant` parameter aside. A part with no page on the store is matched by its words alone.
Attach at ≥ 0.85 with the runner-up below 0.85, or when the best is an identifier or the part's own page and the
runner-up only the title, or when the best is the store's own part number and the runner-up a part whose shorter code
the title holds as part of that number (`B14X10E` in the listing of `B14X10E-T`); otherwise `listings_unmatched.jsonl`
with the candidates and why. `match_method` and `match_score` go on the listing.
A store whose platform field is no brand names the brand itself (`brand_rule`): CNHL's vendor field holds its series,
so its listings are CNHL's unless the title opens with a maker it resells; APC's Store API names none, and its store
sells APC's own parts, so every listing is APC's and no other maker's part of the same code (T-Motor's `12X4`) rivals it.

Stores: `kde_store` (Shopify `products.json`, live). `apc_store` (WooCommerce Store API), `cnhl_store` (Shopify
`products.json`, US-warehouse variants only) and `lumenier_store` (product pages, JSON-LD offer) ship from the US;
`tmotor_store` and `iflight_store` (product pages) ship from China, T-Motor's every page stating free international
express from USD 200 and iFlight's being its United States storefront. None has a live route yet (no seeds); each names the maker adapter's naming rule (`mpn_rule`) and `capture_hosts`, the
host directories where the spec readers save its pages. `python -m rotorforge_scrape.cli listings --saved [--store
<name>]` (`jobs.listings_from_captures`) reads the newest saved capture of each store page there, matches and prices it
as the live route does, and writes it through the same writer: no request, each listing dated by its capture, a capture
whose register row refuses since giving none, no store judged stale. A store that only reads saved pages leaves its
host's pacing class to the adapters that request it.

Withdrawal: a run names the pages it read (`reread`). A row of `listings_latest.jsonl` on one of those pages that the
run did not write again is withdrawn: the page no longer gives that listing for that part (the matching rule refuses it
now, or the page sells something else). The row leaves the file; the report counts it. The catalogue follows with
`ingest.cli listings --whole`, which takes the lines as every current listing and drops the others with their history.

Currency: ECB daily reference rates (EUR-based cross rates; `fx_rate`, `fx_date`, `fx_source`; a table older than
five days is used and noted; a missing currency leaves the listing in `listings_unpriced.jsonl`). Shipping from
the store's rule (flat, free above a threshold, per item) with its policy URL, else `None` with the reason.
Files under `catalog_data/listings/`: `listings_history.jsonl`, `listings_latest.jsonl` (what the engine loads),
`listings_unmatched.jsonl`, `listings_unpriced.jsonl`, `listings_gone.jsonl`. A listing a refreshed store did not
show for two cycles is `stale` and leaves the best price; a 404 or 410 sets it out of stock with quantity 0.

## Operating on the KRC machine

Chrome or Chromium installed (`CHROME_BINARY`); `UC_PROFILE_DIR` created by one headed `python -m
rotorforge_scrape.cli browser` run where the operator logs in to the membership sources (behind the same checks:
`--url` passes the register, robots.txt and pacing first, each page opened waits for its host's turn, a refused one is
not loaded, and the command exits 2 on a refusal); the window set; the
timers (docs/SERVICE.md) run `discover`, `specs`, `listings` and `fx`; `python -m rotorforge_scrape.cli status`
before and after each night. Every job prints its report, never a traceback for a refusal, a block or a missing
response. The CLI exits 2 when discovery could not read a URL, when `specs` met a block, when a host sat out the
run or when no browser could be started, and 3 when nothing could run; `scripts/jobs.py` exits 1 when any report lists an error, a block, a paused host or no browser, so the timer shows
as failed and the report is read. On a block: read the evidence under `catalog_data/raw/<host>/`, decide API, paid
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

The eCalc reader (`gated/ecalc.py`) runs only on a targeted list, the keys of the catalogue's own manufacturer motors
(`targets_from_candidates(catalog_data/candidates)`); a manufacturer no target names is never opened. It logs in
headless with the credentials in `.env`, and its session stays on eCalc's hosts: a navigation to any other host is
refused before the fetcher's checks, so the credentials go nowhere else. The calculator check drives xcopterCalc in
the same session, one calculation per turn of the database pacing (5 to 10 s, 200 a day), each result saved as
numbers. Promote joins eCalc records to the maker's motors they match and never promotes one alone; eCalc figures are
private use, and `Catalogue.public_view()` drops every component carrying them.

The picture route (`catalog/ingest/image_table.py`, through `anthropic_api`) is enabled for a publisher only after a
validation run shows at least 98 % of cells within 2 % of parsed tables (`python -m rotorforge_scrape.gated
validate-images`): tables pair on the propeller and a voltage within 10 %, points on the throttle, and a picture of
another propeller or voltage is a pairing error, listed and not scored. T-Motor's uav-en check is open (CAT-012):
seven pictures are saved under `catalog_data/raw/images/`, only one has a parsed table to compare against, and the
run needs three or more pairs. Pictures are fetched behind their page's register row and pacing (the adapter hook
`table_images`); their records carry derivation `extracted_image`, and a reparse holds such a page rather than pay for
its pictures again.
