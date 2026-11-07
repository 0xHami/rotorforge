# TODO

Open items only. A finished item is removed and the area doc describes the result. `python scripts/checklist.py`
lists them. Prefixes and numbering: CLAUDE.md §3.

## Owner actions (gated sources, docs/SOURCES.md)

- [ ] GAT-007 eCalc: create the ecalc.ch account, buy *xcopterCalc for multicopters, 12 months* ($11.49 without VAT, read 2026-11-06; not the bundle), put `ECALC_USER` and `ECALC_PASSWORD` in `.env` on the acquisition machine, open the calculator once and check the selectors in `rotorforge_scrape/gated/ecalc.py`; `python -m rotorforge_scrape.gated status` shows `ecalc open` — unblocks CAT-013, PHY-004
- [ ] GAT-009 Keepa (prices only): account and the 20-tokens-per-minute plan (49 euro a month by third-party reading, re-read on keepa.com), set `KEEPA_API_KEY` — unblocks the Amazon half of SCR-024
- [ ] GAT-010 AliExpress (prices only): affiliate registration and an open-platform app (free, reviewed by hand), set `ALIEXPRESS_APP_KEY`, `ALIEXPRESS_APP_SECRET`, `ALIEXPRESS_TRACKING_ID` — unblocks the AliExpress half of SCR-024
- [ ] GAT-013 KDE Direct: one email confirming that a parts picker leading to orders falls under the copyright clause "for the purposes of ordering or promoting KDE Direct products"; record the answer on the register row
- [ ] GAT-014 Publisher permissions, one email each, the answer recorded on the register row as `override` or `terms: permits`: stores RaceDayQuads, NewBeeDrone, Rotor Riot, Pyrodrone (read `products.json`), GetFPV (read its terms in a browser and set the row), ReadyMadeRC (CAPTCHA); manufacturers Grepow, Foxeer, GEPRC, Diatone, Hobbywing, MAD Components, the Holybro store, the Tattu store and BrotherHobby (ask), Gemfan and SunnySky (read the terms in a browser), Axisflying (confirm the copying clause), Matek (decide the browser route), DALPROP (name the current domain) — unblocks the live listing refresh for the US stores and the placeholder adapters

## Waiting on a gate

- [ ] CAT-012 Image transcription validated on T-Motor: three or more uav-en table pictures (seven saved under `catalog_data/raw/images/`) against parsed HTML tables of the same motors (the store's; only the U8II Pro KV100 has one until SCR-041 fixes the store's product URLs), `python -m rotorforge_scrape.gated validate-images`, at least 98 % of numeric cells within 2 %, the report saved under `catalog_data/reports/`; then `tmotor_uav` gets its seeds and status built — test: the harness report on the saved pairs
- [ ] CAT-013 eCalc read: twenty motors through `read_motor_records` on the logged-in session, Rm and Io merged into the existing records by `merge_candidates`; the battery dropdown selectors read on the first visit and `read_battery_database` built — test: merged provenance with derivation `read_calculator` and licence `private_use` (GAT-007)
- [ ] PHY-004 eCalc cross-check: the 5-inch and 7-inch reference aircraft's hover current and flight time from eCalc as numbers in `tests/fixtures/ecalc/*.json`; `ecalc.compare_predictions` within 10 % — test: `tests_scrape/test_gated.py` (GAT-007)
- [ ] SCR-024 Live listing fetchers: Keepa by ASIN (`gated/amazon.py`: current price, offer count; unpriced when no current price) and the AliExpress Affiliate API (`gated/aliexpress.py`) into the listings writer — tests: on saved API replies (GAT-009, GAT-010)

## Engineering

- [ ] SCR-038 miniquadtestbench reader (`adapters/databases/mqtb.py`): the motor index page, each test page, the thrust / current / RPM table per propeller at the 10 s crawl delay; pages saved verbatim; CandidateRecords with publisher class `professional_database` and derivation `parsed_html`; the tables join `physics.validation.residual_report` so the fallback model is validated at 3 to 7 inches — tests: on saved pages under `tests_scrape/fixtures/miniquadtestbench.com/`
- [ ] CAT-025 `html_tables.spec_pairs` reads `Key: value` lines separated by `<br>` inside a `<div>` (UEESHOP sites) — test: the eight pairs of `tests_scrape/fixtures/hqprop.com/product_ethix-p2_excerpt.html` parse
- [ ] CAT-026 Battery synonyms in `normalise.canonical_key`: "Cell Count", "Nominal Voltage", "Discharge Rating", "Output Connector", "Approx. Weight"; a four-cell header row read as two pairs — test: cells, C rating, connector and mass parse from `chinahobbyline.com/product_speedy-pizza-2200mah-6s_excerpt.html`
- [ ] CAT-027 Propeller sizes to `diameter_in`, `pitch_in` and `blades` ("5x4.3x3", "T36X3X3") instead of an unconsumed `prop_size` key — test: both parse
- [ ] CAT-028 Flight-controller prose: "Power Input: 3S - 6S Lipo" to cells, "16- PWM servo outputs", "3 general purpose serial ports", "STM32H7" in `board_page_facts`, SERIAL0..7 lists counted; "Max input voltage 0V to 10V" no longer read as cells and "32 Bit" no longer as `io_a` — test: on the saved SpeedyBee, ArduPilot and PX4 excerpts
- [ ] CAT-029 Betaflight `config.h` parser for the current `betaflight/config` repository (4.5+ boards) — test: a saved `config.h` yields outputs, UARTs, gyro, MCU
- [ ] CAT-030 UIUC propeller data parser (RPM / CT / CP columns, one file per propeller and speed) so the `uiuc` adapter leaves placeholder — test: static coefficients from a saved file
- [ ] CAT-031 Markdown spec route for GitBook documentation sites (Holybro serves every page as `<path>.md`, listed by `llms.txt`) — test: processor, IMUs, UARTs and mass from a saved `.md` page
- [ ] CAT-032 EMAX layouts: one candidate per KV variant from the per-KV table, thrust tables named by the `<h3>` above them, "Prop shaft: M5" no longer mapped to the propeller range — test: on `shop.emaxmodel.com/product_ecoii-3210_excerpt.html`
- [ ] CAT-033 iFlight synonyms "Interphase Resistance" (`rm_ohm`), "Input Volts" (cells), "Max Watt" (`max_power_w`) and one candidate per KV variant — test: on `shop.iflight.com/product_xing2-2207_excerpt.html`
- [ ] SCR-041 Discovery honours `<base href>`: relative links resolve against the document's base (T-Motor's category pages declare `<base href="https://store.tmotor.com/">`; resolving against the page URL gave `/categorys/product/...`, which answers 404 for 207 of 213 records) — test: the saved T-Motor category page yields `/product/<slug>.html`
- [ ] SCR-043 Sitemap indexes whose children share one path (BigCommerce `xmlsitemap.php?type=products&page=1`, `&amp;` in `<loc>`) are followed — test: the saved SpeedyBee index files its product URLs
- [ ] CAT-035 Calculator records merged into manufacturer records: eCalc motors matched to the catalogue's manufacturer motors by brand, size code and KV (deterministic; ambiguity leaves a record unmatched with the reason); fields the manufacturer omits (Rm, Io) join the manufacturer record under its id with the calculator's provenance, a disagreement above 8 % flags a conflict; `promote` runs the match; the eCalc reader takes its targeted list from the manufacturer motors held — tests: on excerpts of real records
- [ ] ENG-139 An autonomous build's cruise speed against the optical-flow navigation limit ((`EK3_FLOW_MAX` − 1) × (0.7 × rangefinder range − 1 m)): a WARN naming the rangefinder range or velocity source that would allow it — test: the autonomous reference build at 60 km/h with a 12 m lidar warns
- [ ] SIT-011 `MissionController.start()` takes off the way the harness does for a GPS-less aircraft: arm in ALT_HOLD, climb, then GUIDED — test: the state machine against `FakeLink` and the simulator

## Milestone acceptance still open

- [ ] CAT-034 The six reference aircraft build from sourced parts: `demo.py --catalogue catalog_data/sourced` and the web UI, at least 150 sourced components, the training aircraft without a frame spec, every number traceable to a source URL, every sourced part with at least one US listing with a dated price; number-level bands recorded through the golden files — the output of the nightly discover, specs and promote runs plus GAT-014
- [ ] PHY-009 Drag-area scaling validated against KRC flight logs (speed, power, mass) imported through the measured-data path — test: within 25 %
- [ ] WSH-003 The workshop list for 10 aircraft and 2 technicians from at least 20 sourced tools (chargers 6S / 12S / 14S, irons, thrust stands, safety) ingested with their publishers' register rows — test: the list prices every must-have line
- [ ] LLM-012 One real Mode 3 conversation per reference aircraft with the model (GAT-008); the transcripts kept under `tests_llm/fixtures/` as scripted replies — test: each fills every field and builds
