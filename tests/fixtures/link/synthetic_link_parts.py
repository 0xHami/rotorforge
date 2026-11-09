"""SYNTHETIC radio-link parts for the PHY-014 tests. Not real parts, not real figures, not a data source.

Transmit powers, antenna gains, sensitivities and stated ranges are round numbers chosen so that every link budget in
`tests/test_link_range.py` can be worked by hand. They are generated test data like `synthetic_catalogue.py`, whose
synthetic source they cite; NOTHING in this file may be copied into catalog_data/.
"""
from __future__ import annotations

from synthetic_catalogue import TODAY, all_prov, synthetic_catalogue

from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.schema import VTX, Antenna, Category, ComponentBase, GroundItem, Listing, Receiver

_AIR_UNIT = dict(category=Category.VTX, brand="Synthetic", system="dji", band_mhz=5800, antenna_connector="u.FL", antenna_gain_dbi=3.0,
                 cells_max=6, input_v_min=7, input_v_max=26, power_w=6, mass_g=32)
VTX_25MW = VTX(id="RF-VTX-SLR25", mpn="LR25", name="Synthetic 25 mW digital air unit", power_mw_max=25, **_AIR_UNIT)
VTX_1W = VTX(id="RF-VTX-SLR1W", mpn="LR1W", name="Synthetic 1 W digital air unit", power_mw_max=1000, **_AIR_UNIT)
VTX_1W_STATED_8KM = VTX(id="RF-VTX-SLR1W8", mpn="LR1W8", name="Synthetic 1 W digital air unit rated 8 km", power_mw_max=1000, max_range_km=8.0, **_AIR_UNIT)

_GOGGLES = dict(category=Category.GOGGLES, brand="Synthetic", protocol="dji", video_systems=["dji"], mass_g=400)
GOGGLES_STD = GroundItem(id="RF-GOG-SLRSTD", mpn="LRSTD", name="Synthetic digital goggles", sensitivity_dbm=-95.0,
                         sensitivity_mode="synthetic 1080p mode", antenna_gain_dbi=2.0, **_GOGGLES)
GOGGLES_HIGH_GAIN = GroundItem(id="RF-GOG-SLRHG", mpn="LRHG", name="Synthetic digital goggles with a high-gain antenna", sensitivity_dbm=-95.0,
                               sensitivity_mode="synthetic 1080p mode", antenna_gain_dbi=21.0, **_GOGGLES)
GOGGLES_NO_SENSITIVITY = GroundItem(id="RF-GOG-SLRNS", mpn="LRNS", name="Synthetic digital goggles without a published sensitivity",
                                    antenna_gain_dbi=2.0, **_GOGGLES)

RX_24 = Receiver(id="RF-RX-SLR24", category=Category.RECEIVER, brand="Synthetic", mpn="LR24", name="Synthetic 2.4 GHz long-range receiver", protocol="ELRS",
                 band_mhz=2400, output_protocol="CRSF", sensitivity_dbm=-108.0, sensitivity_mode="synthetic 250 Hz", antenna_gain_dbi=2.0, mass_g=1.0, power_w=0.5)
RX_915 = Receiver(id="RF-RX-SLR915", category=Category.RECEIVER, brand="Synthetic", mpn="LR915", name="Synthetic 915 MHz long-range receiver", protocol="ELRS",
                  band_mhz=915, output_protocol="CRSF", sensitivity_dbm=-112.0, sensitivity_mode="synthetic 50 Hz", antenna_gain_dbi=2.0, mass_g=2.0, power_w=0.6)

VTX_ANALOG_1W = VTX(id="RF-VTX-SLRAN", category=Category.VTX, brand="Synthetic", mpn="LRAN", name="Synthetic analog 1 W VTX", system="analog", band_mhz=5800,
                    power_mw_max=1000, antenna_connector="MMCX", cells_max=8, input_v_min=7, input_v_max=36, power_w=6, mass_g=12, camera_interface="CVBS")
VTX_ANALOG_NO_POWER = VTX(id="RF-VTX-SLRANP", category=Category.VTX, brand="Synthetic", mpn="LRANP", name="Synthetic analog VTX without a published power", system="analog",
                          band_mhz=5800, antenna_connector="MMCX", cells_max=8, input_v_min=7, input_v_max=36, power_w=5, mass_g=10, camera_interface="CVBS")
GOGGLES_ANALOG_15DBI = GroundItem(id="RF-GOG-SLRAN", category=Category.GOGGLES, brand="Synthetic", mpn="LRGAN", name="Synthetic analog goggles with a 15 dBi antenna",
                                  protocol="analog", video_systems=["analog"], sensitivity_dbm=-95.0, antenna_gain_dbi=15.0, mass_g=300)
_ANTENNA = dict(category=Category.ANTENNA, brand="Synthetic", connector="MMCX", band_mhz=5800, polarisation="LHCP")
ANTENNA_2DBI = Antenna(id="RF-ANT-SLR2", mpn="LRA2", name="Synthetic 2 dBi MMCX antenna", gain_dbi=2.0, mass_g=5, **_ANTENNA)
ANTENNA_8DBI = Antenna(id="RF-ANT-SLR8", mpn="LRA8", name="Synthetic 8 dBi MMCX patch antenna", gain_dbi=8.0, mass_g=9, **_ANTENNA)
ANTENNA_NO_GAIN = Antenna(id="RF-ANT-SLRNG", mpn="LRANG", name="Synthetic MMCX antenna without a published gain", mass_g=4, **_ANTENNA)

_HANDSET = dict(category=Category.RADIO, brand="Synthetic", protocol="ELRS", bands_mhz=[2400, 915], antenna_gain_dbi=2.0, mass_g=500)
RADIO_1W = GroundItem(id="RF-RAD-SLR1W", mpn="LRRAD1W", name="Synthetic 1 W dual-band radio handset", power_mw_max=1000, **_HANDSET)
RADIO_10MW = GroundItem(id="RF-RAD-SLR10", mpn="LRRAD10", name="Synthetic 10 mW dual-band radio handset", power_mw_max=10, **_HANDSET)

PRICES = {"RF-VTX-SLR25": 60, "RF-VTX-SLR1W": 200, "RF-VTX-SLR1W8": 190, "RF-GOG-SLRSTD": 400, "RF-GOG-SLRHG": 520, "RF-GOG-SLRNS": 300,
          "RF-RX-SLR24": 15, "RF-RX-SLR915": 25, "RF-RAD-SLR1W": 180, "RF-RAD-SLR10": 90, "RF-VTX-SLRAN": 40, "RF-VTX-SLRANP": 20, "RF-GOG-SLRAN": 250,
          "RF-ANT-SLR2": 8, "RF-ANT-SLR8": 30, "RF-ANT-SLRNG": 5}


def link_catalogue(*parts: ComponentBase) -> Catalogue:
    """The synthetic catalogue with every part of the categories in `parts` replaced by `parts` (each sourced from the
    synthetic source and listed at a US store, like the rest of the fixture)."""
    cat = synthetic_catalogue()
    replaced = {p.category for p in parts}
    for c in list(cat.components.values()):
        if c.category in replaced:
            cat.remove_component(c.id)
    for p in parts:
        c = p.model_copy(deep=True)
        c.provenance = all_prov(c)
        cat.add_component(c)
        cat.add_listing(Listing(component_id=c.id, store="Synthetic US Store", url=f"https://example.invalid/us/{c.id}", price_usd=PRICES[c.id],
                                stock=50, ships_to_us=True, ships_from="US", rating=4.6, review_count=120, retrieved_at=TODAY))
    cat.rebuild_summaries()
    return cat
