# tests/fixtures/avionics_links: synthetic avionics parts (ENG-140, ENG-141, ENG-142)

`tests/test_avionics_links.py` reads this module. It is synthetic test data and nothing in it may be copied into `catalog_data/`.

| File | Origin | Read | What it is for |
|---|---|---|---|
| `synthetic_avionics_parts.py` | SYNTHETIC: generated records, not real parts, figures or sources | n/a | receivers and video transmitters a stack carries on its board (`board()` puts them on the synthetic 20x20 stack, each sourced field by field, and may change the board's UART count), among them an HDZero transmitter with the HDZero camera and goggles that complete it; a CAN GPS, a UART and CAN GPS and a GPS without an interface, and `controller()`, a synthetic flight controller with a stated CAN or UART count; a closed-link handset listed under the open handsets' price; `catalogue_with()`, the synthetic catalogue with parts put in or dropped |

The closed-link cases also read real saved pages through their adapters, never copied here: the SIYI MK32, HM30 and R1M spec pages
(`tests_scrape/fixtures/siyi.biz/`) and CubePilot's Herelink overview (`tests_scrape/fixtures/docs.cubepilot.org/`); their origin and
read dates are in `tests_scrape/fixtures/README.md`.
