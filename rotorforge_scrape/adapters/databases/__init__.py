"""Database adapters (SCR-016). The free, open ones live one module each and reach the engine's parsers: ArduPilot's autopilot
docs and PX4's flight-controller docs (`firmware_targets`, CAT-017), the Betaflight unified targets listed through the GitHub
API and read raw (CAT-016), and the UIUC propeller data site (a placeholder until its register row and an engine parser
exist). The gated ones (eCalc, Tyto, miniquadtestbench) stay in `rotorforge_scrape.gated` until the owner unlocks them
(docs/18) and appear here as placeholders so the status report lists them."""
from __future__ import annotations

from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter
from .ardupilot import ARDUPILOT
from .betaflight import BETAFLIGHT
from .px4 import PX4
from .uiuc import UIUC

for key, host, publisher, cost, note in (
    ("ecalc", "ecalc.ch", "eCalc", CostClass.MEMBERSHIP, "xcopterCalc membership (GAT-007); UC port SCR-017"),
    ("tyto", "database.tytorobotics.com", "Tyto Robotics", CostClass.ACCOUNT_REQUIRED, "terms silent; written permission before bulk (GAT-011)"),
    ("mqtb", "miniquadtestbench.com", "miniquadtestbench", CostClass.FREE, "terms silent, crawl-delay 10; permission for bulk (GAT-012)"),
):
    register(SourceAdapter(name=key, hosts=(host,), publisher=publisher, kind="database", publisher_class=PublisherClass.PRO_DATABASE, platform="custom",
                           licence=Licence.PRIVATE_USE if key == "ecalc" else Licence.UNKNOWN, route=AccessRoute.BROWSER, seeds=(), status="gated",
                           note=note, extra={"cost": cost.value, "gated_module": f"rotorforge_scrape.gated.{key}"}))

__all__ = ["ARDUPILOT", "BETAFLIGHT", "PX4", "UIUC"]
