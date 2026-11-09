# tests/fixtures/fm_pitch: propeller families of one diameter, at 10 in and at 4 in, from the UIUC Propeller Database

Real data as test input for PHY-011 (`tests/test_fm_pitch.py`): the fallback figure of merit by diameter and pitch ratio. Every
file comes from `UIUC-propDB.zip` (`https://m-selig.ae.illinois.edu/props/download/UIUC-propDB.zip`), fetched once on 2026-11-07
through the acquisition layer's `HttpFetcher` (register row `m-selig.ae.illinois.edu`, terms silent; robots.txt 404; 90,906,721
bytes, sha256 `089b66db10391b9a3ad53aac1b95fa63d24bb7130f0dc1e6a4e7d971c5645995`) and saved verbatim under
`catalog_data/raw/m-selig.ae.illinois.edu/`. The files were read out of that zip capture, not out of an extracted copy; the
layout mirrors the archive's `UIUC-propDB/` folder. Cite as: J.B. Brandt, R.W. Deters, G.K. Ananda, O.D. Dantsker, and M.S.
Selig (2026-11-07), UIUC Propeller Database, Vols 1-4, University of Illinois at Urbana-Champaign, retrieved from
https://m-selig.ae.illinois.edu/props/propDB.html.

Within a family only the pitch differs, so the diameter table gives each member the same figure of merit (0.60 at 10 in, 0.45 at
4 in); between the families, the same pitch ratio at two sizes. The factors named below are the policy's at version 7 (the 7 in
row holds above 7 in; 4 in lies between the 3 and 7 in rows).

| File | Copied | What it is for |
|---|---|---|
| `volume-1/data/apcsp_10x4_static_2644rd.txt` | whole, verbatim | APC Sport 10 x 4, pitch ratio 0.4: the 7 in row's anchor node (1.00) |
| `volume-1/data/apcsp_10x8_static_pg0794.txt` | whole, verbatim | APC Sport 10 x 8, pitch ratio 0.8: a node of the 7 in row (0.84) |
| `volume-1/data/apcsp_10x10_static_2665rd.txt` | whole, verbatim | APC Sport 10 x 10, pitch ratio 1.0: a node of the 7 in row (0.54) |
| `volume-3/data/ancf_10x4_static_0273od.txt` | whole, verbatim | Aero-naut Carbon Electric 10 x 4, pitch ratio 0.4 |
| `volume-3/data/ancf_10x8_static_0762od.txt` | whole, verbatim | Aero-naut Carbon Electric 10 x 8, pitch ratio 0.8 |
| `volume-3/data/ancf_10x12_static_0754od.txt` | whole, verbatim | Aero-naut Carbon Electric 10 x 12, pitch ratio 1.2: the 7 in row's last node (0.43) |
| `volume-2/data/gwsdd_4x2.5_static_0374rd.txt` | whole, verbatim | GWS Direct Drive 4 x 2.5, pitch ratio 0.625: a small propeller above the diameter table (factor 1.21) |
| `volume-2/data/gwsdd_4x4_static_0437rd.txt` | whole, verbatim | GWS Direct Drive 4 x 4, pitch ratio 1.0: at 4 in the figure of merit holds where the 10 in ones fall (0.90 against 0.54) |
| `volume-1/propDB-volume-1.html` | excerpt: whole lines in page order, nothing added or edited (lines 52, 137, 215, 292, 296, 312, 316, 322 and 326 of the page: the `<h2>` title, the APC heading, the Sport series line, and each file's size line and Data line) | the sizes `uiuc_dat.page_files` and `static_size` confirm |
| `volume-2/propDB-volume-2.html` | excerpt: whole lines in page order, nothing added or edited (lines 52, 356, 358, 396, 400, 402 and 406 of the page's 614: the `<h2>` title, the GWS heading, the Direct Drive series line, and each file's size line and Data line) | the same for volume 2 |
| `volume-3/propDB-volume-3.html` | excerpt: whole lines in page order, nothing added or edited (lines 52, 113, 115, 142, 146, 166, 170, 172 and 176: the `<h2>` title, the Aeronaut heading, the Carbon Electric series line, and each file's size line and Data line) | the same for volume 3 |
