"""PHY-004: the engine's main independent check, run and reported.

`run_setups` drives a list of `ecalc.CalculatorSetup` through the logged-in xcopterCalc one calculation at a time, paced by the
acquisition layer's own `Pacer` for eCalc's host class (docs/ACQUISITION.md, Pacing: a database host gets one request at a time,
a jittered 5 to 10 s between requests and a daily page budget of 200; `ScrapeSettings` holds the figures, `host_class_of` the
class). Each calculation is one request against that budget; a run larger than what is left of the day's budget is refused before
the page is touched, because the membership forbids "extensive use" (docs/SOURCES.md). Each result is saved as it arrives (numbers
with the date, the setup and the inputs read back, never a screenshot) to `<out>/<key>.json`, so a stop keeps what was done; a
logout or a challenge blocks the host in the pacer, stops the run and is raised, never fought.

`validation_report` runs the engine on exactly the calculator's inputs (`rotorforge_engine.calculator_check`), with the published
thrust tables of the sourced candidates (`published_motors`) and published propeller coefficients (`uiuc_propeller`) as the engine
would use them in a build, counts the residuals within the accuracy the calculator page states for itself (`ecalc.stated_accuracy`)
and states PHY-004's acceptance (`calculator_check.acceptance`); for a setup whose purpose cites a mission profile it records what
that profile states, so a setup at a profile's propeller size is never read as an engine build of the profile.

    python -m rotorforge_scrape.gated.ecalc_check run --setups setups.json --out tests/fixtures/ecalc
    python -m rotorforge_scrape.gated.ecalc_check report --results tests/fixtures/ecalc --candidates tests/fixtures/ecalc/published \\
        --uiuc tests_scrape/fixtures/m-selig.ae.illinois.edu/apcsf_8x3.8_static_2777rd.txt=https://m-selig.ae.illinois.edu/props/volume-1/data/apcsf_8x3.8_static_2777rd.txt@2026-11-07 \\
        --page tests_scrape/fixtures/ecalc.ch/xcoptercalc_accuracy_2026-11-07_excerpt.html --date 2026-11-07 \\
        --out catalog_data/reports/validation_ecalc_2026-11-07.json

The command line prints; the functions do not.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date as Date
from pathlib import Path
from urllib.parse import urlparse

from rotorforge_engine.calculator_check import PublishedMotor, PublishedPropeller, calculator_residuals
from rotorforge_engine.catalog.ingest.calc_check_data import UIUC_CALCULATOR_TYPES, published_motors, uiuc_propeller
from rotorforge_engine.policy import Policy

from ..adapters import host_class_of
from ..pacing import BudgetExhausted, Pacer
from ..settings import REPO_ROOT, ScrapeSettings
from . import ecalc

__all__ = ["ECALC_HOST", "UIUC_CALCULATOR_TYPES", "calculator_pacer", "load_results", "main", "profile_facts", "published_motors", "run_setups", "save_result",
           "setups_from_results", "uiuc_propeller", "validation_report"]

ECALC_HOST = urlparse(ecalc.ECALC_URL).hostname or "www.ecalc.ch"
PROFILES_DIR = REPO_ROOT / "catalog_data" / "profiles"
_PROFILE_REF = re.compile(r"catalog_data/profiles/([\w.-]+\.json)")


def calculator_pacer(settings: ScrapeSettings | None = None, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                     today: Callable[[], Date] = Date.today) -> Pacer:
    """The acquisition layer's pacer for the calculator's host: its class from the adapters (`host_class_of`, a database for
    ecalc.ch), its delay range and daily budget from `ScrapeSettings` (docs/ACQUISITION.md); no Crawl-delay applies because the
    calculator is driven in the browser session, not fetched."""
    return Pacer(settings or ScrapeSettings.from_env(), None, host_class_of, clock=clock, sleep=sleep, today=today)


def save_result(result: Mapping, out_dir: str | Path) -> Path:
    """One calculator result as `<out_dir>/<key>.json` (sorted keys, two-space indent, UTF-8)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"{result['key']}.json"
    p.write_text(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def load_results(directory: str | Path) -> list[dict]:
    """Every saved result in a directory, by file name."""
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(directory).glob("*.json"))]


def setups_from_results(directory: str | Path) -> list[ecalc.CalculatorSetup]:
    """The setups of the saved results, so a run can be repeated exactly."""
    return [ecalc.CalculatorSetup.from_dict(r["setup"]) for r in load_results(directory)]


def run_setups(page: ecalc.XcopterPage, setups: Sequence[ecalc.CalculatorSetup], out_dir: str | Path, pacer: Pacer | None = None, delay_s: float = 1.0,
               sleep: Callable[[float], None] = time.sleep, screenshot_dir: str | Path | None = None) -> list[dict]:
    """Each setup through `ecalc.run_calculation`, in order, saved as it arrives. `pacer` (default `calculator_pacer()`) gives each
    calculation its turn on the calculator's host: the documented delay since the previous one and one unit of the host's daily
    budget. Refuses duplicate keys, and more setups than the budget has left today, before touching the page. A `LoginError`,
    `Blocked` or `CalculatorInputError` stops the run and is raised (a logout or a challenge also blocks the host in the pacer); the
    results already saved stay."""
    pacer = pacer or calculator_pacer()
    keys = [s.key for s in setups]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate setup keys: each names its own result file")
    st = pacer.state(ECALC_HOST)
    budget = pacer.settings.budget(st.host_class)
    left = budget - (st.budget_used if st.budget_day == pacer.today() else 0)
    if len(setups) > left:
        raise BudgetExhausted(f"{len(setups)} calculations asked, {left} left of the daily page budget of {budget} for {ECALC_HOST} ({st.host_class}, "
                              "docs/ACQUISITION.md); eCalc's membership forbids extensive use (docs/SOURCES.md)")
    done: list[dict] = []
    for setup in setups:
        pacer.acquire(ECALC_HOST)
        try:
            result = ecalc.run_calculation(page, setup, delay_s=delay_s, sleep=sleep, screenshot_dir=screenshot_dir)
        except (ecalc.LoginError, ecalc.Blocked) as e:
            pacer.block(ECALC_HOST, str(e))
            raise
        save_result(result, out_dir)
        done.append(result)
    return done


# A calculator setup's inputs, and the requirement fields of a mission profile that fix one of them (a propeller size fixes the
# diameter; nothing in a requirement names a motor, a pitch, a cell or an all-up weight).
SETUP_INPUTS: tuple[str, ...] = ("motor", "propeller diameter", "propeller pitch", "propeller blades", "cell type", "cells in series and parallel", "all-up weight")
FIXED_BY_REQUIREMENT: dict[str, str] = {"prop_size_in": "propeller diameter"}
MARGIN_FIELDS: tuple[str, ...] = ("margin_profile", "margin_overrides")  # what a profile asks of the engine's margins: no part of a calculator setup


def profile_facts(purpose: str | None, profiles_dir: str | Path = PROFILES_DIR) -> dict | None:
    """What the mission profile a setup's purpose cites (`catalog_data/profiles/<file>.json`) states of the mission, which of the
    setup's inputs that fixes (`FIXED_BY_REQUIREMENT`) and which it leaves open: a setup at a profile's propeller size whose other
    inputs the profile does not state is a class setup for that profile, not an engine build of it. The profile's margin fields
    (the confidence it asks of the engine) are left out: a margin is the engine's and no input of a calculator. None when the
    purpose cites no profile."""
    m = _PROFILE_REF.search(purpose or "")
    if m is None:
        return None
    path = Path(profiles_dir) / m.group(1)
    if not path.exists():
        return {"file": f"catalog_data/profiles/{m.group(1)}", "missing": True}
    prof = json.loads(path.read_text(encoding="utf-8"))
    req = {k: v for k, v in (prof.get("requirement") or {}).items() if k not in MARGIN_FIELDS}
    fixes = [FIXED_BY_REQUIREMENT[k] for k in req if k in FIXED_BY_REQUIREMENT]
    return {"file": f"catalog_data/profiles/{m.group(1)}", "name": prof.get("name"), "requirement": req, "fixes": fixes,
            "not_fixed": [i for i in SETUP_INPUTS if i not in fixes]}


def validation_report(results: Sequence[Mapping], policy: Policy, motors: Iterable[PublishedMotor] = (), propellers: Iterable[PublishedPropeller] = (),
                      date: str | None = None, stated_accuracy: tuple[float, str] | None = None, profiles_dir: str | Path = PROFILES_DIR) -> dict:
    """The engine against the saved calculator results: `calculator_residuals` on the setups the results carry, with the calculator's
    motor and cell constants and the read time on each row (the full inputs stay in the result files), what a cited mission profile
    states (`profile_facts`), the published data that a setup took (and which setups), and PHY-004's acceptance.
    `stated_accuracy` is (fraction, where it was read): the calculator's own accuracy statement, against which the statistics count
    the residuals within it and the acceptance judges agreement."""
    motors, propellers = list(motors), list(propellers)
    setups = [r["setup"] for r in results]
    rep = calculator_residuals(setups, results, policy, motors, propellers, accuracy=stated_accuracy[0] if stated_accuracy else None,
                               accuracy_source=stated_accuracy[1] if stated_accuracy else None)
    by_key = {r["key"]: r for r in results}
    for row in rep["rows"]:
        saved = by_key[row["setup"]]
        inp = saved.get("inputs") or {}
        row["calculator_motor"] = {k: (inp.get("motor") or {}).get(k) for k in ("kv", "io_a", "io_at_v", "rm_ohm", "mass_g", "max_current_a", "max_power_w")}
        row["calculator_cell"] = {k: (inp.get("battery") or {}).get(k) for k in ("cell_capacity_mah", "ir_ohm", "v_cell", "cells_s", "cells_p", "max_discharge")}
        row["read_at"] = saved.get("read_at")
        row["purpose"] = (saved.get("setup") or {}).get("purpose")
        facts = profile_facts(row["purpose"], profiles_dir)
        if facts is not None:
            row["profile"] = facts
        row["alerts"] = saved.get("alerts") or []
        if row["fallback"] is row["engine"]:  # the engine took the fallback: one block, not two (the statistics are already computed)
            row["fallback"] = {"path": "fallback", "same_as": "engine"}
    dates = sorted({str(r.get("date")) for r in results if r.get("date")})

    def used_by(source: str) -> list[str]:
        return [row["setup"] for row in rep["rows"] if row["engine"]["prediction"].get("path_source") == source]

    return {"title": "Engine against eCalc xcopterCalc on identical inputs (PHY-004)", "date": date or (dates[-1] if dates else Date.today().isoformat()),
            "calculator": {"name": "eCalc xcopterCalc", "url": ecalc.ECALC_URL, "publisher": ecalc.ECALC_PUBLISHER, "licence": "private_use", "derivation": "read_calculator",
                           "read_on": dates, "note": ecalc.CALC_SOURCE_NOTE, "stated_accuracy": stated_accuracy[0] if stated_accuracy else None,
                           "stated_accuracy_source": stated_accuracy[1] if stated_accuracy else None},
            "published": {"motors": [{"brand": m.brand, "mpn": m.mpn, "aliases": list(m.aliases), "tables": len(m.tables), "source": m.source, "used_by": used_by(m.source)}
                                     for m in motors if used_by(m.source)],
                          "propellers": [{"calculator_type": p.calculator_type, "size": f"{p.diameter_in:g}x{p.pitch_in:g}", "ct0": round(p.ct0, 5), "cp0": round(p.cp0, 5),
                                          "source": p.source, "used_by": used_by(p.source)} for p in propellers]},
            **rep}


def _parse_uiuc(arg: str) -> tuple[Path, str, str]:
    path, _, rest = arg.partition("=")
    url, _, when = rest.partition("@")
    if not (path and url and when):
        raise argparse.ArgumentTypeError("--uiuc takes FILE=URL@DATE")
    return Path(path), url, when


def accuracy_source(page_path: str, accuracy: float) -> str:
    """Where the stated accuracy was read, as the report records it: the cell's own words and the file, relative to the repository."""
    shown = page_path.replace("\\", "/")
    for root in ("tests_scrape/fixtures/", "catalog_data/raw/"):
        if root in shown:
            shown = shown[shown.index(root):]
            break
    else:
        shown = Path(shown).name
    return f"'all data without guarantee - Accuracy: +/-{accuracy * 100:g}%' (td.accuracy) on the logged-in calculator page, read from {shown}"


def cmd_run(a) -> int:
    setups = [ecalc.CalculatorSetup.from_dict(d) for d in json.loads(Path(a.setups).read_text(encoding="utf-8"))]
    page = ecalc.open_calculator(page_factory=_uc_factory(a))
    try:
        done = run_setups(page, setups, a.out, delay_s=a.delay, screenshot_dir=a.screens)  # type: ignore[arg-type]
    finally:
        page.close()
    print(f"{len(done)} calculations saved under {a.out}")
    return 0


def _uc_factory(a, fetcher=None) -> Callable[[], ecalc.UCCalculatorPage]:
    """The calculator check's page maker: `ecalc.uc_page_factory` with `UCXcopterPage`, headless, so the session's every page and
    navigation passes the acquisition fetcher's checks (`fetcher`, by default the runtime's: the ecalc.ch register row, robots.txt,
    the pacer; SCR-049) and Chrome is closed when its guard cannot be set up."""
    return ecalc.uc_page_factory(ScrapeSettings.from_env(), fetcher=fetcher, page_class=ecalc.UCXcopterPage)


def cmd_report(a) -> int:
    results = load_results(a.results)
    motors = published_motors(a.candidates, [ecalc.CalculatorSetup.from_dict(r["setup"]) for r in results]) if a.candidates else []
    props = []
    for arg in a.uiuc or []:
        path, url, when = _parse_uiuc(arg)
        p = uiuc_propeller(path.read_text(encoding="utf-8"), url, when)
        if p is not None:
            props.append(p)
    accuracy = None
    if a.page:
        acc = ecalc.stated_accuracy(Path(a.page).read_text(encoding="utf-8", errors="replace"))
        if acc is not None:
            accuracy = (acc, accuracy_source(a.page, acc))
    rep = validation_report(results, Policy(), motors, props, date=a.date, stated_accuracy=accuracy)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(rep, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{rep['setups']} setups; report written to {a.out}")
    for name, crit in rep["acceptance"].items():
        if "holds" in crit:
            print(f"  {name}: holds {crit['holds']} (tolerance {crit['tolerance']:g}, {len(crit['rows'])} setups)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m rotorforge_scrape.gated.ecalc_check")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="the setups through the logged-in calculator (gate ecalc; headless; the database pacing)")
    r.add_argument("--setups", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--screens", default=None)
    r.add_argument("--delay", type=float, default=1.0)
    r.set_defaults(fn=cmd_run)
    p = sub.add_parser("report", help="the engine on the saved results")
    p.add_argument("--results", required=True)
    p.add_argument("--candidates", default=None)
    p.add_argument("--uiuc", action="append", help="FILE=URL@DATE of a UIUC static file")
    p.add_argument("--date", default=None)
    p.add_argument("--page", default=None, help="the saved calculator page (or the committed excerpt of its accuracy cell), for the accuracy it states")
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_report)
    a = ap.parse_args(argv)
    return int(a.fn(a))


if __name__ == "__main__":
    sys.exit(main())
