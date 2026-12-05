# Sources

Rotorforge needs data for three things: the specs of every part (from the makers' own sites), prices (from stores)
and checking its physics (from reference databases). This page lists what it has, what it still needs, what would
only be nice to have, and what each takes.

## What Rotorforge has

| Source | Gives Rotorforge |
|---|---|
| 21 makers' sites (table below) | the specs of the 1,543 parts builds use |
| Anthropic API, key set | the Mode 3 chat, the written explanations, spec tables published only as pictures |
| eCalc, membership held | motor figures some makers do not print; a second opinion on the physics |
| UIUC propeller data, miniquadtestbench, APC performance data | checks of the propeller and motor physics |
| Betaflight, ArduPilot and PX4 board lists | flight controller ports and outputs |
| ECB exchange rates | conversion of prices quoted in another currency |
| Prices from KDE Direct, APC, CNHL (its US warehouse), Lumenier, T-Motor and iFlight | prices for 1,062 of those parts, read from the store pages saved 7 to 21 November 2026; 972 of them were in stock when read |

| Maker | Parts | Maker | Parts |
|---|---|---|---|
| APC | 716 propellers | RadioLink | 18 receivers, flight controllers, radios |
| HQProp | 260 propellers | Benewake | 16 rangefinders |
| T-Motor | 92 motors, 44 propellers, 6 ESCs | ISDT | 12 chargers |
| CNHL | 102 batteries | SIYI | 9 cameras, radios, flight controllers |
| Lumenier | 60 antennas, fibre kits, ESCs, batteries, motors, flight controllers | SpeedyBee | 9 flight controllers, ESCs, motors |
| iFlight | 56 batteries, motors, flight controllers, propellers | RunCam | 8 cameras |
| KDE Direct | 36 motors, 11 ESCs | Matek | 6 regulators, GPS, flight controller, PDB |
| Team BlackSheep | 41 antennas, VTX, radios, propellers and more | Tarot | 4 cargo releases, 1 frame |
| EMAX | 21 propellers, motors | CubePilot | 5 radios, receivers, GPS |
| Happymodel | 5 motors, ESC | Jumper | 3 radios |
| Orqa | 2 goggles, flight controller | | |

## What Rotorforge still needs

| Need | Why | What it takes |
|---|---|---|
| Prices from HQProp's and Team BlackSheep's own stores, and T-Motor's price for each KV option | 481 parts still have no price: HQProp's 260 propellers, Team BlackSheep's 39 parts, and 57 T-Motor motors whose page prints one price for several KV options (the store answers each option's own price when it is picked, and that answer is not saved). | HQProp and Team BlackSheep: their saved pages say nothing about shipping to the US, so each store's shipping policy page is read first, then its prices, on the KRC machine. T-Motor: the option's price request, read on the KRC machine. |
| Fresh prices | Today's prices are as old as the saved pages (7 to 21 November 2026), and 90 listed parts were out of stock then. | You run the price job on the KRC machine and install its nightly timer. |
| The mass of 57 propellers and 3 ESCs | Their pages state no weight, so builds leave them out: 31 HQProp, 15 KDE Direct, 8 EMAX, 2 iFlight and 1 T-Motor propellers, Lumenier's Siege 100A and TBS's Lucid 6S and 8S ESCs. KDE's pages weigh one blade, not the propeller, and so do T-Motor's pages of separated and folding propellers. | KDE: code that adds the blade adapter KDE sells apart to the blades, from the adapter's own page. The others: the makers' pages print none, so each maker's datasheet is needed. |
| Thrust figures for propellers under 4 in and for 5 in racing propellers | The micro whoop and the sub-250 g pocket FPV cannot be built: no propeller under 4.1 in carries coefficients, no motor table is measured on one, and no motor that small states the propellers it takes. The 5-inch racer asks 12 times its weight in thrust and the catalogue reaches 9.46: APC's two-blade 5.1x4.5E is the only 5 in propeller with a thrust figure, and no racing three-blade has one. iFlight prints the test reports of its small motors (XING NANO 0803, XING 1303, XING2 1404) as pictures on their pages; EMAX's 1S batteries state their cells and capacity only in the title and no weight. | The pictures are fetched on the KRC machine and read through the Anthropic API, paid per picture, once the picture route passes its validation (CAT-012); the iFlight reader needs code to name them. The batteries need a maker's page that states their figures. |
| An ESC above 125 A that states the motors it drives | The agricultural sprayer stops at 89.8 % confidence and the heavy-lift hexacopter at 13.7 kg of cargo: the largest ESC served carries 125 A continuous (KDE's UAS125UVC), so no pair drawing more than 100 A at full throttle is planned. T-Motor's THUNDER 300A 24S (150 A continuous, 14 to 24S) is held: its page prints no motor count and no line one follows from. Its FLAME 180A carries 90 A continuous. | T-Motor's manual for the THUNDER series, saved on the KRC machine. |
| Pack sizes for APC's propellers | APC's 716 priced propellers state no pack size, so their price shows in the catalogue but cannot count in a build's cost. | Code: read the pack size where APC's pages state it. |
| An onboard computer: NVIDIA Jetson or Raspberry Pi 5 | The autonomous drone cannot be built without one. | NVIDIA's terms forbid reading or copying its site, so it needs NVIDIA's written permission. For Raspberry Pi, you read raspberrypi.com's terms in a browser and, if they allow it, save the Raspberry Pi 5 product brief; filing a hand-saved document still needs code. |
| Two global-shutter cameras: Arducam or the Raspberry Pi camera | The autonomous drone needs them. | Arducam blocks every program from its site, so it needs Arducam's permission; or use the Raspberry Pi camera, as above. |
| An optical-flow sensor | The autonomous drone needs one. | No maker of a current sensor is known yet (Matek's only one is discontinued): someone has to find one. |

## Nice to have

| Source | Adds | What it takes |
|---|---|---|
| Amazon prices | prices for parts the makers' stores do not sell | A Keepa account and its API plan (49 euro a month), the key in `.env`; Amazon forbids scraping and its own product API needs referral sales. Then code for the Amazon reader. |
| AliExpress prices | the same | A free affiliate registration and app at AliExpress (approval takes one to three business days), the keys in `.env`. Then code for the AliExpress reader. |
| RaceDayQuads, NewBeeDrone, Rotor Riot and Pyrodrone prices | prices from the large US FPV shops | Their terms forbid automated reading: you email each for written permission. The readers exist. |
| GetFPV and ReadyMadeRC prices | the same | GetFPV's terms cannot be read by a program: you read them in a browser. ReadyMadeRC shows a CAPTCHA: you email them. |
| Holybro and FlySky | flight controllers, GPS, radios, receivers | The readers are built but have never run on this machine: you run them on the KRC machine. |
| Hobbywing, SunnySky, MAD Components, BrotherHobby, GEPRC, Grepow, Tattu, Diatone, Foxeer, Caddx and Walksnail, BETAFPV, RadioMaster, Flywoo, ToolkitRC, Skyzone, FrSky, HDZero | more motors, ESCs, frames, packs, cameras, video, radios and chargers to choose from | Their terms forbid automated reading, or their site blocks programs: you email each for written permission. |
| DJI, Gemfan, Foxtech, Axisflying | the same | You read their terms in a browser and record whether they allow it: a program cannot open DJI's, Gemfan's or Foxtech's, and Axisflying's copying clause needs a person's reading. |
| DALPROP | propellers | Its old domain is parked: you find its current website. |
| Mejzlik, Gens Ace, GNB, Auline, Ovonic, Molicel, Samsung SDI, LG, EVE, Murata, Skywalker, UnitedUAV, NCZOBOE, Radxa, e-con, Intel RealSense | more propellers, packs, cells, frames, computers and cameras | Code: a reader for each; none is started. |

## Accounts and keys

Keys go in `.env` on the KRC machine, never in the repository. Prices read 2026-11-06.

| Account | For | Have it | Cost | How to get it | Variables |
|---|---|---|---|---|---|
| Anthropic API | Mode 3, explanations, spec tables as pictures | yes | Claude Sonnet 5.5: $2 per million input tokens, $10 per million output | an organisation with billing at console.anthropic.com | `ANTHROPIC_API_KEY` |
| eCalc | motor figures, a second opinion on the physics | yes | $11.49 for 12 months | the xcopterCalc membership at ecalc.ch | `ECALC_USER`, `ECALC_PASSWORD` |
| Keepa | Amazon prices | no | 49 euro a month for 20 tokens per minute, from third-party readings; check on keepa.com before buying | an account and the API plan at keepa.com | `KEEPA_API_KEY` |
| AliExpress | AliExpress prices | no | free | an affiliate registration at portals.aliexpress.com and an app at open.aliexpress.com | `ALIEXPRESS_APP_KEY`, `ALIEXPRESS_APP_SECRET`, `ALIEXPRESS_TRACKING_ID` |

## Rules

- Only a maker's own documentation or a professional database counts as a spec source. Stores only give prices.
  Resellers' spec copies, forums and videos are not sources.
- Every site's terms and robots.txt are recorded in `catalog_data/access_register.json` and checked before every
  request. A site that blocks Rotorforge is left alone until its owner allows it; no proxies, no CAPTCHA services.
- eCalc's figures are for private use and are left out of any public version of Rotorforge.
- Software taken, not data: the prebuilt ArduCopter SITL binary and ArduPilot's SITL parameter files (GPL-3.0, in
  the simulator image only), and Betaflight target files as test fixtures (GPL-3.0).
