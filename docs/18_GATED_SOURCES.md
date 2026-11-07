# 18 — Gated sources: what Rotorforge cannot reach until the owner acts

**Status:** groundwork built and tested (register, placeholders, pure helpers, status command); every fetch
behind a gate is **waiting on the owner**. §18.2 is the owner's shopping list: which sources feed the components
database and which feed prices only, whether each needs an account, the exact plan to buy and the price read from
the publisher's page on 2026-11-06. Checklist prefix `GAT`. Code: `rotorforge_scrape/gated/`.
Tests: `tests_scrape/test_gated.py` (no network, no secrets). Register of all sources: `docs/SOURCES.md`.
Rules: `docs/17_ACQUISITION.md` §17.3 (terms and robots), §17.10 (paid sources are fine, flag them).

## 18.1 Why this document exists

Some catalogue sources cannot be read by the acquisition layer as it stands. They sit behind a paid
membership (eCalc), an API key with billing (Anthropic, Keepa), an affiliate programme reviewed by hand
(AliExpress Portals; Amazon Associates, whose API Rotorforge targeted was retired by Amazon in 2026), an account
whose terms nobody has read yet (Tyto Robotics), or a courtesy permission (miniquadtestbench). The rules of docs/17 make these one-way doors: the code cannot
open them, only the owner can, by paying, registering or asking.

This doc lays the groundwork so that the day a gate opens the remaining work is a known, bounded item:

- a **register in code**, `rotorforge_scrape.gated.REGISTRY`: per source the plan to buy or register, the
  environment variables that open the gate, the owner's steps in order, and the checklist ids that wait;
- a **placeholder module per source** whose entry point refuses with the owner's to-do list while the gate
  is closed (`GatedSourceError`) and stops at `NotImplementedError` naming the checklist item once it opens,
  with the implementation written out as comments;
- `python -m rotorforge_scrape.gated status` shows on any machine which gates are open and which items are
  blocked; `python -m rotorforge_scrape.gated steps <key>` prints one source's to-do list;
- the **pure parts are built now**: the CAT-012 agreement scorer (`anthropic_vision.agreement`) and the
  PHY-004 cross-check (`ecalc.compare_predictions`), so the gated run is a data step, not a coding step;
- `.env.example` lists every variable by name, with no values; secrets live in the `.env` of the KRC
  acquisition machine and never in the repository.

**Cost rule** (DECISIONS rule 11, 17 §17.10): money is not the issue, reliability is; every paid source is
flagged here and in SOURCES.md. **No price is written into code as a fact.** Where a page showed a price on
the day it was read it is quoted below with the date, and it must be re-read at purchase time.

**The order of the round:** docs 00 to 17 are being completed first; the items here are picked up after,
when the owner has opened the gates (`docs/16_ROADMAP.md`, milestone 3).

## 18.2 What to get: the sources by what they feed

Two layers, read apart. The **components database** is the specifications and measured tests the engine picks
parts from. The **listing layer** is prices, stock and "ships to the US"; it never adds a part. The registry has
seven keys but they are not seven accounts: Amazon appears twice (two routes to the same data, one of them retired
by Amazon), and miniquadtestbench is a permission with no account behind it. Every price below is what the
publisher's own page showed on 2026-11-06 and is re-read at purchase (18.1, cost rule). Keepa is the one exception:
its price page is JavaScript-only and refused a plain read, so its figure comes from two third-party pages and is
marked so.

### 18.2.1 The shopping list

| | Accounts to create | Money | Emails, no account |
|---|---|---|---|
| **Components database** (now) | **3**: Anthropic console, eCalc, Tyto Robotics | eCalc $11.49 for 12 months; Anthropic pay as you go, about $5 for the whole T-Motor image sweep plus whatever Mode 3 is used for; Tyto free | miniquadtestbench, KDE Direct, up to ten manufacturers (GAT-014) |
| **Listing layer** (when prices are wanted) | **2**: Keepa, AliExpress affiliate (one registration plus an app under it) | Keepa from 49 euro a month for the smallest plan (third-party reading); AliExpress free | six US stores (GAT-014) |
| **Never** | an Amazon Associates account for PA-API 5: Amazon retired the API (18.3.3) | | |

### 18.2.2 Components database: specifications and measured tests

| key | source | what it adds to the catalogue | account | what to buy or do | price, as read on 2026-11-06 | env vars | items waiting |
|---|---|---|---|---|---|---|---|
| `anthropic_vision` | Anthropic API: the ordinary Claude models reading images (no model or product named vision exists; the key is Rotorforge's name for the route) | thrust tables and spec blocks published only as images (T-Motor uav-en pages, most FPV motor pages); the same key runs Mode 3 and the explanations (docs/09) | **yes**: an organisation at console.anthropic.com with billing or prepaid credit | an API key and nothing else: pay as you go from the credit, no plan, subscription tier or minimum; nothing to enable, the code names the model | Claude Sonnet 5.5, the default `ROTORFORGE_VISION_MODEL`: $2 per million input tokens, $10 per million output tokens; a 1000 x 1000 px table image is 1,296 visual tokens, so one transcription is about 1.5 cents, the validation run of ten images under 25 cents and a 300-image T-Motor sweep about $5 (18.3.2) | `ANTHROPIC_API_KEY`, optional `ROTORFORGE_VISION_MODEL` | CAT-012 (and the image half of SCR-013) |
| `ecalc` | eCalc xcopterCalc database | motor KV, Io, Rm, mass and limits for "over 15,000 predefined components", figures manufacturers rarely publish in full; battery data; an independent prediction to cross-check our fallback | **yes**: an ecalc.ch account | the membership *xcopterCalc for multicopters*, 12 months; the *eCalc RC Bundle* is not needed; private use only, targeted reads only (18.3.1) | **$11.49 for 12 months** (reference $11.99) or $5.99 for one month, US$ without VAT; unchanged since the 2026-10-10 read | `ECALC_USER`, `ECALC_PASSWORD` | CAT-013, PHY-004 (the reader itself, SCR-017, is built) |
| `tyto` | Tyto Robotics database | measured thrust-stand tests of motor and propeller pairs: 1,518 tested systems over 121 motors, 191 propellers and 55 ESCs on 2026-11-06 | **yes**: a free account at database.tytorobotics.com | nothing to buy; one email asking permission for nightly reads, recorded as the register override | **free**: the database site names no price, plan or membership | `TYTO_USER`, `TYTO_PASSWORD` | SCR-016, CAT-015 |
| `mqtb` | miniquadtestbench | independent small-motor tests: the 3 to 7 inch leg of the PHY-002 validation, not catalogue parts | no | one email asking permission; recorded as the register override | **free** | `ROTORFORGE_MQTB_PERMISSION` | SCR-016, CAT-015 |

Not gates, but the same layer and also free: the **KDE Direct** confirmation email (GAT-013) and the **manufacturer
permissions** of GAT-014 (18.3.8). Those are the manufacturers' own spec pages, the reliable source of rule 3, and the
largest gain in breadth.

### 18.2.3 Listing layer: prices, stock, ships to the US

| key | source | what it adds | account | what to buy or do | price, as read on 2026-11-06 | env vars | items waiting |
|---|---|---|---|---|---|---|---|
| `keepa` | Keepa product API | Amazon US prices, stock and offer counts by ASIN, without Amazon's sales rule: **the Amazon route** | **yes**: a Keepa account | the smallest API plan, 20 tokens per minute (one token per product; a nightly refresh of 2,000 ASINs is 2,000 tokens against 28,800 a day) | **49 euro a month** for 20 tokens per minute, then 129 euro for 60 and 459 euro for 250; **third-party figures** (RevenueGeeks, updated 2026-07-22; Profit Hawk, 2026) because keepa.com's price page is JavaScript-only and refused a plain read; billed monthly in advance, cancel any time (Keepa's API documentation); re-read on keepa.com at purchase | `KEEPA_API_KEY` | SCR-024 (Amazon half) |
| `amazon_paapi` | Amazon Product Advertising API 5.0 | the same Amazon data through an Associates account | would be: an Amazon Associates account | **nothing: do not register for this.** Amazon has deprecated PA-API 5; calls answer HTTP 403 "Product Advertising API is deprecated". The successor, the Creators API, needs an Associates account with "at least 10 qualifying sales within the past 30 days" and new OAuth 2.0 credentials; the placeholder module targets the retired API and stays only as the record of the route (18.3.3) | free, but gated by referral sales Rotorforge does not make | `AMAZON_PAAPI_ACCESS_KEY`, `AMAZON_PAAPI_SECRET_KEY`, `AMAZON_PARTNER_TAG` | SCR-024 (served by Keepa instead) |
| `aliexpress` | AliExpress Affiliate API | prices, ships-to-US flags and ratings of AliExpress listings | **yes**: one affiliate registration at portals.aliexpress.com plus an app under it on open.aliexpress.com | nothing to buy; the app is reviewed by hand (one to three business days per third-party guides; the official getting-started page is JavaScript-only and names no fee) | **free** | `ALIEXPRESS_APP_KEY`, `ALIEXPRESS_APP_SECRET`, `ALIEXPRESS_TRACKING_ID` | SCR-024 (AliExpress half) |

Also in this layer, free and without an account: the **store permissions** of GAT-014 (18.3.8). Until any of these
opens, every part outside KDE Direct's own store reads "unpriced", never a guess (rule 7).

## 18.3 Per source: facts read, what to buy, steps, what it unblocks

### 18.3.1 eCalc (`ecalc`)

Facts read on ecalc.ch (2026-10-08, re-read 2026-10-10). The home page names two memberships: **Private
Membership**, "for hobby and private use", "online prices and instant access", sign-up at
`https://www.ecalc.ch/calcmember/signup.php`; and **Commercial & University**, "UAV/VTOL teams and
Course/Lab", "quote on request", at `https://www.ecalc.ch/calcmember/professional.php`. The free demo is
restricted with a "20 % random database", useless for a catalogue. The database has no export and no API;
it is visible one part at a time inside the calculator.

The sign-up page (read 2026-10-10, re-read 2026-11-06 with no change, prices "in US$ (w/o VAT)", re-read again
at purchase) sells the calculators one by one or as a bundle: **xcopterCalc for multicopters** 12 months $11.49 (reference $11.99), 1 month
$5.99; **eCalc RC Bundle** (all calculators) 12 months $19.45, 1 month $9.95. It promises "access to the
full and most comprehensive component database". Its conditions: "Your membership is for personal use
only"; "Your membership does NOT renew automatically"; **"Any misuse or extensive use will result in
expiration of your membership without refund."**

Licence text on the home page: "The private use is granted without restrictions. The copyright applies."
"The commercial use without any contract with Solution for All Markus Mueller is expressly prohibited."
Content "may neither be copied for forwarding nor used in an amended form or on other websites or servers."

**What to buy.** *xcopterCalc for multicopters, 12 months*, on the owner's own account, **for as long as
Rotorforge is KRC-internal**. The bundle is not needed. The day Rotorforge is sold or opened to others,
eCalc-derived records in it are commercial use: either sign their commercial contract (quote on request)
first, or ship without them. `Catalogue.public_view()` drops every component carrying a private-use source
and `python -m rotorforge_engine.catalog.ingest.cli audit` lists them (CAT-022), so the second path is
automatic.

**The "extensive use" clause changes the plan.** A sweep of all 15,000 parts by automation is the kind of
use that can end the membership without refund. The reader therefore works from **targeted lists** (the
motors and batteries Rotorforge's catalogue holds or is about to hold, a few hundred at most), at a human
pace (one selection every few seconds, a session of minutes, not hours), and the owner may prefer to ask
eCalc by email before the first run. PHY-004 needs only two setups and is done by hand in the UI.

**Steps (owner).**
1. Create the account and buy *xcopterCalc for multicopters, 12 months* on the sign-up page; note the
   price paid and the date in SOURCES.md.
2. Put `ECALC_USER` and `ECALC_PASSWORD` in the `.env` of the acquisition machine.
3. Open xcopterCalc once by hand while logged in and check that the dropdown and field selectors in
   `rotorforge_scrape/gated/ecalc.py` (`ECALC_SELECTORS`) still match the page; they change.
4. `python -m rotorforge_scrape.gated status` must show `ecalc open`.

**Built already (2026-10-10, SCR-017).** The reader is ported from the Playwright sketch (now deleted) to the
acquisition layer's browser interface: `ecalc.read_motor_records(page, manufacturers=…)` drives the manufacturer
and motor dropdowns through a `CalculatorPage` (the real one is `UCCalculatorPage` on an undetected-chromedriver
session; tests run on `FakeCalculatorPage` with a saved database), reads the selector fields, converts Rm from
mΩ, and writes `CandidateRecord`s with derivation `read_calculator`, licence `private_use`, publisher class
professional database and a screenshot per motor as the raw capture. It refuses to run without a targeted list
(`manufacturers=` / `motors=` / `limit=`), which is how the "extensive use" clause is kept, and the first run
must be headed so the owner logs in by hand (the UC profile keeps the session). **Then (data, after the
gate):** CAT-013: twenty motors read, Rm and Io merged into the existing records by `merge_candidates`
(CAT-018), test on the merged provenance; the battery dropdown selectors are read on that first logged-in visit
(`read_battery_database` is the one remaining placeholder). PHY-004: `ecalc.compare_predictions` is built and
tested; the owner copies the eCalc results for the 5-inch and 7-inch reference aircraft (hover current, flight
time) into `tests/fixtures/ecalc/*.json` as numbers, never screenshots, and the test pins the fraction within 10 %.

### 18.3.2 Anthropic API for image-only tables (`anthropic_vision`)

Why: T-Motor's uav-en product pages and most FPV motor pages publish their thrust tables as pictures. The
engine's `catalog/ingest/image_table.py` sends one picture, as an image block in an ordinary Messages API call,
to a Claude model with a strict JSON prompt and records the result with derivation `extracted_image`, the widest
uncertainty band in the provenance table. CAT-012 demands a validation run before the route is used: transcribe
pictures of tables we also hold as parsed PDF or HTML, and show agreement.

**There is no model or product called vision.** Reading images is a capability of every current Claude model:
the vision page (platform.claude.com/docs/en/build-with-claude/vision, read 2026-11-06) lists Sonnet 5.5, Opus 5.5
and Haiku 5.5 among the models that take image input. The console therefore has nothing named vision to find,
buy or enable. The code names the model (`claude-sonnet-5-5`, or whatever `ROTORFORGE_VISION_MODEL` says) and
the console supplies only the API key and the credit the calls draw on. `anthropic_vision` is Rotorforge's name
for this route, not Anthropic's name for anything. To see it work by hand, the same page says: "Playground in
the Claude Console. Add images directly to any User message block." Choose Sonnet 5.5 there, add a thrust-table
image to the User message and ask for the numbers as JSON.

**What to buy.** An API key, nothing else: `console.anthropic.com`, Settings, API keys, under an organisation
that has billing or prepaid credit (the credit shows under Billing and is what the calls spend). No subscription
tier, plan or minimum spend. Default model `claude-sonnet-5-5`; `ROTORFORGE_VISION_MODEL` pins another. Prices read 2026-11-06 on platform.claude.com/docs/en/about-claude/pricing: Claude Sonnet 5.5
$2 per million input tokens and $10 per million output tokens; Claude Opus 5.5 $4 and $20; Claude Haiku 5.5
$0.10 and $0.50. An image costs ⌈width / 28⌉ × ⌈height / 28⌉ visual tokens (vision page, same date): 1,296 for
1000 x 1000 px, at most 4,784 on Sonnet 5.5, whose long edge is capped at 2,576 px. One table transcription is
therefore roughly 1,300 to 1,800 image tokens, a few hundred prompt tokens and about a thousand output tokens:
about 1.5 cents on Sonnet 5.5. The validation run (three to ten images) is under 25 cents; a full T-Motor FPV
sweep of 300 images is about $5. These are estimates from the published per-token prices, not a quote; the
console shows the actual spend. The same key serves the Mode 3 intake and the explanations
(`docs/09_LLM_LAYER.md`); that is a feature, not a source, and is listed there.

**Steps (owner).**
1. Create the API key (console.anthropic.com, Settings, API keys); nothing else is created or enabled in the
   console. Export `ANTHROPIC_API_KEY` on the acquisition machine (and on the API host for Mode 3).
2. Save three or more real T-Motor thrust-table images under `catalog_data/raw/images/` with the parsed
   candidates of the same motors (the KDE performance PDF and the T-Motor store HTML tables already in
   `catalog_data/candidates/` are parsed sides).
3. Run `python -m rotorforge_scrape.gated validate-vision --images catalog_data/raw/images --pdf-candidates catalog_data/candidates`.
   Acceptance (CAT-012, tightened here to the cell level): at least 98 % of numeric cells within 2 %.
4. Only when it passes, enable the image route for a publisher in the ingest CLI.

**Blocked:** CAT-012, and the thrust-image half of SCR-013.

### 18.3.3 Amazon (`amazon_paapi`, `keepa`)

Facts. amazon.com's conditions of use prohibit automated access, so the access register holds the host at
`prohibits_automation` and no browser is ever pointed at it; an API is the only route (17 §17.3).

**PA-API 5.0 is retired (read 2026-11-06).** webservices.amazon.com/paapi5/documentation now redirects to
affiliate-program.amazon.com/creatorsapi/docs/en-us/paapiv5-deprecation, which says: "The Amazon Product
Advertising API 5.0 (PA-API 5) has been deprecated and is being replaced by the Creators API" and "Applications
that continue to call PA-API 5 receive an HTTP 403 Forbidden response with an AccessDeniedException: Product
Advertising API is deprecated." The plugin vendor's claim recorded on 2026-10-10 was right. The successor's
prerequisites (Creators API introduction, same date): enrolment in Associates for the marketplace, "at least 10
qualifying sales within the past 30 days to access the PA API through the Creators API", registration through
Associates Central, and new credentials (OAuth 2.0; PA-API keys do not carry over). No fee is stated. Rotorforge
makes no referral sales, so this route is closed in practice whatever the code does. The `amazon_paapi`
placeholder targets the retired API and stays only as the record of the route and its three variables; a
Creators API module would be a new SCR item, written only if the owner ever prefers Associates to Keepa.

**The route: Keepa.** A paid product-data API without a sales rule. Keepa's own price page (keepa.com/#!api,
which its API documentation links as keepa.com/api/pricing) is JavaScript-only and returned no content to a plain
read on 2026-11-06, so the prices here are third-party readings, flagged as such and re-read on keepa.com at
purchase: 49 euro a month for 20 tokens per minute (RevenueGeeks, "last updated 2026-07-22"; Profit Hawk, 2026),
then 129 euro for 60, 459 euro for 250, 879 euro for 500, 2,499 euro for 2,000 and 11,099 euro for 10,000
(RevenueGeeks). From Keepa's API documentation (plans-tokens page, read 2026-11-06): a product request costs one
token and optional parameters cost more; plans are billed monthly in advance and run until cancelled; cancellation
is any time from the dashboard and the plan runs to the end of the paid period. There is no free API tier. A
nightly refresh of 2,000 ASINs is 2,000 tokens (up to 14,000 with offer pages at six each), inside the smallest
plan's 28,800 a day.

**Steps (owner).** Create the Keepa account, subscribe to the 20-tokens-per-minute plan, export `KEEPA_API_KEY`,
note the plan and the price paid in SOURCES.md. `amazon.route()` picks PA-API when its three variables are set,
else Keepa: leave the three unset.

**Blocked:** SCR-024 (Amazon half). Until then Amazon-only parts are "unpriced", never guessed (rule 7).

### 18.3.4 AliExpress (`aliexpress`)

Facts (third-party guides read 2026-10-10; verify on the AliExpress open platform documentation): register
as an affiliate at portals.aliexpress.com; Tools → API → Apply leads to open.aliexpress.com → App Console →
Create App (type "Affiliates API" or "Self-Developer"), company information required; review takes one to
two business days (up to several); approval gives the App Key and App Secret; the tracking id comes from the
portal and a query without it returns empty with no error; new apps are capped at 500 requests a day until
reviewed; requests are signed with HMAC-SHA256 (one guide says MD5; check the docs); the gateway is
`api-sg.aliexpress.com/sync`. The API returns affiliate-eligible items only; others stay "unpriced".

Cost: free (account required). Re-read 2026-11-06: the official getting-started page
(openservice.aliexpress.com/doc/doc.htm) renders only through JavaScript and states no fee; third-party guides
in 2026 put the review at one to three business days. **Steps (owner):** register, create the app, wait for
approval, export `ALIEXPRESS_APP_KEY`, `ALIEXPRESS_APP_SECRET`, `ALIEXPRESS_TRACKING_ID`.

**Blocked:** SCR-024 (AliExpress half).

### 18.3.5 Tyto Robotics database (`tyto`)

Facts (database.tytorobotics.com, 2026-10-10): a community database, "1518 tested electric propulsion
systems and 367 parts" (motors, propellers, ESCs); Login and Register links; a "Public tests" listing; no
price shown. The terms of service at `https://www.tytorobotics.com/pages/terms-of-service` (read
2026-10-10) are the store's terms: they say nothing about automated access, scraping, copying or the
database, only a liability disclaimer for "the use of the material contained on its website", and carry no
date. So the register row is `silent` with `read_on` 2026-10-10, and 17 §17.3 applies: ask before bulk use.
Re-read 2026-11-06: the database home page names no price, plan or membership, calls itself "a community-driven
database where anyone can upload and share their test data", and counts 1,518 tested systems, 174,811 samples,
121 motors, 191 propellers and 55 ESCs. The account is free.

**Steps (owner).**
1. Create the free account at database.tytorobotics.com/register.
2. Email Tyto describing Rotorforge and asking for permission to read the public tests nightly; record the
   answer as the row's `override` (by, date, reason) in `catalog_data/access_register.json`.
3. Export `TYTO_USER`, `TYTO_PASSWORD`.

**Blocked:** SCR-016 (Tyto adapter), CAT-015.

### 18.3.6 miniquadtestbench (`mqtb`)

Facts (2026-10-10): robots.txt asks for `Crawl-delay: 10`, honoured by the placeholder's `CRAWL_DELAY_S`;
a copyright notice and no terms page, so the register says `silent`; policy 17 §17.3: ask before any bulk
use. Why it matters: the 19 real tables behind PHY-002 are all 24 to 30 inch propellers; this site is the
independent small-propeller leg (3 to 7 inch).

**Steps (owner).** Email the site owner (contact on the site) describing Rotorforge and asking for
permission to read the motor test pages nightly at the crawl delay; record the answer as the override on
the `miniquadtestbench.com` row; export `ROTORFORGE_MQTB_PERMISSION='<date and reference>'`.

**Blocked:** SCR-016 (mqtb adapter), CAT-015; the small-propeller extension of PHY-002 noted in docs/05.

### 18.3.7 KDE Direct: an owner confirmation, not a gate

KDE Direct's terms (read 2026-10-10) are silent on automated access and robots allow the product pages;
the copyright clause permits copying "for the purposes of ordering or promoting KDE Direct products" and
prohibits other uses. A parts picker that leads to orders of KDE motors is plausibly inside that clause,
and the fetch is allowed by the register, but it is the owner's call to confirm. **Step (owner):** one
email to KDE Direct describing Rotorforge; record the answer in SOURCES.md. The two KDE documents already
ingested (product page, performance data sheet) carry licence `commercial_ok` on that reading.

### 18.3.8 Publishers whose terms prohibit crawling, or that blocked the first request (GAT-014)

Read on 2026-10-10 while building the store and manufacturer adapters (SCR-013…015, SCR-022/023). The register
rows are in `catalog_data/access_register.json`; the adapters exist as `gated` or `placeholder` modules with no
seeds, and the register refuses the hosts until the owner acts. Rotorforge sends buyers to these publishers' parts,
so a permission is a reasonable ask; the answer, whatever it is, is recorded on the row.

**Manufacturers (spec layer):**

| Publisher | Platform | What was read | Register row | What the owner does |
|---|---|---|---|---|
| Grepow (grepow.com) | custom corporate | terms: a licence "only for the purpose of shopping and not for any commercial use", no reproduction (no robot clause) | `prohibits_automation` | ask Grepow for permission to read the UAV battery series pages monthly; record the answer as the `override` |
| Foxeer (foxeer.com) | UEESHOP-class store | terms prohibit "data mining, robots, or similar data gathering and extraction tools" | `prohibits_automation` | ask; record |
| GEPRC (geprc.com) | WooCommerce | terms: Shopify-template §12(i) "spider, crawl, or scrape"; robots.txt itself answered 403 | `prohibits_automation`, robots `none` | ask; record |
| Diatone (diatone.us) | Shopify | terms: Shopify template §12(i) | `prohibits_automation` | ask; record |
| Gemfan (gemfanhobby.com) | custom catalogue | the homepage and About page answered 403 to the terms reader; no legal page found; robots allow everything | `unknown` | read the terms in a browser (the site may have none), set the row |
| Tattu / Gens ace store (genstattu.com) | BigCommerce | terms silent (orders, shipping, warranty only); the first product page over HTTP was a CAPTCHA | `silent`, adapter placeholder | ask Grepow whether the store may be read; otherwise the spec pages are grepow.com (above) |
| Axisflying (axisflying.com) | UEESHOP (JavaScript product pages) | own terms, silent on automation; §6 reserves copying "without permission" (a copyright reservation, as KDE's) | `silent`, adapter placeholder (browser route) | confirm by email as with KDE (GAT-013); then a rendered-DOM excerpt makes the adapter `built` |
| DALPROP | — | dalprop.com is parked for sale, dalprops.com does not resolve | `unknown` | tell us the current domain, if any |
| Hobbywing (hobbywing.com) | custom CMS | the site statement forbids copying, loading onto other servers, storing in a retrieval system or commercial use without written permission | `prohibits_automation` | ask Hobbywing in writing (the clause itself names the way); record |
| MAD Components (mad-motor.com) | UEESHOP store | terms §11(i): "spider, crawl, or scrape" prohibited | `prohibits_automation` | ask; record |
| SunnySky (en.rcsunnysky.com, www.rcsunnysky.com; US store sunnyskyusa.com) | custom, plain HTTP only; Shopify (US) | the manufacturer site cannot be read over HTTPS, so its terms are unread; www robots says `Disallow: /`; the US store's terms are the Shopify template | `unknown` (both manufacturer hosts), `prohibits_automation` (US store) | read the terms in a browser over HTTP, set the rows; decide whether the English host's product pages (robots allow) may be read or ask |
| Holybro store (holybro.com) | Shopify | terms: Shopify template §12(i) | `prohibits_automation` | ask; record (the docs host docs.holybro.com is silent and allowed: the spec route) |
| BrotherHobby (brotherhobbystore.com) | UEESHOP store | no terms published; robots allow; the first product page (and a repeated robots read) answered HTTP 403 | `silent`, adapter placeholder | ask the store whether monthly reads are welcome; a 403 is never fought |
| Matek (mateksys.com) | WordPress | no terms published; no robots.txt; the homepage served our client a JavaScript-only shell | `silent`, adapter placeholder (browser route) | decide: the browser route is legitimate for a JavaScript site with silent terms and no robots; one headed check that the shell is the normal page and not a challenge, then a rendered-DOM excerpt makes the adapter built |

**Stores (listing layer):**

| Store | Platform | What the terms say | Register row | What the owner does |
|---|---|---|---|---|
| RaceDayQuads (racedayquads.com) | Shopify | §12(i): prohibited "to spam, phish, pharm, pretext, spider, crawl, or scrape" (Shopify template) | `prohibits_automation` | email support asking to read `products.json` weekly (daily for parts in saved builds); record the answer as the row's `override {by, date, reason}` |
| NewBeeDrone (newbeedrone.com) | Shopify | same template clause | `prohibits_automation` | same |
| Rotor Riot (rotorriot.com) | Shopify | same template clause | `prohibits_automation` | same |
| Pyrodrone (pyrodrone.com) | Shopify, custom terms (2022-02-04) | content "only for the purpose of shopping on this site or placing an order", no copying; no automation clause | `prohibits_automation` (content-use restriction, read conservatively) | same |
| GetFPV (getfpv.com) | Magento | **unread**: `/terms-of-service` and `/terms-and-conditions` answered HTTP 403 to an automated fetch (a block, so stopped) | `unknown` | open the terms in a browser, classify them, set `terms` and `read_on` on the row (and ask, if they prohibit) |
| ReadyMadeRC (readymaderc.com) | custom | no terms of use published (privacy notice and shipping page only); robots allow with `Crawl-delay: 1`; the first product-page request answered with a CAPTCHA challenge | `silent`; adapter `placeholder` | ask the store whether weekly reads are welcome and whether a feed exists; a CAPTCHA is never fought (17 §17.1) |

Until then: KDE Direct's own store (terms silent, robots allowed) is the live Shopify listing source; every other
store's parts are "unpriced", never guessed (rule 7). **Steps (owner):** one email per store; record each answer
on the register row (`override` or `terms: permits`), then `python -m rotorforge_scrape.cli listings --store <name>`
runs within the pacing of 17 §17.4. **Blocked:** the live half of SCR-022 (four Shopify stores) and SCR-023
(GetFPV, ReadyMadeRC); the adapters, extraction, matching and writer are built and tested.

## 18.4 Secrets and machines

- Secrets go in `.env` on the KRC acquisition machine (loaded by the shell or the service unit, docs/14);
  the repository holds `.env.example` with names only, kept complete by a test.
- `rotorforge_api.settings.Settings.from_env()` reads `ANTHROPIC_API_KEY` for Mode 3; the acquisition
  layer reads the same variable for image transcription. Everything else here is acquisition-only.
- A gate that is open on one machine is closed on another; `status` is per machine by design.
- Rotation: change the value in `.env`, restart the acquisition service; nothing in the catalogue stores a
  secret (sources record publisher, URL, terms and cost class only).

## 18.5 The order to open them, when the owner gets to it

Steps 1, 2, 5 and 6 feed the components database; 3, 4 and 8 feed prices only. Prices as read on 2026-11-06 (18.2).

1. **Anthropic key** (minutes; pay as you go, about $5 for the whole image sweep). Unblocks CAT-012 and with it
   the T-Motor FPV image tables, the largest gain in small-propeller coverage.
2. **eCalc Private Membership** (minutes; $11.49 for 12 months). Unblocks SCR-017's live run, CAT-013, PHY-004.
3. **Keepa API plan** (minutes; 49 euro a month by third-party reading, re-read on keepa.com; only when prices
   are wanted). Unblocks the Amazon half of SCR-024: US prices for the store criterion of rule 9. Not PA-API:
   Amazon retired it (18.3.3).
4. **AliExpress affiliate app** (days, review; free). The other half of SCR-024.
5. **Tyto account and permission** (minutes plus an email; free). SCR-016 Tyto part, CAT-015.
6. **miniquadtestbench permission** (days; free). SCR-016 mqtb part, PHY-002 small-propeller leg.
7. **KDE Direct confirmation** (minutes; free).
8. **Store permissions** (one email each, free; days for answers). Unblocks the live listing refresh for the US FPV
   stores (§18.3.8); until then only KDE Direct's store feeds prices.

## 18.6 Checklist

Built items are ticked with their tests. The `GAT-007` to `GAT-013` items are **owner actions** by the
owner's explicit instruction (2026-10-10): only the owner can tick them, which is the one exception to the
"complete or invalidate, never leave a box for the owner" rule of docs/00.

- [x] GAT-001 Register of gated sources in code (`REGISTRY`: plan, env vars, steps, blocked items) with `status` and `steps` commands — tests: `test_registry_is_consistent_with_schema_and_modules`, `test_status_cli_prints_every_gate`
- [x] GAT-002 Every gated entry point refuses with the owner's to-do list while its gate is closed and stops at `NotImplementedError` naming its checklist item when open; hosts with unread terms are also stopped by the access register — test: `test_placeholders_refuse_closed_gates_and_name_their_item_when_open`
- [x] GAT-003 `tests_scrape` runs with sockets blocked and every gated variable cleared (SCR-033, TST-012) — test: `test_network_is_blocked_here`
- [x] GAT-004 Pure helpers built now: CAT-012 agreement scorer (`anthropic_vision.agreement`, 98 % of cells within 2 %) and PHY-004 cross-check (`ecalc.compare_predictions`) — tests: `test_vision_agreement_is_pure_and_scores_cells`, `test_ecalc_cross_check_is_pure`
- [x] GAT-005 This document names every gated source, blocked item and variable, kept in sync by a test — test: `test_every_blocked_item_and_every_source_is_in_doc_18`
- [x] GAT-006 `.env.example` lists every gated variable with no value — test: `test_env_example_lists_every_gated_variable_without_values`
- [ ] GAT-007 **Owner (components database):** create the ecalc.ch account and buy *xcopterCalc for multicopters, 12 months* ($11.49 without VAT, read 2026-11-06; not the bundle), set `ECALC_USER` / `ECALC_PASSWORD`, confirm the selectors (and consider asking eCalc about targeted automated reading first) — unblocks SCR-017's live run, CAT-013, PHY-004
- [ ] GAT-008 **Owner (components database):** an API key from console.anthropic.com under an organisation with billing or prepaid credit; nothing named vision exists there to pick or enable, the ordinary Claude models read images and the code names the model (pay as you go, no plan; about 1.5 cents per table image on Sonnet 5.5, read 2026-11-06); set `ANTHROPIC_API_KEY`, save three T-Motor table images, run `validate-vision` — unblocks CAT-012
- [ ] GAT-009 **Owner (prices only):** Keepa account and the smallest API plan, 20 tokens per minute (49 euro a month by third-party reading on 2026-11-06, re-read on keepa.com), set `KEEPA_API_KEY`. Do not register for PA-API 5: Amazon retired it (18.3.3); the three PA-API variables stay unset — unblocks the Amazon half of SCR-024
- [ ] GAT-010 **Owner (prices only):** AliExpress affiliate account and open-platform app (free, reviewed by hand), set `ALIEXPRESS_APP_KEY` / `ALIEXPRESS_APP_SECRET` / `ALIEXPRESS_TRACKING_ID` — unblocks the AliExpress half of SCR-024
- [ ] GAT-011 **Owner (components database):** free Tyto account, ask Tyto for permission (terms are silent), record the override, set `TYTO_USER` / `TYTO_PASSWORD` — unblocks SCR-016 Tyto part, CAT-015
- [ ] GAT-012 **Owner (components database, validation):** miniquadtestbench permission email (no account, free), record the override, set `ROTORFORGE_MQTB_PERMISSION` — unblocks SCR-016 mqtb part, CAT-015, PHY-002 small-propeller leg
- [ ] GAT-013 **Owner (components database):** KDE Direct confirmation email on the "ordering or promoting" clause; record the answer in SOURCES.md
- [ ] GAT-014 **Owner (manufacturers: components database; stores: prices only; all free emails):** publisher permissions (§18.3.8): stores — ask RaceDayQuads, NewBeeDrone, Rotor Riot and Pyrodrone for permission to read `products.json`, read GetFPV's terms in a browser and set its row, ask ReadyMadeRC (CAPTCHA on the first product page); manufacturers — ask Grepow, Foxeer, GEPRC, Diatone, Hobbywing, MAD Components and the Holybro store, read Gemfan's and SunnySky's terms in a browser, ask about the genstattu.com and BrotherHobby stores, confirm Axisflying's copying clause, decide the browser route for Matek, name DALPROP's current domain; record every answer on the register row — unblocks the live half of SCR-022 and SCR-023 and the placeholder adapters of SCR-014/015
