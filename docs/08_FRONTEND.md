# 08 — Front end (`rotorforge_web/`) — built (05–08 round, 2026-10-10); design system applied 2026-10-10

Server-rendered pages (Jinja2 via FastAPI) with Vue 3 components mounted per page
("islands"), Tailwind CSS, Vite for bundling. **Not a SPA.** Navigation per the owner:
Home / Build Drone / Designs / Workshop / Catalogue / Admin (Designs is a placeholder until
the engine and catalogue are complete; the Contractors page was removed on 2026-10-10 at the
owner's instruction).

The pages were built in milestone 2, before the real catalogue. Since 2026-10-10 the service
serves `catalog_data/sourced` and nothing else, and **no page carries a catalogue status
line**: the catalogue state lives in `/health` and the documentation (the owner's instruction;
WEB-019 is struck). Every price shows its store and date (WEB-020). Every item below has one
Playwright test in `tests_web/test_web.py`. The Mode 3 conversation island and the Workshop
page were built in the 09–13 round with their features (LLM-010 in docs/09, WSH-013 in docs/11;
tests in `tests_web/test_chat.py` and `tests_web/test_workshop.py`); the standalone visual
page's callouts and the manufacturer-model loading have theirs in `tests_web/test_visual_round.py`.

Build and run: `cd rotorforge_web && npm ci && npm run build` (Vite writes `static/dist/`
with a manifest; `npm run typecheck` runs vue-tsc), then `uvicorn rotorforge_api.main:app`.
For development `npm run dev` and `VITE_DEV_URL=http://localhost:5173/static` make the
templates load from the dev server (the `/static` suffix is the project's Vite `base`; the
`vite()` template helper appends `/@vite/client` and the entry to the URL as given, docs/14).
Stack as built: Vue 3.5, Vite 6, Tailwind 4 (`@tailwindcss/vite`), three 0.176, TypeScript 5.8,
`lucide-vue-next` for the icons.

## 8.2 Design system (owner's review, 2026-10-10)

The owner's instructions after seeing the running app: a modern, responsive, professional
interface; two themes from his palettes; proper Google Fonts; sentence case, never a string
starting in lowercase; professional language; SVG icons instead of emojis or arrow glyphs; no
em dashes; no status text at the top of the pages. Everything below is in
`rotorforge_web/src/styles.css`, `templates/base.html`, `templates/_icons.html` and the islands.

| Element | Decision |
|---|---|
| Light theme | paper `#F2F2ED`, ink `#464B71` (headings, brand), action `#118AB2` (links, primary buttons, icons), accent `#7CD5C7` (soft highlights); neutral text shades for contrast |
| Dark theme | derived from the owner's palette after his review (the given `#35374B` / `#344955` / `#50727B` / `#78A083` read as a green wash): canvas `#1C1E2E`, surface `#262940`, raised surface `#31354F`, edge `#41466A`, near-white text, action cyan `#4FB8E0`, accent mint `#7CD5C7`, sage green kept for the ok status. `html[data-theme="dark"]` |
| Switching | `ThemeToggle` island in the header (sun / moon); stored as `rf-theme` in localStorage; `base.html` applies the stored choice, else the system preference, before the first paint |
| Tokens | CSS variables on `:root` and `:root[data-theme="dark"]`, exposed to Tailwind through `@theme inline` as `bg-paper`, `bg-surface`, `bg-surface-2`, `border-edge`, `text-ink`, `text-text`, `text-muted`, `text-faint`, `text-action`, `bg-action`, `text-on-action`, `bg-accent-soft`, status `ok` / `warn` / `danger` with soft variants. No island names a colour of its own |
| Components | `rf-card`, `rf-card-link`, `rf-input`, `rf-btn`, `rf-btn-primary`, `rf-btn-ghost`, `rf-table` in `rf-scroll`, `rf-badge-*`, `rf-tile`, `rf-tabs` / `rf-tab`, `rf-alert-*`, `rf-link`, `rf-kicker` |
| Fonts | Inter (400–700) for the interface, JetBrains Mono (400–500) for identifiers and numbers, from Google Fonts with `preconnect` |
| Icons | Lucide (ISC): an inline macro `icon(name)` in `templates/_icons.html` for the server-rendered shell, `lucide-vue-next` components in the islands; never emojis, arrows, bullets or dash glyphs |
| Copy | every user-visible string starts with a capital letter and reads as professional, complete wording; identifiers, field keys, part numbers and units keep their spelling; missing values read `n/a`; no em dashes |
| Shell | sticky header with the logo mark, the navigation with icons (`aria-current` on the active entry), the units and theme toggles; below `md` the navigation collapses into a menu button (`aria-expanded`) that opens a panel; footer with the API documentation and health links |
| Status | no catalogue status line on any page; `/health` and the home page's facts card ("This instance": catalogue kind, parts, prices, engine and policy versions) carry the state |

## Package layout

```
rotorforge_web/
  package.json, vite.config.ts (multi-entry src/entries/<page>.ts, base /static/, outDir static/dist, manifest), tsconfig.json
  templates/
    _icons.html          the Lucide SVG macro for the server-rendered shell
    base.html            the shell: theme applied before paint, Google Fonts, header with logo, navigation, units and theme toggles, mobile menu, footer
    home.html            hero, the three modes, CatalogueStats island ("This instance"), the catalogue / workshop / administration cards
    build/index.html     mode tabs: Mode 1 (ModeProfiles), Mode 2 (ModeLive), Mode 3 (ModeChat, LLM-010; a notice when no provider is configured)
    build/result.html    ResultHeader, PartsTable, Proofs, Performance, Visual3D, Confidence, Outputs
    catalogue/index.html, catalogue/component.html
    admin/policy.html    PolicyEditor (admin tabs: Policy, Ingestion)
    admin/ingest.html    IngestAdmin: held candidates with reasons, promote
    workshop.html        Workshop island (WSH-013): pick stored builds, set technicians/quantity/throughput, the lines by rule, totals, layout
    designs.html         placeholder (the workshop entry is shared); contractors.html removed 2026-10-10 at the owner's instruction
  src/
    styles.css           the design tokens for both themes and the rf-* component classes (8.2)
    entries/             home, build, result, catalogue, component, admin_policy, admin_ingest, workshop; each imports its own
                         <name>.css (`@import "../styles.css"`) so the manifest lists the stylesheet under every entry
    islands/
      ThemeToggle.vue    light / dark switch (WEB-021); UnitsToggle.vue metric / imperial (WEB-014); both mounted by the shell on every page
      ModeProfiles.vue   Mode 1: pick a profile, edit fields, Build
      ModeLive.vue       Mode 2: form bound to /ws/live; live feasibility panel; refusal notice with numbers; result preview
      ModeChat.vue       Mode 3: transcript and input on /api/chat; provider notice (the rule-based stand-in says it is not a language model);
                         fields panel and missing fields; feasibility tiles; the result card with "Open full result" or the RefusalBanner;
                         warnings (numbers removed, margin changes refused); usage line; "New conversation"
      Workshop.vue       the workshop list for selected builds (POST /api/workshop): lines grouped by rule with spec, priority, price or "Unpriced"; totals; layout;
                         `?run_id=<id>` (repeatable) preselects builds, which is how the result page's Outputs tab links to it
      RequirementForm.vue shared form generated from the RequirementSet JSON schema (labels from descriptions; enums; ranges; units)
      LifetimePanel.vue  design lifetime and mission profile; the derived floors (reserve, hover floor, thermal fraction, ESC headroom,
                         cruise-authority floor) with their origin, from the latest result (`margins.derived`): live in Mode 2, after Build in Mode 1
      MarginsPanel.vue   profile selector with a meaning per profile; "Advanced" reveals every user-adjustable value with default, range and meaning;
                         reset; badge when anything is non-default; "re-run under <profile>" on refusals in Modes 1 and 2
      ResultHeader.vue   layout/prop/cells/AUW/hover/range/TWR/cost/confidence tiles; flag line; margins used
      PartsTable.vue     three buckets; store link, price date and `stale` marker per price, "Unpriced" when none; alternatives with "Use this" (/api/reevaluate)
      Proofs.vue         interface table with OK/FAIL/WARN/UNVERIFIED (icon and word) and margins
      Performance.vue    mass table, performance numbers, landing voltage, climb, ceiling, max payload, cruise authority next to TWR
      Confidence.vue     score, per-check pass fractions, dominant inputs, explanation text
      Visual3D.vue       three.js scene from /visual.json (background follows the theme); labels are DOM callouts in two columns with leader lines; legend; orbit
      Outputs.vue        tabs: BOM (quantity + spares inputs), firmware, wiring, guide
      PolicyEditor.vue   every policy value with its meaning; save creates a version (409 on a stale version shown inline)
      CatalogueBrowser.vue, ComponentPage.vue (provenance; engine flags shown apart from spec fields; listings; findings), IngestAdmin.vue, CatalogueStats.vue
    components/          RefusalBanner, DerivedFloors, MarginsUsed, ResultTiles
    lib/                 api.ts (fetch + ApiError with FastAPI detail), ws.ts (LiveSocket: seq, stale drop, reconnect; debounce), units.ts
                         (metric/imperial, persisted toggle), labels.ts (catalogue kind labels, sentence case helper), schema.ts (RequirementSet from
                         /openapi.json), mount.ts, shell.ts, run.ts, build.ts, types.ts
  static/dist/           built assets + manifest (git-ignored; `npm run build` produces them)
```

## Behaviour

- **Mode 1**: load profile → `RequirementForm` prefilled → Build → result page.
- **Mode 2**: every field change (debounced 200 ms) sends the partial set on `/ws/live`;
  the feasibility panel shows max payload / range / cost for the current inputs; when
  all required fields are filled the result preview updates live; a refusal shows the
  constraint, what was asked, what is possible and what to relax; the user cannot submit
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
  the field; the user chooses, the engine never lowers margins on its own. On a stored
  refusal's own page the button links back to the Build page with the stored requirement
  (`GET /api/builds/{run_id}` returns it since 2026-10-10).
- **Lifetime**: `Feasibility` carries `margins` (profile and derived floors) since 2026-10-10,
  so the LifetimePanel can show the floors before the first build; the island reads them
  from the latest result today (Mode 2 live, Mode 1 after Build, every result page).
- **Units**: metric with imperial shown (g / oz-lb, km-h / mph, km / mi); props in inches.
- **Themes**: light and dark from the owner's palettes (8.2), switched in the header, stored
  per browser, applied before the first paint.
- **Admin**: policy editor (meaning next to each value; versioned), ingest queue with
  validation findings and the promote button, catalogue stats.

## Tests

The web UI is tested with Playwright through `pytest-playwright`, so one `pytest` run
covers engine, API and pages. `tests_web/conftest.py` starts `tests_web/fixture_app.py`
(`create_app()` with the synthetic fixture injected; the service itself never loads it) on a
free port, exposes `base_url`, runs headless Chromium, and saves a screenshot and the
console log under `tests_web/artifacts/` (git-ignored) on failure (TST-011). Tests use
role- and label-based locators (`get_by_role`, `get_by_label`), never CSS paths, and assert
the class-level numbers the engine returns for the fixture (13). `playwright install
chromium` once per machine; the harness runs `npm run build` when the manifest is older than
a source. WEB-020's `stale` marker is proved on a page the test serves itself (same origin,
real assets) with `price_stale` set, because no endpoint marks a listing stale yet. WEB-024 is
a static guard over the templates and islands (banned glyphs, lowercase-starting attributes).

## Checklist
All tests in `tests_web/test_web.py` (Playwright, headless Chromium, live server on the fixture).
- [x] WEB-001 Vite + Vue 3 + TS + Tailwind scaffold with multi-entry islands; Jinja2 base template served by FastAPI — test: test_page_renders_with_mounted_island
- [x] WEB-002 `RequirementForm` generated from the JSON schema with descriptions, enums, ranges, units — test: test_requirement_form_shows_every_field
- [x] WEB-003 Mode 1 profiles — test: test_mode1_profile_builds_and_lands_on_result
- [x] WEB-004 Mode 2 live form over WebSocket with the feasibility panel and live result — test: test_mode2_live_refusal_shows_the_possible_number (5 kg on a 3-inch shows the refusal with the possible number)
- [x] WEB-005 ~~Mode 3 chat island (after LLM-010) — test: conversation fills fields and builds~~ — moved 2026-10-10 into LLM-010 (docs/09) and built there the same day: `ModeChat.vue` on `/build?mode=chat` — test: tests_web/test_chat.py::test_mode3_conversation_fills_fields_and_builds
- [x] WEB-006 Result page islands: header, parts, proofs, performance, confidence — test: test_result_page_renders_all_sections
- [x] WEB-007 Alternatives "Use this" → reevaluate — test: test_use_this_alternative_changes_the_result
- [x] WEB-008 Visual3D island from `/visual.json` with labels, dimensions, orbit; legend; no overlapping labels (DOM callouts in two columns with leader lines) — test: test_visual3d_legend_matches_labelled_objects (legend count = labelled objects; label boxes do not intersect)
- [x] WEB-009 Outputs tabs: BOM with quantity/spares inputs, firmware, wiring, guide — test: test_bom_totals_change_with_quantity
- [x] WEB-010 Catalogue browser + component page (provenance, listings, findings; engine flags shown apart from the spec fields since 2026-10-10) — test: test_component_page_shows_source_urls
- [x] WEB-011 Policy editor with versioning — test: test_policy_editor_versioning_reaches_the_next_build
- [x] WEB-012 Ingest admin (held list, promote) — test: test_ingest_admin_promotes_from_the_page
- [x] WEB-013 ~~Workshop page (after WSH-010) — test~~ — the same box as WSH-013 (docs/11), built 2026-10-10 with the workshop layer: `Workshop.vue` on `/workshop` — test: tests_web/test_workshop.py::test_workshop_page_lists_tools_for_the_selected_builds
- [x] WEB-014 Units toggle metric/imperial (persisted per browser) — test: test_units_toggle_converts
- [x] WEB-015 Placeholder for the Designs nav item (the Contractors page and its nav item were removed on 2026-10-10 at the owner's instruction) — test: test_placeholder_pages_exist
- [x] WEB-018 `LifetimePanel` with the derived floors and origins; cruise authority on the result page next to thrust-to-weight — test: test_lifetime_panel_single_flight_shows_derived_floors (single flight shows the 3 % reserve and the higher thermal fraction, live in Mode 2)
- [x] WEB-017 `MarginsPanel` with profiles, advanced overrides, defaults and ranges from `/api/policy/margins`; margins shown on the result page; "re-run under <profile>" on refusals; saved presets — test: test_margins_panel_minimal_rebuilds_and_bad_override_shows_reason
- [x] WEB-016 Accessibility and phone-width layout for the result page — test: test_result_page_has_no_horizontal_scroll_at_390px
- [x] WEB-019 ~~Catalogue banner on every page naming the catalogue in use (API-017)~~ — struck 2026-10-10 at the owner's instruction: no page carries a catalogue status line; the state lives in `/health` and the documentation — test: test_pages_carry_no_catalogue_status_line (and tests_api::test_pages_render_without_a_catalogue_status_line)
- [x] WEB-020 Parts table shows each price's store, retrieval date and `stale` marker from the listing (SCR-029/030), and "Unpriced" when there is none — test: test_parts_table_shows_price_date_and_stale_marker (store link, date and the marker on a served page with `price_stale` set)
- [x] WEB-021 Light and dark themes from the owner's palettes (8.2), `ThemeToggle` in the header, stored per browser, applied before the first paint — test: test_theme_toggle_switches_and_persists (the page background is `#F2F2ED`, then `#35374B`; the choice survives a reload)
- [x] WEB-022 Responsive shell: sticky header, navigation with icons, a menu button below `md` that opens the navigation panel; no horizontal scroll at 390 px — test: test_header_collapses_to_a_menu_on_small_screens
- [x] WEB-023 Google Fonts (Inter, JetBrains Mono) and Lucide SVG icons; no emoji, arrow, bullet or dash glyph rendered on any page — test: test_fonts_icons_and_no_glyphs_on_every_page
- [x] WEB-024 Copy rules held by a static guard over the templates and islands: no banned glyphs in the sources; placeholders, titles, aria-labels and option labels start with a capital letter — test: test_ui_copy_rules_hold_in_the_sources
