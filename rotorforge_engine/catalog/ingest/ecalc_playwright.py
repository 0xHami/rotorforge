"""Read eCalc's motor database through its calculator UI with Playwright (private use).

eCalc has no export and no API; its database is visible one part at a time inside
xcopterCalc. This script drives the manufacturer / motor dropdowns and reads the
fields the page shows for each selection (KV, no-load current, resistance, weight,
limits). Facts to keep in mind, from ecalc.ch on 2026-10-08:
  * "The private use is granted without restrictions. The copyright applies."
  * content "may neither be copied for forwarding nor used in an amended form or on
    other websites or servers"; commercial use needs a contract with them.
So: run it under your own membership, keep the output in the private catalogue,
flag every record licence=private_use (done below), and never ship it in a public
Rotorforge without their contract.

The DOM selectors are in ECALC_SELECTORS and will need adjusting after you open the
page once with the inspector; eCalc changes its markup. Run headed the first time:
    python -m rotorforge_engine.catalog.ingest.ecalc_playwright --out ecalc_motors.json --headed
Log in manually when the browser opens, then press Enter in the terminal.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date

from ...schema.provenance import Derivation, Licence, PublisherClass
from .base import CandidateRecord, make_source

ECALC_URL = "https://www.ecalc.ch/xcoptercalc.php"

# Adjust after inspecting the page. Keys are what the script needs; values are CSS selectors.
ECALC_SELECTORS = {
    "manufacturer_select": "select[name='inMMan']",
    "motor_select": "select[name='inMType']",
    "kv": "input[name='inMKv']",
    "io": "input[name='inMIo']",
    "rm": "input[name='inMRm']",
    "weight": "input[name='inMWeight']",
    "max_current": "input[name='inMaxA']",
    "max_power": "input[name='inMaxP']",
}


def read_motor_fields(page) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    for key in ("kv", "io", "rm", "weight", "max_current", "max_power"):
        sel = ECALC_SELECTORS[key]
        try:
            val = page.input_value(sel, timeout=2000)
            out[key] = float(val.replace(",", ".")) if val.strip() else None
        except Exception:  # noqa: BLE001 - selector missing: report, do not invent
            out[key] = None
    return out


def run(out_path: str, headed: bool, delay_s: float, limit: int | None) -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("pip install playwright && playwright install chromium") from e
    source = make_source(ECALC_URL, "eCalc (Solution for All Markus Mueller)", PublisherClass.PRO_DATABASE, Licence.PRIVATE_USE,
                         title="xcopterCalc motor database, read by hand-equivalent automation")
    records: list[CandidateRecord] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not headed)
        page = browser.new_page()
        page.goto(ECALC_URL)
        if headed:
            print("Log in to your eCalc membership in the browser window, then press Enter here.")
            sys.stdin.readline()
        mans = page.locator(ECALC_SELECTORS["manufacturer_select"] + " option").all_text_contents()
        n = 0
        for man in mans:
            if not man.strip():
                continue
            page.select_option(ECALC_SELECTORS["manufacturer_select"], label=man)
            time.sleep(delay_s)
            motors = page.locator(ECALC_SELECTORS["motor_select"] + " option").all_text_contents()
            for mot in motors:
                if not mot.strip():
                    continue
                page.select_option(ECALC_SELECTORS["motor_select"], label=mot)
                time.sleep(delay_s)
                f = read_motor_fields(page)
                fields = {}
                if f.get("kv"):
                    fields["kv"] = f["kv"]
                if f.get("io") is not None:
                    fields["io_a"] = f["io"]
                if f.get("rm") is not None:
                    fields["rm_ohm"] = f["rm"] if f["rm"] < 5 else f["rm"] / 1000.0
                if f.get("weight"):
                    fields["mass_g"] = f["weight"]
                if f.get("max_current"):
                    fields["max_current_a"] = f["max_current"]
                if f.get("max_power"):
                    fields["max_power_w"] = f["max_power"]
                rec = CandidateRecord(category="motor", brand=man.strip(), mpn=mot.strip(), name=f"{man.strip()} {mot.strip()}",
                                      fields=fields, derivation=Derivation.READ_CALCULATOR, source=source)
                records.append(rec)
                n += 1
                if limit and n >= limit:
                    break
            if limit and n >= limit:
                break
        browser.close()
    out = [r.to_component_dict() for r in records]
    with open(out_path, "w") as fh:
        json.dump({"source": source.model_dump(mode="json"), "components": out, "read_on": date.today().isoformat()}, fh, indent=1)
    print(f"wrote {len(out)} motor records to {out_path} (licence: private_use)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--delay", type=float, default=1.5, help="seconds between selections; be polite to their server")
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    run(a.out, a.headed, a.delay, a.limit)
