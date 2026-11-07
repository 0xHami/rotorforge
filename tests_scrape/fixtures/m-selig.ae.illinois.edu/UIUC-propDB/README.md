# tests_scrape/fixtures/m-selig.ae.illinois.edu/UIUC-propDB: UIUC sizes from the volume page (CAT-039)

Real data as test input for `tests_scrape/test_uiuc_sizes.py`. Every file is a member of `UIUC-propDB.zip`
(`https://m-selig.ae.illinois.edu/props/download/UIUC-propDB.zip`), the capture of 2026-11-07 saved verbatim as
`catalog_data/raw/m-selig.ae.illinois.edu/089b66db10391b9a3ad53aac1b95fa63d24bb7130f0dc1e6a4e7d971c5645995.zip` (90,906,721
bytes; the name is its sha256, checked before copying). Nothing was fetched for these files. The layout mirrors the archive's
`UIUC-propDB/` folder; the test builds its zip from these files and from the PHY-010 subset under `tests/fixtures/ingest/uiuc/`
(the volume 1 excerpt and thirteen data files), and serves the same files to the uiuc adapter through a fake session. Cite as:
J.B. Brandt, R.W. Deters, G.K. Ananda, O.D. Dantsker, and M.S. Selig (2026-11-07), UIUC Propeller Database, Vols 1-4,
University of Illinois at Urbana-Champaign, Department of Aerospace Engineering, retrieved from
https://m-selig.ae.illinois.edu/props/propDB.html.

| File | Copied | What it is for |
|---|---|---|
| `volume-2/propDB-volume-2.html` | excerpt, whole lines in page order, CRLF kept, nothing added or edited: every line above the first brand heading, then for each of eleven static files its brand heading, the series and size lines the page walker reads for it and its Data line (146 of 614 lines, 10,321 of 79,024 bytes) | the five millimetre names (`kpf_96x70`, `ef_130x70`, `pl_100x80`, `pl_57x20`, `vp_140x45`); the Crazyflie "Tractor (1.85 in)" line, a diameter without a pitch; DA4022 5 X 3.75 with three and four blades; the GWS 5 X 4.3 specimens; the Micro Invent "2-Blade" line |
| `volume-3/propDB-volume-3.html` | excerpt by the same rule (126 of 375 lines, 8,117 of 43,372 bytes) | the five Aero-Naut names without the decimal point (`ancf_125x6`, `ancf_125x75`, `ancf_125x9`, `ancf_12x65`, `ancf_13x65`) and `ancf_9x4`, whose name agrees |
| `volume-4/propDB-volume-4.html` | excerpt by the same rule (101 of 221 lines, 4,672 of 20,636 bytes) | `apce_13x65` and `apce_14x85` without the decimal point; the introduction's "2-bladed" statement |
| `volume-2/data/ef_130x70_static_0350rd.txt`, `pl_100x80_static_0581rd.txt`, `pl_57x20_static_0531rd.txt`, `vp_140x45_static_0590rd.txt`, `da4022_5x3.75_4b_static_0684rd.txt` | whole, verbatim (552, 707, 614, 645 and 614 bytes, CRLF) | static files of four millimetre names and of the four-bladed DA4022 |
| `volume-3/data/ancf_125x75_static_0914od.txt`, `ancf_125x9_static_0905od.txt`, `ancf_12x65_static_0806od.txt`, `ancf_13x65_static_0570od.txt` | whole, verbatim (442 bytes each) | static files of four names without the decimal point |
| `volume-4/data/apce_13x65_static_0537od.txt` | whole, verbatim (442 bytes) | the static file of `apce_13x65` |

The excerpts were cut by a script that kept, for each chosen file, exactly the lines `uiuc_dat.page_files` reads for it and
checked that every link the excerpt carries reads the same brand, series and size line as on the whole page, and that
`page_blades` reads the same introduction.
