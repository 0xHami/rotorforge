"""The web test server's app (tests_web only): `create_app()` on the synthetic fixture catalogue, injected the way tests do.

The service itself never loads the fixture: `rotorforge_api.main.load_catalogue` reads the sourced directory and nothing
else (owner's instruction, 2026-10-10). The Playwright suite needs a catalogue with every category to exercise the pages,
so its uvicorn subprocess serves this module instead of `rotorforge_api.main:app`.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tests" / "fixtures") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests" / "fixtures"))

from synthetic_catalogue import synthetic_catalogue

from rotorforge_api.main import create_app

catalogue = synthetic_catalogue()
catalogue.kind = "synthetic_fixture"
app = create_app(catalogue=catalogue)
