# 06 — Catalogue and ingestion

## 6.1 Source policy (DECISIONS §5)

Reliable: the manufacturer's own documentation, or a professional database (paid or
free) that publishes real specified or measured data — eCalc included under private use.
Not reliable: reseller spec copies, forums, video, memory, conversation, the contractor's
files. Extraction is automated from whatever format the publisher uses; every field
records source id, derivation and date; every source carries a licence flag.
`docs/SOURCES.md` lists publishers, formats and the extractor for each.

## 6.2 Pipeline (built, tested on samples; not yet run against live sites)

Fetching is the acquisition layer's job: discovery, robots and terms, pacing, raw captures
and browser sessions are specified in `17_ACQUISITION.md` (`rotorforge_scrape/`). This
document covers what happens to a captured page: parse → normalise → validate → promote.
Today `ingest/fetch.py` and `ingest/ecalc_playwright.py` do network inside the engine
package; SCR-006 and SCR-017 move that out, and the parsers stay here.

```
fetch(url) ─► save_capture (raw bytes, sha256) ─► parse by format ─► normalise_record ─► CandidateRecord
   │                                                   │                     │
   │                                                   ├ html_tables.spec_pairs / thrust_tables
   │                                                   ├ pdf_tables.parse_pdf (pdfplumber | pdftotext)
   │                                                   ├ apc_dat.parse_per3 (ct0/cp0 from J=0 rows)
   │                                                   ├ image_table.transcribe_image (vision model, EXTRACTED_IMAGE)
   │                                                   └ ecalc_playwright (READ_CALCULATOR, licence private_use)
   ▼
write_candidates(catalog_data/candidates/*.json) ─► cli promote ─► validate_all + cross_source_conflicts + is_sourced ─► catalog_data/sourced/
```

Module reference (`rotorforge_engine/catalog/`):

| Module | Functions | Status |
|---|---|---|
| `store.py` | `Catalogue`: add_source/add_component/add_listing, `load_dir`, `save_dir`, `rebuild_summaries`, `publisher_of`, `is_sourced`, `of(category)`, `get`, `unit_price`, `summary`, `source_licence_flags`, `stats` | built |
| `validate.py` | `validate_motor/propeller/battery/frame`, `cross_source_conflicts`, `validate_component`, `validate_all`, `ValidationReport` | built |
| `ingest/base.py` | `RawCapture`, `CandidateRecord` (`component_id`, `to_component_dict`), `make_source`, `save_capture`, `write_candidates` | built |
| `ingest/normalise.py` | `canonical_key` (category-aware synonyms), `number(s)`, `cells_range`, `stator_from_code`, `mount_pattern`, `prop_size`, `dims_mm`, `to_milliohm_if_needed`, `normalise_record`, `thrust_column` | built |
| `ingest/html_tables.py` | `spec_pairs`, `thrust_tables`, `parse_component_page` | built |
| `ingest/pdf_tables.py` | `pdf_text`, `pdf_tables`, `spec_pairs_from_text`, `thrust_tables_from_rows`, `thrust_tables_from_text`, `parse_pdf` | built |
| `ingest/apc_dat.py` | `parse_per3`, `prop_from_filename` | built (format from APC docs; verify on a real file) |
| `ingest/image_table.py` | `transcribe_image` (Anthropic vision), `to_schema_tables` | built, needs API key to run |
| `ingest/ecalc_playwright.py` | `read_motor_fields`, `run` (selectors in `ECALC_SELECTORS`, adjust after inspecting the page) | built, untested live |
| `ingest/fetch.py` | `fetch_bytes`, `ingest_url`, `ingest_capture` | built |
| `ingest/cli.py` | `url`, `file`, `validate`, `promote` | built |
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
9. eCalc pass for Rm/Io on every motor above (private use, Playwright).
10. Bench databases: miniquadtestbench for 5-inch motors, Tyto for mid-size; APC .dat for every APC prop.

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
- [ ] CAT-011 Run `ingest url` against one real T-Motor page on a KRC machine; fix selectors/synonyms; record the first real sourced motor — test: promote succeeds
- [ ] CAT-012 Image transcription validated on 3 real T-Motor thrust-table images against their PDF versions — test: field-level agreement ≥ 95 %
- [ ] CAT-013 eCalc Playwright selectors confirmed; 20 motors read; Rm/Io merged into existing records with derivation READ_CALCULATOR and licence private_use — test: merged provenance
- [ ] CAT-014 Site adapters: T-Motor, Hobbywing, Holybro docs, Tattu, iFlight, GEPRC, HQProp, Gemfan, APC (URL discovery + category) — one test per adapter on a saved page; the adapters live in `rotorforge_scrape/adapters/` and this item is ticked when SCR-013 and SCR-014 are
- [ ] CAT-015 Bench adapters: miniquadtestbench results pages, Tyto database pages — tests on saved pages; ticked with SCR-016
- [ ] CAT-016 Betaflight unified-targets parser (motor outputs, UARTs, gyro) — test on 3 target files
- [ ] CAT-017 ArduPilot/PX4 hardware list parser (UARTs, outputs, firmware support, offboard=true) — test on saved pages
- [ ] CAT-018 Merge logic when the same part is ingested from several sources (per-field best provenance; conflicts flagged) — test: two sources, one conflict
- [ ] CAT-019 Listing loader: reads the JSON lines that SCR-029 writes (latest view per store, history kept, `stale` respected) into the catalogue and rebuilds summaries — test: load + summary
- [ ] CAT-020 Catalogue population per the plan in 6.5: ≥ 150 sourced components covering all six reference aircraft — acceptance: `demo.py` runs on `catalog_data/sourced` with no frame spec for the training aircraft
- [ ] CAT-021 Nightly validation job: re-run validator and cross-source conflicts; report in the admin page — test: job runs
- [ ] CAT-022 Licence audit: list every component carrying a private_use source; a public build of Rotorforge excludes them — test: filter works
- [ ] CAT-023 Measured-data import format (thrust stand CSV: throttle, thrust, current, voltage, rpm, temperature) with publisher_class measured_inhouse — test: import creates a table with σ 3 %
- [ ] CAT-024 Access gate in `ingest url` / `file`: a source whose register row says `prohibits_automation` or `unknown` is refused without a recorded override (SCR-002) — test: refused, then accepted with the override
