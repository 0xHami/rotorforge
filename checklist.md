# Checklist

What is left to do, written for the agent who picks it up. Each item gives its goal, where the code is (`path:line`
as of commit 137dfec; search for the symbol if lines moved), its status when partly done, the test that proves it
and the doc to update. Items with an ID are also in `docs/TODO.md` with their acceptance test.

How to work an item:
1. Read `CLAUDE.md`, `DECISIONS.md` and the item's doc. One item per commit, its ID in the message.
2. Doc first, then the test, then the code.
3. Gates: `.venv/bin/python -m pytest -q -p no:cacheprovider -o addopts= --deselect tests/test_performance_large.py::test_large_catalogue_builds_quickly`,
   `.venv/bin/ruff check .`, `.venv/bin/python scripts/typecheck.py`, and after a web change
   `(cd rotorforge_web && npm run typecheck && npm run build)`.
4. Done: the tests pass, the item is gone from `docs/TODO.md`, the doc describes the result, the box here is ticked,
   main is pushed.
5. Never read `.env`. Scraper commands run only on the KRC machine, by the owner.
6. New IDs take the next number. Highest used: CAT-066, DAT-030, DEP-008, ENG-158, GAT-015, LLM-012, OUT-026,
   PHY-031, SCR-064, TST-012, WEB-026, WSH-014.

## 1. Prices

No build shows a price: no listing is loaded (`catalog_data/sourced/listings.json` is empty). What each store would
price is in docs/SOURCES.md. The items run in this order.

- [ ] New, file as SCR-065: a size is no count and a propeller listing counts packs; then the owner runs the KDE Direct listings
  - **Goal:** KDE's 51 parts carry a correct dated price; the 24.5 in quad's propellers price at $395 a set, not $98.75.
  - **Code:** `rotorforge_scrape/listings/variants.py:15` (reads `x 8` in `24.5" x 8.1` as a count of 8); `rotorforge_scrape/listings/writer.py:28` `to_listing()`; `rotorforge_scrape/jobs.py:1013` (the `to_listing()` call); `rotorforge_scrape/adapters/stores/__init__.py:17` `KDE_STORE` (policy URL `/pages/shipping`; KDE's pages link `/pages/shipping-policy`).
  - **Do:** fix the count and the pack rule, then on the KRC machine: `python -m rotorforge_scrape.cli listings --store kde_store --force`, then `python -m rotorforge_engine.catalog.ingest.cli listings --catalogue catalog_data/sourced --lines catalog_data/listings/listings_latest.jsonl`, restart the app, commit `catalog_data/sourced/listings.json`.
  - **Test:** `tests_scrape/test_listings.py:68` `test_units_from_text`: "12.5" x 4.3 ... (CW/CCW Pair)" gives 2 and "& 2x KDE-DPA-ML" gives no count; once loaded, KDE-CF125-DP's `Catalogue.unit_price()` is 95.0 (today 23.75).
  - **Doc:** docs/ACQUISITION.md "Listings"; DECISIONS.md section 7, the units line.
  - **Needs:** the owner on the KRC machine for the run.

- [ ] New, file as DEP-009: a failed scrape night exits 1; then the owner installs the timers
  - **Goal:** listings and exchange rates refresh every night by themselves, and a failed night shows as a failed unit.
  - **Code:** `scripts/jobs.py:101` `job_scrape()` (returns 0 whatever the report holds); `deploy/scrape-host/setup.sh:89` (installs the units); `deploy/systemd/rotorforge-listings.timer:1` (says the job checks the night window; none does).
  - **Do:** make `job_scrape()` return 1 on a store error, a paused host or an fx error; then on the KRC machine `deploy/scrape-host/setup.sh --jobs "listings fx"` and `loginctl enable-linger $USER`. The timers fill `catalog_data/listings/` only; load them into the served catalogue as in SCR-065.
  - **Test:** `tests_deploy/test_jobs.py:146`: a report with a store error, a paused host or an fx error makes `jobs.main` return 1; a clean report returns 0.
  - **Doc:** `deploy/scrape-host/README.md` (the timers); `deploy/systemd/README.md` (the exit codes).
  - **Needs:** the owner on the KRC machine for the install.

- [ ] New, file as SCR-066: listing routes for the seven other maker stores
  - **Goal:** APC, HQProp, the T-Motor store, CNHL, Lumenier, iFlight and Team BlackSheep feed dated USD listings, each with a ships-to-US rule from its own policy page.
  - **Code:** `rotorforge_scrape/jobs.py:971` (`refresh_listings()` reads Shopify stores only); `rotorforge_scrape/listings/extract.py:162` `extract()`; `rotorforge_scrape/platforms.py:81` `woocommerce_products()`; `rotorforge_scrape/listings/match.py:79`, `:82`, `:114` (the three matcher defects).
  - **Status:** the price readers exist for all seven; the matcher attaches T-Motor and iFlight listings to Lumenier parts 10056 and 10054, leaves 480 APC products ambiguous and loses 8 TBS barcode matches.
  - **Do:** fix the matcher first (a store SKU counts only when it equals the part number; a longer code is no runner-up; a barcode match beats a title-only one); then a page-route store for HQProp, T-Motor, Lumenier, iFlight and TBS, a WooCommerce store for APC, and CNHL through `shopify_store()`.
  - **Test:** `tests_scrape/test_listings.py:118`: APC 5.5x4.5EP attaches to its part, the TBS Tango 2 Pro attaches by barcode, T-Motor SKU AWD11010056 attaches to no Lumenier part; store refreshes in `tests_scrape/test_jobs_cli.py` on the saved excerpts give USD listings with `policy_url` and `ships_to_us`.
  - **Doc:** docs/ACQUISITION.md "Listings"; DECISIONS.md section 7 (matching); docs/SOURCES.md (move the stores to "What Rotorforge has").
  - **Needs:** the KRC machine for the policy pages and the live runs.

- [ ] New, file as ENG-159: an unpriced cost is never $0, and a budget never passes on parts without a price
  - **Goal:** a cost with a missing price reads unpriced everywhere (API, BOM, CSV, explanations, Mode 3), and a budget is never passed on a missing price.
  - **Code:** `rotorforge_engine/optimise/search.py:139` `_cost_of()`; `search.py:314` (the budget check sums priced parts only); `search.py:96` `cost_unknown_parts` (collected, never read); `rotorforge_engine/schema/results.py:155` (plain float cost fields); `rotorforge_engine/outputs/bom.py:88` (totals 0 when nothing is priced).
  - **Status:** the pages and the template explanation already say unpriced; the API, the BOM CSV (`rotorforge_web/src/islands/Outputs.vue:96`), the model's input (`rotorforge_llm/explain.py:34`) and the stand-in's relay (`rotorforge_llm/client.py:351`) still say $0.
  - **Decide first:** what a budget does when a part in its scope has no price. Recommended: refuse, with the priced subtotal and the parts without a price.
  - **Test:** new `tests/test_unpriced.py` on the synthetic fixture with its listings removed: cost fields null, BOM totals null, a budget not passed at $0, the model's input says unpriced; a propeller with no `units_per_pack` is unpriced in both the parts table (`rotorforge_engine/engine.py:488`) and the cost.
  - **Doc:** DECISIONS.md section 5; docs/ENGINE.md (the checks, `explain.py`); docs/DATA.md (`Build`).

- [ ] GAT-009 Keepa for Amazon
  - **Goal:** a Keepa API key on the 20-tokens-per-minute plan is set on the KRC machine, so the Amazon fetcher can be built.
  - **Code:** `rotorforge_scrape/gated/__init__.py:100` (the `keepa` gate); `rotorforge_scrape/gated/amazon.py:24` `route()` (refuses while the key is unset).
  - **Do:** create a Keepa account, subscribe to the API plan with 20 tokens per minute (re-read the price on keepa.com), put `KEEPA_API_KEY` in `.env`.
  - **Test:** `set -a; . ./.env; set +a; python -m rotorforge_scrape.gated status` shows `keepa` open.
  - **Doc:** docs/SOURCES.md "Accounts and keys" (the price read at purchase).
  - **Needs:** money and the owner's Keepa account.

- [ ] GAT-010 AliExpress affiliate registration and app
  - **Goal:** an approved AliExpress app and an affiliate tracking id are set on the KRC machine, so the AliExpress fetcher can be built.
  - **Code:** `rotorforge_scrape/gated/__init__.py:111` (the `aliexpress` gate); `rotorforge_scrape/gated/aliexpress.py:21` `fetch_listing()`.
  - **Do:** register at portals.aliexpress.com, create an Affiliate API app on open.aliexpress.com and wait for the review, create a tracking id, put the three `ALIEXPRESS_*` variables in `.env`, keep a copy of the terms accepted.
  - **Test:** `python -m rotorforge_scrape.gated status` shows `aliexpress` open.
  - **Doc:** docs/SOURCES.md "Accounts and keys" (the date the app was approved).
  - **Needs:** the owner's AliExpress account and AliExpress's approval.

- [ ] SCR-024 The Keepa and AliExpress fetchers into the listings writer
  - **Goal:** Amazon (through Keepa) and AliExpress prices reach `catalog_data/listings/` through the same matcher and writer as the stores, every reply saved and every paid call logged.
  - **Code:** `rotorforge_scrape/gated/amazon.py:31` `fetch_listing()` and `rotorforge_scrape/gated/aliexpress.py:21`, `:34` (placeholders); `rotorforge_scrape/jobs.py:971` (`refresh_listings()` skips non-Shopify stores); `rotorforge_scrape/http.py:326` (a saved Keepa URL would hold the key).
  - **Status:** the catalogue holds no Amazon ASIN; the register has no row for `api.keepa.com` or the AliExpress API host; the amazon.com row's class reads `manufacturer` instead of `store`.
  - **Do:** register rows first; decide where ASINs come from (Keepa's lookup by the 102 barcodes, or a list from the owner); keep the key out of saved URLs and logs.
  - **Test:** `tests_scrape/test_gated.py` on saved replies (key and signature removed): a Keepa price in cents becomes a USD listing, no current price is unpriced, the capture holds no key, a `paid_calls.jsonl` line is written; an AliExpress reply gives `ships_to_us` from its shipping block.
  - **Doc:** docs/ACQUISITION.md "Listings"; docs/SOURCES.md (move Amazon and AliExpress to "What Rotorforge has").
  - **Needs:** GAT-009 and GAT-010; the KRC machine for the first saved replies.

- [ ] GAT-014 Permission emails to the stores and manufacturers
  - **Goal:** every publisher docs/SOURCES.md lists as needing permission or a terms reading has answered or been read, with the answer on its register row, so its adapter can be built.
  - **Code:** `catalog_data/access_register.json` (the rows); `rotorforge_scrape/adapters/stores/__init__.py:22` to `:34` (the blocked stores); `tests_scrape/test_adapters.py:317` (a blocked store's host must be refused).
  - **Status:** sunnyskyusa.com's terms are read (they forbid) and rcsunnysky.com's robots.txt bars every page; only en.rcsunnysky.com's terms are unread. The Holybro store has a register row but no adapter.
  - **Do:** one email per publisher: who asks, what it would read, how slowly, asking for a written yes. Record a yes as an `override` with its date and quoted sentence, a terms reading as `terms` with `read_on`; open a row and build its adapter in one commit.
  - **Test:** `tests_scrape/test_adapters.py:317` with the opened row and the built adapter.
  - **Doc:** docs/SOURCES.md (move the publisher to "What Rotorforge has").
  - **Needs:** the owner's mailbox and browser, and the publishers' answers.

## 2. Documentation

- [ ] CLAUDE.md names the fonts in use
  - **Where:** `CLAUDE.md:114` to `:115` says "fonts Inter and JetBrains Mono"; the pages load Geist and Geist Mono (`rotorforge_web/templates/base.html:24`).
  - **Do:** write "fonts Geist and Geist Mono"; add "sentence case, no forced capitals; a page shows labels (`rotorforge_web/src/lib/labels.ts`), never engine identifiers", as DECISIONS.md section 8 says.

- [ ] docs/SERVICE.md names the page routes the app serves
  - **Where:** `docs/SERVICE.md:35` lists `/builds/{run_id}` and `/policy`; the pages are `/build/{run_id}` (`rotorforge_api/routes/pages.py:78`) and `/admin/policy` (`pages.py:93`).
  - **Do:** correct the two routes.

- [ ] Remove claims of work that is not done
  - **Where:** `rotorforge_scrape/gated/__init__.py:94` to `:95`, `docs/DATA.md:121` and the comment at `tests_scrape/test_gated.py:50` say the picture route passed (one picture of seven pairs, CAT-012); `rotorforge_scrape/adapters/databases/uiuc.py:35` to `:37` says a UIUC record never promotes alone (five do; no join exists, CAT-043); `docs/TESTING.md:42` says the acceptance tests also run on the sourced catalogue (none does, CAT-034); `docs/ENGINE.md:166` counts 19 PHY-002 tables (the tests pin 18); `tests/test_evidence.py:2237` and `tests/fixtures/evidence/README.md:12` describe a profile 04 build that is no longer built (SIT-012).
  - **Do:** make each line say what is true today and name its open item.

- [ ] docs/TODO.md: add the new items, drop the finished ones, sort "Waiting on a gate"
  - **Where:** `docs/TODO.md`.
  - **Do:** file SCR-065, DEP-009, SCR-066, ENG-159, WEB-027, OUT-027, WEB-028 and WEB-029 with their tests. Remove CAT-013, CAT-026, CAT-027, CAT-033, CAT-047 and CAT-048, which are done (section 4 names each proving test). Rewrite the items section 4 marks as out of date. Move the 12 items under "Waiting on a gate" that wait on nothing (CAT-043 to CAT-048, DAT-029, SCR-053, SCR-057, SCR-058, SCR-062, SCR-063) to "Engineering". Drop GAT-008 from LLM-012; it was closed on 2026-11-07.

- [ ] docs/ARCHITECTURE.md names every page
  - **Where:** `docs/ARCHITECTURE.md:53` leaves out `/designs` (`rotorforge_api/routes/pages.py:108`).
  - **Do:** add "designs (placeholder)".

- [ ] docs/TESTING.md names the new browser tests
  - **Where:** the `tests_web/` row, `docs/TESTING.md:17`.
  - **Do:** once WEB-027 lands, add unpriced totals, the mass breakdown summing to the all-up mass, no engine identifier on a result page, and the form's group headings.

- [ ] The two model prompts say how an unpriced cost is relayed
  - **Where:** rule 6 of `rotorforge_llm/prompts/intake.md:9` (relay the cost verbatim); `rotorforge_llm/prompts/explain.md:4` (use only the input's numbers, which carry 0 for an unpriced build).
  - **Do:** with ENG-159, add "a cost given as null is unpriced: say so and name the parts without a price; never say $0" to both.

## 3. Gaps the interface round left

- [ ] New, file as WEB-027: browser tests for what the interface round built
  - **Goal:** each behaviour the round added has a test, so nothing brings back $0 totals, a breakdown that does not add up, or identifiers on a page.
  - **Code:** `rotorforge_web/src/lib/units.ts:140` `costTotal()`; `rotorforge_web/src/islands/Performance.vue:96` `massTail`; `rotorforge_web/src/lib/labels.ts:132` `fieldWords()`; `rotorforge_web/src/islands/RequirementForm.vue:125` (the group headings).
  - **Test:** in `tests_web/test_web.py`: with the run's JSON served unpriced through `page.route` (the pattern at `tests_web/test_web.py:425`), `tile-cost`, `bucket-total-aircraft` and `bom-total-aircraft` read "Unpriced"; the mass rows add up to the all-up mass; the result page's text holds no `word_word` identifier; each form heading sits inside its card.
  - **Doc:** the `tests_web/` row of docs/TESTING.md.

- [ ] New, file as OUT-027: no arrow glyphs in the drawn outputs
  - **Goal:** the wiring and placement drawings follow the copy rules, like the pages.
  - **Code:** `rotorforge_engine/outputs/wiring.py:285` in `wiring_svg()` ("from → to"); `rotorforge_engine/outputs/placement.py:217` in `placement_svg()` ("x aft →").
  - **Test:** `tests/test_outputs_round.py`: the fibre build's `wiring_svg()` and every view of `placement_svg()` hold no character of the `GLYPHS` set (`tests_web/test_web.py:483`).
  - **Doc:** the `wiring.py` and `placement.py` rows of docs/ENGINE.md, if they quote the text.

- [ ] New, file as WEB-028: the 3D view's callouts leave the aircraft clear
  - **Goal:** the 3D view shows the whole aircraft, its callouts beside it rather than over its rotors.
  - **Code:** `rotorforge_web/src/islands/Visual3D.vue:240` `layoutLabels()`; `Visual3D.vue:243` (each column is 42 % of the canvas, so at 1440 px the two cover the outer rotors).
  - **Test:** extend `test_visual3d_legend_matches_labelled_objects` (`tests_web/test_web.py:160`): no `visual-label` box overlaps the model's projected box at 1440 px and 390 px.
  - **Doc:** the `Visual3D` part of the result row in docs/SERVICE.md.

- [ ] New, file as WEB-029: the explanation card names its source in words
  - **Goal:** the line under the explanation reads as a sentence, not the value `template`.
  - **Code:** `rotorforge_web/src/islands/Confidence.vue:111` ("Source: {{ explanation.source }}"); `rotorforge_api/routes/outputs.py:176` and `rotorforge_llm/explain.py:62` (the values sent).
  - **Test:** in `test_result_page_renders_all_sections` (`tests_web/test_web.py:113`): the footer reads "Written from the engine's template", never "Source: template".
  - **Doc:** the `Confidence` part of the result row in docs/SERVICE.md.

## 4. Backlog in docs/TODO.md

Every other open item of docs/TODO.md. An item whose Status says it is done only needs its test confirmed, its doc
updated and its entry removed from docs/TODO.md.

### Owner actions

- [ ] GAT-015 Onboard computer and global-shutter camera documents saved by hand
  - **Goal:** The Jetson Orin Nano and Orin NX, the Raspberry Pi 5 and Arducam's global-shutter cameras enter the sourced catalogue from owner-saved documents filed as manual captures.
  - **Code:** `rotorforge_scrape/cli.py:196` `build_parser()`; `rotorforge_scrape/capture.py:78` `CaptureStore.save()`; `rotorforge_engine/catalog/ingest/fetch.py:85` `ingest_variants()`; `rotorforge_engine/schema/provenance.py:63` `AccessRoute.MANUAL_CAPTURE`; `rotorforge_engine/catalog/access.py:119` `check_access()`
  - **Do:** Owner records each host's terms in the register (www.nvidia.com only with NVIDIA's written yes) and saves the files with their URLs; once `manual` exists, files each with it (`--path --url --category --brand --mpn --publisher --out`) and runs `promote`.
  - **Test:** `tests_scrape/test_pub_nvidia.py`, `test_pub_raspberrypi.py` and `test_pub_arducam.py`: each committed excerpt yields a record with its required fields (camera `shutter` global), `access` manual_capture and a raw capture, and promotes.
  - **Doc:** docs/ACQUISITION.md "Access and cost register"; docs/SOURCES.md, when the source's state changes
  - **Needs:** The owner's browser and terms decisions (datasheets.raspberrypi.com gets its own row), the saved files, and the KRC machine for filing.

### Engine

- [ ] ENG-139 An autonomous build's cruise speed checked against the optical-flow navigation limit
  - **Goal:** An `autonomous_onboard` build cruising above EKF3's optical-flow limit carries a WARN proof naming the rangefinder range or velocity source that would allow its speed.
  - **Code:** `rotorforge_engine/outputs/guide.py:94` `EK3_FLOW_MAX_DEFAULT_RAD_S`; `rotorforge_engine/outputs/guide.py:97` `flow_navigation_limits()`; `rotorforge_engine/compat/rules.py:111` `proofs()`; `rotorforge_engine/optimise/search.py:209` `evaluate()`; `rotorforge_engine/outputs/evidence.py:425` `PROOF_FIELDS`
  - **Do:** Move `flow_navigation_limits()` and its constant into `compat/rules.py` first (the guide imports them), pass `v_cruise` to `proofs()` as `cruise_speed_ms`, then approve the two autonomous goldens with `pytest tests/test_golden.py --update-golden`.
  - **Test:** New test in `tests/test_proofs_explicit.py`: `AUTO` at `cruise_speed_kmh=60` gives "Optical-flow navigation speed" WARN naming 11.1 m/s and a 17.3 m rangefinder, GPS or visual odometry; at 35 km/h OK; without `range_m` UNVERIFIED.
  - **Doc:** docs/ENGINE.md "Assembly, proofs, avionics, reliability", the proofs bullet

- [ ] ENG-144 A rangefinder or optical-flow sensor proved against the flight controller's printed interface list
  - **Goal:** A rangefinder or optical-flow sensor is counted and proved by its printed interfaces: a TTL UART takes a UART, CAN without UART a CAN port, I2C alone an I2C bus, else UNVERIFIED.
  - **Code:** `rotorforge_engine/electrical/sizing.py:176` `port_kinds()`; `rotorforge_engine/electrical/sizing.py:240` `gps_port()`; `rotorforge_engine/compat/rules.py:111` `proofs()`; `rotorforge_engine/outputs/evidence.py:425` `PROOF_FIELDS`; `rotorforge_engine/schema/components.py:284` `FlightController`
  - **Test:** `tests/test_avionics_links.py`: every saved Benewake row naming UART gives UART, CAN for 'CAN, RS-485' (FAIL at 0 ports), UNVERIFIED for 'RS-232'; profile 06 with RF-SEN-SRF at 'UART, I/O, I²C' carries an OK rangefinder proof.
  - **Doc:** docs/ENGINE.md "Assembly, proofs, avionics, reliability", the proofs bullet

- [ ] ENG-146 A missing mass, power or motor current never counts as zero
  - **Goal:** No build counts an absent figure as zero: a part without its mass is not sourced, and an absent draw, motor rating or full-throttle current gives an UNVERIFIED proof naming it.
  - **Code:** `rotorforge_engine/schema/components.py:164` `REQUIRED_FIELDS`; `rotorforge_engine/catalog/ingest/promote.py:557` `gate()`; `rotorforge_engine/assembly.py:356` `assemble()`; `rotorforge_engine/electrical/sizing.py:137` `loads_of()`; `rotorforge_engine/confidence/montecarlo.py:31` `evaluate()`
  - **Decide first:** Which fields the gate requires. Recommended, in DECISIONS.md section 6: ESC `mass_g` and a propeller's `mass_g` or `mass_g_each`, not power (it would empty radio_fpv and fibre builds); an absent draw is UNVERIFIED.
  - **Do:** With the gate change, update its pinning tests: `tests/test_normalise.py:1104`, `tests/test_uiuc_sweep.py:641` and `tests/test_uiuc_sweep.py:394` (rebuild the `catalogue` block of `catalog_data/reports/validation_uiuc_2026-11-07.json` from its records).
  - **Test:** Rewrite the four zero-pinning tests in `tests/test_evidence.py` (:1178, :1290, :1643, :1706) and extend `tests/test_proofs_explicit.py`: a missing figure gives an UNVERIFIED proof or a refusal, never 0 g, 0 W, 0 A or a pass fraction of 1.
  - **Doc:** docs/DATA.md "Components"; docs/ENGINE.md "Assembly, proofs, avionics, reliability" and "Outputs"

- [ ] ENG-147 A refusal stores its nearest build's derived margins
  - **Goal:** A refusal's `margins.derived` are its nearest build's, so the mission minutes, thermal fraction and reserve it shows belong to the build it names.
  - **Code:** `rotorforge_engine/engine.py:288` `Engine.build`; `rotorforge_engine/engine.py:572` `Engine._refuse`; `rotorforge_engine/engine.py:717` `Engine.feasibility`; `rotorforge_engine/outputs/evidence.py:3263` `STORED_DERIVED_REFUSAL`
  - **Do:** First move the nearest's choice from `_refuse` into `Engine._nearest`, then set `margins.derived` from it in `build`; update `STORED_DERIVED_REFUSAL` and `tests/test_evidence.py` lines 2293 to 2300; fix `feasibility`'s comment (line 736).
  - **Test:** New test in `tests/test_lifetime.py`: the fibre_human 5 kg, 15 km, fibre 20 km, moderate request is a Refusal whose `margins.derived` equal its nearest candidate's at its own cruise speed (37.5 mission minutes, not 11.8).
  - **Doc:** docs/ENGINE.md "Search and engine", the `Engine.build` and `_refuse` bullet

- [ ] ENG-148 Two engine comments say what the code does
  - **Goal:** The comments say `Check.ratio` is value / limit (lower bound), limit / value (upper bound), 1 or 0 for `pack_power`, passing at 1 or more, and `Check.margin` is ratio - 1.
  - **Code:** `rotorforge_engine/optimise/search.py:78` `Check.ratio`; `rotorforge_engine/optimise/search.py:81` `Check.margin`; `rotorforge_engine/outputs/evidence.py:2267` `MARGIN_FORMULAS`
  - **Status:** Half done: the `RotorUnit.max_rpm` and `_fallback_rpm` comments in `rotorforge_engine/physics/rotor.py` already match the code; only the two `Check` comments remain.
  - **Test:** None new: `tests/test_evidence.py:315` `test_each_check_margin_states_the_formula_search_evaluate_uses` checks every stored margin against `MARGIN_FORMULAS` and keeps passing.
  - **Doc:** docs/ENGINE.md "Search and engine", the `evaluate` bullet: give the two formulas

- [ ] ENG-149 A fibre spool covers the mission
  - **Goal:** A fibre build's spool covers the mission and its reported range names what governs; with no spool long enough it is refused with both distances, and the envelope invents no spool.
  - **Code:** `rotorforge_engine/optimise/avionics.py:157` `plan_avionics()`; `rotorforge_engine/compat/rules.py:111` `proofs()`; `rotorforge_engine/optimise/search.py:209` `evaluate()`; `rotorforge_engine/engine.py:717` `Engine.feasibility`; `rotorforge_engine/confidence/montecarlo.py:31` `evaluate()`
  - **Decide first:** Does the spool cover `range_km` too? Recommended, in DECISIONS.md section 2 (Range): the spool covers the larger of `fibre_length_km` and `range_km`, and the range is the lower of energy range and spool.
  - **Do:** In `plan_avionics` size kits by `max(fibre_length_km, range_km)`, taking the longest when none reaches so its proof FAILs; bound the range by the spool in `search.evaluate`; then approve the fibre goldens with `pytest tests/test_golden.py --update-golden`.
  - **Test:** `tests/test_proofs_explicit.py`: {fibre_human, 1 kg, 15 km, fibre 10 km, calm} is refused naming 15 and 10 km without RF-FIB-S20 and reads 20.0 km, spool governing, with it; without RF-FIB-S10 and S20 the envelope is at most 5.0 km.
  - **Doc:** docs/ENGINE.md "Assembly, proofs, avionics, reliability" and "Search and engine" (`feasibility`)

- [ ] ENG-150 A PDB is proved against the pack
  - **Goal:** A build with a PDB carries one rated for its pack's cells and current, proved by 'PDB to battery' and 'Current to PDB', and counts its BECs as rails only when both pass.
  - **Code:** `rotorforge_engine/optimise/avionics.py:157` `plan_avionics()`; `rotorforge_engine/optimise/search.py:492` `finish_selection()`; `rotorforge_engine/optimise/search.py:791` `asm_quick`; `rotorforge_engine/compat/rules.py:111` `proofs()`; `rotorforge_engine/engine.py:377` `Engine.reevaluate`
  - **Do:** First add `pdb_cont_margin` (profiles 1.5, 1.3, 1.1) beside `connector_cont_margin` and to `default.json` with a version bump; pick `connector_peak_factor` or `pdb_peak_factor`; approve the fibre goldens last with `pytest tests/test_golden.py --update-golden`.
  - **Test:** New test in `tests/test_electrical_round.py`: both fibre builds carry RF-PDB-S12S with both proofs OK, and `engine.reevaluate(build, {"pdb": "RF-PDB-S6S"})` is refused on "compatibility: PDB to battery" naming 12S and 6S.
  - **Doc:** docs/ENGINE.md "Policy", "Margins and checks" and "Assembly, proofs, avionics, reliability"

- [ ] ENG-151 Every load's supply voltage proved across the pack's charge window
  - **Goal:** A load runs off the pack, a rail or a regulator only when its input range holds the pack's own empty-to-full window, compared exactly; an absent bound is UNVERIFIED.
  - **Code:** `rotorforge_engine/electrical/sizing.py:107` `rail_assignment()`; `rotorforge_engine/electrical/sizing.py:159` `bec_check()`; `rotorforge_engine/optimise/avionics.py:492` `add_regulators()`; `rotorforge_engine/optimise/search.py:492` `finish_selection()`; `rotorforge_engine/compat/rules.py:111` `proofs()`
  - **Do:** Write `pack_window(bat, policy)` first (record cell voltages, else the policy OCV curve at charge 0 and 1) and use it in place of the 4.2 V literal and the chemistry table; then approve the goldens with `pytest tests/test_golden.py --update-golden`.
  - **Test:** In `tests/test_electrical_round.py`: `AUTO` with RF-CMP-SORIN lacking `input_v_max` builds, 'Regulator to compute' UNVERIFIED; a 12S LiHV window reads 52.2 V full, ruling out a 51 V regulator; a 5S pack carries `regulator_compute`.
  - **Doc:** docs/ENGINE.md "Geometry and electrical" and "Assembly, proofs, avionics, reliability"

- [ ] ENG-152 Every load's power on a rail's budget
  - **Goal:** Every powered part (flight controller, fibre airborne unit, computer at `power_w_max` with its cameras, release servo) sits on one output rated for it with `bec_headroom`.
  - **Code:** `rotorforge_engine/electrical/sizing.py:137` `loads_of`; `rotorforge_engine/electrical/sizing.py:107` `rail_assignment`; `rotorforge_engine/electrical/sizing.py:159` `bec_check`; `rotorforge_engine/optimise/avionics.py:492` `add_regulators`; `rotorforge_engine/outputs/wiring.py:93` `wiring`
  - **Status:** The TODO's test names `regulator_fibre_kit` on `RF-REG-S12V5`; after ENG-150 the 14S `RF-PDB-S12S`'s 12 V 3 A output carries the kit, so assert the output voltage and OK state.
  - **Do:** Build ENG-146, ENG-150 and ENG-151 first or together, since they change the same functions; then approve the proof-state changes with `pytest tests/test_golden.py --update-golden`.
  - **Test:** In `tests/test_electrical_round.py`: `FIBRE` feeds `fibre_kit` from one output inside 9 to 28 V, proof OK; a 1.7 A `regulator_compute` swap is refused naming the computer's 25 W and its cameras; a load stating no power is UNVERIFIED.
  - **Doc:** docs/ENGINE.md "Geometry and electrical" and "Assembly, proofs, avionics, reliability"

- [ ] ENG-153 Every interface proof compares field with field
  - **Goal:** Each compatibility proof compares every field on both parts (a refuted one FAILs, an absent one is UNVERIFIED), with connector families and RF bands from sourced policy tables.
  - **Code:** `rotorforge_engine/compat/rules.py:111` `proofs`; `rotorforge_engine/electrical/sizing.py:78` `connector_check`; `rotorforge_engine/optimise/avionics.py:238` `antennas_for`; `rotorforge_engine/policy.py:84` `connector_limits_a`; `rotorforge_engine/outputs/evidence.py:425` `PROOF_FIELDS`
  - **Do:** Add the policy tables first, each in `value_sources` (connector limits by datasheet, antenna families with aliases, US RF bands from 47 CFR 2.106); last, move the compared-field table into `compat/rules.py` for `PROOF_FIELDS` and approve the goldens.
  - **Test:** Replacing `tests/test_proofs_explicit.py:47-52` (connector only), a test over every (interface, role, field) of the table gives UNVERIFIED for the field made absent and FAIL for a refuting value, never OK or no proof.
  - **Doc:** docs/ENGINE.md "Assembly, proofs, avionics, reliability" and "Policy"; docs/DATA.md "Components"

- [ ] ENG-154 Every refusal carries its numbers
  - **Goal:** Every refusal gives in figures the constraint, the asked value, the best possible over candidates passing every other check, the nearest build and each lever's passing value.
  - **Code:** `rotorforge_engine/engine.py:572` `_refuse`; `rotorforge_engine/engine.py:361` `_passes_under`; `rotorforge_engine/engine.py:377` `reevaluate`; `rotorforge_engine/engine.py:288` `build`; `rotorforge_engine/optimise/search.py:209` `evaluate`
  - **Status:** Partly done: budget, confidence and compatibility refusals carry figures, and `_passes_under` uses the build's seed; fallback branch, 'possible' sets, floors, `what_to_relax` and climb bound remain.
  - **Test:** `test_every_refusal_carries_its_numbers` in `tests/test_search_round.py`, over every failure mode: each figure of `asked`, `possible` and `what_to_relax` parses finite and positive, possible on the failing side, no lever at its bound.
  - **Doc:** docs/ENGINE.md "Search and engine", the `Engine.build` and `_refuse` paragraph

- [ ] ENG-155 The search prunes on the figures its checks use
  - **Goal:** The search prunes on the figures its checks read (derived floors, the powertrain's cell range, the assembled take-off mass, known prices), so no feasible build is lost.
  - **Code:** `rotorforge_engine/optimise/search.py:618` `enumerate_candidates`; `rotorforge_engine/optimise/search.py:209` `evaluate`; `rotorforge_engine/optimise/search.py:418` `_cells_range`; `rotorforge_engine/optimise/search.py:170` `_frame_for`; `rotorforge_engine/optimise/search.py:139` `_cost_of`
  - **Status:** The ESC filter is done (`rotorforge_engine/optimise/search.py:453` `_esc_need_a` uses the derived headroom) but no test pins it; the TODO's 22000 mAh transit case was not reproduced.
  - **Decide first:** Which airspeed the cruise authority check uses. Recommended, in DECISIONS.md section 3 (line 64): `v_cruise + max(dm.gust_ms, wind times headwind_fraction)`, never below the mission airspeed.
  - **Test:** `tests/test_search_round.py`: {fibre_human, 3 kg, 20 km, fibre 20 km, moderate, hover_share 0.05, no precision landing} builds at thrust-to-weight 1.3 to 1.68; a 12 to 14 cell powertrain builds at 12S; an unpriced part fails the budget.
  - **Doc:** docs/ENGINE.md "Search and engine" (`enumerate_candidates`) and "Margins and checks"

- [ ] ENG-156 Search breadth, ranking and reliability values in the policy
  - **Goal:** Search breadth, ranking and reliability-index values live in the policy, named when they bite; the hover band never rewards mass; a conflicted part stays out of best reliable.
  - **Code:** `rotorforge_engine/optimise/search.py:618` `enumerate_candidates`; `rotorforge_engine/optimise/search.py:858` `SCORE_WEIGHTS`; `rotorforge_engine/optimise/search.py:868` `rank`; `rotorforge_engine/optimise/reliability.py:78` `_reliability_index`; `rotorforge_engine/optimise/search.py:159` `_choose`
  - **Test:** `tests/test_policy_version.py`: each new key is described and in `default.json`; `tests/test_search_round.py`: a 1 g heavier copy of `RF-MOT-S2807` never outranks it; `tests/test_reliability_round.py`: a conflicted motor is never picked.
  - **Doc:** docs/ENGINE.md "Policy", "Search and engine" and the reliability bullet; docs/DATA.md "Components"

- [ ] ENG-157 Every uncertainty the confidence samples is a policy value with its source
  - **Goal:** Every one-sigma the Monte Carlo samples comes from a policy value or a policy-held provenance table, named with its meaning and basis on the result, and each is counted once.
  - **Code:** `rotorforge_engine/policy.py:172` `fallback_uncertainty`; `rotorforge_engine/physics/performance.py:144` `cruise_power_w`; `rotorforge_engine/assembly.py:258` `_build_rotor_unit`; `rotorforge_engine/schema/provenance.py:186` `relative_uncertainty`; `rotorforge_engine/confidence/montecarlo.py:31` `evaluate`
  - **Test:** `tests/test_confidence.py`: the 7 in build samples `power` at 0.08, not 0.17, and each `inputs_uncertainty` entry names its key or provenance; `tests/test_physics.py`: a fallback-efficiency cp0 carries `fallback_uncertainty` 0.20.
  - **Doc:** docs/ENGINE.md "Margins and checks" and "Physics"; docs/DATA.md "Provenance"

- [ ] ENG-158 No caps in the engine
  - **Goal:** Only physics caps an engine or intake figure: validation holds a part only for physics or unit errors, conductors fit any current, reserve and mission defaults are policy values.
  - **Code:** `rotorforge_engine/catalog/validate.py:51` `validate_motor`; `rotorforge_engine/catalog/validate.py:172` `cross_source_conflicts`; `rotorforge_engine/electrical/sizing.py:23` `wire_awg_for_current`; `rotorforge_engine/schema/requirements.py:88` `reserve_pct`; `rotorforge_engine/margins.py:50` `estimate_mission_minutes`
  - **Decide first:** When two sources conflict. Recommended, in DECISIONS.md section 6: only when their printed spans (`normalise.printed_span`) do not overlap, replacing the 8 % tolerance.
  - **Test:** `tests/test_geometry_electrical.py`: 450 A gets 34.6 mm² or more; `tests/test_ingest.py`: a 25000 KV motor passes the gate; `tests/test_lifetime.py`: `reserve_pct=60` is accepted; `tests/test_calc_match.py`: '30' and '30.4' g agree.
  - **Doc:** docs/DATA.md validation, ingestion, requirements; docs/ENGINE.md wire gauge, mission minutes

### Physics

- [ ] PHY-013 Blade count in the fallback figure of merit
  - **Goal:** The fallback figure of merit reads a policy blade factor fitted on measured tables, and `residual_report` gives the fallback's error per blade count.
  - **Code:** `rotorforge_engine/physics/propeller.py:62` `fallback_fm`; `rotorforge_engine/policy.py:135` `figure_of_merit_pitch_factor`; `rotorforge_engine/assembly.py:258` `_build_rotor_unit`; `rotorforge_engine/physics/validation.py:150` `residual_report`; `rotorforge_engine/physics/prop_validation.py:419` `fit_pitch_factor`
  - **Do:** Add a `blades` group to `residual_report` and pin today's medians first. Then fit `figure_of_merit_blade_factor` (1 at two blades) on same-motor, same-diameter table pairs with one set left out, and key the caches at `assembly.py:244` and `:307` on it.
  - **Test:** `tests/test_fm_pitch.py`: `residual_report` on `_manufacturer_tables()`, `_bench_cases()` and served EMAX tables pins n and median per blade count before and after; two-blade rows hold and three-blade gaps to two-blade do not grow.
  - **Doc:** `docs/ENGINE.md` Physics (Propeller), Validation of the fallback model, Policy (value count)
  - **Needs:** Widening only: T-Motor FPV tables from a `tmotor` discover and specs run on the KRC machine; the fit builds now on EMAX, KDE and bench.

- [ ] PHY-015 The table calibration window and current
  - **Goal:** ct0 and cp0 calibrate on points at or above `calibration_thrust_fraction_min` (recommended 0.28) of top thrust and, with Rm, Io and KV, on motor current, with row residuals.
  - **Code:** `rotorforge_engine/physics/propeller.py:145` `calibrate_from_table`; `rotorforge_engine/assembly.py:258` `_build_rotor_unit`; `rotorforge_engine/physics/validation.py:116` `coefficient_residuals`; `rotorforge_engine/outputs/evidence.py:1037` `_CALIBRATION`; `rotorforge_engine/policy.py:67` `hover_throttle_target_min`
  - **Test:** `tests/test_physics.py`: a part-duty table from `MotorModel(..., esc_r_ohm=...)` printing supply current gives cp0 within 1e-9; `tests_scrape/test_mqtb.py:515`: KingKong 6x4 window rows below 0.313, bench median row residual below 0.129.
  - **Doc:** `docs/ENGINE.md` Physics (Propeller, Rotor unit), Validation of the fallback model, Policy

- [ ] PHY-017 Hover current at the loaded pack
  - **Goal:** Hover current and duty come from the pack's loaded voltage behind the discharge's resistance, so every check and output reads the current the pack really gives.
  - **Code:** `rotorforge_engine/physics/battery.py:56` `PackModel.current_for_power`; `rotorforge_engine/physics/performance.py:123` `hover_state`; `rotorforge_engine/compat/rules.py:231` `proofs`; `rotorforge_engine/outputs/evidence.py:1821` `hover_duty_block`; `rotorforge_scrape/gated/ecalc_check.py:213` `cmd_report`
  - **Do:** Add the loaded root I = (V - sqrt(V^2 - 4 R P)) / (2 R) to `PackModel` and use it in `hover_state` and the burst check, with the duty scaled by V_nom / (V_nom - R I). Then regenerate the eCalc report offline with `cmd_report` and re-approve the goldens.
  - **Test:** `tests/test_ecalc_check.py`: `S08_3S`, `S08_4S`, `S08_ALT` via `calculator_residuals` on `_saved_run()` give 8.890, 8.819 and 9.695 A hover current, P / V_nom at zero resistance, and all three inside 15 % at `:551`.
  - **Doc:** `docs/ENGINE.md` Physics (Battery, Flight hover line), Validation of the fallback model (eCalc)

- [ ] PHY-018 Fibre mass per metre is never the whole spool
  - **Goal:** A fibre kit pays out at its published rate, else at one from its printed diameter and a sourced policy density, else nothing, the whole spool aboard and an UNVERIFIED proof.
  - **Code:** `rotorforge_engine/assembly.py:356` `assemble`, `:471` `cg_for`; `rotorforge_engine/schema/components.py:438` `FibreKit`; `rotorforge_scrape/adapters/manufacturers/lumenier.py:397` `_fibre_fields`; `rotorforge_engine/compat/rules.py:339` `proofs`; `rotorforge_engine/outputs/evidence.py:956` `FIBRE_G_PER_M_IN_PLACE`
  - **Test:** `tests/test_proofs_explicit.py:34`, synthetic 10 km kit: 0.08 g/m leaves a 210 g canister, diameter alone uses the policy density, neither leaves 1010 g and UNVERIFIED "Fibre payout"; `tests_scrape/test_pub_lumenier.py:276` files 0.26 mm.
  - **Doc:** `docs/ENGINE.md` Physics (Mass) and proof list; `docs/DATA.md` Components (fibre_kit row)
  - **Needs:** A sourced fibre density (a maker's datasheet saved on the KRC machine, or KRC weighing a length); the other two paths build now.

- [ ] PHY-019 The fallback figure of merit depends on tip speed
  - **Goal:** The fallback figure of merit carries a tip-speed term fitted on the UIUC points and read at the operating point, so small fast propellers are not held to an 8 to 148 m/s fit.
  - **Code:** `rotorforge_engine/physics/propeller.py:62` `fallback_fm`, `:84` `PropModel`; `rotorforge_engine/physics/prop_validation.py:419` `fit_pitch_factor`; `rotorforge_engine/physics/validation.py:103` `fallback_residuals`; `rotorforge_engine/policy.py:135` `figure_of_merit_pitch_factor`
  - **Status:** The TODO's +30.0 % bench bar is out of date (pre-PHY-012, with the removed 0.97 ESC efficiency); today's bar is +26.1 % at `tests/test_fm_pitch.py:630`.
  - **Do:** Build after PHY-020 (the fallback rpm's source). Fit log(FM_point / FM_fallback) against tip speed pi D n per UIUC file relative to its median point, nodes chosen leave-one-brand-out, then regenerate the report with `scripts/uiuc_sweep.py`.
  - **Test:** `tests/test_fm_pitch.py`: the bench 4 to 6 in fallback median on `_bench_cases()` is no further from zero than +26.1 %, leave-one-brand-out error stays at most 0.126 (`:742`), and the policy table equals the fit recomputed (as `:214`).
  - **Doc:** `docs/ENGINE.md` Physics (Propeller), Validation of the fallback model (bench, FM paragraph)

- [ ] PHY-020 `typical_ct0` from a sourced policy table
  - **Goal:** A propeller without ct0 gets its rpm from a policy ct0 table fitted on the UIUC static files, with source and meaning; where the table gives none, the duty is UNVERIFIED.
  - **Code:** `rotorforge_engine/physics/propeller.py:196` `typical_ct0`, `:84` `PropModel`; `rotorforge_engine/physics/rotor.py:288` `RotorUnit._model`; `rotorforge_engine/physics/prop_validation.py:419` `fit_pitch_factor`; `rotorforge_engine/policy.py:131` `figure_of_merit_by_diameter`
  - **Do:** Fit the table first (leave-one-brand-out, files without a blade count on the two-blade row), then carry it on `PropModel` as a separate estimate, never `ct0`, which switches on the coefficient model; regenerate the UIUC and eCalc reports last.
  - **Test:** `tests/test_physics_validation.py` beside `:50`: the policy ct0's rpm at each printed thrust from 40 % throttle has a median residual within 1 % on `_real_tables()` and the bench pages; `tests/test_evidence.py:798` names the key.
  - **Doc:** `docs/ENGINE.md` Policy, Physics (Rotor unit, Propeller), Validation of the fallback model

- [ ] PHY-021 A round trip in wind flies a headwind and a tailwind leg
  - **Goal:** A round trip flies out at V + W and back at |V - W| airspeed (ground speed V), turnaround and range-optimal speed solved on both legs, an empty return at the empty drag area.
  - **Code:** `rotorforge_engine/physics/performance.py:202` `simulate`, `:161` `_discharge`, `:266` `optimal_cruise_speed_ms`; `rotorforge_engine/optimise/search.py:196` `choose_cruise_speed`; `rotorforge_engine/policy.py:66` `headwind_fraction_round_trip`; `rotorforge_engine/assembly.py:356` `assemble`
  - **Do:** Key `_discharge`'s power cache on (mass, leg) first: it caches by mass alone, so a leg change at constant mass keeps the out leg's power. Retire `headwind_fraction_round_trip` with a policy version bump, then re-approve the goldens.
  - **Test:** `tests/test_physics.py` beside `:102` (stiff pack): round-trip range is E V / (P(V + W) + P(|V - W|)) within one step, today's at W = 0, the empty leg at the empty drag area; `tests/test_acceptance.py:77` gets the two-leg range.
  - **Doc:** `docs/ENGINE.md` Physics (Flight headwind sentence, Cruise speed), Policy (value count)

- [ ] PHY-022 Mission energy by phase
  - **Goal:** The pack pays for climb to cruise height, hover share and descent at policy speeds also written to the firmware; a mission with no range or endurance takes the simulated minutes.
  - **Code:** `rotorforge_engine/physics/performance.py:202` `simulate`, `:535` `max_climb_rate_ms`; `rotorforge_engine/schema/requirements.py:68` `RequirementSet`; `rotorforge_engine/margins.py:91` `derive`; `rotorforge_engine/optimise/search.py:209` `evaluate`; `rotorforge_engine/outputs/firmware.py:45` `ardupilot_params`
  - **Do:** Add `cruise_height_m` (policy default by mission class), `climb_speed_ms` and `descent_speed_ms` first. `evaluate` derives margins before it simulates, so split `derive` into the reserve and the minute-dependent margins and simulate between them.
  - **Test:** `tests/test_physics.py` (stiff pack): 100 m cruise height costs exactly the climb and descent energy, hover share h gives range E (1 - h) V / (h P_hover + (1 - h) P_cruise); `tests/test_lifetime.py:24`: simulated minutes, not 15.
  - **Doc:** `docs/ENGINE.md` Physics, Margins and checks, Outputs; `docs/DATA.md` Requirements and results

- [ ] PHY-023 The motor thermal check reads the winding current
  - **Goal:** The hover heat check compares the motor's winding current (about supply current over duty) with its rating, and the DC model follows the rating, copper temperature and speed.
  - **Code:** `rotorforge_engine/physics/rotor.py:43` `RotorState`, `:288` `_model`; `rotorforge_engine/physics/motor.py:26` `MotorModel`; `rotorforge_engine/physics/performance.py:123` `hover_state`; `rotorforge_engine/optimise/search.py:258` `evaluate`; `rotorforge_engine/compat/rules.py:255` `proofs`
  - **Do:** Carry the motor's own current on `RotorState` and `HoverState` first, the table path via a DC-model helper shared with PHY-015, then point `motor_thermal`, the proof and the Monte Carlo at it per motor with no avionics share; UNVERIFIED where none is known.
  - **Test:** `tests/test_margins_heat.py`: a test-only `RF-MOT-S2306` under the fraction on pack current but over it on winding current fails `motor_thermal` and its proof; `tests/test_physics.py:28`: Io 1.6 A at the 10 V no-load speed, more faster.
  - **Doc:** `docs/ENGINE.md` Physics (Motor bullet), Margins and checks (hover current fraction)

- [ ] PHY-024 Thrust tables matched by propeller and voltage
  - **Goal:** A build reads only its own propeller's tables (one policy rule for diameter, pitch, blades) inside its pack's voltage band, for performance, calibration and ratings.
  - **Code:** `rotorforge_engine/physics/rotor.py:164` `table_fits_prop`, `:846` `match_table`; `rotorforge_engine/assembly.py:258` `_build_rotor_unit`; `rotorforge_engine/optimise/search.py:513` `_published_thrust_g`; `rotorforge_engine/schema/components.py:79` `ThrustTable`
  - **Status:** Partly done: `motor_max_current` is gone (PHY-012) and ratings read only fitting tables; open: voltage band, calibration pitch, policy tolerances, `_published_thrust_g`, unstated blade counts.
  - **Do:** Use `table_fits_prop` everywhere and match on `ocv(reserve)` to `ocv(1.0)` through `build_rotor_unit`'s cache key; last, file `prop_blades` None where no count is stated, run `python -m rotorforge_scrape.cli reparse <source>` and promote.
  - **Test:** `tests/test_full_throttle.py` with `_kde_units` on KDE6213XF-108: a 24.5x8.1 2-blade 12S LiPo build matches the 50.4 V table, not 42.0 V; `tests/test_html_layouts.py:491`: a size without a blade count gives `prop_blades` None and no match.
  - **Doc:** `docs/ENGINE.md` Physics (Rotor unit); `docs/DATA.md` Components (ThrustTable), Ingestion rows

- [ ] PHY-025 The table path keeps the throttle and rpm
  - **Goal:** A table build reports and checks its hover throttle and rpm from the table, so the hover-duty check runs on it and the firmware seeds the aircraft's own hover throttle.
  - **Code:** `rotorforge_engine/physics/rotor.py:222` `_read_table_curve`, `:249` `_interp_table`; `rotorforge_engine/optimise/search.py:261` `evaluate`; `rotorforge_engine/compat/rules.py:111` `proofs`; `rotorforge_engine/outputs/firmware.py:28` `_hover_seed`; `rotorforge_sitl/harness/runner.py:143` `frame_json_from_build`
  - **Do:** Carry `rpm` and `throttle_pct` in the table curve first (rpm x sqrt(rho0 / rho); throttle x V_table / V_pack x that ratio). Before seeding `MOT_THST_HOVER` from `hover_duty`, check in ArduPilot's code whether it is throttle or thrust after `MOT_THST_EXPO`.
  - **Test:** `tests/test_acceptance.py:28` has `throttle_headroom` and a table `hover_duty`; `tests/test_physics_round.py`: 85 % hover fails `conservative`, passes `minimal`; `tests/test_outputs_round.py:283`: `MOT_THST_HOVER` ignores `thrust_derate`.
  - **Doc:** `docs/ENGINE.md` Physics (Rotor unit), Margins and checks, firmware row; `docs/SERVICE.md` SITL

- [ ] PHY-026 A thrust table carries its test conditions
  - **Goal:** Every thrust table carries the air it was measured in and is read at its own density (ISA sea level, named, when none is stated), and an estimate never pairs with measured power.
  - **Code:** `rotorforge_engine/schema/components.py:79` `ThrustTable`; `rotorforge_engine/catalog/ingest/kde_pdf.py:29` `parse_kde_performance`; `rotorforge_engine/physics/rotor.py:39` `TABLE_RHO`; `rotorforge_engine/assembly.py:258` `_build_rotor_unit`; `rotorforge_engine/physics/validation.py:150` `residual_report`
  - **Do:** Read KDE's footer as elevation and temperature (1010 hPa is sea-level-reduced) and file measured thrust with measured power; then replace `TABLE_RHO` by each figure's own density, run `python -m rotorforge_scrape.cli reparse kde`, promote and re-pin.
  - **Test:** `tests/test_ingest_real.py:23`: the 6213XF-108 27.5x8.9 2-blade 25.2 V top point is 2804 g at 10.8 A and 271 W, at 25 °C and 1066.8 m; `tests/test_ecalc_check.py:199`: KDE coefficients fit at the table's density, unstated tables at ISA.
  - **Doc:** `docs/DATA.md` Components, Ingestion (kde_pdf); `docs/ENGINE.md` Physics, Validation (18 tables)

- [ ] PHY-027 The pack model: capacity with temperature and discharge rate
  - **Goal:** The pack delivers its chemistry's capacity at flight temperature and current, takes resistance and nominal voltage from sourced policy tables, and stops at the first cell limit.
  - **Code:** `rotorforge_engine/physics/battery.py:10` `PackModel`, `:6` `V_NOM_PER_CELL`; `rotorforge_engine/physics/performance.py:161` `_discharge`; `rotorforge_engine/assembly.py:339` `build_pack`; `rotorforge_engine/policy.py:105` `default_ir_mohm_per_cell`; `rotorforge_engine/engine.py:717` `feasibility`
  - **Status:** The TODO is out of date: four equal voltage copies (`battery.py:6`, `rotorforge_engine/optimise/search.py:505`, `:736`, `rotorforge_engine/catalog/validate.py:124`), plus 3.7 V at `search.py:530`.
  - **Do:** Build the sourced voltage table, the resistance from eCalc's saved cells (private: `public_view` empties it, unknown is UNVERIFIED), the cell-voltage end and the OCV^2 / (4 R) refusal first; capacity derates on records' own figures until a table is sourced.
  - **Test:** `tests/test_physics.py:67`: -10 °C delivers fewer Ah than 25 °C under a test table, a high `v_min_per_cell` ends early naming it, over OCV^2 / (4 R) fails with both powers; `tests/test_acceptance.py:133`: finite `max_endurance_min`.
  - **Doc:** `docs/ENGINE.md` Physics (Battery), Outputs (firmware); `docs/DATA.md` Components (battery row)
  - **Needs:** A capacity table by temperature and C rate: a maker's datasheet captured on the KRC machine, or eCalc data on the owner's membership.

- [ ] PHY-028 Fallback motor figures with sources
  - **Goal:** Each figure the motor model assumes without Rm and Io (terminal drop, full-throttle droop, efficiency) is a sourced policy table by motor size, named in notes, else UNVERIFIED.
  - **Code:** `rotorforge_engine/physics/motor.py:32` `MotorModel`, `:69` `operating_point`, `:96` `max_rpm_at_voltage`; `rotorforge_engine/physics/propeller.py:145` `calibrate_from_table`; `rotorforge_engine/policy.py:150` `electrical_efficiency_fallback`; `rotorforge_engine/catalog/ingest/html_tables.py:1145` `_heading_prop`
  - **Status:** The TODO's -32 % is out of date: the EMAX under-4-in fallback median reads -18.6 % over 186 points (E3 1303 -27.9 %, E3 1404 -9.9 %).
  - **Do:** Keep printed torque on `ThrustPoint`, excerpt the E3 1303 and 1404 load tests from `catalog_data/raw/emaxmodel.com/` into `tests_scrape/fixtures/emaxmodel.com/` and make `_heading_prop` read their captions; then fit by motor size and replace the literals.
  - **Test:** `tests/test_full_throttle.py:856`: a rotor without Rm and Io names the efficiency, drop and droop keys in its notes; `tests/test_physics_validation.py:50`: on the saved EMAX excerpt the under-4-in median and each page's sit within 0.20.
  - **Doc:** `docs/ENGINE.md` Physics (Motor), Validation (EMAX leg); `tests_scrape/fixtures/README.md` rows

- [ ] PHY-029 Altitude in the standard atmosphere
  - **Goal:** The service ceiling follows the ISA lapse from the user's temperature, tip Mach reads full charge at cruise airspeed, and a part's `max_altitude_m` refuses missions above it.
  - **Code:** `rotorforge_engine/physics/atmosphere.py:46` `altitude_for_density`; `rotorforge_engine/physics/performance.py:564` `service_ceiling_m`; `rotorforge_engine/physics/rotor.py:838` `tip_mach`; `rotorforge_engine/optimise/search.py:209` `evaluate`; `rotorforge_engine/engine.py:572` `_refuse`
  - **Test:** `tests/test_physics.py:23`: the 25 °C ceiling is 817 m above the isothermal one at density ratio 0.6; `tests/test_physics_round.py:51`: tip Mach rises with cruise airspeed, `RF-MOT-S2306` rated 3000 m refuses `altitude_m` 4000 naming it.
  - **Doc:** `docs/ENGINE.md` Physics (Atmosphere), Margins and checks (altitude check, tip Mach basis)

- [ ] PHY-030 Motor-out on a hexa proves the firmware's layout
  - **Goal:** A motor-out hexa is proved on its firmware's spin order, each single failure allocated over five derated rotors for thrust, roll, pitch and yaw, and a yaw loss is reported.
  - **Code:** `rotorforge_engine/optimise/search.py:247` `evaluate`; `rotorforge_engine/geometry/layout.py:37` `geometry_for`; `rotorforge_engine/compat/rules.py:273` `proofs`; `rotorforge_engine/policy.py:217` `motor_out_twr`; `rotorforge_engine/outputs/firmware.py:45` `ardupilot_params`
  - **Decide first:** `DECISIONS.md` section 2, recommended: motor-out passes on thrust, roll and pitch held after any single failure at `motor_out_twr`; yaw is a WARN per failure naming the order that holds most (PPNNPN, 4 of 6).
  - **Do:** Before choosing a spin order, confirm how ArduPilot and PX4 take a custom one; the firmware keeps hexa X until then. Read Du, Quan, Yang and Cai (Journal of Guidance, Control, and Dynamics, 2015) before citing it.
  - **Test:** `tests/test_physics_validation.py:30`, replaced: on PNPNPN every failure leaves a one-sided yaw range, reported with the yaw moment each way; PPNNPN holds yaw for 4 of 6; yaw ignored, PNPNPN gives the four-rotor thrust.
  - **Doc:** `docs/ENGINE.md` Margins and checks, Outputs (firmware); `docs/TESTING.md` Motor-out tolerance row

- [ ] PHY-031 Forward-flight propeller curves are used
  - **Goal:** In cruise, a propeller with measured advance-ratio curves gives thrust and power at its axial advance ratio, not static times the Glauert ratio, and notes name the path.
  - **Code:** `rotorforge_engine/physics/propeller.py:84` `PropModel`; `rotorforge_engine/physics/performance.py:144` `cruise_power_w`; `rotorforge_engine/assembly.py:258` `_build_rotor_unit`; `rotorforge_engine/physics/rotor.py:312` `state_for_thrust`; `rotorforge_engine/outputs/evidence.py:2001` `performance_section`
  - **Do:** Build it before CAT-043 on the saved UIUC fixtures; served builds use it once CAT-043 joins UIUC curves to manufacturer propellers.
  - **Test:** `tests/test_physics.py` beside `:110`: a `PropModel` from the saved UIUC APC SF 8x3.8 files gives cruise power CP(J) rho n^3 D^5 at the solved J through the motor model with a note naming the curve; without curves, today's figure.
  - **Doc:** `docs/ENGINE.md` Physics (Flight bullet)

### Catalogue and data

- [ ] CAT-012 Image transcription validated on T-Motor's table pictures
  - **Goal:** Three or more uav-en table pictures agree with the store HTML tables of the same motors on at least 98 % of numeric cells within 2 %, in a saved report, before `tmotor_uav` runs.
  - **Code:** `rotorforge_scrape/gated/__main__.py:36` `cmd_validate_images()`; `rotorforge_scrape/gated/anthropic_api.py:100` `validation_run()`; `rotorforge_scrape/adapters/manufacturers/tmotor.py:278` `TMOTOR_UAV`; `rotorforge_scrape/gated/__init__.py:94` the `anthropic_api` step
  - **Status:** Harness built and tested (`tests_scrape/test_gated.py:112`); store tables exist for all seven pictured motors, but only one picture has a parsed file and five places already call the route validated.
  - **Do:** Write one parsed file per picture from `catalog_data/candidates/tmotor_20261122T043009_reparse.json`, add `--out` so `validate-images` saves its report, run on the KRC machine, then set `TMOTOR_UAV` built only on a pass; fix the five stale claims either way.
  - **Test:** In `tests_scrape/test_tmotor.py`: saved transcriptions through `validation_run(transcriber=...)` on the store excerpts match the report (three or more pairs, at least 0.98); `tests_scrape/test_tmotor.py:89` asserts `status == "built"`.
  - **Doc:** docs/SOURCES.md, when the source's state changes; `docs/DATA.md` "Ingestion", `image_table.py` row
  - **Needs:** `ANTHROPIC_API_KEY` on the KRC machine (paid, about 11 cents) and the seven pictures under its `catalog_data/raw/images/`.

- [ ] CAT-013 eCalc read: twenty motors' Rm and Io joined to the maker's motors
  - **Goal:** Manufacturer motors that state no winding resistance or no-load current carry eCalc's figures under their own ids (derivation `read_calculator`, licence `private_use`).
  - **Code:** `rotorforge_scrape/gated/ecalc.py:763` `read_motor_database()`; `rotorforge_engine/catalog/ingest/calc_match.py:445` `targets_for_calculator()`; `rotorforge_scrape/gated/__init__.py:75` `ecalc` `blocked_items`; `tests_scrape/test_gated.py:50` and `tests_scrape/test_gated.py:59` (assertions naming CAT-013)
  - **Status:** Done as the TODO words it (`tests/test_calc_match.py:321` proves the merge), but only the XING 1303 gained figures; the targeted read of the 39 served motors lacking `rm_ohm` or `io_a` never ran.
  - **Do:** On the KRC machine pass the 39 motors of `catalog_data/sourced/components.json` to `targets_for_calculator()`, run `read_motor_database(..., targets=...)`, promote, cut two joined motors into `tests/fixtures/ingest/calc_match/` and set `blocked_items` to `()`.
  - **Test:** In `tests/test_calc_match.py`: promote over the new excerpt gives maker ids `rm_ohm` and `io_a` citing eCalc with derivation `read_calculator` and licence `private_use`, `kv` stays the maker's, and `Catalogue.public_view()` leaves them out.
  - **Doc:** docs/ACQUISITION.md "Gated sources" (the eCalc reader)
  - **Needs:** The eCalc membership on the KRC machine: `ECALC_USER` and `ECALC_PASSWORD` in its `.env`, and Chrome for undetected-chromedriver.

- [ ] CAT-026 Battery synonyms in the normaliser
  - **Goal:** A pack page's keys 'Cell Count', 'Nominal Voltage', 'Discharge Rating', 'Output Connector' and 'Approx. Weight' file cells, C rating, connector and mass, so CNHL's packs promote.
  - **Code:** `rotorforge_engine/catalog/ingest/normalise.py:59` `cells` synonyms; `rotorforge_engine/catalog/ingest/normalise.py:133` `_QUALIFIER`; `rotorforge_engine/catalog/ingest/normalise.py:431` `pack_count()`; `rotorforge_scrape/adapters/manufacturers/cnhl.py:56` `without_column_tables()`
  - **Status:** Done in code (commit cee42fd) and never removed from TODO: `tests_scrape/test_normalise.py:124` reads the saved CNHL Speedy Pizza page to a battery that promotes.
  - **Do:** Confirm `pytest -q tests/test_normalise.py tests_scrape/test_normalise.py` passes, name the battery keys in the `normalise.py` row and in the CNHL row in place of 'CAT-026', and remove the item from `docs/TODO.md` (line 39).
  - **Test:** Already present: `tests_scrape/test_normalise.py:124` (2200 mAh, 6 cells, 120 C, XT60, 315 g, LiPo, promotes), `tests_scrape/test_normalise.py:142` and `tests/test_normalise.py:303`.
  - **Doc:** `docs/DATA.md` "Ingestion", `normalise.py` row; docs/SOURCES.md, when the source's state changes

- [ ] CAT-027 Propeller sizes to diameter, pitch and blades
  - **Goal:** A propeller's size line and its maker's title file `diameter_in`, `pitch_in` and `blades` as printed, so a propeller promotes with a sourced size and blade count.
  - **Code:** `rotorforge_engine/catalog/ingest/normalise.py:122` size keys; `rotorforge_engine/catalog/ingest/normalise.py:1972` `_derive_size()`; `rotorforge_engine/catalog/ingest/normalise.py:2312` `derive_fields()`; `rotorforge_engine/catalog/ingest/normalise.py:495` `printed_size()`
  - **Status:** Done in code (commit cee42fd), proved by `tests/test_normalise.py:161`; the TODO is wrong on 'T36X3X3': beside HQProp's title it reads 3.6 x 3 x 3, alone 36 x 3 x 3, which the validator refuses.
  - **Do:** Confirm `pytest -q tests/test_normalise.py` passes, add to the `normalise.py` row of `docs/DATA.md` that sizes read as printed, a form without its decimal points reads nothing and a disputed field is left out with a note; remove the item from `docs/TODO.md`.
  - **Test:** Already present: `tests/test_normalise.py:161` asserts 'Prop Size: 5x4.3x3' gives 5, 4.3 and 3, and 'Size: T36X3X3' beside the HQProp title gives 3.6, 3 and 3 with the line kept raw.
  - **Doc:** `docs/DATA.md` "Ingestion", the `normalise.py` row

- [ ] CAT-033 iFlight synonyms and one candidate per KV variant
  - **Goal:** iFlight's motor pages file Rm ('interphase resistance'), cells ('input volts') and power ('max watt'), and a page listing two KVs gives one candidate per KV with its own figures.
  - **Code:** `rotorforge_engine/catalog/ingest/normalise.py:31` 'interphase resistance'; `rotorforge_engine/catalog/ingest/normalise.py:59` 'input volts'; `rotorforge_engine/catalog/ingest/normalise.py:1513` `split_kv_variants()`; `rotorforge_engine/catalog/ingest/fetch.py:272` `ingest_capture_variants()`
  - **Status:** Done in code (commit cee42fd): `tests_scrape/test_normalise.py:155` reads the saved XING2 2207 page to one candidate per KV with its own Rm and power and no cells from its voltages.
  - **Do:** Confirm `pytest -q tests/test_normalise.py tests_scrape/test_normalise.py` passes, describe the keys and the per-KV split in `docs/DATA.md` and the iFlight row of docs/SOURCES.md, when the source's state changes
  - **Test:** Already present: `tests_scrape/test_normalise.py:155` asserts MPNs 'XING2 2207 1855KV' and 'XING2 2207 2755KV', Rm 0.05 and 0.0415 ohm, power 841.9 and 645.6 W and no cells; `tests_scrape/test_normalise.py:178` runs it through the jobs.
  - **Doc:** `docs/DATA.md` "Ingestion", `normalise.py` row; docs/SOURCES.md, when the source's state changes

- [ ] CAT-043 UIUC wind-tunnel coefficients join the propeller they measured
  - **Goal:** A propeller UIUC measured carries its `ct0`, `cp0` and J curves under the maker's id with UIUC's provenance, over APC's simulated PER3 figures; a UIUC record is never a part.
  - **Code:** `rotorforge_engine/catalog/ingest/promote.py:699` `plan_promotion()`; `rotorforge_engine/catalog/ingest/calc_match.py:339` `match()`; `rotorforge_engine/catalog/ingest/apc_dat.py:146` `read_per3()` (add 'Simulation Date' to the notes); `rotorforge_scrape/adapters/databases/uiuc.py:36` docstring (wrong today)
  - **Decide first:** DECISIONS.md section 6: a database measurement (UIUC, miniquadtestbench) joins the one maker record of equal values, never alone; a wind-tunnel figure outranks a maker's simulation; a key two parts share stays unmatched.
  - **Do:** Build the join beside `calc_match` on brand, `diameter_in`, `pitch_in` and `blades`, run it in `plan_promotion()` after line 733, give propellers a `("propeller", brand)` key in `_touches()`, then run `scripts/uiuc_candidates.py` offline and promote.
  - **Test:** In `tests_scrape/test_uiuc_sizes.py`: a new `PER3_13x65E_excerpt.txt`, its feed product and UIUC's `apce_13x65_static_0537od.txt` give one part under APC's id with UIUC's `ct0` and `cp0`; an unmatched UIUC record is in `not_promoted`.
  - **Doc:** `docs/DATA.md` promote step 4, matching table and `uiuc_dat.py` row; docs/SOURCES.md, when the source's state changes

- [ ] CAT-044 Bench records join the maker's motor
  - **Goal:** A miniquadtestbench test of a catalogue motor adds its thrust tables and any field the maker omits under the maker's id, each table citing its own source, never a part of its own.
  - **Code:** `rotorforge_engine/catalog/ingest/calc_match.py:273` `is_calculator_record()`; `rotorforge_engine/catalog/ingest/calc_match.py:339` `match()`; `rotorforge_engine/catalog/ingest/calc_match.py:385` `merge_calculator()`; `rotorforge_engine/catalog/ingest/promote.py:699` `plan_promotion()`
  - **Decide first:** CAT-043's rule in DECISIONS.md section 6 comes first: a database measurement joins the one maker record it matches by equal values and is never promoted alone.
  - **Do:** Mark bench records by the `miniquadtestbench.com` register row, join with `match()` over `manufacturer_motors()`, append the tables to the maker's (`merge_calculator()` would drop them), and set them apart in `plan_promotion()` after line 733.
  - **Test:** In `tests_scrape/test_mqtb.py`: the uid 95 and uid 32 excerpts with a maker record of that motor give one part under the maker's id with the bench's 8 or 9 tables, each citing its own source; without one, 'no candidate' in `not_promoted`.
  - **Doc:** `docs/DATA.md` "Ingestion": promote step 4, matching table; docs/SOURCES.md, when the source's state changes
  - **Needs:** A KRC capture of the EMAX RS2205S or T-Motor F80 maker page; meanwhile a constructed record in `tests/fixtures/ingest/bench_join/`.

- [ ] CAT-045 A pair the normaliser cannot read is never dropped
  - **Goal:** Every pair a page states that the record does not file stays on the written record, key and value whole, and a pair whose key names a field carries the reason it was not read.
  - **Code:** `rotorforge_engine/catalog/ingest/base.py:127` `to_component_dict()` cut; `rotorforge_engine/catalog/ingest/fetch.py:327` `_read_images()`; `rotorforge_engine/catalog/ingest/normalise.py:2312` `derive_fields()`; `rotorforge_engine/catalog/ingest/pdf_tables.py:121` `parse_pdf()`
  - **Status:** Partly done: unread pairs stay in `unmapped` (`tests/test_normalise.py:695`), but no reason is noted, and three drops remain (the 500-character cut, transcribed pairs, PDF and image size lines).
  - **Do:** Describe the rule in `docs/DATA.md` first, add `unread_reason(field, key, value, category)` feeding a new `Derived.unread` that `_derive()` writes as notes, stop the three drops, then update the copy of the cut at `tests_scrape/test_acq_jobs.py:426`.
  - **Test:** In `tests/test_normalise.py`: 'Dimension: φ29.08*32.6mm', 'Max Power: 25mW' and 'Weight: TBD' stay unmapped and `derive_fields().unread[key]` gives field and reason; `tests_scrape/test_pub_cubepilot.py`: the HERE 4 notes keep all 21 pairs.
  - **Doc:** `docs/DATA.md` "Ingestion": the paragraph above the module table and the `normalise.py` row

- [ ] CAT-046 Variant records for documentation pages that cover several products
  - **Goal:** Holybro's GPS families, RTK sets, power modules and airspeed sensors give one candidate per product under the publisher's names, each with its own mass, instead of 22 held pages.
  - **Code:** `rotorforge_scrape/adapters/manufacturers/holybro.py:117` `index_entries()`; `rotorforge_engine/catalog/ingest/markdown_specs.py:405` `normalise_statements()`; `rotorforge_engine/catalog/ingest/markdown_specs.py:288` `_row_pairs()`; `rotorforge_engine/catalog/ingest/fetch.py:97` `_markdown_variants()`
  - **Decide first:** DECISIONS.md section 6: a page documenting several products gives one record per product, MPN `<part MPN> (<variant>)` and name `<part name> (<variant>)`, each field read only from statements tied to that product.
  - **Do:** Save the 22 pages with a `holybro` discover and specs run on the KRC machine and cut the Standard M10/M9N/M8N GPS excerpt; read how it ties statements to products, then teach `normalise_statements()` that layout and file the pages with their products.
  - **Test:** In `tests_scrape/test_gitbook.py`: the GPS family page through `HOLYBRO.parse_many` gives MPN 'STANDARD-M10-M9N-M8N-GPS (<variant>)' for M10, M9N and M8N, each with its own printed `mass_g` and no receiver's figure on another's record.
  - **Doc:** `docs/DATA.md` "Ingestion"; docs/SOURCES.md, when the source's state changes; `docs/ACQUISITION.md` frontier section
  - **Needs:** A `holybro` discover and specs run on the KRC machine (network) to save the 22 pages; no excerpt of them exists yet.

- [ ] CAT-047 No digit caps in the shared normaliser
  - **Goal:** Every reader of the shared normaliser reads a figure whole, so a 120 in propeller, a 100-cell pack or a 120 mm mount pattern reads as printed (CLAUDE.md section 2 rule 2).
  - **Code:** `rotorforge_engine/catalog/ingest/normalise.py:246` `_INCH`; `rotorforge_engine/catalog/ingest/normalise.py:441` `stator_from_code()`; `rotorforge_engine/catalog/ingest/normalise.py:453` `mount_pattern()`; `rotorforge_engine/catalog/ingest/normalise.py:560` `prop_size()`
  - **Status:** Done in code (commit cee42fd): `tests/test_normalise.py:547` asserts every 'uncapped_figures' input of `tests/fixtures/ingest/normaliser_forms.json` reads whole.
  - **Do:** Confirm `pytest -q tests/test_normalise.py tests_scrape/test_normalise.py` passes, add to the `normalise.py` row of `docs/DATA.md` that a figure is read whole and a four-digit stator or propeller code reads as a code, and remove the item from `docs/TODO.md`.
  - **Test:** Already present: `tests/test_normalise.py:547` (`prop_size('120x40')`, `cells_range('100S')` and `mount_pattern('120x120')` read whole, '2306' and '5146' read as codes) and `tests/test_normalise.py:567`.
  - **Doc:** `docs/DATA.md` "Ingestion", the `normalise.py` row

- [ ] CAT-048 IMU part numbers read whole from a board page
  - **Goal:** A firmware project's board page gives each IMU part number whole, its letter suffix kept, once however many spellings the page uses, so the `imus` field is right or absent.
  - **Code:** `rotorforge_engine/catalog/ingest/firmware_targets.py:173` `_IMU_FAMILY`; `rotorforge_engine/catalog/ingest/firmware_targets.py:174` `_IMU_PART`; `rotorforge_engine/catalog/ingest/firmware_targets.py:804` `imu_key`; `rotorforge_engine/catalog/ingest/firmware_targets.py:810` `board_page_facts`
  - **Status:** Done in code and the TODO text describes the old behaviour: `tests/test_imu_names.py:46` proves the saved PX4 board pages give every IMU part number whole and once.
  - **Do:** Confirm `pytest -q tests/test_imu_names.py tests_scrape/test_imu_names.py` passes, add to the `firmware_targets.py` row (`docs/DATA.md:119`) that board pages give IMU part numbers whole, once per sensor, or `imus_unread`; remove the item from `docs/TODO.md`.
  - **Test:** Already present: `tests/test_imu_names.py:46` asserts ['BMI088', 'ICM-42688P'] on FlyCore, three sensors on Cube Orange+ and one on MicoAir743-Lite; `tests/test_imu_names.py:63` and `tests/test_imu_names.py:92` cover SCH16T and LSM6DSO.
  - **Doc:** `docs/DATA.md` "Ingestion" table, the `firmware_targets.py` row

- [ ] CAT-049 The sourced gate reaches every record a build uses
  - **Goal:** No unsourced value reaches a build by a side door: a swap, a record nested in a stack or powertrain, a thrust table, or an unsourced record merged into a sourced one.
  - **Code:** `rotorforge_engine/engine.py:415` `Engine._selection_from`; `rotorforge_engine/schema/components.py:411` `Stack.unsourced_fields`; `rotorforge_engine/schema/components.py:304` `Powertrain`; `rotorforge_engine/assembly.py:208` `_prov_unc`; `rotorforge_engine/catalog/ingest/promote.py:699` `plan_promotion`
  - **Do:** With the nested check, give the nested `fc` and `esc` of the synthetic stacks (`tests/fixtures/synthetic_catalogue.py:192` `st_f405` and `:194` `st_mini`) the fixture source's provenance so the goldens stay; drop the parent fallback of `part_fields`.
  - **Test:** In `tests/`: `test_search_round.py` refuses unsourced or wrong-category swaps, `test_avionics_links.py` an unsourced nested `fc`, `test_catalogue_round.py` keeps per-table `source_id`, `test_one_record_per_part.py` promotes RF-VTX-184A2457.
  - **Doc:** `docs/DATA.md` "Components", promote steps 3 and 5; `docs/ENGINE.md` "Search and engine"

- [ ] CAT-050 The catalogue hash covers the sources
  - **Goal:** `Catalogue.hash` also covers every source's id, publisher class and licence (sorted by id), so a source change that changes the gate or the public view changes the hash and run id.
  - **Code:** `rotorforge_engine/catalog/store.py:235` `Catalogue.hash`; `rotorforge_engine/engine.py:262` `Engine.run_meta`; `rotorforge_engine/catalog/store.py:46` `add_source`; `tests_db/test_db.py:96` `test_catalogue_round_trip_hash_and_stats_equal`
  - **Test:** Beside `tests/test_search_round.py:536`: setting the fixture source to `PublisherClass.UNSOURCED` with `cat.add_source` changes `cat.hash()` and the run id, restoring it restores both, and a licence change alone changes the hash.
  - **Doc:** `docs/DATA.md` "Catalogue store and validation" (`hash`, line 88)

- [ ] CAT-051 A source's publisher and class come from the register
  - **Goal:** A source's publisher and publisher class are the ones its register row records, so no store page, CDN file or distributor page counts as manufacturer documentation by declaration.
  - **Code:** `rotorforge_engine/catalog/access.py:94` `licence_from_register` (add a sibling); `rotorforge_scrape/http.py:427` `apply_rule`; `rotorforge_engine/catalog/ingest/cli.py:58` `cmd_file`; `rotorforge_scrape/cli.py:63` `cmd_fetch`; `rotorforge_api/routes/ingest.py:26` `upload_candidates`
  - **Do:** Fix `catalog_data/access_register.json` first or every APC part is held: apcprop.com `manufacturer` (recommended), raw.githubusercontent.com publisher 'Betaflight (targets on GitHub)', amazon.com `store`, cdn.shopify.com a file host, sunnyskyusa.com `store`.
  - **Test:** Beside `tests/test_catalogue_round.py:200`: `file` on a readymaderc.com page declared `manufacturer` returns 2, writes nothing, prints the row; a kdedirect.com page from 'KDE Direct' is written; extend `tests_scrape/test_adapters.py:317`.
  - **Doc:** `docs/ACQUISITION.md` "Access and cost register"; docs/SOURCES.md, when the source's state changes; `docs/DATA.md` `access.py`

- [ ] CAT-053 Field evidence: every field names the text it was read from
  - **Goal:** Every stated or parsed field of a sourced part carries the exact text it was read from, and promote proves that text is in the saved capture and reads back to the stored value.
  - **Code:** `rotorforge_engine/schema/provenance.py:150` `FieldProvenance`; `rotorforge_engine/catalog/ingest/base.py:62` `CandidateRecord`; `rotorforge_engine/catalog/ingest/html_tables.py:994` `typed_fields`; `rotorforge_engine/catalog/ingest/promote.py:557` `gate`; `rotorforge_engine/catalog/ingest/cli.py:125` `cmd_promote`
  - **Do:** Add `FieldProvenance.evidence` and have every reader record its text, add a figure reader independent of `normalise.py`, give `plan_promotion` a capture reader, then reparse every source before switching the check on, or every older record holds its part.
  - **Test:** Beside `tests_scrape/test_provenance_verify.py:231`: every stated or parsed field of the saved KDE, T-Motor, RunCam and Holybro pages carries evidence found in its capture and promotes; a hand-edited `mass_g` or a cut line holds the part.
  - **Doc:** `docs/DATA.md` "Provenance" and promote step 5; `docs/ACQUISITION.md` "Provenance re-verification"

- [ ] CAT-054 Category check: a part's category named by its own page
  - **Goal:** A part is filed under the category its page names and its fields fit, so a host's word, a stale frontier entry or a misread never puts a propeller or a tool in a build as a motor.
  - **Code:** `rotorforge_scrape/jobs.py:349` `name_record`; `rotorforge_scrape/adapters/base.py:220` `name_from_page`; `rotorforge_engine/catalog/ingest/fetch.py:152` `_ingest`; `rotorforge_engine/catalog/ingest/promote.py:643` `category_reasons`; `rotorforge_engine/catalog/ingest/promote.py:85` `INGEST_ONLY_KEYS`
  - **Status:** Partly done at parse: a page that names no part is held (`tests_scrape/test_catalogue_repairs.py:108`), but no candidate records its page's category and promote never compares it with the filed one.
  - **Do:** Record each candidate's page reading (category, `named_by` and its text) as an ingest-only key beside `capture`, add the field fit in `_ingest`, add `page_category_reasons` beside `category_reasons`, then reparse every source before promoting.
  - **Test:** In `tests_scrape/test_host_category.py`: the T9545-B page filed as `motor` reads 'propeller' and `plan_promotion` holds it naming both; `tests/test_one_record_per_part.py` holds V LINK with "filed as motor; its page names no part".
  - **Doc:** `docs/DATA.md` "Ingestion" promote step 6; `docs/ACQUISITION.md` "Discovery and the frontier"

- [ ] CAT-061 Happymodel AIO boards filed as stacks with their parts
  - **Goal:** A Happymodel AIO board whose post prints its flight controller and ESC sections becomes a stack with real nested `fc` and `esc` records and its receiver.
  - **Code:** `rotorforge_scrape/adapters/manufacturers/happymodel.py:886` `HappymodelAdapter.parse_specs`; `rotorforge_scrape/adapters/manufacturers/happymodel.py:598` `hold_reasons`; `rotorforge_scrape/adapters/manufacturers/happymodel.py:759` `file_carried`; `rotorforge_engine/schema/components.py:396` `Stack`
  - **Status:** The TODO's test cannot pass: the saved Pancake post prints no ESC and is a flight controller, and no captured Happymodel ELRS board prints a fileable stack mass, so no stack passes the gate yet.
  - **Do:** Rewrite the item's test in `docs/TODO.md` (line 84) first; then split the post by its section headings, nest the FC and ESC sections with per-field provenance, keep every other hold (the stack's mass stays unread), and save a CrazyF405HD ELRS excerpt.
  - **Test:** Beside `tests_scrape/test_pub_happymodel.py:835`: the TeenyF4 Pro post parses to a `Stack` whose `fc` (2.2 g, STM32F405RGT6) and `esc` (5 A, 7 A peak, 4 channels) carry their own provenance, held only for 'mass_g'.
  - **Doc:** docs/SOURCES.md, when the source's state changes

- [ ] CAT-062 A firmware project's board page names the board's maker
  - **Goal:** A board ArduPilot or PX4 documents is filed under its maker and its own name, so boards held for their project brand can be served and one board from both projects is one part.
  - **Code:** `rotorforge_scrape/adapters/databases/firmware_boards.py:60` `board_page_candidate`; `rotorforge_scrape/adapters/databases/ardupilot.py:62` `ArduPilotAdapter.parse_specs`; `rotorforge_scrape/adapters/databases/px4.py:70` `PX4Adapter.parse_specs`; `rotorforge_engine/catalog/ingest/merge.py:53` `merge_candidates`
  - **Status:** The TODO's count is out of date: 54 boards are held for their project brand alone (25 ArduPilot, 29 PX4), not 53.
  - **Do:** Save excerpts of the two Nora captures first; then take the brand from the board's name only when the article or the register names that maker, the MPN from the rest of the name (never the slug), and `firmware_support` from every read.
  - **Test:** Beside `tests_scrape/test_firmware.py:206`: both Nora pages give brand 'CUAV', MPN 'Nora' and one id, and `plan_promotion` promotes one component with `firmware_support` ['ardupilot', 'px4'] and `source_conflict` set (75 against 101 g).
  - **Doc:** `docs/ACQUISITION.md` "Package"; `docs/DATA.md` `maker_reasons`; docs/SOURCES.md, when the source's state changes

- [ ] CAT-064 FPV motors that state no propeller range pair with no propeller
  - **Goal:** FPV motors pair with propellers on their maker's evidence, test-table pictures or a printed recommended propeller, and a refusal names the motors lacking it.
  - **Code:** `rotorforge_engine/optimise/search.py:396` `_props_for_motor`; `rotorforge_engine/optimise/search.py:708` `enumerate_candidates`; `rotorforge_scrape/adapters/manufacturers/iflight.py:104` `IFLIGHT`; `rotorforge_scrape/adapters/manufacturers/tmotor.py:244` `table_images`
  - **Status:** The TODO's count is out of date: of 33 served motors under 80 g, 20 state no propeller range and no thrust table, and the search drops them without a `skipped` line.
  - **Do:** Decide in the docs/ACQUISITION.md "Gated sources" (the picture route); then add the iFlight hook, the propeller reader and the skipped line.
  - **Test:** Beside `tests_scrape/test_manufacturers_a.py:73`: `IFLIGHT.table_images` lists XING2 2207's pictures, a test transcriber gives `extracted_image` tables; `tests/test_search_round.py`, `tests/test_acceptance.py` name motors without evidence.
  - **Doc:** docs/ACQUISITION.md "Gated sources" (the picture route); `docs/ENGINE.md` "Search and engine"
  - **Needs:** `ANTHROPIC_API_KEY` on the KRC machine (the `anthropic_api` gate), and that machine to fetch the pictures and run the validation.

- [ ] DAT-029 Startup reconciliation between the sourced directory and the database
  - **Goal:** After a restart the service serves what its last promote decided, and a promote pass never throws away evidence the database never saw, so a withdrawn part stays withdrawn.
  - **Code:** `rotorforge_api/main.py:86` `startup`; `rotorforge_db/repo/candidates.py:234` `CandidateRepo.promote`; `rotorforge_db/repo/candidates.py:151` `CandidateRepo.add_many`; `rotorforge_api/settings.py:36` `candidates_dir` beside `seed_on_start`; `rotorforge_engine/catalog/ingest/promote.py:190` `Evidence.replaces`
  - **Decide first:** `DECISIONS.md:171`, recommended: the database decides every id it stores (`held` or `retired` is not served), the directory serves only ids it lacks, and a pass overwrites a `sourced` row only when `replaces` holds.
  - **Do:** Seed `catalog_data/candidates/` into the `candidates` table at startup under `seed_on_start` and run one promote pass, then take `held` or `retired` ids out of the loaded directory, and make `CandidateRepo.promote` keep a stored row that `replaces` rejects.
  - **Test:** In `tests_api/test_data_fixes.py`: after a restart on the same database a withdrawn part (as at `:258`) and a retired one (as at `:282`) answer 404, and a newer KDE6213XF-108 page read alone leaves the stored part its 16 thrust tables.
  - **Doc:** `DECISIONS.md` section 6; `docs/SERVICE.md` "API" and "Settings"; `docs/DATA.md` "Database"

### Acquisition

- [ ] SCR-038 miniquadtestbench at 3 and 7 inches
  - **Goal:** The propulsion validation holds measured bench tables in its under 4 in and 6 to 8 in classes (3 in and 7 in propellers), not only at 4.0 to 6.0 in.
  - **Code:** `tests_scrape/test_mqtb.py:131` `PAGES`; `tests_scrape/test_mqtb.py:166` `serve`; `tests_scrape/test_mqtb.py:468` `test_the_validation_join_reads_the_saved_tables_and_pins_the_residuals_by_size_class`; `rotorforge_engine/catalog/ingest/mqtb_html.py:182` `results_page`
  - **Status:** The reader, crawl and join are built and tested; only the four saved uids (4 to 6 in) are captured, and the 109 discovered full results pages are not yet fetched.
  - **Do:** On the KRC machine run `python -m rotorforge_scrape.cli specs --source mqtb`; cut one results page with 3 in tables and one with 7 in into `motorinfo_uid<n>_excerpt.html` with README lines, then add both to `PAGES` and `serve`.
  - **Test:** `tests_scrape/test_mqtb.py`: the per-page and count tests cover the two new uids, and the join test pins "under 4 in" and "6 to 8 in" with tables above 0, a 3 in table in the first and 7.0 among the second's diameters.
  - **Doc:** docs/ENGINE.md "Validation of the fallback model"; docs/SOURCES.md, when the source's state changes
  - **Needs:** The KRC machine for the `specs` run; if no page prints a 3 in or 7 in propeller, the owner names the page or source to read.

- [ ] SCR-053 Lumenier coverage: the collections' "Load more" pager followed
  - **Goal:** Discovery follows each Lumenier collection's "Load more" pager past the first 16 cards, and saved Lumenier motor and frame pages file every field `REQUIRED_FIELDS` asks.
  - **Code:** `rotorforge_scrape/adapters/manufacturers/lumenier.py:261` `LumenierAdapter`; `rotorforge_scrape/adapters/databases/mqtb.py:89` `MQTBAdapter.pager`; `rotorforge_scrape/adapters/manufacturers/lumenier.py:104` `NOT_A_PART`; `rotorforge_scrape/adapters/manufacturers/lumenier.py:316` `parse_specs`
  - **Do:** Add `pager`, hold kits by adding 'diy' to `NOT_A_PART`, and cut the TOURQ 3120 and frame-kits excerpts from the local captures; then on the KRC machine run `python -m rotorforge_scrape.cli discover --source lumenier` and `specs --source lumenier`.
  - **Test:** `tests_scrape/test_pub_lumenier.py`: `LUMENIER.pager` gives the saved fibre-optic page's `direction=next` URL, else None; discovery asks for it after FIBRE; the TOURQ and frame excerpts file all `REQUIRED_FIELDS`; no kit card is filed.
  - **Doc:** docs/ACQUISITION.md "Discovery and the frontier"; docs/SOURCES.md, when the source's state changes
  - **Needs:** The KRC machine for the discover and specs runs that reach the frame pages past the first 16 cards.

- [ ] SCR-054 The capture records the request's user agent and route
  - **Goal:** Every capture's index line records its route (http or browser) and the user agent the request carried; older index lines without the fields still load.
  - **Code:** `rotorforge_scrape/capture.py:52` `Capture`; `rotorforge_scrape/capture.py:78` `CaptureStore.save`; `rotorforge_scrape/http.py:326` `HttpFetcher.fetch`; `rotorforge_scrape/browser.py:731` `UCSession._load`; `rotorforge_scrape/jobs.py:144` `browser_fetch`
  - **Test:** `tests_scrape/test_redirects.py`: an HTTP capture of KDE_PRODUCT gives route "http" and the configured user agent; `browser_fetch` on `FakeBrowser`, or a `FakeDriver` answering `navigator.userAgent`, gives route "browser" and that agent.
  - **Doc:** docs/ACQUISITION.md "Rules", row "Verbatim", and the `capture.py` line of "Package"

- [ ] SCR-055 The browser route reads the page's HTTP status
  - **Goal:** A browser-route page carries its server's status: 404 or 410 is gone, 401, 403 or 429 a block that stops the host, and an error page is never kept as a capture.
  - **Code:** `rotorforge_scrape/browser.py:731` `UCSession._load`; `rotorforge_scrape/jobs.py:144` `browser_fetch`; `rotorforge_scrape/verify.py:817` `reread`; `tests_scrape/test_provenance_verify.py:1420` `test_online_a_browser_route_source_goes_through_the_headless_browser_path`
  - **Do:** Read the status in `_load` from `performance.getEntriesByType('navigation')[0].responseStatus`. Reorder `browser_fetch` to `gate(url, pace=False)`, start the session, then `pacer.acquire`; SCR-056 shares this step, made by whichever item lands first.
  - **Test:** `tests_scrape/test_jobs_cli.py`: `FakeBrowser` 404, 410 and 403 pages give `gone` 2, `blocked` 1, no capture of 404 or 410; `tests_scrape/test_provenance_verify.py:1430` gives `gone == [KDE_PRODUCT]`; no browser leaves pacer `requests` 0.
  - **Doc:** docs/ACQUISITION.md "Browser sessions" and "Provenance re-verification" (drop the SCR-055 limit)

- [ ] SCR-056 A spec run ends with its report when no browser can start
  - **Goal:** With no drivable Chrome, `cli specs` prints its report naming why, keeps every browser-route record due for the next run and exits 2, with nothing pushed onto the 24 h backoff.
  - **Code:** `rotorforge_scrape/browser.py:870` `make_browser`; `rotorforge_scrape/browser.py:194` `NoPage`; `rotorforge_scrape/jobs.py:144` `browser_fetch`; `rotorforge_scrape/jobs.py:586` `refresh_specs`; `rotorforge_scrape/cli.py:42` `cmd_specs`
  - **Do:** Raise a new `NoBrowser(RuntimeError)` from `make_browser`. Reorder `browser_fetch` to `gate(url, pace=False)`, start the session, then `pacer.acquire`; this is SCR-055 step 2, made by whichever item lands first.
  - **Test:** `tests_scrape/test_jobs_cli.py`: with `jobs.make_browser` raising `NoBrowser`, `cli.main(["specs", "--source", <adapter>])` returns 2 with `no_browser`, `left_due` 2, `failed` 0, both records due at once and pacer `requests` 0.
  - **Doc:** docs/ACQUISITION.md "Discovery and the frontier" and "Operating on the KRC machine" (exit codes)

- [ ] SCR-057 Discovery survives a `products.json` of another shape
  - **Goal:** A `products.json` URL answered with HTML or JSON of another shape gives one error line in the discover report and exit 2, and the frontier filed so far is saved.
  - **Code:** `rotorforge_scrape/jobs.py:231` `discover`; `rotorforge_scrape/platforms.py:65` `shopify_products`; `rotorforge_scrape/verify.py:798` (the guard to copy); `rotorforge_scrape/jobs.py:949` `refresh_listings` (optional, same guard)
  - **Test:** `tests_scrape/test_acq_jobs.py`: page 2 answering HTML, `[]` or `{"products": null}` makes `cli.main(["discover", "--source", "kde"])` return 2 with one `not a products.json page` error, no page 3 asked and page 1's three products saved.
  - **Doc:** docs/ACQUISITION.md "Discovery and the frontier"

- [ ] SCR-058 A request that fails past the network errors is logged
  - **Goal:** A request failing after its answer began (ContentDecodingError) is logged 'request failed', fails its record and is handled wherever `NetworkError` is, with no traceback.
  - **Code:** `rotorforge_scrape/http.py:403` `HttpFetcher._get`; `rotorforge_scrape/http.py:96` `NetworkError`; `rotorforge_scrape/jobs.py:586` `refresh_specs`; `rotorforge_scrape/jobs.py:231` `discover`; `rotorforge_scrape/verify.py:918` `_request_failed`
  - **Status:** The TODO's redirect loop case is out of date: `fetch` sends `allow_redirects=False` and stops a loop with `RedirectError`; ContentDecodingError is the case left.
  - **Test:** `tests_scrape/test_acq_jobs.py`: ContentDecodingError on KDE_ESC makes `cli specs` return 0 with `failed` 1, no retry, a 24 h backoff, `network_failures` 0 and a `request failed` log line; on KDE_PJ1 `cli discover` returns 2.
  - **Doc:** docs/ACQUISITION.md "Pacing" (the no-response row) and the `http.py` line of "Package"

- [ ] SCR-061 A page's subresources pass the checks on the browser route
  - **Goal:** What a guarded page loads by itself (fetch, XHR, pictures, beacons) meets the register and robots.txt as its documents do, so no barred path or refused host is requested.
  - **Code:** `rotorforge_scrape/browser.py:470` `NavigationGuard.PATTERNS`; `rotorforge_scrape/browser.py:511` `NavigationGuard.handle`; `rotorforge_scrape/browser.py:695` `UCSession.hold`; `rotorforge_scrape/jobs.py:144` `browser_fetch`; `rotorforge_scrape/gated/ecalc.py:447` `UCCalculatorPage.__init__`
  - **Decide first:** DECISIONS.md section 7: do subresources pass the register and robots.txt, and do they take pacing turns? Recommended: checked through `HttpFetcher.gate(url, pace=False)`, with no pacing turn.
  - **Do:** If gated: one Fetch pattern for every type at the Request stage; a non-Document request whose gate raises is failed unsent (`Fetch.failRequest`); `browser_fetch`, `UCCalculatorPage` and `cmd_browser` pass the gate. If not: record it, the test stands.
  - **Test:** `tests_scrape/test_redirects.py` on `FakeDevTools`: under the saved kdedirect robots.txt, a `/checkout` Fetch, a `/cart/` Ping and an XHR to `elsewhere.example` are failed, a `cdn.shopify.com` picture goes on, and no pacing turn is taken.
  - **Doc:** DECISIONS.md section 7 first; docs/ACQUISITION.md "Browser sessions"
  - **Needs:** The owner's rule in DECISIONS.md section 7 before any code.

- [ ] SCR-062 A robots.txt redirect to another host passes the register and pacing
  - **Goal:** A robots.txt read redirected to another host requests that host only when the register allows it and its own pacing turn has come, a turn that reads no robots.txt.
  - **Code:** `rotorforge_scrape/http.py:244` `HttpFetcher.text_no_checks`; `rotorforge_scrape/http.py:271` `HttpFetcher.gate`; `rotorforge_scrape/http.py:138` `redirect_target`; `rotorforge_scrape/pacing.py:90` `Pacer.acquire`; `tests_scrape/test_redirects.py:411` `test_robots_txt_is_still_read_across_redirects` (re-pin)
  - **Test:** `tests_scrape/test_redirects.py`: a KDE robots.txt 301 to `elsewhere.example` makes `f.fetch(KDE_PRODUCT)` raise `RobotsDisallowed` naming the AccessDenied; elsewhere.example gets no request or pacer entry; KDE_PRODUCT is never requested.
  - **Doc:** docs/ACQUISITION.md "Redirects" and the robots rule

- [ ] SCR-063 robots.txt per scheme, host and port
  - **Goal:** Each origin's own robots.txt (one file per scheme, host and port, RFC 9309) decides its URLs, so an http-only site such as Tarot or rcsunnysky is read at its http file.
  - **Code:** `rotorforge_scrape/robots.py:316` `RobotsCache`; `rotorforge_scrape/robots.py:381` `RobotsCache.entry`; `rotorforge_scrape/pacing.py:90` `Pacer.acquire`; `rotorforge_scrape/http.py:271` `HttpFetcher.gate`; `rotorforge_scrape/capture.py:116` `CaptureStore.stats`
  - **Test:** `tests_scrape/test_core.py`: with tarotrc.com's saved http 404 and a synthetic https `Disallow: /Product/`, the http URL passes and the https one not; each file is read once; a port 8443 URL reads its own file; the disk keeps origins apart.
  - **Doc:** docs/ACQUISITION.md: the robots rule, the `robots.py` "Package" line, "Pacing", the known limits

- [ ] SCR-064 The browser guards checked on real Chrome on the KRC machine
  - **Goal:** The guards the fakes prove (frames, service workers, speculative loads, document token, back/forward probe) hold on the KRC machine's real Chrome, each in the fetcher's log.
  - **Code:** `rotorforge_scrape/browser.py:453` `NavigationGuard`; `rotorforge_scrape/browser.py:665` `UCSession.get`; `rotorforge_scrape/jobs.py:144` `browser_fetch`; `rotorforge_scrape/gated/ecalc.py:560` `UCCalculatorPage.close`; `tests_scrape/test_live.py:33` `test_live_uc_session_reads_the_same_spec_tables`
  - **Do:** Build `NavigationGuard.report()` and its log lines with unit tests on the fakes, then the live test (one KDE page, the eCalc login with no reads); the owner runs `pytest tests_scrape --live` on the KRC machine.
  - **Test:** `tests_scrape/test_live.py`: the KDE log lines show service workers bypassed, the inserted frame and link prefetch failed, no speculative request answered, the token read twice and the probe's page dropped; the eCalc login shows the bypass.
  - **Doc:** docs/ACQUISITION.md "Browser sessions" and the live test count; docs/TESTING.md:15; CLAUDE.md:96
  - **Needs:** The KRC machine with real Chrome (`CHROME_BINARY`, `UC_PROFILE_DIR`) and the eCalc gate open there (`ECALC_USER`, `ECALC_PASSWORD`).

### Outputs, workshop, web, simulator and tests

- [ ] OUT-024 A saved propulsion residual report
  - **Goal:** The PHY-002 manufacturer tables and the miniquadtestbench join get one saved, dated report with input hashes under `catalog_data/reports/`, which the evidence CLI cites.
  - **Code:** `scripts/uiuc_sweep.py:112` `build_report()` (model for the new `scripts/propulsion_validation.py`); `rotorforge_engine/physics/validation.py:150` `residual_report()`; `tests/test_evidence.py:162` `reports_dir()`; `rotorforge_engine/outputs/evidence.py:2878` `_residual_report()`
  - **Status:** The bundle side is built: `_residual_report()` recognises the shape and `_residual_entry()` classes the build; the script and the saved report do not exist yet.
  - **Do:** Write the script and export its input reading for the four test helpers; run it and commit `catalog_data/reports/validation_propulsion_<date>.json` (no top-level `method` key); then point `PROPULSION` at it and stop `reports_dir()` writing a copy.
  - **Test:** `tests/test_physics_validation.py`: the saved report equals `residual_report()` on the saved inputs and policy, each `inputs` sha256 matches its file's bytes, and `tests/test_evidence.py:1950` still finds 49 tables.
  - **Doc:** `docs/ENGINE.md` "Validation of the fallback model" (19 tables to 18); `docs/TESTING.md`

- [ ] OUT-025 Firmware parameters from the build's chemistry and reserve
  - **Goal:** The ArduPilot, PX4 and Betaflight sets warn and land at the voltage, capacity and reserve the engine flew the build to, for any chemistry and pack count; seeds are policy values.
  - **Code:** `rotorforge_engine/outputs/firmware.py:136` `firmware_params()`; `rotorforge_engine/outputs/firmware.py:45` `ardupilot_params()`; `rotorforge_engine/outputs/firmware.py:19` `_capacity_mah()`; `rotorforge_engine/policy.py:94` `ocv_per_cell`; `rotorforge_api/routes/outputs.py:66` `get_firmware()`
  - **Test:** `tests/test_outputs_round.py`: `AUTONOMOUS` writes MOT_BAT_VOLT_MAX 6 x 4.2, MOT_BAT_VOLT_MIN 6 x 2.8 and BATT_LOW_VOLT 6 x `landing_cell_v`; `P1_BUDGET` writes BATT_CAPACITY 2600; the single-flight build writes BAT_CRIT_THR 0.03.
  - **Doc:** `docs/ENGINE.md` Outputs table, the `firmware.py` row

- [ ] OUT-026 The wiring list and guide from the build's own parts
  - **Goal:** Every wiring row and guide step names a part the build carries and a figure its record states, or says the figure is not in the catalogue; no guessed PDB, BEC, voltage or screw.
  - **Code:** `rotorforge_engine/outputs/wiring.py:25` `Wire`; `rotorforge_engine/outputs/wiring.py:93` `wiring()`; `rotorforge_engine/electrical/sizing.py:150` `board_becs()`; `rotorforge_engine/outputs/guide.py:25` `_screw_mm()`; `rotorforge_engine/outputs/guide.py:149` `tools_for()`
  - **Status:** Part done: motor and pack runs (PHY-012) and the receiver row (ENG-142) read records; open: PDB, BEC, fibre, release, compute, connector, screw, standoff and ground-unit guesses.
  - **Do:** Build with or after ENG-150 to ENG-152, which decide the supplies; the bench supply voltage uses the full-charge helper OUT-025 adds.
  - **Test:** `tests/test_electrical_round.py`: on the six reference builds and the 12S quad every `source_id` is "pack" or a `build.parts` id and no absent PDB is named; `tests/test_outputs_round.py`: a missing screw reads "screw size not in catalogue".
  - **Doc:** `docs/ENGINE.md` Outputs table, the `wiring.py` and `guide.py` rows, and the wire gauge paragraph

- [ ] WSH-004 Workshop and BOM inputs from the policy or the parts, never an invented charge time, turnaround or working day
  - **Goal:** Battery rotation, charger channels and the budget check's workshop cost rest on the charger's and pack's own figures and policy values; the charger class has no ceiling.
  - **Code:** `rotorforge_engine/outputs/bom.py:15` `SparesPolicy`; `rotorforge_engine/outputs/workshop.py:266` `charger_class_for()`; `rotorforge_engine/outputs/workshop.py:425` `workshop_cost_estimate()`; `rotorforge_engine/schema/components.py:509` `GroundItem`; `rotorforge_api/routes/workshop.py:27` `WorkshopIn.charge_time_min`
  - **Do:** Schema and the ISDT reader first (a charger's power and current per channel, a pack's charge rate, with provenance), then one charge-time function, then `packs_needed()`, the API and both islands with no default (empty means computed).
  - **Test:** `tests/test_workshop.py`, `test_rule_charging_and_channels`: `charger_class_for(20) == 20`; the `FIBRE` build with RF-CHG-S14 given an output per channel charges in energy over output, else its rotation is UNVERIFIED.
  - **Doc:** `docs/ENGINE.md` the `bom.py` row and "Workshop"; `docs/SERVICE.md` the `/api/workshop` row

- [ ] WEB-025 Every number on the build page shows where it came from
  - **Goal:** On the build page each part field links its source, derivation and read date, and each figure, check and margin shows its computation and policy values by label, never by key.
  - **Code:** `rotorforge_api/routes/outputs.py:42` `_load()` (a new `get_evidence()` beside it); `rotorforge_engine/outputs/evidence.py:3397` `evidence_bundle()`; `rotorforge_web/src/islands/PartsTable.vue:107`; `rotorforge_web/src/islands/Performance.vue:23`; `rotorforge_web/src/components/MarginsUsed.vue:47`
  - **Do:** First add `GET /api/builds/{run_id}/evidence`: the stored run (a refusal too) through `evidence_bundle()` in a thread with the served catalogue, policy and saved reports, cached by run id, catalogue hash and policy hash; then the islands read it.
  - **Test:** `tests_web/test_web.py`: on the `FIBRE` page every field row has a `field-source-link` to `https://example.invalid/synthetic` and a read date, every margin row a `data-policy-key` from the evidence route, every figure a computation line.
  - **Doc:** `docs/SERVICE.md` the API outputs row, the Result page row and the settings row; `docs/TESTING.md`

- [ ] SIT-011 The mission controller takes off a GPS-less aircraft the way the harness does
  - **Goal:** The companion computer takes an optical-flow aircraft off by the harness's sequence: ALT_HOLD, arm, throttle climb, wait for the EKF's relative position, then GUIDED.
  - **Code:** `rotorforge_sitl/companion/mission.py:129` `MissionController.start()`; `rotorforge_sitl/companion/mission.py:194` `_step_ascend()`; `rotorforge_sitl/companion/link.py:175` `Link` (add `rc_override`; overrides need the GCS system id, not 254); `rotorforge_sitl/harness/runner.py:576` `_flow_takeoff()`
  - **Test:** `tests_sitl/test_state_machine.py` (GPS-less `FakeLink`): ALT_HOLD, arm, RC climb to 5 m, neutral until `EKF_POS_HORIZ_REL`, GUIDED, no takeoff; `tests_sitl/test_sitl_integration.py`: the controller flies the `autonomous` build to SEARCH.
  - **Doc:** `docs/SERVICE.md` "Simulator and drone-side software"; `docs/TESTING.md` the `tests_sitl/` row
  - **Needs:** Docker and `rotorforge-sitl:latest` (on the dev machine) for `make sitl-test`.

- [ ] SIT-012 Profile 04's simulator mission flown again on today's engine
  - **Goal:** The saved simulator run is the aircraft the engine builds today for profiles 04 and 05, so their evidence bundles carry the simulated hover throttle, current and failsafe.
  - **Code:** `rotorforge_sitl/harness/__main__.py:58` `_build_from_request()`; `rotorforge_sitl/harness/runner.py:499` `run_mission()`; `tests/test_evidence.py:2236` `test_the_simulator_report_joins_only_the_aircraft_it_flew`; `tests/test_evidence.py:464` `test_a_frame_specification_names_its_policy_values`
  - **Status:** The TODO text is out of date: since PHY-012 profiles 04 and 05 build other parts (RF-MOT-S8012-100, RF-PRP-S2892), not only another current, so the saved SX6 hexa run joins none of the six builds.
  - **Do:** After ENG-146, ENG-150, PHY-018 and OUT-025, give the harness CLI `--policy FILE` and a Build output, fly profile 04 with `catalog_data/policy/default.json`, keep it only if `ok` and landed on the battery failsafe, and replace both `sitl/` files.
  - **Test:** `tests/test_evidence.py:2236`: the new report joins only the 04 and 05 builds of `six`; `tests/test_evidence.py:2197`: the saved build's selection equals today's profile 04 build, with `ok`, `failsafe_mode` "LAND" and `hover_within_band`.
  - **Doc:** `tests/fixtures/evidence/README.md` the two `sitl/` rows; no area doc states the run's figures
  - **Needs:** Docker and `rotorforge-sitl:latest` (both on the dev machine) for the run.

- [ ] TST-010 The fixtures and acceptance tests prove what they claim
  - **Goal:** Each fixture motor's figure of merit lies in the policy table; acceptance tests prove 5 to 10 in autonomous builds in three winds, the easing property and sourced spec masses.
  - **Code:** `tests/fixtures/synthetic_catalogue.py:74` `solve_motor`; `tests/test_acceptance.py:64` `test_autonomous_model3_small_platform`; `tests/test_acceptance.py:141` `test_every_number_has_a_source_or_is_labelled_policy`; `rotorforge_engine/outputs/evidence.py:2192` `mass_section`
  - **Status:** The golden half is out of date: since 4d0f7cd the calm autonomous golden is a 5.1 in quad on 6S, and probes give 5.1 in builds in all three winds (a hexa in strong).
  - **Do:** Fix the fixture first (cp0 from the stated FM with `cp_from_ct`, then Rm and thrust; re-pick targets, never edit an assertion), then the acceptance tests, then approve the moved goldens with `pytest tests/test_golden.py --update-golden`.
  - **Test:** `tests/test_acceptance.py`: each motor's implied FM is its stated FM, in 0.42 to 0.72; autonomous builds are 5 to 10 in in three winds; easing never gives a heavier and dearer build at equal reliability; spec masses equal field x quantity.
  - **Doc:** docs/TESTING.md the fixture paragraph and the acceptance table

### Milestones

- [ ] CAT-034 The six reference aircraft build from sourced parts, every part with a dated US listing
  - **Goal:** The six reference requests (DECISIONS.md section 8) build on `catalog_data/sourced`, trainers on catalogue frames, every part priced from a dated US listing, pinned in goldens.
  - **Code:** `tests/conftest.py:24` `engine`; `tests/test_golden.py:16` `SCENARIOS`; `tests/test_acceptance.py:20` `test_3_inch_trainer`; `rotorforge_engine/catalog/ingest/cli.py:235` `cmd_listings`; `demo.py:48` (write `visual_demo.html` only under a `--visual <path>` flag)
  - **Status:** Partly done: the 150-part bar is met; four requests build, all on `FrameSpec` and unpriced (`listings.json` is `[]`); the 3 inch trainer (CAT-064) and autonomous (GAT-015) are refused.
  - **Do:** On the KRC machine run `python -m rotorforge_scrape.cli listings` and `fx` and load them with the ingest `listings` command; run nightly discover, specs and promote as frames, CAT-064 and GAT-015 land; then add the sourced fixture and goldens.
  - **Test:** `tests/test_acceptance.py`: each request on the sourced catalogue returns a `Build` with no `SPEC-FRAME` trainer part, a US `best_listing` with `retrieved_at` per part, no unexplained number; goldens in `tests/golden/sourced/*.json`.
  - **Doc:** docs/TESTING.md "Acceptance set" (the sourced leg and its golden files)
  - **Needs:** The KRC machine for nightly discover, specs, promote, listings and FX; GAT-014 for US store listings; GAT-015 for the autonomous parts.

- [ ] PHY-009 Drag-area scaling validated against KRC flight logs
  - **Goal:** The drag area each logged level-cruise segment of KRC's flights implies lies within 25 % of the policy's reference-quad scaling, so cruise power and range rest on a measurement.
  - **Code:** `rotorforge_engine/physics/performance.py:603` `drag_area_m2`; `rotorforge_engine/physics/performance.py:144` `cruise_power_w`; `rotorforge_engine/catalog/ingest/measured.py:69` `import_thrust_stand`; `rotorforge_engine/physics/validation.py:150` `residual_report`; `rotorforge_engine/policy.py:113` `cd_a_ref_m2`
  - **Do:** Build the flight-log CSV reader and `drag_area_residuals()` and prove them on a synthetic log first; with the owner's logs, write `catalog_data/reports/validation_drag_<date>.json`, then cite it in the policy meanings or refit both keys.
  - **Test:** `tests/test_physics_validation.py`: a synthetic log with a known CdA returns it to 1e-6, and the KRC logs in `tests/fixtures/flight_logs/` give a median absolute residual of `drag_area_m2` at or under 0.25, each flight pinned.
  - **Doc:** `docs/ENGINE.md` "Physics" and "Validation of the fallback model"; `docs/DATA.md` "Ingestion"
  - **Needs:** KRC flight logs from the owner: weighed mass, the build, and hover and level-cruise segments with airspeed, pack voltage and current.

- [ ] WSH-003 The workshop list for 10 aircraft and 2 technicians from at least 20 sourced tools
  - **Goal:** The workshop list for 10 aircraft and 2 technicians is priced line by line from at least 20 sourced tools, so the Workshop page and budget check rest on real listings.
  - **Code:** `rotorforge_engine/outputs/workshop.py:406` `workshop()`; `rotorforge_engine/outputs/workshop.py:177` `_match()`; `rotorforge_scrape/adapters/manufacturers/isdt.py:175` `category_of()`; `rotorforge_engine/schema/components.py:538` `Tool`; `rotorforge_engine/schema/components.py:575` `TOOL_REQUIRED_FIELDS`
  - **Status:** The rules and a priced list work on the fixture; the served catalogue holds no `tool` record and `listings.json` is empty.
  - **Do:** Pick at least 20 tools from `catalog_data/candidates/contractor_v9_workshop_seed.json` (seed only, never a source), add each maker's register row, save its pages and build adapters; then on the KRC machine run discover, specs, promote and listings.
  - **Test:** `tests/test_workshop.py`: `workshop()` on the sourced catalogue with the six profiles' builds, `quantity=10` and `technicians=2` names at least 20 sourced `tool` records, and every must line has a `component_id` and a `line_usd`.
  - **Doc:** docs/SOURCES.md, when the source's state changes; `docs/ENGINE.md` "Workshop"
  - **Needs:** The KRC machine; a US listing per must-have tool (GAT-014, GAT-009, unless the maker's store prices it); CAT-034's sourced builds.

- [ ] LLM-012 One real Mode 3 conversation per reference aircraft, kept as scripted replies
  - **Goal:** Each reference aircraft has one real-model conversation saved as replies, whose offline replay carries the tool loop, prompts and guardrails to a full requirement and a build.
  - **Code:** `rotorforge_llm/client.py:61` `Reply`; `rotorforge_llm/client.py:155` `ScriptedClient`; `rotorforge_llm/intake.py:50` `IntakeSession`; `tests_llm/conftest.py:24` `no_network`; `tests_llm/test_llm.py:79` `test_scripted_conversation_fills_the_fibre_fields_and_builds`
  - **Status:** The TODO's gate is out of date: GAT-008 is done (commit 3702351) and the Anthropic key is set on the acquisition machine.
  - **Do:** Add `Reply.to_dict()` and `Reply.from_dict()`; write `scripts/record_mode3.py` on `AnthropicClient` with the fixture engine and `Policy()`, run it once with the key and commit the six `tests_llm/fixtures/<profile stem>.json` files with README lines.
  - **Test:** `tests_llm/test_llm.py` over `tests_llm/fixtures/*.json`: replayed through `ScriptedClient` with sockets blocked, each ends with no `missing_fields`, the profile's requirement, `result["ok"]` true and the script used up.
  - **Doc:** `docs/TESTING.md` the `tests_llm/` row; `docs/SERVICE.md` "Mode 3" (the recorder command)
  - **Needs:** Network access to the Anthropic API for the one recording run, billed at the `anthropic_api` prices in docs/SOURCES.md.
