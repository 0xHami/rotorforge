"""Tyto Robotics motor and propeller database (SCR-016): measured thrust-stand data behind a free account whose terms are unread.

Two gates: the account (TYTO_USER / TYTO_PASSWORD) and the access register, where database.tytorobotics.com stays at
terms 'unknown' until the owner has read them (docs/18 §18.6). `check_access` refuses the host until then, so even a
configured account cannot fetch by accident.
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from rotorforge_engine.catalog.access import check_access

from . import require

DATABASE_URL = "https://database.tytorobotics.com/"


def read_motor_tests(out_path: str | Path, delay_s: float = 5.0, env: Mapping[str, str] | None = None) -> Path:
    """Every published motor + propeller test as thrust tables (publisher_class professional_database, derivation measured by Tyto).

    Placeholder. Implementation (SCR-016): UC session logged in with TYTO_USER / TYTO_PASSWORD, list the motor pages,
    for each test read the CSV export or the table (thrust, torque, current, voltage, RPM, mechanical and electrical
    power), save the page and the CSV under catalog_data/raw/tyto/, and emit CandidateRecords whose source carries the
    licence the owner recorded in the register. Pace at `delay_s` (their site is small).
    """
    require("tyto", env)
    check_access(DATABASE_URL)  # AccessDenied until the owner sets the host's terms in the register
    raise NotImplementedError("SCR-016: Tyto database reader; implement when the account exists and the terms are recorded (docs/18 §18.6)")
