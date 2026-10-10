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

## Known limitations

- Two real parts in `catalog_data/sourced` (both motors); every build still runs on the synthetic fixture because propellers, ESCs, packs and frames are not sourced yet (M3). The API and the pages say which catalogue they serve.
- The PHY-002 validation covers 24–30 inch propellers; the 3–10 inch leg waits on a gated source (docs/18 GAT-008, GAT-012).
- Search breadth is a policy beam (`search_beam_per_class`, `search_batteries_per_cells`); set both to 0 for an exhaustive search at the cost of time.
- Placement is a rule set (policy position fractions), not a drawing: OUT-013 still builds the SVG; CAD is designed, not built.
- Visual labels overlap on dense builds (OUT-015).
- The climb/ceiling solvers still stop at 40 m/s / 12,000 m; results at or above the display caps read "> 30 m/s" / "> 6000 m".
- The cumulative heat model's constants (time constant, rated and allowed rise) are policy defaults, not measured; PHY-002's bench comparison should revisit them.
- eCalc and the image transcription are gated behind the owner's membership and API key (docs/18); their placeholders refuse until then.
- Coaxial layouts, penta and octo are out of scope by decision.

## Change log

- 2026-10-08 M1 start: schema, policy, physics, geometry, electrical.
- 2026-10-09: assembly, proofs, search, confidence, engine; acceptance tests; ingestion; migration; outputs; visual; docs set.
- 2026-10-09: margin profiles and per-build overrides (ENG-003, ENG-124…126, PHY-007); 4 new tests; DECISIONS §2 and §8 updated; API/WEB/LLM/DAT items added for the UI and presets.
- 2026-10-09: design-lifetime and mission-profile margins (ENG-127…131, ENG-113, PHY-008); `cruise_authority` check; 5 new tests; `demo.py` scenario; docs 01/03/04/05/08/09/13 updated.
- 2026-10-09: docs synced with the code: policy value count 65 (was 54 in 03 and README), checklist totals above (were ≈ 214/61), database placed in M4 (04 said milestone 3), PHY prefix added to the index. `requirements.txt` added mirroring pyproject; `requests` and `anthropic` declared in the ingest extras (the fetch and image extractors import them). Behaviour unchanged.
- 2026-10-09 (03/04 round): ENG-002, 029–035, 041–043, 054, 055, 063, 064, 071–075, 081–083, 091, 092, 103–107, 111, 112, 121–123, 132, 133 built with named tests; ENG-052, 053, 062, 070, 090, 102 given explicit tests; ENG-134…137 added and built; DAT-010…027 built (026 and 027 were opened and closed in the same round, after the owner pointed out they had been left open); policy at version 2 with 93 values (28 new, each with a meaning); `regulator` category; `return_empty` and `dev_video` request fields; `RunMeta` on every result; `Engine.reevaluate`; 24 proofs; 2,000-part fixture generator (TST-003); acceptance set updated for the range-optimal cruise speed (see DECISIONS §8). Suite 61 → 106 tests.
- 2026-10-09: documentation extended for acquisition and reordered for the web UI (owner's instructions): new `docs/17_ACQUISITION.md` (prefix SCR, 34 items: discovery, robots and terms, pacing, UC browser sessions, raw captures, refresh cadence, store adapters, deterministic listing matching, FX, shipping, dedupe, paid-source flagging, runbook, tests); access and cost register and a store table in `SOURCES.md`; the listing layer made owned work in 06; roadmap M2 = web UI and API on the JSON catalogue, M3 = acquisition and the real catalogue, database and deployment to M5; new items API-017, WEB-019/020, DAT-023…025, TST-011/012, CAT-024, DEP-008; DECISIONS §8 and CLAUDE.md (rule 11, development cadence) updated. No code changed.
- 2026-10-10 (05–08 round): PHY-002 validated on 19 real tables (05 §5.11); PHY-005 cold-pack IR and PHY-006 motor-out check (policy v3, 94 values; `with_profile("conservative")` now returns the live table); CAT-011 first live ingestion (KDE6213XF-108 page + sheet merged, T-Motor U8II Pro KV100) into `catalog_data/sourced`; CAT-016…019, CAT-021…024 built (access register `catalog_data/access_register.json`, listing loader, nightly report, licence audit, measured CSV, merge, KDE sheet and firmware parsers); candidate files now `{sources, components}`; normaliser fixes from the real pages; API-001…017 built (`rotorforge_api/`, 16 tests, Postgres leg green); WEB-001…020 built (`rotorforge_web/`, 18 Playwright tests) by a delegated build; OUT-010 build guide; `Feasibility.margins`; `GET /api/builds/{id}` returns the stored requirement; new `docs/18_GATED_SOURCES.md` and `rotorforge_scrape/gated/` (GAT-001…006 built, GAT-007…013 owner actions) with `.env.example`; CAT-012, CAT-013, PHY-004, WEB-005 moved; CAT-014, CAT-015, CAT-020, PHY-003, API-010, WEB-013 struck with reasons; docs 00, 02, 09, 10, 13, 16, SOURCES, DECISIONS §8 synced. Suite 156 → 188 tests.
