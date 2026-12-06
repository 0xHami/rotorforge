"""WEB-033: the footer. It rests at the bottom of the window on a page shorter than the window and ends a longer page; it carries
the still logo, the pages, the API documentation and service health, and the contact: Kohi Research Corporation at kohirc.com and
Hamed Kohi's address. Locators are roles, labels and test ids, never CSS paths."""
from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.web

expect.set_options(timeout=20_000)

BOX = """el => { const r = el.getBoundingClientRect(); return {top: r.top + window.scrollY, bottom: r.bottom + window.scrollY, window: window.innerHeight,
          page: document.documentElement.scrollHeight, wide: document.documentElement.scrollWidth - window.innerWidth} }"""


def test_the_footer_rests_at_the_bottom_of_the_window_on_a_short_page_and_ends_a_long_one(page: Page):
    page.set_viewport_size({"width": 1280, "height": 1500})
    page.goto("/workshop")
    footer = page.get_by_test_id("site-footer")
    expect(footer).to_be_visible()
    box = footer.evaluate(BOX)
    assert box["page"] == box["window"] == 1500  # the page is shorter than the window: nothing scrolls
    assert round(box["bottom"]) == 1500 and box["top"] > 900  # and the footer rests on the window's bottom edge, clear of the content
    main = page.locator("main").evaluate("el => el.getBoundingClientRect().bottom")
    assert main <= box["top"] + 1  # the main area fills the room above it
    # a page longer than the window: the footer is under the fold, at the end of the page
    page.set_viewport_size({"width": 1280, "height": 480})
    page.goto("/")
    box = page.get_by_test_id("site-footer").evaluate(BOX)
    assert box["page"] > box["window"] == 480 and round(box["bottom"]) == box["page"] and box["top"] > 480


def test_the_footer_names_the_company_and_gives_the_contact(page: Page):
    page.goto("/build")
    footer = page.get_by_test_id("site-footer")
    contact = page.get_by_test_id("footer-contact")
    company = contact.get_by_role("link", name="Kohi Research Corporation")
    expect(company).to_have_attribute("href", "https://kohirc.com")
    mail = contact.get_by_role("link", name="hkohi@kohirc.com")
    expect(mail).to_have_attribute("href", "mailto:hkohi@kohirc.com")
    expect(contact).to_contain_text("Hamed Kohi, founder of KRC and builder of Rotorforge")
    expect(contact).to_contain_text("The company behind Rotorforge, at kohirc.com")
    expect(footer).to_contain_text("Rotorforge is a product of Kohi Research Corporation.")
    assert footer.get_by_role("link", name="Kohi Research Corporation").count() == 2  # in the contact and in the closing line
    pages = footer.get_by_role("navigation", name="Footer, pages")
    assert pages.get_by_role("link").evaluate_all("as => as.map(a => [a.textContent.trim(), a.getAttribute('href')])") == [
        ["Build a drone", "/build"], ["Design library", "/designs"], ["Workshop list", "/workshop"], ["Parts catalogue", "/catalogue"]]
    service = footer.get_by_role("navigation", name="Footer, service")
    assert service.get_by_role("link").evaluate_all("as => as.map(a => a.getAttribute('href'))") == ["/docs", "/health"]
    logo = footer.get_by_test_id("logo-footer")  # the still mark: one moving logo a page is enough
    expect(logo).to_be_visible()
    assert logo.evaluate("el => getComputedStyle(el.querySelector('.rfl-blades')).animationName") == "none"
    assert contact.locator("svg").count() == 2  # each contact line carries its icon


def test_the_footer_fits_a_phone(page: Page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto("/designs")
    footer = page.get_by_test_id("site-footer")
    footer.scroll_into_view_if_needed()
    box = footer.evaluate(BOX)
    assert box["wide"] <= 0 and round(box["bottom"]) == box["page"]  # nothing wider than the screen, and the footer ends the page
    expect(page.get_by_test_id("footer-contact").get_by_role("link", name="hkohi@kohirc.com")).to_be_visible()
    lists = footer.get_by_role("navigation").evaluate_all("ns => ns.map(n => Math.round(n.getBoundingClientRect().top))")
    assert len(lists) == 2 and lists[0] == lists[1]  # the two lists of links sit side by side
