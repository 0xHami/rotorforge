"""WEB-031, WEB-034: the design library on the pages. The picker groups the seeded profiles and shows, for one the library has
verified, what the engine answers to it and who checked it, with its design's description, for as long as the fields are the
profile's own; the Designs page lists the verified designs on their cards, each with its description, and opens one in the picker.
A description shows its first paragraph and gives the rest on request. The test server's library is the fixture's
(tests_web/conftest.py): one verified build, described in three paragraphs, and one verified refusal. Locators are roles, labels,
text and test ids, never CSS paths."""
from __future__ import annotations

import re
from urllib.parse import quote

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.web

expect.set_options(timeout=20_000)

BUILT, REFUSED, PLAIN = "Trainer asking 90 %", "Fibre asking 90 %", "5-inch trainer, cheapest"
DESIGN = "v1-trainer-asking-90"


def verification(page: Page, base_url: str, name: str) -> dict:
    rows = page.request.get(f"{base_url}/api/profiles").json()
    return next(p for p in rows if p["name"] == name)["verification"]


def paragraphs(page: Page, base_url: str) -> list[str]:
    """The built design's description as the API serves it, in its paragraphs."""
    parts = page.request.get(f"{base_url}/api/designs/{DESIGN}").json()["description"].split("\n\n")
    assert len(parts) == 3  # the fixture describes its design in three paragraphs (tests/fixtures/design_library.py)
    return parts


def expect_description(scope, parts: list[str]) -> None:
    """The description in `scope`: its first paragraph at once, the rest only once asked for."""
    about = scope.get_by_test_id("design-description")
    expect(about.get_by_test_id("design-description-lead")).to_have_text(parts[0])
    for p in parts[1:]:
        expect(about.get_by_text(p, exact=True)).to_be_hidden()
    about.get_by_text("Read the whole description", exact=True).click()
    for p in parts[1:]:
        expect(about.get_by_text(p, exact=True)).to_be_visible()
    expect(about).not_to_contain_text("—")  # no em dash on a page


def test_the_picker_groups_the_profiles_and_gives_each_verified_one_its_answer(page: Page, base_url: str):
    v = verification(page, base_url, BUILT)
    percent = f"{v['confidence'] * 100:.1f} %"
    page.goto("/build?mode=profiles")
    select = page.get_by_label("Profile", exact=True)
    expect(select.locator("optgroup")).to_have_count(2)
    assert select.locator("optgroup").evaluate_all("gs => gs.map(g => g.label)") == ["Reference aircraft", "Shared profiles"]
    assert select.locator("optgroup").first.locator("option").all_inner_texts() == [f"{BUILT} ({percent})", f"{REFUSED} (refused)"]
    assert PLAIN in select.locator("optgroup").nth(1).locator("option").all_inner_texts()  # a profile without an answer on record says nothing after its name
    expect(page.get_by_test_id("verified-line")).to_have_count(0)  # nothing is loaded yet

    select.select_option(label=f"{BUILT} ({percent})")
    line = page.get_by_test_id("verified-line")
    expect(line).to_have_attribute("data-outcome", "build")
    expect(line).to_contain_text(f"Builds at {percent} confidence: {v['aircraft']}.")
    expect(page.get_by_test_id("verified-by")).to_have_text("Verified by Fixture verifier on 1 December 2026.")
    # the answer is dated: it says so once the policy or the catalogue served is no longer the one it was computed on (another test of
    # this session's server may have saved a policy version), and only then
    expect(page.get_by_test_id("verified-stale")).to_have_count(0 if v["current"] else 1)
    # under the line, the description of the design the answer names
    assert v["description"] and v["design"] == DESIGN
    expect_description(page.get_by_test_id("mode-profiles"), paragraphs(page, base_url))
    # the answer is the profile's: a changed field takes it away with its description, the profile's own value brings both back
    page.get_by_label("Prop size (in)", exact=True).fill("4")
    expect(page.get_by_test_id("verified-line")).to_have_count(0)
    expect(page.get_by_test_id("design-description")).to_have_count(0)
    page.get_by_label("Prop size (in)", exact=True).fill("3")
    expect(page.get_by_test_id("verified-line")).to_contain_text(f"Builds at {percent} confidence")
    expect(page.get_by_test_id("design-description-lead")).to_have_text(paragraphs(page, base_url)[0])

    select.select_option(label=f"{REFUSED} (refused)")
    expect(line).to_have_attribute("data-outcome", "refusal")
    expect(page.get_by_test_id("design-description")).to_have_count(0)  # a refusal has no aircraft to describe
    expect(page.get_by_test_id("verified-constraint")).to_have_text("confidence")
    expect(line).to_contain_text("Asked: Confidence of at least 90 %.")
    expect(line).to_contain_text(re.compile(r"Possible: \d+\.\d % is the highest confidence"))
    expect(line).not_to_contain_text("_")  # no engine identifier on the page

    select.select_option(label=PLAIN)
    expect(page.get_by_test_id("verified-line")).to_have_count(0)


def test_a_verified_profile_builds_what_its_answer_says(page: Page, base_url: str):
    v = verification(page, base_url, BUILT)
    page.goto(f"/build?mode=profiles&profile={quote(BUILT)}")
    expect(page.get_by_test_id("verified-line")).to_contain_text("Builds at")
    page.get_by_test_id("build-button").click()
    page.wait_for_url(re.compile(r"/build/[0-9a-f]+$"), timeout=60_000)
    run = page.request.get(f"{base_url}/api/builds/{page.url.rsplit('/', 1)[1]}").json()
    assert run["ok"] and round(run["confidence"]["score"], 4) == v["confidence"]  # the confidence on record is the build's


def test_the_designs_page_lists_the_verified_designs_on_their_cards(page: Page, base_url: str):
    listed = page.request.get(f"{base_url}/api/designs").json()
    assert [d["id"] for d in listed["designs"]] == [DESIGN]
    d = listed["designs"][0]
    page.goto("/designs")
    expect(page.get_by_test_id("island-Designs")).to_have_attribute("data-mounted", "true")
    expect(page.get_by_test_id("designs-origin-all")).to_contain_text("All designs")
    expect(page.get_by_test_id("designs-origin-all")).to_contain_text("1")
    expect(page.get_by_test_id("designs-origin-generated")).to_contain_text("0")
    card = page.get_by_test_id(f"design-{DESIGN}").get_by_role("img")
    expect(card).to_have_attribute("alt", f"{BUILT}: {d['line']}, confidence {d['confidence'] * 100:.1f} %, verified by Fixture verifier on 1 December 2026")
    expect(card).to_have_attribute("src", re.compile(rf"/api/designs/{DESIGN}/card\.svg\?theme=(light|dark)$"))
    page.wait_for_function("id => { const i = document.querySelector(`[data-testid='design-${id}'] img`); return !!i && i.complete && i.naturalWidth > 0; }", arg=DESIGN)  # the drawing loaded
    expect(page.get_by_test_id("design-stale")).to_have_count(0 if d["current"] else 1)  # said only when the catalogue or the policy has changed since
    assert d["description"]
    expect_description(page.get_by_test_id(f"design-{DESIGN}"), paragraphs(page, base_url))  # under its card
    # the card follows the page's theme
    before = card.get_attribute("src")
    page.get_by_test_id("island-ThemeToggle").get_by_role("button").click()
    expect(card).not_to_have_attribute("src", before or "")
    # an origin with no design says so in words
    page.get_by_test_id("designs-origin-generated").click()
    expect(page.get_by_test_id("designs-empty")).to_contain_text("The library holds no design here yet.")
    expect(page.get_by_test_id("designs-grid")).to_have_count(0)
    page.get_by_test_id("designs-origin-reference").click()
    expect(page.get_by_test_id(f"design-{DESIGN}")).to_be_visible()


def test_a_design_opens_in_the_parts_picker_with_its_request_and_its_verification(page: Page, base_url: str):
    d = page.request.get(f"{base_url}/api/designs/{DESIGN}").json()
    page.goto("/designs")
    page.get_by_test_id(f"design-open-{DESIGN}").click()
    page.wait_for_url(re.compile(rf"/build\?mode=profiles&design={DESIGN}$"))
    expect(page.get_by_label("Prop size (in)", exact=True)).to_have_value("3")
    expect(page.get_by_label("Control system", exact=True)).to_have_value("radio_fpv")
    expect(page.get_by_label("Profile", exact=True)).to_have_value("")  # a design is no profile: the list stays on its first line
    line = page.get_by_test_id("verified-line")
    expect(line).to_contain_text(f"{BUILT}: builds at {d['confidence']['score'] * 100:.1f} % confidence.")
    expect(page.get_by_test_id("verified-by")).to_have_text("Verified by Fixture verifier on 1 December 2026.")
    expect(page.get_by_test_id("margins-badge")).to_contain_text("1 override")  # the confidence the design asks came with it
    expect_description(page.get_by_test_id("mode-profiles"), paragraphs(page, base_url))  # the loaded design's description under its line
    page.get_by_test_id("build-button").click()
    page.wait_for_url(re.compile(r"/build/[0-9a-f]+$"), timeout=60_000)
    if d["current"]:  # the same request on the same catalogue and policy: the same run
        assert page.url.rsplit("/", 1)[1] == d["computed"]["run_id"]
