# Checklist

Everything open, in the order it pays off. An item with an ID also lives in `docs/TODO.md` with its acceptance
test; finishing it removes it there and ticks it here. `python scripts/checklist.py` counts what TODO.md holds.

## 1. Prices

No build shows a price because the served catalogue holds no listing. `catalog_data/sourced/listings.json` is an
empty list, `catalog_data/listings/` does not exist and no Rotorforge timer is installed, so the listings job has
never run on this machine. The listing layer reads one store, KDE Direct's own (`kde_store`). Amazon and
AliExpress wait on the owner's accounts, and the large US FPV shops wait on permission. Meanwhile the makers' own
stores, whose pages the spec readers already save, print a price for most of the catalogue:

| Store | Parts served | Price in the saved pages |
|---|---|---|
| APC (WooCommerce Store API) | 716 | yes, USD |
| HQProp | 291 | yes |
| T-Motor store | 113 | yes |
| CNHL | 102 | yes |
| Lumenier | 61 | yes |
| iFlight | 57 | yes |
| KDE Direct (`kde_store`, the one wired route) | 51 | yes |
| Team BlackSheep | 42 | yes |

Together 1,433 of the 1,560 served parts. CAT-034 (section 4) asks for a dated US listing on every sourced part.

- [ ] Run the KDE Direct listings on the KRC machine, load them into the served catalogue, restart the app. Prices
  the 51 KDE parts, among them the motors and propellers of the 24.5 in cargo quad.
  ```
  python -m rotorforge_scrape.cli listings --store kde_store --force
  python -m rotorforge_engine.catalog.ingest.cli listings --catalogue catalog_data/sourced --lines catalog_data/listings/listings_latest.jsonl
  ```
- [ ] Install the scrape-host timers (`deploy/scrape-host/README.md`) so `listings` and `fx` run every night.
- [ ] New SCR item: listing routes for the seven other stores in the table, each with its ships-to-US rule and
  shipping policy URL. Tests on the saved pages.
- [ ] New ENG item: an unpriced cost is never $0. `Build.cost_aircraft_usd`, `cost_ground_kit_usd`,
  `cost_fleet_usd` and the BOM totals are 0.0 when no line has a price, so the API JSON, the BOM CSV
  (`aircraft,0.0`), the model's explanation input (`rotorforge_llm/explain.py`) and the cost Mode 3 relays still
  read $0. The pages and the template explanation already say unpriced. Test: an unpriced build's JSON carries
  null and the model's input says unpriced.
- [ ] GAT-009 Keepa for Amazon: an account and the 20-tokens-per-minute plan (49 euro a month, docs/SOURCES.md),
  then set `KEEPA_API_KEY`.
- [ ] GAT-010 AliExpress: an affiliate registration and an open-platform app (free, reviewed by hand in one to
  three business days), then set `ALIEXPRESS_APP_KEY`, `ALIEXPRESS_APP_SECRET`, `ALIEXPRESS_TRACKING_ID`.
- [ ] SCR-024 The Keepa and AliExpress fetchers into the listings writer, once GAT-009 and GAT-010 are done.
- [ ] GAT-014 Permission emails, one each: RaceDayQuads, NewBeeDrone, Rotor Riot, Pyrodrone, GetFPV, ReadyMadeRC,
  and the manufacturers the TODO item names.

## 2. Documentation after the interface change

| File | To do |
|---|---|
| `CLAUDE.md` | Section 6 still names Inter and JetBrains Mono: Geist and Geist Mono. Add sentence case with no forced capitals and "a page shows labels (`lib/labels.ts`), never engine identifiers", as DECISIONS.md section 8 says. |
| `docs/SERVICE.md` | The pages row of the route table lists `/builds/{run_id}` and `/policy`; the page routes are `/build/{run_id}` and `/admin/policy`. |
| `docs/TESTING.md` | The `tests_web/` row names the behaviours of section 3's tests once they exist. |
| `docs/TODO.md` | Add the new items of sections 1 and 3 with the next free numbers and their tests. Under "Waiting on a gate", 12 items name no gate (CAT-043 to CAT-048, DAT-029, SCR-053, SCR-057, SCR-058, SCR-062, SCR-063): move those that wait on nothing under Engineering. |
| `docs/ARCHITECTURE.md` | The stack table's page list leaves out the designs placeholder. |
| `rotorforge_llm/prompts/intake.md`, `explain.md` | Say how an unpriced cost is relayed, with the unpriced-cost item of section 1. |
| No change for this round | `DECISIONS.md` and `docs/ENGINE.md` (updated with it), `README.md`, `docs/DATA.md`, `docs/ACQUISITION.md`, `docs/SOURCES.md`, the four `deploy/` READMEs, `rotorforge_llm/prompts/REVIEW.md` and the fixture READMEs describe nothing it changed. |

## 3. Gaps the interface round left

- [ ] Web tests for what the round built (CLAUDE.md rule 10): a tile, bucket or BOM total with no priced line
  reads Unpriced; the mass breakdown adds up to the all-up mass; the result page's text holds no engine
  identifier (no `word_word` token); the form's group headings sit inside their cards.
- [ ] Arrow glyphs in the drawn outputs: `wiring.svg` rows print "→" (`rotorforge_engine/outputs/wiring.py`) and
  `placement.svg` prints "x aft →" (`rotorforge_engine/outputs/placement.py`). The copy rules ban arrows.
- [ ] 3D view: at 1440 px the two callout columns cover the outer rotors.
- [ ] Confidence: the explanation card ends with "Source: template". Write it as words ("Written from the engine's
  template", "Written by the model").

## 4. Backlog in docs/TODO.md

### Owner actions

- [ ] GAT-015 Onboard computer and global-shutter camera documents saved by hand (NVIDIA, Raspberry Pi and Arducam
  refuse automated reads). GAT-009, GAT-010 and GAT-014 are in section 1.

### Engine

- [ ] ENG-139 An autonomous build's cruise speed checked against the optical-flow navigation limit
- [ ] ENG-144 A rangefinder or optical-flow sensor proved against the flight controller's printed interface list
- [ ] ENG-146 A missing mass, power or motor current never counts as zero (the KDE propellers weigh 0 g in the
  24.5 in quad's mass breakdown)
- [ ] ENG-147 A refusal stores its nearest build's derived margins
- [ ] ENG-148 Two engine comments say what the code does
- [ ] ENG-149 A fibre spool covers the mission
- [ ] ENG-150 A PDB is proved against the pack
- [ ] ENG-151 Every load's supply voltage proved across the pack's charge window
- [ ] ENG-152 Every load's power on a rail's budget
- [ ] ENG-153 Every interface proof compares field with field
- [ ] ENG-154 Every refusal carries its numbers
- [ ] ENG-155 The search prunes on the figures its checks use
- [ ] ENG-156 Search breadth, ranking and reliability values in the policy
- [ ] ENG-157 Every uncertainty the confidence samples is a policy value with its source
- [ ] ENG-158 No caps in the engine

### Physics

- [ ] PHY-013 Blade count in the fallback figure of merit
- [ ] PHY-015 The table calibration window and current
- [ ] PHY-017 Hover current at the loaded pack
- [ ] PHY-018 Fibre mass per metre is never the whole spool (the canister reads 0 g in the 24.5 in quad's mass
  breakdown)
- [ ] PHY-019 The fallback figure of merit depends on tip speed
- [ ] PHY-020 `typical_ct0` from a sourced policy table
- [ ] PHY-021 A round trip in wind flies a headwind and a tailwind leg
- [ ] PHY-022 Mission energy by phase
- [ ] PHY-023 The motor thermal check reads the winding current
- [ ] PHY-024 Thrust tables matched by propeller and voltage
- [ ] PHY-025 The table path keeps the throttle and rpm
- [ ] PHY-026 A thrust table carries its test conditions
- [ ] PHY-027 The pack model: capacity with temperature and discharge rate
- [ ] PHY-028 Fallback motor figures with sources
- [ ] PHY-029 Altitude in the standard atmosphere
- [ ] PHY-030 Motor-out on a hexa proves the firmware's layout
- [ ] PHY-031 Forward-flight propeller curves are used

### Catalogue and data

- [ ] CAT-012 Image transcription validated on T-Motor's table pictures
- [ ] CAT-013 eCalc read: twenty motors' Rm and Io joined to the maker's motors
- [ ] CAT-026 Battery synonyms in the normaliser
- [ ] CAT-027 Propeller sizes to diameter, pitch and blades
- [ ] CAT-033 iFlight synonyms and one candidate per KV variant
- [ ] CAT-043 UIUC wind-tunnel coefficients join the propeller they measured
- [ ] CAT-044 Bench records join the maker's motor
- [ ] CAT-045 A pair the normaliser cannot read is never dropped
- [ ] CAT-046 Variant records for documentation pages that cover several products
- [ ] CAT-047 No digit caps in the shared normaliser
- [ ] CAT-048 IMU part numbers read whole from a board page
- [ ] CAT-049 The sourced gate reaches every record a build uses
- [ ] CAT-050 The catalogue hash covers the sources
- [ ] CAT-051 A source's publisher and class come from the register
- [ ] CAT-053 Field evidence: every field names the text it was read from
- [ ] CAT-054 Category check: a part's category named by its own page
- [ ] CAT-061 Happymodel AIO boards filed as stacks with their parts
- [ ] CAT-062 A firmware project's board page names the board's maker
- [ ] CAT-064 FPV motors that state no propeller range pair with no propeller
- [ ] DAT-029 Startup reconciliation between the sourced directory and the database

### Acquisition

- [ ] SCR-038 miniquadtestbench at 3 and 7 inches
- [ ] SCR-053 Lumenier coverage: the collections' "Load more" pager followed
- [ ] SCR-054 The capture records the request's user agent and route
- [ ] SCR-055 The browser route reads the page's HTTP status
- [ ] SCR-056 A spec run ends with its report when no browser can start
- [ ] SCR-057 Discovery survives a `products.json` of another shape
- [ ] SCR-058 A request that fails past the network errors is logged
- [ ] SCR-061 A page's subresources pass the checks on the browser route
- [ ] SCR-062 A robots.txt redirect to another host passes the register and pacing
- [ ] SCR-063 robots.txt per scheme, host and port
- [ ] SCR-064 The browser guards checked on real Chrome on the KRC machine

### Outputs, workshop, web, simulator and tests

- [ ] OUT-024 A saved propulsion residual report
- [ ] OUT-025 Firmware parameters from the build's chemistry and reserve
- [ ] OUT-026 The wiring list and guide from the build's own parts
- [ ] WSH-004 Workshop and BOM inputs from the policy or the parts, never an invented charge time, turnaround or
  working day
- [ ] WEB-025 Every number on the build page shows where it came from
- [ ] SIT-011 The mission controller takes off a GPS-less aircraft the way the harness does
- [ ] SIT-012 Profile 04's simulator mission flown again on today's engine
- [ ] TST-010 The fixtures and acceptance tests prove what they claim

### Milestones

- [ ] CAT-034 The six reference aircraft build from sourced parts, every part with a dated US listing
- [ ] PHY-009 Drag-area scaling validated against KRC flight logs
- [ ] WSH-003 The workshop list for 10 aircraft and 2 technicians from at least 20 sourced tools
- [ ] LLM-012 One real Mode 3 conversation per reference aircraft, kept as scripted replies
