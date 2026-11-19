# tests/fixtures/evidence: saved inputs for the evidence bundle (OUT-023)

`tests/test_evidence.py` reads these files. The simulator report is a real SITL run of a build on the synthetic fixture catalogue,
so the build and the figures it carries are synthetic like that catalogue. The other saved inputs the tests read are main's own:
the eCalc calculations in `tests/fixtures/ecalc/` and their report in `catalog_data/reports/` (PHY-004), the UIUC sweep in
`catalog_data/reports/`, and the inputs of the propulsion residual report (the PHY-002 tables in `tests/fixtures/ingest/`, the
miniquadtestbench pages in `tests_scrape/fixtures/miniquadtestbench.com/`), each with its README line where it lives.

| File | What it holds | Origin |
|---|---|---|
| `sitl/report_04_fibre_hexa.json` | the `SitlReport` of `rotorforge_sitl/harness/runner.py` as `report.to_dict()` writes it | flown 2026-11-08 on a KRC machine with `run_mission` and the harness CLI's defaults (hover 60 s, cruise 30 s, a pack of 3 minutes of hover current, speed-up 10), image `rotorforge-sitl:latest`, ArduCopter 4.7.1: the build of `catalog_data/profiles/04-fibre-human-pilot-3-kg-10-km.json` on the synthetic fixture catalogue with `catalog_data/policy/default.json`; the run passed every assertion and landed on the battery failsafe |
| `sitl/build_04_fibre_hexa.json` | the Build that mission flew, as `Build.model_dump(mode="json")` (run `a63f3b8bff86`; the engine's build of profile 04 today has the same parts and frame model under a newer run id) | the same run |
