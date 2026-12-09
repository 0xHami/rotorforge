# Service: API, pages, Mode 3, deployment, simulator

## API (`rotorforge_api/`)

FastAPI, async, the engine's Pydantic schemas. The service owns the catalogue in memory (`catalog_data/sourced`
merged with the components the database holds; an empty catalogue when there are none, so every build
refuses), the policy (the database's latest version wins when newer than the file) and the engine. Persistence
is `rotorforge_db` (SQLite by default, Postgres by URL; migrations on start when `MIGRATE_ON_START`); profiles
are seeded from `catalog_data/profiles/`: the six reference aircraft and the 21 foundational types of
`Rotorforge_Reference_Drone_Types.pdf` (`tNN-*.json`), each a whole request asking a confidence of 0.90. The design
library (`catalog_data/designs/`, docs/ENGINE.md) is read when first asked for and again when it changes on disk.

```
main.py        create_app(settings, catalogue, policy): startup loads Catalogue and Policy, migrates, seeds, mounts routers, CORS, static; API-key middleware
deps.py        get_engine, get_catalogue, get_policy, get_session
settings.py    Settings.from_env() (variables below)
routes/        health, build, catalogue, policy, profiles, designs, outputs, models, ingest, tools, chat, workshop, pages
ws/live.py     WebSocket /ws/live (Mode 2)
```

| Method | Path | Returns |
|---|---|---|
| POST | `/api/build` (`alternatives`, `max_candidates`) | `RunResult` (Build or Refusal with run metadata), persisted |
| POST | `/api/feasibility` | `Feasibility` on partial input |
| POST | `/api/reevaluate` `{run_id, swaps}` | `RunResult`; 404 unknown run, 409 on a refusal, 422 bad role |
| GET | `/api/builds`, `/api/builds/{run_id}` | stored runs with the requirement |
| GET | `/api/components` (`category, q, cells, prop_in, sourced_only, limit, offset`), `/api/components/{id}`, `/api/listings/{id}`, `/api/stats` | catalogue pages, detail with provenance, listings and findings, stats |
| GET, PUT | `/api/policy`; GET `/api/policy/history`, `/api/policy/margins` | the table with meanings; PUT creates a version (409 on a stale `expected_version`); the profiles' values and the user-adjustable keys with ranges |
| GET, POST, DELETE | `/api/margin-presets`, `/api/profiles` | saved margin choices (`X-User`); the 27 seeded profiles (delete needs ownership). A shared profile carries `verification`: what the engine answers to it on the sourced catalogue (the build's confidence and aircraft in one line, or the refusal's constraint, what was asked, what is possible and the reason), who verified it and when, its origin (`reference`, `type`), the `description` of its design record (null for a refusal and for a record without one) and `current` (false when the catalogue or the policy served is not the one it was computed on). It is null for a user's own profile, for a profile the library has no answer to, and for a shared profile whose request is no longer the one that was checked |
| GET | `/api/designs` (`origin`), `/api/designs/{id}`, `/api/designs/{id}/card.svg` (`theme` auto, light or dark) | the design library: each design with its aircraft in figures and in one line, its confidence, who verified it, its description (null when it has none), the model that proposed its request and its parents, and `current`; the whole record; its card. 404 unknown id, 422 unknown origin or theme |
| GET | `/api/builds/{run_id}/bom`, `/firmware`, `/wiring`, `/wiring.svg`, `/placement.svg?view=`, `/guide?format=md\|html\|pdf`, `/visual.json`, `/visual.html`, `/visual.glb`, `/cad`, `/cad/{part}.step\|.stl`, `/explain?llm=` | the outputs; 409 for a refusal; 501 without CadQuery |
| GET | `/api/models`, `/api/models/{file}` | the manufacturer model store |
| POST | `/api/workshop` `{run_ids, quantity, technicians, throughput_per_week, in_house_parts, charge_time_min}` | the workshop list |
| POST, GET | `/api/ingest/candidates`, `/api/ingest/held`, `/api/ingest/promote` | upload with a validation report (each record keeps its capture; a record the schema refuses is held when it names a part, one without brand or MPN is rejected, an upload citing the synthetic test fixture's source is rejected and the source refused (CAT-052); the upload is dated by its `written_at`, else by the jobs file name given as `?file=`), held candidates with reasons, promote on the file promote's plan (`?full=true` plans every live row): the live catalogue changes only on what the database's rows state, and a served component is replaced only when it carries a stale value or states nothing the part's rows do not |
| GET | `/api/tools` | the Mode 3 tool definitions from the requirement schema |
| POST, GET, DELETE | `/api/chat`, `/api/chat/{session_id}` | Mode 3 (503 with instructions when off) |
| GET | `/health` | version, catalogue kind and hash, listing freshness, policy version and hash |
| GET | `/`, `/build`, `/build/{run_id}`, `/catalogue`, `/catalogue/{id}`, `/admin/policy`, `/admin/ingest`, `/workshop`, `/designs` | the pages |
| GET | `/favicon.svg`, `/logo.svg` | the logo: the still mark in a square for the browser's tab, and the animated mark |

WebSocket `/ws/live`: the client sends `{"type": "fields", "fields": {...}, "seq": n}` on every change
(debounced about 200 ms); the server answers `feasibility` at once and `result` when no field is missing; a
refusal is a result with `ok=false`; the server echoes `seq`, cancels the running build when a newer message
arrives and drops stale responses. Conventions: Pydantic JSON, never `inf` or `nan`; 422 validation, 409 version
conflict, 404 unknown id; `X-API-Key` on `/api*` and `/ws*` when `API_KEY` is set, pages and `/health` open;
OpenAPI at `/docs`.

## Settings (`.env.example` lists every name; values never committed)

| Variable | Meaning | Default |
|---|---|---|
| `DATABASE_URL` | SQLAlchemy async URL | `sqlite+aiosqlite:///./rotorforge.db` |
| `CATALOG_DIR`, `POLICY_PATH`, `PROFILES_DIR`, `DESIGNS_DIR`, `MODELS_DIR` | the sourced catalogue, policy JSON, seeded profiles, design library, 3D models | `catalog_data/...` |
| `API_KEY` | required in `X-API-Key` when set | unset |
| `LLM_ENABLED`, `LLM_PROVIDER` (`anthropic`, `fake`, `off`), `ANTHROPIC_API_KEY`, `ROTORFORGE_LLM_MODEL`, `ROTORFORGE_LLM_TIMEOUT_S`, `ROTORFORGE_LLM_MAX_RETRIES`, `ROTORFORGE_LLM_PRICE_IN_PER_MTOK`, `ROTORFORGE_LLM_PRICE_OUT_PER_MTOK` | Mode 3 and explanations | off; `claude-sonnet-5-5`; 60 s; 2; unpriced |
| `ROTORFORGE_DESIGN_MODEL` | the model that proposes requests for `scripts/designs.py generate` (needs `ANTHROPIC_API_KEY`) | `claude-opus-5-5` |
| `WEB_DIR`, `VITE_DEV_URL` | templates and built assets; the Vite dev server (`http://localhost:5173/static`) | `rotorforge_web`, built assets |
| `MIGRATE_ON_START`, `SEED_ON_START`, `CORS_ORIGINS` | migrations and seeding in the lifespan; CORS | true, true, localhost:5173 |
| Compose only: `API_PORT`, `WEB_PORT`, `DB_PORT`, `POSTGRES_PASSWORD`, `APP_UID`, `APP_GID`, `SITL_URL` | | 8000, 5173, 55432, rotorforge, 1000 |
| Scrape host: `RAW_DIR`, `FRONTIER_DIR`, `LISTINGS_DIR`, `FX_DIR`, `CANDIDATES_DIR`, `STATUS_DIR`, `ACCESS_REGISTER`, `CHROME_BINARY`, `UC_PROFILE_DIR`, `UC_HEADLESS`, `SCRAPE_WINDOW`, `SCRAPE_CONTACT`, `SCRAPE_BUDGET_*`, `FX_SOURCE`; jobs `BACKUP_DIR` | docs/ACQUISITION.md | |
| Gated sources: `ECALC_USER`, `ECALC_PASSWORD`, `ANTHROPIC_API_KEY`, `ROTORFORGE_IMAGE_TABLE_MODEL`, `KEEPA_API_KEY`, `ALIEXPRESS_APP_KEY`, `ALIEXPRESS_APP_SECRET`, `ALIEXPRESS_TRACKING_ID` | docs/SOURCES.md | unset |

## Pages (`rotorforge_web/`)

Jinja2 pages served by the API with Vue 3 islands mounted per page; Tailwind 4, Vite 6, three.js, TypeScript,
`lucide-vue-next`. Not a SPA. Build: `cd rotorforge_web && npm ci && npm run build` (manifest under
`static/dist/`); develop with `npm run dev` and `VITE_DEV_URL=http://localhost:5173/static`.

| Page | Islands and behaviour |
|---|---|
| Home | hero with the logo, the three modes, `CatalogueStats` ("This instance": catalogue kind, parts, prices, versions) |
| Build | `ModeProfiles` (load a profile, edit, build; the list groups the profiles as reference aircraft, foundational types, other shared profiles and the user's own, a verified one followed by its confidence or "refused"; `VerifiedLine` under the list states what the engine answers to the loaded profile, the build's confidence and aircraft or the refusal's constraint with what was asked and what is possible, who verified it and when, and that the catalogue or the policy has changed since when it has; the line stands only while the fields are the profile's own; `?design=<id>` loads a design of the library the same way; under the line, while it stands, `DesignDescription` gives the design's description: its first paragraph, and the rest under "Read the whole description"), `ModeLive` (the form on `/ws/live`, live feasibility, refusal with numbers, result preview), `ModeChat` (Mode 3 transcript on `/api/chat`, provider notice, fields panel, feasibility tiles, result or refusal); `RequirementForm` generated from the schema (each group a card with its heading; a field's help is the schema's description, written in plain words with no field identifier or true/false); `MarginsPanel` (profile with meaning, advanced overrides with defaults and ranges (a one-sided limit reads "At least" or "At most"), "re-run under <profile>" on refusals, presets); `LifetimePanel` (the derived floors with origins) |
| Result (`/build/{run_id}`) | a sticky section bar (summary, parts, checks, performance, 3D, confidence, outputs, margins); `RefusalBanner` on a refusal (the constraint, asked, possible, reason and what to relax as sentences, a constraint or request field by its label, never its identifier; a catalogue refusal names the missing parts and the control systems whose every part the catalogue holds), `ResultHeader` (the build named in its title, tiles, status, the first warning and the engine's other notes behind a disclosure), `PartsTable` (three buckets, each part with its role label and why it was chosen, store, price date, `stale`, "Unpriced"; a bucket total, the cost tile and the BOM totals sum the priced lines and read "Unpriced" when no line under them has a price, never $0 (the API's cost fields and BOM totals are then null and the CSV writes `unpriced`); a bucket total over some of its parts says "for the priced parts" and how many are unpriced; a part listed only out of stock reads "Out of stock" with its last price, store and date; alternatives as cards with "Use this" through `/api/reevaluate`), `Proofs` (the interfaces needing attention first, the margin under the result), `Performance` (the figures, the mass breakdown down to the empty aircraft, the fibre on the spool and the cargo so it adds up to the all-up mass, the requirement checks, an unverified one, such as a budget over parts without a price, marked with a question mark), `Confidence` (the explanation with its source as a sentence: "Written from the engine's template." or the model that wrote it), `Visual3D` (scene from `/visual.json`, DOM callouts in two columns, one on the right below 640 px, the opening view framing the whole aircraft between them so no callout covers it, legend, manufacturer models; a refusal's 409 reads as a line that the run has no 3D visual, never as an error), `Outputs` (BOM with quantity and spares, firmware, wiring, guide), `MarginsSection` (the margins used against the policy defaults, by label, and the derived floors) |
| Catalogue | `CatalogueBrowser`, `ComponentPage` (provenance per field, each field by its label with its unit; engine flags shown apart from spec fields; listings; findings) |
| Admin | `PolicyEditor` (every value by its label with its meaning, the key in the label's title; save creates a version), `IngestAdmin` (held candidates, promote) |
| Workshop | `Workshop` (stored builds, technicians, quantity, throughput; lines by rule with price or "Unpriced"; totals; layout); `?run_id=` preselects |
| Designs | `Designs` (the design library from `/api/designs`: tabs by origin with counts, an order by the library's own, by take-off mass or by confidence, each design on its card in the page's theme with its parents when it was generated and its description under it (`DesignDescription`: the first paragraph, the rest under "Read the whole description"), "Open in the parts picker" (`/build?mode=profiles&design=<id>`) and its record; an origin with no design says so) |

Shell: sticky header with the logo beside the name, navigation with icons and `aria-current`, `UnitsToggle` (metric with
imperial), `ThemeToggle`; below `md` a menu button opens the navigation panel. The footer stays at the bottom of the window
on a page shorter than it (the body is a column the main area fills) and ends a longer page: under a thin line of the
action and accent colours, the still logo with what Rotorforge is, the pages, the API documentation and service health,
and the contact (Kohi Research Corporation at `https://kohirc.com`; Hamed Kohi, founder of KRC and builder of Rotorforge,
at `hkohi@kohirc.com`), then a closing line naming the company. Four columns from `md`; below it the two lists of links sit side by side between
the logo and the contact.
`lib/`: `api.ts`, `ws.ts` (seq, stale drop, reconnect, debounce), `units.ts`, `labels.ts`,
`schema.ts`, `mount.ts`.

Design system (`src/styles.css`, `templates/base.html`, `templates/_icons.html`):

| Element | Decision |
|---|---|
| Light theme | paper `#F2F2ED`, ink `#464B71`, action `#118AB2`, accent `#7CD5C7`, neutral text shades |
| Dark theme | neutral near-black: canvas `#0B0D12`, surface `#12151C`, raised `#1A1E27`, edge `#252A35`, text `#E2E5EA`, muted `#9AA1AD`, action sky `#38BDF8`, accent mint `#7CD5C7`; `html[data-theme="dark"]` |
| Switching | the stored choice (`rf-theme`), else the system preference, applied before the first paint |
| Tokens | CSS variables on `:root` and `:root[data-theme="dark"]`, exposed through `@theme inline` (`bg-paper`, `bg-surface`, `text-ink`, `text-action`, status `ok` / `warn` / `danger` with soft variants); no island names a colour |
| Components | `rf-card`, `rf-input`, `rf-btn`, `rf-btn-primary`, `rf-btn-ghost`, `rf-table` in `rf-scroll` (`rf-table-wrap` for prose cells), `rf-badge-*`, `rf-tile`, `rf-tabs`, `rf-alert-*` (info, ok, warn, danger), `rf-link`, `rf-kicker`, `rf-details` (a disclosure), `rf-section-nav`; no class forces capitals |
| Fonts, icons | Geist and Geist Mono from Google Fonts; Lucide SVGs (`icon(name)` macro in the shell, `lucide-vue-next` in islands); never emojis, arrows, bullets or dash glyphs |
| Logo | one mark everywhere, drawn by `rotorforge_engine/outputs/brand.py` from the paths traced from `rotorforge_logo.png` (`outputs/assets/logo.json`, written by `scripts/trace_logo.py`): a slate drone seen from the front over a broken blue ring. In the pages it is inline SVG (`logo(class)` in the templates) in the theme's tokens `--rf-logo-body` and `--rf-logo-ring`: the logo's own slate `#364761` and blue `#0871DA` on the light theme, text `#E2E5EA` and a lifted blue `#4AA8FF` on the dark one. It is animated: the drone hovers, each rotor's blades swing about their hub, a dimming runs round the ring's four arcs and the spike and brow pulse with it; `prefers-reduced-motion` stills it, and a still mark set into a page beside an animated one (the footer's) stands still under a class of its own. It stands in the header beside the name, in the footer, on the home page's hero, as the tab icon of every page, of the guide and of `/docs` (`/favicon.svg`, the still mark in a square, in the reader's scheme), at the head of the guide's HTML (still, the PDF carries text only) and on the README's banner; `/logo.svg` and `docs/assets/logo.svg` are the animated mark as a file |
| Copy | every user-visible string starts with a capital letter and reads as complete, professional wording, in sentence case (capitals only for names, acronyms and units); an engine identifier (a role, a check, a margin or policy key, a requirement or catalogue field, an enumerated value, a field named inside an engine phrase) is shown by its label (`lib/labels.ts`); units keep their spelling; missing values `n/a`; no em dashes; no catalogue status line on any page |

## Mode 3 (`rotorforge_llm/`)

```
client.py   LLMClient protocol; AnthropicClient (SDK); ScriptedClient (tests); RuleBasedClient (the `fake` stand-in reads
            `field: value` text and a few words and drives the same tools); LLMSettings.from_env; Usage
tools.py    the eight tool definitions from RequirementSet.model_json_schema(); ToolExecutor: validation, margin guardrail,
            feasibility after every set_fields, build, explain, profiles
intake.py   IntakeSession: messages, bounded tool loop (eight rounds), number validation on the way out, Turn
explain.py  explain_with_llm(result, client): structured input, 4 to 8 sentences, every number from the input, template fallback
propose.py  design proposals: draw (the seed's crossings), propose_tool, propose (one forced tool call per batch), screen;
            StandInProposer (the `fake` stand-in), ExchangeProposer (a model reached through files)
validate.py numbers_in, collect_numbers, is_allowed, strip_unknown_numbers
prompts/    intake.md, explain.md, propose.md, REVIEW.md
```

Workflow: the user describes the mission; the model reads the schema and the current fields, asks for what is
missing one or two questions at a time, may propose a profile, sets fields, gets the feasibility envelope after
every set and relays the engine's numbers, builds when nothing is missing, and the result is shown through the
same components as the other modes. Guardrails: only the eight tools, none writes the catalogue or the policy;
`set_fields` validates and returns errors; margin fields are refused unless the user's message in that turn
mentions margins; a refusal that passes under another profile is reported as a question; numbers not in a tool
result or the user's words are stripped and reported (integers 0 to 10 pass as ordinals; a known number
re-rounded or rescaled is not invention). The explanation endpoint reports `source` (`template`, the model id or
`rule-based-fake`), `provider` and warnings; it falls back to the template unless every number is in the input
and the sentence count is in bounds.

Design generation (`propose.py`, `python scripts/designs.py generate`, DECISIONS.md section 4): the model writes
requests for aircraft the library does not hold, and nothing else.

| Step | Behaviour |
|---|---|
| Draw | `draw(pool, count, seed, start)`: each draw takes two different parents from the library's verified profiles and generated designs, a scale from 0.25 to 6 and one of thirteen twists (a hot or cold day, a high site, strong or calm wind, six rotors, a motor failure survived, a single flight, weather resistance, a GPS, twice the time, twice the reach, none). A draw depends on the seed and its own number alone, so a run is the same draws at any batch size |
| Ask | the model reads the library (each request with the engine's answer: the build with its confidence, or the refusal with its numbers), the fields it may set with the schema's own meanings and ranges, the draws in words and the names taken, and hands in one design per draw through `propose_designs`, forced. A run asks a round at a time, and each round reads the answers of the rounds before it |
| Screen | a proposal is kept when it sets fields of `PROPOSABLE` only (what the aircraft is, what it must do, where it works, the pins that name a class of aircraft: no margin, budget, objective, quantity or derived field), the schema accepts it with nothing missing, every number in its name and purpose is a number of its own request, its name is free and its request is not one the library or the run already holds. It then asks the confidence the seeded profiles ask. A dropped proposal is recorded as `invalid`, `known` or `missing` with the reason |
| Build | the engine builds every kept proposal like any other request; a build that passes the library's checks becomes a record under `generated/` naming the model, the parents, the scale, the twist, the seed and the run; a refusal is recorded with its numbers |

Providers: `anthropic` (the Messages API with `ANTHROPIC_API_KEY`, the model `ROTORFORGE_DESIGN_MODEL`), `exchange` (the
tool writes `request-<first>-<last>.json`, named by the draws it holds, with the system prompt, the input and the tool's
definition into a directory and waits for `answer-<first>-<last>.json`; whoever answers is the proposer, a Claude Code
session for one, and a batch of the same draws is given the answer it was given before, so a resumed run asks nobody twice) and `fake` (`StandInProposer`: the first parent's request with its carried
masses, power, range, endurance and fibre length times the scale and the twist's fields; no language model, and every
name and purpose says so).

## Deployment

- Image: `python:3.12-slim`; a `node:22` stage builds the assets; `pip install -e ".[api,ingest,llm]"` at `/app`;
  non-root `app` (`APP_UID` / `APP_GID` set to the owner of `./catalog_data`); `HEALTHCHECK /health`;
  `catalog_data/` baked in and bind-mounted over by compose.
- Compose profiles: `sqlite` (api, `sqlite-data` volume, `./catalog_data` read-write); `postgres` (`api-postgres`
  with alias `api`, healthchecked `postgres:16` on `127.0.0.1:${DB_PORT}`); `web` (`node:22` Vite dev server with
  `deploy/web/vite.compose.config.ts`); `sitl` (the simulator image). `VITE_DEV_URL` carries `/static` because
  `vite.config.ts` sets `base: "/static/"`.
- Migrations: Alembic in `rotorforge_db/alembic/`; `upgrade head` in the lifespan when `MIGRATE_ON_START`, else
  `python -m rotorforge_db upgrade` (`current` shows the revision; `make db-upgrade`, `make db-current`).
- Server box: the api behind nginx with TLS (`deploy/nginx/rotorforge.conf`: HTTP to HTTPS, ACME webroot, `/ws/`
  upgrade, immutable `/static/`, 64 MB uploads; certbot steps in `deploy/nginx/README.md`), Postgres, timers
  `rotorforge-validation` 02:00 and `rotorforge-backup` 03:30 (`pg_dump` or the SQLite online backup plus rsync of
  `catalog_data/raw` into `BACKUP_DIR`, 30 dumps kept; `deploy/backup.sh` for cron). No public exposure without the
  licence audit.
- Scrape host (`deploy/scrape-host/README.md`): `make install`, `.env`, `setup.sh` (profile directory, Chrome check,
  the user timers `rotorforge-discover` Sunday 22:30, `rotorforge-listings` 23:00, `rotorforge-specs` 00:30,
  `rotorforge-fx` 18:00), one headed `cli browser` run for the logins. Each timer runs `scripts/jobs.py <job>
  --once`; a blocked source fails its unit so it is read.
- Makefile: `help install test demo api web ingest scrape db-upgrade db-current docker-build compose-up
  compose-down compose-logs jobs-* sitl sitl-test sitl-unit`; `PROFILE=postgres`, `PYTHON=`.

## Simulator and drone-side software (`rotorforge_sitl/`)

```
harness/Dockerfile   ubuntu:24.04 + the prebuilt ArduCopter SITL binary (Copter 4.7.1) + MAVProxy + pymavlink; ArduPilot's default parameter files
harness/runner.py    param files, frame_class_for, frame_json_from_build, sitl_overlay (recorded, reasoned), battery_scale_for, start_sitl,
                     run_mission -> SitlReport (arming, EKF readiness, learned hover throttle, cruise leg, failsafe mode)
harness/__main__.py  python -m rotorforge_sitl.harness --params FILE --frame quad|hexa [--frame-json] [--request] [--speedup] [--battery-minutes]
companion/           link.py (Limits.from_build, bounded setpoints, MavlinkLink: GUIDED, arm, take-off, velocity, lost link -> LAND; FakeLink),
                     mission.py (MissionController: IDLE, ASCEND, SEARCH, CANDIDATE, DESCEND_CONFIRM, OCR_MATCH, LAND_ON_TARGET, DONE; LAND_SAFE, ABORT),
                     perception.py (Detector and OCR protocols, mocks, numpy threshold detector, lazy YOLO), camera.py (pinhole model, stream stub, lazy OpenCV)
ground_ai/           station.py (detector -> sticks -> bridge; lost video -> neutral -> LAND), input_bridge.py (SBUS and CRSF framing, serial transport)
betaflight_check.py  validate a Betaflight CLI against a target's resources
```

`make sitl` builds the image (the only network step); `make sitl-test` runs the simulator-backed tests; plain
`pytest tests_sitl` runs the unit tests. Facts the harness relies on: SITL's `x` and `hexax` models are the X
layouts; the frame JSON path must be relative to SITL's working directory; a GPS-less aircraft arms in ALT_HOLD,
climbs through RC override from the GCS system id, then takes GUIDED; EKF3 caps flow-navigation height at
0.7 × `RNGFND1_MAX` − 1 m and ground speed at (`EK3_FLOW_MAX` − 1) × height; SITL's battery model trips the voltage
reserve first, so the harness scales the pack to trip within about three simulated minutes; `FS_GCS_TIMEOUT` is
scaled by the speed-up; the learned hover throttle against the engine's seed is a consistency check of the
generated set, not an independent thrust validation.
