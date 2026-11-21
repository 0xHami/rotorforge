# Sources

Reliable (DECISIONS.md §6): the manufacturer's own documentation, or a professional database that publishes
real specified or measured data. Everything else is not a source. How each host is reached, what it costs and
what its terms say is decided in `catalog_data/access_register.json` (one row per host, the date the terms were
read, the decisive clause) and enforced before any fetch (docs/ACQUISITION.md). Anything not free is flagged.

Status: `verified` = fetched, parsed and promoted; `built` = the adapter is tested on a saved excerpt and runs
from the timers; `placeholder` = the adapter exists with no seeds and its note says what stops it; `gated` =
behind a membership, key or registration; `planned` = no adapter yet (one module each, written when the
catalogue needs the category).

## Gated sources

| Key | Feeds | Account | What to buy | Price (read 2026-11-06) | Variables | Waits on it |
|---|---|---|---|---|---|---|
| `anthropic_api` | components database: thrust tables and spec blocks published only as images (T-Motor uav-en, most FPV motor pages); the same key runs Mode 3 | an organisation at console.anthropic.com with billing or prepaid credit | an API key, nothing else; the ordinary Claude models read images, there is no separate vision model, the code names the model | Claude Sonnet 5.5 $2 per million input tokens, $10 per million output; one table image about 1.5 cents; a 300-image sweep about $5 | `ANTHROPIC_API_KEY`, optional `ROTORFORGE_IMAGE_TABLE_MODEL` | none: the key is set on the acquisition machine and the route is validated (below); a closed gate holds picture-only records with the reason in the run report |
| `ecalc` | components database: motor KV, Io, Rm, mass and limits for "over 15,000 predefined components"; battery data; an independent prediction | an ecalc.ch account | the membership *xcopterCalc for multicopters*, 12 months; not the bundle; personal use, targeted reads only ("extensive use" ends it) | $11.49 for 12 months (reference $11.99), $5.99 for one month, without VAT | `ECALC_USER`, `ECALC_PASSWORD` | CAT-013 |
| `keepa` | listing layer: Amazon US prices, stock and offer counts by ASIN (Amazon retired its own PA-API 5; its successor needs referral sales) | a Keepa account | the smallest API plan, 20 tokens per minute (one token per product; a nightly refresh of 2,000 ASINs fits) | 49 euro a month, then 129 euro for 60 and 459 euro for 250 tokens per minute; third-party readings because keepa.com's price page is JavaScript-only; re-read at purchase | `KEEPA_API_KEY` | SCR-024 |
| `aliexpress` | listing layer: AliExpress prices, ships-to-US flags and ratings | an affiliate registration at portals.aliexpress.com plus an app on open.aliexpress.com | nothing to buy; the app is reviewed by hand (one to three business days) | free | `ALIEXPRESS_APP_KEY`, `ALIEXPRESS_APP_SECRET`, `ALIEXPRESS_TRACKING_ID` | SCR-024 |

eCalc licence: private use granted, copyright applies, no copying to other servers, commercial use needs a
contract; `Catalogue.public_view()` drops every component carrying a private-use source. eCalc records carry the ecalc.ch register row (cost membership with its cost note, terms api_only, route browser), so `Catalogue.paid_sources()` lists eCalc; a register without the row stops the read with AccessDenied. The eCalc reader
(`gated/ecalc.py`) refuses to run without a targeted list and logs in headless with the credentials in `.env`; its session stays on eCalc's hosts (a page, a navigation the page makes and the page an open ended on, refused on any other host before the fetcher's checks, so the credentials go nowhere else). The calculator check drives xcopterCalc headless in the same session, one calculation per turn of the database pacing (5 to 10 s, 200 a day), each result saved as numbers. Its list
is normally the catalogue's own motors: `targets=` takes the keys of the manufacturer motors held
(`targets_from_candidates(catalog_data/candidates)`); a manufacturer no target names is never opened and an entry is
read only when its label's key agrees with a target. Promote joins eCalc records to the manufacturer motors they match
and never promotes one alone (docs/DATA.md, calculator matching). The image route
(`catalog/ingest/image_table.py`) is enabled for a publisher only after a validation run shows at least 98 % of
cells within 2 % of parsed tables (`python -m rotorforge_scrape.gated validate-images`; tables pair on the propeller and a voltage within 10 %, points on the
throttle; a picture of another propeller or voltage is a pairing error, listed and not scored). The T-Motor check is open
(CAT-012): seven uav-en pictures are saved under `catalog_data/raw/images/` but only the U8II Pro KV100 has a parsed table to
compare against, and the run needs three or more pairs. The adapter hook is `table_images` (the pictures of a product page),
fetched behind the page's register and pacing and read through `ingest_capture` with the gated transcriber; records carry
derivation `extracted_image`. A reparse of saved captures holds such a page rather than pay for its pictures again. The owner's steps for each gate are the GAT items in docs/TODO.md.

## Access and cost register (flagged and decided rows)

| Host | Cost | Terms | Route |
|---|---|---|---|
| ecalc.ch | membership | api_only; private use | browser, logged in; targeted lists |
| amazon.com | paid_data | prohibits automation | Keepa API only; never a browser |
| aliexpress.com | account_required (free) | affiliate terms | Affiliate API |
| ecb.europa.eu | free | permits, ECB cited as the source | structured (eurofxref-daily.xml) |
| apcprop.com | free | silent | http (index page, 381 PER3 files) |
| kdedirect.com, cdn.shopify.com | free | silent; the copyright clause permits copying "for the purposes of ordering or promoting KDE Direct products" alone, so the licence is unknown | structured (products.json), http, browser |
| store.tmotor.com, uav-en.tmotor.com, en.tmotor.com | free | silent; the store's robots.txt (ECShop's) bars the CMS, search, `goods.php` and sort-order paths, uav-en has none, en.tmotor.com's bars only the CMS paths | http on all three (store tables; uav-en pages; the pictures on en.tmotor.com through `anthropic_api`) |
| miniquadtestbench.com | free | silent; robots Crawl-delay 10 | http at the crawl delay; built (`mqtb`) |
| m-selig.ae.illinois.edu | free | silent; cite UIUC in every record | http (volume pages, data files, the zip) |
| api.github.com, raw.githubusercontent.com, ardupilot.org, docs.px4.io | free | permits; licence commercial_ok on ardupilot.org (every page's footer links CC BY-SA 3.0), unknown on the others (the PX4 Licenses page is not read; Betaflight's GPL notice is no licence link) | api, http |
| caddxfpv.com, betafpv.com, radiomasterrc.com, flywoo.net, toolkitrc.com, skyzonefpv.com | free | prohibits automation (Shopify template §12(i) and §2, no copying without written permission; flywoo.net on Shopline and toolkitrc.com on WordPress with the same text; skyzonefpv.com publishes it twice) | structured once permitted (GAT-014) |
| arducam.com | free | unknown (robots.txt disallows every page, the terms included, for agents it does not name) | none until Arducam permits the agent or the owner records a robots override (GAT-014) |
| dji.com, store.dji.com | free | unknown (robots.txt disallows `/*/terms` and `/terms` redirects there) | http once read (GAT-014) |
| hd-zero.com | free | prohibits automation (Copyright: data mining, robots, extraction tools; shopping-only licence) | http, the sitemap, once permitted (GAT-014) |
| nvidia.com, developer.nvidia.com | free | nvidia.com prohibits automation (Terms of Service 3.2 (f), (a); 3.1 personal, non-commercial); developer.nvidia.com unknown | http once permitted (GAT-014) |
| raspberrypi.com, foxtechfpv.com | free | unknown (each home page answered the HTTP client with a Cloudflare managed challenge, 403, before the terms were read) | none until the owner reads the terms and decides the route; the browser is not used on a host that challenged the client (GAT-014) |
| frsky-rc.com | free | unknown (robots.txt disallows every page) | none until FrSky permits the agent or the owner records a robots override (GAT-014) |
| s.campbellsci.com (its policies on www.campbellsci.com) | free | silent: the Copyright Policy reserves reproduction and grants viewing and printing for one's own use; the Terms and Conditions are the terms of sale; neither names automated access; licence unknown | http: application note 3RF-F, kept as an excerpt, the source of `link_fade_margin_db` |
| racedayquads.com, newbeedrone.com, rotorriot.com | free | prohibits automation (Shopify template §12(i)) | structured once permitted (GAT-014) |
| pyrodrone.com | free | prohibits (content for shopping use only) | structured once permitted (GAT-014) |
| getfpv.com | free | unknown (the terms pages answer 403 to a client) | http and JSON-LD once read (GAT-014) |
| readymaderc.com | free | silent; robots Crawl-delay 1; the first product page was a CAPTCHA | sitemap read; pages blocked (GAT-014) |
| residential proxy | paid_proxy | none planned | only by the owner's recorded decision |

## Manufacturers (publisher class manufacturer)

| Publisher | Categories | Publishes | Status |
|---|---|---|---|
| T-Motor (store.tmotor.com, uav-en.tmotor.com) | motors 13 to 40 in, powertrains, props, ESCs | HTML spec and thrust tables on the store; on uav-en the newer pages (U8II Pro) carry the test table as HTML, the older ones (MN, P, U Lite series) as pictures on en.tmotor.com, one per propeller, with spec blocks | verified (U8II Pro KV100 promoted); `tmotor` built, 20 category seeds; `tmotor_uav` placeholder until CAT-012 passes (four motor listing seeds waiting; the pictures through `anthropic_api`, held with the reason when the key is unset); a store propeller's blades from its series line ('2blades-separated') and its pack from the title's pieces per pair when they are the pair's blades ('4PCS/Pair' of 2-blade propellers: 2 per pack); a store part's MPN is the KV name, propeller size or ESC name its title or handle prints, else the model code its title opens with ('MN1325') or its series and inch size ('HEP-S 18'), else the JSON-LD sku, which the store prints on several products' pages (AWD01010267 on the MN1325 and the MN1330); a combo pack's title keeps 'Combo' after its motor's code ('U15XL KV38 Combo') |
| KDE Direct (kdedirect.com) | heavy-lift motors, ESCs, props | HTML spec page; performance PDF per motor | verified (KDE6213XF-108 page and sheet merged, 16 tables); `kde` built; the store is the live Shopify listing source; a propeller's blades, propellers per pack and size from its page's 'Includes:' statement ('Two (2) ... 12.5" x 4.3, Dual-Edition (CW Matched Pair)' and its CCW twin: 2 blades, 2 per pack) |
| APC Propellers (apcprop.com) | propellers 4 to 27 in | PER3 `.dat` per prop (Ct and Cp); the store feed (WooCommerce Store API, `wp-json/wc/store/v1/products`, a structured endpoint) per product: diameter, pitch, 'Product Weight' in ounces and the blade count by APC's classification ('3 Bladed' and '4 Bladed' categories, '-3' and '-4' names; neither is two blades, DECISIONS.md section 6), filed under the PER3 code so promote merges the two | `apc` built; `feed_records` read at every re-read |
| iFlight (shop.iflight.com) | 3 to 10 in motors, frames, stacks, packs | `Key: value` spec lines, JSON-LD, thrust charts as images | `iflight` built; no terms published; robots Crawl-delay 10; synonyms CAT-033; a stack's MPN keeps 'Stack' and the ESC its title names ('BLITZ F745 Stack (E55 4-IN-1 ESC)' is BLITZ F745 STACK E55), never its flight controller's code |
| EMAX (shop.emaxmodel.com) | motors, ESCs, props | shared spec table, per-KV table, one thrust table per prop | `emax` built; terms silent; per-KV and per-prop tables CAT-032 |
| HQProp (hqprop.com) | propellers 2 to 10 in | `Key: value` lines separated by `<br>` | `hqprop` built; terms silent; spec layout CAT-025, sizes CAT-027; the MPN is HQProp's model number the page prints (`prod_info_number`: DP3X4X3V1S-PC), one per product, where the size code is shared by a size's versions, shafts and materials and the GTIN by some of them |
| CNHL (chinahobbyline.com) | packs | spec tables; `products.json` | `cnhl` built; terms silent; battery synonyms CAT-026 |
| SpeedyBee (speedybee.com) | stacks, FCs, frames | one spec table per product; manuals | `speedybee` built; no terms published; prose fields CAT-028 |
| Hobbywing (hobbywing.com) | powertrains, motors, ESCs | product pages, PDFs with thrust tables | placeholder: site statement forbids copying and retrieval systems (GAT-014) |
| SunnySky (en.rcsunnysky.com, sunnyskyusa.com) | motors | per-KV spec tables, test reports | placeholder: manufacturer site HTTP-only, terms unread; US store prohibits (GAT-014) |
| MAD Components (mad-motor.com) | large motors, ESCs | spec tables | placeholder: terms prohibit (GAT-014) |
| BrotherHobby (brotherhobbystore.com) | motors | spec tables | placeholder: no terms; the first product page answered 403 (GAT-014) |
| Holybro (docs.holybro.com; store holybro.com) | Pixhawk FCs, GPS, power modules, frames | GitBook docs, body client-rendered, every page also as `.md` | built (`holybro`) on the Markdown route: the `llms.txt` seed, each part's own page and its specification pages read at `<path>.md`; the Pixhawk 6C specification gives one record per case (59.3 g aluminium, 34.6 g plastic); pages of a section without a category (radios, kits, carrier boards, root pages) and of a part documenting several products (GPS families, H-RTK series, power modules) are saved and held with the reason (CAT-046); docs silent and allowed; the store prohibits (GAT-014) |
| Matek (mateksys.com) | flight controllers, BECs (regulators), PDBs, GNSS modules; airspeed sensors, a CAN magnetometer, ELRS and mLRS receivers named and held | WordPress portfolio pages (`?portfolio=<slug>`), the specification as lists; the Products page lists every product | built (`matek`): terms silent (footer copyright only), robots none (robots.txt answers a 404 page), licence unknown, route http (the client gets the whole server-rendered page); discontinued products not filed; 19 of 33 products named; a page missing a required field, mass included, is held; receiver and sensor pages held unread until a saved one is tested; no current optical-flow or rangefinder product; its only optical-flow sensor, the 3901-L0X (page saved 2026-11-21), is end of life on Matek's own page and is not filed: a part no one can buy builds no drone |
| GEPRC (geprc.com) | motors, frames, stacks | spec table, thrust chart | placeholder: terms prohibit (GAT-014) |
| Gemfan (gemfanhobby.com) | propellers | size codes in titles | placeholder: terms unknown, the site answered 403 to the terms reader (GAT-014) |
| DALPROP | propellers | | placeholder: domain parked (GAT-014) |
| Grepow (grepow.com), Tattu store (genstattu.com) | packs | spec tables per series; store pages | placeholder: grepow.com prohibits; the store's first page was a CAPTCHA (GAT-014) |
| Diatone (diatone.us) | stacks, frames, BECs | spec table | placeholder: terms prohibit (GAT-014) |
| Foxeer (foxeer.com) | cameras, VTX, antennas | spec table | placeholder: terms prohibit (GAT-014) |
| Caddx and Walksnail (caddxfpv.com) | Caddx analog cameras; Walksnail cameras, VTX modules and goggles; antennas, GPS | Shopify store: product pages, `products.json` | placeholder: terms prohibit (SECTION 12 (i) 'spider, crawl, or scrape'; SECTION 2 written permission); the adapter names no part until GAT-014 is answered |
| BETAFPV (betafpv.com) | radio handsets, receivers, goggles, frames, motors, AIO flight controllers, cameras, VTX, propellers, packs | Shopify store, `products.json` once permitted | placeholder: terms prohibit (§12(i), §2); the adapter names no part until GAT-014 is answered |
| RadioMaster (radiomasterrc.com) | radio handsets, ExpressLRS receivers, antennas | Shopify store, `products.json` once permitted | placeholder: terms prohibit (§12(i), §2); the adapter names no part until GAT-014 is answered |
| Flywoo (flywoo.net) | 3-inch trainer parts: frames, motors, flight controllers and AIO boards, VTX, cameras, packs | Shopline store: the sitemap and product pages once permitted | placeholder: terms prohibit (§12(i), §2); the adapter names no part until GAT-014 is answered |
| ToolkitRC (toolkitrc.com) | chargers | WordPress with WooCommerce: the sitemap and product pages once permitted | placeholder: terms prohibit (§12(i), §2); the adapter names no part until GAT-014 is answered |
| Skyzone (skyzonefpv.com) | goggles (analog and HDMI-in) | Shopify store, `products.json` once permitted | placeholder: terms prohibit (§12(i), §2, in both copies of its terms); the adapter names no part until GAT-014 is answered |
| Happymodel (www.happymodel.cn) | receivers, VTX, motors, flight controllers and AIO boards, ESCs, frames | WordPress posts with 'Key: value' specification lines; the New Arrival grid lists every post | built (`happymodel`): terms silent (footer copyright line only), robots.txt an .htaccess fragment with no RFC 9309 group; every stack held (the post's FC and ESC lines are not read into the nested records); a board's built-in receiver filed as the stack's own entry when its statement gives ELRS and one band with its unit, posts naming several versions held |
| Jumper (jumper-rc.com) | radio handsets, receivers | WordPress pages from the page sitemap: handsets under /transmitters/, receivers under /receivers/ | built (`jumper`): terms silent (none published), robots allowed, licence unknown; 25 product pages; the MPN is the page title; the T15 files protocol ELRS, mass and size, no band (its RF row joins 915 MHz and 2.4 GHz); pages described only in pictures held |
| Lumenier (lumenier.com) | fibre kits (Fiber Optic Canister V1 and V2, 1 to 50 km), antennas; batteries, ESCs, PDB, GPS, motors, frames, FCs, cameras, VTX, goggles, radios, receivers, props through their collections | Shopify Hydrogen store: the sitemap (cut at 250 products) and the shop menu's collection pages, each product page's Specifications list, More information table and JSON-LD Product | built (`lumenier`): terms silent, robots allowed, licence unknown (footer 'All Rights Reserved'); the V2 10 km canister gives length 10,100 m and spool mass 950 g; fibre pages print no video or control interface, no mass per metre and no ground-unit mass; modules sold alone held; the store vendor 'General' is filed under Lumenier on the fibre-optic line only; other makers' pages held |
| Benewake (en.benewake.com) | single-point LiDAR rangefinders (TF-Luna, TFmini-S, TF02-Pro, TF03 and twelve more) | the server-rendered product menu every page carries (24 cards), each product page's own card | built (`benewake`): terms silent (none published; 'Privacy Terms' covers personal information), robots allowed, licence unknown; kind, mass, size, interface list and power from the card; a range stated under a condition ('@ 90% reflectivity') or for several variants is not filed; scanning LiDARs held; no optical-flow sensor published |
| DJI (dji.com, store.dji.com) | goggles, VTX (O3 and O4 air units), cameras | nothing read | placeholder: terms unknown, the terms page is robots-disallowed (`/terms` redirects to `/ca/terms`, which robots.txt bars) (GAT-014) |
| RunCam (runcam.com) | analog FPV cameras; digital air units held | Shopify `products.json` and each product page's Specs table | built (`runcam`): terms silent (none published), robots allowed, licence unknown; 39 of 169 products named (33 cameras, 3 air units, 1 antenna, 2 receivers), the rest held (lenses, cables, mounts, other makers' parts); power and interface not printed |
| SIYI (siyi.biz) | handheld ground stations, digital links, gimbal and FPV cameras, flight controllers | the sitemap's English spec pages (`/en/product/<type>/<slug>/spec/`), the part's own Technical Specifications groups | built (`siyi`): terms silent (none published; the after-sale policy is silent on automated access), robots allowed, licence unknown (copyright line only); 34 spec pages; the MK32 and the HM30 filed as one closed link named from the pages' pairing statement ('SIYI HM30': the handset with its 15 km and 7 in screen, the air unit with its 20 km, Ethernet video in and S.Bus out); shop.siyi.biz has its own row, terms unread |
| Orqa (orqafpv.com) | goggles (FPV.One Pilot), a radio handset (FPV.Ctrl), a fixed-wing flight controller (H7 WingCore) | the home page's product menu (ten /products/<slug> pages), each page's spec items | built (`orqa`): terms silent (the footer's one legal page is an app's privacy policy), robots allowed, licence unknown; the FPV.One Pilot (goggles, HDMI input) and the H7 WingCore filed (a barometer from 'BAROMETER: DPS310'; its IMU row counts two sensors and stays unmapped); the FPV.Ctrl page prints no specification and is held; shop., developer., enterprise., ace. and skydive.orqafpv.com have rows of their own, terms unread |
| Team BlackSheep (team-blacksheep.com) | Crossfire and Tracer receivers, Unify VTX, antennas, Tango handsets, frames, FCs, ESCs, GPS | one listing page per shop category (`/shop/cat:<slug>`); product pages with JSON-LD Product and a Specifications list or table | built (`tbs`): terms silent (the Impressum says nothing on automated access), robots allowed, licence unknown; 82 listing seeds; resold brands and accessories not filed; a figure printed as a bound ('500+ mW') is left out with a note |
| RadioLink (radiolink.com) | radio handsets, receivers (RadioLink FHSS and ELRS), multirotor flight controllers, GPS | the home page's menu (39 specification pages); a page is filed only when its own Specs tab names it | built (`radiolink`): terms silent (none published), robots allowed, licence unknown; RF output power printed but no schema field takes it |
| Tarot (tarotrc.com) | multirotor frames (X6, T960, M690B, H720B), throwers (payload releases) | ASP.NET pages over plain HTTP (`Lang=en`); category listings with a postback pager; 'Key: value' specification lines | built (`tarot`): terms silent (none published), robots.txt 404, licence unknown; the T960 is held (no propeller size; its page contradicts itself on the wheelbase) |
| ISDT (isdt.co) | chargers | the English home page's product menu (the sitemap serves the Chinese pages, which the parser cannot read) | built (`isdt`): terms silent (none published), robots allowed, licence unknown; a charger's input voltage is its supply, never a cell count, and stays unmapped |
| CubePilot (docs.cubepilot.org) | Cube flight controllers, Here GPS, the Herelink handset and air unit | GitBook docs from the sitemap (213 pages, 7 product pages); ARIA-grid tables read as cell text | built (`cubepilot`): terms silent (the licences page covers the hardware design files), robots allowed, licence unknown; the Herelink filed per version (1.0, 1.1), each controller paired only with its own air unit (closed links 'CubePilot Herelink 1.0' and '1.1'; the controller's 5.46 in screen; the air unit's HDMI video in); Cube Orange+ and Cube Blue H7 have no docs page |
| Arducam (arducam.com) | global-shutter CSI camera modules | nothing read | placeholder: robots.txt disallows every page for agents it does not name (`User-agent: *`, `Disallow: /`), so the terms are unread; the adapter names no part until GAT-014 is answered |
| FrSky (frsky-rc.com) | radio handsets, receivers, antennas | nothing read | placeholder: robots.txt disallows every page for every agent (`User-agent: *`, `Disallow: /`), so the terms are unread; the adapter names no part until GAT-014 is answered |
| Raspberry Pi (raspberrypi.com; product briefs on datasheets.raspberrypi.com) | compute, global-shutter camera | nothing read | placeholder: the home page answered HTTP 403 with a Cloudflare managed challenge, so the terms are unread; the adapter names no part until GAT-014 is answered |
| HDZero (hd-zero.com, Divimath, Inc.) | VTX, cameras, goggles | Wix site; the sitemap once permitted | placeholder: terms prohibit (Copyright: data mining, robots and extraction tools; a shopping-only licence); the adapter names no part until GAT-014 is answered |
| NVIDIA (www.nvidia.com, developer.nvidia.com) | compute modules, the AI ground computer | module and developer-kit pages | placeholder: terms prohibit (section 3.2 (f) robots and crawlers, (a) commercial use; section 3.1 a personal, non-commercial licence); the adapter names no part until GAT-014 is answered |
| Foxtech (foxtechfpv.com) | heavy-lift hexa and octo frames, payload releases | nothing read (Magento 1 behind Cloudflare) | placeholder: the home page answered HTTP 403 with a Cloudflare managed challenge, terms unread; robots allow with Crawl-delay 120; the adapter names no part until GAT-014 is answered |
| Axisflying (axisflying.com) | motors, frames | spec table and thrust image; JavaScript pages | placeholder: terms silent, copying clause to confirm (GAT-014); browser route wired |
| Mejzlik; T-Motor P and G props; Gens Ace, GNB, Auline, Ovonic; Molicel, Samsung SDI, LG, EVE, Murata; Skywalker, UnitedUAV, NCZOBOE; Radxa; e-con, Intel RealSense | props, packs, cells, FCs, cameras, video, receivers, fibre kits, compute, sensors, frames | HTML and PDF | planned |

## Professional databases and firmware projects

| Publisher | What | Status |
|---|---|---|
| eCalc xcopterCalc (ecalc.ch) | motor and battery database inside the calculator; private use | gated (`ecalc`) |
| miniquadtestbench.com | standardised bench tests of mini-quad motors and ESCs; the 3 to 7 inch validation leg | built (`mqtb`): the motors index pages, each test page and its full results page; one motor record with one thrust table per propeller and throttle step; the brand only from a registered maker; joined into the propulsion validation |
| UIUC propeller data (m-selig.ae.illinois.edu/props) | wind-tunnel Ct and Cp against J, four volumes of text files or one zip | built (`uiuc`): 262 static files, 248 parse; no record promotes alone (UIUC prints no pack count), the coefficients join the manufacturer propeller they measured (CAT-043) |
| APC performance data | computed Ct and Cp for every APC prop | built (`apc`) |
| Betaflight targets (github.com/betaflight/unified-targets, github.com/betaflight/config) | per-board resources: outputs and pins, UARTs, MCU; a baro, OSD chip or blackbox only where the file wires it (a chip-select or card-detect pin) or names it as the blackbox device | built (`betaflight_targets`): two seeds through the GitHub API (api_only), the unified-targets contents listing and betaflight/config's recursive tree listing (`git/trees/master?recursive=1`: 1,437 entries, 638 `configs/<MFR>/<BOARD>/config.h` headers under 145 maker folders, read 2026-11-07); each header is filed at its raw URL with the board folder as MPN, a hyphen kept; other files in a board folder file nothing |
| ArduPilot hardware docs (ardupilot.org) | supported autopilots, firmware support; per board, PWM outputs, UARTs counted from the SERIALn list and the MCU or its family, each count with the phrase it was read from | built (`ardupilot_hw`) |
| PX4 hardware list (docs.px4.io) | boards: MCU, IMUs, PWM outputs, serial ports, mass, dimensions, each count with the phrase it was read from | built (`px4_hw`) |

Software taken, not catalogue data: the prebuilt ArduCopter SITL binary (GPL-3.0, in the simulator image only),
ArduPilot's SITL default parameter files (GPL-3.0, saved verbatim under `rotorforge_sitl/harness/params/`),
Betaflight target files, whole and as excerpts, as test fixtures (GPL-3.0).

## Stores (listing layer only)

| Store | Platform | Route | Terms | Status |
|---|---|---|---|---|
| KDE Direct store (kdedirect.com) | Shopify | `products.json` | silent | built, live (`kde_store`) |
| RaceDayQuads, NewBeeDrone, Rotor Riot | Shopify | `products.json`, JSON-LD | prohibit crawling | gated (GAT-014) |
| Pyrodrone | Shopify | `products.json` | content for shopping use only | gated (GAT-014) |
| GetFPV | Magento | sitemap, JSON-LD | unknown (403 on the terms pages) | gated (GAT-014) |
| ReadyMadeRC | custom | sitemap, JSON-LD | silent; CAPTCHA on the first product page | placeholder (GAT-014) |
| Manufacturer direct stores (T-Motor, iFlight, GEPRC, Holybro, Foxtech, Tattu) | mixed | `products.json` or JSON-LD where the platform has one | per the manufacturer's row | through the Shopify factory where the platform is Shopify |
| Amazon | API | Keepa | prohibits scraping | gated (`keepa`) |
| AliExpress | API | Affiliate API, labelled by `ships_from` | affiliate terms | gated (`aliexpress`) |
| Rotor Village (Canada) | | JSON-LD | read at adapter time; only if it ships to the US | later |

Not sources: reseller spec copies, forums, video, anything off the publisher's domain, the contractor's files,
memory. Store pages are listings only.
