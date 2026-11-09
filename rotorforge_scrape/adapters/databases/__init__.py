"""Database adapters (SCR-016). The free, open ones live one module each and reach the engine's parsers: ArduPilot's autopilot
docs and PX4's flight-controller docs (`firmware_targets`, CAT-017), the Betaflight targets (the unified-targets directory and
betaflight/config's headers) listed through the GitHub API and read raw (CAT-016, CAT-029, SCR-045), and the UIUC propeller data
site (volume pages as seeds, the engine's `uiuc_dat` parser on the files, CAT-030), and miniquadtestbench's bench tests (`mqtb.py`:
the motors index pages, each motor test page and its full results page, the engine's `mqtb_html` parser on the last, SCR-038). The
gated one (eCalc) stays in `rotorforge_scrape.gated` until the owner unlocks it (docs/SOURCES.md) and appears here as a placeholder
so the status report lists it."""
from __future__ import annotations

from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter
from .ardupilot import ARDUPILOT
from .betaflight import BETAFLIGHT
from .mqtb import MQTB
from .px4 import PX4
from .uiuc import UIUC

ECALC = register(SourceAdapter(name="ecalc", hosts=("ecalc.ch",), publisher="eCalc", kind="database", publisher_class=PublisherClass.PRO_DATABASE, platform="custom",
                               licence=Licence.PRIVATE_USE, route=AccessRoute.BROWSER, seeds=(), status="gated",
                               note="xcopterCalc membership (GAT-007); UC port SCR-017",
                               extra={"cost": CostClass.MEMBERSHIP.value, "gated_module": "rotorforge_scrape.gated.ecalc"}))

__all__ = ["ARDUPILOT", "BETAFLIGHT", "ECALC", "MQTB", "PX4", "UIUC"]
