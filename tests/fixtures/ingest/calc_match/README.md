# tests/fixtures/ingest/calc_match: excerpts of real candidates files

Records and the sources they cite, copied verbatim on 2026-11-07 from the candidates files of the acquisition runs in
`catalog_data/candidates/`; no value is edited. The `excerpt` key of each file names its origin and its records. A record a
test changes is built inside the test and marked constructed. `tests/test_calc_match.py` matches these records;
`tests_scrape/test_ecalc_port.py` takes the eCalc reader's targets from the manufacturer files; the `test_data_fixes.py` files
of `tests/`, `tests_scrape/`, `tests_db/` and `tests_api/` promote them (CAT-038, CAT-041, DAT-028), `kde.json` under the
name of the run's file it was copied from.

| File | Copied from | Read | Records | What it is for |
|---|---|---|---|---|
| `ecalc_motors.json` | `ecalc_motors_2026-11-07.json` | 2026-11-07, `gated/ecalc.read_motor_records` on the logged-in calculator, derivation `read_calculator`, licence `private_use` | 16 eCalc motors: KDE2315XF-885, KDE2315XF-965, KDE2306XF-2050, KDE2306XF-2550, KDE7215XF-135, KDE4012XF-400; XING X1303-5000KV, XING X2205-2300KV, XING Camo X2207-1800KV, XING X2207-1800KV, XING X1404-7000KV, XING Camo X2208; Antigravity MN2806-400, MN2806-650, 5008-340; EMAX BL2210-25 | the calculator side: exact part numbers, KV, size and series disagreements, no candidate; BL2210-25 is the record the saved field strings of `tests_scrape/fixtures/ecalc.ch/` read back to |
| `ecalc_batteries.json` | `ecalc_batteries_2026-11-07.json` | the same session, `read_battery_records` | the Samsung INR18650-20S cell type | a calculator record that is no motor |
| `kde.json` | `kde_20261107T142616.json` | 2026-11-07, the `kde` adapter (`products.json` and the product pages), derivation `parsed_html` | KDE2315XF-885, KDE2306XF-2050, KDE7215XF-135, KDE3520XF-400, KDE500XF-1350-G3, KDE600XF-530-G3 | exact part numbers, KDE's "2,050" and "1,350" KV read as 2.05 and 1.35, the conflict flag, Io without its voltage, the reader's targets against eCalc's saved KDE labels |
| `iflight.json` | `iflight_20261107T142618.json` | 2026-11-07, the `iflight` adapter, derivation `parsed_html` | XING 1303, XING 2205, XING2 2205, XING E PRO 2207 | the KV in a field, two catalogue motors on one key, series words; the interphase resistance the normaliser leaves unmapped (CAT-033) |
| `tmotor.json` | `tmotor_u8ii_pro_kv100_page.json` | 2026-10-10, the T-Motor store page through the engine's ingest, derivation `parsed_html` | U8II Pro KV100 | a series code without a stator; the only T-Motor motor held |
