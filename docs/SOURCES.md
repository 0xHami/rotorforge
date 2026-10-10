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
| eCalc (ecalc.ch) | **membership** (paid) | xcopterCalc motor and battery database, read through the UI | private use granted without restriction, copyright applies, no copying to other servers; commercial use needs a contract | `browser` (UC, logged in; SCR-017) | KRC membership; price on ecalc.ch |
| Amazon product data | **paid_data** likely | price, stock, rating, review count for listings | scraping prohibited; the Product Advertising API needs an Associates account that keeps qualifying sales | `api` (PA-API) or a paid product-data API; **never UC** | account to be opened; provider's price page |
| AliExpress | `account_required` | listings labelled by `ships_from` | Affiliate API with an account | `api`, else `browser` | KRC affiliate account |
| Tyto Robotics database | `free` as of 2026-10-08; account may be required | thrust-stand tests | **terms unknown — resolve before any bulk fetch** | `structured` / `browser` | — |
| miniquadtestbench.com | `free` | bench tests of mini-quad motors and ESCs | copyright notice only; **ask before bulk use** | `http` | — |
| UIUC propeller data | `free` | wind-tunnel Ct/Cp | academic; cite | `http` | — |
| APC performance `.dat` | `free` | computed Ct/Cp per prop | check the terms page | `http` | — |
| Betaflight unified targets; ArduPilot / PX4 docs | `free` (open source) | board resources, UARTs, outputs | permits | `http` (GitHub raw, docs) | — |
| Exchange rates | `free` (ECB reference rates) | currency conversion for listings | permits | `api` | a paid provider only if ECB coverage is insufficient — would be flagged here first |
| Residential proxy | **paid_proxy** — none planned | only if a source blocks the KRC office IP and the owner decides to proceed | — | — | owner decision, recorded here before use |
| Manufacturer sites, docs, PDFs; store product pages | `free` | spec and listing pages | read per site when the adapter is written; `prohibits_automation` → API route or recorded owner override | `structured` → `http` → `browser` | — |

Every manufacturer row below is `free` unless this register says otherwise. A new source
gets its register row before its adapter (SCR-002).

## Manufacturers (publisher_class = manufacturer)

| Publisher | Categories | What they publish | Format | Extractor | Licence flag | Status |
|---|---|---|---|---|---|---|
| T-Motor (store.tmotor.com) | motors 13–40", integrated powertrains, props, ESCs | spec table, thrust tables per prop/voltage, some test-report downloads, outline drawings | HTML spec table; thrust tables as images or PDF/XLSX test reports | html_tables, pdf_tables, image_table | commercial_ok (facts) | planned |
| Hobbywing (hobbywing.com) | X-series powertrains, XRotor motors/ESCs | datasheets and manuals with thrust tables | PDF (text) | pdf_tables | commercial_ok | planned |
| KDE Direct (kdedirect.com) | heavy-lift motors, ESCs, props | performance data per motor/prop | PDF, HTML | pdf_tables, html_tables | commercial_ok | planned |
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

## Professional databases (publisher_class = professional_database)

| Publisher | What | Format | Extractor | Licence flag | Status |
|---|---|---|---|---|---|
| eCalc (ecalc.ch) — xcopterCalc motor database, "over 15'000 predefined components" | motor KV, no-load current, resistance, mass, limits; battery data | calculator UI only, no export, no API | UC browser session, logged in (SCR-017; replaces `ecalc_playwright`) | **private_use** — "The private use is granted without restrictions. The copyright applies." Commercial use needs a contract. Content may not be copied to other websites or servers. | planned |
| Tyto Robotics database (database.tytorobotics.com) | thrust-stand tests: 121 motors, 191 props, 55 ESCs, 1,518 propulsion systems (as of 2026-10-08), user-uploaded | browse/filter web pages | html_tables (site adapter) | check their terms of service | planned |
| miniquadtestbench.com (Ryan Harrell) | standardised bench tests of mini-quad motors/ESCs, data logged at 4 ms | HTML results pages, data explorer | html_tables (site adapter) | copyright notice only; ask before bulk use | planned |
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
