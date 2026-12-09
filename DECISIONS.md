# Rotorforge decisions register

The rules the system is built to. Decided with the owner; change a decision here first, then the code.

## 1. Product and scope

- Rotorforge = drone parts picker + workshop parts picker. Component ids are `RF-<CAT>-<hash>`; nothing
  carries the contractor's `KRC-` ids.
- Layouts: quad and hexa. No coaxial search: the engine upgrades components to meet the lift and, if
  nothing in quad or hexa can do it, says so and stops.
- No caps on anything: not propeller size, voltage, mass, payload, range or battery. The only limits are
  physics and the catalogue.
- Off-the-shelf everything. FDM and CNC parts exist only as an option for in-house builders. Integrated
  powertrains (motor + ESC + prop sold as one unit) are one component.
- US market: USD, pre-tax prices, shipping estimated. The only store criterion is "ships to the US".
  No origin filters. No regulatory layer (Remote ID and similar are optional catalogue components).
- Private use for now; tiers, pricing and access control are out of scope.

## 2. Control systems and missions

- Five control systems: `radio_fpv` (training), `gps_autopilot` (an ArduPilot or PX4 autopilot that
  holds position and flies waypoints on GPS, supervised over a radio link), `fibre_human`,
  `fibre_ai_ground` (same aircraft, different ground kit), `autonomous_onboard` (GPS-denied). The AI ground station is the owner's
  custom equipment (a robot holds the handset) and is not modelled: an AI-ground build carries the
  fibre aircraft and the handset, picks no ground computer, input bridge or monitor, and is never
  refused for one. The ground station is not modelled beyond what pairs with the aircraft: goggles or
  a monitor are picked when the catalogue holds one that shows the aircraft's video; when none does,
  the build carries the aircraft, names the video system the pilot's display must show (UNVERIFIED),
  and is never refused for it. GPS is an optional component on every control system but
  `gps_autopilot`, which requires one. Return-to-home is optional.
- `gps_autopilot` carries a GPS, a receiver and its handset, and a flight controller that does not list
  Betaflight or INAV alone. Its video is optional: a closed link's air unit that takes a camera carries it,
  else a transmitter, camera and goggles are fitted when the catalogue pairs them; `video_system: none`
  leaves it out. Its radio links are proved at the farthest point as on `radio_fpv`. A release is fitted
  when the cargo is left at the far end (`return_empty`).
- Fibre carries data only; the aircraft flies on its own battery. The spool is aircraft mass that pays
  out in flight (mass and CG move). RF backup link for fibre break. A fibre kit is spool + airborne
  transceiver + ground unit; its video and control interfaces are compatibility fields.
- Payload = cargo only. Spool, compute, cameras, release servo and lights are aircraft mass, itemised.
- Mission equipment the catalogue does not hold (a gimbal camera, a laser scanner, a light, a sprayer's
  tank and pump) is the user's figure: `equipment_kg` and `equipment_w`. It is aircraft mass that is never
  released, itemised as stated in the request, its draw counted in the pack power; its supply is
  UNVERIFIED, since no record states its input range.
- Cargo: mass required; dimensions optional (bay, landing-gear height, CG when given).
- Range: round trip by default, one way for fibre. `return_empty` (off by default) flies the return leg
  without the cargo. Reserve at landing defaults to 10 %, user-adjustable; the landing cell voltage it
  implies is shown.
- A fibre spool covers the larger of the fibre length asked and the farthest point (`range_km`); with no
  spool that long the longest is proved and fails, naming both distances. A fibre build's range is the
  lower of its energy range and its spool, and the result names which governs. With no fibre length
  asked, the feasibility envelope is bounded by the catalogue's longest spool, never an assumed one.
- Motor-out tolerance is a requirement field; when set it forces hexa, the matching firmware and the
  motor-out thrust check (four of six rotors against `motor_out_twr`).
- Environment: temperature and operating altitude are inputs (defaults 25 °C, sea level). Ceiling
  comes from the thrust margin at density altitude; a datasheet altitude limit is respected. Cold
  packs: internal resistance rises below the reference temperature by the policy coefficient.
- Weather resistance is a flag; sub-250 g is a toggle; autonomy applies at every size.
- A tethered aircraft flies on ground power. `tether_m` (the height the tether reaches), `tether_g_per_m`
  (the cable's mass per metre) and `tether_power_w` (the continuous power the tether delivers at the
  aircraft) are the request's figures for a system the catalogue does not hold, as mission equipment is;
  the tether's airborne unit is part of `equipment_kg`. The aircraft lifts the whole cable at full height.
  Its hover must fit inside `tether_power_fraction` (0.8) of the tether's power, the rest left for gusts
  and climb; then the flight time is the ground supply's, and an endurance asked is met on ground power.
  The pack is the reserve: it must hover `tether_reserve_min` (3 min), the time to come down and land when
  the ground power fails. The cable's drag in wind is UNVERIFIED (the request states no diameter), and so
  is the airborne unit's output to the pack. A fibre aircraft takes no tether, and a tethered one reaches
  no farther than its tether.
- Cruise speed defaults to the range-optimal speed when left blank (policy `optimise_cruise_speed`);
  the class default is the fallback and the result names the origin.
- Firmware: Betaflight for training; ArduPilot (PX4 when the controller runs only PX4) for cargo, the
  GPS autopilot and autonomy. Parameter sets are generated for each; SITL tests the drone-side software.

## 3. Margins

- Every margin is a policy value with a meaning; the defaults live in `catalog_data/policy/default.json`
  and a test fails when the file drifts from the code.
- Margins are defaults, not limits. Every build runs under a profile (`conservative`, the defaults;
  `standard`; `minimal` for expendable one-way missions, test platforms and cost-driven designs) and the
  user may override any user-adjustable value inside its range. A thrust-to-weight floor below 1.15 is
  refused. The physics never changes with a profile; only the reserve of authority does. Every result
  records the margins it ran under; a build with non-default margins says so first; a refusal names the
  less conservative profile under which the request passes, if any.
- Margins follow the design lifetime and the mission profile (`design_life_flights`, `pack_reused`,
  `hover_share`, `precision_landing`, `gust_ms`). A single-flight airframe keeps only the per-flight
  thermal limit, drops the cumulative-life cap and the ESC life headroom, and defaults the landing reserve
  to the single-flight value when the pack is not reused. A transit mission (small hover share, no
  precision landing) is held to the take-off floor instead of the gusty-hover floor. Every mission is
  checked for cruise authority: derated max thrust against the thrust needed at cruise airspeed plus gust.
  Motor heat is derated with ambient above the rating reference and, for reusable airframes, bounded by a
  cumulative heat model; the binding limit is named. Derived values and their origin are on the result.
- A request may state the thrust-to-weight the aircraft is flown for (`thrust_to_weight`): its static
  thrust at full throttle, all rotors, over its take-off weight, as published, before the derate. It is a
  requirement, not a margin, so it has no upper limit: a racer asks 12. The thrust floor of the build is
  the greater of the wind's floor and this figure times the derate, also on a transit mission; every
  check, the confidence and the search read that floor. A figure no combination reaches is refused on
  thrust-to-weight with the highest figure any combination reaches and the build that reaches it.
- Admin edits live in the conservative profile: `standard` and `minimal` are deltas on the live table.
- Search breadth is policy, never a hidden cap (`search_beam_per_class`, `search_batteries_per_cells`;
  0 = exhaustive). A candidate budget passed by a caller is reported when it bites.
- Confidence: Monte Carlo over provenance-graded inputs with correlated thrust and power. Flag below
  60 %, refuse below 40 % (profile values). The English explanation is written from the numeric
  breakdown, never the reverse.
- Refusal constraint priority: thrust, pack power, cruise authority, range, endurance, budget; a joint
  `payload_and_range` refusal when the cargo can be lifted but not the energy for the mission.
- Tip Mach and centre of gravity are WARN proofs, never FAIL; the CG proof states the pack shift that
  centres it. Rail overload is a WARN naming the regulator to add; the engine adds a regulator component
  for a load the pack and the board rails cannot feed.
- Pack discharge: the continuous rating against hover draw with margin; the burst rating against the
  thrust the mission demands; full throttle above burst is a WARN. Pack mass is limited to the policy
  fraction of all-up mass; a frame's take-off rating is estimated from the wheelbase when unstated.

## 4. Three modes, one engine

- Mode 1: profiles load saved requirement sets. Mode 2: fields recomputed live as the user types, with
  structured refusals. Mode 3: a language model reads the requirement schema, asks for what is missing,
  fills every field, relays the engine's feasibility and refusals verbatim, and may revise fields. It
  never computes, never picks a part, never touches engine code or policy.
- All three use one `RequirementSet` schema and one engine entry; `feasibility()` on partial input
  serves Modes 2 and 3.
- Mode 3 providers: `anthropic` (the model, with the owner's key), `fake` (a rule-based stand-in that
  drives the same tools and says it is not a language model), `off` (503 with the way to turn it on).
  Numbers the model did not get from a tool or the user are stripped from its reply and reported. The
  model sets margins only in a turn where the user asked for them; a refusal that passes under another
  profile is relayed as a question, never applied. Token usage is reported; cost only with configured
  prices.
- Design generation keeps the same boundary. A language model proposes requests and nothing else: a
  name, a purpose and mission fields, written from the library's designs and a seeded random draw (two
  parent designs, a scale, a twist). It sets no margin, budget, objective or quantity, sees no part and
  writes no figure of a result. The engine builds every proposal like any other request, at the
  confidence the library's profiles ask. A proposal equal to a request the library already answers is
  dropped, one the schema refuses is recorded as invalid, and one the engine refuses is recorded with
  its numbers and kept out of the library. The `fake` provider runs the same loop on a rule-based
  stand-in that scales a parent's request and says in every record that it is no language model.

## 5. Objectives, budget, outputs

- Default objective best reliable parts; alternative cheap parts (minimum landed cost above a
  reliability floor). Budget is a hard constraint over the scopes the user includes (aircraft, ground
  kit, workshop); infeasible means say so, show the cheapest price and what to relax. A missing price is
  never $0: priced parts above the budget refuse it; within it, with a part in scope that has no price,
  the budget check is unverified and the build names the parts it could not price. A cost bucket whose
  parts have no price at all has no cost (null). The cheap objective ranks a build with an aircraft part
  without a price after every fully priced one, and such a build earns no cost credit under the reliable
  objective.
- The aircraft is sized to the mission. Under the best-reliable objective the score carries a mass term,
  weighted 0.30 beside reliability 0.45, confidence 0.20, cost 0.15 and the margin over the mission 0.10.
  The lightest candidate that flies the mission with every margin and the confidence asked sets the size:
  aircraft up to 1.5 times its take-off mass are one size and keep the whole term, so reliability,
  confidence, cost and margin alone decide between them; a heavier one keeps 1.5 times the lightest mass
  over its own (three times the lightest mass keeps half). A light on a show drone is never answered with
  a heavy-lift airframe. The why-not of a heavier alternative names both masses.
- Reliability is computed per component, never brand tiers: completeness of the manufacturer's data,
  independent tests, store ratings and review volume, warranty and support, sourcing depth, price
  stability from the listing history; recorded field failure reports deduct a capped penalty. No
  invented failure rates.
- Three BOM buckets: aircraft, pilot or ground-station kit, fleet. Batch: N aircraft; the workshop is
  sized from variables (default one technician, off-the-shelf tools). The contractor's workshop list is
  seed data only; tools are a component category with required specs by subtype.
- Spares: battery count from the sortie schedule and charge time; props as consumables at a user-set
  rate; everything else 0 unless the user sets it.
- Every output is buildable without us: BOM with listings, wiring list and diagram, placement and CG
  drawing, 3D view with every component labelled, firmware parameters, build guide (nine sections,
  including software and simulation), printed parts the catalogue does not sell (CadQuery, optional
  kernel), drone-side software with unit tests and SITL, confidence with explanation.
- Placement is the single source of truth for the scene, the drawings, the printed parts and the wire
  lengths; the CG on the drawing is the engine's own. Manufacturer 3D models are an asset store with a
  licence per file, never a scrape.
- Alternatives always include the best build of the other layout and the cheapest feasible build when
  they exist, each with why it was not chosen. Every result carries run metadata (run id, engine
  version, policy hash, catalogue hash, seed) and reproduces exactly; a build carries its requirement
  and selection so a part can be swapped and re-evaluated without a search.
- A design is a request and the aircraft the engine built for it. The library (`catalog_data/designs/`)
  keeps a build only at the confidence its request asks, with no failed proof, every requirement check
  met, every service output and the workshop list made, and a mass table that adds up, with the cargo, to
  the take-off mass. Every seeded profile (the six reference aircraft and the 21 foundational types) and
  every generated request asks a confidence of 0.90, the bar a contractor's build is held to, through
  `confidence_refuse_below` in its margin overrides, so the engine refuses anything below it.
- Every design record names what computed it (engine version, policy version and hash, catalogue hash,
  seed, run id) and who verified it. Verifications are a list kept in order. A verifier who ran the
  engine and checked its result records the engine's own confidence; one who built and flew the aircraft
  adds an entry with the confidence they stand behind and what they measured. No entry is rewritten or
  removed, and the verification in force is the latest. A generated design also names the model that
  proposed its request and the designs it was drawn from.
- A reference or type design carries a description a person wrote: what the drone is, what it is for and
  how its build answers its request, in plain paragraphs. It quotes only what its record states and never
  a price, which moves with its listing. A recomputation keeps it only while the record states the same
  aircraft, prices and listings aside; otherwise the description is dropped and `verify` names it, so a
  description never describes an aircraft its record no longer holds. The pages show it with the design.
- `catalog_data/designs/profiles.json` states what the engine answers to each seeded profile on the
  sourced catalogue: the build with its confidence, or the refusal with its numbers, and who checked it.
  The picker shows it beside the profile and says when the request, the catalogue or the policy has
  changed since.
- No choice rests on the Monte Carlo sample. Every request and every candidate draws the same confidence
  samples, from one policy seed (`monte_carlo_seed`, recorded in the run metadata), so a field no aircraft
  figure reads never changes the aircraft. Candidates whose scores lie within the confidence term's
  sampling error of the top score (`score_tie_z` standard errors of the difference, 1.96 for a two-sided
  95 % interval, each pass fraction's variance at least that of one sample in n) are a near tie, ranked
  by the margins of the checks both carry that measure what the aircraft can do (thrust-to-weight, climb,
  cruise authority, endurance and range, motor thermal, throttle headroom at hover; never the pack's
  share of the mass, which dead mass raises, nor a compatibility proof's rating margin), the smallest first and the larger leading, then the lighter take-off
  mass, then the lower aircraft cost. The result names the tie: the build's warning lists the candidates
  and scores, and each tied alternative's why-not names the deciding check with both figures.

## 6. Data and sources

- Two layers: one authoritative spec record per component with per-field provenance; any number of
  store listings attached by component id. Store pages are the listing layer only, never specs.
- Reliable source = the manufacturer's own documentation, or a professional database that publishes
  real specified or measured data (eCalc under private use). Not reliable: reseller copies, forums,
  video, memory, conversation, the contractor's files (migrated as unsourced candidates and re-sourced
  field by field).
- A part's mass is its weight as delivered: with its own cables, leads and connectors where the page
  states that weight (T-Motor's 'Weight Including Cables', KDE's '42 g with Wires/Bullets'), else the
  weight the page states for the part. A weight without its cables or with its packing is no part's
  mass; it stays beside the record, named. The policy's hardware mass covers wiring added to the parts,
  never a part's own leads. A calculator mass equal to any weight the page states is no conflict.
- No figure a build counts is zero because no record states it. Every part that flies states its mass to be
  sourced (an ESC its `mass_g`, a propeller its `mass_g` or `mass_g_each`); power is not required, since most
  controllers, receivers and cameras print none. A load that states no draw carries an UNVERIFIED power proof
  naming it, and the pack power counts only the policy's small-avionics overhead for it. A motor that states no
  current rating carries an unverified thermal check that the Monte Carlo does not sample. The wiring and
  hardware mass takes the current the leads are sized for: the rating current, else the ESC's continuous rating.
- A propeller's mass is the mass of one propeller as it flies. A blade's weight is none: KDE's 'Weight: 10.1 g/blade'
  weighs one blade of a propeller that mounts on an adapter sold apart; such a propeller is held for its mass until
  the page states it. T-Motor weighs one piece under 'Weight(Single Blade)' and 'Average Single Blade Weight': on a
  propeller its page calls one piece ('T-MOTOR Series: 2blades-integrated', 'Type: One-Piece Straight Propeller') that
  piece is the propeller and the line is its mass (its one-piece HEP-L 28 in page prints the same 59 g as 'Single
  Propeller Weight'); on a separated or folding propeller it is one blade of two, and the propeller is held.
- A T-Motor propeller's size is its page's 'Model No.' line where that prints one ('21*6.3(533.4*160mm)').
- A field holds the page's statement of what the field means: a controller's `motor_outputs` counts the
  outputs the page names for motors (its '8 motor outputs' beside '9x PWM outputs (8 motor, 1 LED)'), never
  an LED or servo output beside them; a total the page does not split is read as stated; two different
  totals with no split between them file none, with both statements kept.
- A count the maker states in words is a stated figure, read only when the page prints no number for it:
  an ESC named 'N-in-1' (any spelling) has N channels and a 'Single ESC' one; a frame its maker calls a
  quad or quadcopter has 4 arms, a hexa or hexacopter 6; an X8, octo or coaxial frame is neither. A
  printed count wins; a printed count the name contradicts files none. The field quotes the words.
- A count that follows from a printed count by a fact of the part is computed, with the line quoted: an
  ESC whose page prints three motor cables ('Motor Cable: Silicone wire-deep orange-16AWG-65MM*3PCS',
  T-Motor's ALPHA series) drives one motor, the three phases of one brushless motor; an ESC whose page
  prints one control lead of three wires ('ESC Control Lead: 22 AWG, 3-Wire JR (W-R-B)', KDE's UAS
  series) takes one throttle signal and drives one motor. A page that prints no count and no such line
  files none (T-Motor's V and THUNDER series), and the part is held.
- An ESC's supply window is the voltage range its page states ('Support Voltage(12S): 18-50.4V' is
  `input_v_min` 18 and `input_v_max` 50.4), and the cell count the same line names is its cells ('(12S)'
  the most; '18~60V (6~14S)' and '12~24S' the fewest and the most). A top voltage below the line's own
  cell count at 4.2 V a cell ('Support Voltage(24S): 40-100V', 100.8 V) is not filed: the two statements
  disagree. The pack's voltage from empty to full charge must lie inside a stated window ('Pack voltage
  to ESC'), and the search plans no ESC whose stated window the pack crosses.
- APC's own classification gives its propellers' blades: a propeller in its '3 Bladed' or '4 Bladed'
  category, named '-3' or '-4', has that many; one in neither, with no blade mark, has two (APC files
  every multi-blade propeller there). A category and a name that disagree give none.
- A propeller's pack size is no flight figure: a page that states none leaves it unstated, the part is
  served, the parts list counts propellers and that line stays unpriced (a listing's price is per pack).
  T-Motor prints the pieces a pair in the page's heading ('P21*6.3 Prop-2PCS/PAIR'): two pieces of a
  propeller the page calls one piece are two propellers, four pieces of a separated two-blade one are
  two as well; any other count of one-piece propellers is no pair and files none.
- A maker's page of another maker's part is a reseller copy (a CNHL page of a Hobbywing ESC), and a
  firmware project is no board's maker: either part is held at promote with the reason.
- Extraction is automated from any format (HTML, PDF, image, `.dat`, calculator UI). Every field
  records source, derivation and date; every source carries a licence flag (`private_use` /
  `commercial_ok`) so a public Rotorforge can exclude what it must.
- No human verification step. Automated validation: schema and unit checks, physical plausibility,
  cross-source agreement, each stated field's printed text found in its saved capture and read again to
  the same value, the category named by the part's own page, one record per part. A part that fails the
  evidence, category or duplicate check is held at promote with the reason; a conflict keeps a part out
  of "best reliable" until the data resolves it. Plausibility ranges warn and never hold a part; only a
  physics bound or a unit mix-up is an error. Two sources conflict only when their figures disagree at
  the precision they are printed to (the spans the figures stand for share no point).
- Calibration comes from independent benches; the thrust-stand import format exists for KRC's own data.
- Tyto Robotics is not a source: human-gated access and user-uploaded data.
- The service serves `catalog_data/sourced` or nothing. The synthetic fixture is test data and never
  reaches a page. No page carries a catalogue status line; the state is `/health`.

## 7. Acquisition

- Order of access: official API, structured endpoint (sitemap, Shopify `products.json`, WooCommerce
  Store API, JSON-LD), plain HTTP, then the browser. A block on one route is a stop, not a reason to try
  the next.
- The browser is undetected-chromedriver on real Chrome with a persistent profile. Playwright is for UI
  tests only. Amazon is never read with a browser.
- Paid sources are fine and flagged: a membership, a conditioned account, a paid API or paid data is
  marked on the register row and in `Source.cost`; an unflagged cost is a defect. KRC pays for
  reliability; money never buys a worse source.
- robots.txt is honoured with RFC 9309 matching (longest rule wins, `Allow` wins ties); an exception is
  the owner's recorded override on the row.
- Terms are read, not guessed. `prohibits_automation`: API or paid route, or a recorded owner override.
  `unknown`: no bulk fetch until read. `silent` or `permits`: read at the robots pacing inside the daily
  budget; nobody is asked. A gate exists only when the publisher demands money, a key or a reviewed
  registration; nothing targets a retired API.
- Polite by construction: one request at a time per host, jittered delays, conditional GETs, a daily
  page budget per host, a night window, backoff on 429 and 503. A 403, CAPTCHA or JavaScript challenge
  stops the host and is flagged; no CAPTCHA services; no proxy pools unless the owner decides and flags
  the cost.
- Every fetched body is saved verbatim under `catalog_data/raw/` with its hash, URL, time and headers;
  parsers run on captures, so a parser fix never needs a refetch. The engine never opens the network.
- Adapters are one module per publisher, written only after the terms are read; a publisher whose terms
  are unknown or prohibiting gets a placeholder with no seeds and the reason in its note. Store terms
  decide listing coverage, not engineering.
- Matching never guesses: GTIN or a known store SKU (1.00), brand + MPN (0.95), MPN in the title with
  the variant resolved (0.90) or not (0.85); a contradicting category, brand or variant KV excludes;
  attach at ≥ 0.85 with the runner-up below 0.85, except that a GTIN or SKU match is never made
  ambiguous by a part named only in the title, nor a part number the store itself states by a part whose
  shorter code the title holds only as the start of that number ('B14X10E' in the listing of
  'B14X10E-T'). A maker's own store that names no brand sells the maker's parts (APC's store: every
  listing is APC's). A store SKU names a part only when it equals the MPN, and
  an MPN counts in a title only as a whole code, never inside a longer code or number; a size printed
  with a star or a times sign is the size ('G26*8.5' names G26X8.5). No fuzzy titles, no LLM matching.
- A part read from a product page of a store is sold on that page. Another page of that store that
  names it sells another product (a combo with the motor, a stack with the flight controller, the
  separated blades of the same size) and attaches to nothing. The page's one listing attaches to the
  one part read from it, whatever its title prints (1.00); a page that printed several parts or several
  offers is matched by its words as any other.
- A listing its page no longer gives is withdrawn: when a page is read again and the listing is not
  matched to the part again, the row leaves the latest file and the catalogue, with its history. A
  price that was another product's is not kept as a record.
- Units are never assumed: a listing sells one unit unless its title or option text states a count. A
  size ('24.5" x 8.1') and a part bundled with the listing are no count, and 'N pcs/pair' is one pair,
  whatever the pieces that make it ('4PCS/Pair' of separated blades). A propeller listing counts the
  part's packs: no count, or the pack's own count, is one pack; another count that is no whole number of
  packs leaves the listing unpriced.
- A price may be read from a store page already saved: it is dated by its capture, and only stores whose
  saved pages show they sell to the US are read this way: a store shipping from the US, or one whose every
  page states its international shipping or is its United States storefront.
- Exchange rates come from the ECB daily file; a currency it lacks leaves a listing unpriced.
- The eCalc reader works from targeted lists at a human pace (the membership forbids extensive use) and
  logs in headless with the credentials in `.env`: no browser window appears (owner's instruction).
- No test opens the network; acquisition is tested on saved pages.

## 8. Stack and service

- Python 3.12+, numpy and scipy; `rotorforge_engine` has no web, database or LLM dependency. FastAPI
  (async) with a WebSocket for Mode 2; SQLAlchemy 2 async + Alembic on SQLite and Postgres, both
  tested; Pydantic v2 schemas shared by the API, the engine and the Mode 3 tools. Server-rendered pages
  with Vue 3 islands, Tailwind, Vite; not a SPA. Docker Compose; pytest for everything, Playwright for
  the pages.
- Golden files are the approval step for a changed acceptance result; assertions are not edited to
  match a new number. The type check is a ratchet against `.mypy-budget`, never a faked green.
- The user interface follows the design system in `docs/SERVICE.md`: the owner's light palette, a dark
  theme of neutral near-black surfaces (no navy or green wash), Geist and Geist Mono from Google Fonts,
  Lucide icons, sentence case with no forced capitals (labels, table headers and badges included), no
  em dashes, colours only through theme tokens. A page shows labels, never engine identifiers.
- Acceptance: the six reference aircraft (3, 5 and 7 inch trainers; fibre human; fibre AI; autonomous),
  the contractor's requests and the refusals, as `tests/test_acceptance.py` encodes them.

## 9. Facts recorded so they are not surprises

- A pack is one battery, or identical batteries in series, in parallel or both. Batteries in series add
  their cells: two 6S batteries are a 12S string, with twice the voltage, resistance and mass and the same
  capacity and current rating; batteries in parallel add their capacity. For a cell count the catalogue
  holds no single battery of, the search builds the string from the fewest identical batteries that make
  it, at most `search_series_max` (4) in one string: three 8S or four 6S make 24S, five 2S make no 10S. A string is one catalogue battery, repeated: every battery is counted in the parts list and the
  mass, each is charged on its own on a charger for its own cells, the wiring names the series links and
  the firmware reads the string's cells.
- Separate ESCs meet the pack on a power distribution board where the catalogue holds one rated for the
  pack's cells and the build's currents. Where it holds none that carries them, the ESC runs are spliced
  to the pack leads in a harness the workshop builds, as on a quad with one ESC per arm: the build names
  it, the board the catalogue could not rate stays out of the parts, and the wiring list sizes every run.
  The wiring list names what the build carries: a board, a harness, or the pads of one ESC board.
- A 4-in-1 ESC drives four motors; a hexa needs six ESC channels and a flight controller with at least
  six motor outputs.
- Without GPS a failsafe cannot return home: on fibre break the aircraft goes to the RF backup link;
  if that is gone too it lands where it is.
- Heavy lift wants LiPo or semi-solid packs; Li-ion wins on endurance, not on current.
- Manufacturer peak thrust is a bench number; the policy derate makes a 3-inch trainer and a 21-inch
  cargo platform comparable.
- Under optical-flow navigation ArduPilot caps height at 0.7 × rangefinder range − 1 m and ground speed
  at (EK3_FLOW_MAX − 1) × height; a GPS-less aircraft arms in ALT_HOLD, climbs, then takes GUIDED. The
  autopilot needs its own link-loss failsafe when the companion is the ground station.
