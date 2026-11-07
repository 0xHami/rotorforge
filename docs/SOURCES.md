# Where the data lives — source register for the catalogue

Reliable (DECISIONS.md §5): the manufacturer's own documentation, or a professional
database (paid or free) that publishes real specified or measured data. Everything
else is not a source. Each entry notes the format the publisher actually uses, so the
right extractor is picked, and the licence flag the records must carry.

Status column: `verified` = fetched and parsed on a KRC machine; `adapter built` = the
acquisition adapter exists and is tested on a saved excerpt of the live site, discovery and
refresh run from the KRC machine on the timers (docs/14); `placeholder` = the adapter module
exists with no seeds, and its note says what stops it (terms unknown or prohibiting, a
block, images only); `planned` = no adapter yet.

How each source is reached, what it costs and what its terms say is decided in
`catalog_data/access_register.json` (one row per publisher host, with the date the terms
were read and the decisive clause) and enforced by `rotorforge_scrape.access` /
`rotorforge_engine.catalog.access` (`17_ACQUISITION.md` §17.3). Fields per source:
`access`, `cost`, `cost_note`, `terms`, `robots`, `robots_override`. **Anything that is
not free is flagged below; an unflagged cost is a defect.** KRC pays for reliability: when
a paid API gives structured data that a browser would only approximate, the paid API is
the route. `python -m rotorforge_scrape.cli status` lists the paid rows and the refused hosts.

## Access and cost register (flagged and decided sources)

| Source | Cost class | What it buys | Terms | Route | Holder / price page |
|---|---|---|---|---|---|
| eCalc (ecalc.ch) | **membership** (paid) — **gated, docs/18 GAT-007** | xcopterCalc motor and battery database, read through the UI | private use granted without restriction, copyright applies, no copying to other servers; commercial use needs a contract; the sign-up page adds "any misuse or extensive use will result in expiration of your membership without refund" | `browser` (UC, logged in; the reader `rotorforge_scrape.gated.ecalc` is built, SCR-017, targeted lists only) | plan: *xcopterCalc for multicopters, 12 months*, $11.49 w/o VAT read 2026-10-10 on ecalc.ch/calcmember/signup.php, unchanged on 2026-11-06; re-read at purchase |
| Amazon product data | **paid_data** — **gated, docs/18 GAT-009** | price, stock, rating, review count for listings | scraping prohibited (register row `prohibits_automation`); **PA-API 5.0 retired by Amazon** (deprecation page read 2026-11-06: calls answer HTTP 403 "deprecated"); its successor, the Creators API, needs an Associates account with 10 qualifying sales in the past 30 days, which Rotorforge does not make | `api` (Keepa; the `amazon_paapi` placeholder targets the retired API and is never registered for); **never UC** | Keepa API, smallest plan 20 tokens per minute: 49 euro a month by third-party reading on 2026-11-06 (keepa.com's price page is JavaScript-only); re-read on keepa.com at purchase |
| AliExpress | `account_required`, free (no fee on the official pages, read 2026-11-06) — **gated, docs/18 GAT-010** | listings labelled by `ships_from` | Affiliate API with an approved open-platform app | `api` | KRC affiliate account + app key/secret + tracking id |
| Tyto Robotics database | `account_required`; `free` as of 2026-10-08, confirmed 2026-11-06 (the database home page names no price, plan or membership) — **gated, docs/18 GAT-011** | thrust-stand tests | terms of service read 2026-10-10: **silent** on automated access and copying → ask before bulk use | `browser` (logged in) | — |
| miniquadtestbench.com | `free` — **gated, docs/18 GAT-012** | bench tests of mini-quad motors and ESCs | copyright notice only; robots `Crawl-delay: 10`; **ask before bulk use** | `http` at the crawl delay | — |
| ECB euro reference rates (ecb.europa.eu) | `free` | currency conversion for listings (`fx_source` `ecb`), one small XML a day | copyright notice read 2026-10-10: free use **permitted with the ECB cited as the source**; modifications must be stated | `structured` (eurofxref-daily.xml; fetched live 2026-10-10: 29 currencies + EUR) | a paid provider only if ECB coverage is insufficient — would be flagged here first |
| APC performance `.dat` | `free` | computed Ct/Cp per prop | files published for download on the performance-data page; robots disallows only `/wp-admin/`; the terms page link returned 404 on 2026-10-10 (re-check) → `silent` | `http` (index page → 381 PER3 files, adapter `apc`) | — |
| KDE Direct (kdedirect.com, files on cdn.shopify.com) | `free` | motor spec pages, performance data sheets (PDF); the store's listings | terms silent on automation; copyright clause permits copying "for the purposes of ordering or promoting KDE Direct products" — **owner to confirm by email (docs/18 GAT-013)**; robots (2026 Shopify file) allow `/products.json` and product pages | `structured` (Shopify products.json, adapters `kde` and `kde_store`) / `http` / `browser` (UC run 2026-10-10) | — |
| T-Motor (store.tmotor.com, uav-en.tmotor.com) | `free` | spec and test tables (HTML on the store; images on uav-en) | silent; no robots.txt; copyright line only | `http` (adapter `tmotor`, 20 category seeds); images through the gated Anthropic API transcription (GAT-008, `tmotor_uav` placeholder) | — |
| Betaflight configs; ArduPilot / PX4 docs | `free` (open source) | board resources, UARTs, outputs | permits (GPL-3.0 files; CC BY-SA / CC BY docs) | `api` (GitHub, 60 req/h unauthenticated) / `http` | — |
| RaceDayQuads, NewBeeDrone, Rotor Riot (Shopify stores) | `free` — **owner decision, docs/18 GAT-014** | US listings | terms of service §12(i) (Shopify template, read 2026-10-10) prohibit use "to spam, phish, pharm, pretext, spider, crawl, or scrape" → `prohibits_automation` | `structured` once permitted; adapters registered gated | — |
| Pyrodrone (Shopify store) | `free` — **owner decision, GAT-014** | US listings | custom terms (2022-02-04): content "only for the purpose of shopping on this site or placing an order", no copying → `prohibits_automation` (conservative reading) | `structured` once permitted | — |
| GetFPV (Magento store) | `free` — **owner decision, GAT-014** | US listings | **unknown**: the terms pages answered HTTP 403 to an automated fetch on 2026-10-10 (a block, stopped) | `http` / JSON-LD once read and permitted | — |
| ReadyMadeRC (custom store) | `free` — **owner decision, GAT-014** | US listings | no terms of use published (checked 2026-10-10) → `silent`; robots allow with `Crawl-delay: 1`; the first product page answered a CAPTCHA challenge | sitemap read; product pages blocked → ask the store | — |
| Residential proxy | **paid_proxy** — none planned | only if a source blocks the KRC office IP and the owner decides to proceed | — | — | owner decision, recorded here before use |
| Manufacturer sites, docs, PDFs | `free` | spec pages | read per site when the adapter is written (rows below); `prohibits_automation` → API route or recorded owner override | `structured` → `http` → `browser` | — |

Every manufacturer row below is `free` unless this register says otherwise. A new source
gets its register row before its adapter (SCR-002); the registry consistency test fails a
built adapter whose host has no row.

## Manufacturers (publisher_class = manufacturer)

| Publisher | Categories | What they publish | Format | Extractor | Licence flag | Status |
|---|---|---|---|---|---|---|
| T-Motor (store.tmotor.com) | motors 13–40", integrated powertrains, props, ESCs | spec table, thrust tables per prop/voltage, some test-report downloads, outline drawings | HTML spec table; thrust tables as HTML on the store, as images on uav-en.tmotor.com | html_tables (image_table gated) | commercial_ok (facts) | **verified** 2026-10-10: U8II Pro KV100 page → 8 fields + 3 thrust tables, promoted (06 §6.6); **adapter built** (`tmotor`: 20 multirotor category seeds, products at `/categorys/product/<slug>.html`, titles are the part numbers); `tmotor_uav` placeholder (images, GAT-008) |
| KDE Direct (kdedirect.com) | heavy-lift motors, ESCs, props | spec page per motor; performance data sheet per motor (one table per propeller and voltage, KDE's sea-level estimate and the measured thrust) | HTML (Shopify), PDF | html_tables, pdf_tables → kde_pdf | commercial_ok (owner confirmation pending, GAT-013) | **verified** 2026-10-10: KDE6213XF-108 page (14 fields) + sheet (16 tables) merged and promoted (06 §6.6); **adapter built** (`kde`: products.json discovery, product pages, datasheet PDFs filed from the page; UC path proven on the same page) |
| APC Propellers (apcprop.com) | propellers 4–27" | computed performance per prop: PER3_*.dat (Ct, Cp vs J per RPM) | plain text .dat | apc_dat | commercial_ok (terms page 404; silent) | **adapter built** (`apc`: the performance-data index links 381 PER3 files; PER2 summaries not filed); parser verified on a real file |
| Hobbywing (hobbywing.com) | X-series powertrains, XRotor motors/ESCs | product pages, datasheets and manuals with thrust tables | custom CMS; PDF | pdf_tables | commercial_ok | placeholder (`hobbywing`): the site statement (/about/legal_counsel §3) forbids copying, loading onto other servers, storing in a retrieval system or commercial use without written permission → `prohibits_automation` (Pyrodrone precedent); owner e-mail (GAT-014) |
| SunnySky (en.rcsunnysky.com, www.rcsunnysky.com; US store sunnyskyusa.com) | motors | per-KV spec tables and test reports on the English site | custom, **plain HTTP only** (HTTPS refused); the US store is Shopify | html_tables | commercial_ok | placeholder (`sunnysky`): terms unreadable without a browser (`unknown`), www robots `Disallow: /`, en. allows product pages; the US store's terms are the Shopify template (prohibit) → GAT-014 |
| MAD Components (mad-motor.com) | large motors, ESCs | spec tables | UEESHOP store | html_tables | commercial_ok | placeholder (`mad`): terms §11(i) prohibit "spider, crawl, or scrape" (Shopify-template wording) → GAT-014 |
| iFlight (shop.iflight.com; files on cdn.iflight.com) | 3–10" motors, frames, stacks, Li-ion packs | `Key: value` spec lines, JSON-LD (sku, brand, price, rating), thrust charts as images | OpenCart store; flat sitemap of 1,019 URLs | html_tables (image_table gated) | commercial_ok | **adapter built** (`iflight`): no terms published (privacy and disclaimer silent), robots allow with `Crawl-delay: 10`; verified on the XING2 2207 page: KV 1855, 31.6 g, 35 A, 16 × 16 mount, 5 mm shaft; synonyms "Interphase Resistance", "Input Volts", "Max Watt" wait on docs/06 §6.6 |
| EMAX (shop.emaxmodel.com; static directory emaxmodel.com; images on cdn.shopify.com) | motors, ESCs, propellers | shop pages: a shared spec table, a per-KV table and one thrust table per propeller; the directory's detail pages load their tables from `data/*.js` | Shopify store + static directory | html_tables | commercial_ok | **adapter built** (`emax`): own terms silent on automation; robots allow (its Shopify file spells `User‑agent` with U+2011, now normalised by the matcher); verified on the ECO II 3210 page: mass and mount read; the per-KV table, the propeller-in-heading thrust tables and "Prop shaft M5" wait on docs/06 §6.6 |
| BrotherHobby (brotherhobbystore.com) | motors | spec tables | UEESHOP store; sitemap of 90 URLs | html_tables | commercial_ok | placeholder (`brotherhobby`): no terms published (privacy only), robots allow, but the first product page (and a second robots read) answered HTTP 403 → blocked, owner decision (GAT-014) |
| Holybro (docs.holybro.com; store holybro.com) | Pixhawk-class FCs, GPS, power modules, X500/X650 frames | full docs: ports, UARTs, dimensions, mass, pinouts | GitBook docs (body rendered client-side; every page also served as `<path>.md`, listed by llms.txt) | html_tables reads nothing from the shell; a Markdown route is docs/06 §6.6 item 7 | commercial_ok | placeholder (`holybro`): docs terms silent, robots allow (`Content-Signal: ai-train=yes`); sitemap-index discovery proven on the saved files; built once the `.md` route and its parser exist. The store's terms are the Shopify template (prohibit) → GAT-014 |
| Matek (mateksys.com) | FCs, PDBs, GPS, optical flow, rangefinders | detailed spec pages with pinouts (`?portfolio=`) | WordPress, no WooCommerce; no robots.txt | html_tables through the browser route | commercial_ok | placeholder (`matek`): no terms published; the homepage answered our client with a JavaScript-only shell (block detector) → browser route, owner decision (GAT-014) |
| GEPRC (geprc.com) | motors, frames, stacks | spec table, thrust chart | HTML (WooCommerce); images | html_tables, image_table | commercial_ok | placeholder (`geprc`): terms **prohibit** crawling (Shopify-template §12(i) in their own terms page); robots.txt itself answered 403 → GAT-014 |
| HQProp (hqprop.com) | propellers 2–10" | size, pitch, blades, mass, hub type as `Key: value` lines | HTML (UEESHOP; sitemap of 379 URLs) | html_tables (the `<br>`-separated layout is docs/06 §6.6 item 1) | commercial_ok | **adapter built** (`hqprop`): terms silent (none published, copyright line only), robots allow; sitemap discovery proven; the spec layout and propeller sizes wait on docs/06 §6.6 |
| Gemfan (gemfanhobby.com) | propellers | size codes in titles (8040-3, 51466) | custom catalogue (`.html` slugs) | html_tables | commercial_ok | placeholder (`gemfan`): the site answered 403 to the terms reader, no legal page found → terms `unknown`, owner reads them (GAT-014) |
| DALPROP | propellers | — | — | — | — | placeholder (`dalprop`): dalprop.com is parked for sale, dalprops.com does not resolve; the owner may know the current domain |
| Grepow (grepow.com) and the Tattu / Gens ace store (genstattu.com) | LiPo, semi-solid packs | spec tables per series (grepow.com); the store's product pages | HTML (custom; BigCommerce store) | html_tables | commercial_ok | placeholder (`tattu`, both hosts): grepow.com terms **prohibit** ("only for the purpose of shopping and not for any commercial use"); genstattu.com terms silent but the first product page over HTTP was a CAPTCHA → GAT-014 |
| CNHL (chinahobbyline.com) | packs | spec tables (capacity, dimensions read; cell count, C rating, connector and weight wait on docs/06 §6.6) | HTML (Shopify, `products.json`) | html_tables | commercial_ok | **adapter built** (`cnhl`): own terms (two documents), silent on automation; robots allow `products.json`; the saved five-product page carries four packs with warehouse variants |
| SpeedyBee (speedybee.com) | stacks, FCs, frames | one spec table per product (MCU, IMU, UARTs, mounting, dimensions, weight read; "Power Input 3S-6S" waits on docs/06 §6.6), manual PDFs linked | HTML (BigCommerce; `/xmlsitemap.php` index) | html_tables, pdf_tables | commercial_ok | **adapter built** (`speedybee`): no terms of use published, privacy policy silent; robots allow; sitemap-index discovery proven |
| Diatone (diatone.us) | stacks, frames, BECs | spec table | HTML (Shopify) | html_tables | commercial_ok | placeholder (`diatone`): terms are the Shopify template §12(i) → GAT-014 |
| Foxeer (foxeer.com) | cameras, VTX, antennas | spec table | HTML (UEESHOP-class) | html_tables | commercial_ok | placeholder (`foxeer`): terms **prohibit** "data mining, robots, or similar data gathering and extraction tools" → GAT-014 |
| Axisflying (axisflying.com) | motors, frames | spec table + thrust image (pages need JavaScript) | HTML (UEESHOP with Shopify-shaped paths; sitemap of 410 URLs) | html_tables through the browser route, image_table | commercial_ok | placeholder (`axisflying`): own terms silent on automation, §6 copying clause for the owner to confirm (as KDE's); product pages are JavaScript shells over HTTP, so the route is the browser (wired in `refresh_specs`) and a rendered-DOM excerpt makes it built |
| Mejzlik, T-Motor P/G series | large CF props | size, mass; thrust via the motor tables | HTML/PDF | html_tables | commercial_ok | planned (T-Motor props through the `tmotor` adapter) |
| Gens Ace, GNB, Auline, Ovonic | packs | spec table | HTML | html_tables | commercial_ok | planned |
| Molicel, Samsung SDI, LG, EVE, Sony/Murata | Li-ion cells (for packs built from known cells) | cell datasheets: capacity, IR, discharge curves, mass | PDF | pdf_tables | commercial_ok | planned |
| CubePilot (docs.cubepilot.org) | Cube FCs, carriers | docs | HTML | html_tables | commercial_ok | planned |
| Caddx, RunCam | cameras, VTX | spec table | HTML | html_tables | commercial_ok | planned |
| RadioMaster, TBS, HappyModel, BetaFPV, Flywoo | receivers, radios, small motors | spec table | HTML | html_tables | commercial_ok | planned |
| DJI, Walksnail (Caddx), HDZero (Divimath) | digital video units, goggles | spec pages | HTML | html_tables | commercial_ok | planned |
| Lumenier / GetFPV house brand | fibre-optic FPV kits (first choice per DECISIONS) | product page, manual | HTML, PDF | html_tables, pdf_tables | commercial_ok | planned; the store side is GAT-014 (GetFPV's terms unread) |
| Skywalker, UnitedUAV, NCZOBOE | fibre kits | product page | HTML (thin) | html_tables | commercial_ok | planned |
| NVIDIA (developer.nvidia.com) | Jetson modules and dev kits | datasheets: power modes, mass, interfaces | PDF, HTML | pdf_tables, html_tables | commercial_ok | planned |
| Raspberry Pi, Radxa | companion computers | docs | HTML | html_tables | commercial_ok | planned |
| Benewake, Arducam, e-con, Intel RealSense | rangefinders, cameras, depth | datasheets | PDF, HTML | pdf_tables, html_tables | commercial_ok | planned |
| Tarot, Foxtech | heavy-lift frames | spec pages, manuals | HTML, PDF | html_tables | commercial_ok | planned |

"Planned" publishers need one adapter module each (`rotorforge_scrape/adapters/manufacturers/`),
written the day the catalogue needs their category: read the terms, add the register row,
save one excerpt, write the module and its test (17 §17.12). The framework does the rest.

## Software sources (not catalogue data; licences recorded all the same)

| Source | What is taken | Licence | Where it goes |
|---|---|---|---|
| ArduPilot firmware server (firmware.ardupilot.org, `Copter/stable/SITL_x86_64_linux_gnu/arducopter`, 4.7.1 on 2026-10-10) | the prebuilt SITL Copter binary, downloaded when the simulator image is built (`make sitl`, docs/12); version files kept in the image | GPL-3.0 | the Docker image only, never the repository |
| ArduPilot repository (github.com/ArduPilot/ardupilot, `Tools/autotest/default_params/copter.parm`, `copter-hexa.parm`) | the SITL default parameter files, saved verbatim with a source header under `rotorforge_sitl/harness/params/` | GPL-3.0 | repository (facts about the simulator's defaults) |
| Betaflight configs (github.com/betaflight/config) | board configuration files, excerpts saved as test fixtures (CAT-016) | GPL-3.0 | `tests/fixtures/ingest/firmware/`, `tests_scrape/fixtures/` |

## Professional databases (publisher_class = professional_database)

| Publisher | What | Format | Extractor | Licence flag | Status |
|---|---|---|---|---|---|
| eCalc (ecalc.ch) — xcopterCalc motor database, "over 15'000 predefined components" | motor KV, no-load current, resistance, mass, limits; battery data | calculator UI only, no export, no API | UC browser session, logged in (`rotorforge_scrape.gated.ecalc`: reader built on the browser interface, SCR-017) | **private_use** — "The private use is granted without restrictions. The copyright applies." Commercial use needs a contract. Content may not be copied to other websites or servers. Membership "for personal use only"; "extensive use" ends it. | **gated** (docs/18 GAT-007); the reader refuses to run without a targeted list |
| Tyto Robotics database (database.tytorobotics.com) | thrust-stand tests: 121 motors, 191 props, 55 ESCs, 1,518 propulsion systems (as of 2026-10-08), user-uploaded | browse/filter web pages | html_tables (site adapter, SCR-016) | terms of service silent (read 2026-10-10); ask before bulk use | **gated** (docs/18 GAT-011); adapter `tyto` placeholder |
| miniquadtestbench.com (Ryan Harrell) | standardised bench tests of mini-quad motors/ESCs, data logged at 4 ms | HTML results pages, data explorer | html_tables (site adapter, SCR-016) | copyright notice only; `Crawl-delay: 10`; ask before bulk use | **gated** (docs/18 GAT-012); adapter `mqtb` placeholder |
| UIUC Propeller Data Site (m-selig.ae.illinois.edu/props) | wind-tunnel propeller data (Ct, Cp vs J), four volumes as text files per propeller, or one zip of the whole database | text files | **no engine parser yet** (the UIUC columns differ from APC's PER3 layout: docs/06 §6.6 item 6) | terms read 2026-10-10: no terms of use, copyright line and a citation request → `silent`, no robots.txt; cite UIUC in every record; ask before bulk (the zip is the politest route) | register row added; adapter `uiuc` **placeholder** (index excerpt saved) until the parser exists |
| APC performance data | computed Ct/Cp for every APC prop (also listed above) | .dat | apc_dat | commercial_ok (check terms) | **adapter built** (`apc`) |

## Firmware projects (publisher_class = firmware_project)

| Publisher | What | Format | Extractor | Status |
|---|---|---|---|---|
| Betaflight unified targets (github.com/betaflight/unified-targets `configs/default`, 433 `.config` files on 2026-10-10; listed through api.github.com, read through raw.githubusercontent.com) | per-board resources: motor outputs and pins, UARTs, MCU, baro, OSD, blackbox | `.config` text files (the format archived at Betaflight 4.4; the newer `betaflight/config` repository publishes `config.h` headers the engine parser does not read yet) | `firmware_targets.parse_betaflight_config` (CAT-016) through adapter `betaflight_targets` | **adapter built** 2026-10-10: brand is the manufacturer id as published (e.g. `HBRO`), MPN the board name; records say so |
| ArduPilot hardware docs (ardupilot.org/copter/docs/common-autopilots.html + board pages) | supported autopilots (171 on 2026-10-10, 12 discontinued), outputs, firmware support | HTML | `firmware_targets.parse_ardupilot_index`, `board_page_facts` (CAT-017) through adapter `ardupilot_hw` (`index_entries` / `parse_many`) | **adapter built** 2026-10-10; the index and the board page share one component id; UART counts and the MCU are prose the parser leaves unverified |
| PX4 autopilot hardware list (docs.px4.io/main/en/flight_controller/) | 62 boards on 2026-10-10: MCU, IMUs, mass, dimensions | HTML | `firmware_targets.parse_px4_index`, `board_page_facts` through adapter `px4_hw` | **adapter built** 2026-10-10; six non-board pages excluded by slug; the generic prose mis-reads (voltage range → cells) are dropped and named in the notes |

## Not sources

Reseller spec copies (e.g. racedayquads.com text), forums, Reddit, YouTube, anything off the
publisher's domain, the contractor's files, our memories. Store pages are the **listing**
layer only (price, stock, shipping, rating), never the spec layer.

## Listing layer (stores that ship to the US) — built 2026-10-10, `17_ACQUISITION.md` §17.8–17.9

Store pages are the **listing** layer only (price, stock, shipping, rating, review count);
specs never come from them. The platform was confirmed and the terms read when the adapters
were written (SCR-022/023, 2026-10-10); the route follows 17.1: structured endpoint first.

| Store | Platform | Route | Cost | Terms (read 2026-10-10) | Adapter |
|---|---|---|---|---|---|
| KDE Direct store (kdedirect.com) | Shopify | `products.json` (`kde_store`) | free | silent; robots allow | **built, live**: the reference Shopify listing source; the saved three-product page attaches the KDE6213XF-108 by brand + MPN |
| RaceDayQuads | Shopify | `products.json` + JSON-LD | free | **prohibits** crawling (§12(i), Shopify template) | gated — owner asks (GAT-014) |
| Pyrodrone | Shopify | `products.json` | free | content for shopping use only, no copying → prohibits (conservative) | gated — owner asks (GAT-014) |
| NewBeeDrone | Shopify | `products.json` | free | **prohibits** crawling (§12(i)) | gated — owner asks (GAT-014) |
| Rotor Riot | Shopify | `products.json` | free | **prohibits** crawling (§12(i)) | gated — owner asks (GAT-014) |
| GetFPV (also Lumenier's house brand — Lumenier specs come from Lumenier manuals, not the store page) | Magento | sitemap + JSON-LD | free | **unknown**: terms pages answer 403 to an automated fetch | gated — owner reads the terms in a browser (GAT-014) |
| ReadyMadeRC | custom | sitemap (`system/sitemap.xml.gz`, 4,440 URLs) + JSON-LD / selectors | free | none published → silent; robots `Crawl-delay: 1`; first product page: CAPTCHA | placeholder — owner asks (GAT-014) |
| Manufacturer direct stores: T-Motor, iFlight, GEPRC, Holybro, Foxtech, Tattu | mixed | `products.json` / JSON-LD when the manufacturer adapter's platform has one | free | per the manufacturer's register row | listings only through the Shopify factory where the platform is Shopify; T-Motor's store is a spec source |
| Amazon | — | Keepa API (**paid**; PA-API 5 retired by Amazon in 2026, its Creators API successor needs 10 sales in 30 days); no UC | **paid_data** | prohibits scraping | gated API route (`amazon`, docs/18 GAT-009) |
| AliExpress | — | Affiliate API; labelled by `ships_from` | account_required | affiliate terms | gated API route (`aliexpress`, docs/18 GAT-010) |
| Rotor Village (Canada; the contractor's seed URLs) | — | JSON-LD | free | read at adapter time; only if it ships to the US | later |

Ratings and review counts feed the reliability index; prices are per unit
(`units_per_listing`, from the title or option text, never a category default); every
price carries its currency, FX rate (ECB) and date. The record format is
`schema/listings.py:Listing`; `rotorforge_scrape.listings.writer` writes
`catalog_data/listings/listings_latest.jsonl`, which CAT-019 loads.
