"""PHY-012: eCalc's generic controller classes, read from xcopterCalc's controller dropdown for the ESC resistance table.

`ecalc.read_controller_types` chooses each "max <N>A" entry of the controller dropdown in turn and reads what the calculator fills in
(current, resistance, mass); the branded controllers in the same dropdown are counted, never chosen. Everything here runs on the fake
calculator page (no network, no browser). The two classes on the fake carry the values the calculator filled in on the saved
2026-11-07 calculations (`tests/fixtures/ecalc/s08_*` and `s05_*`: "max 20A" and "max 40A"); the branded entry is a label from the saved
page's dropdown with no values, because it is never read."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from rotorforge_scrape.browser import Blocked
from rotorforge_scrape.gated import ecalc

ROOT = Path(__file__).resolve().parents[1]
SAVED = ROOT / "tests" / "fixtures" / "ecalc"
SELECT = ecalc.ECALC_CALC_SELECTORS["esc_type"]


def _saved_controller(key: str) -> dict[str, str]:
    raw = json.loads((SAVED / f"{key}.json").read_text(encoding="utf-8"))["inputs_raw"]
    return {k: raw[k] for k in ("inEContCurrent", "inEMaxCurrent", "inERi", "inEWeight")}


def _page(**kw) -> ecalc.FakeXcopterPage:
    escs = {"max 20A": _saved_controller("s08_kde2315xf-965_apcsf-8x3.8_4s-2200"), "max 40A": _saved_controller("s05_eco2-2207-1900_hqprop-5.1x5.1x3_6s-1200"),
            "APD 40F3": {}}
    return ecalc.FakeXcopterPage({}, {}, escs, {}, compute=lambda state: {}, **kw)


def test_the_generic_controller_classes_are_read_one_at_a_time_and_branded_ones_are_not():
    page = _page()
    slept: list[float] = []
    rep = ecalc.read_controller_types(page, delay_s=5.0, sleep=slept.append)
    assert rep["options"] == 4 and rep["generic"] == 2  # custom, two classes, one branded controller
    assert [c["type"] for c in rep["classes"]] == ["max 20A", "max 40A"] and page.selections == [(SELECT, "max 20A"), (SELECT, "max 40A")]
    c20, c40 = rep["classes"]
    assert (c20["current_class_a"], c20["cont_current_a"], c20["max_current_a"], c20["ri_ohm"], c20["mass_g"]) == (20.0, 20.0, 20.0, 0.01, 25.0)
    assert (c40["current_class_a"], c40["ri_ohm"]) == (40.0, 0.006) and c40["raw"]["inERi"] == "0.006"
    assert c20["settled"] and c40["settled"]
    assert slept == [5.0, 1.5, 5.0, 1.5]  # paced before every choice, read after the page's handler had time to fill the fields
    assert rep["source"]["licence"] == "private_use" and rep["source"]["derivation"] == "read_calculator" and rep["source"]["url"] == ecalc.ECALC_URL
    assert ecalc.GENERIC_CONTROLLER.match("max 300A") and not ecalc.GENERIC_CONTROLLER.match("CC Phoenix Edge 100")


class _LaggingPage(ecalc.FakeXcopterPage):
    """The live page's behaviour on 2026-11-07: the change handler fills the controller fields some reads after the choice (`lag` field
    reads; None never), so a read made at once can show the previous entry's values."""

    def __init__(self, lag: int | None, **kw) -> None:
        escs = {"max 20A": _saved_controller("s08_kde2315xf-965_apcsf-8x3.8_4s-2200"), "max 40A": _saved_controller("s05_eco2-2207-1900_hqprop-5.1x5.1x3_6s-1200")}
        super().__init__({}, {}, escs, {}, compute=lambda state: {}, **kw)
        self.lag, self.pending, self.reads = lag, None, 0

    def select(self, selector: str, label: str) -> None:
        held = dict(self.fields)
        super().select(selector, label)
        if self._name(selector) == "inEType":
            self.pending, self.fields, self.reads = dict(self.fields), held, 0

    def value(self, selector: str) -> str | None:
        if self.pending is not None and self._name(selector).startswith("inE") and self._name(selector) != "inEType":
            self.reads += 1
            if self.lag is not None and self.reads > self.lag:
                self.fields, self.pending = self.pending, None
        return super().value(selector)


def test_a_row_is_read_again_until_the_page_has_filled_it_and_flagged_when_it_never_does():
    rep = ecalc.read_controller_types(_LaggingPage(lag=4), sleep=lambda s: None)  # the first read of four fields is stale
    assert [(c["type"], c["ri_ohm"], c["settled"]) for c in rep["classes"]] == [("max 20A", 0.01, True), ("max 40A", 0.006, True)]
    stuck = ecalc.read_controller_types(_LaggingPage(lag=None), settle_reads=3, sleep=lambda s: None)
    assert [c["settled"] for c in stuck["classes"]] == [False, False]  # never filled: kept, flagged, never taken as the class's value
    assert stuck["classes"][1]["cont_current_a"] != 40.0


def test_a_logged_out_or_challenged_page_stops_the_read():
    with pytest.raises(ecalc.LoginError):
        ecalc.read_controller_types(_page(logged_in=False), sleep=lambda s: None)
    page = _page()
    page.challenged = True
    with pytest.raises(Blocked):
        ecalc.read_controller_types(page, sleep=lambda s: None)
