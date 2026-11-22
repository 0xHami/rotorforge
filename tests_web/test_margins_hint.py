"""docs/SERVICE.md WEB-026: the margins panel states every override limit, one-sided limits included.

`/api/policy/margins` sends a null side for an open bound (link_fade_margin_db: a 0 dB floor and no ceiling). Under
"Advanced" each numeric override shows its limit on a line of its own: "Allowed {min} to {max}" when both sides are set,
"At least {min}" or "At most {max}" when one side is open, no line for a choice. The input carries that line in its
accessible description and the same bounds as its min and max attributes. Locators are roles, labels and test ids."""
from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, Route, expect

pytestmark = pytest.mark.web

expect.set_options(timeout=20_000)


def open_overrides(page: Page, mode: str) -> None:
    """The build page in one input mode with the margins panel and its Advanced overrides open."""
    page.goto(f"/build?mode={mode}")
    page.get_by_role("button", name="Margins").click()
    page.get_by_role("button", name="Advanced").click()


@pytest.mark.parametrize("mode", ["profiles", "live"])
def test_one_sided_limit_reads_at_least_and_two_sided_keeps_its_range(page: Page, base_url: str, mode: str):
    served = page.request.get(f"{base_url}/api/policy/margins").json()["user_adjustable"]
    limits = {a["key"]: (a["min"], a["max"]) for a in served}
    assert limits["link_fade_margin_db"] == (0.0, None)  # a floor and no ceiling: the open side is null
    assert limits["min_twr_calm"] == (1.15, 5.0)
    assert limits["twr_at_voltage"] == (None, None)  # a choice, not a number
    open_overrides(page, mode)

    fade_card = page.get_by_test_id("margin-override-link_fade_margin_db")
    expect(fade_card.get_by_test_id("margin-limit")).to_have_text("At least 0")
    expect(fade_card).to_contain_text("Default 20; conservative 20")
    fade = page.get_by_label("Radio link fade margin (dB)", exact=True)
    expect(fade).to_have_accessible_description(re.compile(r"At least 0$"))
    expect(fade).to_have_attribute("min", "0")
    assert fade.get_attribute("max") is None  # nothing for the browser to enforce on the open side either

    twr_card = page.get_by_test_id("margin-override-min_twr_calm")
    expect(twr_card.get_by_test_id("margin-limit")).to_have_text("Allowed 1.15 to 5")
    twr = page.get_by_label("Thrust-to-weight in calm air", exact=True)
    expect(twr).to_have_accessible_description(re.compile(r"Allowed 1\.15 to 5$"))
    expect(twr).to_have_attribute("min", "1.15")
    expect(twr).to_have_attribute("max", "5")

    choice_card = page.get_by_test_id("margin-override-twr_at_voltage")
    expect(choice_card).to_contain_text("choices nominal, full")
    expect(choice_card.get_by_test_id("margin-limit")).to_have_count(0)

    numeric = [a["key"] for a in served if not a["choices"]]
    expect(page.get_by_test_id("field-margin_overrides").get_by_test_id("margin-limit")).to_have_count(len(numeric))


def test_ceiling_without_a_floor_reads_at_most(page: Page):
    """No policy key has a ceiling without a floor, so the at-most line is proved on the same panel fed the API's own
    response with max_tip_mach's floor opened (null, the way the API sends an open bound); the ceiling stays the policy's."""
    seen: dict[str, list[float | None]] = {}

    def open_floor(route: Route) -> None:
        response = route.fetch()
        body = response.json()
        for a in body["user_adjustable"]:
            if a["key"] == "max_tip_mach":
                seen["served"] = [a["min"], a["max"]]
                a["min"] = None
        route.fulfill(response=response, json=body)

    page.route("**/api/policy/margins", open_floor)
    open_overrides(page, "profiles")

    card = page.get_by_test_id("margin-override-max_tip_mach")
    expect(card.get_by_test_id("margin-limit")).to_have_text("At most 0.9")
    assert seen["served"] == [0.4, 0.9]
    mach = page.get_by_label("Propeller tip Mach, at most", exact=True)
    expect(mach).to_have_accessible_description(re.compile(r"At most 0\.9$"))
    expect(mach).to_have_attribute("max", "0.9")
    assert mach.get_attribute("min") is None
