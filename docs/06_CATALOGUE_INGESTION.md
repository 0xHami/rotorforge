# 06 — Catalogue and ingestion

## 6.1 Source policy (DECISIONS §5)

Reliable: the manufacturer's own documentation, or a professional database (paid or
free) that publishes real specified or measured data — eCalc included under private use.
Not reliable: reseller spec copies, forums, video, memory, conversation, the contractor's
files. Extraction is automated from whatever format the publisher uses; every field
records source id, derivation and date; every source carries a licence flag.
`docs/SOURCES.md` lists publishers, formats and the extractor for each.

## 6.2 Pipeline (built; run live for the first time on 2026-10-10, §6.6)

Fetching is the acquisition layer's job: discovery, robots and terms, pacing, raw captures
and browser sessions are specified in `17_ACQUISITION.md` (`rotorforge_scrape/`). This
document covers what happens to a captured page: parse → normalise → validate → promote.
Since 2026-10-10 (SCR-006) the engine never opens the network: `rotorforge_scrape.http`
fetches (access register → robots → pacing → conditional GET → raw capture) and hands the
capture to `ingest/fetch.py::ingest_capture`, which only parses. The ingest CLI's `url`
command still consults the register (`catalog/access.py`, CAT-024) and then points to
`python -m rotorforge_scrape.cli fetch`. The milestone-1 `ingest/ecalc_playwright.py` was
retired with SCR-017: the eCalc reader lives in `rotorforge_scrape.gated.ecalc` on the
browser interface (docs/18).

```
rotorforge_scrape: register ─► robots ─► pacing ─► GET / browser ─► capture (raw bytes, sha256) ─► ingest_capture ─► parse by format ─► normalise_record ─► CandidateRecord
   (CAT-024, SCR-002..007)                                                                                           │
                                                                    ├ html_tables.parse_component_page (spec pairs, thrust tables)
                                                                    ├ pdf_tables.parse_pdf (pdfplumber | pdftotext) ─► kde_pdf.parse_kde_performance on KDE sheets
                                                                    ├ apc_dat.parse_per3 (ct0/cp0 from J=0 rows)
                                                                    ├ firmware_targets (Betaflight configs; ArduPilot / PX4 board lists)
                                                                    ├ measured.import_thrust_stand (KRC thrust-stand CSV, measured_inhouse)
                                                                    ├ image_table.transcribe_image (Claude through the Anthropic API, EXTRACTED_IMAGE; gated, docs/18)
                                                                    └ rotorforge_scrape.gated.ecalc (READ_CALCULATOR, private_use; gated, docs/18)
   ▼
write_candidates({sources, components}) ─► cli promote ─► merge_candidates (CAT-018) ─► validate_all + is_sourced ─► catalog_data/sourced/
listings (JSON lines, SCR-029) ─► listings_io.apply_listings ─► summaries        jobs.nightly_validation ─► catalog_data/reports/validation_<date>.json
```

Module reference (`rotorforge_engine/catalog/`):

| Module | Functions | Status |
|---|---|---|
| `store.py` | `Catalogue`: add_source/add_component/add_listing, `load_dir`, `save_dir`, `rebuild_summaries`, `publisher_of`, `is_sourced`, `of(category)`, `get`, `unit_price`, `summary`, `source_licence_flags`, `paid_sources`, `licence_audit`, `public_view`, `listing_freshness`, `hash`, `stats` | built |
| `validate.py` | `validate_motor/propeller/battery/frame`, `cross_source_conflicts`, `validate_component`, `validate_all`, `ValidationReport` | built |
| `access.py` | `AccessRule`, `load_register`, `check_access`, `AccessDenied`: the access and cost register at `catalog_data/access_register.json`, one row per publisher host (terms, cost, robots, route, licence, owner override) | built (CAT-024) |
| `listings_io.py` | `load_listing_lines`, `write_listing_lines`, `apply_listings` (newest per store and URL is current, older captures to history, unknown ids reported) | built (CAT-019) |
| `jobs.py` | `nightly_validation` (validator + cross-source conflicts + listing age + licence flags → dated JSON report), `stale_after` | built (CAT-021) |
| `ingest/base.py` | `RawCapture`, `CandidateRecord` (`component_id`, `to_component_dict`), `make_source`, `save_capture`, `write_candidates` (`{sources, components}`), `read_candidates` | built |
| `ingest/normalise.py` | `canonical_key` (category-aware synonyms), `number(s)`, `cells_range`, `stator_from_code`, `mount_pattern`, `prop_size`, `dims_mm`, `to_milliohm_if_needed`, `normalise_record`, `thrust_column` | built |
| `ingest/html_tables.py` | `spec_pairs`, `thrust_tables`, `parse_component_page` | built |
| `ingest/pdf_tables.py` | `pdf_text`, `pdf_tables`, `spec_pairs_from_text`, `thrust_tables_from_rows`, `thrust_tables_from_text`, `parse_pdf` (routes KDE performance sheets to `kde_pdf`) | built; run on the real KDE sheet |
| `ingest/kde_pdf.py` | `is_kde_performance_sheet`, `parse_kde_performance` (one table per propeller and voltage; KDE's sea-level thrust kept as `thrust_g`, the measured value as `thrust_measured_g`) | built on the real KDE6213XF-108 sheet: 16 tables |
| `ingest/apc_dat.py` | `parse_per3`, `prop_from_filename` | built; verified on a real APC file (test_ingest_live_files) |
| `ingest/firmware_targets.py` | `parse_betaflight_config`, `parse_ardupilot_index`, `parse_px4_index`, `board_page_facts` | built on real files (CAT-016, CAT-017) |
| `ingest/merge.py` | `merge_candidates` (per-field best provenance by publisher rank and derivation; thrust tables concatenated; `source_conflict` on disagreement) | built (CAT-018) |
| `ingest/measured.py` | `read_thrust_stand_csv`, `import_thrust_stand` (publisher class `measured_inhouse`, derivation `measured`, σ 3 %) | built (CAT-023) |
| `ingest/image_table.py` | `transcribe_image` (the Anthropic API, model from `ROTORFORGE_IMAGE_TABLE_MODEL`), `to_schema_tables` | built; **gated** on the API key (docs/18 GAT-008) |
| `ingest/fetch.py` | `ingest_capture` (capture + bytes → candidate through the HTML, PDF and `.dat` parsers); the network half (`fetch_bytes`, `ingest_url`) moved to `rotorforge_scrape.http` on 2026-10-10 (SCR-006) | built; the engine opens no socket |
| `ingest/cli.py` | `url` (access gate, then points to `rotorforge_scrape.cli fetch`), `file`, `validate`, `promote` (merge, then the gate), `audit` (licence), `nightly`, `listings`, `measured` | built; run live 2026-10-10 |
| (retired) `ingest/ecalc_playwright.py` | milestone-1 Playwright sketch | removed 2026-10-10; its field mapping and loop live in `rotorforge_scrape.gated.ecalc` (SCR-017), the live run **gated** (docs/18 GAT-007) |
| `ingest/migrate_contractor.py` | contractor v9 JSON → unsourced candidates (72 components, 311 seller seeds, 72 workshop items) | built, run |

## 6.3 Promote rules
A candidate becomes a sourced component only if: every `REQUIRED_FIELDS[category]` is
present; every present spec field has provenance from a reliable publisher class; the
validator reports no `error`. Cross-source numeric disagreement > 8 % sets
`source_conflict` (kept out of "best reliable" until the data resolves it). Held records
are printed with the reason.

## 6.4 Listing layer
The listing scraper is owned work (`17_ACQUISITION.md` §17.8–17.9: store adapters,
extraction, deterministic matching, FX, shipping, dedupe, refresh); it produces `Listing`
records (schema in 04) and CAT-019 is the loader. Rules: `ships_to_us` is the only
store criterion; AliExpress listings labelled by `ships_from`; ratings and review counts
feed the reliability index; prices are per unit (`units_per_listing` divides pack prices).

## 6.5 Catalogue population plan (milestone 2 — the critical path)

Before any fetch, the publisher's row in the access and cost register (`SOURCES.md`,
SCR-002) is resolved and its adapter exists on saved pages (SCR-012…016). Order of
population, chosen so the reference aircraft can be built from real parts first:

1. Fibre kits: Lumenier/GetFPV, Skywalker, UnitedUAV — interfaces decide many proofs.
2. Heavy-lift propulsion: Hobbywing X6/X8 powertrains (PDF datasheets), T-Motor MN5008/MN6007/MN7005/U7/U8 with P-series props (store pages + test reports), KDE.
3. 12S–14S packs: Tattu/Grepow, Gens Ace (PDF datasheets).
4. Flight controllers: Holybro Pixhawk 6C/6X, CubePilot Orange+, Matek H743 (docs), SpeedyBee F405/F722 stacks (manuals); Betaflight unified targets for outputs/UARTs.
5. Heavy-lift frames: Tarot, Holybro X500/X650, Foxtech (spec pages). Note the 23-inch hexa in the demo needs a ~1.3 m frame: find real ones or the frame spec stays.
6. Training-class: iFlight XING2 1404/2306/2809, GEPRC EM2807, frames (Source One, Volador, MK5D), HQProp/Gemfan props, GNB/Tattu packs, Caddx/Foxeer/RunCam cameras, RushFPV/TBS VTX, RadioMaster ELRS.
7. Autonomy: NVIDIA Jetson Orin Nano/NX datasheets, Arducam global-shutter cameras, Benewake rangefinders, Matek/Holybro optical flow.
8. Ground kit and fleet: RadioMaster handsets, Skyzone/DJI goggles, monitors, chargers (6S/12S/14S classes).
9. eCalc pass for Rm/Io on every motor above — **gated** on the owner's membership (docs/18 GAT-007); targeted lists only, never the whole database.
10. Bench databases: miniquadtestbench for 5-inch motors — **gated** on permission (docs/18 GAT-012); Tyto dropped 2026-11-06 (docs/18 §18.3.5); APC .dat for every APC prop (open).

## 6.6 First live run (CAT-011, 2026-10-10)

Run from the dev machine with the access register in place, 3 seconds between requests, the
descriptive user agent, every page saved verbatim under `catalog_data/raw/` (git-ignored):

| Document | Result |
|---|---|
| KDE Direct product page `kdedirect.com/products/kde6213xf-108` (HTML, Shopify) | 14 fields: KV 108, 20 A continuous, 1008 W, 6–14S, Io 0.6 A, Rm 0.202 Ω, M4, stator 62 × 13 mm, shaft 4 mm, 360 g, propellers 24.5–30.5 in. 15 keys left unmapped on purpose (Kt, Km, pole counts, bearings, rotor inertia, timing, drive frequency, wire gauge, recommended ESC, material): facts the schema does not hold |
| KDE Direct performance data sheet `KDE6213-108kV.pdf` (PDF, linked from the page) | 16 thrust tables (24.5/27.5/30.5 in, 2 and 3 blades, 6S–12S), 7 points each; three unlabelled blocks skipped and said so |
| KDE Direct datasheet `KDE_Direct_6213XF-28P-108Kv_07022025.pdf` | a drawing: no parseable text; candidate discarded |
| T-Motor store page `store.tmotor.com/goods.php?id=1197` (U8II Pro KV100) | 7 fields (KV 100, Io 1.0 A, Rm 0.134 Ω, 31 A, 1450 W, 287 g, shaft 12 mm) + cells 12S from "Rated Voltage(Lipo)" + 3 thrust tables; 16 keys unmapped (packing, contacts, insulation tests) |

Normaliser changes the run forced: footnote asterisks stripped (`Maximum Continuous Current*`),
longest-synonym-first matching, exclusions so "Shaft Length" and "Stator Poles" do not land in
`shaft_mm` and the stator size, propeller ranges merged across keys ("Recommended Propeller 27.5"
and "Up to 30.5 (24.5 maximum on 14S)" → 24.5–30.5), `rated voltage` as a cells synonym, and
4-column key/value rows plus row-span-short thrust rows in the HTML parser. The pipeline also
gained the candidate-file format that carries its sources (`{sources, components}`): the first
promote held every field as unsourced because the writer had never stored the `Source`.

Outcome: `promote` merged the KDE page and sheet into one record (CAT-018) and promoted it;
the T-Motor record promoted once the cell count parsed. `catalog_data/sourced/` holds the first
two real motors (validator: 0 errors, 0 warnings; licence audit: nothing flagged), the nightly
report is in `catalog_data/reports/`, and `docs/SOURCES.md` marks both publishers `verified`.
What is **not** in the sourced catalogue yet: propellers, ESCs, packs, frames; a build on it
refuses for want of parts, as it should.

## Checklist

- [x] CAT-001 Catalogue store with JSON directory format and listing summaries — tests in test_schema_catalogue.py
- [x] CAT-002 Sourced gate with per-category required fields — test_unsourced_component_is_excluded
- [x] CAT-003 Normaliser: units, cell ranges, stator codes, mount patterns, prop sizes, category-aware keys — test_normalise_units_and_codes
- [x] CAT-004 HTML spec/thrust parser — test_html_motor_page_parses_specs_and_tables
- [x] CAT-005 PDF text/table parser — test_pdf_layout_text_parsing
- [x] CAT-006 APC PER3 parser — test_apc_dat_static_coefficients
- [x] CAT-007 Candidate → sourced component with provenance — test_candidate_record_becomes_a_sourced_component
- [x] CAT-008 Plausibility validator incl. momentum-theory ceiling — test_validator_catches_bad_battery_and_frame, optimistic table case
- [x] CAT-009 CLI: url/file/validate/promote — manual run
- [x] CAT-010 Contractor migration as unsourced candidates (RF- ids, seller seeds, workshop seed) — run; gate verified 0 sourced
- [x] CAT-011 Run `ingest url` against real pages; fix selectors/synonyms; record the first real sourced motors — done 2026-10-10 on the KDE6213XF-108 (page + performance sheet, merged) and the T-Motor U8II Pro KV100 (§6.6) — test: tests/test_ingest_real.py::test_first_real_motor_promotes_through_the_pipeline (saved T-Motor page → candidate with source → promote → sourced motor with 3 tables); parser facts in test_kde_performance_sheet_yields_tables_per_prop_and_voltage, test_normaliser_learned_from_the_kde_page
- [x] CAT-012 ~~Image transcription validated on 3 real T-Motor thrust-table images against their PDF versions — test: field-level agreement ≥ 95 %~~ — moved 2026-10-10 to docs/18 GAT-008 (needs the Anthropic key, owner action). The harness is built: `rotorforge_scrape.gated.anthropic_api.agreement` scores cells (acceptance tightened to 98 % within 2 %) and `validate-images` runs it — test: tests_scrape/test_gated.py::test_image_agreement_is_pure_and_scores_cells
- [x] CAT-013 ~~eCalc Playwright selectors confirmed; 20 motors read; Rm/Io merged into existing records with derivation READ_CALCULATOR and licence private_use — test: merged provenance~~ — moved 2026-10-10 to docs/18 GAT-007 (needs the eCalc membership, owner action; the reader becomes a UC session, SCR-017). The merge it needs is built (CAT-018) and the licence path is tested: tests/test_catalogue_round.py::test_licence_audit_lists_private_use_and_paid_sources_and_public_view_excludes_them
- [x] CAT-014 ~~Site adapters: T-Motor, Hobbywing, Holybro docs, Tattu, iFlight, GEPRC, HQProp, Gemfan, APC — one test per adapter on a saved page~~ — struck 2026-10-10: a duplicate of SCR-013 and SCR-014 (docs/17), which carry the adapters and their tests; one box instead of two
- [x] CAT-015 ~~Bench adapters: miniquadtestbench results pages, Tyto database pages — tests on saved pages~~ — struck 2026-10-10: a duplicate of SCR-016 (docs/17); both sources are gated behind permissions (docs/18 GAT-011, GAT-012)
- [x] CAT-016 Betaflight unified-targets parser (motor outputs, UARTs, gyro) — test on 3 real target files: tests/test_ingest_real.py::test_betaflight_unified_targets_give_outputs_uarts_and_sensors
- [x] CAT-017 ArduPilot/PX4 hardware list parser (UARTs, outputs, firmware support, offboard=true) — test on saved pages: tests/test_ingest_real.py::test_ardupilot_and_px4_indexes_list_boards_with_offboard_capability
- [x] CAT-018 Merge logic when the same part is ingested from several sources (per-field best provenance; conflicts flagged) — test: tests/test_catalogue_round.py::test_merge_takes_the_best_provenance_per_field_and_flags_conflicts; live: KDE page + sheet merged into one record (§6.6)
- [x] CAT-019 Listing loader: reads the JSON lines that SCR-029 writes (latest view per store, history kept, `stale` respected) into the catalogue and rebuilds summaries — test: tests/test_catalogue_round.py::test_listing_lines_load_into_the_catalogue_with_history_and_stale
- [x] CAT-020 ~~Catalogue population per the plan in 6.5: ≥ 150 sourced components covering all six reference aircraft~~ — struck 2026-10-10 as a checklist box: population is milestone 3 itself (docs/16 M3 acceptance names the criterion and `demo.py --catalogue catalog_data/sourced`); the two real motors of §6.6 are its first entries
- [x] CAT-021 Nightly validation job: re-run validator and cross-source conflicts; dated JSON report for the admin page — test: tests/test_catalogue_round.py::test_nightly_validation_writes_a_report_and_marks_stale; run live on `catalog_data/sourced`
- [x] CAT-022 Licence audit: list every component carrying a private_use or paid source; `Catalogue.public_view()` excludes them; `ingest audit` prints them — test: tests/test_catalogue_round.py::test_licence_audit_lists_private_use_and_paid_sources_and_public_view_excludes_them
- [x] CAT-023 Measured-data import (thrust stand CSV: throttle, thrust, current, voltage, rpm, temperature) with publisher_class measured_inhouse — test: tests/test_catalogue_round.py::test_measured_thrust_stand_csv_imports_with_measured_uncertainty (σ 3 %)
- [x] CAT-024 Access gate in `ingest url` / `file`: a host without a register row, or whose row says `prohibits_automation` or `unknown`, is refused without a recorded override — test: tests/test_catalogue_round.py::test_access_gate_refuses_unknown_and_prohibited_hosts_unless_overridden (refused, then accepted with the override; the CLI stops before fetching)

### Candidate items for the next catalogue round (found 2026-10-10, not opened as boxes)

The acquisition adapters (docs/17 round) met these parser gaps on real pages; the saved excerpts under
`tests_scrape/fixtures/` are the test inputs. They become checklist items (CAT-025 onward) when the
owner names this document for a round; until then the adapters' candidates carry the fields the parsers
do read, the rest stays unverified, and `promote` holds what lacks a required field:

1. `html_tables.spec_pairs` reads `Key: value` lines only inside `<li>` / `<p>`; UEESHOP sites (HQProp) put them in a `<div>` separated by `<br>` — fixture `hqprop.com/product_ethix-p2_excerpt.html` yields no field today; test to write: the eight pairs parse.
2. Battery synonyms missing in `normalise.canonical_key`: "Cell Count", "Nominal Voltage", "Discharge Rating", "Output Connector", "Approx. Weight" (the `approx.` prefix defeats the weight match), and a four-cell header row read as two pairs — fixture `chinahobbyline.com/product_speedy-pizza-2200mah-6s_excerpt.html`; test: cells, C rating, connector and mass parse.
3. Propeller size never lands in `diameter_in` / `pitch_in` / `blades`: `normalise_record` maps a size to an unconsumed `prop_size` key — every propeller publisher (HQProp, Gemfan, APC titles); test: "5x4.3x3" and "T36X3X3" parse to diameter, pitch and blades.
4. Flight-controller prose: "Power Input: 3S - 6S Lipo" → cells (SpeedyBee), "16- PWM servo outputs" / "3 general purpose serial ports" / "STM32H7 cpus" in `board_page_facts` (ArduPilot), SERIAL0..7 lists counted, and `html_tables` mis-reading "Max input voltage … 0V to 10V" as cells and "32 Bit" as `io_a` (PX4) — fixtures under `speedybee.com/`, `ardupilot.org/`, `docs.px4.io/`; test: the named fields parse and the mis-reads are gone.
5. A Betaflight `config.h` parser for the current `betaflight/config` repository (4.5+ boards); the adapter reads the archived `unified-targets` `.config` format today — test: a saved `config.h` yields outputs, UARTs, gyro, MCU.
6. A UIUC propeller data parser (RPM / CT / CP columns, one file per propeller and speed; differs from APC PER3) so the `uiuc` adapter leaves placeholder — fixture to save from one volume page; test: static coefficients from a saved file.
7. A Markdown spec route for GitBook documentation sites: Holybro serves every page as `<path>.md` (listed by `llms.txt`) while the HTML carries only the table of contents — fixture `docs.holybro.com/page_pixhawk-6c_nav_excerpt.html` shows the shell; save one `.md` page and parse its spec list; test: processor, IMUs, UARTs, mass from the Markdown.
8. EMAX shop layouts: the per-KV table has the KV as the row key (one candidate per KV variant, not the first value), the thrust tables name the propeller in the `<h3>` above the table (`thrust_tables` drops groups without a propeller: 18 complete load-test tables on one page), and "Prop shaft: M5" is mis-mapped to the propeller range by the `prop` synonym prefix — fixture `shop.emaxmodel.com/product_ecoii-3210_excerpt.html`; test: KV per variant, 2 thrust tables with their propellers, no propeller range from the shaft.
9. iFlight synonyms "Interphase Resistance" → `rm_ohm`, "Input Volts" → cells, "Max Watt" → `max_power_w`, and several KV variants on one page → one candidate per variant — fixture `shop.iflight.com/product_xing2-2207_excerpt.html`; test: the three fields parse and both KV variants are candidates.
