# Where the data lives — source register for the catalogue

Reliable (DECISIONS.md §5): the manufacturer's own documentation, or a professional
database (paid or free) that publishes real specified or measured data. Everything
else is not a source. Each entry notes the format the publisher actually uses, so the
right extractor is picked, and the licence flag the records must carry.

Status column: `verified` = fetched and parsed on a KRC machine; `planned` = adapter
written against the documented format, not yet run against the live site (the build
sandbox has no access to these sites).

How each source is reached, what it costs and what its terms say is decided here and
enforced by `rotorforge_scrape.access` (`17_ACQUISITION.md` §17.3). Fields per source:
`access`, `cost`, `cost_note`, `terms`, `robots`, `robots_override`. **Anything that is
not free is flagged below; an unflagged cost is a defect.** KRC pays for reliability: when
a paid API gives structured data that a browser would only approximate, the paid API is
the route.

## Access and cost register (flagged sources)

| Source | Cost class | What it buys | Terms | Route | Holder / price page |
|---|---|---|---|---|---|
| eCalc (ecalc.ch) | **membership** (paid) — **gated, docs/18 GAT-007** | xcopterCalc motor and battery database, read through the UI | private use granted without restriction, copyright applies, no copying to other servers; commercial use needs a contract; the sign-up page adds "any misuse or extensive use will result in expiration of your membership without refund" | `browser` (UC, logged in; SCR-017), targeted lists only | plan: *xcopterCalc for multicopters, 12 months*, $11.49 w/o VAT read 2026-10-10 on ecalc.ch/calcmember/signup.php; re-read at purchase |
| Amazon product data | **paid_data** — **gated, docs/18 GAT-009** | price, stock, rating, review count for listings | scraping prohibited (register row `prohibits_automation`); PA-API 5.0 needs an approved Associates account with qualifying sales and lapses after 30 days without them | `api` (PA-API, or Keepa as the recommended paid route); **never UC** | Keepa API plan by tokens per minute (price on keepa.com) or Associates |
| AliExpress | `account_required` — **gated, docs/18 GAT-010** | listings labelled by `ships_from` | Affiliate API with an approved open-platform app | `api` | KRC affiliate account + app key/secret + tracking id |
| Tyto Robotics database | `account_required`; `free` as of 2026-10-08 — **gated, docs/18 GAT-011** | thrust-stand tests | terms of service read 2026-10-10: **silent** on automated access and copying → ask before bulk use | `browser` (logged in) | — |
| miniquadtestbench.com | `free` — **gated, docs/18 GAT-012** | bench tests of mini-quad motors and ESCs | copyright notice only; robots `Crawl-delay: 10`; **ask before bulk use** | `http` at the crawl delay | — |
| UIUC propeller data | `free` | wind-tunnel Ct/Cp | academic; cite | `http` | — |
| APC performance `.dat` | `free` | computed Ct/Cp per prop | files published for download on the performance-data page; robots disallows only `/wp-admin/`; the terms page link returned 404 on 2026-10-10 (re-check) → `silent` | `http` | — |
| KDE Direct (kdedirect.com, files on cdn.shopify.com) | `free` | motor spec pages, performance data sheets (PDF) | terms silent on automation; copyright clause permits copying "for the purposes of ordering or promoting KDE Direct products" — **owner to confirm by email (docs/18 GAT-013)** | `structured` (Shopify products.json) / `http` | — |
| T-Motor (store.tmotor.com, uav-en.tmotor.com) | `free` | spec and test tables (HTML on the store; images on uav-en) | silent; no robots.txt; copyright line only | `http`; images through the gated vision route (GAT-008) | — |
| Betaflight unified targets; ArduPilot / PX4 docs | `free` (open source) | board resources, UARTs, outputs | permits | `http` (GitHub raw, docs) | — |
| Exchange rates | `free` (ECB reference rates) | currency conversion for listings | permits | `api` | a paid provider only if ECB coverage is insufficient — would be flagged here first |
| Residential proxy | **paid_proxy** — none planned | only if a source blocks the KRC office IP and the owner decides to proceed | — | — | owner decision, recorded here before use |
| Manufacturer sites, docs, PDFs; store product pages | `free` | spec and listing pages | read per site when the adapter is written; `prohibits_automation` → API route or recorded owner override | `structured` → `http` → `browser` | — |

Every manufacturer row below is `free` unless this register says otherwise. A new source
gets its register row before its adapter (SCR-002).

## Manufacturers (publisher_class = manufacturer)

| Publisher | Categories | What they publish | Format | Extractor | Licence flag | Status |
|---|---|---|---|---|---|---|
| T-Motor (store.tmotor.com) | motors 13–40", integrated powertrains, props, ESCs | spec table, thrust tables per prop/voltage, some test-report downloads, outline drawings | HTML spec table; thrust tables as HTML on the store, as images on uav-en.tmotor.com | html_tables (image_table gated) | commercial_ok (facts) | **verified** 2026-10-10: U8II Pro KV100 page → 8 fields + 3 thrust tables, promoted (06 §6.6) |
| Hobbywing (hobbywing.com) | X-series powertrains, XRotor motors/ESCs | datasheets and manuals with thrust tables | PDF (text) | pdf_tables | commercial_ok | planned |
| KDE Direct (kdedirect.com) | heavy-lift motors, ESCs, props | spec page per motor; performance data sheet per motor (one table per propeller and voltage, KDE's sea-level estimate and the measured thrust) | HTML (Shopify), PDF | html_tables, pdf_tables → kde_pdf | commercial_ok (owner confirmation pending, GAT-013) | **verified** 2026-10-10: KDE6213XF-108 page (14 fields) + sheet (16 tables) merged and promoted (06 §6.6) |
| iFlight (shop.iflight.com) | 3–10" motors, frames, stacks, Li-ion packs | spec table, thrust test table | HTML table; often an image | html_tables, image_table | commercial_ok | planned |
| GEPRC (geprc.com) | motors, frames, stacks | spec table, thrust chart | HTML; images | html_tables, image_table | commercial_ok | planned |
| BrotherHobby, Emax, Axisflying, Flywoo, BetaFPV | small motors | spec table + thrust image | HTML; images | html_tables, image_table | commercial_ok | planned |
| HQProp, Gemfan | propellers 2–10" | size, pitch, blades, mass, hub type | HTML | html_tables | commercial_ok | planned |
| APC Propellers (apcprop.com) | propellers 4–27" | computed performance per prop: PER3_*.dat (Ct, Cp vs J per RPM) | plain text .dat | apc_dat | commercial_ok (check their terms page) | planned |
| Mejzlik, T-Motor P/G series | large CF props | size, mass; thrust via the motor tables | HTML/PDF | html_tables | commercial_ok | planned |
| Tattu / Grepow, Gens Ace | LiPo, semi-solid packs | datasheets: capacity, C, mass, dims, connector, cycle life | PDF, HTML | pdf_tables, html_tables | commercial_ok | planned |
| GNB, CNHL, Auline, Ovonic | packs | spec table | HTML | html_tables | commercial_ok | planned |
| Molicel, Samsung SDI, LG, EVE, Sony/Murata | Li-ion cells (for packs built from known cells) | cell datasheets: capacity, IR, discharge curves, mass | PDF | pdf_tables | commercial_ok | planned |
| Holybro (docs.holybro.com) | Pixhawk-class FCs, GPS, power modules, X500/X650 frames | full docs: ports, UARTs, dimensions, mass, pinouts, STEP files | HTML docs, PDF | html_tables | commercial_ok | planned |
| CubePilot (docs.cubepilot.org) | Cube FCs, carriers | docs | HTML | html_tables | commercial_ok | planned |
| Matek (mateksys.com) | FCs, PDBs, GPS, optical flow, rangefinders | detailed spec pages with pinouts | HTML | html_tables | commercial_ok | planned |
| SpeedyBee, Diatone | stacks | spec table, manual PDF | HTML, PDF | html_tables, pdf_tables | commercial_ok | planned |
| Foxeer, Caddx, RunCam | cameras, VTX, antennas | spec table | HTML | html_tables | commercial_ok | planned |
| RadioMaster, TBS, HappyModel, BetaFPV | receivers, radios | spec table | HTML | html_tables | commercial_ok | planned |
| DJI, Walksnail (Caddx), HDZero (Divimath) | digital video units, goggles | spec pages | HTML | html_tables | commercial_ok | planned |
| Lumenier / GetFPV house brand | fibre-optic FPV kits (first choice per DECISIONS) | product page, manual | HTML, PDF | html_tables, pdf_tables | commercial_ok | planned |
| Skywalker, UnitedUAV, NCZOBOE | fibre kits | product page | HTML (thin) | html_tables | commercial_ok | planned |
| NVIDIA (developer.nvidia.com) | Jetson modules and dev kits | datasheets: power modes, mass, interfaces | PDF, HTML | pdf_tables, html_tables | commercial_ok | planned |
| Raspberry Pi, Radxa | companion computers | docs | HTML | html_tables | commercial_ok | planned |
| Benewake, Arducam, e-con, Intel RealSense | rangefinders, cameras, depth | datasheets | PDF, HTML | pdf_tables, html_tables | commercial_ok | planned |
| Tarot, Foxtech | heavy-lift frames | spec pages, manuals | HTML, PDF | html_tables | commercial_ok | planned |

## Software sources (not catalogue data; licences recorded all the same)

| Source | What is taken | Licence | Where it goes |
|---|---|---|---|
| ArduPilot firmware server (firmware.ardupilot.org, `Copter/stable/SITL_x86_64_linux_gnu/arducopter`, 4.7.1 on 2026-10-10) | the prebuilt SITL Copter binary, downloaded when the simulator image is built (`make sitl`, docs/12); version files kept in the image | GPL-3.0 | the Docker image only, never the repository |
| ArduPilot repository (github.com/ArduPilot/ardupilot, `Tools/autotest/default_params/copter.parm`, `copter-hexa.parm`) | the SITL default parameter files, saved verbatim with a source header under `rotorforge_sitl/harness/params/` | GPL-3.0 | repository (facts about the simulator's defaults) |
| Betaflight unified targets (github.com/betaflight/unified-targets) | board configuration files, excerpts saved as test fixtures (CAT-016) | GPL-3.0 | `tests/fixtures/ingest/firmware/` |

## Professional databases (publisher_class = professional_database)

| Publisher | What | Format | Extractor | Licence flag | Status |
|---|---|---|---|---|---|
| eCalc (ecalc.ch) — xcopterCalc motor database, "over 15'000 predefined components" | motor KV, no-load current, resistance, mass, limits; battery data | calculator UI only, no export, no API | UC browser session, logged in (SCR-017; `rotorforge_scrape.gated.ecalc` placeholder) | **private_use** — "The private use is granted without restrictions. The copyright applies." Commercial use needs a contract. Content may not be copied to other websites or servers. Membership "for personal use only"; "extensive use" ends it. | **gated** (docs/18 GAT-007) |
| Tyto Robotics database (database.tytorobotics.com) | thrust-stand tests: 121 motors, 191 props, 55 ESCs, 1,518 propulsion systems (as of 2026-10-08), user-uploaded | browse/filter web pages | html_tables (site adapter, SCR-016) | terms of service silent (read 2026-10-10); ask before bulk use | **gated** (docs/18 GAT-011) |
| miniquadtestbench.com (Ryan Harrell) | standardised bench tests of mini-quad motors/ESCs, data logged at 4 ms | HTML results pages, data explorer | html_tables (site adapter, SCR-016) | copyright notice only; `Crawl-delay: 10`; ask before bulk use | **gated** (docs/18 GAT-012) |
| UIUC Propeller Data Site (m-selig.ae.illinois.edu/props) | wind-tunnel propeller data (Ct, Cp vs J) | text files | apc_dat-style parser | academic, cite | planned |
| APC performance data | computed Ct/Cp for every APC prop (also listed above) | .dat | apc_dat | commercial_ok (check terms) | planned |

## Firmware projects (publisher_class = firmware_project)

| Publisher | What | Format | Extractor | Status |
|---|---|---|---|---|
| Betaflight unified targets (github.com/betaflight/unified-targets) | per-board resources: motor outputs, UARTs, gyro, baro, OSD | config text files | planned adapter (parse `resource` lines) | planned |
| ArduPilot hardware docs (ardupilot.org/copter/docs/common-autopilots.html + hwdef) | supported autopilots, UARTs, outputs, IMUs | HTML, hwdef.dat | planned adapter | planned |
| PX4 autopilot hardware list (docs.px4.io) | same for PX4 | HTML | planned adapter | planned |

## Not sources

Reseller spec copies (e.g. racedayquads.com text), forums, Reddit, YouTube, anything off the
publisher's domain, the contractor's files, our memories. Store pages are the **listing**
layer only (price, stock, shipping, rating), never the spec layer.

## Listing layer (stores that ship to the US) — owned work, `17_ACQUISITION.md` §17.8–17.9

Store pages are the **listing** layer only (price, stock, shipping, rating, review count);
specs never come from them. The platform is confirmed when the adapter is written
(SCR-022/023); the route follows 17.1: structured endpoint first, UC only when there is none.

| Store | Platform (confirm) | Route | Cost | Terms | Adapter |
|---|---|---|---|---|---|
| GetFPV (also Lumenier's house brand — Lumenier specs come from Lumenier manuals, not the store page) | Magento-class | sitemap + JSON-LD; UC if needed | free | read at adapter time | SCR-023 |
| RaceDayQuads | Shopify-class | `products.json` + JSON-LD | free | read at adapter time | SCR-022 |
| Pyrodrone | Shopify-class | `products.json` | free | read at adapter time | SCR-022 |
| NewBeeDrone | Shopify-class | `products.json` | free | read at adapter time | SCR-022 |
| Rotor Riot | Shopify-class | `products.json` | free | read at adapter time | SCR-022 |
| ReadyMadeRC | custom | sitemap + JSON-LD / selectors; UC | free | read at adapter time | SCR-023 |
| Manufacturer direct stores: T-Motor, iFlight, GEPRC, Holybro, KDE Direct, Foxtech, Tattu | mixed | `products.json` / JSON-LD / UC | free | read at adapter time | SCR-023 |
| Amazon | — | PA-API or a **paid** product-data API; no UC | **paid_data** likely | prohibits scraping | SCR-024 |
| AliExpress | — | Affiliate API, else UC; labelled by `ships_from` | account_required | affiliate terms | SCR-024 |
| Rotor Village (Canada; the contractor's seed URLs) | — | JSON-LD | free | read at adapter time; only if it ships to the US | later |

Ratings and review counts feed the reliability index; prices are per unit
(`units_per_listing`); every price carries its currency, FX rate and date. The record
format is `schema/listings.py:Listing`; CAT-019 loads what SCR-029 writes.
