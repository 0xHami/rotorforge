"""eCalc xcopterCalc database reader (SCR-017, CAT-013) and the eCalc cross-check of the fallback model (PHY-004).

Gate: a paid eCalc membership on the owner's account (`require("ecalc")`). eCalc has no export and no API; its
database is visible one part at a time inside the calculator, so the reader logs in with the membership credentials from
the environment, headless, through undetected-chromedriver (the acquisition layer's browser, docs/ACQUISITION.md rule 11)
and reads the fields the page shows. The loop is written against the `CalculatorPage` and `LoginPage` interfaces, so it
runs in tests on fake pages with a saved database and on the KRC machine on the real calculator through `UCCalculatorPage`.

Licence facts recorded from ecalc.ch on 2026-10-08: private use granted without restriction, copyright applies,
content may not be copied to other websites or servers, commercial use needs a contract. Every record from here
carries licence private_use and derivation read_calculator; `Catalogue.public_view()` drops them. The sign-up
conditions forbid "extensive use", so the reader refuses to sweep: it needs a targeted list of manufacturers, motors,
brands or types, or a limit, and paces every selection. The motor list is normally the catalogue's own: `targets=` takes the
keys of the manufacturer motors held (`targets_from_candidates`, CAT-035), so a run reads only the entries whose key agrees with
a motor held; promote then joins each to the one motor it matches.

Selectors verified on the logged-in page on 2026-11-07 (the DOM dump is `catalog_data/raw/ecalc/fields_2026-11-07.json`).
"""
from __future__ import annotations

import contextlib
import os
import re
import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Protocol

from rotorforge_engine.catalog.ingest.base import CandidateRecord, make_source, read_candidates, write_candidates
from rotorforge_engine.catalog.ingest.calc_match import MotorKey, brand_key, keys_agree, manufacturer_motors, motor_key, targets_for_calculator
from rotorforge_engine.schema.provenance import Derivation, Licence, PublisherClass

from ..browser import Blocked, detect_block
from . import require

ECALC_URL = "https://www.ecalc.ch/xcoptercalc.php"
ECALC_HOME_URL = "https://www.ecalc.ch/"
# the member login (Sitelok) takes the page to return to after the query mark; the home page's Login link has the same shape
ECALC_LOGIN_URL = f"https://www.ecalc.ch/calcmember/login.php?{ECALC_URL}"
ECALC_PUBLISHER = "eCalc (Solution for All Markus Mueller)"

# The member login form as read on ecalc.ch on 2026-11-07: form `siteloklogin`, two text fields, a honeypot (`fakename`, left
# empty), a `remember` checkbox and a submit button. The logged-in state is the Logout link (`?sitelokaction=logout`) that the
# calculator page carries next to "Welcome <member>"; the home page does not carry it, so the check is made on the calculator.
ECALC_LOGIN_SELECTORS = {
    "login_link": "a[href*='calcmember/login.php']",
    "form": "form[name='siteloklogin']",
    "username": "form[name='siteloklogin'] input[name='username']",
    "password": "form[name='siteloklogin'] input[name='password']",
    "honeypot": "form[name='siteloklogin'] input[name='fakename']",
    "submit": "form[name='siteloklogin'] button[type='submit']",
    "logged_in": "a[href*='sitelokaction=logout']",
    "captcha": "iframe[src*='captcha'], .g-recaptcha, .h-captcha, #px-captcha",
}

# Field name on our side -> CSS selector in xcopterCalc's motor section (names verified 2026-11-07). The limit is one field
# with a unit dropdown (A or W); case length and pole count are read but have no schema field (they go to `unmapped`).
ECALC_SELECTORS = {
    "manufacturer_select": "select[name='inMManufacturer']",
    "motor_select": "select[name='inMType']",
    "kv": "input[name='inMKv']",
    "io_a": "input[name='inMIo']",
    "io_at_v": "input[name='inMVIo']",
    "limit": "input[name='inMLimit']",
    "limit_type": "select[name='inMLimitType']",
    "rm_ohm": "input[name='inMRi']",
    "case_length_mm": "input[name='inMLength']",
    "poles": "input[name='inMPoles']",
    "mass_g": "input[name='inMWeight']",
}
FIELD_KEYS = ("kv", "io_a", "io_at_v", "limit", "limit_type", "rm_ohm", "case_length_mm", "poles", "mass_g")
UNMAPPED_KEYS = ("case_length_mm", "poles")

# The battery section (verified 2026-11-07): one type dropdown (`inBCell`, 271 entries: generic LiPo / HV-LiPo / NiMH cell types
# by capacity and C rating, plus branded Li-ion and LiFe cells such as Samsung INR18650-20S or A123 2300); no manufacturer dropdown.
# S and P, charge state and discharge depth are the user's configuration, not data. The values are per cell.
ECALC_BATTERY_SELECTORS = {
    "type_select": "select[name='inBCell']",
    "charge_state_select": "select[name='inBChargeState']",
    "cells_s": "input[name='inBS']",
    "parallel_p": "input[name='inBP']",
    "cell_capacity_mah": "input[name='inBCellCap']",
    "capacity_mah_total": "input[name='inBCap']",
    "ir_ohm": "input[name='inBRi']",
    "v_cell": "input[name='inBVcell']",
    "c_cont": "input[name='inBCcont']",
    "c_max": "input[name='inBCmax']",
    "mass_g": "input[name='inBWeight']",
}
BATTERY_FIELD_KEYS = ("cell_capacity_mah", "ir_ohm", "v_cell", "c_cont", "c_max", "mass_g")
GENERIC_CELL_PREFIXES = ("lipo", "hv-lipo", "nimh")  # eCalc's generic cell types: a chemistry, not a brand

# eCalc's spelling -> the catalogue's spelling written on the record (matching compares brands through calc_match.brand_key)
BRAND_ALIASES = {"kdedirect": "KDE Direct", "hobbywing": "Hobbywing"}
MOTOR_LABEL = re.compile(r"^(?P<mpn>.*?)\s*\((?P<kv>\d+(?:\.\d+)?)\)\s*(?P<disc>²)?\s*$")


class LoginError(RuntimeError):
    """The membership login did not produce a logged-in calculator page; the reader does not retry beyond `attempts`."""


class CalculatorPage(Protocol):
    """What the reader needs from the calculator: the dropdown options, a selection, a field value, a screenshot."""

    def options(self, selector: str) -> list[str]: ...

    def select(self, selector: str, label: str) -> None: ...

    def value(self, selector: str) -> str | None: ...

    def screenshot(self) -> bytes | None: ...

    def close(self) -> None: ...


class LoginPage(Protocol):
    """What the login helper needs: navigation, presence of a selector, a link's href, typing, a click, the alert, the document."""

    def open(self, url: str) -> None: ...

    def exists(self, selector: str) -> bool: ...

    def href(self, selector: str) -> str | None: ...

    def fill(self, selector: str, text: str) -> None: ...

    def click(self, selector: str) -> None: ...

    def accept_alert(self) -> str | None: ...

    def title(self) -> str: ...

    def html(self) -> str: ...

    def current_url(self) -> str: ...

    def screenshot(self) -> bytes | None: ...


def _num(raw: str | None) -> float | None:
    s = (raw or "").strip().replace(",", ".")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def split_motor_label(label: str) -> tuple[str, float | None, bool]:
    """eCalc's motor label `<type> (<kv>)`, with `²` for a discontinued part -> (mpn, kv shown in the label, discontinued)."""
    m = MOTOR_LABEL.match(label.strip())
    if not m:
        return label.strip().rstrip("²").strip(), None, label.strip().endswith("²")
    return m.group("mpn").strip(), float(m.group("kv")), bool(m.group("disc"))


def catalogue_brand(ecalc_brand: str) -> str:
    """The catalogue's spelling of an eCalc manufacturer label (KDEDirect -> KDE Direct); unchanged when no alias exists."""
    return BRAND_ALIASES.get(ecalc_brand.strip().lower(), ecalc_brand.strip())


def motor_fields(values: Mapping[str, str | None]) -> dict[str, float]:
    """Raw field strings -> engine field names. Blank fields are absent, never zero. The limit field is `max_current_a` when the
    unit dropdown says A and `max_power_w` when it says W. Rm is in ohm on the page; a figure above 5 is taken as milliohm
    (eCalc's older layout showed it so)."""
    out: dict[str, float] = {}
    for key in ("kv", "io_a", "io_at_v", "rm_ohm", "mass_g"):
        v = _num(values.get(key))
        if v is None:
            continue
        if key == "rm_ohm" and v > 5:
            v = v / 1000.0
        if key in ("kv", "mass_g") and v <= 0:
            continue
        out[key] = v
    lim = _num(values.get("limit"))
    unit = (values.get("limit_type") or "").strip().upper()
    if lim is not None and lim > 0:
        if unit == "A":
            out["max_current_a"] = lim
        elif unit == "W":
            out["max_power_w"] = lim
    for key in ("max_current_a", "max_power_w"):  # already split (older captures, hand-made fakes)
        v = _num(values.get(key))
        if v is not None and v > 0 and key not in out:
            out[key] = v
    return out


def split_battery_label(label: str) -> tuple[str | None, str, str | None]:
    """eCalc's cell label -> (brand or None for a generic type, mpn, chemistry or None). `Samsung INR18650-20S - 15C/20C` is
    Samsung / INR18650-20S / liion; `LiPo 1300mAh - 80/120C` is a generic type (no brand, the whole label as the mpn, lipo)."""
    name = label.strip()
    head = name.rsplit(" - ", 1)[0].strip() if " - " in name else name
    low = head.lower()
    if low.startswith("hv-lipo"):
        return None, name, "lihv"
    if low.startswith("lipo"):
        return None, name, "lipo"
    if low.startswith("nimh") or low == "custom":
        return None, name, None
    tokens = head.split()
    brand = " ".join(tokens[:-1]) if len(tokens) > 1 and any(ch.isdigit() for ch in tokens[-1]) else head
    mpn = tokens[-1] if brand != head else name
    chem = "liion" if re.search(r"(?:INR|NCR|ICR|US)\d{5}|\b(?:18650|20700|21700)\b", head) else None
    return brand, mpn, chem


def battery_fields(label: str, values: Mapping[str, str | None]) -> dict[str, float | str]:
    """Raw cell fields -> Battery schema names, per cell: capacity_mah, ir_mohm_per_cell, v_nom_per_cell, c_rating_cont,
    c_rating_burst, mass_g, plus chemistry from the label when it states one. `cells` is never set: eCalc lists cell types,
    the pack's S and P are the user's configuration."""
    out: dict[str, float | str] = {}
    for src, dst, scale in (("cell_capacity_mah", "capacity_mah", 1.0), ("ir_ohm", "ir_mohm_per_cell", 1000.0), ("v_cell", "v_nom_per_cell", 1.0),
                            ("c_cont", "c_rating_cont", 1.0), ("c_max", "c_rating_burst", 1.0), ("mass_g", "mass_g", 1.0)):
        v = _num(values.get(src))
        if v is None or v <= 0:
            continue
        out[dst] = round(v * scale, 6)
    _brand, _mpn, chem = split_battery_label(label)
    if chem:
        out["chemistry"] = chem
    return out


def _source(title: str):
    return make_source(ECALC_URL, ECALC_PUBLISHER, PublisherClass.PRO_DATABASE, Licence.PRIVATE_USE, title=title)


def _shoot(page: CalculatorPage, shots: Path | None, rec: CandidateRecord) -> None:
    if shots:
        png = page.screenshot()
        if png:
            p = shots / f"{rec.component_id()}.png"
            p.write_bytes(png)
            rec.notes.append(f"screenshot {p.name}")


def read_motor_records(page: CalculatorPage, delay_s: float = 1.5, limit: int | None = None, manufacturers: Iterable[str] | None = None,
                       motors: Iterable[str] | None = None, sleep: Callable[[float], None] = time.sleep, screenshot_dir: str | Path | None = None,
                       selectors: Mapping[str, str] = ECALC_SELECTORS, per_manufacturer: int | None = None,
                       targets: Iterable[MotorKey] | None = None) -> list[CandidateRecord]:
    """Drive the manufacturer and motor dropdowns and read each motor's fields into a CandidateRecord (licence private_use,
    derivation read_calculator). Targeted by design: without `manufacturers`, `motors`, `targets` or `limit` it refuses (the
    membership's 'extensive use' clause, docs/SOURCES.md). `targets` are the keys of the motors the catalogue holds
    (`calc_match.targets_for_calculator`, or `targets_from_candidates`): a manufacturer no target names is never selected, and a
    motor is selected only when its label (`<type> (<kv>)`) parses to a key that agrees with a target (`calc_match.keys_agree`);
    an empty list reads nothing. The filters combine. `per_manufacturer` caps each manufacturer so a total `limit` is shared
    between them instead of filling up on the first. Manufacturers are matched as eCalc spells them, case-insensitively; the
    record's brand is the catalogue's spelling (`catalogue_brand`). A screenshot per motor is the raw capture when
    `screenshot_dir` is given."""
    want_m = {m.strip().lower() for m in manufacturers} if manufacturers else None
    want_t = {m.strip().lower() for m in motors} if motors else None
    want_k = list(targets) if targets is not None else None
    if want_m is None and want_t is None and want_k is None and limit is None:
        raise ValueError("eCalc's membership forbids extensive use: pass a targeted list (manufacturers=, motors=, targets=) or a limit= (docs/SOURCES.md)")
    if want_k is not None and not want_k:
        return []  # no motor held, nothing to read
    target_brands = {k.brand for k in want_k} if want_k is not None else None
    source = _source("xcopterCalc motor database, read through the calculator UI")
    records: list[CandidateRecord] = []
    shots = Path(screenshot_dir) if screenshot_dir else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    for man in page.options(selectors["manufacturer_select"]):
        if not man.strip() or man.strip().lower() in ("select...", "custom"):
            continue
        if want_m is not None and man.strip().lower() not in want_m and catalogue_brand(man).lower() not in want_m:
            continue
        brand = catalogue_brand(man)
        if target_brands is not None and brand_key(brand) not in target_brands:
            continue
        page.select(selectors["manufacturer_select"], man)
        sleep(delay_s)
        n_here = 0
        for mot in page.options(selectors["motor_select"]):
            label = mot.strip()
            if not label or label.lower() == "custom":
                continue
            mpn, kv_shown, discontinued = split_motor_label(label)
            if want_t is not None and label.lower() not in want_t and mpn.lower() not in want_t and f"{man.strip()} {mpn}".lower() not in want_t:
                continue
            if want_k is not None:
                key = motor_key(brand, mpn, kv_shown)
                if not any(keys_agree(key, t) for t in want_k):
                    continue
            page.select(selectors["motor_select"], mot)
            sleep(delay_s)
            raw = {k: page.value(selectors[k]) for k in FIELD_KEYS}
            fields = motor_fields(raw)
            unmapped = {k: (raw.get(k) or "").strip() for k in UNMAPPED_KEYS if (raw.get(k) or "").strip()}
            rec = CandidateRecord(category="motor", brand=brand, mpn=mpn, name=f"{brand} {mpn}", fields=fields, unmapped=unmapped,
                                  derivation=Derivation.READ_CALCULATOR, source=source)
            rec.notes.append("read from eCalc xcopterCalc under a private-use membership; not for a public catalogue without eCalc's contract")
            rec.notes.append(f"eCalc label: {man.strip()} / {label}")
            if discontinued:
                rec.notes.append("marked discontinued by eCalc")
            if kv_shown is not None and "kv" in fields and abs(fields["kv"] - kv_shown) > 0.5:
                rec.notes.append(f"label KV {kv_shown:g} differs from the field KV {fields['kv']:g}")
            _shoot(page, shots, rec)
            records.append(rec)
            n_here += 1
            if limit and len(records) >= limit:
                return records
            if per_manufacturer and n_here >= per_manufacturer:
                break
    return records


def read_battery_records(page: CalculatorPage, delay_s: float = 1.5, limit: int | None = None, brands: Iterable[str] | None = None,
                         types: Iterable[str] | None = None, sleep: Callable[[float], None] = time.sleep, screenshot_dir: str | Path | None = None,
                         selectors: Mapping[str, str] = ECALC_BATTERY_SELECTORS) -> list[CandidateRecord]:
    """The same loop over the battery type dropdown. `brands` matches the brand eCalc's label starts with (Samsung, Molicel,
    A123); generic cell types (LiPo, HV-LiPo, NiMH) carry no brand and are read only when named in `types` or under a bare
    `limit`, as brand `generic`. Without `brands`, `types` or `limit` it refuses (the 'extensive use' clause)."""
    want_b = {b.strip().lower() for b in brands} if brands else None
    want_t = {t.strip().lower() for t in types} if types else None
    if want_b is None and want_t is None and limit is None:
        raise ValueError("eCalc's membership forbids extensive use: pass a targeted list (brands=, types=) or a limit= (docs/SOURCES.md)")
    source = _source("xcopterCalc battery cell database, read through the calculator UI")
    records: list[CandidateRecord] = []
    shots = Path(screenshot_dir) if screenshot_dir else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    for opt in page.options(selectors["type_select"]):
        label = opt.strip()
        if not label or label.lower() == "custom":
            continue
        brand, mpn, _chem = split_battery_label(label)
        by_type = want_t is not None and label.lower() in want_t
        by_brand = want_b is not None and brand is not None and brand.lower() in want_b
        if (want_t is not None or want_b is not None) and not (by_type or by_brand):
            continue
        page.select(selectors["type_select"], opt)
        sleep(delay_s)
        fields = battery_fields(label, {k: page.value(selectors[k]) for k in BATTERY_FIELD_KEYS})
        rec = CandidateRecord(category="battery", brand=brand or "generic", mpn=mpn, name=f"{brand} {mpn}" if brand else label, fields=fields,
                              derivation=Derivation.READ_CALCULATOR, source=source)
        rec.notes.append("read from eCalc xcopterCalc under a private-use membership; not for a public catalogue without eCalc's contract")
        rec.notes.append(f"eCalc cell type: {label}; values per cell; cells (S) and parallel count are the user's configuration, not set")
        if brand is None:
            rec.notes.append("eCalc generic cell type (chemistry, capacity, C rating), not a product")
        _shoot(page, shots, rec)
        records.append(rec)
        if limit and len(records) >= limit:
            break
    return records


def _check_block(page: LoginPage, what: str) -> None:
    reason = detect_block(None, page.title(), page.html())
    if reason:
        raise Blocked(f"eCalc {what}: {reason}; stopped, not fought (docs/ACQUISITION.md)")


def login(page: LoginPage, user: str, password: str, attempts: int = 2, delay_s: float = 1.5, sleep: Callable[[float], None] = time.sleep,
          screenshot_dir: str | Path | None = None, selectors: Mapping[str, str] = ECALC_LOGIN_SELECTORS) -> bool:
    """Log the membership in: open the home page, follow its Login link to the member form with the calculator as the return
    page, fill the two fields (the honeypot stays empty), submit, accept eCalc's "you are logged in" alert and verify the
    Logout link on the calculator page. Returns True when the persistent profile was already logged in (no form submitted).
    Stops with `Blocked` on a challenge or a CAPTCHA and with `LoginError` after `attempts` failures; it never loops."""
    page.open(ECALC_URL)
    _check_block(page, "calculator page")
    if page.exists(selectors["logged_in"]):
        return True
    shots = Path(screenshot_dir) if screenshot_dir else None
    for attempt in range(1, attempts + 1):
        page.open(ECALC_HOME_URL)
        _check_block(page, "home page")
        link = page.href(selectors["login_link"]) or ECALC_LOGIN_URL
        page.open(f"{link.split('?', 1)[0]}?{ECALC_URL}")
        _check_block(page, "login page")
        if page.exists(selectors["captcha"]):
            raise Blocked("eCalc login page shows a CAPTCHA; stopped, not fought (docs/ACQUISITION.md)")
        if not page.exists(selectors["form"]):
            raise LoginError(f"eCalc login form {selectors['form']} not found at {page.current_url()}: ECALC_LOGIN_SELECTORS need re-inspection")
        page.fill(selectors["username"], user)
        page.fill(selectors["password"], password)
        page.click(selectors["submit"])
        sleep(delay_s)
        page.accept_alert()
        page.open(ECALC_URL)
        _check_block(page, "calculator page after login")
        if page.exists(selectors["logged_in"]):
            return False
        if shots:
            shots.mkdir(parents=True, exist_ok=True)
            png = page.screenshot()
            if png:
                (shots / f"login_failed_attempt{attempt}.png").write_bytes(png)
    raise LoginError(f"eCalc login failed {attempts} times (no Logout link on the calculator page): check ECALC_USER and ECALC_PASSWORD "
                     "and the login selectors; not retried")


class UCCalculatorPage:
    """The real calculator through an undetected-chromedriver session (`rotorforge_scrape.browser.UCSession`): both the
    `CalculatorPage` and the `LoginPage` interface on one driver."""

    def __init__(self, session) -> None:
        self.session = session
        self.driver = session.driver

    def _el(self, selector: str):
        from selenium.webdriver.common.by import By

        return self.driver.find_element(By.CSS_SELECTOR, selector)

    def _els(self, selector: str):
        from selenium.webdriver.common.by import By

        return self.driver.find_elements(By.CSS_SELECTOR, selector)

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

    def open(self, url: str) -> None:
        self.accept_alert()
        self.driver.get(url)
        time.sleep(1.0)

    def exists(self, selector: str) -> bool:
        return bool(self._els(selector))

    def href(self, selector: str) -> str | None:
        els = self._els(selector)
        return els[0].get_attribute("href") if els else None

    def fill(self, selector: str, text: str) -> None:
        el = self._el(selector)
        el.clear()
        el.send_keys(text)

    def click(self, selector: str) -> None:
        self._el(selector).click()

    def accept_alert(self) -> str | None:
        try:
            alert = self.driver.switch_to.alert
            text = alert.text
            alert.accept()
            return text
        except Exception:
            return None

    def title(self) -> str:
        return self.driver.title or ""

    def html(self) -> str:
        return self.driver.page_source

    def current_url(self) -> str:
        return self.driver.current_url

    def close(self) -> None:
        self.accept_alert()
        self.session.close()


class FakeCalculatorPage:
    """A saved database for tests: {manufacturer: {motor label: {field: value}}} and {cell label: {field: value}} with the
    same dropdown semantics as the page (motor fields are the raw `inM*` strings, battery fields the raw `inB*` strings)."""

    def __init__(self, database: Mapping[str, Mapping[str, Mapping[str, str]]], batteries: Mapping[str, Mapping[str, str]] | None = None) -> None:
        self.db = database
        self.batteries = dict(batteries or {})
        self.manufacturer: str | None = None
        self.motor: str | None = None
        self.battery: str | None = None
        self.selections: list[tuple[str, str]] = []
        self.by_selector = {v: k for k, v in ECALC_SELECTORS.items()}
        self.by_battery_selector = {v: k for k, v in ECALC_BATTERY_SELECTORS.items()}

    def options(self, selector: str) -> list[str]:
        if selector == ECALC_SELECTORS["manufacturer_select"]:
            return ["select...", *self.db]
        if selector == ECALC_SELECTORS["motor_select"]:
            return ["custom", *(self.db[self.manufacturer] if self.manufacturer else [])]
        if selector == ECALC_BATTERY_SELECTORS["type_select"]:
            return ["custom", *self.batteries]
        raise KeyError(selector)

    def select(self, selector: str, label: str) -> None:
        self.selections.append((selector, label))
        if selector == ECALC_SELECTORS["manufacturer_select"]:
            self.manufacturer, self.motor = label, None
        elif selector == ECALC_SELECTORS["motor_select"]:
            self.motor = label
        elif selector == ECALC_BATTERY_SELECTORS["type_select"]:
            self.battery = label
        else:
            raise KeyError(selector)

    def value(self, selector: str) -> str | None:
        if selector in self.by_battery_selector and selector not in self.by_selector:
            return self.batteries[self.battery].get(self.by_battery_selector[selector]) if self.battery else None
        if self.manufacturer is None or self.motor is None:
            return None
        return self.db[self.manufacturer][self.motor].get(self.by_selector[selector])

    def screenshot(self) -> bytes | None:
        return b"\x89PNG fake"

    def close(self) -> None:
        return None


class FakeLoginPage(FakeCalculatorPage):
    """ecalc.ch's login flow for tests: the home page with its Login link, the member form, the alert after a good login and
    the Logout link on the calculator page once logged in. `captcha=True` puts a CAPTCHA frame on the form; `challenge=True`
    serves a challenge interstitial instead of the home page; `logged_in=True` starts with the profile's cookie still valid."""

    def __init__(self, user: str = "member", password: str = "secret", captcha: bool = False, challenge: bool = False, logged_in: bool = False,
                 database: Mapping[str, Mapping[str, Mapping[str, str]]] | None = None) -> None:
        super().__init__(database or {})
        self.user, self.password = user, password
        self.captcha, self.challenge, self.logged_in = captcha, challenge, logged_in
        self.url = ""
        self.fields: dict[str, str] = {}
        self.pending_alert: str | None = None
        self.visited: list[str] = []
        self.submits = 0
        self.alerts_accepted = 0

    def open(self, url: str) -> None:
        self.url = url
        self.visited.append(url)
        self.fields = {}

    def _on_login(self) -> bool:
        return "calcmember/login.php" in self.url

    def exists(self, selector: str) -> bool:
        s = ECALC_LOGIN_SELECTORS
        if selector == s["logged_in"]:
            return self.logged_in and self.url.startswith(ECALC_URL)
        if selector == s["captcha"]:
            return self.captcha and self._on_login()
        if selector in (s["form"], s["username"], s["password"], s["submit"]):
            return self._on_login()
        if selector == s["login_link"]:
            return self.url == ECALC_HOME_URL
        return False

    def href(self, selector: str) -> str | None:
        return f"https://www.ecalc.ch/calcmember/login.php?{ECALC_HOME_URL}" if self.exists(selector) else None

    def fill(self, selector: str, text: str) -> None:
        if not self._on_login():
            raise KeyError(selector)
        self.fields[selector] = text

    def click(self, selector: str) -> None:
        if selector != ECALC_LOGIN_SELECTORS["submit"] or not self._on_login():
            raise KeyError(selector)
        self.submits += 1
        s = ECALC_LOGIN_SELECTORS
        if self.fields.get(s["username"]) == self.user and self.fields.get(s["password"]) == self.password:
            self.logged_in = True
            self.pending_alert = "you are logged in - choose your calculator and language..."
            self.url = self.url.split("?", 1)[1] if "?" in self.url else ECALC_HOME_URL
        else:
            self.url = "https://www.ecalc.ch/calcmember/login.php?failed"

    def accept_alert(self) -> str | None:
        text, self.pending_alert = self.pending_alert, None
        if text:
            self.alerts_accepted += 1
        return text

    def title(self) -> str:
        if self.challenge and self.url == ECALC_HOME_URL:
            return "Just a moment..."
        return "eCalc Login" if self._on_login() else "eCalc - reliable electric drive simulations"

    def html(self) -> str:
        if self.challenge and self.url == ECALC_HOME_URL:
            return "<html><head><title>Just a moment...</title></head><body><script>cf-challenge-running</script></body></html>"
        body = "eCalc Login Username Password Remember Me Login" if self._on_login() else "xcopterCalc the most used setup tool " * 60
        return f"<html><head><title>{self.title()}</title></head><body>{body}</body></html>"

    def current_url(self) -> str:
        return self.url


def open_calculator(env: Mapping[str, str] | None = None, headed: bool = False, settings=None, page_factory: Callable[[], object] | None = None) -> CalculatorPage:
    """Open the logged-in calculator. With ECALC_USER and ECALC_PASSWORD set (the gate), the login is automated and headless:
    a UC session on the persistent profile, `login()`, then xcopterCalc. `page_factory` replaces the UC session (tests). The
    hand login (headed, the operator signs in and presses Enter) remains only for a run without the credentials."""
    require("ecalc", env)
    e = os.environ if env is None else env
    user, password = (e.get("ECALC_USER") or "").strip(), e.get("ECALC_PASSWORD") or ""
    from ..settings import ScrapeSettings

    settings = settings or ScrapeSettings.from_env(env)
    if page_factory is None:
        from ..browser import UCSession

        def page_factory() -> UCCalculatorPage:
            return UCCalculatorPage(UCSession(settings, headed=headed))

    page = page_factory()
    if user and password:
        try:
            login(page, user, password, screenshot_dir=Path(settings.raw_dir) / "ecalc")  # type: ignore[arg-type]
        except Exception:
            with contextlib.suppress(Exception):
                page.close()  # type: ignore[attr-defined]
            raise
        return page  # type: ignore[return-value]
    if not headed:
        page.close()  # type: ignore[attr-defined]
        raise RuntimeError("no ECALC_USER / ECALC_PASSWORD: the login would have to be done by hand in a headed run; set the credentials in .env instead")
    page.open(ECALC_HOME_URL)  # type: ignore[attr-defined]
    input("Log in to your eCalc membership in the browser window, then press Enter here: ")
    page.open(ECALC_URL)  # type: ignore[attr-defined]
    return page  # type: ignore[return-value]


def targets_from_candidates(directory: str | Path) -> list[MotorKey]:
    """The keys of the manufacturer motors held in a candidates directory (every `*.json` in the `write_candidates` format), for
    `read_motor_records(targets=)`: the next eCalc run reads exactly the motors the catalogue holds. Calculator, unsourced and
    other-category records are not targets (`calc_match.manufacturer_motors`)."""
    publisher_of: dict[str, PublisherClass] = {}
    records: list[dict] = []
    for f in sorted(Path(directory).glob("*.json")):
        sources, comps = read_candidates(f)
        publisher_of.update({s.id: s.publisher_class for s in sources})
        records.extend(comps)
    return targets_for_calculator(manufacturer_motors(records, publisher_of))


def read_motor_database(out_path: str | Path, delay_s: float = 1.5, limit: int | None = None, headed: bool = False, env: Mapping[str, str] | None = None,
                        page: CalculatorPage | None = None, manufacturers: Iterable[str] | None = None, motors: Iterable[str] | None = None,
                        screenshot_dir: str | Path | None = None, settings=None, per_manufacturer: int | None = None,
                        targets: Iterable[MotorKey] | None = None) -> Path:
    """Targeted eCalc motors -> a candidates file (`write_candidates` format, licence private_use). With `page` given (tests, or a
    session already open) the gate is not consulted; otherwise it opens the calculator headless behind the owner's membership.
    `targets` (the motors held, `targets_from_candidates`) select the entries as in `read_motor_records`."""
    own = page is None
    if page is None:
        page = open_calculator(env, headed, settings)
    try:
        records = read_motor_records(page, delay_s, limit, manufacturers, motors, screenshot_dir=screenshot_dir, per_manufacturer=per_manufacturer,
                                     targets=targets)
    finally:
        if own:
            page.close()
    write_candidates(records, out_path)
    return Path(out_path)


def read_battery_database(out_path: str | Path, delay_s: float = 1.5, limit: int | None = None, headed: bool = False, env: Mapping[str, str] | None = None,
                          page: CalculatorPage | None = None, brands: Iterable[str] | None = None, types: Iterable[str] | None = None,
                          screenshot_dir: str | Path | None = None, settings=None) -> Path:
    """Targeted eCalc battery cell types -> a candidates file (category battery, values per cell, `cells` unset). Same gate and
    session rules as `read_motor_database`."""
    own = page is None
    if page is None:
        page = open_calculator(env, headed, settings)
    try:
        records = read_battery_records(page, delay_s, limit, brands, types, screenshot_dir=screenshot_dir)
    finally:
        if own:
            page.close()
    write_candidates(records, out_path)
    return Path(out_path)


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
