# tests/fixtures/ecalc: eCalc xcopterCalc results for the PHY-004 cross-check

Each `<key>.json` is one calculation made on 2026-11-07 on the logged-in xcopterCalc (https://www.ecalc.ch/xcoptercalc.php) behind
the owner's private-use membership, headless in the acquisition layer's UC session, read between 18:02:54 and 18:21:55 UTC and at least 17 s apart (the `read_at` stamps), through
`rotorforge_scrape.gated.ecalc.run_calculation`. Numbers only: the screenshots stay under `catalog_data/raw/ecalc/calc_2026-11-07/`
(git-ignored). Licence private_use, derivation read_calculator: the files serve the engine's validation and never enter the
catalogue.

| Field | What it holds |
|---|---|
| `setup` | what was asked: eCalc's motor, propeller type, cell type and controller labels, propeller size, cells, weight and weight mode, elevation, temperature, QNH, charge state, maximum discharge, purpose |
| `inputs` | what eCalc held in its input fields when it calculated, by section: the database values it filled in (motor KV, Io and its voltage, Rm, mass, limit; cell capacity, resistance, voltage, C ratings, mass; controller current, resistance, mass; propeller PConst and TConst) and our entries as it kept them |
| `inputs_raw` | the same fields as raw strings by eCalc element name |
| `results` | every result span (`out<X>`) with eCalc's label, the value as printed, the unit as printed and the parsed number (None for a dash) |
| `date`, `read_at`, `source`, `alerts`, `notes` | when, from where, under which licence, and the page's dialogs |

`inspect_kde2306xf-2050_gemfan-5.1x4.6x3_6s-1600.json` is the run's first calculation, made to verify the selectors; it is a real
calculation through the same code and is kept with the others.

`published/tmotor_u8ii_pro_kv100_page.json` is a copy of `catalog_data/candidates/tmotor_u8ii_pro_kv100_page.json` (the T-Motor store
page of the U8II Pro KV100 read 2026-10-10, its thrust tables with their source): the published table the engine takes on the
`s28_u8iipro-100_*` setups, pinned here so a later crawl does not move the test. The coefficient setups (`s08*apcsf*`) take the UIUC
static file `tests_scrape/fixtures/m-selig.ae.illinois.edu/apcsf_8x3.8_static_2777rd.txt`.

`controllers/ecalc_controller_classes_2026-11-07.json` is xcopterCalc's controller dropdown (`inEType`, 321 entries) read in one
headless session on 2026-11-07 through `rotorforge_scrape.gated.ecalc.read_controller_types`: the fifteen generic classes "max 10A" to
"max 300A" with the continuous and maximum current, resistance (`inERi`) and mass the calculator filled in; `settled` marks the rows
read after the page had filled them (the note in the file says which, and which values the saved calculations give instead). The
policy's `esc_resistance_by_class` (PHY-012) takes its values from the settled rows and from `inputs.esc` of the calculations above.

The comparison is `rotorforge_engine.calculator_check.calculator_residuals`; its report is
`catalog_data/reports/validation_ecalc_2026-11-07.json`, written by `python -m rotorforge_scrape.gated.ecalc_check report` from these
files, `published/`, the UIUC file and the committed accuracy cell `tests_scrape/fixtures/ecalc.ch/xcoptercalc_accuracy_2026-11-07_excerpt.html`
(nothing git-ignored); `tests/test_ecalc_check.py` recomputes it from the same files.

The `purpose` of the `s05ref_*`, `s05alt_*` and `s07ref_*` setups cites mission profiles 02 and 03; those profiles state a propeller
size and a mission, no motor, pack or weight, so these are class setups at those sizes with parts, packs and weights chosen for the
run, not engine builds of the profiles (the report's `profile` block on each row says what the profile fixes).
