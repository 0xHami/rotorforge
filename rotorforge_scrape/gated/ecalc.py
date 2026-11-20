"""eCalc xcopterCalc database reader (SCR-017, CAT-013) and xcopterCalc driven as a calculator for the engine's cross-check (PHY-004).

Gate: a paid eCalc membership on the owner's account (`require("ecalc")`). eCalc has no export and no API; its
database is visible one part at a time inside the calculator, so the reader logs in with the membership credentials from
the environment, headless, through undetected-chromedriver (the acquisition layer's browser, docs/ACQUISITION.md rule 11)
and reads the fields the page shows. The loop is written against the `CalculatorPage` and `LoginPage` interfaces, so it
runs in tests on fake pages with a saved database and on the KRC machine on the real calculator through `UCCalculatorPage`,
which keeps the session on eCalc's own hosts and takes every page and every navigation of it through the acquisition fetcher's
checks (the ecalc.ch register row, robots.txt or the row's robots_override, the host's pacing; SCR-049).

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
from dataclasses import asdict, dataclass, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

from rotorforge_engine.catalog.access import AccessRule, check_access
from rotorforge_engine.catalog.ingest.base import CandidateRecord, make_source, read_candidates, write_candidates
from rotorforge_engine.catalog.ingest.calc_match import MotorKey, brand_key, keys_agree, manufacturer_motors, motor_key, targets_for_calculator
from rotorforge_engine.schema.provenance import Derivation, Licence, PublisherClass, Source

from ..browser import Blocked, detect_block
from ..http import ForeignBody
from . import require

ECALC_HOSTS = ("ecalc.ch",)  # the hosts that speak for eCalc, a subdomain included: its register row's and the ecalc adapter's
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
# `<type> (<kv>)`; the discontinued mark `²` sits on the type before the bracket on the live page ("U8II Pro-100² (100)", read
# 2026-11-07), after it in older captures
MOTOR_LABEL = re.compile(r"^(?P<mpn>.*?)\s*(?P<disc>²)?\s*\((?P<kv>\d+(?:\.\d+)?)\)\s*(?P<disc_after>²)?\s*$")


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
    return m.group("mpn").strip(), float(m.group("kv")), bool(m.group("disc") or m.group("disc_after"))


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


def _checked_rows(page: object, register: Mapping[str, AccessRule] | None) -> Mapping[str, AccessRule] | None:
    """The register rows a record's source is read from: `register` when the caller gives one, else the rows of the register the
    page's own checks pass (`UCCalculatorPage.fetcher`: the acquisition register the session runs behind, `ACCESS_REGISTER`,
    SCR-049), so a record carries the row its read passed; None for a page without those checks (a fake page), and `_source`
    reads the register file."""
    if register is not None:
        return register
    return getattr(getattr(getattr(page, "fetcher", None), "register", None), "rules", None)


def _source(title: str, register: Mapping[str, AccessRule] | None = None) -> Source:
    """The eCalc source with the ecalc.ch register row on it (SCR-044): cost `membership` with its cost note, terms `api_only`,
    route `browser`, so the paid source is flagged on every record it feeds and `Catalogue.paid_sources()` lists it (DECISIONS.md
    §7). `register` defaults to `catalog_data/access_register.json`; a register without the row stops the read with
    `AccessDenied`, because a membership read without its row would be an unflagged cost."""
    rule = check_access(ECALC_URL, register)
    src = make_source(ECALC_URL, ECALC_PUBLISHER, PublisherClass.PRO_DATABASE, Licence.PRIVATE_USE, title=title)
    src.terms, src.cost, src.cost_note, src.robots, src.access = rule.terms, rule.cost, rule.cost_note, rule.robots, rule.access
    return src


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
                       targets: Iterable[MotorKey] | None = None, register: Mapping[str, AccessRule] | None = None) -> list[CandidateRecord]:
    """Drive the manufacturer and motor dropdowns and read each motor's fields into a CandidateRecord (licence private_use,
    derivation read_calculator, the ecalc.ch register row's cost and terms on its source: `_source`, from `register`, else the
    register the page's checks pass, else the access register file: `_checked_rows`). Targeted by design: without
    `manufacturers`, `motors`, `targets` or `limit` it refuses (the membership's 'extensive use' clause, docs/SOURCES.md).
    `targets` are the keys of the motors the catalogue holds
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
    source = _source("xcopterCalc motor database, read through the calculator UI", _checked_rows(page, register))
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
                         selectors: Mapping[str, str] = ECALC_BATTERY_SELECTORS, register: Mapping[str, AccessRule] | None = None) -> list[CandidateRecord]:
    """The same loop over the battery type dropdown. `brands` matches the brand eCalc's label starts with (Samsung, Molicel,
    A123); generic cell types (LiPo, HV-LiPo, NiMH) carry no brand and are read only when named in `types` or under a bare
    `limit`, as brand `generic`. Without `brands`, `types` or `limit` it refuses (the 'extensive use' clause). The source carries
    the ecalc.ch register row as in `read_motor_records`."""
    want_b = {b.strip().lower() for b in brands} if brands else None
    want_t = {t.strip().lower() for t in types} if types else None
    if want_b is None and want_t is None and limit is None:
        raise ValueError("eCalc's membership forbids extensive use: pass a targeted list (brands=, types=) or a limit= (docs/SOURCES.md)")
    source = _source("xcopterCalc battery cell database, read through the calculator UI", _checked_rows(page, register))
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


def ecalc_only(url: str, how: str) -> None:
    """Raise `ForeignBody` for a URL whose host is not one of eCalc's (`ECALC_HOSTS`, a subdomain included), with `how` (what
    became of the request): the membership's session reads eCalc's pages only and types its credentials into nothing else, so
    nothing another host serves is read as eCalc's (SCR-049). Checked before the fetcher's checks, so such a host takes no turn."""
    host = (urlsplit(url).hostname or "").lower()
    if not any(host == h or host.endswith("." + h) for h in ECALC_HOSTS):
        raise ForeignBody(f"{url}: {host or 'no host'} is not a host of eCalc ({', '.join(ECALC_HOSTS)}) and does not speak for it; {how}")


class UCCalculatorPage:
    """The real calculator through an undetected-chromedriver session (`rotorforge_scrape.browser.UCSession`): both the
    `CalculatorPage` and the `LoginPage` interface on one driver, behind the acquisition fetcher's checks (SCR-049). The session
    stays on eCalc's own hosts (`ecalc_only`), so everything it reads is eCalc's. A page the reader opens (the calculator, the
    home page, the login link read there) passes `fetcher.gate` before it is requested: the ecalc.ch register row, robots.txt
    for our user agent or the row's robots_override, the host's pacing turn. Chrome follows redirects, the login form's
    submission and the page's scripts by itself, so the session's `NavigationGuard` holds every other document request of the
    page, from before the first page until `close`, until `ecalc_only` and `fetcher.gate_next` pass it, and closes every page
    it opens before that page loads. A refused navigation is never requested; once one was refused in the main frame, or a page
    `open` reached ended where the checks refuse, every later call raises that refusal, so nothing the page shows after it is
    read. `sleep` is the settle wait after each page (injected in tests)."""

    def __init__(self, session, fetcher, sleep: Callable[[float], None] = time.sleep) -> None:
        self.session, self.driver, self.fetcher, self.sleep = session, session.driver, fetcher, sleep
        self.refusal: BaseException | None = None  # the checks refused the page where `open` ended
        self.guard = session.hold(self._next)

    def _next(self, url: str) -> None:
        """The checks for a document request the page makes by itself (a redirect, the login form's submission, a script, a
        frame): eCalc's own hosts, then the fetcher's register, robots and pacing."""
        how = f"the eCalc page was sent on to {url}, which was not requested"
        ecalc_only(url, how)
        self.fetcher.gate_next(url, how)

    def _page(self):
        """The driver, while no navigation of the page has been refused and no page it ended at was."""
        refusal = self.guard.refusal or self.refusal
        if refusal is not None:
            raise refusal
        return self.driver

    def _el(self, selector: str):
        from selenium.webdriver.common.by import By

        return self._page().find_element(By.CSS_SELECTOR, selector)

    def _els(self, selector: str):
        from selenium.webdriver.common.by import By

        return self._page().find_elements(By.CSS_SELECTOR, selector)

    def options(self, selector: str) -> list[str]:
        from selenium.webdriver.support.ui import Select

        return [o.text for o in Select(self._el(selector)).options]

    def select(self, selector: str, label: str) -> None:
        from selenium.webdriver.support.ui import Select

        Select(self._el(selector)).select_by_visible_text(label)

    def value(self, selector: str) -> str | None:
        return self._el(selector).get_attribute("value")

    def screenshot(self) -> bytes | None:
        """The page as a PNG, None when the driver cannot take one; a refusal raises, like every other read of the page."""
        driver = self._page()
        try:
            return driver.get_screenshot_as_png()
        except Exception:
            return None

    def open(self, url: str) -> None:
        """`url` through `ecalc_only` and `fetcher.gate` (a refusal propagates and nothing is requested), then in the browser,
        whose next navigations the guard holds. The announcement to the guard is withdrawn however `driver.get` ends, so a later
        request for `url` (a script's, a redirect's) is checked like any other. The page where it ended, when that is another
        web address, is checked again (eCalc's hosts, register and robots) before anything on it is read; a refusal there is
        kept, and every later call raises it. An address no request fetched (about:blank) came from no host and is not checked."""
        self._page()
        ecalc_only(url, "it was not opened")
        self.fetcher.gate(url)
        self.accept_alert()  # an alert that came up during the pacing wait
        self.guard.expect(url)
        try:
            self.driver.get(url)
        except Exception as e:  # the error page of a refused navigation, or no page at all
            if self.guard.refusal is not None:
                raise self.guard.refusal from e
            raise
        finally:
            self.guard.expect(None)
        self.sleep(1.0)
        final = self._page().current_url
        if final != url and urlsplit(final).scheme in ("http", "https"):
            how = f"the eCalc page ended at {final} from {url}; nothing it shows is read"
            try:
                ecalc_only(final, how)
                self.fetcher.gate_next(final, how, pace=False)
            except Exception as e:
                self.refusal = e
                raise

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
        self._el(selector).click()  # a navigation it starts (the login form's submission) waits for the guard

    def accept_alert(self) -> str | None:
        try:
            alert = self.driver.switch_to.alert
            text = alert.text
            alert.accept()
            return text
        except Exception:
            return None

    def title(self) -> str:
        return self._page().title or ""

    def html(self) -> str:
        return self._page().page_source

    def current_url(self) -> str:
        return self._page().current_url

    def close(self) -> None:
        """Leave the page for about:blank while the guard still holds it, lift the guard, close the session."""
        self.accept_alert()
        self.session.release(self.guard)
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


def uc_page_factory(settings, headed: bool = False, fetcher=None, sleep: Callable[[float], None] = time.sleep,
                    page_class: type[UCCalculatorPage] | None = None) -> Callable[[], UCCalculatorPage]:
    """A maker of the real calculator page (`page_class`, `UCCalculatorPage` when None; the calculator check's `UCXcopterPage`):
    a UC session on the persistent profile whose every page and navigation passes `fetcher`'s checks (by default the acquisition
    runtime's fetcher, `jobs.runtime(settings)`: the register, robots.txt read once a day per host, the pacer; SCR-049). When the
    page's guard cannot be set up nothing has been requested, and Chrome is closed before the error propagates."""
    from ..browser import UCSession
    from ..jobs import runtime

    checks = fetcher if fetcher is not None else runtime(settings).fetcher
    make = page_class or UCCalculatorPage

    def factory() -> UCCalculatorPage:
        session = UCSession(settings, headed=headed)
        try:
            return make(session, checks, sleep)
        except Exception:  # the guard could not be set up: nothing was requested, Chrome is closed
            session.close()
            raise

    return factory


def open_calculator(env: Mapping[str, str] | None = None, headed: bool = False, settings=None, page_factory: Callable[[], object] | None = None,
                    fetcher=None, sleep: Callable[[float], None] = time.sleep) -> CalculatorPage:
    """Open the logged-in calculator. With ECALC_USER and ECALC_PASSWORD set (the gate), the login is automated and headless:
    a UC session on the persistent profile, `login()`, then xcopterCalc, every page and navigation of it through `fetcher`'s
    checks (`UCCalculatorPage`; by default the acquisition runtime's fetcher, `jobs.runtime(settings)`: the register,
    robots.txt read once a day per host, the pacer). `page_factory` replaces the UC session (tests). The hand login (headed,
    the operator signs in and presses Enter) remains only for a run without the credentials, under the same checks. `sleep`
    is the login's and the page's own waits (injected in tests); the pacer's waits are the fetcher's."""
    require("ecalc", env)
    e = os.environ if env is None else env
    user, password = (e.get("ECALC_USER") or "").strip(), e.get("ECALC_PASSWORD") or ""
    from ..settings import ScrapeSettings

    settings = settings or ScrapeSettings.from_env(env)
    if page_factory is None:
        page_factory = uc_page_factory(settings, headed, fetcher, sleep)
    page = page_factory()
    if user and password:
        try:
            login(page, user, password, sleep=sleep, screenshot_dir=Path(settings.raw_dir) / "ecalc")  # type: ignore[arg-type]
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


# ---------------------------------------------------------------- xcopterCalc as a calculator (PHY-004)
# The engine's main independent check: the calculator and the engine get identical inputs and their outputs are compared
# (`rotorforge_engine.calculator_check`). `run_calculation` fills the calculator's inputs for one `CalculatorSetup`, reads
# back what the calculator holds in its input fields (the database values it filled in for the motor, cell, controller and
# propeller type, and our own entries as it kept them), presses calculate and reads every result field with its label and unit as
# the page prints them. Input names as read on the logged-in page on 2026-11-07 (`catalog_data/raw/ecalc/xcoptercalc_dom.json`,
# re-read on the live run of the same day: `calculator_dom_2026-11-07.json`, kept as the structural fixture
# `tests_scrape/fixtures/ecalc.ch/calculator_structure_2026-11-07_excerpt.json`). Text fields are typed and then left (Tab), which fires the page's own change handler
# (its number check and unit conversion); dropdowns are chosen by their visible label. A result row is three spans: `lbl<X>` the
# label, `out<X>` the value, `u<X>` the unit.

def _sel(name: str) -> str:
    return f"[name='{name}']"


ECALC_CALC_SELECTORS = {
    "weight": "input[name='inGWeight']", "weight_mode": "select[name='inGWeightCalc']", "rotors": "input[name='inGRotors']", "config": "select[name='inGConfig']",
    "frame_mm": "input[name='inGFrame']", "tilt": "select[name='inGTilt']", "elevation_m": "input[name='inGElevation']", "temperature_c": "input[name='inGTemp']",
    "pressure_hpa": "input[name='inGPressure']", "motor_cooling": "select[name='inGMotorCooling']",
    "battery_cell": "select[name='inBCell']", "charge_state": "select[name='inBChargeState']", "cells_s": "input[name='inBS']", "cells_p": "input[name='inBP']",
    "max_discharge": "select[name='inBDisc']",
    "esc_type": "select[name='inEType']",
    "acc_current_a": "input[name='inACurrent']", "acc_weight_g": "input[name='inAWeight']",
    "motor_manufacturer": "select[name='inMManufacturer']", "motor_type": "select[name='inMType']",
    "prop_type": "select[name='inPType']", "prop_twist": "select[name='inPTwist']", "prop_diameter_in": "input[name='inPDiameter']",
    "prop_pitch_in": "input[name='inPPitch']", "prop_blades": "input[name='inPBlades']", "gear_ratio": "input[name='inPGearRatio']",
    "calculate": "input[name='btnCalculate']",
}

# What the calculator holds in its input fields when it calculates: section -> our name -> element name.
ECALC_READBACK: dict[str, dict[str, str]] = {
    "motor": {"kv": "inMKv", "io_a": "inMIo", "io_at_v": "inMVIo", "limit": "inMLimit", "limit_type": "inMLimitType", "rm_ohm": "inMRi", "case_length_mm": "inMLength",
              "poles": "inMPoles", "mass_g": "inMWeight"},
    "propeller": {"diameter_in": "inPDiameter", "pitch_in": "inPPitch", "blades": "inPBlades", "pconst": "inPConst", "tconst": "inTConst", "gear_ratio": "inPGearRatio"},
    "battery": {"cells_s": "inBS", "cells_p": "inBP", "cell_capacity_mah": "inBCellCap", "capacity_mah": "inBCap", "ir_ohm": "inBRi", "v_cell": "inBVcell", "c_cont": "inBCcont",
                "c_max": "inBCmax", "mass_g": "inBWeight", "max_discharge": "inBDisc"},
    "esc": {"cont_current_a": "inEContCurrent", "max_current_a": "inEMaxCurrent", "ri_ohm": "inERi", "mass_g": "inEWeight"},
    "accessories": {"current_a": "inACurrent", "mass_g": "inAWeight"},
    "general": {"weight_g": "inGWeight", "rotors": "inGRotors", "frame_mm": "inGFrame", "elevation_m": "inGElevation", "temperature_c": "inGTemp", "pressure_hpa": "inGPressure"},
}
# Dropdowns whose visible label is kept with the read-back (the option value stays in `inputs_raw`).
ECALC_READBACK_LABELS: dict[str, dict[str, str]] = {
    "motor": {"manufacturer": "inMManufacturer", "type": "inMType", "cooling": "inGMotorCooling"},
    "propeller": {"type": "inPType", "twist": "inPTwist"},
    "battery": {"cell": "inBCell", "charge_state": "inBChargeState", "discharge_label": "inBDisc"},
    "esc": {"type": "inEType"},
    "general": {"weight_mode": "inGWeightCalc", "config": "inGConfig", "tilt": "inGTilt"},
}
CALC_SOURCE_NOTE = "read from eCalc xcopterCalc under the owner's private-use membership; not for a public catalogue without eCalc's contract"
_NUMBER = re.compile(r"^[+-]?\d+(?:\.\d+)?$")


class CalculatorInputError(RuntimeError):
    """The calculator holds another value than the one asked (its own number check put a value back, or a dropdown kept another
    entry): the inputs would not be identical, so nothing is calculated."""


@dataclass(frozen=True)
class CalculatorSetup:
    """One xcopterCalc calculation as asked: the motor, propeller type, cell type and controller as eCalc names them in its dropdowns,
    the propeller size, cells in series and parallel, the weight and how eCalc reads it (`incl. Drive`: the all-up weight; `w/o
    Battery`; `w/o Drive`), rotors and their arrangement, frame size, field elevation, air temperature, QNH pressure, charge state,
    maximum discharge (a fraction), motor cooling, propeller twist, tilt limit and the accessory load. The defaults are eCalc's own
    defaults except elevation (0 m) and the accessory load (none); every one is recorded with the result. `key` names the result
    file; `purpose` says why the setup is in the run."""

    key: str
    motor_manufacturer: str
    motor_type: str
    prop_type: str
    prop_diameter_in: float
    prop_pitch_in: float
    prop_blades: int
    battery_cell: str
    cells_s: int
    esc_type: str
    weight_g: float
    cells_p: int = 1
    weight_mode: str = "incl. Drive"
    rotors: int = 4
    config: str = "flat"
    frame_mm: float | None = None
    elevation_m: float = 0.0
    temperature_c: float = 25.0
    pressure_hpa: float = 1013.0
    charge_state: str = "normal"
    max_discharge: float = 0.85
    motor_cooling: str = "good"
    prop_twist: str = "0°"
    tilt_limit: str = "no limit"
    accessory_current_a: float = 0.0
    accessory_weight_g: float = 0.0
    purpose: str = ""

    def __post_init__(self) -> None:
        if not self.key.strip():
            raise ValueError("a calculator setup needs a key (it names the result file)")
        if not 0.0 < self.max_discharge <= 1.0:
            raise ValueError(f"max_discharge is a fraction of the capacity (eCalc's 85 % is 0.85), not {self.max_discharge}")
        if min(self.prop_diameter_in, self.prop_pitch_in, self.weight_g) <= 0 or min(self.cells_s, self.cells_p, self.rotors, self.prop_blades) < 1:
            raise ValueError(f"{self.key}: sizes, weight, cells, rotors and blades must be positive")

    @property
    def motor_brand(self) -> str:
        """The catalogue's spelling of eCalc's manufacturer label (KDEDirect -> KDE Direct)."""
        return catalogue_brand(self.motor_manufacturer)

    @property
    def motor_mpn(self) -> str:
        """eCalc's motor label without the KV it carries in brackets."""
        return split_motor_label(self.motor_type)[0]

    @property
    def motor_kv(self) -> float | None:
        return split_motor_label(self.motor_type)[1]

    @property
    def discharge_label(self) -> str:
        return f"{round(self.max_discharge * 100):d}%"

    def to_dict(self) -> dict:
        return asdict(self) | {"motor_brand": self.motor_brand, "motor_mpn": self.motor_mpn, "motor_kv": self.motor_kv}

    @classmethod
    def from_dict(cls, d: Mapping) -> CalculatorSetup:
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})


class XcopterPage(Protocol):
    """What `run_calculation` needs from the calculator page: the dropdowns, typing, the button, the alert, the result spans and the
    session state."""

    def options(self, selector: str) -> list[str]: ...

    def select(self, selector: str, label: str) -> None: ...

    def selected_label(self, selector: str) -> str | None: ...

    def value(self, selector: str) -> str | None: ...

    def fill(self, selector: str, text: str) -> None: ...

    def click(self, selector: str) -> None: ...

    def accept_alert(self) -> str | None: ...

    def results(self) -> list[dict]: ...

    def exists(self, selector: str) -> bool: ...

    def title(self) -> str: ...

    def html(self) -> str: ...

    def screenshot(self) -> bytes | None: ...


def result_number(text: str | None) -> float | None:
    """A printed result value -> its number; a dash, an empty cell or anything but one plain number is None (the text is kept)."""
    s = (text or "").strip()
    return float(s) if _NUMBER.match(s) else None


_ACCURACY = re.compile(r"Accuracy:\s*(?:</span>)?\s*\+/-\s*(\d+(?:\.\d+)?)\s*%", re.I)


def stated_accuracy(html: str) -> float | None:
    """The accuracy the calculator page states for its own results ("all data without guarantee - Accuracy: +/-15%" in its
    `td.accuracy` cell, read on 2026-11-07) as a fraction; None when the page states none."""
    m = _ACCURACY.search(html or "")
    return float(m.group(1)) / 100.0 if m else None


def _fmt(x: float) -> str:
    return f"{x:g}" if abs(x) < 1e6 else str(x)


def _ensure_session(page: XcopterPage, when: str) -> None:
    reason = detect_block(None, page.title(), page.html())
    if reason:
        raise Blocked(f"eCalc {when}: {reason}; stopped, not fought (docs/ACQUISITION.md)")
    if not page.exists(ECALC_LOGIN_SELECTORS["logged_in"]):
        raise LoginError(f"eCalc {when}: the calculator page is logged out (no Logout link); stopped, nothing kept from this calculation")


def _choose(page: XcopterPage, selector: str, label: str) -> None:
    opts = page.options(selector)
    hit = next((o for o in opts if o.strip() == label.strip()), None)
    if hit is None:
        raise ValueError(f"eCalc lists no '{label}' in {selector} ({len(opts)} options read)")
    page.select(selector, hit)


def _alerts(page: XcopterPage, into: list[str]) -> None:
    for _ in range(5):  # the page raises at most one dialog per action; five is never reached on a sane page
        text = page.accept_alert()
        if not text:
            return
        into.append(text.strip())


def read_inputs(page: XcopterPage) -> tuple[dict[str, dict], dict[str, str | None]]:
    """What the calculator holds in its input fields: (by section, numbers under our names and dropdown labels; raw strings by
    element name). Motor values go through `motor_fields` (a blank field is absent, the limit becomes max_current_a or max_power_w
    by its unit); every other field is its number, or absent when blank."""
    raw: dict[str, str | None] = {}
    out: dict[str, dict] = {}
    for section, names in ECALC_READBACK.items():
        vals = {ours: page.value(_sel(name)) for ours, name in names.items()}
        raw.update({name: vals[ours] for ours, name in names.items()})
        if section == "motor":
            sec: dict = dict(motor_fields(vals))
            for extra in ("poles", "case_length_mm"):
                v = _num(vals.get(extra))
                if v is not None and v > 0:
                    sec[extra] = v
        else:
            sec = {ours: v for ours, v in ((o, _num(vals[o])) for o in names) if v is not None}
        for ours, name in ECALC_READBACK_LABELS.get(section, {}).items():
            sec[ours] = page.selected_label(_sel(name))
        out[section] = sec
    return out, raw


def run_calculation(page: XcopterPage, setup: CalculatorSetup, delay_s: float = 1.0, sleep: Callable[[float], None] = time.sleep,
                    screenshot_dir: str | Path | None = None, selectors: Mapping[str, str] = ECALC_CALC_SELECTORS) -> dict:
    """One calculation, human-paced (`delay_s` after each dropdown choice and after the typing): the motor (manufacturer first, its
    type list fills after), propeller type and twist, cell type, charge state and maximum discharge, controller, weight mode,
    arrangement, tilt limit and cooling; then the typed fields; then a read-back that must show exactly what was asked
    (`CalculatorInputError` otherwise, before calculating); then calculate, the page's dialogs (kept in `alerts`), a session check
    (`LoginError` when logged out, `Blocked` on a challenge: stopped, never fought) and every result span. Returns the saved form
    (`rotorforge_engine.calculator_check.RESULT_FORMAT`): setup, date, source (licence private_use, derivation
    read_calculator), inputs read back, raw input strings, results by element id with label, value, unit and number, alerts."""
    from rotorforge_engine.calculator_check import RESULT_FORMAT

    s = selectors
    alerts: list[str] = []
    _ensure_session(page, "before the calculation")
    chosen: list[tuple[str, str]] = []

    def choose(key: str, label: str, wait: bool = True) -> None:
        _choose(page, s[key], label)
        chosen.append((s[key], label))
        _alerts(page, alerts)
        if wait:
            sleep(delay_s)

    choose("motor_manufacturer", setup.motor_manufacturer)
    choose("motor_type", setup.motor_type)
    choose("prop_type", setup.prop_type)
    choose("prop_twist", setup.prop_twist, wait=False)
    choose("battery_cell", setup.battery_cell)
    choose("charge_state", setup.charge_state, wait=False)
    choose("max_discharge", setup.discharge_label, wait=False)
    choose("esc_type", setup.esc_type)
    for key, label in (("weight_mode", setup.weight_mode), ("config", setup.config), ("tilt", setup.tilt_limit), ("motor_cooling", setup.motor_cooling)):
        choose(key, label, wait=False)
    typed: list[tuple[str, float]] = [(s["weight"], setup.weight_g), (s["rotors"], setup.rotors), (s["elevation_m"], setup.elevation_m), (s["temperature_c"], setup.temperature_c),
                                      (s["pressure_hpa"], setup.pressure_hpa), (s["cells_s"], setup.cells_s), (s["cells_p"], setup.cells_p),
                                      (s["prop_diameter_in"], setup.prop_diameter_in), (s["prop_pitch_in"], setup.prop_pitch_in), (s["prop_blades"], setup.prop_blades),
                                      (s["gear_ratio"], 1.0), (s["acc_current_a"], setup.accessory_current_a), (s["acc_weight_g"], setup.accessory_weight_g)]
    if setup.frame_mm is not None:
        typed.append((s["frame_mm"], setup.frame_mm))
    for sel, x in typed:
        page.fill(sel, _fmt(float(x)))
        _alerts(page, alerts)
    sleep(delay_s)
    wrong = [f"{sel} asked {_fmt(float(x))} shows {page.value(sel)!r}" for sel, x in typed
             if (v := _num(page.value(sel))) is None or abs(v - float(x)) > 1e-9 * max(1.0, abs(float(x)))]
    wrong += [f"{sel} asked '{label}' shows {page.selected_label(sel)!r}" for sel, label in chosen if (page.selected_label(sel) or "").strip() != label.strip()]
    if wrong:
        raise CalculatorInputError(f"eCalc kept other values than asked for {setup.key}: " + "; ".join(wrong) + " (alerts: " + ("; ".join(alerts) or "none") + ")")
    inputs, raw = read_inputs(page)
    page.click(s["calculate"])
    sleep(delay_s)
    _alerts(page, alerts)
    _ensure_session(page, "after the calculation")
    results = {}
    for span in page.results():
        sid = str(span.get("id") or "").strip()
        if not sid:
            continue
        value = (span.get("value") or "").strip()
        label = span.get("label")
        unit = span.get("unit")
        results[sid] = {"label": label.strip() if isinstance(label, str) else None, "value": value, "unit": unit.strip() if isinstance(unit, str) else None,
                        "number": result_number(value)}
    notes: list[str] = []
    if screenshot_dir:
        shots = Path(screenshot_dir)
        shots.mkdir(parents=True, exist_ok=True)
        png = page.screenshot()
        if png:
            (shots / f"calc_{setup.key}.png").write_bytes(png)
            notes.append(f"screenshot calc_{setup.key}.png in the raw captures (not kept with the numbers)")
    now = datetime.now(UTC)
    return {"format": RESULT_FORMAT, "key": setup.key, "date": now.date().isoformat(), "read_at": now.isoformat(timespec="seconds"),
            "source": {"publisher": ECALC_PUBLISHER, "url": ECALC_URL, "calculator": "xcopterCalc", "publisher_class": PublisherClass.PRO_DATABASE.value,
                       "licence": Licence.PRIVATE_USE.value, "derivation": Derivation.READ_CALCULATOR.value, "note": CALC_SOURCE_NOTE},
            "setup": setup.to_dict(), "inputs": inputs, "inputs_raw": raw, "results": results, "alerts": alerts, "notes": notes}


class UCXcopterPage(UCCalculatorPage):
    """The real calculator through the UC session, with what a calculation needs beyond the reader: typing that fires the page's
    change handler (select the field, type, Tab), the selected label of a dropdown and every result span in one script. It reads
    the page as the reader does, behind the same checks (SCR-049): after a refusal nothing more is read."""

    RESULTS_JS = ("return Array.from(document.querySelectorAll(\"span[id^='out']\")).map(function (el) {"
                  " var k = el.id.slice(3), l = document.getElementById('lbl' + k), u = document.getElementById('u' + k);"
                  " return {id: el.id, value: el.textContent, label: l ? l.textContent : null, unit: u ? u.textContent : null}; });")

    def fill(self, selector: str, text: str) -> None:
        from selenium.webdriver.common.keys import Keys

        el = self._el(selector)
        self._page().execute_script("arguments[0].scrollIntoView({block: 'center'});", el)
        el.click()
        el.send_keys(Keys.CONTROL, "a")
        el.send_keys(text)
        el.send_keys(Keys.TAB)

    def selected_label(self, selector: str) -> str | None:
        from selenium.webdriver.support.ui import Select

        try:
            return Select(self._el(selector)).first_selected_option.text
        except Exception:
            return None

    def click(self, selector: str) -> None:
        el = self._el(selector)
        self._page().execute_script("arguments[0].scrollIntoView({block: 'center'});", el)
        el.click()  # a navigation it starts waits for the guard

    def results(self) -> list[dict]:
        return list(self._page().execute_script(self.RESULTS_JS) or [])


# eCalc's generic controller types in the `inEType` dropdown are named by their current, "max 20A" (read on 2026-11-07: fifteen of
# them, 10 A to 300 A, before the branded controllers). PHY-012 takes the resistance of an ESC without a sourced one from them.
GENERIC_CONTROLLER = re.compile(r"^max\s*(\d+(?:\.\d+)?)\s*A$")


def read_controller_types(page: XcopterPage, delay_s: float = 5.0, settle_s: float = 1.5, settle_reads: int = 3,
                          sleep: Callable[[float], None] = time.sleep, selectors: Mapping[str, str] = ECALC_CALC_SELECTORS) -> dict:
    """eCalc's generic controller classes (the `inEType` entries named "max <N>A") with what the calculator fills into the controller
    fields when each is chosen: continuous and maximum current, resistance (`inERi`) and mass, as numbers and as the raw strings.
    The branded controllers of the same dropdown are counted, not read: the engine's table is by current class (PHY-012). One
    choice at a time, `delay_s` before each; the page's change handler fills the fields after the choice, so the fields are read
    `settle_s` later and read again (at most `settle_reads` times) until the continuous current shows the class's own current. A row
    whose current never does is kept with `settled` False: it may hold the previous entry's values. The session is checked before and
    after (`LoginError` when logged out, `Blocked` on a challenge: stopped, never fought); a choice the page does not keep raises
    `CalculatorInputError`. Returns {date, read_at, source, options, generic, classes: [{type, current_class_a, cont_current_a,
    max_current_a, ri_ohm, mass_g, raw, settled}], alerts}."""
    _ensure_session(page, "before reading the controller types")
    sel = selectors["esc_type"]
    options = page.options(sel)
    generic = [o for o in options if GENERIC_CONTROLLER.match(o.strip())]
    alerts: list[str] = []
    classes: list[dict] = []
    for label in generic:
        sleep(delay_s)
        page.select(sel, label)
        _alerts(page, alerts)
        if (page.selected_label(sel) or "").strip() != label.strip():
            raise CalculatorInputError(f"eCalc kept {page.selected_label(sel)!r} after '{label}' was chosen in {sel}")
        m = GENERIC_CONTROLLER.match(label.strip())
        current = float(m.group(1)) if m else None
        raw: dict[str, str | None] = {}
        nums: dict[str, float | None] = {}
        for _ in range(max(1, settle_reads)):
            sleep(settle_s)
            raw = {name: page.value(_sel(name)) for name in ECALC_READBACK["esc"].values()}
            nums = {ours: _num(raw[name]) for ours, name in ECALC_READBACK["esc"].items()}
            if nums.get("cont_current_a") == current:
                break
        classes.append({"type": label.strip(), "current_class_a": current, **nums, "raw": raw, "settled": nums.get("cont_current_a") == current})
    _ensure_session(page, "after reading the controller types")
    now = datetime.now(UTC)
    return {"date": now.date().isoformat(), "read_at": now.isoformat(timespec="seconds"),
            "source": {"publisher": ECALC_PUBLISHER, "url": ECALC_URL, "calculator": "xcopterCalc", "publisher_class": PublisherClass.PRO_DATABASE.value,
                       "licence": Licence.PRIVATE_USE.value, "derivation": Derivation.READ_CALCULATOR.value, "note": CALC_SOURCE_NOTE},
            "options": len(options), "generic": len(generic), "classes": classes, "alerts": alerts}


class FakeXcopterPage:
    """xcopterCalc for tests: the motor database ({manufacturer: {label: {inM* name: raw string}}}), the cell, controller and
    propeller-type databases in the same raw form, the fixed dropdowns with eCalc's labels and option values, eCalc's default field
    values, and `compute(state) -> {result id: (label, value, unit)}` standing in for the calculation. `refuse` maps a selector to
    the value the page's own check puts back; `alert_on_calculate`, `logout_after` and `challenge_after` stage what a real session
    can do."""

    TEXT_DEFAULTS = {"inGWeight": "850", "inGRotors": "4", "inGFrame": "400", "inGElevation": "500", "inGTemp": "25", "inGPressure": "1013", "inBS": "3", "inBP": "1",
                     "inACurrent": "0", "inAWeight": "0", "inPDiameter": "10", "inPPitch": "4.7", "inPBlades": "2", "inPConst": "1.2", "inTConst": "1.0", "inPGearRatio": "1"}
    FIXED = {"inGWeightCalc": [("AUW", "incl. Drive"), ("BAT", "w/o Battery"), ("SUM", "w/o Drive")], "inGConfig": [("flat", "flat"), ("coax", "coaxial")],
             "inGTilt": [("90", "no limit")] + [(str(a), f"{a}°") for a in (10, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80)],
             "inBChargeState": [("6", "full"), ("0", "normal"), ("-6", "low")], "inBDisc": [(f"{p / 100:.2f}", f"{p}%") for p in range(10, 105, 5)],
             "inGMotorCooling": [("excellent", "excellent"), ("good", "good"), ("medium", "medium"), ("poor", "poor"), ("verypoor", "very poor")],
             "inPTwist": [("7", "+7.0°"), ("6", "+6.0°"), ("5", "+5.0°"), ("4", "+4.0°"), ("3.5", "+3.5°"), ("3", "+3.0°"), ("2.5", "+2.5°"), ("2", "+2.0°"), ("0", "0°"),
                          ("-2.5", "-2.5°"), ("-5", "-5.0°"), ("-7", "-7.0°")],
             "inMLimitType": [("A", "A"), ("W", "W")]}
    FIXED_DEFAULTS = {"inGWeightCalc": "incl. Drive", "inGConfig": "flat", "inGTilt": "no limit", "inBChargeState": "normal", "inBDisc": "85%", "inGMotorCooling": "good",
                      "inPTwist": "0°", "inMLimitType": "W"}
    _NAME = re.compile(r"name='([^']+)'")

    def __init__(self, motors: Mapping[str, Mapping[str, Mapping[str, str]]], cells: Mapping[str, Mapping[str, str]], escs: Mapping[str, Mapping[str, str]],
                 props: Mapping[str, Mapping[str, str]], compute: Callable[[dict], Mapping[str, tuple[str | None, str, str | None]]], refuse: Mapping[str, str] | None = None,
                 alert_on_calculate: str | None = None, logged_in: bool = True, logout_after: int | None = None, challenge_after: int | None = None) -> None:
        self.motors, self.cells, self.escs, self.props, self.compute = motors, cells, escs, props, compute
        self.refuse = {self._name(k): v for k, v in (refuse or {}).items()}
        self.alert_on_calculate, self.logged_in, self.logout_after, self.challenge_after = alert_on_calculate, logged_in, logout_after, challenge_after
        self.fields: dict[str, str] = dict(self.TEXT_DEFAULTS)
        self.chosen: dict[str, str] = dict(self.FIXED_DEFAULTS) | {"inMManufacturer": "select...", "inMType": "custom", "inBCell": "custom", "inEType": "custom", "inPType": "custom"}
        self.spans: dict[str, tuple[str | None, str, str | None]] = {}
        self.selections: list[tuple[str, str]] = []
        self.calculations = 0
        self.challenged = False
        self.pending_alert: str | None = None

    def _name(self, selector: str) -> str:
        m = self._NAME.search(selector)
        if not m:
            raise KeyError(selector)
        return m.group(1)

    def options(self, selector: str) -> list[str]:
        n = self._name(selector)
        if n == "inMManufacturer":
            return ["select...", *self.motors]
        if n == "inMType":
            return ["custom", *self.motors.get(self.chosen["inMManufacturer"], {})]
        if n == "inBCell":
            return ["custom", *self.cells]
        if n == "inEType":
            return ["custom", *self.escs]
        if n == "inPType":
            return ["custom", *self.props]
        if n in self.FIXED:
            return [label for _v, label in self.FIXED[n]]
        raise KeyError(selector)

    def select(self, selector: str, label: str) -> None:
        n = self._name(selector)
        if label not in self.options(selector):
            raise KeyError(label)
        self.selections.append((selector, label))
        self.chosen[n] = label
        if n == "inMManufacturer":
            self.chosen["inMType"] = "custom"
        elif n == "inMType":
            raw = dict(self.motors[self.chosen["inMManufacturer"]][label])
            if "inMLimitType" in raw:
                self.chosen["inMLimitType"] = raw.pop("inMLimitType")
            self.fields.update(raw)
        elif n == "inBCell":
            self.fields.update(self.cells[label])
            self._capacity()
        elif n == "inEType":
            self.fields.update(self.escs[label])
        elif n == "inPType":
            self.fields.update(self.props[label])

    def _capacity(self) -> None:
        cap, p = _num(self.fields.get("inBCellCap")), _num(self.fields.get("inBP"))
        self.fields["inBCap"] = _fmt(cap * p) if cap is not None and p is not None else ""

    def selected_label(self, selector: str) -> str | None:
        return self.chosen.get(self._name(selector))

    def value(self, selector: str) -> str | None:
        n = self._name(selector)
        if n in self.FIXED:
            return next(v for v, label in self.FIXED[n] if label == self.chosen[n])
        if n in self.chosen:
            return self.chosen[n]
        return self.fields.get(n, "")

    def fill(self, selector: str, text: str) -> None:
        n = self._name(selector)
        self.fields[n] = self.refuse.get(n, text)
        if n in ("inBP", "inBCellCap"):
            self._capacity()

    def click(self, selector: str) -> None:
        if self._name(selector) != "btnCalculate":
            raise KeyError(selector)
        self.calculations += 1
        self.spans = dict(self.compute({"fields": dict(self.fields), "chosen": dict(self.chosen)}))
        if self.alert_on_calculate:
            self.pending_alert = self.alert_on_calculate
        if self.logout_after is not None and self.calculations >= self.logout_after:
            self.logged_in = False
        if self.challenge_after is not None and self.calculations >= self.challenge_after:
            self.challenged = True

    def accept_alert(self) -> str | None:
        text, self.pending_alert = self.pending_alert, None
        return text

    def results(self) -> list[dict]:
        return [{"id": k, "label": lab, "value": val, "unit": unit} for k, (lab, val, unit) in self.spans.items()]

    def exists(self, selector: str) -> bool:
        if selector == ECALC_LOGIN_SELECTORS["logged_in"]:
            return self.logged_in
        return False

    def title(self) -> str:
        return "Just a moment..." if self.challenged else "eCalc - xcopterCalc - the most reliable Multicopter Calculator on the Web"

    def html(self) -> str:
        if self.challenged:
            return "<html><head><title>Just a moment...</title></head><body><script>cf-challenge-running</script></body></html>"
        return f"<html><head><title>{self.title()}</title></head><body>{'xcopterCalc Member Full Version General Battery Cell Controller Motor Propeller ' * 30}</body></html>"

    def screenshot(self) -> bytes | None:
        return b"\x89PNG fake"

    def close(self) -> None:
        return None
