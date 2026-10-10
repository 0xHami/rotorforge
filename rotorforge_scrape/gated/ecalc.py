"""eCalc xcopterCalc database reader (SCR-017, CAT-013) and the eCalc cross-check of the fallback model (PHY-004).

Gate: a paid eCalc membership on the owner's account (`require("ecalc")`). eCalc has no export and no API; its
database is visible one part at a time inside the calculator, so the reader drives the UI under the owner's login
with undetected-chromedriver (the acquisition layer's tool, docs/17 rule 11) and reads the fields the page shows.
The milestone-1 Playwright sketch `rotorforge_engine.catalog.ingest.ecalc_playwright` holds the field mapping and
the selectors to re-inspect; it is replaced by this module when the gate opens.

Licence facts recorded from ecalc.ch on 2026-10-08: private use granted without restriction, copyright applies,
content may not be copied to other websites or servers, commercial use needs a contract. Every record from here
carries licence private_use and derivation read_calculator; `Catalogue.public_view()` drops them.
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from . import require

ECALC_URL = "https://www.ecalc.ch/xcoptercalc.php"
ECALC_LOGIN_URL = "https://www.ecalc.ch/"  # member login is on the home page header

# Field name on our side -> CSS selector in xcopterCalc. Taken from the milestone-1 sketch; re-inspect before the first run.
ECALC_SELECTORS = {
    "manufacturer_select": "select[name='inMMan']",
    "motor_select": "select[name='inMType']",
    "kv": "input[name='inMKv']",
    "io_a": "input[name='inMIo']",
    "rm_ohm": "input[name='inMRm']",
    "mass_g": "input[name='inMWeight']",
    "max_current_a": "input[name='inMaxA']",
    "max_power_w": "input[name='inMaxP']",
}


def read_motor_database(out_path: str | Path, delay_s: float = 1.5, limit: int | None = None, headed: bool = True,
                        env: Mapping[str, str] | None = None) -> Path:
    """Read every manufacturer / motor pair into a candidates file (`write_candidates` format, licence private_use).

    Placeholder until the gate opens. The implementation (SCR-017) is:
      1. start a UC Chrome (`undetected_chromedriver.Chrome`), open ECALC_LOGIN_URL, log in with ECALC_USER / ECALC_PASSWORD
         (headed the first time so a captcha, if any, can be solved by hand; the session cookie is reused afterwards);
      2. open ECALC_URL, read the manufacturer options, and for each manufacturer the motor options;
      3. for each motor select it, wait `delay_s`, read the ECALC_SELECTORS fields (rm in mOhm when > 5), build a
         CandidateRecord(category='motor', derivation=READ_CALCULATOR, source=eCalc private_use) exactly as the
         milestone-1 sketch does, saving a screenshot per page under catalog_data/raw/ecalc/ as the raw capture;
      4. write the candidates file and stop; the ingest CLI's `promote` applies the gate and `audit` flags the licence.
    """
    require("ecalc", env)
    raise NotImplementedError("SCR-017: eCalc reader (UC port of ecalc_playwright); blocked until the owner's eCalc membership exists, docs/18 §18.2")


def read_battery_database(out_path: str | Path, delay_s: float = 1.5, env: Mapping[str, str] | None = None) -> Path:
    """Same for the battery dropdowns (capacity, cells, C rating, mass). Placeholder, CAT-013."""
    require("ecalc", env)
    raise NotImplementedError("CAT-013: eCalc battery reader; blocked until the owner's eCalc membership exists, docs/18 §18.2")


def compare_predictions(ours: list[dict], ecalc: list[dict], tolerance: float = 0.10) -> dict:
    """PHY-004 cross-check, pure: our hover current / flight time against eCalc's for the same setups.

    `ours` and `ecalc` are lists of {"setup": <key>, "hover_current_a": x, "flight_time_min": y, ...}; setups are matched
    by key, every shared numeric field is compared, and the result says the fraction within `tolerance` and the worst
    disagreements. This works today on hand-copied eCalc screens; the automated feed waits on the gate.
    """
    theirs = {d["setup"]: d for d in ecalc}
    rows: list[dict] = []
    for o in ours:
        t = theirs.get(o["setup"])
        if t is None:
            continue
        for k, v in o.items():
            if k == "setup" or not isinstance(v, (int, float)) or not isinstance(t.get(k), (int, float)) or t[k] == 0:
                continue
            rel = (v - t[k]) / t[k]
            rows.append({"setup": o["setup"], "field": k, "ours": v, "ecalc": t[k], "rel": rel, "within": abs(rel) <= tolerance})
    n = len(rows)
    return {"n": n, "matched_setups": len({r["setup"] for r in rows}), "within_tolerance": (sum(r["within"] for r in rows) / n) if n else None,
            "tolerance": tolerance, "worst": sorted(rows, key=lambda r: -abs(r["rel"]))[:10]}
