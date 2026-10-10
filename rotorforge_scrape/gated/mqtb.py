"""miniquadtestbench (SCR-016): independent small-motor thrust tests, the small-propeller leg of the PHY-002 validation.

Nothing to buy. The site's robots.txt asks for a 10 second crawl delay and its pages carry a copyright notice only, so
Rotorforge asks the owner's permission before any bulk reading (docs/18 §18.7) and records the answer as the access
register override. Until then the fetcher refuses.
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from rotorforge_engine.catalog.access import check_access

from . import require

SITE = "https://www.miniquadtestbench.com/"
CRAWL_DELAY_S = 10.0  # from robots.txt, read 2026-10-10


def fetch_motor_tests(out_path: str | Path, env: Mapping[str, str] | None = None) -> Path:
    """Every motor test page -> thrust tables (publisher_class professional_database). Placeholder.

    Implementation (SCR-016): plain HTTP with the Rotorforge user agent, CRAWL_DELAY_S between requests, the motor index
    page -> each test page -> the thrust/current/RPM table per propeller; save pages under catalog_data/raw/mqtb/; emit
    CandidateRecords with derivation parsed_html and the licence recorded in the register override. Then add the tables
    to `rotorforge_engine.physics.validation.residual_report` so PHY-002 covers 3 to 7 inch propellers.
    """
    require("mqtb", env)
    check_access(SITE)
    raise NotImplementedError("SCR-016: miniquadtestbench reader; implement once the permission is recorded (docs/18 §18.7)")
