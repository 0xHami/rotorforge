# tests_scrape/fixtures — saved pages the acquisition tests run on

No test in `tests_scrape` opens the network (SCR-033). Everything here was fetched once, politely, through the
acquisition layer itself (register → robots → pacing → capture) or, where the row says so, by a single plain GET at
the same pacing with the Rotorforge user agent, from hosts whose register row permits it, and is kept as an
**excerpt**, not a whole page, unless the file is small and structural (robots.txt, a sitemap index, a three-product
`products.json`). Synthetic pages (challenge interstitials, JSON-LD shop pages, WooCommerce JSON) are
built inside the tests; nothing synthetic is ever copied into `catalog_data/`.

| Path | Fetched | How | What it is for |
|---|---|---|---|
| `kdedirect.com/robots.txt` | 2026-10-10 | `HttpFetcher.text_no_checks` | Shopify robots: allows `/products.json`, disallows `/cart`; `Sitemap:` line (SCR-003) |
| `kdedirect.com/sitemap.xml` | 2026-10-10 | `HttpFetcher.fetch` | a sitemap **index** (child sitemaps) (SCR-009) |
| `kdedirect.com/products_limit3.json` | 2026-10-10 | `HttpFetcher.fetch` of `/products.json?limit=3`; `body_html` cut to 600 chars, one image kept | Shopify platform JSON: three products (CAN kit, KDE6213XF-108 motor, KDE-125UVC-USA ESC) with variants, SKUs, prices (SCR-010, SCR-019, SCR-021) |
| `kdedirect.com/product_kde6213xf-108_excerpt.html` | 2026-10-10 | undetected-chromedriver on snap Chromium 154 (the SCR-005 smoke run), `<title>` + the seven spec tables + datasheet links | the browser path yields the same specification tables as HTTP; linked PDFs for SCR-018 |
| `apcprop.com/robots.txt` | 2026-10-10 | `text_no_checks` | WordPress robots (`/wp-admin/` only) |
| `apcprop.com/performance-data_excerpt.html` | 2026-10-10 | `HttpFetcher.fetch` of the performance-data page, `<title>` + the `.dat` anchors (20 KB of 223 KB) | index-page discovery of PER2/PER3 `.dat` files (SCR-009, SCR-016) |
| `readymaderc.com/robots.txt` | 2026-10-10 | `text_no_checks` | `Crawl-delay: 1` and a gzip sitemap (SCR-003, SCR-004) |
| `readymaderc.com/sitemap_excerpt.xml` | 2026-10-10 | `HttpFetcher.fetch` of `system/sitemap.xml.gz` (4,440 URLs), first 40 entries kept | a real gzip sitemap with product URLs (SCR-009); the store's first product page answered a CAPTCHA, so no page excerpt exists (docs/SOURCES.md GAT-014) |
| `store.tmotor.com/product_u8ii_pro_excerpt.html` | 2026-10-10 (05–08 round) | engine ingest, spec and test tables only | T-Motor store page the HTML parser reads: 8 fields, 3 thrust tables (SCR-013) |
| `store.tmotor.com/category_excerpt.html` | 2026-10-10 | `HttpFetcher.fetch` of `/categorys/agricultural-uav-motor-p-type`, `<title>` + the product anchors | category-page discovery: `/categorys/product/<slug>.html` and `/product/<slug>.html` links (SCR-013) |
| `ecb.europa.eu/eurofxref-daily.xml` | 2026-10-10 (rates of 2026-10-09) | `jobs.refresh_fx` | the ECB daily rates file, 29 currencies + EUR (SCR-027) |
| `ardupilot.org/robots.txt` | 2026-10-10 | `text_no_checks` | allows everything (`Disallow:` empty) (SCR-003) |
| `ardupilot.org/common-autopilots_excerpt.html` | 2026-10-10 | `HttpFetcher.fetch` via `jobs.runtime()`; `<title>` + the article's `<h2>` headings and board links (16 KB of 81 KB) | ArduPilot index → 171 boards in four sections; `index_entries` / `parse_many` (SCR-016, CAT-017) |
| `ardupilot.org/common-holybro-pixhawk6C_excerpt.html` | 2026-10-10 | `HttpFetcher.fetch`; `<title>` + `itemprop="articleBody"` (9.5 KB of 27 KB) | board page prose: 16 PWM outputs read, UART list and "STM32H7" not countable (SCR-016) |
| `docs.px4.io/robots.txt` | 2026-10-10 | `text_no_checks` | no rules, `Sitemap:` line |
| `docs.px4.io/flight_controller_index_excerpt.html` | 2026-10-10 | `HttpFetcher.fetch`; `<title>` + the 72 sidebar links + `<main>` (16 KB of 1 MB) | PX4 index → 68 links, 62 boards after the non-board slugs (SCR-016, CAT-017) |
| `docs.px4.io/pixhawk6c_excerpt.html` | 2026-10-10 | `HttpFetcher.fetch`; `<title>` + `<main>` without SVG/img (14 KB of 1 MB) | board page: MCU, IMUs, weight, dimensions; the prose mis-reads the adapter drops (SCR-016) |
| `api.github.com/unified-targets_configs_default_excerpt.json` | 2026-10-10 | `HttpFetcher.fetch` of the contents API (api_only row); first 15 entries + HBRO-KAKUTEH7 + MTKS-MATEKH743 + the two non-.config entries, verbatim (20 KB of 434 KB, 19 of 433) | JSON directory listing → `.config` download URLs (SCR-016, CAT-016) |
| `raw.githubusercontent.com/HBRO-KAKUTEH7.config` | 2026-10-10 | `HttpFetcher.fetch`, whole file (3.6 KB) | one unified target → outputs, pins, UARTs, MCU, baro/OSD/blackbox (SCR-016, CAT-016) |
| `m-selig.ae.illinois.edu/propDB_excerpt.html` | 2026-10-10 | `HttpFetcher.fetch` with a temporary register (main rows + the UIUC row, now in the register); scripts dropped (9 KB of 11 KB) | terms evidence (citation request, copyright line), volume and zip links, no data-file links (SCR-016) |
| `m-selig.ae.illinois.edu/propDB-volume-1_excerpt.html` | 2026-11-07 | one plain `requests` GET of `https://m-selig.ae.illinois.edu/props/volume-1/propDB-volume-1.html` (162 KB: 139 propellers, 1,114 data links), user agent `Rotorforge/0.1 (+kohihamed3@gmail.com; catalogue research)`; verbatim lines only: the head and introduction, every brand heading and series line, the first propeller of every series plus `apcsf_9x4.7` and `apc29ff_9x4`, the references and the footer without the analytics script (31 KB) | volume-page discovery: brand, series and size above each `Data` line; static, sweep and geometry links; all nineteen family codes of volume 1 (CAT-030) |
| `m-selig.ae.illinois.edu/apcsf_8x3.8_static_2777rd.txt` | 2026-11-07 | one plain `requests` GET of `https://m-selig.ae.illinois.edu/props/volume-1/data/apcsf_8x3.8_static_2777rd.txt`, six seconds after the page, same user agent; the whole file (387 B, `Last-Modified` 30 May 2015) | the static layout `RPM CT CP`: ct0 / cp0 as the median of 16 points, the spread and the RPM range (CAT-030) |
| `hqprop.com/robots.txt` | 2026-10-10 | `RobotsCache.entry` (`text_no_checks`) | UEESHOP robots: twenty SEO bots barred, `*` group disallows /inc/, /static/, /account/, /tmp/; product pages and sitemap allowed |
| `hqprop.com/sitemap_excerpt.xml` | 2026-10-10 | `HttpFetcher.fetch` of `/sitemap.xml` (379 URLs); every non-product URL, the first 44 product URLs and the Ethix P2 page | sitemap discovery and `is_product_url` on UEESHOP `-p<nnnn>.html` slugs (SCR-014) |
| `hqprop.com/product_ethix-p2_excerpt.html` | 2026-10-10 | `HttpFetcher.fetch`; `<title>`, Product JSON-LD, h1, model-number div, description block | the `<br>`-separated 'Key: value' spec layout the engine does not read (docs/TODO.md item 1); JSON-LD `sku` is a GTIN-13 |
| `chinahobbyline.com/robots.txt` | 2026-10-10 | `RobotsCache.entry` | 2026 Shopify storefront robots (agents.md / UCP preamble); `/products.json` allowed |
| `chinahobbyline.com/products_limit5.json` | 2026-10-10 | `HttpFetcher.fetch` of `/products.json?limit=5`; `body_html` cut to 600 chars, one image, the toy car's 52 variants cut to 2 | Shopify platform JSON: four LiPo packs (warehouse variants, stock-number SKUs) and one RC car (not a part) (SCR-014) |
| `chinahobbyline.com/product_speedy-pizza-2200mah-6s_excerpt.html` | 2026-10-10 | `HttpFetcher.fetch` (1.7 MB page); `<title>`, BreadcrumbList and Product JSON-LD (description cut to 300 chars), the Product Specifications heading and its four tables | battery spec-table parsing: capacity and dims mapped; cell count, C rating, connector, weight unmapped (docs/TODO.md item 2) |
| `speedybee.com/robots.txt` | 2026-10-10 | `RobotsCache.entry` | BigCommerce robots with an AI-crawler group; product pages allowed |
| `speedybee.com/xmlsitemap_index.xml` | 2026-10-10 | `HttpFetcher.fetch` of `/xmlsitemap.php`, verbatim (822 B) | BigCommerce sitemap index (pages, products, categories, brands, news) (SCR-014) |
| `speedybee.com/product_f7-v3-flight-controller_excerpt.html` | 2026-10-10 | `HttpFetcher.fetch`; `<title>`, the spec table, the SKU/availability `<dl>`, the two manual PDF links | FC spec table the parser reads (mcu, imus, uarts, mount_mm, dims, mass_g); linked manuals for SCR-018 |
| `axisflying.com/robots.txt` | 2026-10-10 | `RobotsCache.entry` | UEESHOP robots: /ajax/, /cdn-cgi/, /v-code/ disallowed; Sitemap line |
| `axisflying.com/sitemap_excerpt.xml` | 2026-10-10 | `HttpFetcher.fetch` of the robots-named sitemap (410 URLs); every non-product URL and the first 40 product URLs | sitemap discovery for a placeholder whose product pages need the browser |
| `genstattu.com/robots.txt` | 2026-10-10 | `RobotsCache.entry` | BigCommerce robots; AI-crawler group (Crawl-delay 10) does not name our token |
| `gemfanhobby.com/robots.txt` | 2026-10-10 | `RobotsCache.entry` | `Allow: /` with sitemap.xml and llms.txt; terms unknown (403 to the reader) |
| `grepow.com/robots.txt`, `foxeer.com/robots.txt`, `diatone.us/robots.txt` | 2026-10-10 | `RobotsCache.entry` | the robots verdicts behind the `prohibits_automation` rows (robots.txt is the one file read before the terms verdict) |
| `shop.iflight.com/robots.txt` | 2026-10-10 | `RobotsCache.entry` → `text_no_checks` | OpenCart robots: `Crawl-delay: 10`, search/cart/order-review disallowed, Bytespider banned (SCR-003/004) |
| `shop.iflight.com/sitemap_excerpt.xml` | 2026-10-10 | `HttpFetcher.fetch`; 56 of 1,019 `<url>` blocks kept verbatim with the original `<urlset>` (image: namespace) | flat sitemap shapes: `/<slug>-Pro<id>`, `index.php?route=product/product&product_id=`, `/runcam-manu12/` duplicates, three malformed live entries (SCR-009, SCR-015) |
| `shop.iflight.com/product_xing2-2207_excerpt.html` | 2026-10-10 | `HttpFetcher.fetch` (413 KB page); `<title>`, OpenCart theme link, JSON-LD ProductGroup/Product, the Description and Specifications blocks (`Key: value` `<p>` lines), six cdn.iflight.com `<img>` tags | the parser reads kv / mass / peak current / mount / shaft from `<p>` lines; JSON-LD sku / brand / price / rating; OSS image URLs with query strings for `linked_files` (SCR-018); the unmapped synonyms are docs/TODO.md item 9 |
| `iflight.com/robots.txt` | 2026-10-10 | `text_no_checks` | a robots.txt with Disallow lines and no User-agent line (no group applies) |
| `emaxmodel.com/robots.txt` | 2026-10-10 | `RobotsCache.entry` | `Allow: /`, a few disallows, `Sitemap:` line |
| `emaxmodel.com/sitemap_excerpt.xml` | 2026-10-10 | `HttpFetcher.fetch`; 31 of 264 entries | the static directory's motor / control / propeller / servo / fpv detail pages and category pages (SCR-009) |
| `emaxmodel.com/motor-detail_eco-ii-2207_excerpt.html` | 2026-10-10 | `HttpFetcher.fetch` (6.9 KB page); `<title>`, JSON-LD WebPage, canonical, hero, spec `<dl>`, the `data/*.js` script tags | the server-rendered shell: KV options, SKUs, stator; the tables come from `data/motor-<slug>.js` (a structured route for a later round) |
| `shop.emaxmodel.com/robots.txt` | 2026-10-10 | `RobotsCache.entry` | Shopify template whose `User‑agent` lines use U+2011: the matcher normalises the hyphen, so `/checkout` is disallowed as the file intends (SCR-035) |
| `shop.emaxmodel.com/products_limit5.json` | 2026-10-10 | `HttpFetcher.fetch` of `/products.json?limit=5`; `body_html` cut to 600 chars, one image kept | vendor `Emax`, `product_type` `Motor`, one variant per KV with EMAX product codes as SKU (SCR-010, SCR-015) |
| `shop.emaxmodel.com/product_ecoii-3210_excerpt.html` | 2026-10-10 | `HttpFetcher.fetch` (868 KB page); `<h1>`, one cdn.shopify.com image, stats block, "Shared mechanical specification" table, "By KV option" table, two of 18 per-propeller thrust tables with headings | mass / mount read; the KV-as-row-key table and the propeller-in-heading thrust tables are docs/TODO.md item 8 |
| `brotherhobbystore.com/robots.txt` | 2026-10-10 | `RobotsCache.entry` (the first, 200 read; BOM kept) | UEESHOP robots (bot bans; `/inc/`, `/static/`, `/account/`, `/tmp/` for `*`) |
| `brotherhobbystore.com/sitemap.xml` | 2026-10-10 | `HttpFetcher.fetch` (whole, 10 KB) | 56 `/products/` + 27 `/collections/` + 7 other URLs on the bare host; URL shapes for the placeholder (the host then answered 403) |
| `docs.holybro.com/robots.txt` | 2026-10-10 | `RobotsCache.entry` | GitBook robots with `Content-Signal` and the sitemap index |
| `docs.holybro.com/sitemap.xml` | 2026-10-10 | `HttpFetcher.fetch` (whole, 207 B) | a sitemap **index** → `sitemap-pages.xml` (SCR-009) |
| `docs.holybro.com/page_pixhawk-6c_nav_excerpt.html` | 2026-10-10 | `HttpFetcher.fetch` (577 KB GitBook shell); `<title>`, one `~gitbook` asset tag, the 27 table-of-contents anchors | GitBook renders the document body client-side: discovery from the ToC works, the parse yields nothing (docs/TODO.md item 7) |
| `holybro.com/robots.txt`, `sunnyskyusa.com/robots.txt` | 2026-10-10 | `RobotsCache.entry` | Shopify robots of two stores whose terms prohibit crawling (register claims) |
| `hobbywing.com/robots.txt` | 2026-10-10 | `RobotsCache.entry` (www host) | custom CMS robots: empty `Allow:`, four disallows |
| `mad-motor.com/robots.txt` | 2026-10-10 | `RobotsCache.entry` | UEESHOP robots of a store whose terms prohibit crawling |
| `rcsunnysky.com/robots.txt`, `en.rcsunnysky.com/robots.txt` | 2026-10-10 | `text_no_checks` over **plain http** (HTTPS not served) | www: `Disallow: /` for `*`; en.: product pages allowed |

Shop pages of stores whose terms prohibit crawling (RaceDayQuads, NewBeeDrone, Rotor Riot, Pyrodrone) are **not**
here: their adapters are tested on synthetic Shopify-shaped data only, and the register refuses their hosts until the
owner records a permission or an override (docs/SOURCES.md GAT-014).
