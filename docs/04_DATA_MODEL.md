# 04 — Data model

Two layers (DECISIONS §5): one authoritative **spec record** per component with
per-field provenance; any number of **store listings** attached by component id. The
Pydantic models are built (`rotorforge_engine/schema/`); the database tables are built in
`rotorforge_db/` (pulled forward from M5 into the 03/04 development round, 2026-10-09; the
engine package still imports nothing from it).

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
source_conflict, notes, gtin (a published identifier; carries provenance like any spec
field), sku_aliases (store part numbers learned by the matcher; not a spec).
`REQUIRED_FIELDS[category]` must be present and sourced before a part may take part in a build.

| Category | Model | Key fields |
|---|---|---|
| motor | `Motor` | kv, rm_ohm, io_a, io_at_v, max_current_a, max_power_w, cells_min/max, stator_dia/len_mm, shaft_mm, mount_patterns[], mount_screw, prop_mount, prop_min/max_in, max_altitude_m, thrust_tables[] |
| propeller | `Propeller` | diameter_in, pitch_in, blades, mass_g_each, mount, bore_mm, material, ct0, cp0, j/ct/cp curves, units_per_pack |
| powertrain | `Powertrain` | motor, esc, prop (optional), tube_diameter_mm, cells_min/max |
| esc | `ESC` | channels, cont_current_a, burst_current_a, cells_min/max, protocols[], firmware, bec[], mount_mm, telemetry, input_connector |
| flight_controller | `FlightController` | mount_mm, mcu, imus[], uarts, motor_outputs, firmware_support[], offboard_capable, cells_min/max, bec[], has_baro/osd/blackbox, can_ports, power_w |
| stack | `Stack` | fc, esc |
| frame | `Frame` | arms, wheelbase_mm, max_prop_in, material, arm_thickness_mm, arm_tube_diameter_mm, motor_mount_patterns[], stack_mounts[] ("none"/"plate" = any), camera_width_mm, battery_bay, payload_bay, landing_gear_height_mm, max_takeoff_mass_g, payload_rails, folding, folded_dims |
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
| regulator | `Regulator` | input_v_min/max, output_v, cont_current_a, adjustable_output (added in the 03/04 round for ENG-054) |
| radio/goggles/ground_computer/charger/misc | `GroundItem` | protocol, cells_max, power_w, channels, kind (misc subtype, e.g. input_bridge), bands_mhz[] (handset), video_systems[] (goggles/monitor), connectors[] (charger) |

Thrust tables: `ThrustTable(voltage_v, prop_diameter_in, prop_pitch_in, prop_blades, prop_name, points[ThrustPoint(throttle_pct, thrust_g, current_a, power_w, rpm, voltage_v, efficiency_g_w)], provenance)`.

## 4.3 Listings (built)

`Listing(component_id, store, url, price_usd, currency_original, price_original, stock, in_stock, ships_to_us, ships_from, shipping_estimate_usd, lead_days_min/max, rating, review_count, units_per_listing, retrieved_at)`.
`ListingSummary` is rebuilt at load: best US unit price and store, seller counts, stock, weighted rating, review count.

Acquisition adds (DAT-023, design in `17_ACQUISITION.md` §17.8–17.9): `variant`, `sku`,
`barcode`, `fx_rate`, `fx_date`, `fx_source`, `match_method`, `match_score`, `stale`;
components gain optional `gtin` and `sku_aliases` for matching (SCR-025/026); `Source`
gains `access`, `cost`, `cost_note`, `terms`, `robots`, `robots_override` (DAT-025).

## 4.4 Requirements and results (built)

`RequirementSet`: control_system, mission_class (derived), layout, payload_kg, cargo_dims, range_km, endurance_min, one_way (derived), cruise_speed_kmh, wind, motor_out_tolerance, reserve_pct (10), fibre_length_km, sub_250g, video_system, needs_gps, ip_rated, altitude_m, temperature_c, prop_size_in, cells, max_dimension_mm, **design_life_flights** (None = reusable, 1 = single-flight), **pack_reused** (derived), **hover_share**, **precision_landing** (True), **gust_ms**, **margin_profile** (conservative | standard | minimal, default conservative), **margin_overrides** ({policy key: value}, validated against `Policy.user_adjustable` and `override_limits`), **return_empty** (round trip: cargo released at the far end, default off), **dev_video** (autonomy: development video kit), objective, budget_usd, budget_scope, quantity, sorties_per_day, technicians.
Results: `Build`, `Refusal`, `Feasibility` (fields in `schema/results.py`). `Build.margins` and `Refusal.margins` are `MarginsUsed(profile, values, defaults, overrides, derived)` where `derived` carries the lifetime/mission-derived floors with their origin (incl. `ambient_derate`); `Performance` carries `cruise_authority`, `mission_minutes`, `design_life_flights`, `cruise_speed_origin`, the display strings and clamp flags for climb and ceiling, `overall_diameter_mm`, `footprint_folded_mm`, `tip_mach`, `cg_offset_mm_full/empty`, `packs_over_life`, `pack_cycle_life`, `motor_max_current_a`; every result carries `run: RunMeta(run_id, engine_version, policy_hash, catalogue_hash, seed)`; a `Build` also carries `requirement`, `selection` (ids by role, for `Engine.reevaluate`) and `score_terms`; `BuildSummary` carries `score_terms`, `why_not_chosen` and `selection`; `Part` carries `price_retrieved_at` and `price_stale`; `ConfidenceBreakdown` carries `sigma_margin_by_check` and `thrust_power_correlation`; `Refusal.passes_under_profile` names a less conservative profile that would build, if any.

## 4.5 Database schema (built — `rotorforge_db/`, 2026-10-09)

SQLAlchemy 2 async, Alembic migrations, SQLite and Postgres (ORM features only; `JSON` type,
no ARRAY, no Postgres-only indexes). Spec payloads stay JSON so the Pydantic models remain
the schema of record; indexed columns are duplicated for queries.

Package layout:

```
rotorforge_db/
  engine.py        database_url(), make_engine(url) (env DATABASE_URL; SQLite enables foreign keys), session_factory()
  models.py        the 17 tables below as Mapped models; portable types; no relationship() (async-safe)
  convert.py       Pydantic <-> row converters; index_values() (DAT-013); thrust_table_values()
  catalogue.py     to_db(cat, session), from_db(session, allow_unsourced=False, kind=None) -> Catalogue, catalogue_kind()
  repo/            SourceRepo, ComponentRepo (index + thrust tables on every write), ListingRepo (append-only, latest, history,
                   price_variance, price_stability), FailureReportRepo, UnmatchedListingRepo, BuildRepo, ProfileRepo (seed_from_dir),
                   PolicyRepo (every version kept), CandidateRepo (promote mirrors the ingest CLI), RawCaptureRepo, MarginPresetRepo
                   (apply() -> RequirementSet fields), FrontierRepo (upsert, due, mark_fetched/blocked/gone/failed, promote_due, export_jsonl),
                   WorkshopItemRepo (upsert by name, list by station/priority, seed_from_file), UserRepo (unique email, role)
  migrate.py       upgrade(engine), downgrade(engine), current_revision(engine); upgrade_url/downgrade_url for the CLI
  alembic.ini, alembic/ (async env.py; versions/0001_initial.py creates every table; a test asserts migration == models)
  cli.py, __main__.py   python -m rotorforge_db upgrade | downgrade | seed | current [--url URL]; seed loads the six profiles and the default policy, idempotently
tests_db/          18 tests, each run on SQLite and on Postgres (Postgres when ROTORFORGE_TEST_PG_URL is set; otherwise skipped with a reason;
                   a fresh `alembic upgrade head` per test; Postgres isolated per test in a schema that is dropped afterwards; the CLI test
                   uses a throwaway Postgres database instead, because the CLI opens its own connections)
catalog_data/profiles/   the six reference aircraft as {"name", "requirement"} files (requirements, not parts)
```

Decisions inside the package: status is `sourced` iff the record's own gate passes (so a test catalogue
with the bypass set still stores the truth); `from_db` infers `Catalogue.kind` from the stored sources
(`synthetic_fixture` for the fixture source) unless told; listings keep insertion order so summaries
tie-break like the file loader; `due()` orders NULLS FIRST on both dialects and a never-fetched row is due;
a thrust table whose source is not stored keeps the id in the spec JSON and nulls the FK.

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

Catalogue loading: `rotorforge_db.catalogue.from_db(session)` builds the in-memory catalogue (components with status=sourced, latest listing per store and url, listing history, failure reports, sources) exactly as `Catalogue.load_dir` does from JSON — same `hash()`, same `stats()`; the engine never touches the DB directly (the function lives in the DB package, not on `Catalogue`, so the engine stays free of SQLAlchemy).

## Checklist

- [x] DAT-001 Pydantic schema for provenance, components, listings, requirements, results — tests in test_schema_catalogue.py
- [x] DAT-002 `REQUIRED_FIELDS` per category and the sourced gate — test_unsourced_component_is_excluded
- [x] DAT-003 JSON catalogue directory format (`sources.json`, `components.json`/`components/*.json`, `listings.json`) with `Catalogue.load_dir/save_dir` — exercised by fixtures and migration
- [x] DAT-010 `rotorforge_db` package: engine/session factory for SQLite and Postgres from `DATABASE_URL` — test: tests_db/test_db.py::test_engine_and_session_both_dialects (Postgres leg runs when `ROTORFORGE_TEST_PG_URL` is set; ran on 2026-10-09 against postgres:16 in Docker)
- [x] DAT-011 SQLAlchemy models for all tables above + Alembic initial migration — test: tests_db/test_db.py::test_migrate_up_and_down (also asserts the migration matches the models)
- [x] DAT-012 `rotorforge_db.catalogue.from_db(session)` and `to_db(cat, session)` round trip — test: tests_db/test_db.py::test_catalogue_round_trip_hash_and_stats_equal
- [x] DAT-013 `component_index` maintained on write (trigger-free, in the repository layer) — test: tests_db/test_db.py::test_component_index_matches_spec
- [x] DAT-014 Listings append-only with "latest per store" view and `listing_history` — test: tests_db/test_db.py::test_listings_append_only_latest_and_history
- [x] DAT-015 Builds table: every run stored with run_id, requirement, result, policy id, catalogue hash — test: tests_db/test_db.py::test_build_persisted_and_read_back
- [x] DAT-016 Profiles table + 6 seeded profiles (the reference aircraft, from `catalog_data/profiles/*.json`) — test: tests_db/test_db.py::test_six_profiles_seeded
- [x] DAT-017 Policies table with versioning (pairs with ENG-002) — test: tests_db/test_db.py::test_policy_versions_kept
- [x] DAT-018 Candidates table as the ingestion queue (files remain an export); `promote()` mirrors the ingest CLI's gate — test: tests_db/test_db.py::test_promote_from_candidates_table
- [x] DAT-019 `raw_captures` table (sha256 PK, path under `catalog_data/raw/`) — test: tests_db/test_db.py::test_raw_capture_sha_recorded
- [x] DAT-020 `listing_history` feeds price stability for reliability (ENG-092): `ListingRepo.price_variance/price_stability` — test: tests_db/test_db.py::test_listing_history_variance
- [x] DAT-022 `margin_presets` table + repository (`apply()` gives RequirementSet fields); the API route is API-016 — test: tests_db/test_db.py::test_margin_preset_save_and_reuse
- [x] DAT-021 Catalogue hash (`Catalogue.hash()`: sha256 over sorted components and listings, cached) exposed for reproducibility (ENG-121) — tests: tests/test_search_round.py::test_catalogue_hash_changes_when_a_part_changes, tests_db/test_db.py::test_catalogue_hash_changes_when_a_part_changes
- [x] DAT-023 Listing fields for acquisition (`variant`, `sku`, `barcode`, `fx_rate`, `fx_date`, `fx_source`, `match_method`, `match_score`, `stale`), `FailureReport`, optional component `gtin` / `sku_aliases`; `listing_history.json` and `failure_reports.json` in the directory format; summaries ignore `stale` — tests: tests/test_schema_round.py::test_listing_history_and_failure_reports_round_trip_through_the_directory_format, test_stale_listings_leave_the_best_price, test_regulator_parses_and_gtin_is_gated_like_any_spec_field
- [x] DAT-024 `crawl_frontier` table with `FrontierRepo` (upsert, due, mark_*, promote_due, export_jsonl keeps the JSON-lines export) — test: tests_db/test_db.py::test_frontier_due_query
- [x] DAT-025 `Source` access fields (`access`, `cost`, `cost_note`, `terms`, `robots`, `robots_override`) in the schema and the `sources` table; `Source.is_paid`, `Catalogue.paid_sources()` for the licence audit (CAT-022) — test: tests/test_schema_round.py::test_source_access_fields_default_safe_and_flag_cost
- [x] DAT-026 `python -m rotorforge_db upgrade | downgrade | seed | current` driven in-process on both dialects (Postgres on a throwaway database): current → not migrated, upgrade → 0001, seed → 6 profiles + 1 policy version then idempotent, downgrade → not migrated; the password never reaches the output — tests: tests_db/test_cli.py::test_cli_help_lists_the_four_commands, test_cli_upgrade_seed_current_downgrade
- [x] DAT-027 `WorkshopItemRepo` (upsert by name, list by station / priority, `seed_from_file` of the contractor's 72-item seed, idempotent) and `UserRepo` (unique email, role, `set_role`) — tests: tests_db/test_repos_extra.py::test_workshop_items_seed_filter_and_upsert, test_users_unique_email_and_roles
