# Reference requests for the fixture tests

The six reference aircraft as plain missions, without the confidence the service's profiles ask (`catalog_data/profiles/0*.json`
ask 0.90 through `confidence_refuse_below`). The synthetic fixture catalogue is not the sourced one and does not reach that bar on
the fibre aircraft, and the tests that build these six on the fixture prove other things: the evidence bundle
(`tests/test_evidence.py`) and the pages (`tests_web`, whose test server seeds its profiles from here). The service's own profiles
are proven on `catalog_data/sourced` by `tests/test_foundational_types.py`.

| File | Request |
|---|---|
| `01-3-inch-trainer.json` | radio FPV, 3 in, calm |
| `02-5-inch-trainer-cheapest.json` | radio FPV, 5 in, calm, cheapest |
| `03-7-inch-long-range-10-km.json` | radio FPV, 7 in, calm, 10 km |
| `04-fibre-human-pilot-3-kg-10-km.json` | fibre, human pilot, 3 kg, 10 km, moderate wind |
| `05-fibre-ai-ground-station-3-kg-10-km.json` | fibre, AI ground station, 3 kg, 10 km, moderate wind |
| `06-autonomous-no-payload-1-km-15-min.json` | onboard autonomy, no payload, 1 km, 15 min, moderate wind |
| `v1-trainer-asking-90.json` | the 3 in trainer asking a confidence of 0.90, which the fixture reaches: a verified build for the design library's tests |
| `v2-fibre-asking-90.json` | the fibre aircraft asking a confidence of 0.90, which the fixture does not reach: a verified refusal |

`tests/fixtures/design_library.py` builds the two `v*` profiles on the fixture catalogue into a design library in a temporary
directory, for the API and page tests; no file of it is ever written under `catalog_data/`.
