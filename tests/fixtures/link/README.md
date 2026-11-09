# tests/fixtures/link: the synthetic radio-link parts (PHY-014)

`tests/test_link_range.py` reads the module here. It is synthetic test data and nothing in it may be copied into
`catalog_data/`. The passages of Campbell Scientific application note 3RF-F the test reads (equation 5-5 and its worked
example, 107.2 dB at 32.2 km and 170 MHz, for the free-space loss check; section 8's "minimum fade margin of 20 to 30 dB"
for a highly reliable, mission critical link, a minimum to design for, so the override has no ceiling, and its call to
improve a margin under 10 dB, for the `link_fade_margin_db` default and the minimal profile) are the excerpt
`tests_scrape/fixtures/s.campbellsci.com/link-budget_excerpt.txt` (README there).

| File | Origin | Read | What it is for |
|---|---|---|---|
| `synthetic_link_parts.py` | SYNTHETIC: generated records, not real parts, figures or sources | n/a | VTXs, goggles, receivers and radio handsets with round link figures, so every budget in the test works out by hand; `link_catalogue()` puts them into the synthetic catalogue in place of its own parts of those categories |
