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
6. New IDs take the next number. Highest used: API-019, CAT-072, DAT-032, DEP-010, ENG-171, GAT-015, LLM-013,
   OUT-030, PHY-032, SCR-067, SIT-012, TST-015, WEB-034, WSH-014.

## 1. Prices

961 of the 1,560 parts have a listing, 871 of them in stock when read, from the saved pages of KDE Direct, APC, CNHL
(its US warehouse), Lumenier, T-Motor and iFlight: `python -m rotorforge_scrape.cli listings --saved`, then `python -m
rotorforge_engine.catalog.ingest.cli listings --catalogue catalog_data/sourced --lines
catalog_data/listings/listings_latest.jsonl`. What is still missing is in docs/SOURCES.md.

- [x] SCR-065 A size is no count and a propeller listing counts packs
  - **Result:** done in commit 6d1efb5. `units_from_text()` (`rotorforge_scrape/listings/variants.py`) sets sizes and bundled parts apart, and `listing_packs()` (`rotorforge_scrape/listings/writer.py`) counts a propeller listing in packs, so KDE's 24.5 in set prices at $395, not $98.75. Proved by `test_units_from_text` and `test_a_propeller_listing_counts_packs` in `tests_scrape/test_listings.py`.

- [x] ENG-159 An unpriced cost is never $0, and a budget never passes on parts without a price
  - **Result:** a bucket whose parts have no price has a null cost (`Build`, `BuildSummary`, BOM totals, the CSV writes `unpriced`); `unpriced_parts` names every line without a price; the budget fails when the priced parts exceed it and is unverified, named in the warnings, when a part in scope has no price (`Check.unverified` in `rotorforge_engine/optimise/search.py`); the cheap objective ranks a build with an unpriced aircraft part after every fully priced one and the reliable objective gives it no cost credit; the model's input, the stand-in and both prompts say unpriced. A part listed only out of stock is an unpriced line with `out_of_stock` and its last price (`Catalogue.out_of_stock_listing`). Proved by `tests/test_unpriced.py` and `test_an_unpriced_build_reaches_the_model_and_the_stand_in_as_unpriced` in `tests_llm/test_llm.py`.

- [x] DEP-009 A failed scrape night exits 1
  - **Result:** `job_scrape()` (`scripts/jobs.py`) exits 1 on a store's errors, paused hosts or an fx error, as the systemd and acquisition docs already said; the listings timer's comment no longer claims the job checks the night window. Proved by `test_a_failed_listings_or_fx_night_exits_1` in `tests_deploy/test_jobs.py`.

- [ ] SCR-066 Prices from HQProp's and Team BlackSheep's stores, and live routes for the saved-only ones
  - **Goal:** HQProp and Team BlackSheep feed dated USD listings once each store's shipping policy states its US delivery, and the saved-only stores refresh live, so prices and stock stay current.
  - **Code:** `rotorforge_scrape/adapters/stores/__init__.py` (`APC_STORE`, `CNHL_STORE`, `TMOTOR_STORE`, `IFLIGHT_STORE`, `LUMENIER_STORE`: saved-only, no seeds); `rotorforge_scrape/adapters/stores/shopify.py` `PageStore`, `WooCommerceStore`; `rotorforge_scrape/jobs.py` `refresh_listings()` (reads Shopify stores with seeds only) and `listings_from_captures()`.
  - **Status:** six stores are priced from saved pages. HQProp's and Team BlackSheep's saved pages state nothing about US delivery, and their policy pages are not saved.
  - **Do:** on the KRC machine, save each store's shipping-policy page and file its rule; add the two stores; give the saved-only stores seeds once a page-route and a WooCommerce refresh exist (APC's linked terms page read first).
  - **Test:** store refreshes in `tests_scrape/test_jobs_cli.py` on saved excerpts and saved policy pages give USD listings with `policy_url`, `ships_to_us` and `ships_from` as the page states; a store whose policy states no US delivery gives none.
  - **Doc:** docs/ACQUISITION.md "Listings"; docs/SOURCES.md.
  - **Needs:** the KRC machine for the policy pages and the live runs.

- [ ] CAT-067 APC propellers' pack size
  - **Goal:** APC's 655 listed propellers count in a build's cost once their pack size is read from APC's own page.
  - **Code:** `rotorforge_scrape/adapters/manufacturers/apc.py:85` `feed_records()`; `rotorforge_engine/engine.py` (the propeller line, unpriced without a pack size).
  - **Status:** APC's saved Store API records name weight, colour, hub, diameter, shaft and pitch but no count, and only three APC HTML pages are saved.
  - **Test:** a saved APC page that states its pack fills `units_per_pack` with its provenance; one that states none leaves it unset.
  - **Doc:** docs/DATA.md, the propeller row.
  - **Needs:** APC's product pages saved on the KRC machine.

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

- [x] CLAUDE.md names the fonts in use
  - **Result:** CLAUDE.md section 6 names Geist and Geist Mono, sentence case with no forced capitals and labels in place of engine identifiers.

- [x] docs/SERVICE.md names the page routes the app serves
  - **Result:** the pages row lists `/build/{run_id}` and `/admin/policy`.

- [x] Remove claims of work that is not done
  - **Result:** the picture route reads as not validated (CAT-012) in `rotorforge_scrape/gated/__init__.py`, docs/DATA.md and `tests_scrape/test_gated.py`; the UIUC adapter's docstring says which records promote alone and that none joins a maker's propeller (CAT-043); docs/TESTING.md says the acceptance tests run on the synthetic fixture only (CAT-034); docs/ENGINE.md counts 18 tables; the profile 04 evidence fixture is kept frozen (SIT-012).

- [x] docs/TODO.md: add the new items, drop the finished ones, sort "Waiting on a gate"
  - **Result:** the open price items are filed (SCR-066, CAT-067) and the finished ones removed (SCR-065, ENG-159, DEP-009); CAT-026, CAT-027, CAT-033, CAT-047 and CAT-048 are removed with docs/DATA.md describing them; CAT-013 names its remaining read; the items that wait on nothing moved to Engineering; LLM-012 no longer waits on GAT-008. WEB-027, OUT-027, WEB-028 and WEB-029 are built directly (section 3).

- [x] docs/ARCHITECTURE.md names every page
  - **Result:** the stack table lists the designs placeholder.

- [x] docs/TESTING.md names the new browser tests
  - **Result:** the `tests_web/` row names the unpriced and partly priced totals, the mass breakdown, no engine identifier, the form headings, the 3D callouts and the explanation's source.

- [x] The two model prompts say how an unpriced cost is relayed
  - **Result:** rule 6 of `rotorforge_llm/prompts/intake.md` and `explain.md` say a null cost is unpriced and never $0.

## 3. Gaps the interface round left

- [x] WEB-027 Browser tests for what the interface round built
  - **Result:** `tests_web/test_web.py`: an unpriced build reads "Unpriced" on the cost tile, every price cell and the bucket and BOM totals (run and BOM served unpriced through `page.route`); a partly priced bucket says "for the priced parts" and how many are unpriced (`PartsTable.vue` `bucketTotal`, which showed a partial sum as the whole); the mass breakdown adds up to the all-up mass; no snake_case word on two result pages and their BOM and wiring tabs; the form's group headings sit inside their cards.

- [x] OUT-027 No arrow or ellipsis glyphs in the drawn outputs
  - **Result:** `wiring_svg()` reads "from to to", `placement_svg()` "x increases aft" and a long legend "and N more"; the scene labels name parts in words ("Power distribution board", "Video transmitter"), not role keys. Test: `tests/test_outputs_round.py::test_the_drawings_carry_no_arrow_or_banned_glyph`.

- [x] WEB-028 The 3D view's callouts leave the aircraft clear
  - **Result:** `Visual3D.vue` `fitCamera()` frames the whole aircraft between the callout columns (two from 640 px, one on the right below) with a view offset and the nearest distance that fits; the stage carries the projected box. Test: `test_visual3d_legend_matches_labelled_objects` at 1440 and 390 px.

- [x] WEB-029 The explanation card names its source in words
  - **Result:** `Confidence.vue` `sourceWords()`: "Written from the engine's template." or the model that wrote it. Test: `test_result_page_renders_all_sections`.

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

- [x] ENG-139 An autonomous build's cruise speed checked against the optical-flow navigation limit
  - **Result:** `flow_navigation_limits` and its constant moved into `compat/rules.py` (the guide imports them); `flow_speed_proof` adds 'Optical-flow navigation speed' at the search's cruise speed: OK inside the limit, WARN above it naming the limit and the rangefinder range or velocity source that would allow the speed, UNVERIFIED without a range. Both autonomous goldens now carry the WARN (they cruise above the 12 m rangefinder's 11.1 m/s). Test: `tests/test_proofs_explicit.py`.

- [x] ENG-144 A rangefinder or optical-flow sensor proved against the flight controller's printed interface list
  - **Result:** `electrical.sensor_port` reads the printed interfaces ('I²C' read as I2C): a UART when printed (counted in the serial ports proof), CAN when printed without a UART (judged as a GPS's), I2C alone or RS-232 or RS-485 alone UNVERIFIED; each sensor gets a 'Rangefinder to flight controller' or 'Optical-flow sensor to flight controller' proof. The autonomous goldens carry both, OK. Tests: two in `tests/test_avionics_links.py` on the served Benewake interfaces.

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

- [x] ENG-158 No caps in the engine
  - **Result:** the validator keeps errors for physics bounds and unit mix-ups (KV 0, mass 0, cells 0, Rm units) and makes KV above 20,000, motor mass, thrust per mass and cells above 30 warnings; `conductor_for_current` sizes any current (the AWG table to 4/0, then parallel runs); the reserve is any share under 100 % with the policy's `reserve_pct_default`, the mission default `mission_minutes_default` (policy version 15); the hover share is never clamped; conflicts compare at printed precision, the 8 % tolerance gone. The model's compact schema now carries optional fields' bounds, and the form shows exclusive maximums. Tests: `test_geometry_electrical.py`, `test_ingest.py`, `test_lifetime.py`, `test_calc_match.py`, `tests_llm/test_llm.py`, the form test in `tests_web`.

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

- [x] PHY-017 Hover current at the loaded pack
  - **Result:** `PackModel.current_at_nominal` solves `I = (V − sqrt(V² − 4 R P)) / (2 R)` at the nominal voltage with the discharge's resistance; `hover_state` reports it as the hover current and scales the ESC duty by `V / (V − R I)`; the discharge check's current at the thrust the mission demands takes the same root; a power past `V² / 4R` is stated in words in the checks and proofs and reads as the failing side in the confidence's spread. The eCalc report is regenerated offline from its saved inputs: s08 3S, 4S and 1500 m give 8.890, 8.819 and 9.695 A (residuals −13.7, −14.7, −14.1 %, all inside eCalc's 15 %), 11 of 39 setups within. Tests: `tests/test_ecalc_check.py::test_the_hover_current_is_the_loaded_packs`, `::test_the_engine_against_the_calculator_recomputes_to_the_report_and_its_drive_lies_within_the_calculators_accuracy`, `tests/test_physics.py::test_hover_current_and_duty_are_the_loaded_packs`, `tests/test_evidence.py` (the duty and current restated at the loaded pack).

- [x] PHY-018 Fibre mass per metre is never the whole spool
  - **Result:** `assembly.fibre_payout`: the kit's stated `fibre_g_per_m`; else `fibre_density_g_cm3 × π d² / 4` from the printed `fibre_diameter_mm` when the policy holds the density with its `value_sources` entry (a validator refuses one without); else none, the whole spool aboard and an UNVERIFIED 'Fibre payout' proof naming the printed diameter. A rate whose fibre outweighs the spool is refused by the engine and an error in `validate.py`. The Lumenier reader files 'Wire diameter: 0.26 mm (30AWG)' as `fibre_diameter_mm`; the pages label the three fibre figures. Policy version 16 adds the density key, unset: no reading is saved, so every sourced fibre kit (none states a mass per metre) now carries its whole spool and the UNVERIFIED proof. Tests: `tests/test_proofs_explicit.py::test_fibre_kit_mass_is_split_into_payout_and_canister` (210 g canister), `::test_a_fibre_kit_pays_out_at_its_stated_rate_else_from_a_sourced_diameter_else_not_at_all` (1010 g, UNVERIFIED; the diameter rate; the refusal), `::test_a_fibre_density_enters_the_policy_only_with_its_source`, `tests_scrape/test_pub_lumenier.py::test_the_10km_canister_gives_its_fibre_length_and_spool_mass`.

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
  - **Status:** Next item; not started. `RotorUnit._table_curve` gives (thrust N, pack W, current A) 3-tuples that `_interp_table` and `_table_top` unpack, so widening it to carry rpm and throttle touches both. `outputs/firmware.py` `_hover_seed` is today the hover fraction of derated thrust times the build's derate, held inside 0.15 to 0.6.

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

- [x] PHY-029 Altitude in the standard atmosphere
  - **Result:** `altitude_for_density(..., lapse_from_m=)` and `service_ceiling_m(..., altitude_m)` solve the ceiling with the temperature falling 0.0065 K/m from the request's at its altitude (817 m above the isothermal reading at 25 C and density ratio 0.6); the tip Mach is `(π D n / 60 + V) / a` at the full-throttle rpm at full charge and the cruise airspeed on the advancing tip, so the 5-inch trainer and the 1 km autonomous goldens now carry a tip-speed WARN (Mach 0.62 and 0.66); a motor's or battery's `max_altitude_m` bounds the ceiling (named in the warnings) and, above sea level, is the `altitude_rating` check, whose refusal states the asked altitude, the highest rating on offer and `altitude_m: at most` it. Tests: `tests/test_physics.py::test_the_ceiling_follows_the_isa_lapse`, `tests/test_physics_round.py::test_tip_mach_reads_full_charge_and_the_cruise_airspeed`, `::test_a_part_rated_below_the_mission_altitude_refuses_it`, `tests/test_evidence.py` (the tip Mach's point at full charge restated; the margin formulas over fifteen checks), `tests/test_full_throttle.py` (the ceiling in the lapse; every tip proof against the full-charge oracle `_tip_expected`).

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

- [ ] CAT-013 eCalc Rm and Io for the served motors that lack them
  - **Goal:** the 39 served motors with no `rm_ohm` or `io_a` take eCalc's figures through a targeted read joined at promote, as the XING 1303's already are.
  - **Code:** `rotorforge_scrape/gated/ecalc.py` (the reader); `targets_for_calculator()` and `read_motor_database(..., targets=...)`; promote's calculator join (`tests/test_calc_match.py:321`).
  - **Do:** on the KRC machine, pass the 39 motors of `catalog_data/sourced/components.json` to `targets_for_calculator()`, run the read on the logged-in session, promote, and cut two joined motors into `tests/fixtures/ingest/calc_match/`.
  - **Test:** the two joined motors merge with provenance `read_calculator` and licence `private_use`.
  - **Doc:** docs/ACQUISITION.md "Gated sources" (the eCalc reader).
  - **Needs:** the KRC machine with the eCalc session.

- [x] CAT-026 Battery synonyms in the normaliser
  - **Result:** removed from docs/TODO.md; the battery keys are named in the `normalise.py` row of docs/DATA.md. Proved by `tests_scrape/test_normalise.py`.

- [x] CAT-027 Propeller sizes to diameter, pitch and blades
  - **Result:** removed from docs/TODO.md; docs/DATA.md says sizes read as printed and a form without its decimal points reads nothing. Proved by `tests/test_normalise.py`.

- [x] CAT-033 iFlight synonyms and one candidate per KV variant
  - **Result:** removed from docs/TODO.md; docs/DATA.md names the iFlight keys and the per-KV candidates. Proved by `tests_scrape/test_normalise.py`.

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

- [x] CAT-047 No digit caps in the shared normaliser
  - **Result:** removed from docs/TODO.md; docs/DATA.md says every figure is read whole and a four-digit code reads as a code. Proved by `tests/test_normalise.py`.

- [x] CAT-048 IMU part numbers read whole from a board page
  - **Result:** removed from docs/TODO.md; the `firmware_targets.py` row of docs/DATA.md says IMU part numbers read whole and once. Proved by `tests/test_imu_names.py`.

- [x] CAT-049 The sourced gate reaches every record a build uses
  - **Result:** `Engine._check_swap` refuses a swap of another category, into no such role, or of an unsourced part (naming the fields); `Stack` and `Powertrain.unsourced_fields` read the nested records' own provenance; `Motor.unsourced_fields` and the thrust uncertainty read each table's own; `merge_candidates` leaves records that cite only unreliable sources (a contractor's) out of a part's merge and conflict check, so TBS's VTX RF-VTX-184A2457 now promotes (1,480 sourced). The fixture stacks' nested parts carry provenance; the evidence's parent fallback is gone. Tests: `test_search_round.py`, `test_avionics_links.py`, `test_catalogue_round.py`, `test_one_record_per_part.py`.

- [x] CAT-050 The catalogue hash covers the sources
  - **Result:** `Catalogue.hash` folds in each source's id, publisher class and licence before the components and listings, so reclassifying a source changes the hash and every run id. Test: `tests/test_catalogue_round.py::test_the_catalogue_hash_covers_the_sources`.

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

- [ ] CAT-068 A KDE blade propeller's mass is its blades and its adapter
  - **Goal:** KDE's 15 propellers enter builds with blades x blade weight + the adapter's mass, and the adapter is a line of the parts list.
  - **Code:** `rotorforge_scrape/adapters/manufacturers/kde.py` `KDEAdapter.parse_specs` (blades from 'Includes:'), `TITLE_CATEGORY` (adapters held as accessories); `rotorforge_engine/assembly.py` `prop_mass_g`.
  - **Test:** the saved KDE-CF125-DP page and its adapter's page give a sourced propeller of 2 x 10.1 g plus the adapter's stated mass; a build on it lists the adapter.
  - **Doc:** DECISIONS.md section 6 (a blade's weight is no propeller's mass); docs/DATA.md "Components".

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

- [x] SCR-054 The capture records the request's user agent and route
  - **Result:** `Capture` and every `index.jsonl` line carry `route` (`http` or `browser`) and `user_agent`: the one `HttpFetcher` sends on HTTP (block evidence included), `navigator.userAgent` read once per `UCSession` on the browser route; older lines load with neither. Test: `tests_scrape/test_redirects.py::test_a_capture_records_the_route_and_the_user_agent_its_request_carried`.

- [x] SCR-055 The browser route reads the page's HTTP status
  - **Result:** `UCSession._load` reads the document's status from Navigation Timing (`responseStatus`) into the page and `detect_block`; `browser_fetch` gates, starts the session, then paces, records the status with the pacer and the log before saving, returns 404, 410 and other error statuses without a capture, and keeps no page that cannot tell its status (`RequestFailed`). A browser-route page gone online now reads `gone`. Tests: `tests_scrape/test_redirects.py::test_the_browser_route_reads_the_pages_own_http_status` (404, 410 gone; 401, 403, 429 blocked; 503 failed), `::test_ucsession_reads_the_status_from_navigation_timing_and_a_page_without_one_is_not_kept`, `tests_scrape/test_provenance_verify.py::test_online_a_browser_route_source_goes_through_the_headless_browser_path`.

- [x] SCR-056 A spec run ends with its report when no browser can start
  - **Result:** `make_browser` raises `NoBrowser`; `browser_fetch` meets it before any pacing turn; `refresh_specs` keeps that record and every later browser-route record due at once (`left_due`, `failed` 0, no backoff), names `no_browser`, `cli specs` exits 2 and `scripts/jobs.py specs` exits 1 (as for a paused host). Tests: `tests_deploy/test_jobs.py::test_discover_and_specs_run_every_built_source_with_the_agreed_signatures`, `tests_scrape/test_jobs_cli.py::test_a_spec_run_ends_with_its_report_when_no_browser_can_start` (with a WebDriverException page failing one record as no response).

- [x] SCR-057 Discovery survives a `products.json` of another shape
  - **Result:** `shopify_products` raises ValueError for an answer with no products list (an HTML page, a bare list, a null list, a list holding anything but product objects); discovery and the listings walk turn it into the line `<url>: not a products.json page (<type>: <message>)` and stop that walk, the pages before it kept; `cli discover` exits 2. Test: `tests_scrape/test_acq_jobs.py::test_discovery_survives_a_products_json_of_another_shape`.

- [x] SCR-058 A request that fails past the network errors is logged
  - **Result:** `HttpFetcher._get` raises `RequestFailed` for every requests error outside the network errors (ContentDecodingError, InvalidURL and the rest), logged `request failed` with requests' own words, never retried, not counted against the host; the spec refresh, discovery, the listings walk, the picture fetch, FX, `cli fetch` and the verifier handle it as they handle `NetworkError`. Test: `tests_scrape/test_acq_jobs.py::test_a_request_that_fails_past_the_network_errors_fails_its_record_and_the_run_goes_on`.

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

- [x] OUT-025 Firmware parameters from the build's chemistry and reserve
  - **Result:** `firmware.pack_settings` gives ArduPilot, PX4 and Betaflight the bank's capacity (record x packs in parallel), the record's full and empty cell (else the chemistry's OCV curve), the low-voltage failsafe at the loaded landing cell voltage and the warning at the derived reserve; `MOT_THST_HOVER` takes the build's thrust derate, ANGLE_MAX the new policy `angle_max_tilt_fraction` (version 13), and no rangefinder minimum is invented. Test: `tests/test_firmware_pack.py`.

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

## 5. The 21 foundational types

`Rotorforge_Reference_Drone_Types.pdf` names 21 types; each founds a family. The goal of this section: every type builds
on `catalog_data/sourced` (the parts and the workshop list) at a confidence of 0.90 or more. The types are the profiles
`catalog_data/profiles/tNN-*.json`; `python scripts/designs.py check` builds them all with the six reference aircraft and
`tests/test_foundational_types.py` pins each result against the design library (`catalog_data/designs/`).

What went wrong on the first run of each type, what fixed it, and where it stands (take-off mass, hover, confidence):

| Type | First run | Fixed by | Now |
|---|---|---|---|
| 01 Micro whoop | refused: no complete combination | open: CAT-064 (small motors state no propeller range), no 1S battery served | refused on the catalogue |
| 02 Sub-250 g pocket FPV | refused, naming a 150 A heavy-lift motor on a 2.9 in propeller | open: CAT-064 | refused on the catalogue |
| 03 5-inch racing drone | built at 969 g | ENG-162 | 0.62 kg, 17.4 min, 99.4 % |
| 04 5-inch freestyle drone | built | ENG-161 (the action camera as equipment), ENG-162 | 0.91 kg, 8.1 min, 99.7 % |
| 05 Long-range cruiser | refused on range, 82 % at half the range | ENG-164, the range read as the farthest point | 0.77 kg, 43.6 min, 98.0 % |
| 06 Developer and research drone | refused: no onboard computer for autonomy | ENG-160, ENG-161, ENG-162 | 2.83 kg, 32.8 min, 98.6 % |
| 07 Heavy cinema hexacopter | refused: 5.6 kg payload at most | ENG-161, CAT-069, CAT-070, ENG-163, ENG-164, ENG-165, CAT-071 | 17.98 kg, 23.4 min, 98.5 % |
| 08 Mapping drone | refused: no onboard computer | ENG-160, ENG-161, ENG-162, ENG-164 | 3.49 kg, 52.5 min, 97.2 % |
| 09 LiDAR survey hexacopter | refused: no onboard computer | ENG-160, ENG-161, ENG-163, ENG-164, CAT-071 | 11.43 kg, 37.7 min, 92.8 % |
| 10 Close-range inspection drone | built at 28 in and 6.1 kg on another propeller's table | ENG-160, ENG-162, ENG-163, PHY-032 | 4.39 kg, 45.2 min, 96.1 % |
| 11 Confined-space inspection drone | refused: no onboard computer | ENG-161 | 1.26 kg, 16.7 min, 99.2 % |
| 12 Crop-scouting drone | refused: no onboard computer | ENG-160, ENG-161, ENG-162 | 2.93 kg, 42.8 min, 95.6 % |
| 13 Agricultural sprayer and spreader | refused: no onboard computer | ENG-160, ENG-161, ENG-163, ENG-165, CAT-071 | refused: 89.8 % at most |
| 14 Parcel delivery drone | refused: no onboard computer | ENG-160 (the release at the far end), ENG-164 | 5.80 kg, 32.8 min, 96.0 % |
| 15 Heavy-lift cargo hexacopter | refused: 13.8 kg at most | CAT-071; open: no ESC above 125 A continuous is served | refused: 13.7 kg at most |
| 16 Portable surveillance and public-safety drone | built at 22 in | ENG-160, ENG-161, ENG-162 | 3.75 kg, 46.9 min, 95.4 % |
| 17 Drone-in-a-box security patrol | refused: no onboard computer | ENG-160, ENG-161, ENG-162 | 3.75 kg, 46.9 min, 95.4 % |
| 18 Tethered overwatch drone | refused: 2.1 kg at most | ENG-166 (ground power through a tether), ENG-163, ENG-164 | 10.45 kg on ground power, 9.1 min of reserve, 98.0 % |
| 19 Fibre-optic FPV reconnaissance drone | built at 88.8 % | ENG-162, ENG-164 | 3.38 kg, 26 min, 95.8 % |
| 20 AI-flown fibre-optic drone | built at 77.4 % | ENG-162, ENG-163, ENG-164 | 5.66 kg, 29.7 min, 94.2 % |
| 21 Light-show swarm drone | refused: no onboard computer; then built at 30 in and 6.2 kg | ENG-160, ENG-161, ENG-162 | 0.84 kg, 19 min, 95.5 % |

Two faults touched every type: the ranking read no mass, so the best-documented parts won at any size (ENG-162), and a
propeller calibrated from a motor's table hovered on 60 % of the power its maker measured (PHY-032). Every build stands on
a frame specification (one frame is served) and a workshop list whose tools are unpriced (no tool is served).

- [x] ENG-160 The GPS autopilot control system
  - **Result:** `control_system: gps_autopilot` (DECISIONS.md section 2) is an ArduPilot or PX4 aircraft that flies waypoints on GPS under a radio link: it carries a GPS, a receiver and its handset, takes a controller that lists ArduPilot or PX4 before one that lists none and never one that lists Betaflight or INAV alone, fits video only when the catalogue pairs it (`video_system: none` leaves it out), proves its control and video links at the farthest point, and fits a release when the cargo is left at the far end (`return_empty`). Firmware: return to launch on a lost link, a lost ground station and a low pack, a geofence, `COM_ARM_WO_GPS 0`. Tests: `tests/test_gps_autopilot.py` (request semantics, parts, the refusal that names GPS, the release, the firmware seeds), `tests_llm/test_llm.py` (the tool's enum).

- [x] ENG-161 Mission equipment the request states
  - **Result:** `equipment_kg` and `equipment_w` state what the aircraft carries beside its cargo (a camera, a LiDAR, a light, a tank): a line of the mass table with the request as its provenance, part of the empty mass and never released, a body in the drag area and the centre of gravity, its draw in the pack power, its supply UNVERIFIED because no record states its input range. The evidence restates the line and the pack current with it. Tests: `tests/test_gps_autopilot.py::test_mission_equipment_is_aircraft_mass_power_and_drag_as_the_request_states`, `::test_equipment_counts_on_every_control_system`.

- [x] DEP-010 The image answers requests on a fresh install
  - **Result:** `opentelemetry-api<1.46` in `pyproject.toml` (the `api` extra) and `requirements.txt`: fastapi's request telemetry calls `get_logger` with positional arguments that 1.46 made keyword-only, so every request of a freshly built image answered 500. Proved by the Docker-backed tests of `tests_deploy/test_compose.py` and `tests_deploy/test_dockerfile.py` on a rebuilt image.

- [x] CAT-069 T-Motor's one-piece propellers state their size and mass
  - **Result:** `tmotor.propeller_figures` reads a T-Motor propeller's size from its page's 'Model No.' line and its mass from 'Weight(Single Blade)' on a propeller the page calls one piece ('2blades-integrated', 'One-Piece Straight Propeller'), the nominal of a figure printed with a tolerance; a separated or folding propeller weighs one blade and stays held, and its series word joins a bare size code so it never merges with the one-piece part of the same code; a size code from the URL that prints another size than the page takes the page's figures ('19X5.7'). 44 T-Motor propellers from 11 to 62 in are served with a mass (none before). Tests: `tests_scrape/test_prop_counts.py` (five saved pages).

- [x] ENG-162 The aircraft is sized to the mission
  - **Result:** under the best-reliable objective the score carries a mass term (`SCORE_WEIGHTS["mass"]` 0.30, `ONE_SIZE` 1.5 in `rotorforge_engine/optimise/search.py`): candidates within 1.5 times the lightest feasible take-off mass are one size and keep the whole term, a heavier one keeps 1.5 times the lightest mass over its own; the why-not of a heavier alternative names both masses. Before, nothing in the score read the mass, so a 50 g light was answered with a 30 in, 6.2 kg quad built from the best-documented parts; now the light-show type weighs 772 g, the developer drone 2.3 kg, crop scouting 2.6 kg and mapping 4.4 kg on the sourced catalogue, each inside its type's weight range. The golden results stand; the 7-inch 5 km build flies its 4 Ah pack (1.3 kg) instead of the 8 Ah one (2.6 kg). Tests: `tests/test_rightsize.py`.

- [x] CAT-070 T-Motor's single ESCs state their window, cells and channel, and the pack is proved inside the window
  - **Result:** `tmotor.esc_figures` reads the one 'Support Voltage' line as the ESC's supply window (`input_v_min`, `input_v_max`, new on the ESC record) and its cells ('(12S)' the most; '18~60V (6~14S)' and '12~24S' both), leaves out a top below the line's own cell count at 4.2 V a cell ('(24S): 40-100V'), and computes one channel from three printed motor cables ('…*3PCS'). The six ALPHA ESCs (20 to 100 A continuous, 6S to 24S) are served and priced; the V and THUNDER series print no motor cable count and stay held for their channels. The engine proves the pack's voltage from empty to full charge inside a stated window ('Pack voltage to ESC': FAIL on a crossed bound, UNVERIFIED on one stated bound) and the search plans no ESC whose window the pack crosses. `Catalogue.add_component` replaces a record filed again under its id (it listed the part twice). Tests: `tests_scrape/test_tmotor_esc.py`, `tests/test_esc_window.py`.

- [x] ENG-163 A pack of identical batteries in series
  - **Result:** `Selection.packs_series` (DECISIONS.md section 9): batteries in series add their cells, so the string has their voltage, resistance and mass added and one battery's capacity and current rating (`assembly.build_pack`). For a cell count the catalogue holds no battery of, `_battery_classes` builds each capacity class from the fewest identical batteries that make it, at most the policy's `search_series_max` (4, policy version 17) in one string; where a battery of the count exists, no string is built. The voltage proofs read the string (`Selection.string_battery`: cells to motor, ESC and controller, the ESC's supply window, the PDB, the rails), the charger and connector proofs the battery itself; the parts list and the mass count every battery, a pack in rotation is the whole set, the workshop charges each battery on a charger for its own cells, the wiring names the series link, the firmware reads the string's cells, and the evidence restates them. The sourced catalogue, whose batteries stop at 8S, now flies 12S aircraft on two 6S batteries. Also fixed on the way: a pack's burst rating counts the strings in parallel, and the rotation counts whole sets for two packs in parallel. Tests: `tests/test_series_packs.py` (6), among them a string of two 6S flying exactly as one 12S battery of the same cells would.

- [x] PHY-032 A table's part-throttle points give the shaft power by the energy balance
  - **Result:** `calibrate_from_table` took the table's current, the supply's, as the winding current, which holds only at full throttle: at part throttle it gave a shaft power far too small, so a propeller calibrated from a motor's table came out with a figure of merit above 1 (2.4 on KDE's 30.5 in table at 25 % throttle) and hovered on 60 % of the power its maker measured. The winding current now comes from the energy balance at the back-EMF, `P_elec = (rpm / KV + i Rm) i`, and the shaft power is `rpm / KV x (i - Io)`: KDE's tables give one cp0 across the throttle range (0.019 to 0.021 two-blade, 0.026 to 0.028 three-blade) and a figure of merit of 0.69 to 0.73, and the model reproduces EMAX's ECO II 3210 table within 13 % at every point (it was 40 % low). Every build on calibrated coefficients lost the flight time it never had: the mapping type's 8 in quad no longer claims 48 min at 2.9 kg. Tests: `tests/test_physics.py` (the round trip), `tests/test_full_throttle.py` (three scenarios re-pinned on the corrected figures), `tests/test_evidence.py` (the oracle).

- [x] ENG-164 The search starts at the first battery size that can fly the mission
  - **Result:** the search evaluated the six smallest capacity classes of each cell count, so on the sourced catalogue (20 classes of 6S, 1,000 to 15,000 mAh) a large aircraft was built on small batteries in parallel or refused. `_battery_classes` returns every class; where the catalogue holds more than `search_batteries_per_cells`, `enumerate_candidates` passes over a pack that the mission's own cruise and energy simulation finds short (`_energy_ratio`) without an evaluation and counts its six classes from the first that can fly the mission, and where none can, evaluates the one passed over that came closest with its two-pack twin, so a refusal carries the best figure. With six classes or fewer nothing changes (the golden results stand). The sprayer, the heavy cinema hexacopter and the 60 minute overwatch type build on the sourced catalogue. Tests: `tests/test_battery_classes.py`.

- [x] TST-013 The 21 foundational types are profiles, a script and a test on the sourced catalogue
  - **Result:** `catalog_data/profiles/tNN-*.json` hold the 21 types as whole requests asking a confidence of 0.90; the service seeds them beside the six reference aircraft (27 profiles). `scripts/foundational_types.py` builds each on `catalog_data/sourced` with its workshop list and prints one line per type; `tests/test_foundational_types.py` pins the types that build (confidence, no failed proof, propulsion, controller and battery, a take-off mass inside the type's range, a workshop list) and those refused with their constraint and numbers, as a ratchet. docs/TESTING.md lists the expectations.

- [x] ENG-165 A harness where no power board carries the build, and a wiring list that names what the build carries
  - **Result:** the catalogue serves one power distribution board (140 A), so every hexa whose full-throttle current passes three times that was refused on 'Current to PDB', among them the cinema type's best candidates at 96 % confidence. A candidate whose board fails its cells or current proof is evaluated again without it (`search._without_board`): the ESC runs are spliced to the pack leads in a harness the workshop builds, the build's warning names the board that could not carry it, and its two-pack twin is a harness too. `wiring.power_layout` reads what the build carries, and the wiring list, the guide and the bench steps follow it: 'Power distribution board' with a board among the parts, 'Power distribution harness' for separate ESCs without one (each run sized, a unit that drives several motors carrying them all), the pads of the one ESC board otherwise, where a quad on a four-in-one above 8S used to be told to wire a board and four ESCs it does not have. The heavy cinema hexacopter builds: 18.76 kg, 25.5 min, 96.0 %. Tests: `tests/test_power_harness.py` (3).

- [x] CAT-071 KDE's ESCs state one channel through their one control lead
  - **Result:** `kde._one_control_lead` computes one channel where a KDE ESC page prints one control lead of three wires ('ESC Control Lead: 22 AWG, 3-Wire JR (W-R-B)': one throttle signal); two control lead lines, a lead that is no three-wire lead and a typed count give nothing. The eleven KDE ESCs held for that one field are served and priced from the saved store pages: 20 to 125 A continuous, up to 14S, the largest ESC the catalogue serves (100 A before). The heavy cinema hexacopter gains margin (98.5 %) and the sprayer reaches 89.8 %. Tests: `tests_scrape/test_tmotor_esc.py::test_kdes_one_three_wire_control_lead_gives_one_channel`, `tests_scrape/test_required_fields.py`.

- [x] ENG-166 A tethered aircraft flies on ground power
  - **Result:** `tether_m`, `tether_g_per_m` and `tether_power_w` (all three or none) are the request's figures for a tether system the catalogue does not hold (DECISIONS.md section 2); a fibre aircraft takes none, and a tethered one is not one way and reaches no farther than its tether. The cable lifted at full height is a line of the mass table with the request as its provenance. The checks `tether_power` (hover power within `tether_power_fraction`, 0.8, of the tether's) and `tether_reserve` (the pack alone hovers `tether_reserve_min`, 3 min) stand in for endurance and range, the confidence samples both, the search sizes the pack for the reserve, and each refuses with numbers (the least power any lifting combination hovers on). 'Tether drag in wind' and 'Tether supply to the pack' are UNVERIFIED proofs; ArduPilot lands on a low pack; the guide, the evidence, the form and the labels carry the tether; policy version 18 adds the two margins, both user-adjustable. A payload refusal now counts the mission equipment and the tether the request states instead of answering '0 kg'. The tethered overwatch type builds: 10.45 kg with 3 kg of equipment and 100 m of cable, 893 W of the tether's 2,500 W at hover, 9.1 min of reserve, 98.0 %. Tests: `tests/test_tether.py` (5), `tests/test_evidence.py` (the two checks' margins).

- [x] ENG-167 The search keeps the pairs that can fly the mission and says why the others cannot
  - **Result:** `search._beam` leaves out a pair whose derated thrust is under the weight of its own motor and propeller at the thrust-to-weight floor (a 2 kg heavy-lift motor on a 3 in propeller, which the catalogue's 'up to' ranges allow) and a pair with no thrust figure at all, each named in the skip reasons before any ESC is tried; for a pinned propeller size every motor that states neither a propeller range nor a test table is named too. A refusal for a size nothing flies now says so: the micro whoop and the sub-250 g type read 'no thrust figure in the catalogue for this propeller' and 'the motor states neither a propeller range nor a test table, so no propeller is paired with it' where they quoted a 150 A heavy-lift motor short of an ESC. Beside the pairs that lift most and those that hover most efficiently, the beam keeps the lightest pairs that still carry the request's cargo, mission equipment and tether at the floor (`AIRFRAME_SHARE`), so a small mission keeps the small pair that is enough for it. Tests: `tests/test_beam_pairs.py` (4).

- [x] SCR-067 A part is priced on the page it was read from
  - **Result:** `match.own_pages` reads, from the sources each part's fields cite, the store's product pages the part came from, and both listing jobs match with them. A part read from one page of a store is excluded on every other page of it: six prices that were another product's are gone (T-Motor's U15L and U15XL combos priced as the motors, three iFlight stacks and one other board priced as flight controllers, 110 to 1,699 USD). A page's only listing, with no variant, prices the only part read from that page whatever its title prints, so the 17 Polish propellers (the store prints 'P21*6.3', the part is 21X6.3) and 23 more T-Motor propellers are priced. A size printed with a star or a times sign is the size. 'N pcs/pair' is one pair: the separated G27*8.8 set was priced at half its 247.90 USD. APC's store names no brand, so its listings are APC's and T-Motor's '12X4' no longer rivals APC's; the store's own part number is not made ambiguous by the shorter code its title starts with ('B14X10E' in 'B14X10E-T'), which prices 61 more APC propellers; every rival is checked, not the runner-up alone. A listing its page no longer gives is withdrawn: the writer drops the row for a page read again (`reread`), and `ingest.cli listings --whole` takes the lines as every current listing and drops the others with their history. 1,062 of the 1,543 parts builds use are priced (960 before), 972 in stock. Tests: `tests_scrape/test_listings.py` (the star size, the page key, the own page, the withdrawal, the maker's store), `tests_scrape/test_jobs_cli.py::test_a_saved_page_prices_the_part_read_from_it_and_another_products_price_is_withdrawn`, `tests/test_catalogue_round.py::test_listing_lines_taken_as_the_whole_state_drop_a_withdrawn_listing_with_its_history`.

- [x] CAT-072 T-Motor's one-piece propellers are sold two a pair
  - **Result:** `tmotor.page_heading` reads the page's own heading ('P21*6.3 Prop-2PCS/PAIR') and `propeller_counts` files a pack of two where the page calls the propeller one piece and the heading sells two pieces a pair; four pieces of a separated two-blade propeller stay one pair, and any other count of one-piece propellers files none. 40 T-Motor propellers (Polish, NS, glossy and polymer straight) state their pack, so their line in a parts list is priced: a hexa on NS28*9.2 pays three pairs at 315.99 USD. Tests: `tests_scrape/test_prop_counts.py::test_a_one_piece_propellers_pack_is_the_pieces_its_heading_sells_a_pair`.

- [x] OUT-028 The guide of a build whose ground kit has no price, and costs in cents
  - **Result:** every type was driven through the running app, with every output route of each build opened. The guide route answered a server error for all of them: a parts bucket none of whose lines has a price has no total, and `guide_markdown` formatted it as a number. It now reads 'Aircraft $775; ground kit unpriced; fleet $98' with the unpriced parts named (`guide._bucket_usd`), in Markdown, HTML and PDF. A build's costs are rounded to cents where the result is made (the API returned 5637.329999999999). Tests: `tests/test_guide.py::test_a_bucket_with_no_priced_line_reads_unpriced_in_the_guide`.

- [x] TST-014 Every output the service gives is made for each type that builds
  - **Result:** `scripts/foundational_types.py::service_outputs` makes, as the routes make them, the parts list, the firmware sets with the bench steps, the wiring list and drawing, the guide, the placement drawings, the 3D scene, the printed parts and the explanation of each built type; the table prints 'outputs 8 of 8' and `tests/test_foundational_types.py` fails on any that raises. Through the app itself the built types answer on all 24 routes (the guide as Markdown, HTML and PDF, both placement views, the STEP and STL files of each printed part, the workshop list).

- [x] ENG-168 A request states the thrust-to-weight the aircraft is flown for
  - **Result:** the book defines the 5-inch racer by its thrust, 12 to 16 times its weight, and a request could ask no more than 5 on derated thrust (a margin's upper limit), so the racing type 'built' as a 0.61 kg 3S quad at 5.3. `thrust_to_weight` is a request field with no upper limit: the published static thrust over the take-off weight. Times the derate it is the build's thrust floor where it is above the wind's (`margins.thrust_floor`), on a transit mission too, with its origin on the result and in the check's words. The beam grounds a pair at the wind's floor only and the search tries every pack of a pair, so a figure none reaches is refused on thrust-to-weight with the highest published figure any combination reaches and the build that reaches it. The racer's profile asks 12 and is refused with numbers: 9.46 is the most the catalogue reaches on a 5 in propeller (0.97 kg on 6S); asking 6 builds at 9.46 and 96.7 % confidence. The type table's take-off masses are the book's (the racer's 0.48 kg and the freestyle's 0.8 kg were set at 0.8 and 1.0). 16 of the 21 types build at 90 % or more. Tests: `tests/test_thrust_to_weight.py`, `tests/test_foundational_types.py`.

- [x] WEB-030 The form asks the thrust-to-weight and the refusal banner prints no identifier
  - **Result:** 'Thrust-to-weight' is a field of the form's 'What it must do' group with the engine's help text, and a refusal on it marks that field. The banner names a margin a line leads with by the margin's label, a request field by its own (mission equipment, tether length, tether power, GPS, video system, gust and cells were printed as identifiers) and any identifier left in the line in words.

### The design library, the README and the generator

- [x] DAT-031 Every seeded profile asks a confidence of 0.90
  - **Result:** the six reference profiles ask `confidence_refuse_below` 0.90 like the 21 types, so the picker's fibre reference builds a 30 in quad at 99.6 % where it built an 18 in one at 69.1 %. The fixture tests keep the six as plain missions (`tests/fixtures/profiles/`, with two more that ask 0.90 for the library's tests): the synthetic catalogue reaches 42.9 % on the fibre aircraft, and the evidence, API and page tests on it prove other things. `tests_db` pins the seeded requests.

- [x] ENG-169 A design record: a build with what computed it and who verified it
  - **Result:** `rotorforge_engine/designs.py` makes a build into a `DesignRecord` only when it stands at the confidence its request asks with no failed proof, every requirement check met, the eight service outputs and the workshop list made and the mass table adding up with the cargo (`shortfalls` names each with its numbers). A record copies the engine's figures, every interface that is not proven with both sides and its note, the geometry of the placement, and what computed it (engine version, policy version and hash, catalogue hash, seed, run id). `verifications` is a list kept in order: Claude Mythos 5.2 made the first entry of every record, and a contractor who builds and flies the aircraft adds one with the confidence they stand behind and what they measured. `catalog_data/designs/profiles.json` states what the engine answers to each of the 27 profiles: 20 build at 0.90 or more (16 of the 21 types, 4 of the six reference aircraft) and 7 are refused with their numbers. `tests/test_designs.py` (18 tests).

- [x] TST-015 The library is what the engine says today
  - **Result:** `tests/test_foundational_types.py` builds the 27 profiles as `scripts/designs.py verify` does and compares the library with the answers (`differences`: a row's outcome, hashes, confidence, aircraft and refusal numbers; a record's run id, parts and headline figures), so a catalogue, policy or engine change that moves an answer fails until `verify` is run again by whoever vouches for it; `python scripts/designs.py check` prints the same. Every generated record is read against its run's report and three are built again to the same run id. `scripts/foundational_types.py` is gone: `check` prints its table.

- [x] API-018 The design library over HTTP
  - **Result:** `/api/profiles` gives each shared profile its `verification` (the answer, who verified it and when, `current` false when the catalogue or policy served is not the one it was computed on), null once its request is no longer the one that was checked; `/api/designs`, `/api/designs/{id}` and `/api/designs/{id}/card.svg` serve the designs, a record and its card. The library is read again when it changes on disk. `DESIGNS_DIR` in the settings, the example environment and compose. `tests_api/test_designs.py` (7 tests).

- [x] WEB-031 The picker shows each profile's verified answer, and the Designs page is the library
  - **Result:** the profile list is grouped (reference aircraft, foundational types, shared, the user's own) with each verified profile's confidence or "refused" after its name; under it a line states the build's confidence and aircraft or the refusal's constraint with what was asked and what is possible, and who verified it when, for as long as the fields are the profile's own. The Designs page (a placeholder before) lists every design on its card in the page's theme, by origin and in three orders, and opens one in the picker with its request filled in. `tests_web/test_designs.py` (4 tests).

- [x] OUT-029 A card for every design and a README written from the records
  - **Result:** `outputs/card.py` draws a design from above to scale from its record's geometry with a scale bar, its figures, its confidence against the confidence asked and its verifier, and a refused profile with its constraint and numbers; self-contained SVG in the theme's colours, light or dark with the page. `python scripts/designs.py pictures` writes the cards, the banner, the badges, the pipeline, the fleet at one scale and the span chart under `docs/assets/`, and the README's results block between two markers; the screenshots are in both themes. `tests/test_readme_pictures.py` holds every picture and the block to the records and every link to a file.

- [x] LLM-013 A model proposes requests for aircraft the library does not hold, and the engine builds every one
  - **Result:** `rotorforge_llm/propose.py`: a seeded draw of crossings (two parents, a scale from 0.25 to 6, one of thirteen twists), one forced tool call per batch, and a screen that keeps a proposal only when it sets mission fields alone, is a valid request with nothing missing, states no number its request does not, and is no request already held. `python scripts/designs.py generate` builds every kept proposal at 0.90 and writes the records and a report of every draw's outcome after each build; `--resume` goes on with an interrupted run. Providers: the Anthropic API, a file exchange a Claude Code session answers, and a rule-based stand-in. The API key of this machine was rejected by the API (401), so the runs here were answered through the exchange by Claude Mythos 5.2 sessions that read nothing but the request file. Two runs: 100 draws from seed 1, then 50 from seed 2 whose parents include the first run's designs. Of the 150 requests 102 are kept at 0.90 or more (0.58 kg to 19.53 kg at take-off, 4.2 to 30 in propellers, 54 quads and 48 hexas, 93 different propulsion sets) and 48 are refused with their numbers: confidence 13, endurance 12, range 12, payload 8, the size limit 1, payload and range 1, fibre length 1. By scale: 43 of 47 scaled down build, 19 of 21 at the parent's scale, 25 of 36 up to twice, 15 of 46 beyond twice. The runs also found what the tool then fixed: the model was shown 30 generated designs while its parents were drawn from 68 (every parent of a round's draws is shown now), a resumed run asked for answers by call number (the exchange names its files by the draws they hold), and a build on a catalogue frame with nothing to mount was held back for an empty printed-parts list (an empty list is that answer). `tests_llm/test_propose.py` (27 tests) and `tests/test_design_generation.py` (6 tests: verify, check, generate and resume from end to end on the fixture).

- [x] ENG-170 A wide search holds half the memory, and a refusal states its check's own words
  - **Result:** four parallel generation workers took the 15 GB development machine down: a search of 22,800 selections held 1.8 GB, 74 KB a candidate, half of it the proofs of rejected candidates that nothing reads again. A candidate that is not feasible keeps only its failed proofs once filed (`Candidate.lighten`): 0.8 GB on the same search with the same result. The tool builds in worker processes that serve one build each and starts another only while memory is available (`build_all`). A refusal on a check with no sentence of its own printed a Python list ("['span under 250 mm']"); it now reads "span under 250 mm" and "273 mm on the closest combination". A range of 27.99 km against 28 km asked read "28.0 km is the most any combination achieves"; a figure short of the one asked is printed short of it. The calculator check's facts of a profile leave out its margin fields.

### The logo

- [x] OUT-030 The logo as vector paths, animated
  - **Result:** `scripts/trace_logo.py` turns `rotorforge_logo.png` into thirteen vector parts (`rotorforge_engine/outputs/assets/logo.json`): the two colours' coverage contoured at sub-pixel accuracy, shapes by the even-odd rule, each rotor cut from its motor pod at the neck, and cubic curves that stay within 0.45 px (of 740) of the picture's own contours, 13 KB in all. `outputs/brand.py` draws every logo from them: the file (`docs/assets/logo.svg`, `/logo.svg`), the still mark in a square (`/favicon.svg`), the mark set into a page in the page's colours and the mark inside another drawing. The animation is CSS in the file: the drone hovers, each rotor's blades swing about their hub, a dimming runs round the ring's four arcs and the spike and brow pulse with it; it stands still under `prefers-reduced-motion`, and its colours follow a light or a dark ground. `tests/test_brand.py` (8 tests, one holding the paths to the picture).

- [x] WEB-032 The logo everywhere the product shows a mark
  - **Result:** the header of every page carries the mark beside the name in the theme's tokens `--rf-logo-body` and `--rf-logo-ring` (the logo's own slate and blue on the light theme, light with a lifted blue on the dark one), in place of the star in a square; the home page's hero carries it large; it is the tab icon of every page, of the guide and of the API documentation; the guide's HTML is headed by the still mark (the PDF keeps its text); the README's banner carries the animated mark and its eight screenshots were taken again. The old mark is gone from the icon set. `tests_api/test_brand.py` (3 tests), `tests_web/test_brand.py` (2 tests).

- [x] WEB-033 A footer that rests at the bottom of the window, with the company and the contact
  - **Result:** the page is a column the main area fills, so on a page shorter than the window the footer rests on the window's bottom edge instead of floating under the content, and it ends a longer page. It was one line with two links; it now carries, under a thin line of the action and accent colours, the still logo with what Rotorforge is, the pages, the API documentation and service health, and the contact: Kohi Research Corporation at kohirc.com, and Hamed Kohi, founder of KRC and builder of Rotorforge, at hkohi@kohirc.com, with a closing line naming the company. Four columns from `md`; on a phone the two lists of links sit side by side. A style set into a page is the whole page's, so the footer's still logo moved with the header's: a still mark now stands still under a class of its own. `tests_web/test_footer.py` (3 tests) and a test in `tests_api/test_brand.py`.

### The descriptions

- [x] DAT-032 Every built reference design and type says what its drone is and what it is for
  - **Result:** the 20 records under `catalog_data/designs/reference/` and `types/` carry a `description` of 537 to 699 words, written from `Rotorforge_Reference_Drone_Types.pdf` and the record's own figures: what the drone is, its purpose and missions, how it is flown, what shapes its design, how the engine's build answers the request and what a builder checks by hand. It quotes no price, so a listing that moves leaves it true. `test_every_reference_and_type_design_says_what_the_drone_is_and_what_it_is_for` in `tests/test_foundational_types.py`.

- [x] ENG-171 A description is kept only while the record states the aircraft it was written about
  - **Result:** `DesignRecord.description` (DECISIONS.md section 5). `stated_aircraft` is what a record states about its aircraft: the whole record but what computed and verified it, its costs, the workshop's totals and each part's price, store and link. `with_description` carries a description to a recomputation only while that is unchanged. `scripts/designs.py verify` wrote every record anew and so lost every description; it now keeps each one whose aircraft is unchanged and names each one it drops, for an aircraft that changed or a profile that no longer builds. `tests/test_designs.py` (2 tests: the rule, and `verify` from end to end on fixture builds).

- [x] API-019 The design list and a seeded profile's verification carry the description
  - **Result:** `/api/designs` gives each design's `description`, the record gives it whole, and a seeded profile's `verification` carries the description of the design it names (null for a refusal). `tests_api/test_designs.py`.

- [x] WEB-034 The Designs page and the picker show each design's description
  - **Result:** `DesignDescription` shows the first paragraph and opens the rest under "Read the whole description". The Designs page has it under each described card; the picker has it under the verified line of a loaded reference or type profile, or of a design opened from the Designs page, and it goes with the line when a field changes. `tests_web/test_designs.py` (the 4 tests extended).
