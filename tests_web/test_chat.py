"""docs/SERVICE.md LLM-010, the UI half (the former WEB-005): the Mode 3 island over /api/chat. The test server runs the rule-based
stand-in (LLM_PROVIDER=fake), which the banner must say plainly. A scripted conversation fills the fields through tool calls,
the missing list empties, "build" returns a build whose result page opens; a reload continues the session (sessionStorage) and
"New conversation" deletes it on the server. Locators are roles, labels and test ids, never CSS paths."""
from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.web

expect.set_options(timeout=20_000)

FAKE_PREFIX = "[rule-based assistant, not a language model]"


def test_mode3_conversation_fills_fields_and_builds(page: Page, base_url: str):
    page.goto("/build?mode=chat")
    expect(page.get_by_test_id("island-ModeChat")).to_have_attribute("data-mounted", "true")
    expect(page.get_by_test_id("mode-chat-placeholder")).to_have_count(0)
    banner = page.get_by_test_id("chat-provider")
    expect(banner).to_contain_text("rule-based")
    expect(banner).to_contain_text("not a language model")
    expect(page.get_by_test_id("chat-guardrail")).to_have_text(
        "The assistant never computes and never picks a part: every number comes from the engine. Margins change only when you ask."
    )
    expect(page.get_by_test_id("chat-fields")).to_contain_text("No field set yet")
    messages = page.get_by_test_id("chat-message")
    expect(messages).to_have_count(0)

    # turn 1: the fields arrive through set_fields; range or endurance is still missing
    box = page.get_by_label("Message", exact=True)
    box.fill("control fibre_human, payload 3 kg, fibre 10 km, wind moderate")
    box.press("Enter")  # Enter sends
    expect(messages).to_have_count(2, timeout=60_000)
    expect(messages.nth(0)).to_contain_text("payload 3 kg")
    expect(messages.nth(1)).to_contain_text(FAKE_PREFIX)
    expect(page.get_by_test_id("chat-field-payload_kg")).to_contain_text("3")
    expect(page.get_by_test_id("chat-field-control_system")).to_contain_text("Fibre-optic, human pilot")
    expect(page.get_by_test_id("chat-field-fibre_length_km")).to_contain_text("10")
    expect(page.get_by_test_id("chat-missing")).to_contain_text("Range (km)")
    expect(page.get_by_test_id("chat-tools")).to_contain_text("Set fields")
    expect(page.get_by_test_id("chat-feasibility")).to_contain_text("kg")  # the engine's envelope, relayed
    expect(page.get_by_test_id("chat-result")).to_have_count(0)

    # turn 2: nothing missing
    box.fill("range 10 km")
    page.get_by_role("button", name="Send").click()
    expect(messages).to_have_count(4, timeout=60_000)
    expect(page.get_by_test_id("chat-field-range_km")).to_contain_text("10")
    expect(page.get_by_test_id("chat-missing")).not_to_contain_text("Range (km)")
    expect(page.get_by_test_id("chat-missing")).to_contain_text("Nothing is missing")

    # turn 3: build -> the result card with the engine's tiles and a link to the stored run
    box.fill("build")
    page.get_by_role("button", name="Send").click()
    expect(messages).to_have_count(6, timeout=90_000)
    assert messages.filter(has_text=FAKE_PREFIX).count() >= 3
    result = page.get_by_test_id("chat-result")
    expect(result).to_be_visible()
    expect(result.get_by_test_id("tile-layout")).to_contain_text("hexa")
    expect(result.get_by_test_id("tile-cells")).to_contain_text("12S")
    link = page.get_by_test_id("chat-open-result")
    expect(link).to_have_attribute("href", re.compile(r"^/build/[0-9a-f]+$"))
    usage = page.get_by_test_id("chat-usage")
    expect(usage).to_be_visible()
    expect(usage).to_contain_text("tokens")
    expect(usage).to_contain_text("unpriced")  # no price configured: the cost note, never a guess
    expect(page.get_by_test_id("chat-warnings")).to_have_count(0)

    # a reload continues the same session (sessionStorage per tab)
    sid = page.get_by_test_id("mode-chat").get_attribute("data-session-id")
    assert sid
    page.reload()
    expect(page.get_by_test_id("chat-message")).to_have_count(6, timeout=60_000)
    expect(page.get_by_test_id("mode-chat")).to_have_attribute("data-session-id", sid)
    expect(page.get_by_test_id("chat-open-result")).to_have_attribute("href", re.compile(r"^/build/[0-9a-f]+$"))

    # the link lands on the stored run's page
    page.get_by_test_id("chat-open-result").click()
    page.wait_for_url(re.compile(r"/build/[0-9a-f]+$"), timeout=60_000)
    expect(page.get_by_test_id("tile-layout")).to_contain_text("hexa")

    # back on the page the session is still there; "New conversation" deletes it on the server and clears the panel
    page.goto("/build?mode=chat")
    expect(page.get_by_test_id("chat-message")).to_have_count(6, timeout=60_000)
    with page.expect_response(lambda r: r.request.method == "DELETE" and "/api/chat/" in r.url) as deleted:
        page.get_by_role("button", name="New conversation").click()
    assert deleted.value.status == 204
    expect(page.get_by_test_id("chat-message")).to_have_count(0)
    expect(page.get_by_test_id("chat-fields")).to_contain_text("No field set yet")
    expect(page.get_by_test_id("chat-result")).to_have_count(0)
    assert page.request.get(f"{base_url}/api/chat/{sid}").status == 404
