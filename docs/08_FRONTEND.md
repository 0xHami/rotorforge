# 08 — Front end (`rotorforge_web/`) — built (05–08 round, 2026-10-10)

Server-rendered pages (Jinja2 via FastAPI) with Vue 3 components mounted per page
("islands"), Tailwind CSS, Vite for bundling. **Not a SPA.** Navigation per the owner:
Home / Build Drone / Designs / Contractors (Designs and Contractors are placeholders until
the engine and catalogue are complete).

The pages were built in milestone 2, before the real catalogue (the owner wants the web
tool early), so every page states which catalogue it is showing (WEB-019) and every price
shows its store and date (WEB-020). Every item below has one Playwright test in
`tests_web/test_web.py` (18 tests, 2026-10-10). The Mode 3 conversation island and the
Workshop page were built in the 09–13 round with their features (LLM-010 in docs/09, WSH-013
in docs/11; tests in `tests_web/test_chat.py` and `tests_web/test_workshop.py`); the standalone
visual page's callouts and the manufacturer-model loading have theirs in `tests_web/test_visual_round.py`.

Build and run: `cd rotorforge_web && npm ci && npm run build` (Vite writes `static/dist/`
with a manifest; `npm run typecheck` runs vue-tsc), then `uvicorn rotorforge_api.main:app`.
For development `npm run dev` and `VITE_DEV_URL=http://localhost:5173/static` make the
templates load from the dev server (the `/static` suffix is the project's Vite `base`; the
`vite()` template helper appends `/@vite/client` and the entry to the URL as given, docs/14). Stack as built: Vue 3.5, Vite 6, Tailwind 4
(`@tailwindcss/vite`), three 0.176, TypeScript 5.8.

## Package layout

```
rotorforge_web/
  package.json, vite.config.ts (multi-entry src/entries/<page>.ts, base /static/, outDir static/dist, manifest), tsconfig.json
  templates/
    base.html            layout, Tailwind, Vite asset tags (`vite(entry)` from the manifest or the dev server), nav with the UnitsToggle island, catalogue banner
    home.html            CatalogueStats island
    build/index.html     mode chooser: Mode 1 (ModeProfiles), Mode 2 (ModeLive), Mode 3 (ModeChat, LLM-010; a 503 notice when no provider is configured)
    build/result.html    ResultHeader, PartsTable, Proofs, Performance, Visual3D, Confidence, Outputs
    catalogue/index.html, catalogue/component.html
    admin/policy.html    PolicyEditor
    admin/ingest.html    IngestAdmin: held candidates with reasons, promote
    workshop.html        Workshop island (WSH-013): pick stored builds, set technicians/quantity/throughput, the lines by rule, totals, layout
    designs.html                     placeholder (the workshop entry is shared); contractors.html removed 2026-10-10 at the owner's instruction
  src/
    entries/             home, build, result, catalogue, component, admin_policy, admin_ingest, workshop; each imports its own
                         <name>.css (`@import "../styles.css"`) so the manifest lists the stylesheet under every entry
    islands/
      ModeProfiles.vue   Mode 1: pick a profile, edit fields, Build
      ModeLive.vue       Mode 2: form bound to /ws/live; live feasibility banner; refusal banner with numbers; result preview
      ModeChat.vue       Mode 3: transcript and input on /api/chat; provider banner (the rule-based stand-in says it is not a language model);
                         fields panel and missing fields; feasibility tiles; the result card with "Open full result" or the RefusalBanner;
                         warnings (numbers removed, margin changes refused); usage line; "New conversation"
      Workshop.vue       the workshop list for selected builds (POST /api/workshop): lines grouped by rule with spec, priority, price or "unpriced"; totals; layout;
                         `?run_id=<id>` (repeatable) preselects builds, which is how the result page's Outputs tab links to it
      RequirementForm.vue shared form generated from the RequirementSet JSON schema (labels from descriptions; enums; ranges; units)
      LifetimePanel.vue  design lifetime and mission profile; the derived floors (reserve, hover floor, thermal fraction, ESC headroom,
                         cruise-authority floor) with their origin, from the latest result (`margins.derived`): live in Mode 2, after Build in Mode 1
      MarginsPanel.vue   profile selector with a meaning per profile; "Advanced" reveals every user-adjustable value with default, range and meaning;
                         reset; badge when anything is non-default; "re-run under <profile>" on refusals in Modes 1 and 2
      ResultHeader.vue   layout/prop/cells/AUW/hover/range/TWR/cost/confidence tiles; flag line; margins used
      PartsTable.vue     three buckets; store link, price date and `stale` marker per price, "unpriced" when none; alternatives with "use this" (/api/reevaluate)
      Proofs.vue         interface table with OK/FAIL/WARN/UNVERIFIED and margins
      Performance.vue    mass table, performance numbers, landing voltage, climb, ceiling, max payload, cruise authority next to TWR
      Confidence.vue     score, per-check pass fractions, dominant inputs, explanation text
      Visual3D.vue       three.js scene from /visual.json; labels are DOM callouts in two columns with leader lines (no overlap); legend; orbit
      Outputs.vue        tabs: BOM (quantity + spares inputs), firmware, wiring, guide
      PolicyEditor.vue   every policy value with its meaning; save creates a version (409 on a stale version shown inline)
      CatalogueBrowser.vue, ComponentPage.vue (provenance, listings, findings), IngestAdmin.vue, CatalogueStats.vue, UnitsToggle.vue
    components/          RefusalBanner, DerivedFloors, MarginsUsed, ResultTiles
    lib/                 api.ts (fetch + ApiError with FastAPI detail), ws.ts (LiveSocket: seq, stale drop, reconnect; debounce), units.ts
                         (metric/imperial, persisted toggle), schema.ts (RequirementSet from /openapi.json), mount.ts, shell.ts, run.ts, build.ts, types.ts
  static/dist/           built assets + manifest (git-ignored; `npm run build` produces them)
```

## Behaviour

- **Mode 1**: load profile → `RequirementForm` prefilled → Build → result page.
- **Mode 2**: every field change (debounced 200 ms) sends the partial set on `/ws/live`;
  the feasibility banner shows max payload / range / cost for the current inputs; when
  all required fields are filled the result preview updates live; a refusal shows the
  constraint, what was asked, what is possible and what to relax — the user cannot submit
  past it. Fields the engine cannot satisfy are highlighted with the possible value.
- **Mode 3**: chat panel; the LLM's tool calls update the fields panel visibly; the engine's
  feasibility and refusals are relayed verbatim; Build runs the same `/api/build`. Built with
  LLM-010 (docs/09): the island talks to `/api/chat`, shows which provider answers (and says
  plainly when it is the rule-based stand-in), and shows the API's 503 notice when Mode 3 is off.
- **Result page**: everything in 01_PRODUCT "Outputs"; the user can swap any part from
  its alternatives and everything recomputes (ENG-123/API-005); confidence explanation
  shown with the breakdown; 3D visual with labelled components and dimensions.
- **Margins**: the Margins panel sits in all three modes. Defaults come from the policy; the
  user may pick a profile or override values; the result page shows the margins used next to
  the defaults (from `Build.margins`) and the first warning when they differ; a refusal that
  names `passes_under_profile` offers a one-click "re-run under <profile>" button that sets
  the field — the user chooses, the engine never lowers margins on its own. On a stored
  refusal's own page the button links back to the Build page with the stored requirement
  (`GET /api/builds/{run_id}` returns it since 2026-10-10).
- **Lifetime**: `Feasibility` carries `margins` (profile and derived floors) since 2026-10-10,
  so the LifetimePanel can show the floors before the first build; the island reads them
  from the latest result today (Mode 2 live, Mode 1 after Build, every result page).
- **Units**: metric with imperial shown (g / oz-lb, km-h / mph, km / mi); props in inches.
- **Admin**: policy editor (meaning next to each value; versioned), ingest queue with
  validation findings and the promote button, catalogue stats.

## Tests

The web UI is tested with Playwright through `pytest-playwright`, so one `pytest` run
covers engine, API and pages. `tests_web/conftest.py` starts the API with the synthetic
fixture on a free port, exposes `base_url`, runs headless Chromium, and saves a screenshot
and the console log under `tests_web/artifacts/` (git-ignored) on failure (TST-011). Tests
use role- and label-based locators (`get_by_role`, `get_by_label`), never CSS paths, and
assert the class-level numbers the engine returns for the fixture (13).
`playwright install chromium` once per machine; `npm run build` before the first run.
WEB-020's `stale` marker is proved on a page the test serves itself (same origin, real
assets) with `price_stale` set, because no endpoint marks a listing stale yet (SCR-029/030).

## Checklist
All tests in `tests_web/test_web.py` (Playwright, headless Chromium, live server on the fixture).
- [x] WEB-001 Vite + Vue 3 + TS + Tailwind scaffold with multi-entry islands; Jinja2 base template served by FastAPI — test: test_page_renders_with_mounted_island
- [x] WEB-002 `RequirementForm` generated from the JSON schema with descriptions, enums, ranges, units — test: test_requirement_form_shows_every_field
- [x] WEB-003 Mode 1 profiles — test: test_mode1_profile_builds_and_lands_on_result
- [x] WEB-004 Mode 2 live form over WebSocket with feasibility banner and live result — test: test_mode2_live_refusal_shows_the_possible_number (5 kg on a 3-inch shows the refusal with the possible number)
- [x] WEB-005 ~~Mode 3 chat island (after LLM-010) — test: conversation fills fields and builds~~ — moved 2026-10-10 into LLM-010 (docs/09) and built there the same day: `ModeChat.vue` on `/build?mode=chat` — test: tests_web/test_chat.py::test_mode3_conversation_fills_fields_and_builds
- [x] WEB-006 Result page islands: header, parts, proofs, performance, confidence — test: test_result_page_renders_all_sections
- [x] WEB-007 Alternatives "use this" → reevaluate — test: test_use_this_alternative_changes_the_result
- [x] WEB-008 Visual3D island from `/visual.json` with labels, dimensions, orbit; legend; no overlapping labels (DOM callouts in two columns with leader lines) — test: test_visual3d_legend_matches_labelled_objects (legend count = labelled objects; label boxes do not intersect)
- [x] WEB-009 Outputs tabs: BOM with quantity/spares inputs, firmware, wiring, guide — test: test_bom_totals_change_with_quantity
- [x] WEB-010 Catalogue browser + component page (provenance, listings, findings) — test: test_component_page_shows_source_urls
- [x] WEB-011 Policy editor with versioning — test: test_policy_editor_versioning_reaches_the_next_build
- [x] WEB-012 Ingest admin (held list, promote) — test: test_ingest_admin_promotes_from_the_page
- [x] WEB-013 ~~Workshop page (after WSH-010) — test~~ — the same box as WSH-013 (docs/11), built 2026-10-10 with the workshop layer: `Workshop.vue` on `/workshop` — test: tests_web/test_workshop.py::test_workshop_page_lists_tools_for_the_selected_builds
- [x] WEB-014 Units toggle metric/imperial (persisted per browser) — test: test_units_toggle_converts
- [x] WEB-015 Placeholder for the Designs nav item (the Contractors page and its nav item were removed on 2026-10-10 at the owner's instruction) — test: test_placeholder_pages_exist
- [x] WEB-018 `LifetimePanel` with the derived floors and origins; cruise authority on the result page next to thrust-to-weight — test: test_lifetime_panel_single_flight_shows_derived_floors (single flight shows the 3 % reserve and the higher thermal fraction, live in Mode 2)
- [x] WEB-017 `MarginsPanel` with profiles, advanced overrides, defaults and ranges from `/api/policy/margins`; margins shown on the result page; "re-run under <profile>" on refusals; saved presets — test: test_margins_panel_minimal_rebuilds_and_bad_override_shows_reason
- [x] WEB-016 Accessibility and phone-width layout for the result page — test: test_result_page_has_no_horizontal_scroll_at_390px
- [x] WEB-019 Catalogue banner on every page: "SYNTHETIC FIXTURE: not real parts" when a test injects the fixture (the service never serves it since 2026-10-10); otherwise the sourced catalogue hash, part count, listing freshness, and which categories are still missing for a build (API-017) — test: test_catalogue_banner_on_every_page
- [x] WEB-020 Parts table shows each price's store, retrieval date and `stale` marker from the listing (SCR-029/030), and "unpriced" when there is none — test: test_parts_table_shows_price_date_and_stale_marker (store link, date and "unpriced" on the fibre build; the marker on a served page with `price_stale` set)
