# Where the data lives — source register for the catalogue

Reliable (DECISIONS.md §5): the manufacturer's own documentation, or a professional
database (paid or free) that publishes real specified or measured data. Everything
else is not a source. Each entry notes the format the publisher actually uses, so the
right extractor is picked, and the licence flag the records must carry.

Status column: `verified` = fetched and parsed on a KRC machine; `planned` = adapter
written against the documented format, not yet run against the live site (the build
sandbox has no access to these sites).

## Manufacturers (publisher_class = manufacturer)

| Publisher | Categories | What they publish | Format | Extractor | Licence flag | Status |
|---|---|---|---|---|---|---|
| T-Motor (store.tmotor.com) | motors 13–40", integrated powertrains, props, ESCs | spec table, thrust tables per prop/voltage, some test-report downloads, outline drawings | HTML spec table; thrust tables as images or PDF/XLSX test reports | html_tables, pdf_tables, image_table | commercial_ok (facts) | planned |
| Hobbywing (hobbywing.com) | X-series powertrains, XRotor motors/ESCs | datasheets and manuals with thrust tables | PDF (text) | pdf_tables | commercial_ok | planned |
| KDE Direct (kdedirect.com) | heavy-lift motors, ESCs, props | performance data per motor/prop | PDF, HTML | pdf_tables, html_tables | commercial_ok | planned |
| iFlight (shop.iflight.com) | 3–10" motors, frames, stacks, Li-ion packs | spec table, thrust test table | HTML table; often an image | html_tables, image_table | commercial_ok | planned |
| GEPRC (geprc.com) | motors, frames, stacks | spec table, thrust chart | HTML; images | html_tables, image_table | commercial_ok | planned |
| BrotherHobby, Emax, Axisflying, Flywoo, BetaFPV | small motors | spec table + thrust image | HTML; images | html_tables, image_table | commercial_ok | planned |
| HQProp, Gemfan | propellers 2–10" | size, pitch, blades, mass, hub type | HTML | html_tables | commercial_ok | planned |
| APC Propellers (apcprop.com) | propellers 4–27" | computed performance per prop: PER3_*.dat (Ct, Cp vs J per RPM) | plain text .dat | apc_dat | commercial_ok (check their terms page) | planned |
| Mejzlik, T-Motor P/G series | large CF props | size, mass; thrust via the motor tables | HTML/PDF | html_tables | commercial_ok | planned |
| Tattu / Grepow, Gens Ace | LiPo, semi-solid packs | datasheets: capacity, C, mass, dims, connector, cycle life | PDF, HTML | pdf_tables, html_tables | commercial_ok | planned |
| GNB, CNHL, Auline, Ovonic | packs | spec table | HTML | html_tables | commercial_ok | planned |
| Molicel, Samsung SDI, LG, EVE, Sony/Murata | Li-ion cells (for packs built from known cells) | cell datasheets: capacity, IR, discharge curves, mass | PDF | pdf_tables | commercial_ok | planned |
| Holybro (docs.holybro.com) | Pixhawk-class FCs, GPS, power modules, X500/X650 frames | full docs: ports, UARTs, dimensions, mass, pinouts, STEP files | HTML docs, PDF | html_tables | commercial_ok | planned |
| CubePilot (docs.cubepilot.org) | Cube FCs, carriers | docs | HTML | html_tables | commercial_ok | planned |
| Matek (mateksys.com) | FCs, PDBs, GPS, optical flow, rangefinders | detailed spec pages with pinouts | HTML | html_tables | commercial_ok | planned |
| SpeedyBee, Diatone | stacks | spec table, manual PDF | HTML, PDF | html_tables, pdf_tables | commercial_ok | planned |
| Foxeer, Caddx, RunCam | cameras, VTX, antennas | spec table | HTML | html_tables | commercial_ok | planned |
| RadioMaster, TBS, HappyModel, BetaFPV | receivers, radios | spec table | HTML | html_tables | commercial_ok | planned |
| DJI, Walksnail (Caddx), HDZero (Divimath) | digital video units, goggles | spec pages | HTML | html_tables | commercial_ok | planned |
| Lumenier / GetFPV house brand | fibre-optic FPV kits (first choice per DECISIONS) | product page, manual | HTML, PDF | html_tables, pdf_tables | commercial_ok | planned |
| Skywalker, UnitedUAV, NCZOBOE | fibre kits | product page | HTML (thin) | html_tables | commercial_ok | planned |
| NVIDIA (developer.nvidia.com) | Jetson modules and dev kits | datasheets: power modes, mass, interfaces | PDF, HTML | pdf_tables, html_tables | commercial_ok | planned |
| Raspberry Pi, Radxa | companion computers | docs | HTML | html_tables | commercial_ok | planned |
| Benewake, Arducam, e-con, Intel RealSense | rangefinders, cameras, depth | datasheets | PDF, HTML | pdf_tables, html_tables | commercial_ok | planned |
| Tarot, Foxtech | heavy-lift frames | spec pages, manuals | HTML, PDF | html_tables | commercial_ok | planned |

## Professional databases (publisher_class = professional_database)

| Publisher | What | Format | Extractor | Licence flag | Status |
|---|---|---|---|---|---|
| eCalc (ecalc.ch) — xcopterCalc motor database, "over 15'000 predefined components" | motor KV, no-load current, resistance, mass, limits; battery data | calculator UI only, no export, no API | ecalc_playwright (Playwright, under a membership) | **private_use** — "The private use is granted without restrictions. The copyright applies." Commercial use needs a contract. Content may not be copied to other websites or servers. | planned |
| Tyto Robotics database (database.tytorobotics.com) | thrust-stand tests: 121 motors, 191 props, 55 ESCs, 1,518 propulsion systems (as of 2026-10-08), user-uploaded | browse/filter web pages | html_tables (site adapter) | check their terms of service | planned |
| miniquadtestbench.com (Ryan Harrell) | standardised bench tests of mini-quad motors/ESCs, data logged at 4 ms | HTML results pages, data explorer | html_tables (site adapter) | copyright notice only; ask before bulk use | planned |
| UIUC Propeller Data Site (m-selig.ae.illinois.edu/props) | wind-tunnel propeller data (Ct, Cp vs J) | text files | apc_dat-style parser | academic, cite | planned |
| APC performance data | computed Ct/Cp for every APC prop (also listed above) | .dat | apc_dat | commercial_ok (check terms) | planned |

## Firmware projects (publisher_class = firmware_project)

| Publisher | What | Format | Extractor | Status |
|---|---|---|---|---|
| Betaflight unified targets (github.com/betaflight/unified-targets) | per-board resources: motor outputs, UARTs, gyro, baro, OSD | config text files | planned adapter (parse `resource` lines) | planned |
| ArduPilot hardware docs (ardupilot.org/copter/docs/common-autopilots.html + hwdef) | supported autopilots, UARTs, outputs, IMUs | HTML, hwdef.dat | planned adapter | planned |
| PX4 autopilot hardware list (docs.px4.io) | same for PX4 | HTML | planned adapter | planned |

## Not sources

Reseller spec copies (e.g. racedayquads.com text), forums, Reddit, YouTube, anything off the
publisher's domain, the contractor's files, our memories. Store pages are the **listing**
layer only (price, stock, shipping, rating), never the spec layer.

## Listing layer (stores that ship to the US)

GetFPV, RaceDayQuads, Pyrodrone, ReadyMadeRC, NewBeeDrone, Rotor Riot, Amazon (Product
Advertising API where possible), AliExpress (labelled), manufacturer direct stores,
Foxtech, KDE Direct, Holybro direct. Ratings and review counts feed the reliability index.
Scrapers are KRC's; the ingestion format is `schema/listings.py:Listing`.
