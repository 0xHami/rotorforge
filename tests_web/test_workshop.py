"""docs/ENGINE.md WSH-013, the UI half (the former WEB-013): the Workshop page over /api/workshop. Two stored builds (the fibre hexa and
the 5-inch trainer), quantity 10, two technicians, in-house parts -> the lines grouped by rule with the fixture's class-level tools,
the totals, the layout; the page offers only runs that are builds, so a refusal (the API's 409) is unreachable from it. The
numbers asserted are the ones the API returns for the same inputs. Locators are roles, labels and test ids, never CSS paths."""
from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.web

expect.set_options(timeout=20_000)

FIBRE = {"control_system": "fibre_human", "payload_kg": 3, "range_km": 10, "fibre_length_km": 10, "wind": "moderate"}
TRAINER = {"control_system": "radio_fpv", "prop_size_in": 5, "wind": "calm"}
SHOP = {"quantity": 10, "technicians": 2, "in_house_parts": True}


def api_build(page: Page, base_url: str, payload: dict) -> dict:
    """A stored run through the API, so the page has builds to pick from."""
    r = page.request.post(f"{base_url}/api/build", data=payload)
    assert r.ok, r.text()
    return r.json()


def number_in(text: str) -> float:
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", text)
    assert m, f"no number in {text!r}"
    return float(m.group(0).replace(",", ""))


def test_workshop_page_lists_tools_for_the_selected_builds(page: Page, base_url: str):
    fibre = api_build(page, base_url, FIBRE)
    trainer = api_build(page, base_url, TRAINER)
    refusal = api_build(page, base_url, {**TRAINER, "prop_size_in": 3, "payload_kg": 5})
    assert fibre["ok"] and trainer["ok"] and refusal["ok"] is False and refusal["run"]
    fibre_id, trainer_id, refusal_id = fibre["run"]["run_id"], trainer["run"]["run_id"], refusal["run"]["run_id"]

    page.goto("/workshop")
    expect(page.get_by_role("heading", name="Workshop", level=1)).to_be_visible()
    expect(page.get_by_test_id("island-Workshop")).to_have_attribute("data-mounted", "true")
    expect(page.get_by_test_id("workshop-placeholder")).to_have_count(0)
    expect(page.get_by_test_id("workshop-empty")).to_have_count(0)  # runs exist in this session

    # only builds are offered: every checkbox is an ok run and the refusal has none, so the 409 path cannot be reached from the page
    expect(page.get_by_test_id(f"workshop-run-{fibre_id}")).to_be_visible()
    expect(page.get_by_test_id(f"workshop-run-{trainer_id}")).to_be_visible()
    expect(page.get_by_test_id(f"workshop-run-{refusal_id}")).to_have_count(0)
    stored = page.request.get(f"{base_url}/api/builds", params={"limit": 200}).json()
    ok_ids = {b["run_id"] for b in stored if b["ok"]}
    listed = {c.get_attribute("data-testid").removeprefix("workshop-run-") for c in page.get_by_test_id(re.compile(r"^workshop-run-")).all()}
    assert listed and listed <= ok_ids, listed - ok_ids
    assert refusal_id not in listed
    expect(page.get_by_role("button", name="Compute workshop")).to_be_disabled()  # nothing selected yet

    page.get_by_test_id(f"workshop-run-{fibre_id}").check()
    page.get_by_test_id(f"workshop-run-{trainer_id}").check()
    expect(page.get_by_test_id("workshop-selected")).to_have_text("2 builds selected")
    page.get_by_label("Quantity per build", exact=True).fill("10")
    page.get_by_label("Technicians", exact=True).fill("2")
    page.get_by_label("In-house printed parts", exact=True).check()
    expect(page.get_by_label("Charge time (min)", exact=True)).to_have_value("60")
    with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/api/workshop")) as sent:
        page.get_by_role("button", name="Compute workshop").click()
    body = sent.value.post_data_json
    assert body["quantity"] == 10 and body["technicians"] == 2 and body["in_house_parts"] is True and body["charge_time_min"] == 60
    assert set(body["run_ids"]) == {fibre_id, trainer_id} and "throughput_per_week" not in body  # empty: the API's default, nothing invented

    lines = page.get_by_test_id("workshop-lines")
    expect(lines).to_be_visible(timeout=60_000)
    rows = page.get_by_test_id("workshop-line")
    station = rows.filter(has_text="Synthetic 100 W soldering station")
    expect(station).to_have_count(1)
    expect(station).to_contain_text("2 pcs")
    expect(station.get_by_test_id("workshop-priority")).to_have_text("must")
    expect(page.get_by_test_id("workshop-rule-per_technician")).to_contain_text("Synthetic 100 W soldering station")
    expect(rows.filter(has_text="Synthetic 40 kg thrust stand")).to_have_count(1)
    expect(page.get_by_test_id("workshop-rule-propulsion_test")).to_contain_text("Synthetic 40 kg thrust stand")
    expect(page.get_by_test_id("workshop-rule-printer")).to_contain_text(re.compile("printer", re.IGNORECASE))

    total = page.get_by_test_id("workshop-total")
    expect(total).to_contain_text("$")
    assert number_in(total.inner_text()) > 0
    expect(page.get_by_test_id("workshop-total-must")).to_contain_text("$")
    layout = page.get_by_test_id("workshop-layout")
    expect(layout).to_contain_text("Benches")
    expect(layout).to_contain_text("Charging area")

    # the page shows exactly what the API returns for the body it sent: line count, unpriced markers, the total (the engine's
    # charging rule prices the last build's charger, so the order of run_ids matters and the same body is replayed, not rebuilt)
    ws = page.request.post(f"{base_url}/api/workshop", data=body).json()
    assert ws["inputs"]["aircraft_total"] == 2 * SHOP["quantity"]
    expect(rows).to_have_count(len(ws["lines"]))
    expect(page.get_by_test_id("unpriced")).to_have_count(sum(1 for l in ws["lines"] if l["unit_price_usd"] is None))
    assert abs(number_in(total.inner_text()) - ws["totals"]["usd"]) <= 1
    expect(layout).to_contain_text(f"{ws['layout']['benches']} for 2 technicians")
    for name in ws["totals"]["unpriced"][:1]:
        expect(page.get_by_test_id("workshop-unpriced")).to_contain_text(name.split(" (")[0])
    priced = [l for l in ws["lines"] if l["url"]]
    if priced:
        row = rows.filter(has_text=priced[0]["name"]).first
        expect(row.get_by_role("link", name=priced[0]["store"])).to_have_attribute("href", priced[0]["url"])
