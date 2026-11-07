# Rotorforge engine — decisions register

Rotorforge is a product of Kohi Research Corporation (KRC). This file is the spec the
engine is built from. Every entry here was decided in conversation with Hamed Kohi on
2026-10-08. Change the decision here first, then the code.

## 1. Product and scope

- Rotorforge = drone parts picker + workshop parts picker. Component ids are `RF-<CAT>-<hash>`.
  Nothing carries the contractor's `KRC-` ids.
- Layouts: **quad and hexa**. Penta removed. No automatic coaxial search: the engine upgrades
  components to meet the lift and, if nothing in quad/hexa can do it, says so and stops.
- **No caps on anything.** Not propeller size, not voltage, not mass, not payload, not range,
  not battery. The only limits are physics and what the catalogue contains. "3–18 inch" is
  only where catalogue population starts.
- Off-the-shelf everything. The engine picks parts anyone can buy. FDM / CNC exist only as an
  option for users who want in-house parts. Integrated powertrains (motor + ESC + prop sold as
  one unit) are modelled as one component.
- US market: USD, pre-tax prices, shipping estimated. The only store criterion is
  "ships to the US". No political or origin filters. No regulatory layer in v1 (Remote ID and
  similar remain optional catalogue components, nothing more).
- Tiers, pricing, access control: out of scope now. The engine is private use for now.

## 2. Control systems and missions

- Four control systems: `radio_fpv` (training); `fibre_human`; `fibre_ai_ground` (same aircraft,
  different ground kit); `autonomous_onboard` (GPS-denied). GPS is an optional component a user
  may add, never a requirement. No GPS-autonomy class. Return-to-home is optional, not assumed.
- Fibre carries data only. Aircraft flies on its own battery. The spool is aircraft mass that
  pays out in flight (mass and CG both move). RF backup link for fibre break. A fibre kit is
  spool + airborne transceiver + ground unit; its video/control interfaces are compatibility
  fields. Lumenier kit catalogued first.
- **Payload = cargo only.** Spool, compute, cameras, release servo, lights are aircraft mass,
  itemised separately.
- Cargo: mass required, dimensions optional (bay, landing-gear height, CG when given).
- Range: round trip by default, one-way for fibre. Reserve at landing defaults to **10 %**,
  user-adjustable; the engine shows the landing cell voltage that implies.
- Motor-out tolerance is a requirement field; when set it forces hexa and the matching firmware
  setup.
- Environment: temperature and operating altitude are user inputs (defaults 25 °C, sea level).
  Ceiling is computed from thrust margin at density altitude; a datasheet-stated component
  altitude limit is respected when one exists.
- Weather resistance: flags in v1, user-changeable. Sub-250 g: a toggle. Autonomy applies at
  every size.
- Policy table (admin-editable, no code change): 70 % derate of published max thrust, hover
  throttle target 40–60 %, ESC headroom ≥ 25 %, battery C margin, tip clearance ≥ 10 % of prop
  diameter. Defaults live in `catalog_data/policy/default.json`.
- **Margins are defaults, not limits.** Every build runs under a margin profile —
  `conservative` (the defaults), `standard`, or `minimal` (expendable one-way missions, test
  platforms, cost-driven designs) — and the user may override any user-adjustable policy value
  for that build inside its allowed range (a thrust-to-weight floor below 1.15 is refused: it
  cannot hover with authority). The physics never changes; only the reserve of authority does.
  Every result records the margins it was computed with next to the defaults, every build with
  non-default margins says so first, and a refusal names the less conservative profile under
  which the request would pass, if one exists. The user decides; the engine shows the cost.
- **Margins follow the design lifetime and the mission profile.** `design_life_flights`
  (None = reusable; 1 = single-flight), `pack_reused`, `hover_share`, `precision_landing` and
  `gust_ms` are inputs. A single-flight airframe keeps only the per-flight thermal limit (a
  motor's rating is quoted for 60–180 s; the policy curve gives the safe fraction for a flight
  of N minutes), drops the cumulative-life cap and the ESC life headroom, and defaults the
  landing reserve to the single-flight value when the pack is not reused. A transit mission
  (small hover share, no precision landing) is held to the take-off floor instead of the
  gusty-hover floor, and every mission is checked for cruise authority: derated max thrust
  against the thrust needed at cruise airspeed plus gust. All derived values and their origin
  are recorded on the result.
- Confidence: Monte Carlo over graded inputs. Builds shown with a red flag below 60 %,
  refused below 40 %. The English explanation is written by the LLM *from* the numeric
  breakdown, never the reverse.
- Results: best build plus the other feasible configurations with their numbers.
- Firmware: Betaflight for training; ArduPilot for cargo and autonomy (motor-out handling,
  MAVLink offboard, scripting). Parameter sets generated for both; SITL for drone-side
  software tests.

## 3. Three modes, one engine

- Mode 1: profiles load default requirement sets.
- Mode 2: fields recalculated live as the user types (price, parts, compatibility) with
  structured refusals: the constraint, what was asked, what is possible, the smallest class
  that can.
- Mode 3: the LLM reads the requirement schema, asks for what is missing, fills every field,
  tells the user what can and cannot be done from the engine's real feasibility data, and can
  revise fields. It never computes, never picks a part, never touches engine code.
  Anthropic API by default, deterministic template fallback.
- All three use one `RequirementSet` schema and one engine entry point. `feasibility()` on
  partial inputs serves Mode 2 and Mode 3.

## 4. Objectives, budget, outputs

- Default objective **best reliable parts**; alternative **cheap parts** (minimum landed cost
  above a reliability floor). Budget is a hard constraint covering aircraft, ground kit and
  workshop, user chooses which are included; infeasible → say so, show the cheapest reliable
  price and what to relax.
- Reliability is not brand tiers. Computed per component from: completeness of the
  manufacturer's own published data, independent test coverage, aggregated store ratings and
  review volume across listings, warranty/support presence, margin to limits in this build,
  sourcing depth.
- Three BOM buckets: aircraft / pilot or ground-station kit / fleet-shared; user views one or all.
- Batch: N aircraft; workshop sized from variables (default one technician, off-the-shelf
  tools; user increases technicians and throughput). The contractor's workshop list is seed
  data only.
- Every output buildable by anyone without us: BOM with listings, wiring, placement and CG
  drawing, firmware parameters, build guide, drone-side software with unit tests and SITL,
  confidence score with explanation.
- Visual: a 3D view of the finished build with every component labelled and dimensioned.
- Spares: no invented failure rates. Battery count computed from the sortie schedule and
  charge time; props treated as consumables at a user-set rate; everything else 0 unless the
  user sets it.

## 5. Data

- Two layers: one authoritative **spec record** per component; any number of **store
  listings** attached.
- Reliable source = the manufacturer's own documentation, or a professional database (paid or
  free) that publishes real specified or measured data — eCalc included under private use.
  Not reliable: anything else (reseller spec copies, forums, video, memory, conversation).
- Extraction is automated from any format the source uses (HTML, PDF, image, .dat, calculator
  UI) and parsed to JSON. **Every field records its source link and derivation method and
  date.** Each source carries a licence flag (`private_use` / `commercial_ok`) so a public
  Rotorforge can exclude what it must.
- Nothing enters from conversation: not Hamed's word, not Rahibe's, not his files. The
  contractor's 73 components come in as *unsourced candidates* and every field is re-sourced;
  only sourced fields enter the catalogue.
- No human verification step. Automated validation instead: schema and unit checks, physical
  plausibility checks, cross-source agreement where two sources cover the same part. A conflict
  excludes the part from "best reliable" until the data resolves it.
- No measured data exists yet (nothing was built). Calibration comes from independent benches.
  Thrust-stand import format designed now for later.
- Scrapers run on KRC machines (the build sandbox cannot reach manufacturer or store sites).

## 6. Stack

- Python 3.12+, numpy/scipy. `rotorforge_engine` is a pure package with no web dependency.
- FastAPI (async) with WebSockets for Mode 2. SQLAlchemy 2 async + Alembic. SQLite and
  Postgres both; tests run on both. Pydantic v2 schemas shared by the API, the engine inputs
  and the Mode 3 tool definitions.
- Server-rendered pages with Vue 3 components mounted per page, Tailwind, Vite. Not a SPA.
- Docker Compose for dev. pytest.
- Acceptance tests: the six aircraft (3", 5", 7" trainers; fibre-human; fibre-AI; autonomous)
  at Hamed's stated numbers, the contractor's seven example requests, plus refusals.

## 7. Facts recorded so they are not surprises

- A 4-in-1 ESC drives four motors; hexa needs six ESC channels and a flight controller with
  ≥ 6 motor outputs. Checked by the engine.
- Without GPS a failsafe cannot return home: on fibre break the aircraft goes to the RF backup
  link; if that is gone too it lands where it is (rangefinder + optical flow hold).
- Heavy lift wants LiPo or semi-solid packs; Li-ion wins on endurance but not on current.
- Manufacturer peak thrust is a bench number; the derate in the policy table is what makes a
  3-inch trainer and a 21-inch cargo platform comparable.

## 8. Amendments made during milestone 1 (within the decisions above)

- Pack mass fraction sanity limit (policy `max_pack_mass_fraction` 0.70); frame takeoff rating estimated from wheelbase when the manufacturer states none (policy `frame_mtow_*`).
- Pack discharge check: continuous rating against hover draw with margin; burst rating against the thrust the mission demands (the policy TWR floor); full throttle above the pack's burst is a WARN ("pack-limited"), not a FAIL.
- Regulated-rail overload is a WARN naming the regulator to add (auto-adding a regulator component is roadmap item ENG-054).
- Refusal constraint priority: thrust → pack power → range → endurance → budget; a joint `payload_and_range` refusal when the cargo can be lifted but the energy for the mission cannot also be carried.
- `REQUIRED_FIELDS` per category: a record must carry its category's minimum fields, sourced, to pass the gate.
- Component ids `RF-<CAT>-<hash8>` allow hyphens in the hash part.
- three.js r160 (MIT) is vendored so the 3D visual works offline.
- 2026-10-09: margin profiles (`conservative` / `standard` / `minimal`) and per-build
  `margin_overrides` added to `RequirementSet`; `Policy.user_adjustable`, `override_limits`,
  `effective()`; `MarginsUsed` on every Build and Refusal; refusals report
  `passes_under_profile`. Owner's instruction: defaults from the policy, user may modify.
- 2026-10-09: design-lifetime and mission-profile margins (`rotorforge_engine/margins.py`):
  `design_life_flights`, `pack_reused`, `hover_share`, `precision_landing`, `gust_ms`;
  policy values `min_twr_transit`, `min_cruise_authority`, `hover_share_threshold`,
  `hover_share_default`, `gust_factor`, `single_flight_reserve_pct`,
  `thermal_fraction_by_minutes`, `esc_headroom_single_flight`; new `cruise_authority`
  check on every build; `MarginsUsed.derived` on every result.
- 2026-10-09: **acquisition layer** (`docs/17_ACQUISITION.md`, package `rotorforge_scrape/`,
  prefix SCR). Owner's instructions: undetected-chromedriver (UC) on real Chrome is the
  standard browser for any source without an API or structured endpoint; paid sources are
  allowed — KRC pays for reliability — and every one is flagged with its cost class in
  `docs/SOURCES.md` (an unflagged cost is a defect). Order of access: official API →
  structured endpoint (sitemap, Shopify `products.json`, JSON-LD) → plain HTTP → UC.
  robots.txt is honoured by default; an exception is the owner's recorded decision. One
  request at a time per host, jittered delays, backoff, a daily page budget; a block is
  stopped and flagged, never fought (no CAPTCHA services; no proxy pools unless a source
  needs one, flagged as a cost). The eCalc extractor is ported from Playwright to the UC
  session; Playwright is for UI tests only.
- 2026-10-09: **the store-listing scraper is owned work**, not an external assumption:
  store adapters, extraction (JSON-LD first), one listing per variant with pack quantities,
  deterministic listing→component matching (identifier, or brand + MPN with variant
  agreement; ambiguity leaves a listing unattached, never a guess; no LLM matching in v1),
  FX conversion with rate provenance, shipping estimates from published policies, dedupe
  with history, a refresh cadence and a `stale` flag. Items SCR-020…032.
- 2026-10-09: **roadmap reordered — the web UI comes early.** M2 is the API and the web
  pages for Modes 1 and 2 on the JSON catalogue (file persistence until the database, a
  banner naming the catalogue in use); M3 is acquisition and the real catalogue; database,
  deployment and admin move to M5. Testing standard: pytest for everything; the web UI is
  tested with Playwright through `pytest-playwright`; endpoints may be smoke-checked with
  curl; acquisition tests run on saved pages with no network.
- 2026-10-09, 03/04 development round (owner-directed; all 37 open engine items and the
  database package built):
  - **Cruise speed defaults to the range-optimal speed** (policy `optimise_cruise_speed`,
    scan `cruise_speed_search_kmh`) when the user leaves it blank; the class default remains
    the fallback and the result names the origin of the speed. Consequence on the fixture: the
    contractor's "autonomous 2 kg over 12 km" request, refused at the 25 km/h class default,
    builds at 45 km/h; the acceptance test records both outcomes.
  - **Return leg empty is opt-in** (`return_empty`, default off): the cargo is assumed to come
    back unless the user says it is released at the far end.
  - **Search breadth is policy, never a hidden cap**: `search_beam_per_class` and
    `search_batteries_per_cells` replace milestone 1's hard-coded six batteries; 0 means
    exhaustive. Every propeller class is still searched; a candidate budget passed by a caller
    is reported in the refusal's reasons when it bites.
  - New component category `regulator`; the engine adds one for any load the pack and the
    board rails cannot feed (ENG-054). Chargers enter the fleet bucket per build and are proved
    against the pack (ENG-073). Receiver–handset, goggles–video, cargo–bay/gear, regulator,
    tip Mach, CG and GPS placement are proved (ENG-071…075, 034, 041, 042).
  - **Tip Mach and CG are WARN proofs, never FAIL**: compressibility is a loss, and placement
    is the builder's to change; the CG proof states the pack shift that would centre it.
  - Reliability weights live in the policy (`reliability_weights`, sum 1) and now include price
    stability from the listing history; owner-recorded field failure reports deduct a capped
    penalty (`failure_report_penalty`). Still no invented failure rates.
  - Motor heat: the allowed hover fraction is derated with ambient above 25 °C and, for reusable
    airframes, bounded by a first-order cumulative heat model next to the per-flight curve and the
    profile cap; the binding one is named on every result.
  - Every result carries `RunMeta` (run id, engine version, policy hash, catalogue hash, seed):
    the same request on the same catalogue and policy reproduces the same numbers. Builds carry
    their requirement and selection so `Engine.reevaluate` swaps parts without a search.
  - Alternatives always include the best build of the other layout and the cheapest feasible
    build when they exist; each says why it was not chosen.
  - The policy table carries a version and changelog and validates its defaults so a reloaded
    copy hashes identically; `catalog_data/policy/default.json` is at version 2 and a test fails
    when it drifts from the code defaults.
  - The database package `rotorforge_db/` (SQLAlchemy 2 async + Alembic, SQLite and Postgres)
    was pulled forward from M5 and built in the same round; the engine still imports nothing
    from it. Builds store the requirement and result JSON with the run id; the six reference
    aircraft live as requirement profiles under `catalog_data/profiles/`.
- 2026-10-10, 05–08 development round (owner-directed: physics validation, catalogue and
  ingestion, API, front end; plus the gated-sources groundwork at the owner's request):
  - **Admin edits live in the conservative profile.** `Policy.with_profile("conservative")`
    returns the live table unchanged (the stored `conservative` dict only documents the
    defaults); `standard` and `minimal` are deltas applied on top. Before this a PUT to the
    policy was silently undone on the next build.
  - **PHY-005 cold packs:** internal resistance × `(1 + ir_temp_coeff_per_c × (ir_reference_c − T))`
    below the reference (0.03 per °C below 25 °C). Denser cold air lowers hover power at the
    same time, so the test pins the lower landing voltage, not a shorter flight.
  - **PHY-006 motor-out check** for hexas when `motor_out_tolerance`: four of six rotors lift
    (one failed, its opposite idled for yaw) against `motor_out_twr` (1.2, user-adjustable
    1.0–3.0). A refusal on it ranks right after thrust. Policy at version 3 with 94 values.
  - **The access register is enforced in code** (`catalog_data/access_register.json`,
    `catalog/access.py`): `ingest url` refuses a host without a row, or with terms `unknown` or
    `prohibits_automation` and no recorded owner override, before any request leaves the
    machine. Thirteen hosts have rows with the date their terms were read; none is `unknown`.
  - **Candidate files carry their sources** (`{"sources": [...], "components": [...]}`); the
    bare list is still read. The first live promote had held every field as unsourced because
    the writer never stored the `Source`, which proved the gate and exposed the defect.
  - **First real sourced parts** (2026-10-10): KDE Direct KDE6213XF-108 (product page and
    performance sheet merged, 16 thrust tables) and T-Motor U8II Pro KV100 (store page, 3
    tables), both through the gate with the validator clean. Raw captures are git-ignored;
    candidates and the sourced records are committed with their provenance.
  - **PHY-002 passed on real data without tuning:** fallback model against 102 published points
    from the two publishers, median residual +6.3 % (pessimistic), p10 −0.3 %, p90 +13.2 %.
    All tables are 24–30 inch; the small-propeller leg waits on a gated source.
  - **Gated sources get their own document (18) and package** (`rotorforge_scrape/gated/`),
    per the owner's instruction: for every source behind a membership, API key, account or
    permission the register names the exact plan to buy (no invented prices; a price read on a
    page is quoted with its date), the environment variables, the owner's steps and the checklist
    items waiting; each fetcher is a placeholder that refuses with that list while closed. The
    GAT-007…013 boxes are the owner's and stay open until done; everything in docs 00–17 that
    needed a gate was moved there or struck with its reason, so no other box waits on the owner.
  - eCalc's sign-up conditions ("personal use only", "any misuse or extensive use will result in
    expiration of your membership without refund") rule out sweeping the whole database: the
    reader works from targeted lists at a human pace, and PHY-004 is two setups by hand.
  - **Items struck as duplicates or as the milestone itself:** CAT-014/015 (SCR-013/014/016),
    CAT-020 (M3 acceptance), API-010 (WSH-013), WEB-005 (LLM-010 in docs/09), WEB-013 (WSH-013);
    PHY-003 struck because no publisher prints cruise power with mass, speed and frontal area
    (KRC flight logs through the measured-data path are the honest substitute, M3).
- 2026-10-10, 09–13 development round (owner-directed: Mode 3, outputs, workshop, drone-side
  software and simulation, testing):
  - **Mode 3 has three providers.** `LLM_PROVIDER=anthropic|fake|off`. The real model is the
    Anthropic SDK with the key the owner sets (docs/18 GAT-008). `fake` is a rule-based stand-in
    that reads `field: value` text and drives the same eight tools through the same loop; it is
    not a language model, every reply says so, and it exists so the loop, the guardrails and the
    page are tested without a key. `off` answers 503 with the way to turn Mode 3 on.
  - **Numbers the model did not get from a tool or from the user are stripped** before the reply
    leaves the session (integers 0–10 pass as ordinals; a known number re-rounded or rescaled by
    1000 or 100 is not invention), and the turn says what was removed. An explanation whose
    numbers are not all in its input, or that is not 4–8 sentences, is replaced by the template.
  - **Margins are set by the model only in a turn where the user mentioned margins**; the tool
    refuses otherwise and the model must explain the profiles and ask. A refusal that passes
    under another profile is relayed as a question, never applied.
  - **Token usage is reported, cost only with configured prices** (`ROTORFORGE_LLM_PRICE_*`),
    otherwise "unpriced": no guessed price per token.
  - **Placement is the single source of truth** for the 3D scene, the drawings, the printed parts
    and the wire lengths (`outputs/placement.py`); the CG on the drawing is the engine's own.
  - **Manufacturer 3D models are an asset store with a licence per file** (`catalog_data/models/
    index.json`), never a scrape; the index refuses files outside the directory or not glTF.
  - **CadQuery is an optional kernel**: part specifications (dimensions with their sources, print
    settings) are pure Python; STEP/STL need the `cad` extra. The printed-bracket wall and the
    screw thread-engagement rules are policy values (v4); the workshop thresholds and margins are
    policy values (v5, 105 values).
  - **The build guide has nine sections**: the ninth names the software and the tests that must
    pass before the first flight (SIT-010).
  - **Tools are a component category** (`Category.TOOL`, `Tool` with a subtype; required specs by
    subtype); chargers stay in `CHARGER` because builds carry them. `budget_scope.workshop` adds
    the must-have equipment priced from the catalogue's tools to the budget check; the refusal
    names the workshop's share.
  - **Golden files are the approval step** for changed acceptance results (`--update-golden`);
    assertions are not edited to match a new number.
  - **The type check is a ratchet, not a fake green**: `scripts/typecheck.py` fails when mypy
    reports more errors on the engine than `.mypy-budget` (172 on 2026-10-10 with the pydantic plugin,
    which removes the spurious missing-field errors at `Policy()`); the budget only goes down. Disabling every error code to make mypy pass would have said nothing.
  - **Struck as boxes, kept as milestone acceptance:** WSH-003 (≥ 20 sourced tools) and TST-005
    (acceptance on the sourced catalogue) are catalogue population, like CAT-020.
  - Fixture additions (synthetic, never data): frame arm thickness and tube diameter, flight
    controller motor pins, 38 workshop tools with prices.
  - **What the simulator taught (docs/12, 2026-10-10):** ArduPilot refuses GUIDED arming without a position
    estimate, so a GPS-less aircraft arms in ALT_HOLD, climbs, then takes GUIDED; under optical-flow navigation
    EKF3 caps height at 0.7 × rangefinder range − 1 m and ground speed at (EK3_FLOW_MAX − 1) × height, which puts
    the autonomous reference build's 60 km/h cruise out of reach on flow alone with a 12 m lidar. The generated
    ArduPilot set now carries `WPNAV_SPEED`, `ANGLE_MAX` (80 % of the tilt the derated thrust can hold),
    `RNGFND1_MAX/MIN` from the chosen rangefinder and `FS_GCS_ENABLE 5` (land) for onboard autonomy; the guide
    states the flow ceilings against the build's cruise speed; the engine check that would refuse or flag the
    mismatch is the next engine round's (candidate ENG-139). The SITL hover-throttle agreement (+9 %) is a
    consistency check of the generated set against the build's own thrust model, not an independent validation.
- 2026-10-10, 14–18 + SOURCES development round (owner-directed: deployment, the acquisition layer, gated
  sources, the source register):
  - **The engine never opens the network.** `rotorforge_engine.catalog.ingest.fetch` keeps `ingest_capture`
    only; fetching (register → robots → pacing → conditional GET or browser → verbatim capture) is
    `rotorforge_scrape`, and the ingest CLI's `url` command points there after consulting the register.
  - **robots.txt is matched per RFC 9309** (longest rule wins, `Allow` wins ties, `*` and `$`), with our own
    matcher: Python's `urllib.robotparser` applies rules in file order and read Shopify's 2026
    `Allow: /`-first files as "everything allowed", `/checkout` included. Found on the first live run.
  - **A block is a stop on every route.** A host that answers the HTTP client with a CAPTCHA (ReadyMadeRC) or a
    403 (GetFPV's terms page) is not retried with the browser; it is recorded and handed to the owner.
  - **Store terms decide listing coverage, not engineering.** RaceDayQuads, NewBeeDrone and Rotor Riot
    prohibit spidering and scraping in their Shopify-template terms, Pyrodrone restricts its content to
    shopping use: all four are `prohibits_automation` rows, their adapters are built and gated, and the
    permission is the owner's email (docs/18 GAT-014). KDE Direct's own store (silent terms) is the live
    Shopify listing source until then; every other store's parts stay "unpriced" (rule 7).
  - **Units are never assumed.** A listing sells one unit unless its title or option text says otherwise;
    the designed per-category pack default ("props are usually sold in sets") was dropped as an invented number.
  - **Matching evidence** is exactly: GTIN or a known store SKU (1.00), brand + manufacturer part number
    (0.95), the part number in the title with the variant resolved (0.90) or not (0.85); a contradicting
    category, brand or variant KV excludes a candidate; attach at ≥ 0.85 with the runner-up below 0.85.
  - **Exchange rates come from the ECB daily file** (free, attribution recorded on the register row); a
    currency the file lacks leaves a listing unpriced in USD; a table older than five days is used and noted.
  - **The eCalc reader is built, its run is gated.** Ported from the Playwright sketch (deleted) to the
    browser interface; it refuses to run without a targeted list of manufacturers or motors (the membership's
    "extensive use" clause) and needs one headed login; the data read (CAT-013) waits on GAT-007.
  - **undetected-chromedriver is the browser, proven on Python 3.14** with `setuptools` (it imports
    `distutils`) on the snap Chromium 154; the browser profile must live under `~/snap/chromium/common/` on a
    snap machine. The block detector treats challenge-platform markers as blocks anywhere but the words
    "CAPTCHA" or "access denied" only in a title or on a near-empty page, after a Shopify product page that
    loads a reCAPTCHA script for its contact form was flagged as a block.
  - **Adapters are one module per publisher, built only after the terms are read**; a publisher whose terms
    are unknown or prohibiting gets a `placeholder` adapter with no seeds and the reason in its note, so the
    status report lists it and nothing fetches it. The registry consistency test ties every built adapter to
    a register row and every gated store to a refusal.
- 2026-10-10, after the owner saw the running app: **the service serves sourced parts or nothing.** The synthetic fixture is
  test data under `tests/fixtures/` and never reaches a page: the `ROTORFORGE_CATALOGUE` switch and the fixture fallback are
  gone, the service loads `catalog_data/sourced` (two motors today) or an empty catalogue, and the pages carry no
  catalogue status line at all (the state is `/health` and the documentation). The owner's words: the catalogue is either true or deleted, nothing is built
  on vibes. Engine-maintained flags (independent tests, source conflict, warranty, notes) are shown apart from the spec
  fields, not as fields without provenance. The Contractors page was removed. No em dashes anywhere in the user interface.
- 2026-10-10, the owner's review of the pages: **the user interface follows a design system** (docs/08 §8.2). Two themes from
  the owner's palettes, light (#464B71 ink, #118AB2 action, #7CD5C7 accent, #F2F2ED paper) as given, and dark derived from his
  (#35374B / #344955 / #50727B / #78A083 read as an unreadable green wash on review, so the dark theme is a deeper navy with
  near-white text and cyan actions), switched by a toggle and stored in the browser; Inter and JetBrains Mono from Google
  Fonts; Lucide SVG icons, never emojis or arrow glyphs; every user-visible string in sentence case and professional wording;
  no em dashes; a responsive header with a menu on small screens; colours only through the theme tokens. The Contractors page
  is gone and no page carries a catalogue status line.
- 2026-11-06, the owner on docs/18: **Tyto Robotics is not a source.** Its access is human-gated (a free account plus an
  email for permission, because its terms are silent on automated reading) and its data is user-uploaded, so the legitimacy
  of a row cannot be established. Nothing depended on it: SCR-016 closed without it, CAT-015 was struck, PHY-002 was
  validated on manufacturer tables. The registry entry, the placeholder module, the register row and the `TYTO_USER` /
  `TYTO_PASSWORD` variables are removed; docs/18 §18.3.5 keeps the record. The components-database shopping list is two
  accounts: the Anthropic console and eCalc.
- 2026-11-06, the owner's corrections of docs/18: **a silent site is not a permission gate.** docs/17 §17.3 never required
  asking a publisher whose terms are silent; the permission emails written into docs/18 for Tyto and miniquadtestbench were
  Rotorforge's own invention and are struck. `silent` means: read at the robots pacing inside the daily budget, nobody is
  asked (§17.3 now says so). miniquadtestbench is therefore an ungated free placeholder whose reader is ordinary work
  (SCR-038). **Nothing asks for a retired API:** the `amazon_paapi` registry entry (PA-API 5, retired by Amazon) and its
  three variables are removed; Keepa is the Amazon listing route. The gated registry holds four keys: `anthropic_api` and
  `ecalc` for the components database, `keepa` and `aliexpress` for prices.
