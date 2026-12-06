"""WEB-032: the logo on the pages. The header carries the mark beside the name in the theme's two logo colours, it follows the theme
the reader chooses, it moves (the drone hovers, the rotors turn, the ring dims arc by arc) and stands still for a reader who asks for
less motion; the home page's hero carries it large; every page's tab icon is the mark. Locators are roles, labels and test ids."""
from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.web

expect.set_options(timeout=20_000)

FILLS = "el => [getComputedStyle(el.querySelector('.rfl-slate')).fill, getComputedStyle(el.querySelector('.rfl-blue')).fill]"
MOTION = "el => ['.rfl-drone', '.rfl-blades', '.rfl-arc', '.rfl-signal'].map(s => getComputedStyle(el.querySelector(s)).animationName)"


def test_the_header_carries_the_logo_in_the_themes_colours(page: Page):
    page.goto("/build")
    home = page.get_by_role("link", name="Rotorforge home")
    logo = home.get_by_test_id("logo")
    expect(logo).to_be_visible()
    expect(home).to_contain_text("Rotorforge")  # the name is written beside the mark, so the mark itself is decoration
    assert logo.get_attribute("aria-hidden") == "true" and logo.locator("path").count() == 13
    box = logo.bounding_box()
    assert box and 28 <= box["height"] <= 36 and box["width"] > box["height"]  # the mark's own proportions, at the header's height
    page.evaluate("() => { document.documentElement.setAttribute('data-theme', 'light') }")
    assert logo.evaluate(FILLS) == ["rgb(54, 71, 97)", "rgb(8, 113, 218)"]  # the logo's own slate and blue
    page.evaluate("() => { document.documentElement.setAttribute('data-theme', 'dark') }")
    assert logo.evaluate(FILLS) == ["rgb(226, 229, 234)", "rgb(74, 168, 255)"]  # light on the dark canvas, the blue lifted
    assert page.locator("link[rel=icon]").get_attribute("href") == "/favicon.svg"
    icon = page.request.get("/favicon.svg")
    assert icon.ok and icon.headers["content-type"].startswith("image/svg+xml")


def test_the_logo_moves_and_stands_still_for_a_reader_who_asks_for_less_motion(page: Page):
    page.goto("/")
    logo = page.get_by_test_id("logo")
    assert logo.evaluate(MOTION) == ["rfl-hover", "rfl-spin", "rfl-sweep", "rfl-signal"]
    page.emulate_media(reduced_motion="reduce")
    assert logo.evaluate(MOTION) == ["none", "none", "none", "none"]
    page.emulate_media(reduced_motion="no-preference")
    hero = page.get_by_test_id("logo-hero")  # the home page's hero carries the mark large, beside the name
    expect(hero).to_be_visible()
    assert hero.bounding_box()["height"] >= 60 and hero.evaluate(MOTION)[1] == "rfl-spin"
    expect(page.get_by_role("heading", name="Rotorforge", level=1)).to_be_visible()
