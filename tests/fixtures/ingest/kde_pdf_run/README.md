# tests/fixtures/ingest/kde_pdf_run: the KDE PDF run of 2026-11-09 beside the older reads of its documents

Records and the sources of their captures, copied verbatim from the committed candidates file of the KDE PDF run
(`catalog_data/candidates/kde_20261109T041129.json`, 196 records, written by the acquisition jobs on 2026-11-09, which state
no `written_at`: the timestamp in the name dates the file); no value is edited and the file keeps its name, so the promote
dates it as it dates the original. `tests/test_data_fixes.py` runs the file promote over it beside the KDE6213XF-108 reads in
`../promote/` (CAT-041); `tests_db/test_data_fixes.py` uploads its KDE2306XF-2050 schematic record, a document of that part that
states no value, to the database promote, and the tests of an unchanged re-fetch file their constructed read of the
KDE6213XF-108 sheet under this file's name (CAT-041).

| File | Copied from | Records | What it is for |
|---|---|---|---|
| `kde_20261109T041129.json` | `kde_20261109T041129.json`, records 48, 83 and 84 of 196 and the three sources their captures name; the `excerpt` key names them | KDE6213XF-108 (RF-MOT-934037FA) as read from its performance PDF under `…/KDE6213-108kV.pdf?v=1751908581` (16 thrust tables); KDE2306XF-2050 and KDE2304XF-2350 as read from KDE's 23XX mount schematic under two version tokens (`?13073639823042012899`, `?1547044455070272938`), linked from the two product pages; both schematic records state no value | the PDF read again under the URL its page now links, with the same bytes (sha256 `0e2a7968…`) as the hand-made read of 2026-10-10 that cites the bare URL (`../promote/kde_6213xf_108_KDE6213-108kV.json`): two capture URLs, two documents, so both stand and merge and the part keeps 16 tables, not 32; one shared PDF (sha256 `62bfd094…`) filed once for each part that links it, which is why a document is its capture URL and not its bytes |
