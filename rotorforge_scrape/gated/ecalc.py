"""eCalc xcopterCalc database reader (SCR-017, CAT-013) and the eCalc cross-check of the fallback model (PHY-004).

Gate: a paid eCalc membership on the owner's account (`require("ecalc")`). eCalc has no export and no API; its
database is visible one part at a time inside the calculator, so the reader drives the UI under the owner's login
with undetected-chromedriver (the acquisition layer's browser, docs/ACQUISITION.md rule 11) and reads the fields the page shows.
This is the UC port of the milestone-1 Playwright sketch (retired with it): the loop is written against a
`CalculatorPage` interface, so it runs in tests on a fake page with a saved database and on the KRC machine on the
real calculator through `UCCalculatorPage`.

Licence facts recorded from ecalc.ch on 2026-10-08: private use granted without restriction, copyright applies,
content may not be copied to other websites or servers, commercial use needs a contract. Every record from here
carries licence private_use and derivation read_calculator; `Catalogue.public_view()` drops them. The sign-up
conditions forbid "extensive use", so the reader refuses to sweep: it needs a targeted list of manufacturers or
motors, or a limit, and paces every selection.
"""
from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Protocol

from rotorforge_engine.catalog.ingest.base import CandidateRecord, make_source, write_candidates
from rotorforge_engine.schema.provenance import Derivation, Licence, PublisherClass

from . import require

ECALC_URL = "https://www.ecalc.ch/xcoptercalc.php"
ECALC_LOGIN_URL = "https://www.ecalc.ch/"  # member login is on the home page header
ECALC_PUBLISHER = "eCalc (Solution for All Markus Mueller)"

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
FIELD_KEYS = ("kv", "io_a", "rm_ohm", "mass_g", "max_current_a", "max_power_w")


class CalculatorPage(Protocol):
    """What the reader needs from the calculator: the dropdown options, a selection, a field value, a screenshot."""

    def options(self, selector: str) -> list[str]: ...

    def select(self, selector: str, label: str) -> None: ...

    def value(self, selector: str) -> str | None: ...

    def screenshot(self) -> bytes | None: ...

    def close(self) -> None: ...


def motor_fields(values: Mapping[str, str | None]) -> dict[str, float]:
    """Raw field strings → engine field names. Blank fields are absent, never zero; eCalc shows Rm in mΩ when the figure is large."""
    out: dict[str, float] = {}
    for key in FIELD_KEYS:
        raw = (values.get(key) or "").strip().replace(",", ".")
        if not raw:
            continue
        try:
            v = float(raw)
        except ValueError:
            continue
        if key == "rm_ohm" and v > 5:
            v = v / 1000.0
        if key in ("kv", "mass_g", "max_current_a", "max_power_w") and v <= 0:
            continue
        out[key] = v
    return out


def read_motor_records(page: CalculatorPage, delay_s: float = 1.5, limit: int | None = None, manufacturers: Iterable[str] | None = None,
                       motors: Iterable[str] | None = None, sleep: Callable[[float], None] = time.sleep, screenshot_dir: str | Path | None = None,
                       selectors: Mapping[str, str] = ECALC_SELECTORS) -> list[CandidateRecord]:
    """Drive the manufacturer and motor dropdowns and read each motor's fields into a CandidateRecord (licence private_use,
    derivation read_calculator). Targeted by design: without `manufacturers`, `motors` or `limit` it refuses (the membership's
    'extensive use' clause, docs/SOURCES.md). A screenshot per motor is the raw capture when `screenshot_dir` is given."""
    want_m = {m.strip().lower() for m in manufacturers} if manufacturers else None
    want_t = {m.strip().lower() for m in motors} if motors else None
    if want_m is None and want_t is None and limit is None:
        raise ValueError("eCalc's membership forbids extensive use: pass a targeted list (manufacturers=, motors=) or a limit= (docs/SOURCES.md)")
    source = make_source(ECALC_URL, ECALC_PUBLISHER, PublisherClass.PRO_DATABASE, Licence.PRIVATE_USE, title="xcopterCalc motor database, read through the calculator UI")
    records: list[CandidateRecord] = []
    shots = Path(screenshot_dir) if screenshot_dir else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    for man in page.options(selectors["manufacturer_select"]):
        if not man.strip() or (want_m is not None and man.strip().lower() not in want_m):
            continue
        page.select(selectors["manufacturer_select"], man)
        sleep(delay_s)
        for mot in page.options(selectors["motor_select"]):
            if not mot.strip() or (want_t is not None and mot.strip().lower() not in want_t and f"{man.strip()} {mot.strip()}".lower() not in want_t):
                continue
            page.select(selectors["motor_select"], mot)
            sleep(delay_s)
            fields = motor_fields({k: page.value(selectors[k]) for k in FIELD_KEYS})
            rec = CandidateRecord(category="motor", brand=man.strip(), mpn=mot.strip(), name=f"{man.strip()} {mot.strip()}", fields=fields,
                                  derivation=Derivation.READ_CALCULATOR, source=source)
            rec.notes.append("read from eCalc xcopterCalc under a private-use membership; not for a public catalogue without eCalc's contract")
            if shots:
                png = page.screenshot()
                if png:
                    p = shots / f"{rec.component_id()}.png"
                    p.write_bytes(png)
                    rec.notes.append(f"screenshot {p.name}")
            records.append(rec)
            if limit and len(records) >= limit:
                return records
    return records


class UCCalculatorPage:
    """The real calculator through an undetected-chromedriver session (`rotorforge_scrape.browser.UCSession`)."""

    def __init__(self, session) -> None:
        self.session = session
        self.driver = session.driver

    def _el(self, selector: str):
        from selenium.webdriver.common.by import By

        return self.driver.find_element(By.CSS_SELECTOR, selector)

    def options(self, selector: str) -> list[str]:
        from selenium.webdriver.support.ui import Select

        return [o.text for o in Select(self._el(selector)).options]

    def select(self, selector: str, label: str) -> None:
        from selenium.webdriver.support.ui import Select

        Select(self._el(selector)).select_by_visible_text(label)

    def value(self, selector: str) -> str | None:
        return self._el(selector).get_attribute("value")

    def screenshot(self) -> bytes | None:
        try:
            return self.driver.get_screenshot_as_png()
        except Exception:
            return None

    def close(self) -> None:
        self.session.close()


class FakeCalculatorPage:
    """A saved database for tests: {manufacturer: {motor: {field: value}}} with the same dropdown semantics as the page."""

    def __init__(self, database: Mapping[str, Mapping[str, Mapping[str, str]]]) -> None:
        self.db = database
        self.manufacturer: str | None = None
        self.motor: str | None = None
        self.selections: list[tuple[str, str]] = []
        self.by_selector = {v: k for k, v in ECALC_SELECTORS.items()}

    def options(self, selector: str) -> list[str]:
        if selector == ECALC_SELECTORS["manufacturer_select"]:
            return ["", *self.db]
        if selector == ECALC_SELECTORS["motor_select"]:
            return ["", *(self.db[self.manufacturer] if self.manufacturer else [])]
        raise KeyError(selector)

    def select(self, selector: str, label: str) -> None:
        self.selections.append((selector, label))
        if selector == ECALC_SELECTORS["manufacturer_select"]:
            self.manufacturer, self.motor = label, None
        elif selector == ECALC_SELECTORS["motor_select"]:
            self.motor = label
        else:
            raise KeyError(selector)

    def value(self, selector: str) -> str | None:
        if self.manufacturer is None or self.motor is None:
            return None
        return self.db[self.manufacturer][self.motor].get(self.by_selector[selector])

    def screenshot(self) -> bytes | None:
        return b"\x89PNG fake"

    def close(self) -> None:
        return None


def open_calculator(env: Mapping[str, str] | None = None, headed: bool = True, settings=None) -> UCCalculatorPage:
    """Start the UC session, log in by hand once (headed: the operator signs in and presses Enter; the persistent profile keeps the
    cookie), then open xcopterCalc. Needs the gate open and a headed first run."""
    require("ecalc", env)
    if not headed:
        raise RuntimeError("the eCalc login is done by hand once: run headed (headed=True) on the KRC machine; the UC profile keeps the session afterwards")
    from ..browser import UCSession
    from ..settings import ScrapeSettings

    sess = UCSession(settings or ScrapeSettings.from_env(), headed=True)
    sess.driver.get(ECALC_LOGIN_URL)
    input("Log in to your eCalc membership in the browser window, then press Enter here: ")
    sess.driver.get(ECALC_URL)
    return UCCalculatorPage(sess)


def read_motor_database(out_path: str | Path, delay_s: float = 1.5, limit: int | None = None, headed: bool = True, env: Mapping[str, str] | None = None,
                        page: CalculatorPage | None = None, manufacturers: Iterable[str] | None = None, motors: Iterable[str] | None = None,
                        screenshot_dir: str | Path | None = None, settings=None) -> Path:
    """Targeted eCalc motors → a candidates file (`write_candidates` format, licence private_use). With `page` given (tests, or a
    session already open) the gate is not consulted; otherwise it opens the calculator through UC behind the owner's membership."""
    own = page is None
    if page is None:
        page = open_calculator(env, headed, settings)
    try:
        records = read_motor_records(page, delay_s, limit, manufacturers, motors, screenshot_dir=screenshot_dir)
    finally:
        if own:
            page.close()
    write_candidates(records, out_path)
    return Path(out_path)


def read_battery_database(out_path: str | Path, delay_s: float = 1.5, env: Mapping[str, str] | None = None) -> Path:
    """Same for the battery dropdowns (capacity, cells, C rating, mass). Placeholder, CAT-013: the battery selectors are read on the
    first logged-in visit (docs/SOURCES.md step 3) and the loop above is reused with them."""
    require("ecalc", env)
    raise NotImplementedError("CAT-013: eCalc battery reader; the battery selectors are inspected on the first logged-in run, docs/SOURCES.md")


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
