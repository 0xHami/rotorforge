"""SYNTHETIC avionics parts for the avionics-links tests (ENG-140, ENG-141, ENG-142). Not real parts, not real figures, not a
data source.

Boards that carry their own receiver or video transmitter, GPS units on each interface, flight controllers that state their CAN
ports, and closed-link handsets and air units. They are generated test data like `synthetic_catalogue.py`, whose synthetic source
they cite; NOTHING in this file may be copied into catalog_data/.
"""
from __future__ import annotations

from synthetic_catalogue import TODAY, all_prov, synthetic_catalogue

from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.schema import GPS, VTX, Camera, Category, ComponentBase, FlightController, GroundItem, Listing, Receiver, Stack

# ----------------------------------------------------------------------------- ENG-140: boards that carry a receiver or a VTX
MINI_STACK = "RF-STK-SF405M-35"  # the synthetic 20x20 stack the 3-inch trainer is built on (tests/golden/3_inch_trainer.json)

OWN_RX_ELRS = Receiver(id="RF-RX-SOWN24", category=Category.RECEIVER, brand="Synthetic", mpn="F405M-35-RX", name="Synthetic on-board ELRS 2.4 GHz receiver",
                       protocol="ELRS", band_mhz=2400, output_protocol="CRSF", sensitivity_dbm=-105.0, sensitivity_mode="synthetic 250 Hz",
                       antenna_gain_dbi=0.0, power_w=0.3)
OWN_RX_CRSF = Receiver(id="RF-RX-SOWNCR", category=Category.RECEIVER, brand="Synthetic", mpn="F405M-35-CRX", name="Synthetic on-board CRSF 915 MHz receiver",
                       protocol="CRSF", band_mhz=915, output_protocol="CRSF", power_w=0.3)
OWN_VTX_DIGITAL = VTX(id="RF-VTX-SOWNDIG", category=Category.VTX, brand="Synthetic", mpn="F405M-35-VTX", name="Synthetic on-board digital video transmitter",
                      system="dji", band_mhz=5800, power_mw_max=500, antenna_gain_dbi=2.0, power_w=4.0)
OWN_VTX_ANALOG = VTX(id="RF-VTX-SOWNAN", category=Category.VTX, brand="Synthetic", mpn="F405M-35-AVTX", name="Synthetic on-board analog video transmitter",
                     system="analog", band_mhz=5800, power_mw_max=400, antenna_connector="MMCX", power_w=2.5, camera_interface="CVBS")
# a video system no camera or goggles of the synthetic catalogue has, and the HDZero camera and goggles that complete it when put in
OWN_VTX_HDZERO = VTX(id="RF-VTX-SOWNHDZ", category=Category.VTX, brand="Synthetic", mpn="F405M-35-HVTX", name="Synthetic on-board HDZero video transmitter",
                     system="hdzero", band_mhz=5800, power_mw_max=200, antenna_gain_dbi=2.0, power_w=3.0)
CAM_HDZERO = Camera(id="RF-CAM-SHDZ", category=Category.CAMERA, brand="Synthetic", mpn="HDZC", name="Synthetic HDZero camera", system="hdzero",
                    body_width_mm=19, shutter="rolling", power_w=0.0, mass_g=9)
GOGGLES_HDZERO = GroundItem(id="RF-GOG-SHDZ", category=Category.GOGGLES, brand="Synthetic", mpn="GOGHDZ", name="Synthetic HDZero goggles", protocol="hdzero",
                            video_systems=["hdzero"], mass_g=420)


# ----------------------------------------------------------------------------- ENG-141: GPS units on each interface, controllers with CAN
GPS_CAN = GPS(id="RF-GPS-SCAN", category=Category.GPS, brand="Synthetic", mpn="CANGPS", name="Synthetic CAN GPS + compass",
              constellations=["GPS", "Galileo"], has_compass=True, interface="CAN", power_w=0.5, mass_g=30)
GPS_NO_INTERFACE = GPS(id="RF-GPS-SNOIF", category=Category.GPS, brand="Synthetic", mpn="NOIFGPS", name="Synthetic GPS without a published interface",
                       constellations=["GPS"], has_compass=True, power_w=0.4, mass_g=20)
GPS_DUAL = GPS(id="RF-GPS-SDUAL", category=Category.GPS, brand="Synthetic", mpn="DUALGPS", name="Synthetic UART and CAN GPS + compass",
               constellations=["GPS", "Galileo"], has_compass=True, interface="UART / CAN", power_w=0.5, mass_g=28)


# ----------------------------------------------------------------------------- ENG-142: a closed-link handset the cheap objective would take
CLOSED_HANDSET = GroundItem(id="RF-RAD-SCLOSED", category=Category.RADIO, brand="Synthetic", mpn="CLOSEDRAD", name="Synthetic closed-link handset",
                            closed_link="Synthetic Link", max_range_km=10.0, mass_g=900)  # listed at 50 USD by `put`, under the open handsets


def controller(cid: str, new_id: str | None = None, **update) -> FlightController:
    """The synthetic flight controller `cid` with `update` applied (under `new_id` when given), every field sourced."""
    fc = synthetic_catalogue().get(cid)
    assert isinstance(fc, FlightController)
    if new_id is not None:
        update.update(id=new_id, mpn=new_id.removeprefix("RF-FC-"), name=f"{fc.name}, copy {new_id.removeprefix('RF-FC-')}")
    out = sourced(fc.model_copy(update=update))
    assert isinstance(out, FlightController)
    return out


def sourced(part: ComponentBase) -> ComponentBase:
    """A copy of `part` with every spec field sourced from the synthetic source, as the fixture's own parts are."""
    c = part.model_copy(deep=True)
    c.provenance = all_prov(c)
    return c


def board(receiver: Receiver | None = None, vtx: VTX | None = None, base: str = MINI_STACK, new_id: str | None = None, fc: dict | None = None) -> Stack:
    """The synthetic stack `base` with `receiver` and `vtx` on the board (ENG-140), under `new_id` when given (a copy that sits
    beside the original), with `fc` applied to the board's flight controller (its fields stay sourced): the stack's own fields
    sourced as before, each part on the board sourced field by field on itself."""
    st = synthetic_catalogue().get(base)
    assert isinstance(st, Stack)
    update: dict = {"receiver": sourced(receiver) if receiver else None, "vtx": sourced(vtx) if vtx else None}
    if fc:
        update["fc"] = sourced(st.fc.model_copy(update=fc))
    if new_id is not None:
        update.update(id=new_id, mpn=new_id.removeprefix("RF-STK-"), name=f"{st.name}, copy {new_id.removeprefix('RF-STK-')}")
    out = st.model_copy(deep=True, update=update)
    out.provenance = {k: p for k, p in all_prov(out).items() if k not in ("receiver", "vtx")}
    return out


def put(cat: Catalogue, part: ComponentBase, price_usd: float = 50.0) -> None:
    """`part` into `cat`: in place of the part of the same id, keeping that part's listings; a new part is sourced from the
    synthetic source (unless it carries provenance) and listed at a US store like the rest of the fixture."""
    c = part if part.provenance else sourced(part)
    listings = list(cat.listings.get(c.id, []))
    if c.id in cat.components:
        cat.remove_component(c.id)
    cat.add_component(c)
    for listing in listings or [Listing(component_id=c.id, store="Synthetic US Store", url=f"https://example.invalid/us/{c.id}", price_usd=price_usd,
                                        stock=50, ships_to_us=True, ships_from="US", rating=4.6, review_count=120, retrieved_at=TODAY)]:
        cat.add_listing(listing)


def catalogue_with(*parts: ComponentBase, drop: tuple[str, ...] = ()) -> Catalogue:
    """The synthetic catalogue without the ids in `drop` and with `parts` put in (`put`)."""
    cat = synthetic_catalogue()
    for cid in drop:
        cat.remove_component(cid)
    for p in parts:
        put(cat, p)
    cat.rebuild_summaries()
    return cat
