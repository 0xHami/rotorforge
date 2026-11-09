# tests/fixtures/ingest/uiuc: a subset of the UIUC Propeller Database archive

Real data as test input for PHY-010 (`tests/test_uiuc_sweep.py`). Every file comes from `UIUC-propDB.zip`
(`https://m-selig.ae.illinois.edu/props/download/UIUC-propDB.zip`), fetched once on 2026-11-07 through the acquisition
layer's `HttpFetcher` (register row `m-selig.ae.illinois.edu`, terms silent; robots.txt 404; 90,906,721 bytes,
`Last-Modified` Mon, 27 Jun 2022 21:31:48 GMT, sha256 `089b66db10391b9a3ad53aac1b95fa63d24bb7130f0dc1e6a4e7d971c5645995`),
saved verbatim under `catalog_data/raw/m-selig.ae.illinois.edu/` and extracted beside it under `propDB/`. The layout
mirrors the archive's `UIUC-propDB/` folder. Cite as: J.B. Brandt, R.W. Deters, G.K. Ananda, O.D. Dantsker, and M.S. Selig
(2026-11-07), UIUC Propeller Database, Vols 1-4, University of Illinois at Urbana-Champaign, retrieved from
https://m-selig.ae.illinois.edu/props/propDB.html. The test holds the sha256 and the line counts stated here, and where the
capture is at hand (`RAW_DIR`) it checks every file here against its member of the zip.

| File | Copied | What it is for |
|---|---|---|
| `volume-1/data/apccf_7.8x6_static_2825cm.txt`, `volume-1/data/apcsp_7x6_static_2930cm.txt` | whole, verbatim | 6 to 8 in: name and page agree (APC Carbon Fiber, Sport) |
| `volume-1/data/apcsf_8x3.8_static_2777rd.txt` | whole, verbatim (byte-identical to `tests_scrape/fixtures/m-selig.ae.illinois.edu/`) | 8 to 10 in; the CAT-030 test's ct0 0.1030 and cp0 0.0439 |
| `volume-1/data/magf_10x6_static_pg0728.txt` | whole, verbatim | in the archive, but volume 1 prints "Static" without a link for this propeller: left out |
| `volume-2/data/cfnq_45t1_static_1320rd.txt` | whole, verbatim | under 4 in: the name prints no size; the page's "Tractor (1.85 in)" sits above "Specimen 1" |
| `volume-2/data/mi_3.2x2.2_static_0519rd.txt` | whole, verbatim | under 4 in; blade count from the page's series line "2-Blade" |
| `volume-2/data/kpf_96x70_static_0382rd.txt` | whole, verbatim | under 4 in: the page states "96 mm X 70 mm", the name prints the millimetres |
| `volume-2/data/gwsdd_5x4.3_static_0493rd.txt`, `volume-2/data/gwsdd_5x4.3_spec2_static_0420rd.txt` | whole, verbatim | 4 to 6 in: two specimens of one propeller (two files, one key) |
| `volume-2/data/da4022_5x3.75_3b_static_0690md.txt` | whole, verbatim | 4 to 6 in; three blades from the name's "3b" and the page's "(3 blade)" |
| `volume-3/data/ancf_9x4_static_0889od.txt` | whole, verbatim | 8 to 10 in (Aero-Naut CAM folding) |
| `volume-3/data/ancf_125x6_static_0924od.txt` | whole, verbatim | 10 in and over: the page states "12.5 x 6", the name drops the decimal point |
| `volume-4/data/apce_14x85_static_1014od.txt` | whole, verbatim | 10 in and over: "14 x 8.5" on the page; two blades from the volume 4 introduction ("2-bladed") |
| `volume-N/propDB-volume-N.html` (N = 1 to 4) | excerpt: whole lines in page order, nothing added or edited: the `<h2>` title and the introduction up to the first brand anchor, then for each file above its brand heading, the series and size lines the page walker reads for it, and its Data line (volume 1: 78 of 935 lines; 2: 79 of 614; 3: 64 of 375; 4: 45 of 221) | the size and blade statements `uiuc_dat.page_files` and `page_blades` read |
