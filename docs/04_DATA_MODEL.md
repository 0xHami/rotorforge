# 04 — Data model

Two layers (DECISIONS §5): one authoritative **spec record** per component with
per-field provenance; any number of **store listings** attached by component id. The
Pydantic models are built (`rotorforge_engine/schema/`); the database tables are
designed here and built in milestone 4 (`rotorforge_db/`, see `16_ROADMAP.md`).

## 4.1 Provenance (built)

| Model | Fields |
|---|---|
| `Source` | id (`src-<hash10>`), url, publisher, publisher_class, licence, retrieved_at, title, note |
| `PublisherClass` | manufacturer, professional_database, firmware_project, measured_inhouse, unsourced |
| `Derivation` | stated, parsed_html, parsed_pdf, parsed_dat, extracted_image, read_calculator, computed, measured, migrated_unsourced |
| `Licence` | commercial_ok, private_use, unknown |
| `FieldProvenance` | source_id, derivation, retrieved_at, note, derived_from[] |

`relative_uncertainty(publisher_class, derivation)`: measured 3 %, pro database 5 %,
manufacturer 8 %, +2 % image, +3 % calculator, +2 % computed; unsourced = 1.0 (never used).

## 4.2 Components (built)

Common (`ComponentBase`): id `RF-<CAT>-<hash>`, category, brand, mpn, name, mass_g, dims,
provenance{field→FieldProvenance}, datasheet_url, warranty_months, independent_tests,
source_conflict, notes. `REQUIRED_FIELDS[category]` must be present and sourced before a
part may take part in a build.

| Category | Model | Key fields |
|---|---|---|
| motor | `Motor` | kv, rm_ohm, io_a, io_at_v, max_current_a, max_power_w, cells_min/max, stator_dia/len_mm, shaft_mm, mount_patterns[], mount_screw, prop_mount, prop_min/max_in, max_altitude_m, thrust_tables[] |
| propeller | `Propeller` | diameter_in, pitch_in, blades, mass_g_each, mount, bore_mm, material, ct0, cp0, j/ct/cp curves, units_per_pack |
| powertrain | `Powertrain` | motor, esc, prop (optional), tube_diameter_mm, cells_min/max |
| esc | `ESC` | channels, cont_current_a, burst_current_a, cells_min/max, protocols[], firmware, bec[], mount_mm, telemetry, input_connector |
| flight_controller | `FlightController` | mount_mm, mcu, imus[], uarts, motor_outputs, firmware_support[], offboard_capable, cells_min/max, bec[], has_baro/osd/blackbox, can_ports, power_w |
| stack | `Stack` | fc, esc |
| frame | `Frame` | arms, wheelbase_mm, max_prop_in, material, arm_thickness_mm, arm_tube_diameter_mm, motor_mount_patterns[], stack_mounts[] ("none"/"plate" = any), camera_width_mm, battery_bay, max_takeoff_mass_g, payload_rails, folding |
| battery | `Battery` | chemistry, cells, capacity_mah, c_rating_cont/burst, ir_mohm_per_cell, v_nom/max/min_per_cell, connector, cycle_life, hazmat_class, max_altitude_m |
| receiver | `Receiver` | protocol, band_mhz, output_protocol, antenna, power_w |
| vtx | `VTX` | system, band_mhz, power_mw_max, antenna_connector, cells_max, input_v_min/max, power_w, camera_interface |
| camera | `Camera` | system, body_width_mm, shutter, resolution, power_w, interface |
| antenna | `Antenna` | connector, band_mhz, polarisation |
| fibre_kit | `FibreKit` | length_m, spool_mass_g, airborne_unit_mass_g, fibre_g_per_m, video_in[], control_out[], input_v_min/max, airborne_power_w, ground_video_out[], ground_control_in[], ground_unit_mass_g |
| compute | `Compute` | model, tops, ram_gb, power_w_typ/max, input_v_min/max, csi_ports, usb_ports, uarts |
| sensor | `Sensor` | kind, interface, range_m, power_w |
| gps | `GPS` | constellations[], has_compass, interface, power_w |
| release | `Release` | rated_load_kg, stall_current_a, voltage_v |
| pdb | `PDB` | cont_current_a, cells_max, bec[] |
| radio/goggles/ground_computer/charger/misc | `GroundItem` | protocol, cells_max, power_w, channels |

Thrust tables: `ThrustTable(voltage_v, prop_diameter_in, prop_pitch_in, prop_blades, prop_name, points[ThrustPoint(throttle_pct, thrust_g, current_a, power_w, rpm, voltage_v, efficiency_g_w)], provenance)`.

## 4.3 Listings (built)

`Listing(component_id, store, url, price_usd, currency_original, price_original, stock, in_stock, ships_to_us, ships_from, shipping_estimate_usd, lead_days_min/max, rating, review_count, units_per_listing, retrieved_at)`.
`ListingSummary` is rebuilt at load: best US unit price and store, seller counts, stock, weighted rating, review count.

Acquisition adds (DAT-023, design in `17_ACQUISITION.md` §17.8–17.9): `variant`, `sku`,
`barcode`, `fx_rate`, `fx_date`, `fx_source`, `match_method`, `match_score`, `stale`;
components gain optional `gtin` and `sku_aliases` for matching (SCR-025/026); `Source`
gains `access`, `cost`, `cost_note`, `terms`, `robots`, `robots_override` (DAT-025).

## 4.4 Requirements and results (built)

`RequirementSet`: control_system, mission_class (derived), layout, payload_kg, cargo_dims, range_km, endurance_min, one_way (derived), cruise_speed_kmh, wind, motor_out_tolerance, reserve_pct (10), fibre_length_km, sub_250g, video_system, needs_gps, ip_rated, altitude_m, temperature_c, prop_size_in, cells, max_dimension_mm, **design_life_flights** (None = reusable, 1 = single-flight), **pack_reused** (derived), **hover_share**, **precision_landing** (True), **gust_ms**, **margin_profile** (conservative | standard | minimal, default conservative), **margin_overrides** ({policy key: value}, validated against `Policy.user_adjustable` and `override_limits`), objective, budget_usd, budget_scope, quantity, sorties_per_day, technicians.
Results: `Build`, `Refusal`, `Feasibility` (fields in `schema/results.py`). `Build.margins` and `Refusal.margins` are `MarginsUsed(profile, values, defaults, overrides, derived)` where `derived` carries the lifetime/mission-derived floors with their origin; `Performance` carries `cruise_authority`, `mission_minutes`, `design_life_flights`; `Refusal.passes_under_profile` names a less conservative profile that would build, if any.

## 4.5 Database schema (designed — `rotorforge_db/`, milestone 4)

SQLAlchemy 2 async, Alembic migrations, SQLite and Postgres (ORM features only; `JSON` type,
no ARRAY, no Postgres-only indexes). Spec payloads stay JSON so the Pydantic models remain
the schema of record; indexed columns are duplicated for queries.

| Table | Columns (indexed *) | Notes |
|---|---|---|
| `sources` | id* PK, url, publisher, publisher_class*, licence*, retrieved_at, title, note | |
| `components` | id* PK, category*, brand*, mpn, name, mass_g, spec JSON, provenance JSON, datasheet_url, warranty_months, independent_tests, source_conflict*, status* (candidate/sourced/held/retired), created_at, updated_at | `spec` is the Pydantic dump |
| `component_index` | component_id FK, kv, cells_min, cells_max, diameter_in, wheelbase_mm, arms, capacity_mah, cont_current_a | numeric columns for fast candidate filtering |
| `thrust_tables` | id PK, component_id* FK, voltage_v, prop_diameter_in, prop_pitch_in, prop_blades, points JSON, source_id FK, derivation, retrieved_at | |
| `listings` | id PK, component_id* FK, store*, url, price_usd, currency_original, price_original, stock, in_stock, ships_to_us*, ships_from, shipping_estimate_usd, lead_days_min, lead_days_max, rating, review_count, units_per_listing, retrieved_at* | append-only; latest per (component, store) view |
| `listing_history` | same as listings + captured_at | for price stability (ENG-092) |
| `raw_captures` | sha256 PK, url, fetched_at, content_type, path, status, headers JSON, screenshot_path | one per fetched page/file (17 §17.7) |
| `crawl_frontier` | id PK, source*, url*, kind (sitemap/category/product/pdf/image/json), status* (discovered/due/fetched/blocked/gone), last_fetched, next_due*, etag, last_modified, content_sha, failures | the acquisition queue (17 §17.6); JSON lines until DAT-024 |
| `listings_unmatched` | id PK, store, url, title, candidates JSON, reason, captured_at | listings the matcher could not attach (17 §17.9); feeds adapter fixes, never the catalogue |
| `candidates` | id PK, component_id, record JSON, capture_sha, validation JSON, state (new/held/promoted), created_at | ingestion queue |
| `policies` | id PK, name, version, values JSON, created_at, created_by | the policy table history (profiles, whitelist and limits are part of `values`) |
| `margin_presets` | id PK, owner, name, profile, overrides JSON, created_at | a user's saved margin choices, reusable across builds (WEB-017) |
| `profiles` | id PK, name, requirement JSON, owner, created_at | Mode 1 profiles |
| `builds` | id PK, run_id, requirement JSON, result JSON (Build or Refusal), policy_id FK, catalogue_hash, created_at, owner | every engine run |
| `failure_reports` | id PK, component_id FK, count, source, note | ENG-091 |
| `workshop_items` | id PK, component-like record for tools, station, priority, rules JSON | 11_WORKSHOP |
| `users` | id PK, email, role | later; the engine is private use now |

Catalogue loading: `Catalogue.from_db(session)` builds the in-memory catalogue (components with status=sourced + listings latest) exactly as `Catalogue.load_dir` does from JSON; the engine never touches the DB directly.

## Checklist

- [x] DAT-001 Pydantic schema for provenance, components, listings, requirements, results — tests in test_schema_catalogue.py
- [x] DAT-002 `REQUIRED_FIELDS` per category and the sourced gate — test_unsourced_component_is_excluded
- [x] DAT-003 JSON catalogue directory format (`sources.json`, `components.json`/`components/*.json`, `listings.json`) with `Catalogue.load_dir/save_dir` — exercised by fixtures and migration
- [ ] DAT-010 `rotorforge_db` package: engine/session factory for SQLite and Postgres from `DATABASE_URL` — test: both dialects in CI
- [ ] DAT-011 SQLAlchemy models for all tables above + Alembic initial migration — test: migrate up/down on both dialects
- [ ] DAT-012 `Catalogue.from_db(session)` and `Catalogue.to_db(session)` round trip — test: load_dir → to_db → from_db equals
- [ ] DAT-013 `component_index` maintained on write (trigger-free, in the repository layer) — test: index matches spec
- [ ] DAT-014 Listings append-only with "latest per store" view and `listing_history` — test: two captures → history 2, latest 1
- [ ] DAT-015 Builds table: every API run stored with run_id, policy id, catalogue hash — test: build persisted
- [ ] DAT-016 Profiles table + 6 seeded profiles (the reference aircraft) — test: seeded on migrate
- [ ] DAT-017 Policies table with versioning (pairs with ENG-002) — test: history kept
- [ ] DAT-018 Candidates table replaces `catalog_data/candidates/*.json` as the ingestion queue (files remain an export) — test: promote from table
- [ ] DAT-019 `raw_captures` table + file store under `catalog_data/raw/` — test: sha recorded
- [ ] DAT-020 `listing_history` feeds price stability for reliability (ENG-092) — test: variance computed
- [ ] DAT-022 `margin_presets` table + API (user-saved profile/override sets) — test: save and reuse
- [ ] DAT-021 Catalogue hash (sha of sorted component ids + updated_at) exposed for reproducibility (ENG-121) — test: changes when a part changes
- [ ] DAT-023 Listing fields for acquisition (`variant`, `sku`, `barcode`, `fx_rate`, `fx_date`, `fx_source`, `match_method`, `match_score`, `stale`) and optional component `gtin` / `sku_aliases` — test: round trip through `Catalogue.save_dir/load_dir`; summaries ignore `stale`
- [ ] DAT-024 `crawl_frontier` table replacing the JSON-lines frontier (export kept) — test: due query matches the file version
- [ ] DAT-025 `Source` access fields (`access`, `cost`, `cost_note`, `terms`, `robots`, `robots_override`) in the schema and the `sources` table; licence audit (CAT-022) reads `cost` too — test: a `paid_api` source is listed by the audit
