# Data: schema, catalogue, ingestion, database

Two layers: one authoritative spec record per component with per-field provenance; any number of store
listings attached by component id. Pydantic models in `rotorforge_engine/schema/`; tables in `rotorforge_db/`.

## Provenance (`schema/provenance.py`)

| Model | Fields |
|---|---|
| `Source` | id `src-<hash10>`, url, publisher, publisher_class, licence, retrieved_at, title, note, access, cost, cost_note, terms, robots, robots_override; `is_paid` |
| `PublisherClass` | manufacturer, professional_database, firmware_project, measured_inhouse, unsourced |
| `Derivation` | stated, parsed_html, parsed_markdown, parsed_pdf, parsed_dat, extracted_image, read_calculator, computed, measured, migrated_unsourced |
| `Licence` | commercial_ok, private_use, unknown |
| `FieldProvenance` | source_id, derivation, retrieved_at, note, derived_from[] (a computed field's stated figures or fields; the note says how) |

`relative_uncertainty(publisher_class, derivation)`: measured 3 %, professional database 5 %, manufacturer 8 %;
+2 % image, +3 % calculator, +2 % computed; unsourced 1.0 (never used in a build).

## Components (`schema/components.py`)

`ComponentBase`: id `RF-<CAT>-<hash8>` (sha1 of brand|MPN as the identity reads them, `base.identity_text`: Unicode compatibility forms and letter case folded, white space one space; T-Motor's 'U8Ⅱ PRO KV100' and 'U8II Pro KV100' are one id), category, brand, mpn, name, mass_g, dims, provenance {field: FieldProvenance},
datasheet_url, warranty_months, independent_tests, source_conflict, notes, gtin (a spec field with provenance),
sku_aliases (store part numbers learned by the matcher). `REQUIRED_FIELDS[category]` and one field of each
`REQUIRED_ANY_FIELDS[category]` group must be present and sourced before a part may take part in a build: every part that
flies states its mass (an ESC its `mass_g`, a propeller its `mass_g_each` or `mass_g`, ENG-146); a record's `required_fields()` says which (a receiver or handset of a closed link names `closed_link` in place of protocol and band), and the promote gate reads it; `spec_fields`, `unsourced_fields`, `is_sourced`; `parse_component()`.

| Category | Key fields |
|---|---|
| motor | kv, rm_ohm, io_a, io_at_v, max_current_a, max_power_w, cells_min/max, stator_dia/len_mm, shaft_mm, mount_patterns[], mount_screw, prop_mount, prop_min/max_in, max_altitude_m, thrust_tables[] |
| propeller | diameter_in, pitch_in, blades, mass_g_each, mount, bore_mm, material, ct0, cp0, j/ct/cp curves, units_per_pack (None when the page states no pack size: the part is served, the parts list counts propellers and that line is unpriced) |
| powertrain | motor, esc, prop (optional), tube_diameter_mm, cells_min/max |
| esc | channels, cont_current_a, burst_current_a, resistance_ohm (one channel's series resistance), cells_min/max, input_v_min/max (the supply window its page states), protocols[], firmware, bec[], mount_mm, telemetry, input_connector |
| flight_controller | mount_mm, mcu, imus[], uarts, motor_outputs, motor_pins, firmware_support[], offboard_capable, cells_min/max, bec[], has_baro/osd/blackbox, can_ports, power_w |
| stack | fc, esc, receiver, vtx (the receiver or VTX the maker's page states on the board, each a record of its schema with its own field provenance, `receiver.protocol`) |
| frame | arms, wheelbase_mm, max_prop_in, material, arm_thickness_mm, arm_tube_diameter_mm, motor_mount_patterns[], stack_mounts[], camera_width_mm, battery_bay, payload_bay, landing_gear_height_mm, max_takeoff_mass_g, payload_rails, folding, folded_dims |
| battery | chemistry, cells, capacity_mah, c_rating_cont/burst, ir_mohm_per_cell, v_nom/max/min_per_cell, connector, cycle_life, hazmat_class, max_altitude_m |
| receiver | protocol, band_mhz, output_protocol, antenna, power_w, sensitivity_dbm, sensitivity_mode, antenna_gain_dbi, max_range_km; a receiver that names `closed_link` is that link's air unit (`AirUnit`): closed_link in place of protocol and band, video_in[] (the camera inputs it takes) |
| vtx | system, band_mhz, power_mw_max, antenna_connector, cells_max, input_v_min/max, power_w, camera_interface |
| camera | system, body_width_mm, shutter, resolution, power_w, interface |
| antenna | connector, band_mhz, polarisation |
| fibre_kit | length_m, spool_mass_g, airborne_unit_mass_g, fibre_g_per_m (the stated rate the fibre pays out at), fibre_diameter_mm (printed; a rate only through a sourced policy density), video_in[], control_out[], input_v_min/max, airborne_power_w, ground_video_out[], ground_control_in[], ground_unit_mass_g |
| compute | model, tops, ram_gb, power_w_typ/max, input_v_min/max, csi_ports, usb_ports, uarts |
| sensor | kind, interface, range_m, power_w |
| gps | constellations[], has_compass, interface, power_w |
| release | rated_load_kg, stall_current_a, voltage_v |
| pdb | cont_current_a, cells_max, bec[] |
| regulator | input_v_min/max, output_v, cont_current_a, adjustable_output |
| radio, goggles, ground_computer, charger, misc (`GroundItem`) | protocol, cells_max, power_w, channels, kind, bands_mhz[], video_systems[], connectors[], power_mw_max, sensitivity_dbm, sensitivity_mode, antenna_gain_dbi, max_range_km, closed_link (a handset of a closed link), screen_in (a handset's own screen, inches) |
| tool | subtype, per, priority, rules, unit and the specs the workshop rules read (docs/ENGINE.md) |

A part's `mass_g` is its weight as delivered (DECISIONS.md section 6). A burst current (`burst_current_a`) is a current
rated over 10 s or less; a motor's `max_current_a` is its rated maximum over the window the page states (KDE's and
T-Motor's 180 s), and an ESC's `cont_current_a` one channel's. A propeller's `mass_g_each` is one propeller as it
flies: a weight given for one blade is none (KDE's 'g/blade'), except on a T-Motor propeller its page calls one piece
('T-MOTOR Series: 2blades-integrated', 'Type: One-Piece Straight Propeller'), whose 'Weight(Single Blade)' weighs that
piece (`tmotor.propeller_figures`). A T-Motor propeller's size is its page's 'Model No.' line ('21*6.3(533.4*160mm)');
a size code the URL gave that prints another size takes the page's figures ('19X5.7', not the slug's 19.5); its pack
is the pair its page's heading sells ('P21*6.3 Prop-2PCS/PAIR': two one-piece propellers; `tmotor.propeller_counts`). A T-Motor
ESC's 'Support Voltage' line gives its supply window and its cells, and three motor cables ('…*3PCS') one channel,
computed (`tmotor.esc_figures`, DECISIONS.md section 6); a KDE ESC's one three-wire control lead gives one channel
(`kde._one_control_lead`).

Thrust tables: `ThrustTable(voltage_v, prop_diameter_in, prop_pitch_in, prop_blades, prop_name, points[ThrustPoint(throttle_pct,
thrust_g, current_a, power_w, rpm, voltage_v, efficiency_g_w)], provenance)`.

## Listings (`schema/listings.py`)

`Listing(component_id, store, url, price_usd, currency_original, price_original, stock, in_stock, ships_to_us, ships_from,
shipping_estimate_usd, lead_days_min/max, rating, review_count, units_per_listing, retrieved_at, variant, sku, barcode,
fx_rate, fx_date, fx_source, match_method, match_score, stale)`. `ListingSummary` is rebuilt at load: best US unit price
and store, seller counts, stock, weighted rating, review count, price stability, freshness; stale listings leave the best
price. `FailureReport(component_id, count, source)`.

## Requirements and results

`RequirementSet`: control_system, mission_class (derived), layout, payload_kg, equipment_kg, equipment_w, tether_m,
tether_g_per_m, tether_power_w, cargo_dims, range_km, endurance_min,
one_way (derived), cruise_speed_kmh, wind, thrust_to_weight (published static thrust over take-off weight, no upper limit), motor_out_tolerance, reserve_pct (any share under 100 %, the policy's reserve_pct_default when empty), fibre_length_km, sub_250g, video_system,
needs_gps, ip_rated, altitude_m, temperature_c, prop_size_in, cells, max_dimension_mm, design_life_flights,
pack_reused, hover_share, precision_landing, gust_ms, margin_profile, margin_overrides, return_empty, dev_video,
objective, budget_usd, budget_scope, quantity, sorties_per_day, technicians; `missing_fields()`, `schema_for_llm()`.

`Build`: parts in three buckets, mass table, `Performance` (hover, cruise, range, climb and ceiling with display
clamps, landing voltage, max payload, thrust-to-weight, cruise authority, mission minutes, tip Mach, footprint,
CG at take-off and end of mission, packs over the design life, cruise speed origin, motor max current), proofs,
costs, `ConfidenceBreakdown` (score, per-check pass fractions and sigma margins, dominant inputs, correlation),
alternatives (`BuildSummary` with score terms, why not chosen, selection), warnings, `MarginsUsed` (profile,
values, defaults, overrides, derived with origins), `RunMeta` (run_id, engine_version, policy_hash,
catalogue_hash, seed), `requirement`, `selection`, `score_terms`. `Part` carries the price date and `price_stale`; a
part whose every live US listing was out of stock when read has no unit price, `out_of_stock` and its `last_price_usd`
with that listing's store, URL and date. The cost fields sum each bucket's priced lines, in dollars and cents, and are null when the bucket's
parts have no price at all; `unpriced_parts` names every line without a price, and `BuildSummary.cost_aircraft_usd` is
null the same way (ENG-159).
`Refusal`: constraint, asked, possible, nearest build, what_to_relax, `passes_under_profile`, margins, run.
`Feasibility`: the envelope on partial input with margins and run.

`DesignRecord` (`schema/designs.py`, one file per design under `catalog_data/designs/`): id, name, origin (`reference`,
`type`, `generated`), purpose, description (a reference or type design: a person's account of what the drone is, what it
is for and how its build answers its request, in paragraphs separated by a blank line, quoting the record and no price;
DECISIONS.md section 5), lineage (a generated design: the model that proposed its request, the two parents, the
scale, the twist, the seed, the slot and the run), the request as asked with its hash and the confidence it asks, the
engine's figures (`aircraft`, `performance`, `geometry`, `parts`, `mass_table`, `checks`, `proofs`, `confidence`, `cost`,
`workshop`, `outputs`, `selection`), `computed` (engine version, policy version and hash, catalogue hash, seed, run id)
and `verifications`, a list of `Verification` (by, kind, on, confidence, method, measured, note) kept in order.
`ProfileVerification` (a row of `catalog_data/designs/profiles.json`): the profile's file and name, its request's hash,
the outcome, the confidence asked and reached, the design's id and the aircraft in one line for a build, the constraint,
what was asked, what is possible and the reason for a refusal, the catalogue and policy hashes, and who verified it when.
Nothing in a record is typed in by hand except a verification and a description (docs/ENGINE.md, Designs).

## Catalogue store and validation (`catalog/`)

- `store.py` `Catalogue`: `load_dir` / `save_dir` (directory format: `sources.json`, `components.json` or
  `components/*.json`, `listings.json`, `listing_history.json`, `failure_reports.json`), `rebuild_summaries`,
  `is_sourced`, `of(category)`, `get`, `unit_price`, `best_listing`, `listing_freshness`, `paid_sources`,
  `licence_audit`, `public_view` (drops private-use and paid sources), `remove_component`, `hash` (sha256 over
  components and listings, cached), `stats`, `kind` (`sourced` or `synthetic_fixture`).
- `validate.py`: an error holds a part only for a physics bound or a unit mix-up; a figure outside the usual range warns and never
  holds it (ENG-158). Motors (KV above 0, a usual KV under 20,000 and mass 1 to 5000 g as warnings, cells order, power against V·I,
  Rm units, monotonic tables, thrust per mass 3 to 80 as a warning, the momentum-theory ceiling that flags an electrical FM above 0.80 as an optimistic
  published figure, RPM ≤ KV·V, table prop against the stated range); propellers (pitch ratio 0.15 to 2.0, a misread unit rather than a real propeller: APC's 6x10E is 1.67,
  ct0 0.04 to 0.40, cp0 0.01 to 0.30, implied FM 0.25 to 0.85, one propeller's mass 0.03 to 1.5 g times its diameter in inches squared, no size bound); batteries (cells, energy density per
  chemistry, marketing C ratings, burst ≥ continuous; at least one cell, more than 30 a warning); frames (arms, overlap floor, mass
  band); fibre kits (a stated mass per metre whose fibre outweighs the spool is an error); two sources' figures set `source_conflict` when the spans they stand for at their printed precision share no point ('30'
  and '30.4' g agree, '30' and '31' g do not).
- `access.py`: `load_register`, `check_access`, `AccessDenied`, `rule_for_url` (the row of a URL's host, else of its nearest
  parent domain), `licence_from_register` and `with_register_licence` (a source's licence from its row when a catalogue registers
  it, docs/ACQUISITION.md): the access and cost register `catalog_data/access_register.json`, one row per publisher host.
- `listings_io.py`: `apply_listings` (newest per store and URL is current, older captures to history; `whole=True`, the CLI's
  `listings --whole`, takes the lines as every current listing and drops any other with its history: a withdrawn listing).
- `jobs.py`: `nightly_validation` (validator, conflicts, listing age, licence flags) to a dated JSON report.

## Ingestion (`catalog/ingest/`)

The scraper fetches (docs/ACQUISITION.md); the engine only parses captures. `ingest_capture` routes a capture by
format (PDF, Markdown, APC `.dat`, else HTML) to the parsers, `normalise_record` maps keys and units, and
`write_candidates` writes `{sources, components}` files to `catalog_data/candidates/`. A field worked out from
stated figures carries `computed` with `derived_from` and a note; merge ranks it below a stated figure.
`ingest_variants` gives one candidate per variant of a Markdown page that states fields per variant: its MPN and
name are followed by the variant in brackets ('PIXHAWK-6C (Aluminum Case)'), it carries `variant` and a note
starting 'variant: <label>' that names the statements read for it, and every other field is shared;
`variant_names` lists the variants and `for_variants` gives a document such a page links once per variant.

| Module | Parses |
|---|---|
| `html_tables.py` | spec pairs and thrust tables from product pages. Pairs: table rows laid out as a browser lays them out (a row under a row-spanned cell, a row holding a picker, a cell holding a table give none), `<dt>`/`<dd>` with a term and a description, and 'Key: value' lines in `<li>`, `<p>`, `<div>`, one per `<br>` (a `<br>` that only wraps a key is none), each element's own text; a `<div>` is read on its own only when two or more of its lines state pairs; a key whose value follows on the next line or in a one-line list is one statement; a heading over a nested list of parts gives each part its weight or size; a value of zero-width characters, or ending in a colon, is none. Never read: form controls and their captions, a line beside one, the page's navigation, banner and footer, a shopper's form. `typed_fields` sees every statement and keeps a pair raw, named, when its reading misses an alternative its value lists, names a field the part lacks, or two statements read one field differently. A mass is the weight as delivered (DECISIONS.md section 6), and a weight its listed parts add up to is the whole's; a propeller's weight is its `mass_g_each` unless the line names a blade, a pair or several pieces. On a page of titled blocks, a field is typed from the block of the part the record files, another part's statement stays raw beside the record, named, and a stack's or combo's own mass and size come from no part's block; a part made of parts runs on the cells all its parts take, filed as computed. KV variants (`page_variants`): a row naming one KV, or an item row whose bare figure a test label names, opens that KV's block; a test-table label or a `<details>` section whose `<summary>` names one KV ties tables to it; a name listing several KVs names none; `parse_variants` reads each variant and `parse_component_page` the one the record's name states, holding the record when the name and the page disagree; a page of one variant whose rows state no KV takes the KV the record's name states, with a note. Thrust tables: one per throttle sweep at its lowest stated voltage, the propeller from a prop column, a section row, or the caption or heading above; a cell count is no voltage |
| `pdf_tables.py`, `kde_pdf.py` | PDF text and tables (pdfplumber or pdftotext); KDE performance sheets to one table per propeller and voltage, the voltage from the table's watts over amps snapped to the sheet's labels. KDE prints its tables voltage by voltage: of two tables of one voltage, propeller and blade count, one printed outside that voltage's tables is left out with a note (KDE5215XF-220's 15.5x5.3 2-blade table among the 42.0 V tables gives 50.4 V from 866 W at 17.2 A); two the order does not tell apart are both left out, one printed twice is stored once |
| `apc_dat.py` | APC PER3 files to ct0 and cp0 |
| `uiuc_dat.py` | UIUC wind-tunnel files: static ct0 and cp0 (median of the published points) and sweep curves; size and pitch only from the volume page's size line above the file's link, never the file name (5 names print millimetres, 7 drop the decimal point); a record whose page states no D x P, a diameter without a pitch, a size that disagrees with the name, or no link is held with the reason; blade count only where a name, a page line or a volume introduction states it; no record states a propeller's mass, so none promotes alone (its figures wait to join the maker's propeller, CAT-043) |
| `firmware_targets.py` | Betaflight targets in both layouts, unified `.config` and betaflight/config `config.h` (outputs, pins, UARTs, gyro, MCU; a baro, OSD chip or blackbox only from a wired chip-select or card-detect pin or a named blackbox device, never from a driver declaration or a bus setting; `baro_hardware = NONE` and an absent baro both read as has_baro False (a board on an I2C baro states nothing in the target)); ArduPilot and PX4 board indexes and pages, each count with the phrase it was read from; a board page gives every IMU part number whole and once per sensor, letter suffix included, or reads the statement as `imus_unread` |
| `measured.py` | KRC thrust-stand CSV (throttle, thrust, current, voltage, rpm, temperature) as `measured_inhouse`, 3 % |
| `image_table.py` | a table or spec-block picture through Claude via the Anthropic API (`ROTORFORGE_IMAGE_TABLE_MODEL`, default `claude-sonnet-5-5`) to JSON: one table per propeller with the voltage per row, a spec block mapped through the normaliser; `ingest_capture(table_images=, transcriber=)` reads a page's pictures when its HTML holds no thrust table, derivation `extracted_image` on the tables and the fields read that way; without a transcriber the record is held (`is_held`); not yet validated: on T-Motor one picture of seven pairs with a parsed table and the validation needs three (CAT-012, docs/ACQUISITION.md "Gated sources") |
| `markdown_specs.py` | GitBook Markdown pages (preamble and agent section cut, code blocks skipped): statements on list items, paragraphs, quotes and hint blocks; Markdown and embedded HTML tables; thrust tables with the heading's voltage and propeller; count lines at any count, read as stated and never added to another. A field is read only from plain statements that agree. A key qualified in brackets speaks of a variant or a condition and is never read for the part; a qualifier names a variant only from a closed list of publisher words (v2, Rev 8, Mini, Pro, Aluminum Case, Standard Version), and a field stated per variant gives one record per variant (the Pixhawk 6C: 59.3 g aluminium case, 34.6 g plastic case); a unit, a rating time, a temperature or a size's axis order in brackets qualifies nothing. Unread statements stay in unmapped with a note; a motor's largest tabulated current standing in for a missing maximum is `computed`; no figure is capped and none is read from inside a longer one |
| `normalise.py` | category-aware key synonyms, numbers, cell ranges, stator codes, mount patterns, prop sizes, dimensions, milliohm conversion. IMU statements give every sensor named (a sensor named twice is two; a bracketed remark is no sensor, 'MPU6000 (SPI)' is the MPU6000); a statement that counts its sensors ('Twin (orthogonal) ICM-42688', 'ICM42688*2'), names two versions' sensors or an alternative, or holds a word that names no sensor stays unread in unmapped. The keys Barometer, Barometers and Baro give has_baro from a bare answer only: yes or part numbers alone are true, no or none false, anything else ('DPS310 (not fitted)', 'Optional BMP280') unread; a GPS module's or a stack's Barometer stays unmapped. 'FMU Processor' gives mcu and 'Accel/Gyro' imus. A statement a field holds only in part (a barometer's part name beside has_baro) stays in unmapped beside the field, and every parser and adapter that files the normaliser's fields keeps it. Figures: digits grouped by thousands read whole ('1,350' is 1350; a comma before exactly three digits); any other comma is a decimal comma ('0,386'), and a comma followed by a space separates list items. A motor's no-load current takes `io_at_v` only from the same page: the voltage its own key or value states ('Io (@10V)', 'Idle Current(24V)') or the page's no-load voltage key; two voltages, or none, give none and the strings stay unmapped. A flight controller's, ESC's or stack's one mounting pattern is its `mount_mm` ('Mount pattern: 30.5x30.5mm'); two patterns name no one mount and the line stays raw. An ESC's channel count as its current lines print it beside the per-channel figure ('Continuous Current: 60A * 4'), else as its name states it ('4-in-1' is 4, 'Single ESC' 1); a frame's arm count as its lines print it ('4x Arms'), else as its name states it (quad 4, hexa 6; an X8, octo or coaxial frame none); a printed count the name contradicts files none (DECISIONS.md section 6). An ESC's current keys as its maker prints them ('Con. Current', 'Max. Continuous Current', 'Maximum Peak Current'); a frame's wheelbase one figure in mm or cm, none for one per configuration ('236mm (DeadCat-default) / 239mm (True X-switchable)'). Every figure is read whole, never capped at a number of digits ('120x40', '100S', '120x120' read as printed), and a four-digit stator or propeller code ('2306', '5146') reads as a code. Battery keys 'Cell Count', 'Nominal Voltage', 'Discharge Rating', 'Output Connector' and 'Approx. Weight' map to their fields; iFlight's 'Interphase Resistance', 'Input Volts' and 'Max Watt' likewise, and a page listing several KVs gives one candidate per KV. A propeller size reads as printed from its 'DxP[xB]' form; a form without its decimal points beside a text that prints them reads nothing, and a field the texts dispute is left out with a note. |
| `merge.py` | `merge_candidates`: records grouped by `part_key` (brand and MPN as the identity reads them), per-field best provenance by publisher rank and derivation, thrust tables concatenated, conflicts flagged |
| `calc_match.py` | calculator records (eCalc) keyed by brand, size code and KV, matched to the manufacturer motors held and merged under the manufacturer id; `targets_for_calculator` gives the eCalc reader its targeted list |
| `migrate_contractor.py` | the contractor's JSON to unsourced candidates |

Promote is one plan (`promote.plan_promotion`) for `cli.py promote` and the database promote (`CandidateRepo.promote`):

1. A record without brand or MPN is set aside with the reason.
2. Each document's newest read stands. Reads share a document by capture URL, else datasheet URL; the newer capture wins,
   then the newer file (`written_at`, else the timestamp in a jobs file name; an undated file loses to a dated one).
   Superseded reads take no part in the merge, the conflict check or the gate; the report names each with the file
   that replaced it.
3. The other records merge per brand and MPN (`merge_candidates`). Only reliably sourced records join a part's merge and its
   conflict check: where a part has another record, one that cites only unreliable sources (a contractor's) is left out, so it
   changes no value and flags no conflict; a part with nothing else keeps it, and the gate holds it. A record whose sources the
   register does not know joins the merge, and the gate judges its fields. Each thrust table keeps its own
   document's provenance.
4. Calculator records (every field `read_calculator`) join the one manufacturer motor they match (`calc_match`) and
   are never promoted alone.
5. A record the schema refuses is held with the parse error. The rest become sourced when every required field is
   present, every present field has provenance from a reliable publisher class (a stack's controller and ESC, a powertrain's
   motor, ESC and propeller field by field on their own provenance, each thrust table on its own, never an entry on the parent), the validator reports no error and no field cites
   the synthetic test fixture's source (`synthetic_reason`: the fixture is test data and never reaches a page).
6. One record per part. A part whose reads file it under two categories is held naming both categories and ids
   (`category_reasons`); one whose reads are pages of one site (HTML captures of one host at different URLs) naming different
   products is held naming each page (`product_reasons`: one code on two products' pages; a page and its datasheet, two sites'
   pages, or one product at two URLs under one name merge). Two parts that would both be promoted and share a loose identity (`base.loose_identity`: brand
   and MPN with every character that is no letter or digit dropped, a dot kept between two digits, 'KV' dropped beside a
   figure) are one part spelled two ways ('KDE2306XF-2050' and 'KDE 2306XF 2050KV'): each is held naming the other
   (`twin_reasons`), so no part is served twice. Two windings ('KDE2306XF-2050', 'KDE2306XF-2550') stay two parts.

Every input record is accounted for once. A stale value is one a superseded read states (value, source, derivation,
derived_from; not the read date or note) that no standing read states, so a document read again with the same values
leaves nothing stale. A part whose every read now files another part is retired; a held part whose superseded read
left stale values is withdrawn; either leaves the output, and the live catalogue only where the served component
carries a stale value. The run report names each match with the fields it added, held back and found in conflict.
Promote gives every source of the output catalogue the licence of its register row (`--register`, default the repository's
register) and reports how many licences changed.
Promote holds a part whose brand is not its maker (`maker_reasons`): a brand that is a firmware project of the register
(ArduPilot, PX4) names the documentation, not the board's maker; a name that names another manufacturer of the register as a
whole word, not after 'for', 'fits' or 'compatible with', is that maker's part on another maker's page (CNHL's Hobbywing ESCs,
EMAX's and iFlight's Gemfan and HQProp propellers), which is no source for it.
An ESC or flight controller whose name names a combo or a stack (`bundle_reasons`: 'BLITZ H7 Pro Combo Set (E80 Pro 4-IN-1
ESC)') is held: its page prints several boards' weights and sizes, which the reader does not tell apart.
CLI commands: `file`, `validate`, `promote`, `audit` (licence), `nightly`, `listings`, `measured`; `url` checks the
register and points to the scrape CLI.

Calculator matching (`calc_match.py`): equal strings and equal numbers only, no similarity score.

| Step | Rule |
|---|---|
| Key | brand through `BRAND_ALIASES` (the listing matcher's table); size code: the stator digits of the first part code (2207, 6213, KDE's 500 class) with a generation mark (2216II), or a series code without a stator (U8II, AM40); stator marks: the letters glued before and after the digits (MN, X; XF), brand letters excluded; KVs: the KV field and the KV in the name ("-2750KV", "KV100", "-920" after the size code), both kept when they differ |
| Agree | same brand and size code, a KV within 1 RPM/V, no stator mark that differs in the same place (MN2212 against MT2212; a mark one side leaves out is no contradiction), no series word of one side missing from the other's words and marks (XING Camo against XING E Pro) |
| Pair | the one manufacturer motor whose key agrees; two motors on one key, or two calculator entries on one motor, leave the calculator record unmatched |
| Merge | the manufacturer record keeps its id; fields it lacks join with the calculator's provenance and a note naming the entry; shared fields keep the manufacturer value, a disagreement above 8 % sets `source_conflict`; Io and its voltage join only as the calculator's own pair and are held back when the manufacturer states either |
| Reasons | no candidate, KV differs, size differs, series differs (a stator mark or a series word), ambiguous, no size code, no KV, not a motor |

## Database (`rotorforge_db/`)

SQLAlchemy 2 async, Alembic, SQLite and Postgres (ORM features only, JSON columns, no dialect-specific types).
`engine.py` (`DATABASE_URL`), `models.py`, `convert.py`, `catalogue.py` (`to_db`, `from_db`: the same hash and
stats as the file loader), `repo/` (sources, components with the index and thrust tables, listings append-only
with latest and history and price stability, failure reports, unmatched listings, builds, profiles seeded from
`catalog_data/profiles/`, policies with every version kept, candidates with promote, raw captures, margin
presets, frontier, workshop items, users), `migrate.py`, `python -m rotorforge_db upgrade | downgrade | seed | current`.

| Table | Content |
|---|---|
| `sources`, `components`, `component_index`, `thrust_tables` | the spec layer; `components.spec` is the Pydantic dump; status candidate / sourced / held / retired; indexed numeric columns for candidate filtering |
| `listings`, `listing_history` | append-only observations; latest per component and store |
| `raw_captures`, `crawl_frontier`, `listings_unmatched`, `candidates` | the acquisition and ingestion queues |
| `policies`, `margin_presets`, `profiles`, `builds`, `failure_reports`, `workshop_items`, `users` | the service's state |
