# 15 — Milestone 1 report (2026-10-08/09)

## What was built

The engine core, end to end, on a synthetic fixture: schema with provenance → policy
table → physics → geometry and electrical sizing → assembly → compatibility proofs →
control-system-first avionics → candidate search with reliable/cheap objectives and
budget → Monte Carlo confidence → structured refusals → feasibility envelope → outputs
(BOM, firmware, wiring, 3D visual, explanations) → ingestion framework with validator and
promote → contractor migration as unsourced candidates. 6,900 lines of Python, 61 tests.

| Area | State |
|---|---|
| Engine (03, 05) | built and tested; items ENG-001…028, 040, 050–053, 060–062, 070, 080, 090, 100–102, 110, 120 ticked |
| Data model (04) | Pydantic schema built; DB designed |
| Catalogue/ingestion (06) | pipeline built on samples; nothing fetched live yet; `catalog_data/sourced` empty |
| Outputs (10) | BOM, firmware, wiring, 3D visual, explanations built; guide, placement, CAD designed |
| API, web, Mode 3, workshop, SITL, deployment | designed in 07, 08, 09, 11, 12, 14 |

## What the acceptance run shows (synthetic fixture, `python demo.py`)

| Scenario | Result |
|---|---|
| 3-inch trainer | quad 3 in 4S, 0.41 kg, 8 min hover, $214, confidence 98 % |
| 5-inch trainer, cheapest | quad 5.1 in 6S 1300 mAh, 0.67 kg, 16 min, TWR 8.1, $256 |
| 7-inch long range, 10 km | quad 7 in 6S 10 Ah, 1.95 kg, 27 min, 14 km, $393 |
| Fibre, 3 kg, 10 km, moderate wind | hexa 23 in 12S 22 Ah integrated powertrain, 18.4 kg all-up, 26 min hover, 12.7 km one way at the 40 km/h class default (12.8 km at the range-optimal 35 km/h since the 03/04 round), TWR 2.20, $3,368, confidence 59 % (flagged: frame is a spec) |
| Fibre AI ground | same aircraft; ground kit +$1,125 (AI computer) and the input bridge |
| Model 3 autonomous, 15 min, 1 km | quad 7 in 6S 10 Ah with compute (own 12 V regulator since the 03/04 round), two global-shutter cameras, rangefinder, optical flow; 22 min; $812 |
| Autonomous 2 kg 12 km | at the 25 km/h class default: refused on range — 10.8 km is the most any lifter achieves. Since the 03/04 round the engine chooses the speed: builds at 45 km/h, 14 km (a 23 in hexa). Over 20 km: refused |
| Fibre 5 kg 15 km | refused: range — 5.5 km is the most any lifter achieves |
| 3-inch carrying 1 kg | refused: payload — 0.19 kg at the margin |
| Cargo in strong wind | refused: payload_and_range — lifters reach ≤ 3.6 km; a bigger pack breaks the thrust margin |
| Budget $800 | refused: budget — $3,368 is the cheapest build meeting everything else |

## Margin profiles (added at the owner's request, 2026-10-09)

Margins are defaults, not limits. `RequirementSet.margin_profile` (conservative | standard |
minimal) and `margin_overrides` let a user change any user-adjustable policy value for one
build, inside allowed ranges; every result records the margins used next to the defaults;
a refusal names the less conservative profile under which the request builds. On the
synthetic fixture: 3 kg over 10 km in strong wind is refused under `conservative`
(`passes_under_profile = standard`), and under `minimal` a 23-inch quad at 16.1 kg builds
with 35.8 min hover and 16 km — with the first warning listing the fifteen values that
differ from the defaults. The physics is identical in all three; only the reserve of
authority changes.

## Design lifetime and mission profile (2026-10-09)

`rotorforge_engine/margins.py` derives the floors from how the aircraft is used:
`design_life_flights`, `pack_reused`, `hover_share`, `precision_landing`, `gust_ms`. On the
fixture, 3 kg over 10 km as a quad is refused on range under the reusable defaults
(9.1 km possible); as a single-flight transit at 60 km/h with no precision landing it
builds — 23-inch quad, 14.9 kg, 31 min, 17.5 km, hover floor 1.3 instead of 2.1, cruise
authority 1.56 against 1.3, motor thermal limit 0.90 of rating for a 10-minute flight,
reserve 3 % — and under the `minimal` profile the same mission builds on a 24-inch quad at
12.5 kg for $2,528. The derived values and their origins are on every result.

## Findings worth keeping

1. **The 21-inch MN6007-class hexa (the contractor's design) sits at TWR 1.92 on derated thrust at nominal voltage with 3 kg + spool.** It passes the calm floor (1.9), not moderate (2.1). The contractor's 2.01 was at the full test voltage without the derate on the mass side. The policy decides this visibly (`twr_at_voltage`, `min_twr_moderate`).
2. **Published thrust figures are optimistic.** Synthetic motors tuned to published-class numbers imply rotor figures of merit above 0.85; the validator's momentum-theory ceiling flags such tables in real data.
3. **Long-range builds are mostly battery**: 7-inch Li-ion builds run 55–65 % pack mass fraction; the sanity limit is 70 %.
4. **Hover efficiency of small props is poor**: fallback figure of merit 0.42–0.48 at 3–5 inches and electrical efficiency 0.78 at hover reproduce real 5-inch hover currents; the first policy values (0.52–0.58, 0.85) were optimistic.
5. **Frame specs dominate uncertainty** when the catalogue lacks big frames: the fibre build's 59 % confidence comes from the ±20 % frame-mass estimate. Real heavy-lift frames in the catalogue will lift it.
6. **A 4-in-1 ESC can't fly a hexa; a 4S 850 pack can't feed a 5-inch; a 30.5 mm FC doesn't fit a 3-inch frame** — all found by the proofs/search during the build and now covered.

## Decisions made during the build (within DECISIONS.md)

- Pack-fraction sanity limit 0.70 (policy) and a frame takeoff rating estimate when the manufacturer states none.
- Pack discharge: continuous rating against hover with margin; burst against the thrust the mission demands; full-throttle above burst is a WARN, not a FAIL (Li-ion long-range builds are legitimate).
- Rail overload is a WARN with "add a dedicated regulator" (auto-adding the regulator is ENG-054).
- Refusal constraint priority: thrust → pack power → range → endurance → budget; joint `payload_and_range` when the cargo can be lifted but not the energy.
- `REQUIRED_FIELDS` per category for the sourced gate (a record with no spec fields is not sourced).
- Three-js vendored (MIT) so the visual works offline.

## Checklist state (`python scripts/checklist.py`)

Run the script for the live numbers. On 2026-10-09, after the 03/04 development round:
274 items, 127 ticked. By area (done/open): ENG 82/0, DAT 21/0, CAT 10/14, OUT 6/13,
PHY 3/5, TST 3/9, LLM 1/10, WSH 1/7, API 0/17, WEB 0/20, SCR 0/34, SIT 0/10, DEP 0/8.
On 2026-10-10, after the 05–08 round: 287 items, 194 ticked. By area (done/open): ENG 82/0,
DAT 21/0, CAT 24/0, PHY 8/0, API 17/0, WEB 20/0, OUT 7/12, TST 7/5, GAT 6/7 (the seven open
are the owner's actions, docs/18), LLM 1/10, WSH 1/7, SCR 0/34, SIT 0/10, DEP 0/8.
On 2026-10-10, after the 09–13 round: 288 items, 239 ticked. By area (done/open): ENG 83/0,
DAT 21/0, CAT 24/0, PHY 8/0, API 17/0, WEB 20/0, OUT 19/0, LLM 11/0, WSH 8/0, SIT 10/0,
TST 12/0, GAT 6/7 (the owner's actions), SCR 0/34 (milestone 3, docs/17), DEP 0/8 (docs/14).
Suite: 331 tests passed, 19 skipped (the Postgres legs without the environment variable and the
YOLO smoke test without weights) in 95 s with the ArduPilot simulator tests included.
On 2026-10-10, after the 14–18 + SOURCES round: 293 items, 285 ticked. By area (done/open): ENG 83/0,
DAT 21/0, CAT 24/0, PHY 8/0, API 17/0, WEB 20/0, OUT 19/0, LLM 11/0, WSH 8/0, SIT 10/0, TST 12/0,
SCR 37/0 (docs/17), DEP 9/0 (docs/14), GAT 6/8 (the owner's actions: seven gates and the publisher
permissions, docs/18). Suite: 484 tests passed, 22 skipped (the Postgres legs without the environment
variable, the three live acquisition tests without `--live`, the YOLO smoke test without weights) in 159 s
with the ArduPilot simulator and the four Docker-backed deployment tests included.

## 03/04 development round (2026-10-09)

All 37 open engine items (03) were built with named tests, plus the database package (04, by a
delegated build in the same round) and four engine additions found along the way (ENG-134…137).
What changed in the numbers on the fixture: cruise speed is now range-optimal when blank, so the
fibre reference flies 35 km/h for 12.8 km (was 40 km/h, 12.7 km; same aircraft, same price) and
the contractor's "autonomous 2 kg over 12 km" request builds at 45 km/h with 14 km of range
instead of being refused at 25 km/h (it is still refused over 20 km). A 2,000-part synthetic
catalogue builds in 0.17–0.34 s pinned and 0.8–0.9 s unpinned. The engine suite is 110 tests; the
database package adds 18 tests run on SQLite and again on Postgres (postgres:16 in Docker on
2026-10-09, 35 passed), including the CLI and the workshop-item and user repositories. The database build also found and fixed a reproducibility bug: the policy
hash differed between the code defaults and a reloaded copy because integer defaults serialised
differently; the policy now validates its defaults.

## 05–08 development round (2026-10-10)

Every open box in docs 05, 06, 07 and 08 was closed with a named test, struck with its reason,
or moved to the new docs/18 as an owner action; docs 00, 02, 09, 10, 13, 16, SOURCES and
DECISIONS were synced. What the round produced:

- **Physics validated on real data (PHY-002).** The fallback model against 102 published points
  from two manufacturers' tables (19 tables, 24.5–30.5 inch, 6S–12S): median residual +6.3 %
  (pessimistic), median absolute 6.4 %, p10 −0.3 %, p90 +13.2 %, nothing tuned (05 §5.11).
  Cold-pack internal resistance (PHY-005) and the hexa motor-out check (PHY-006) added; the
  policy is at version 3 with 94 values. The cold-pack test taught something: denser cold air
  lowers hover power more than the extra sag shortens the flight, so the test pins the landing
  voltage, not the endurance.
- **First real sourced parts (CAT-011).** The ingest CLI fetched the KDE Direct KDE6213XF-108
  product page and performance data sheet and the T-Motor U8II Pro KV100 store page through the
  access register; the KDE page and sheet merged into one record (CAT-018) with 14 fields and 16
  thrust tables; both motors promoted with the validator clean (06 §6.6). The live run found two
  defects the samples had hidden: the candidate writer never stored the `Source` (every field was
  held as unsourced, which proved the gate), and the normaliser mis-read several KDE labels.
- **Catalogue tooling.** Access gate with a register of thirteen hosts (CAT-024), listing loader
  (CAT-019), nightly validation report (CAT-021), licence audit and public view (CAT-022),
  thrust-stand CSV import (CAT-023), real-document parsers for KDE sheets, Betaflight unified
  targets and the ArduPilot / PX4 board lists (CAT-016, CAT-017).
- **API (07) built and tested:** 17 items, 16 tests on SQLite and again on Postgres 16 in Docker
  (51 passed with the database suite on 2026-10-10). Persistence goes through `rotorforge_db` from
  the start since the database package already existed. Two defects found by the tests: admin
  policy edits were undone on the next build because the conservative profile re-applied its
  stored defaults (fixed: the live table is the conservative profile), and any user could delete a
  shared profile (fixed: owner only).
- **Front end (08) built** by a delegated build in the same round: Vue 3 islands on Jinja2 pages,
  18 Playwright tests, one per WEB item; Mode 3 and the Workshop page are placeholders that live
  with their features. Finding worth keeping: Rollup moves a stylesheet shared by every entry into
  the shared chunk, so no entry listed any CSS in the manifest; each entry now imports its own
  one-line stylesheet. Two API changes the front end asked for were made: `GET /api/builds/{id}`
  returns the stored requirement, and `Feasibility` carries `margins`.
- **Gated sources (docs/18)** at the owner's request: a register in code of the seven sources
  Rotorforge cannot reach without the owner (eCalc membership, Anthropic key, Amazon PA-API or
  Keepa, AliExpress affiliate app, Tyto account, miniquadtestbench permission, plus the KDE terms
  confirmation), with the exact plan, variables, steps and blocked items; placeholders that refuse
  with the owner's to-do list; the pure CAT-012 and PHY-004 helpers built now; `.env.example`.
  Reading the publishers' pages changed two plans: eCalc's sign-up conditions forbid "extensive
  use", so the reader works from targeted lists; Tyto's terms are silent, so the register row
  moved from `unknown` to `silent` and the remaining step is a permission email.
- Suite: 188 tests (engine 128 incl. real-document and catalogue-round tests, database 18 × 2
  dialects, API 16, scrape 12, web 18) plus the Postgres legs; `python demo.py` unchanged.

## 09–13 development round (2026-10-10)

Every open box in docs 09, 10, 11, 12 and 13 was closed with a named test or struck with its reason; docs 00, 02, 03,
08, 16, CLAUDE.md and DECISIONS §8 were synced. What the round produced:

- **Mode 3 (09) built without a key.** `rotorforge_llm/` holds the tool loop, the guardrails and the explanation layer;
  the model is behind a provider switch (`anthropic` / `fake` / `off`). The `fake` provider is a rule-based stand-in
  that drives the same eight tools from `field: value` text and says in every reply that it is not a language model;
  it is what the tests and the Build page's Mode 3 tab run on here. Twelve unit tests on scripted replies prove the
  loop fills the fibre platform in two turns, relays a refusal's `asked` and `possible` verbatim, strips numbers the
  model did not get from a tool, refuses margin changes the user did not ask for, falls back to the template when an
  explanation invents a number, and accounts tokens (cost only with configured prices). `/api/chat` persists every
  build the conversation makes as an ordinary run. The Anthropic path is constructed, never called: the first real
  conversation is the owner's step (docs/18 GAT-008).
- **Outputs (10) complete.** Placement is now the single source of truth for the 3D scene, the top and side SVG
  drawings (dimensions and the engine's own CG inside its envelope), the printed parts and the wire lengths. The
  build guide gained per-part steps from the parts' dimensions (screw length from the arm thickness and the policy
  thread engagement; camera body against the cage; standoffs from the mount pattern), a printed-parts table and a
  ninth section on software and simulation; it renders to PDF. The scene exports to GLB, callout labels on the
  standalone page never overlap and highlight from the legend, and a manufacturer model store (licence per file)
  replaces primitives in the web viewer. CadQuery builds the spool mount, release bracket, camera mount, computer
  tray, landing-gear extension and the frame-specification plates with their bounding boxes checked; a materials
  table gives print settings. PX4 parameters appear when the flight controller runs PX4; the Betaflight CLI maps
  motor resources from the target's pins (now parsed by CAT-016). One real finding: the fixture's 20 mm digital
  camera does not fit the fixture frames' 19 mm cage. The guide said so first; the round then added proof 25
  (ENG-138, camera to frame cage) so the engine says so too, and approved the golden-file change it caused.
- **Workshop (11) built on synthetic tools.** `Category.TOOL` with subtypes and required specs by subtype; eight
  rules, one function and one test each (soldering station power from the pack-lead gauge, bench supply from the pack
  voltage, thrust stand and scale from the largest motor and the heaviest aircraft, charger class and channels from
  the sortie schedule, crimping, consumables from the wiring rows and the geometry, storage, printer or service);
  every line names its rule and the spec a real tool must meet, priced from the catalogue or "unpriced". With
  `budget_scope.workshop` the search prices the shop per candidate and the refusal names its share. The thresholds
  are policy values (v5, 105 values). The real tool catalogue (the former WSH-003) is milestone 5's acceptance.
  The delegated page build caught a defect in the charging rule: with two builds it priced the last build's charger
  (a 6S unit for a 12S shop); the rule now takes the carried charger that covers the highest cell count, cheapest first.
- **Drone-side software and simulation (12)** by a delegated build in the same round. A Docker image with the
  prebuilt ArduCopter 4.7.1 SITL and MAVProxy; a runner that writes the frame model and the generated parameters,
  arms, hovers, flies a cruise leg and watches the battery failsafe; a companion scaffold (bounded velocity
  setpoints, lost link → LAND, the Model 3 state machine, detector and OCR behind interfaces); the fibre AI
  ground-station scaffold with SBUS/CRSF framing; a Betaflight CLI check against the target's resources. 77 tests,
  8 of them against the simulator: heartbeat under 0.1 s, learned hover throttle +8.7 % (quad) and +8.9 % (hexa)
  against the engine's seed, the battery failsafe landing in place both times, the companion's lost-link LAND after
  2.0 s on a paused container. The simulator taught the engine four things, now in the generated parameters and the
  guide: a GPS-less aircraft arms in ALT_HOLD and climbs before GUIDED; optical-flow navigation caps height at
  0.7 × rangefinder range − 1 m and speed at (EK3_FLOW_MAX − 1) × height, so **the autonomous reference build's
  60 km/h cruise is unreachable on flow alone with a 12 m lidar** (the guide now says so and what would fix it);
  the autopilot needs its own link-loss failsafe when the companion is the GCS (`FS_GCS_ENABLE 5`); and the lean
  limit, the cruise speed and the rangefinder range belong in the generated set (`ANGLE_MAX`, `WPNAV_SPEED`,
  `RNGFND1_MAX/MIN`). The hover-throttle agreement is a consistency check of the generated set against the build's
  own thrust model, not an independent validation, and the doc says so.
- **Testing (13).** Hypothesis property tests on the direction of effects; golden-file regression with
  `--update-golden` as the approval step (it caught, by design, the proof the round added); the CI workflow
  (ruff over everything, a mypy ratchet on the engine against `.mypy-budget` instead of a faked-green type check,
  pytest on Python 3.12 and 3.14 with Postgres, node and Chromium, the engine coverage gate at 85 %; measured 89 %
  over every Python suite on 2026-10-10). Ruff now has a pinned configuration and runs clean; its first pass found
  two real defects (an undefined name in the validation module's missing-pitch branch and a loop-variable capture in
  the measured-data import).
- Struck with reasons: WSH-003 and TST-005 (catalogue population, the milestone acceptance). Moved: WEB-005 into
  LLM-010 (done), API-010 and WEB-013 into WSH-013 (done).

## 14–18 + SOURCES development round (2026-10-10)

Every open box in docs 14 and 17 was closed with a named test; docs 18 gained the owner's store and
publisher permissions (GAT-014) and the built eCalc reader; SOURCES, 00, 02, 06, 07, 08, 13, 16, CLAUDE.md
and DECISIONS §8 were synced. What the round produced:

- **The acquisition layer (17) built and run live, politely, on the permitted hosts.** Settings, the
  register as the fetch run sees it, an RFC 9309 robots matcher, pacing on an injectable clock, a
  `requests` fetcher with conditional GET, undetected-chromedriver behind an interface with two-tier
  block detection, the verbatim capture store, the frontier with the cadence table, discovery
  (sitemaps incl. index and gzip, Shopify and WooCommerce JSON, index pages, browser pagination),
  the adapter registry, the listings pipeline (JSON-LD → platform JSON → selectors → Open Graph;
  units from text only; the four matching rules with their thresholds; ECB rates; shipping rules;
  history / latest / stale / gone), the jobs, the status report and a ten-command CLI. The engine
  lost its network code (SCR-006): `ingest/fetch.py` only parses now. Live on 2026-10-10: KDE's
  sitemap, `products.json` and a product page over HTTP and the same page through UC on the snap
  Chromium 154 (twelve identical fields, 6 s); APC's index (381 PER3 files); a T-Motor category
  page; ReadyMadeRC's gzip sitemap (4,440 URLs); the ECB file (29 currencies + EUR); robots of
  every host read.
- **What the live runs taught (17 §17.13).** Python's `urllib.robotparser` reads Shopify's 2026
  `Allow: /`-first robots as allow-all (`/checkout` included): the matcher is now RFC 9309. A
  reCAPTCHA script tag on a normal shop page tripped the first block detector: word markers now
  count only in the title or on near-empty pages. UC needs `setuptools` on Python 3.12+ and a
  profile outside hidden directories for the snap. Most US FPV stores prohibit crawling in their
  Shopify-template terms; two hosts answered the first request with a CAPTCHA; one serves
  JavaScript shells (now the browser route in `refresh_specs`). Terms, not code, bound the
  catalogue's reach: of twenty-one publishers read, nine prohibit, three could not be read.
- **Adapters.** Built: KDE Direct (reference: products.json, pages, datasheets, UC), T-Motor (store
  HTML tables, 20 category seeds), APC (PER3 index), HQProp, CNHL, SpeedyBee (batch B), the firmware
  databases (ArduPilot 171 boards, PX4 62, Betaflight unified targets 433 files; `index_entries` and
  `parse_many` hooks), KDE's own store as the live Shopify listing source, the eCalc reader (SCR-017)
  on a fake calculator page. Placeholders or gated, each with the terms verdict on its register row
  and the owner's action in docs/18 GAT-014: RaceDayQuads, NewBeeDrone, Rotor Riot, Pyrodrone, GetFPV,
  ReadyMadeRC, Amazon, AliExpress (stores); Grepow, Foxeer, GEPRC, Diatone, Gemfan, the Tattu store,
  Axisflying, DALPROP, T-Motor's image site, UIUC (parser missing), Tyto, miniquadtestbench
  (manufacturers and databases); batch A (motors, ESCs, flight controllers) by a delegated build in
  the same round, per publisher in SOURCES.md. The register grew from thirteen rows to the full set,
  every one with the date its terms were read and the decisive clause.
- **Matching proven on real identifiers.** The saved KDE `products.json` attaches the KDE6213XF-108
  to the sourced catalogue by brand + MPN (0.95) and leaves the CAN wiring kit unmatched; the writer
  keeps history, latest, stale and gone; a listing's price carries its ECB rate and date.
- **Deployment (14) built by a delegated build.** A 229 MB image answering `/health` with the
  sourced catalogue; compose profiles `sqlite`, `postgres` (both up and healthy), `web` and `sitl`;
  nginx with TLS (`nginx -t` in the official image); `scripts/jobs.py` with six jobs and their
  systemd timers (`systemd-analyze verify`), the backup path (SQLite online backup, `pg_dump`,
  rsync); the scrape-host setup script and runbook; `make` targets; 57 tests, the four
  Docker-backed ones run here and skip in CI with a reason. The round added the discovery and
  spec-refresh jobs and timers and a headed-login command once the acquisition jobs existed, and
  corrected docs 07 and 08 to the setting names the code reads.
- **Parser gaps found by the adapters, not patched here** (docs/06 §6.6 candidate items, with the
  saved excerpts as inputs): `<br>`-separated spec lines (HQProp), battery synonyms (CNHL), propeller
  sizes never mapped to diameter / pitch / blades, flight-controller prose (SpeedyBee, ArduPilot,
  PX4), Betaflight `config.h`, the UIUC file layout. Until then those pages' candidates carry what
  the parsers do read and the rest stays unverified; promote holds what lacks a required field.
- Decisions recorded (DECISIONS §8): the engine never fetches; RFC 9309 robots; a block stops every
  route; store and publisher terms decide coverage; units never assumed; the matching evidence set;
  ECB rates; the eCalc reader built, its run gated; adapters only after the terms are read.

## Known limitations

- Two real parts in `catalog_data/sourced` (both motors). Since 2026-10-10 the service serves that directory and nothing else, so every build refuses for want of propellers, ESCs, packs and frames until the acquisition runs fill it; the synthetic fixture is test-only and never reaches a page. The acquisition layer is built and scheduled (docs/14, docs/17); the first nightly runs on the KRC machine, the parser gaps of docs/06 §6.6 and the owner's permissions (docs/18 GAT-014) decide how fast it fills.
- Listing coverage is KDE Direct's own store until the owner's permission e-mails (GAT-014) are answered; every other store's parts are "unpriced".
- The browser route is proven on KDE's page in a live run; no JavaScript-only site has a rendered-DOM fixture yet (Axisflying is the first candidate).
- Mode 3 has run only on scripted replies and the rule-based stand-in; the Anthropic path waits on the owner's key (docs/18 GAT-008). The stand-in understands `field: value` text and a few words, nothing more.
- The workshop rules run on 38 synthetic tools; the sourced tool catalogue is milestone 5 work.
- The engine has 172 mypy errors under the ratchet (pydantic plugin on; written before mypy was in the loop); the budget only goes down.
- The PHY-002 validation covers 24–30 inch propellers; the 3–10 inch leg waits on a gated source (docs/18 GAT-008, GAT-012).
- Search breadth is a policy beam (`search_beam_per_class`, `search_batteries_per_cells`); set both to 0 for an exhaustive search at the cost of time.
- Placement is a rule set (policy position fractions), not a drawing: OUT-013 still builds the SVG; CAD is designed, not built.
- Visual labels overlap on dense builds (OUT-015).
- The climb/ceiling solvers still stop at 40 m/s / 12,000 m; results at or above the display caps read "> 30 m/s" / "> 6000 m".
- The cumulative heat model's constants (time constant, rated and allowed rise) are policy defaults, not measured; PHY-002's bench comparison should revisit them.
- eCalc's data read and the image transcription are gated behind the owner's membership and API key (docs/18); the eCalc reader is built and refuses to run without a targeted list, the vision placeholder refuses until the key exists.
- Coaxial layouts, penta and octo are out of scope by decision.

## Change log

- 2026-10-08 M1 start: schema, policy, physics, geometry, electrical.
- 2026-10-09: assembly, proofs, search, confidence, engine; acceptance tests; ingestion; migration; outputs; visual; docs set.
- 2026-10-09: margin profiles and per-build overrides (ENG-003, ENG-124…126, PHY-007); 4 new tests; DECISIONS §2 and §8 updated; API/WEB/LLM/DAT items added for the UI and presets.
- 2026-10-09: design-lifetime and mission-profile margins (ENG-127…131, ENG-113, PHY-008); `cruise_authority` check; 5 new tests; `demo.py` scenario; docs 01/03/04/05/08/09/13 updated.
- 2026-10-09: docs synced with the code: policy value count 65 (was 54 in 03 and README), checklist totals above (were ≈ 214/61), database placed in M4 (04 said milestone 3), PHY prefix added to the index. `requirements.txt` added mirroring pyproject; `requests` and `anthropic` declared in the ingest extras (the fetch and image extractors import them). Behaviour unchanged.
- 2026-10-09 (03/04 round): ENG-002, 029–035, 041–043, 054, 055, 063, 064, 071–075, 081–083, 091, 092, 103–107, 111, 112, 121–123, 132, 133 built with named tests; ENG-052, 053, 062, 070, 090, 102 given explicit tests; ENG-134…137 added and built; DAT-010…027 built (026 and 027 were opened and closed in the same round, after the owner pointed out they had been left open); policy at version 2 with 93 values (28 new, each with a meaning); `regulator` category; `return_empty` and `dev_video` request fields; `RunMeta` on every result; `Engine.reevaluate`; 24 proofs; 2,000-part fixture generator (TST-003); acceptance set updated for the range-optimal cruise speed (see DECISIONS §8). Suite 61 → 106 tests.
- 2026-10-09: documentation extended for acquisition and reordered for the web UI (owner's instructions): new `docs/17_ACQUISITION.md` (prefix SCR, 34 items: discovery, robots and terms, pacing, UC browser sessions, raw captures, refresh cadence, store adapters, deterministic listing matching, FX, shipping, dedupe, paid-source flagging, runbook, tests); access and cost register and a store table in `SOURCES.md`; the listing layer made owned work in 06; roadmap M2 = web UI and API on the JSON catalogue, M3 = acquisition and the real catalogue, database and deployment to M5; new items API-017, WEB-019/020, DAT-023…025, TST-011/012, CAT-024, DEP-008; DECISIONS §8 and CLAUDE.md (rule 11, development cadence) updated. No code changed.
- 2026-10-10 (09–13 round): `rotorforge_llm/` (LLM-002…011: tool loop, guardrails, number stripping, explanation fallback, Anthropic / scripted / rule-based providers), `/api/chat` and the `ModeChat` island; outputs OUT-011…022 (placement as the single source of truth, SVG drawings, GLB, model asset store, CadQuery parts, materials, PDF guide, wiring diagram, PX4 parameters, Betaflight resources, nine-section guide); proof 25 ENG-138 (camera to frame cage) with the golden files approved for it; workshop WSH-002, 010–014 (`Category.TOOL`, eight rules, `/api/workshop`, the Workshop page, budget scope workshop; policy v5 with 105 values); `rotorforge_sitl/` SIT-001…010 (ArduCopter 4.7.1 simulator in Docker, companion and ground-station scaffolds, Betaflight check; 8 simulator tests) and the simulator findings folded into `ardupilot_params` (`WPNAV_SPEED`, `ANGLE_MAX`, `RNGFND1_MAX/MIN`, `FS_GCS_ENABLE 5`) and the guide (flow-navigation ceilings); TST-004 property tests, TST-006 golden files, TST-009 CI workflow with ruff (pinned configuration, clean) and the mypy ratchet (`.mypy-budget` 172 with the pydantic plugin), TST-010 coverage gate (89 % measured); WSH-003 and TST-005 struck as milestone acceptance; fixture gains (arm thickness and tube diameter, motor pins, 38 synthetic tools); docs 00, 02, 03, 08–13, 16, SOURCES, DECISIONS §8, CLAUDE.md synced. Suite 188 → 331 tests. CI: the first run never started (GitHub's YAML parser rejected an unquoted colon in a step name); the second ran and failed 17 Playwright tests because a bare `build/` pattern in `.gitignore` had kept `rotorforge_web/templates/build/` out of the repository (fixed: root-only patterns, templates committed); the third failed only the 2,000-part performance bound on the slower Python 3.12 runner (bound now 4× under `CI`); the fourth, run 38033955915, is green on lint-and-types, tests (3.12) and tests (3.14) with 339 passed, 11 skipped and 87.7 % engine coverage in CI.
- 2026-10-10 (05–08 round): PHY-002 validated on 19 real tables (05 §5.11); PHY-005 cold-pack IR and PHY-006 motor-out check (policy v3, 94 values; `with_profile("conservative")` now returns the live table); CAT-011 first live ingestion (KDE6213XF-108 page + sheet merged, T-Motor U8II Pro KV100) into `catalog_data/sourced`; CAT-016…019, CAT-021…024 built (access register `catalog_data/access_register.json`, listing loader, nightly report, licence audit, measured CSV, merge, KDE sheet and firmware parsers); candidate files now `{sources, components}`; normaliser fixes from the real pages; API-001…017 built (`rotorforge_api/`, 16 tests, Postgres leg green); WEB-001…020 built (`rotorforge_web/`, 18 Playwright tests) by a delegated build; OUT-010 build guide; `Feasibility.margins`; `GET /api/builds/{id}` returns the stored requirement; new `docs/18_GATED_SOURCES.md` and `rotorforge_scrape/gated/` (GAT-001…006 built, GAT-007…013 owner actions) with `.env.example`; CAT-012, CAT-013, PHY-004, WEB-005 moved; CAT-014, CAT-015, CAT-020, PHY-003, API-010, WEB-013 struck with reasons; docs 00, 02, 09, 10, 13, 16, SOURCES, DECISIONS §8 synced. Suite 156 → 188 tests.
- 2026-10-10 (14–18 + SOURCES round): `rotorforge_scrape` built and run live on the permitted hosts (SCR-001…037: settings, the register as the fetch run sees it, an RFC 9309 robots matcher with a disk cache, pacing on an injectable clock, a `requests` fetcher with conditional GET that keeps a block page as evidence, undetected-chromedriver sessions behind an interface with two-tier block detection, the verbatim capture store, the frontier with the cadence table, discovery (sitemaps, platform JSON, index pages, browser pagination), adapters for twenty-one manufacturers and stores plus the firmware databases, the listings pipeline (extraction, units from text only, the four matching rules, ECB rates, shipping, history / latest / stale / gone), jobs incl. a browser route for JavaScript pages, the status report, a ten-command CLI; the eCalc reader ported from Playwright and the script deleted, SCR-017); the engine's network code removed (SCR-006: `ingest url` points to the scrape CLI); deployment DEP-001…009 by a delegated build (229 MB image, compose profiles `sqlite` / `postgres` / `web` / `sitl`, nginx with TLS, `scripts/jobs.py` with six jobs and their systemd timers, backups, the scrape-host setup) with the Docker-backed tests run here and skipped in CI with a reason; the access register 13 → 47 rows, every manufacturer and store of the round read (13 prohibit automation, 6 could not be read, two answered a CAPTCHA, one serves JavaScript shells) and the owner's permissions collected in docs/18 GAT-014; docs/06 §6.6 lists nine candidate parser items with their saved excerpts; docs 00, 02, 06, 07, 08, 13, 14, 16, 17, 18, SOURCES, README, CLAUDE.md and DECISIONS §8 synced; `.mypy-budget` 172 → 170. Suite 331 → 484 tests (111 acquisition, 57 deployment).
- 2026-10-10 (owner's review of the running app): the `ROTORFORGE_CATALOGUE` switch and the fixture fallback were removed from the service, which now serves `catalog_data/sourced` or an empty catalogue; the pages carry no catalogue status line at all (the owner's instruction: the state is `/health` and the documentation; the fixture reaches the service only when a test injects it: `tests_web/fixture_app.py`, `tests_api/conftest.py`); the component page shows engine flags (independent tests, source conflict, warranty, notes) apart from the spec fields instead of listing them as fields without provenance; the Contractors page and nav item were removed; every em dash left the pages, islands, guide, drawings and explanations (missing values read `n/a`). Both sourced motors were re-checked: every spec field carries provenance from the KDE Direct or T-Motor documents.
- 2026-10-10: CI run 38040731032 (the 14–18 round) was green on all three jobs; run 38042088257 (the owner's review fixes) failed only the 2,000-part performance bound on the Python 3.12 runner (6.7 s against 1.5 s × 4, with no engine change in the commit), so the CI multiplier of TST-003 is now 10×, the order of magnitude the test is meant to guard.
- 2026-10-10 (owner's review of the pages): a design system for the front end (docs/08 §8.2). Two themes from the owner's palettes (light #464B71 / #118AB2 / #7CD5C7 / #F2F2ED as given; the dark palette he gave read as a green wash on review and was replaced by a deeper navy derived from it) behind a header toggle stored per browser and applied before the first paint; Inter and JetBrains Mono from Google Fonts; Lucide SVG icons (an inline macro for the shell, `lucide-vue-next` in the islands) instead of emojis and arrow glyphs; every user-visible string in sentence case and professional wording, missing values `n/a`; colours only through theme tokens; a sticky responsive header with a menu panel below the tablet width; the catalogue status line removed from every page at the owner's instruction (WEB-019 struck; the state is `/health` and the docs); WEB-021…024 added with their Playwright tests and a static copy guard. The Contractors page was removed earlier the same day.
- 2026-11-06 (owner's question on docs/18): §18.2 rewritten as a shopping list by layer: which gated sources feed the components database (Anthropic vision, eCalc, Tyto; miniquadtestbench for validation) and which feed prices only (Keepa, AliExpress; Amazon), with per source whether an account is needed, the exact plan to buy and the price read that day from the publisher's page (eCalc $11.49 for 12 months, unchanged; Claude Sonnet 5.5 $2 and $10 per million tokens and the 28 px visual-token formula, about 1.5 cents per table image; Tyto and AliExpress free; Keepa 49 euro a month by third-party reading because keepa.com's price page is JavaScript-only). Found on the way: Amazon retired PA-API 5.0 (calls answer HTTP 403 "deprecated"; the Creators API successor needs 10 qualifying sales in 30 days), so the `amazon_paapi` placeholder is marked retired in the registry and SOURCES.md, Keepa is the only Amazon route and GAT-009 says so. Three accounts for the components database, two more for prices, the rest emails.
- 2026-11-06 (owner's question: no model called vision in the console): docs/18 §18.2.2, §18.3.2, GAT-008 and the `anthropic_vision` registry entry now say that no model or product called vision exists. Reading images is a capability of every current Claude model (the vision page, read 2026-11-06, lists Sonnet 5.5, Opus 5.5 and Haiku 5.5), the console supplies only the API key and the credit, the code names the model (`claude-sonnet-5-5` unless `ROTORFORGE_VISION_MODEL` says otherwise), and the by-hand check is the Console Playground with an image added to a User message block.
- 2026-11-06 (owner: why "anthropic vision" and not "anthropic api"): the route is now named after what is bought, not after what the code does. Registry key and module `anthropic_api` (was `anthropic_vision`), harness command `validate-images` (was `validate-vision`), variable `ROTORFORGE_IMAGE_TABLE_MODEL` (was `ROTORFORGE_VISION_MODEL`), test `test_image_agreement_is_pure_and_scores_cells`; every "vision model" phrase in code comments and in docs/02, 05, 06, 17, 18 and SOURCES now reads "Claude through the Anthropic API". Nothing was deployed and no variable was set on any machine, so nothing migrates.
- 2026-11-06 (owner's decision): **Tyto Robotics dropped as a source** (DECISIONS.md §8, docs/18 §18.3.5). Access was human-gated (account plus a permission email, terms silent) and the data is user-uploaded, so its legitimacy cannot be established; nothing depended on it (SCR-016 closed without it, CAT-015 struck, PHY-002 validated on manufacturer tables). Removed: the `tyto` registry entry and placeholder module, the database adapter placeholder, the `database.tytorobotics.com` register row, `TYTO_USER` / `TYTO_PASSWORD` in `.env.example`, and the Tyto rows in SOURCES.md; GAT-011 struck; the tests that used the Tyto host as their "silent" example now use miniquadtestbench. The components-database shopping list is two accounts: Anthropic console and eCalc.
- 2026-11-06 (owner's corrections): **the miniquadtestbench permission gate and the retired PA-API entry are gone.** docs/17 §17.3 never required asking a silent site; the ask was invented in docs/18, so §17.3 now states that `silent` is read at the robots pacing with nobody asked, the `mqtb` registry entry and `ROTORFORGE_MQTB_PERMISSION` are removed, the adapter moved to `rotorforge_scrape.adapters.databases.mqtb` as an ungated placeholder (test `test_mqtb_is_ungated_and_stops_at_its_reader_gap`) and its reader is SCR-038. The `amazon_paapi` registry entry (PA-API 5, retired by Amazon) and its three variables are removed; `amazon.py` routes through Keepa only. GAT-012 struck. The gated registry holds four keys: `anthropic_api`, `ecalc`, `keepa`, `aliexpress`.
