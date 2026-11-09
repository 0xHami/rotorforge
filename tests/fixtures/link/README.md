# tests/fixtures/link: the link-budget reference and the synthetic radio-link parts (PHY-014)

`tests/test_link_range.py` reads both files. The PDF is a real document, saved verbatim; the Python module is synthetic
test data and nothing in it may be copied into `catalog_data/`.

| File | Origin | Read | What it is for |
|---|---|---|---|
| `campbellsci_link-budget_3RF-F.pdf` | Campbell Scientific, Inc., application note 3RF-F, "The Link Budget and Fade Margin" (dated 9/16, copyright 2016), `https://s.campbellsci.com/documents/us/technical-papers/link-budget.pdf` | 2026-11-07 19:04 UTC, one plain GET with the Rotorforge user agent (curl): HTTP 200, `application/pdf`, 869,816 bytes, `Last-Modified: Wed, 19 Oct 2022 16:01:11 GMT`, sha256 `5605641c138040661cca125d7f253d437ee096cfba597a94584ac1a7e43e8eaf`. The robots.txt and the terms of use of `s.campbellsci.com` were not read before that GET and are not read yet: the host's row in `catalog_data/access_register.json` (terms `unknown`) refuses any further fetch from it until both are read | the source of the `link_fade_margin_db` default (section 8: "a minimum fade margin of 20 to 30 dB" for a highly reliable, mission critical link, a minimum to design for, so the override has no ceiling; a margin under 10 dB calls for every possible option to improve it) and of the free-space loss check (equation 5-5 and its worked example, 107.2 dB at 32.2 km and 170 MHz); the test reads its text with pdfplumber |
| `synthetic_link_parts.py` | SYNTHETIC: generated records, not real parts, figures or sources | n/a | VTXs, goggles, receivers and radio handsets with round link figures, so every budget in the test works out by hand; `link_catalogue()` puts them into the synthetic catalogue in place of its own parts of those categories |
