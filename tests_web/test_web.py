"""docs/SERVICE.md WEB-001 … WEB-020, one Playwright test per checklist item (WEB-005 Mode 3 and WEB-013 Workshop wait for
LLM-010 and WSH-010). Locators are roles, labels and test ids, never CSS paths; the numbers asserted are the
class-level ones the engine returns for the synthetic fixture (docs/TESTING.md)."""
from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from .conftest import MANIFEST, vite_tags

pytestmark = pytest.mark.web

expect.set_options(timeout=20_000)

FIBRE = {"control_system": "fibre_human", "payload_kg": 3, "range_km": 10, "fibre_length_km": 10, "wind": "moderate"}
SEVEN_INCH = {"control_system": "radio_fpv", "prop_size_in": 7, "range_km": 5, "wind": "calm"}
PAGES = ("/", "/build", "/build?mode=live", "/build?mode=chat", "/catalogue", "/catalogue/RF-MOT-S2306", "/admin/policy", "/admin/ingest",
                     "/workshop", "/designs")


def api_build(page: Page, base_url: str, payload: dict) -> dict:
    """A stored run through the API, so a test can open its result page directly."""
    r = page.request.post(f"{base_url}/api/build", data=payload)
    assert r.ok, r.text()
    return r.json()


def number_in(text: str) -> float:
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", text)
    assert m, f"no number in {text!r}"
    return float(m.group(0).replace(",", ""))


def boxes_intersect(a: dict, b: dict) -> bool:
    return a["x"] < b["x"] + b["width"] and b["x"] < a["x"] + a["width"] and a["y"] < b["y"] + b["height"] and b["y"] < a["y"] + a["height"]


# ----------------------------------------------------------------------------- WEB-001
def test_page_renders_with_mounted_island(page: Page):
    page.goto("/")
    expect(page.get_by_role("heading", level=1)).to_have_text("Rotorforge")
    host = page.get_by_test_id("island-CatalogueStats")
    expect(host).to_have_attribute("data-mounted", "true")
    stats = page.get_by_test_id("home-stats")
    expect(stats).to_contain_text("components")
    expect(stats).to_contain_text("Synthetic test catalogue")
    expect(page.get_by_test_id("island-UnitsToggle")).to_have_attribute("data-mounted", "true")
    expect(page.get_by_label("Units", exact=True)).to_have_value("metric")
    nav = page.get_by_role("navigation", name="Main")
    for name in ("Home", "Build", "Designs", "Workshop", "Catalogue", "Admin"):
        expect(nav.get_by_role("link", name=name)).to_be_visible()
    expect(nav.get_by_role("link", name="Contractors")).to_have_count(0)  # removed 2026-10-10 at the owner's instruction


# ----------------------------------------------------------------------------- WEB-002
def test_requirement_form_shows_every_field(page: Page, base_url: str):
    schema = page.request.get(f"{base_url}/openapi.json").json()["components"]["schemas"]["RequirementSet"]
    page.goto("/build?mode=live")
    expect(page.get_by_test_id("field-payload_kg")).to_be_visible()
    missing = [name for name in schema["properties"] if page.get_by_test_id(f"field-{name}").count() != 1]
    assert not missing, f"fields without exactly one control: {missing}"
    # labels, descriptions, enums, ranges, units
    payload = page.get_by_label("Payload (kg)", exact=True)
    expect(payload).to_be_visible()
    expect(payload).to_have_attribute("min", "0")
    assert schema["properties"]["payload_kg"]["description"] in page.get_by_test_id("requirement-form").inner_text()
    control = page.get_by_label("Control system", exact=True)
    expect(control).to_be_visible()
    options = control.get_by_role("option").all_inner_texts()
    assert {o.strip().lower().replace(" ", "_") for o in options} >= {"radio_fpv", "fibre_human", "fibre_ai_ground", "autonomous_onboard"}  # labels are sentence case, values the identifiers
    expect(page.get_by_label("Wind", exact=True)).to_have_value("moderate")
    expect(page.get_by_label("Reserve (%)", exact=True)).to_have_attribute("max", "100")  # any share under the whole pack (ENG-158)
    assert "Range: at least 0, less than 100." in page.get_by_test_id("requirement-form").inner_text()
    payload.fill("3")
    expect(page.get_by_test_id("imperial-hint").first).to_contain_text("lb")


# ----------------------------------------------------------------------------- WEB-003
def test_mode1_profile_builds_and_lands_on_result(page: Page):
    page.goto("/build?mode=profiles")
    page.get_by_label("Profile", exact=True).select_option(label="Fibre, human pilot, 3 kg, 10 km")
    expect(page.get_by_label("Payload (kg)", exact=True)).to_have_value("3")
    expect(page.get_by_label("Fibre length (km)", exact=True)).to_have_value("10")
    expect(page.get_by_label("Control system", exact=True)).to_have_value("fibre_human")
    page.get_by_role("button", name="Build").first.click()
    page.wait_for_url(re.compile(r"/build/[0-9a-f]+$"), timeout=60_000)
    expect(page.get_by_test_id("tile-layout")).to_contain_text("hexa")
    expect(page.get_by_test_id("tile-cells")).to_contain_text("12S")
    expect(page.get_by_role("heading", name="Parts")).to_be_visible()


# ----------------------------------------------------------------------------- WEB-004
def test_mode2_live_refusal_shows_the_possible_number(page: Page):
    page.goto("/build?mode=live")
    expect(page.get_by_test_id("feasibility-banner")).to_contain_text("Control system")  # missing until chosen
    page.get_by_label("Control system", exact=True).select_option("radio_fpv")
    page.get_by_label("Wind", exact=True).select_option("calm")
    page.get_by_label("Prop size (in)", exact=True).fill("3")
    expect(page.get_by_test_id("live-preview")).to_be_visible(timeout=30_000)  # a 3-inch trainer builds
    page.get_by_label("Payload (kg)", exact=True).fill("5")
    refusal = page.get_by_test_id("refusal-banner")
    expect(refusal).to_be_visible(timeout=30_000)
    expect(page.get_by_test_id("refusal-constraint")).to_have_text("payload")
    expect(page.get_by_test_id("refusal-possible")).to_contain_text(re.compile(r"\d+(\.\d+)?\s*kg"))
    expect(page.get_by_test_id("refusal-relax")).to_contain_text(re.compile("payload", re.I))
    expect(page.get_by_test_id("field-payload_kg")).to_have_attribute("aria-invalid", "true")
    expect(page.get_by_test_id("live-preview")).to_have_count(0)  # the user cannot open a result past a refusal
    expect(page.get_by_test_id("feas-max-payload")).to_contain_text(re.compile(r"\d"))


# ----------------------------------------------------------------------------- WEB-006
def test_result_page_renders_all_sections(page: Page, base_url: str):
    b = api_build(page, base_url, FIBRE)
    assert b["ok"]
    page.goto(f"/build/{b['run']['run_id']}")
    for name in ("Parts", "Compatibility proofs", "Performance", "3D view", "Confidence", "Outputs", "Margins"):
        expect(page.get_by_role("heading", name=name, level=2)).to_be_visible()
    expect(page.get_by_test_id("tile-layout")).to_contain_text("hexa")
    expect(page.get_by_test_id("tile-twr")).to_contain_text(re.compile(r"^\d\.\d\d"))
    expect(page.get_by_test_id("tile-cruise-authority")).to_contain_text(re.compile(r"^\d\.\d\d"))
    expect(page.get_by_test_id("tile-confidence")).to_contain_text("%")
    expect(page.get_by_test_id("parts-aircraft")).to_contain_text("Battery")
    expect(page.get_by_test_id("parts-ground_kit")).to_contain_text("Radio handset")
    expect(page.get_by_test_id("proofs-table")).to_contain_text("OK")
    expect(page.get_by_test_id("proofs-table")).to_contain_text("Propeller to motor")
    expect(page.get_by_test_id("performance-table")).to_contain_text("Landing voltage")
    # the rating current names where it comes from (Performance.motor_max_current_source): here a figure measured at full throttle
    expect(page.get_by_test_id("performance-table")).to_contain_text("Source: full-throttle figure")
    expect(page.get_by_test_id("performance-table")).to_contain_text("before the derate")
    expect(page.get_by_test_id("tile-twr").locator("xpath=..")).to_contain_text("before the derate")  # the tile's line beneath its value
    expect(page.get_by_test_id("mass-table")).to_contain_text("Part spec")
    expect(page.get_by_test_id("confidence-score")).to_contain_text("%")
    expect(page.get_by_test_id("explanation")).to_contain_text("Confidence")
    expect(page.get_by_test_id("explanation-source")).to_have_text("Written from the engine's template.")  # WEB-029: words, never "Source: template"
    expect(page.get_by_test_id("margins-used")).to_contain_text("Conservative")
    expect(page.get_by_test_id("derived-reserve_pct")).to_contain_text("10 %")
    expect(page.get_by_test_id("visual-legend-item").first).to_be_visible()
    expect(page.get_by_role("tab", name="BOM")).to_be_visible()


# ----------------------------------------------------------------------------- WEB-007
def test_use_this_alternative_changes_the_result(page: Page, base_url: str):
    b = api_build(page, base_url, SEVEN_INCH)
    assert b["ok"] and b["alternatives"]
    page.goto(f"/build/{b['run']['run_id']}")
    hover = page.get_by_test_id("tile-hover")
    expect(hover).to_contain_text("min")
    before = hover.inner_text()
    row = page.get_by_test_id("alternative-row").filter(has_text="4000 mAh Li-ion")
    expect(row).to_have_count(1)
    row.get_by_role("button", name="Use this").click()
    page.wait_for_url(lambda url: b["run"]["run_id"] not in url and re.search(r"/build/[0-9a-f]+$", url) is not None, timeout=60_000)
    expect(page.get_by_test_id("tile-hover")).to_contain_text("min")
    assert page.get_by_test_id("tile-hover").inner_text() != before
    expect(page.get_by_test_id("first-warning")).to_contain_text("Re-evaluated with swapped parts")
    expect(page.get_by_test_id("parts-aircraft")).to_contain_text("4000 mAh Li-ion")


# ----------------------------------------------------------------------------- WEB-008
def test_visual3d_legend_matches_labelled_objects(page: Page, base_url: str):
    b = api_build(page, base_url, FIBRE)
    rid = b["run"]["run_id"]
    scene = page.request.get(f"{base_url}/api/builds/{rid}/visual.json").json()
    labelled = [o for o in scene["objects"] if o.get("label")]
    assert len(labelled) >= 6
    page.goto(f"/build/{rid}")
    legend = page.get_by_test_id("visual-legend-item")
    expect(legend).to_have_count(len(labelled))
    assert legend.all_inner_texts() == [o["label"] for o in labelled]
    labels = page.get_by_test_id("visual-label")
    expect(labels).to_have_count(len(labelled))
    boxes = [lab.bounding_box() for lab in labels.all()]
    assert all(bx is not None and bx["width"] > 0 and bx["height"] > 0 for bx in boxes)
    for i, a in enumerate(boxes):
        for c in boxes[i + 1:]:
            assert not boxes_intersect(a, c), f"label boxes overlap: {a} / {c}"
    expect(page.get_by_test_id("visual-dimensions")).to_contain_text("footprint")
    expect(page.get_by_test_id("visual-dimensions")).to_contain_text(f"{scene['rotors']} rotors")
    # WEB-028: the opening view frames the whole aircraft between the callout columns, so no label covers it, on a desktop and a phone
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 900})
        page.goto(f"/build/{rid}")
        stage = page.get_by_test_id("visual-stage")
        expect(stage).to_have_attribute("data-model-box", re.compile(r"^-?\d+ -?\d+ -?\d+ -?\d+$"))
        expect(page.get_by_test_id("visual-label").first).to_be_visible()
        sb = stage.bounding_box()
        assert sb is not None
        x0, y0, x1, y1 = (float(v) for v in (stage.get_attribute("data-model-box") or "").split())
        assert 0 <= x0 < x1 <= sb["width"] and 0 <= y0 < y1 <= sb["height"], (width, sb, (x0, y0, x1, y1))
        assert x1 - x0 >= 0.3 * sb["width"] or y1 - y0 >= 0.6 * sb["height"], "the aircraft fills its region, never shrunk to a dot"
        for dot in page.get_by_test_id("visual-anchor").all():  # every labelled part is drawn inside the box the labels avoid
            cx, cy = float(dot.get_attribute("cx") or "nan"), float(dot.get_attribute("cy") or "nan")
            assert x0 - 1 <= cx <= x1 + 1 and y0 - 1 <= cy <= y1 + 1, (width, cx, cy, (x0, y0, x1, y1))
        for lab in page.get_by_test_id("visual-label").all():
            bx = lab.bounding_box()
            assert bx is not None
            lx0, ly0 = bx["x"] - sb["x"], bx["y"] - sb["y"]
            lx1, ly1 = lx0 + bx["width"], ly0 + bx["height"]
            assert lx1 <= x0 or lx0 >= x1 or ly1 <= y0 or ly0 >= y1, f"label over the aircraft at {width} px: {lab.inner_text()!r}"


# ----------------------------------------------------------------------------- WEB-009
def test_bom_totals_change_with_quantity(page: Page, base_url: str):
    b = api_build(page, base_url, FIBRE)
    page.goto(f"/build/{b['run']['run_id']}")
    page.get_by_role("tab", name="BOM").click()
    total = page.get_by_test_id("bom-total-aircraft")
    expect(total).to_contain_text("$")
    one = number_in(total.inner_text())
    assert one > 0
    page.get_by_label("Quantity", exact=True).fill("3")
    expect(page.get_by_test_id("bom-totals")).to_contain_text("Aircraft × 3")
    expect(total).not_to_contain_text(f"{one:,.0f}")
    three = number_in(total.inner_text())
    assert abs(three - 3 * one) <= 2, (one, three)
    expect(page.get_by_test_id("bom-unpriced")).to_contain_text("Frame spec")
    page.get_by_role("tab", name="Firmware").click()
    expect(page.get_by_role("tabpanel", name="Firmware")).to_contain_text("FRAME_CLASS")
    page.get_by_role("tab", name="Wiring").click()
    expect(page.get_by_test_id("wiring-table")).to_contain_text("AWG")
    page.get_by_role("tab", name="Build guide").click()
    expect(page.get_by_test_id("guide-frame")).to_be_visible()  # the guide is the API's HTML in a sandboxed frame


# ----------------------------------------------------------------------------- WEB-010
def test_component_page_shows_source_urls(page: Page):
    page.goto("/catalogue/RF-MOT-S2306")
    expect(page.get_by_role("heading", name="Synthetic 2306 1755KV")).to_be_visible()
    expect(page.get_by_test_id("sourced-badge")).to_have_text("Sourced")
    links = page.get_by_test_id("source-link")
    expect(links.first).to_have_attribute("href", "https://example.invalid/synthetic")
    assert links.count() >= 5
    expect(page.get_by_role("link", name="https://example.invalid/synthetic").first).to_be_visible()
    expect(page.get_by_test_id("provenance-table")).to_contain_text("Stated")
    expect(page.get_by_test_id("provenance-table")).to_contain_text("2026-10-08")
    listings = page.get_by_test_id("listings")
    expect(listings).to_contain_text("Synthetic US Store")
    expect(listings).to_contain_text("Synthetic CN Store")
    expect(listings).to_contain_text("2026-10-08")
    expect(page.get_by_test_id("findings")).to_be_visible()
    # the browser filters and links to component pages
    page.goto("/catalogue")
    page.get_by_label("Category", exact=True).select_option("motor")
    expect(page.get_by_test_id("catalogue-count")).to_contain_text(re.compile(r"of 10 components"))
    page.get_by_label("Cells (S)", exact=True).fill("6")
    expect(page.get_by_test_id("catalogue-count")).to_contain_text(re.compile(r"of [3-9] components"))
    expect(page.get_by_role("link", name="Synthetic 2306 1755KV")).to_be_visible()


# ----------------------------------------------------------------------------- WEB-011
def test_policy_editor_versioning_reaches_the_next_build(page: Page, base_url: str):
    p0 = page.request.get(f"{base_url}/api/policy").json()
    v0, original = p0["version"], p0["values"]["thrust_derate"]
    try:
        page.goto("/admin/policy")
        expect(page.get_by_test_id("policy-version")).to_contain_text(f"Policy version {v0}")
        field = page.get_by_label("Thrust derate", exact=True)
        expect(field).to_have_value(str(original))
        field.fill("0.75")
        page.get_by_label("Change note", exact=True).fill("WEB-011 test: raise the thrust derate")
        page.get_by_label("Who", exact=True).fill("web-tester")
        page.get_by_role("button", name="Save as a new version").click()
        expect(page.get_by_test_id("policy-message")).to_contain_text(f"saved as version {v0 + 1}")
        expect(page.get_by_test_id("policy-version")).to_contain_text(f"Policy version {v0 + 1}")
        expect(page.get_by_test_id("policy-history")).to_contain_text("web-tester")
        expect(page.get_by_test_id("policy-history")).to_contain_text("WEB-011 test")
        # the next build runs on the new version
        b = api_build(page, base_url, {"control_system": "radio_fpv", "prop_size_in": 5, "wind": "calm"})
        assert b["ok"] and b["margins"]["defaults"]["thrust_derate"] == 0.75
        page.goto(f"/build/{b['run']['run_id']}")
        expect(page.get_by_test_id("margin-used-thrust_derate")).to_have_text("0.75")
        # a stale editor is refused with the server's reason
        page.goto("/admin/policy")
        page.request.put(f"{base_url}/api/policy", data={"policy": {"thrust_derate": 0.76}, "change": "moved underneath the editor", "who": "other"})
        page.get_by_label("Thrust derate", exact=True).fill("0.74")
        page.get_by_role("button", name="Save as a new version").click()
        expect(page.get_by_test_id("policy-error")).to_contain_text("reload")
    finally:
        page.request.put(f"{base_url}/api/policy", data={"policy": {"thrust_derate": original}, "change": "WEB-011 test: restore", "who": "web-tester"})


# ----------------------------------------------------------------------------- WEB-012
def test_ingest_admin_promotes_from_the_page(page: Page, base_url: str):
    """The upload cites a test-only maker's source: the synthetic fixture's own source is refused at upload (CAT-052)."""
    detail = page.request.get(f"{base_url}/api/components/RF-MOT-S2306").json()
    maker = {**detail["sources"][0], "id": "src-web-upload-test", "url": "https://example.invalid/web-upload-test", "publisher": "Web upload test maker"}
    good = dict(detail["component"])
    good.update({"id": "RF-MOT-WEBUPLOAD1", "mpn": "WEB-UPLOAD-1", "name": "web-uploaded test motor",
                 "provenance": {k: {**v, "source_id": maker["id"]} for k, v in good["provenance"].items()},
                 "thrust_tables": [{**t, "provenance": {**t["provenance"], "source_id": maker["id"]}} for t in good.get("thrust_tables") or []]})
    bad = {k: v for k, v in good.items() if k != "provenance"}
    bad.update({"id": "RF-MOT-WEBUPLOAD2", "mpn": "WEB-UPLOAD-2", "name": "web-uploaded motor without provenance", "provenance": {}})
    payload = {"source": maker, "components": [good, bad]}
    import json

    page.goto("/admin/ingest")
    expect(page.get_by_test_id("ingest-stats")).to_contain_text("Synthetic test catalogue")
    page.get_by_label("Candidate JSON", exact=True).fill(json.dumps(payload))
    page.get_by_role("button", name="Upload").click()
    report = page.get_by_test_id("ingest-report")
    expect(report).to_contain_text("accepted 1")
    expect(report).to_contain_text("held 1")
    held = page.get_by_test_id("held-table")
    expect(held).to_contain_text("RF-MOT-WEBUPLOAD2")
    expect(held).to_contain_text("unsourced")
    page.get_by_role("button", name="Promote queued candidates").click()
    expect(page.get_by_test_id("promote-added")).to_have_text(re.compile(r"^[1-9]\d*$"))
    assert page.request.get(f"{base_url}/api/components/RF-MOT-WEBUPLOAD1").ok
    assert page.request.get(f"{base_url}/api/components/RF-MOT-WEBUPLOAD2").status == 404
    page.goto("/catalogue/RF-MOT-WEBUPLOAD1")
    expect(page.get_by_role("heading", name="web-uploaded test motor")).to_be_visible()


# ----------------------------------------------------------------------------- WEB-014
def test_units_toggle_converts(page: Page, base_url: str):
    b = api_build(page, base_url, FIBRE)
    page.goto(f"/build/{b['run']['run_id']}")
    auw = page.get_by_test_id("tile-auw")
    expect(auw).to_contain_text("kg")
    kg = number_in(auw.inner_text())
    assert abs(kg - b["performance"]["auw_g"] / 1000) < 0.01
    rng = page.get_by_test_id("tile-range")
    expect(rng).to_contain_text("km")
    km = number_in(rng.inner_text())
    page.get_by_label("Units", exact=True).select_option("imperial")
    expect(auw).to_contain_text("lb")
    lb = number_in(auw.inner_text())
    assert abs(lb - kg * 2.2046226) < 0.05, (kg, lb)
    expect(rng).to_contain_text("mi")
    assert abs(number_in(rng.inner_text()) - km * 0.6213712) < 0.1
    expect(page.get_by_test_id("performance-table")).to_contain_text("mph")
    page.reload()
    expect(page.get_by_label("Units", exact=True)).to_have_value("imperial")  # persisted in localStorage
    expect(page.get_by_test_id("tile-auw")).to_contain_text("lb")
    page.get_by_label("Units", exact=True).select_option("metric")
    expect(page.get_by_test_id("tile-auw")).to_contain_text("kg")


# ----------------------------------------------------------------------------- WEB-015
def test_the_former_placeholder_pages_are_islands(page: Page):
    # no page is a placeholder: the workshop (WSH-013), the conversation (LLM-010) and the designs (WEB-031, tests_web/test_designs.py) are islands
    for path, heading, island in (("/designs", "Designs", "island-Designs"),):
        page.goto(path)
        expect(page.get_by_role("heading", name=heading, level=1)).to_be_visible()
        expect(page.get_by_test_id(island)).to_have_attribute("data-mounted", "true")
        expect(page.get_by_test_id("designs-placeholder")).to_have_count(0)
        expect(page.get_by_role("navigation", name="Main").get_by_role("link", name=heading)).to_have_count(1)
    page.goto("/workshop")
    expect(page.get_by_role("heading", name="Workshop", level=1)).to_be_visible()
    expect(page.get_by_test_id("island-Workshop")).to_have_attribute("data-mounted", "true")
    expect(page.get_by_role("navigation", name="Main").get_by_role("link", name="Workshop")).to_have_count(1)
    page.goto("/build?mode=chat")
    expect(page.get_by_test_id("island-ModeChat")).to_have_attribute("data-mounted", "true")


# ----------------------------------------------------------------------------- WEB-016
def test_result_page_has_no_horizontal_scroll_at_390px(page: Page, base_url: str):
    b = api_build(page, base_url, FIBRE)
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"/build/{b['run']['run_id']}")
    expect(page.get_by_test_id("parts-aircraft")).to_be_visible()
    expect(page.get_by_test_id("visual-legend-item").first).to_be_visible()
    expect(page.get_by_test_id("explanation")).to_be_visible()
    expect(page.get_by_test_id("bom-table")).to_be_visible()
    widths = page.evaluate("() => ({scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth, body: document.body.scrollWidth})")
    assert widths["scroll"] <= widths["client"], widths
    assert widths["body"] <= widths["client"], widths
    # labels and controls stay usable: the units toggle has a label, tiles are visible
    expect(page.get_by_label("Units", exact=True)).to_be_visible()
    expect(page.get_by_test_id("tile-auw")).to_be_visible()


# ----------------------------------------------------------------------------- WEB-017
def test_margins_panel_minimal_rebuilds_and_bad_override_shows_reason(page: Page):
    page.goto("/build?mode=profiles")
    page.get_by_label("Profile", exact=True).select_option(label="5-inch trainer, cheapest")
    expect(page.get_by_label("Prop size (in)", exact=True)).to_have_value("5")
    expect(page.get_by_test_id("margins-badge")).to_have_count(0)
    page.get_by_role("button", name="Margins").click()
    page.get_by_label("Margin profile", exact=True).select_option("minimal")
    expect(page.get_by_test_id("margins-badge")).to_have_text("minimal")
    expect(page.get_by_test_id("margins-panel")).to_contain_text("expendable")
    page.get_by_role("button", name="Build").first.click()
    page.wait_for_url(re.compile(r"/build/[0-9a-f]+$"), timeout=60_000)
    expect(page.get_by_test_id("margins-profile")).to_contain_text("Minimal")
    expect(page.get_by_test_id("margin-used-min_twr_calm")).not_to_have_text("1.9")
    # a bad override: the engine's inputs refusal reason appears inline, nothing navigates
    page.goto("/build?mode=profiles")
    page.get_by_label("Profile", exact=True).select_option(label="5-inch trainer, cheapest")
    page.get_by_role("button", name="Margins").click()
    page.get_by_role("button", name="Advanced").click()
    page.get_by_label("Thrust-to-weight in calm air", exact=True).fill("1.0")
    expect(page.get_by_test_id("margins-badge")).to_contain_text("1 override")
    page.get_by_role("button", name="Build").first.click()
    err = page.get_by_test_id("margins-error")
    expect(err).to_contain_text("min_twr_calm")
    expect(err).to_contain_text("outside the allowed range 1.15-5.0")
    assert "/build?mode=profiles" in page.url
    page.get_by_role("button", name="Reset to defaults").click()
    expect(page.get_by_test_id("margins-badge")).to_have_count(0)


# ----------------------------------------------------------------------------- WEB-018
def test_lifetime_panel_single_flight_shows_derived_floors(page: Page):
    page.goto("/build?mode=live")
    page.get_by_label("Control system", exact=True).select_option("radio_fpv")
    page.get_by_label("Wind", exact=True).select_option("calm")
    page.get_by_label("Prop size (in)", exact=True).fill("5")
    reserve = page.get_by_test_id("derived-reserve_pct")
    thermal = page.get_by_test_id("derived-thermal_fraction_max")
    expect(reserve).to_contain_text("10 %", timeout=30_000)
    before = number_in(thermal.inner_text())
    page.get_by_label("Design life", exact=True).select_option("single")
    expect(reserve).to_contain_text("3 %", timeout=30_000)
    expect(page.get_by_test_id("derived-floors")).to_contain_text("single flight")
    after = number_in(thermal.inner_text())
    assert after > before, (before, after)
    assert abs(after - 0.85) < 1e-6
    expect(page.get_by_test_id("derived-esc_headroom")).to_contain_text("0.05")
    expect(page.get_by_test_id("derived-floors")).to_contain_text("pack reused: no")


# ----------------------------------------------------------------------------- WEB-019 (struck 2026-10-10: no status line on the pages)
def test_pages_carry_no_catalogue_status_line(page: Page, base_url: str):
    """The owner's instruction: the catalogue state lives in /health and the documentation, never as a banner on the pages."""
    b = api_build(page, base_url, FIBRE)
    for path in PAGES + (f"/build/{b['run']['run_id']}",):
        page.goto(path)
        expect(page.get_by_test_id("catalogue-banner")).to_have_count(0)
        assert "SYNTHETIC FIXTURE" not in page.content()


# ----------------------------------------------------------------------------- WEB-020
def test_parts_table_shows_price_date_and_stale_marker(page: Page, base_url: str):
    b = api_build(page, base_url, FIBRE)
    page.goto(f"/build/{b['run']['run_id']}")
    pack = next(p["name"] for p in b["parts"] if p["role"] == "battery")  # the build's own pack, whichever the engine chose
    battery = page.get_by_test_id("parts-aircraft").get_by_role("row").filter(has_text=pack)
    expect(battery).to_have_count(1)
    price = battery.get_by_test_id("part-price")
    expect(price).to_contain_text("$")
    expect(price.get_by_role("link", name="Synthetic CN Store")).to_have_attribute("href", re.compile(r"^https://example\.invalid/"))
    expect(price).to_contain_text("2026-10-08")
    frame = page.get_by_test_id("parts-aircraft").get_by_role("row").filter(has_text="Frame spec")
    expect(frame.get_by_test_id("part-price")).to_have_text("Unpriced")
    expect(page.get_by_test_id("price-stale")).to_have_count(0)  # the fixture's listings are all current
    # No API endpoint marks a listing stale, so the stale marker is proved on the same island fed a part whose
    # listing is stale (price_stale=true as the engine sets it from Listing.stale), served from the same origin.
    import json

    stale_build = dict(b)
    stale_build["parts"] = [dict(p, price_stale=True, price_retrieved_at="2026-08-01") if p["role"] == "battery" else p for p in b["parts"]]
    html = ("<!doctype html><html><head><meta charset='utf-8'><title>stale</title>" + vite_tags(MANIFEST, "src/entries/result.ts") + "</head><body>"
            f"<div data-island='PartsTable' data-props='{json.dumps({'build': stale_build}).replace(chr(39), '&#39;')}'></div></body></html>")
    page.route(f"{base_url}/__web_test/stale", lambda route: route.fulfill(status=200, content_type="text/html", body=html))
    page.goto("/__web_test/stale")
    marker = page.get_by_test_id("price-stale")
    expect(marker).to_have_count(1)
    expect(marker).to_have_text("stale")
    stale_row = page.get_by_test_id("parts-aircraft").get_by_role("row").filter(has_text=pack)
    expect(stale_row).to_contain_text("2026-08-01")


# ----------------------------------------------------------------------------- WEB-021
def test_theme_toggle_switches_and_persists(page: Page):
    page.goto("/")
    html = page.locator("html")
    expect(html).to_have_attribute("data-theme", "light")  # Playwright's default colour scheme is light
    paper_light = page.evaluate("() => getComputedStyle(document.body).backgroundColor")
    toggle = page.get_by_test_id("theme-toggle")
    expect(toggle).to_have_attribute("aria-label", "Switch to the dark theme")
    toggle.click()
    expect(html).to_have_attribute("data-theme", "dark")
    expect(toggle).to_have_attribute("aria-label", "Switch to the light theme")
    paper_dark = page.evaluate("() => getComputedStyle(document.body).backgroundColor")
    assert paper_light == "rgb(242, 242, 237)" and paper_dark == "rgb(11, 13, 18)", (paper_light, paper_dark)  # the light palette as given; the dark canvas neutral near-black
    page.reload()
    expect(html).to_have_attribute("data-theme", "dark")  # persisted in localStorage, applied before the first paint
    page.get_by_test_id("theme-toggle").click()
    expect(html).to_have_attribute("data-theme", "light")


# ----------------------------------------------------------------------------- WEB-022
def test_header_collapses_to_a_menu_on_small_screens(page: Page):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto("/catalogue")
    expect(page.get_by_role("navigation", name="Main")).to_be_hidden()
    toggle = page.get_by_test_id("nav-toggle")
    expect(toggle).to_be_visible()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "true")
    mobile = page.get_by_test_id("nav-mobile")
    expect(mobile).to_be_visible()
    expect(mobile.get_by_role("link")).to_have_count(6)
    expect(mobile.get_by_role("link", name="Catalogue")).to_have_attribute("aria-current", "page")
    widths = page.evaluate("() => ({scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth})")
    assert widths["scroll"] <= widths["client"], widths
    page.set_viewport_size({"width": 1280, "height": 900})
    expect(page.get_by_role("navigation", name="Main")).to_be_visible()
    expect(toggle).to_be_hidden()


# ----------------------------------------------------------------------------- WEB-023
GLYPHS = re.compile(r"[\U0001F300-\U0001FAFF☀-➿→←↑↓↔✓✔✗✘•▶◀★☆▸▾▪➜➔—…]")


def test_fonts_icons_and_no_glyphs_on_every_page(page: Page, base_url: str):
    b = api_build(page, base_url, FIBRE)
    page.goto("/")
    assert 'href="https://fonts.googleapis.com/css2?family=Geist' in page.content()
    assert "Geist" in page.evaluate("() => getComputedStyle(document.body).fontFamily")
    nav = page.get_by_role("navigation", name="Main")
    assert nav.get_by_role("link", name="Catalogue").locator("svg").count() == 1, "navigation entries carry an SVG icon"
    for path in PAGES + (f"/build/{b['run']['run_id']}",):
        page.goto(path)
        page.wait_for_load_state("networkidle")
        text = page.inner_text("body")
        bad = sorted(set(GLYPHS.findall(text)))
        assert not bad, f"{path} renders banned glyphs {bad}"


def test_the_rating_source_reads_in_three_words():
    """The performance table names the rating current's source as the engine states it (Performance.motor_max_current_source): the
    motor's rated current ('motor_rating'), a lower limit a point measured below full throttle sets ('part_throttle', unverified), a
    full-throttle figure (a table, the published maximum or the coefficient model), n/a without a rating. The fixture catalogue's builds
    all read a full-throttle figure, so the page test sees the last; the mapping is read from the island itself."""
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "rotorforge_web" / "src" / "islands" / "Performance.vue").read_text()
    body = src[src.index("function ratingSource"):]
    body = body[:body.index("\n}") + 2]
    assert 'if (source === "motor_rating") return "rated current";' in body
    assert 'if (source === "part_throttle") return "lower limit, unverified";' in body
    assert 'if (source === null) return "n/a";' in body and body.rstrip().endswith('return "full-throttle figure";\n}')
    assert "Source: ${ratingSource(p.motor_max_current_source)}" in src


# ----------------------------------------------------------------------------- WEB-024
def test_ui_copy_rules_hold_in_the_sources():
    """Static guard on the templates and islands: no banned glyphs; placeholders, titles, aria-labels and option labels start with a capital."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "rotorforge_web"
    files = list((root / "templates").rglob("*.html")) + list((root / "src").rglob("*.vue")) + list((root / "src").rglob("*.ts"))
    glyph_hits, case_hits = [], []
    attr = re.compile(r'(?<![:\w])(?:placeholder|title|aria-label)="([a-z][^"{]*)"')
    option = re.compile(r">\s*([a-z][a-z ,'()/-]{3,})\s*</option>")
    for f in files:
        text = f.read_text()
        for m in GLYPHS.finditer(text):
            glyph_hits.append(f"{f.relative_to(root)}: {m.group(0)!r}")
        for m in attr.finditer(text):
            case_hits.append(f"{f.relative_to(root)}: {m.group(0)}")
        for m in option.finditer(text):
            case_hits.append(f"{f.relative_to(root)}: option {m.group(1)!r}")
    assert not glyph_hits, glyph_hits
    assert not case_hits, case_hits


# ----------------------------------------------------------------------------- WEB-027
def test_an_unpriced_build_reads_unpriced_on_every_total(page: Page, base_url: str):
    """The run and its BOM served as the engine returns a build none of whose parts has a listing (costs null, every line
    unpriced, docs/ENGINE.md): the cost tile, every price cell, the parts table's bucket totals and the BOM totals read
    'Unpriced', never $0."""
    b = api_build(page, base_url, FIBRE)
    rid = b["run"]["run_id"]

    def unpriced_run(route):
        r = route.fetch()
        body = r.json()
        body.update(cost_aircraft_usd=None, cost_ground_kit_usd=None, cost_fleet_usd=None)
        body["parts"] = [dict(p, unit_price_usd=None, line_usd=None, store=None, url=None, price_retrieved_at=None) for p in body["parts"]]
        body["unpriced_parts"] = [p["name"] for p in body["parts"]]
        route.fulfill(response=r, json=body)

    def unpriced_bom(route):
        r = route.fetch()
        body = r.json()
        body["lines"] = [dict(line, unit_price_usd=None, line_usd=None) for line in body["lines"]]
        for k, t in body["totals"].items():
            if isinstance(t, dict) and "usd" in t:  # the bucket totals; the quantity and other figures beside them stay
                t["usd"] = None
                t["unpriced"] = [line["name"] for line in body["lines"] if line["bucket"] == k]
        route.fulfill(response=r, json=body)

    page.route(f"{base_url}/api/builds/{rid}", unpriced_run)
    page.route(re.compile(re.escape(f"{base_url}/api/builds/{rid}/bom") + r"(\?.*)?$"), unpriced_bom)
    page.goto(f"/build/{rid}")
    expect(page.get_by_test_id("tile-cost")).to_have_text("Unpriced")
    for k in ("aircraft", "ground_kit"):
        expect(page.get_by_test_id(f"bucket-total-{k}")).to_have_text("Unpriced")
    prices = page.get_by_test_id("part-price")
    expect(prices.first).to_be_visible()
    assert set(prices.all_inner_texts()) == {"Unpriced"}
    page.get_by_role("tab", name="BOM").click()
    expect(page.get_by_test_id("bom-total-aircraft")).to_have_text("Unpriced")
    expect(page.get_by_test_id("bom-total-ground-kit")).to_have_text("Unpriced")
    assert "$0" not in page.inner_text("body")


def test_a_partly_priced_bucket_names_what_its_total_leaves_out(page: Page, base_url: str):
    """The fixture's fibre build prices every aircraft part but the frame spec: the bucket total is the priced parts' sum and
    says one part is unpriced, so it never reads as the whole cost."""
    b = api_build(page, base_url, FIBRE)
    page.goto(f"/build/{b['run']['run_id']}")
    aircraft = [p for p in b["parts"] if p["bucket"] == "aircraft"]
    missing = sum(1 for p in aircraft if p["line_usd"] is None)
    assert missing >= 1 and b["cost_aircraft_usd"]
    total = page.get_by_test_id("bucket-total-aircraft")
    expect(total).to_contain_text("for the priced parts")
    expect(total).to_contain_text(f"{missing} part{'s' if missing > 1 else ''} unpriced")
    assert abs(number_in(total.inner_text()) - b["cost_aircraft_usd"]) <= 0.5  # the page shows whole dollars from $100


def _grams(cell: str) -> float:
    """A mass cell's primary value in grams ('1.23 kg (2.71 lb)' or '950 g (33.5 oz)')."""
    m = re.match(r"\s*(-?[\d,]+(?:\.\d+)?)\s*(kg|g)\b", cell)
    assert m, cell
    return float(m.group(1).replace(",", "")) * (1000.0 if m.group(2) == "kg" else 1.0)


def test_the_mass_breakdown_adds_up_to_the_all_up_mass(page: Page, base_url: str):
    """The parts' rows sum to the empty aircraft, and the empty aircraft, the fibre on the spool and the cargo sum to the all-up
    mass, on the page as shown (each figure rounded as displayed) and exactly in the run behind it."""
    b = api_build(page, base_url, FIBRE)
    p = b["performance"]
    assert abs(sum(m["mass_g"] for m in b["mass_table"]) - p["empty_g"]) < 0.5
    page.goto(f"/build/{b['run']['run_id']}")
    rows = page.get_by_test_id("mass-table").locator("tbody tr")
    expect(rows.last).to_contain_text("All-up mass")
    cells = [(r.locator("td").nth(0).inner_text(), _grams(r.locator("td").nth(1).inner_text())) for r in rows.all()]
    n = len(b["mass_table"])
    parts, tail, auw = cells[:n], cells[n:-1], cells[-1][1]
    empty = next(g for item, g in tail if item == "Empty aircraft")
    assert abs(sum(g for _, g in parts) - empty) <= 5.0 * (n + 1)  # 'x.xx kg' rounds to 10 g
    assert {item for item, _ in tail} == {"Empty aircraft", "Fibre on the spool, paid out in flight", "Cargo"}
    assert abs(sum(g for _, g in tail) - auw) <= 5.0 * len(tail) + 5.0


IDENTIFIER = re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b")


def test_a_result_page_shows_no_engine_identifier(page: Page, base_url: str):
    """No snake_case engine word on a result page, in the summary, the parts, proofs, performance, confidence, margins, or the BOM
    and wiring tabs (labels.ts writes every key in words); the firmware and guide tabs print parameter names and paths by design."""
    for payload in (FIBRE, SEVEN_INCH):
        b = api_build(page, base_url, payload)
        page.goto(f"/build/{b['run']['run_id']}")
        page.wait_for_load_state("networkidle")
        expect(page.get_by_test_id("explanation")).to_be_visible()
        found = set(IDENTIFIER.findall(page.inner_text("body")))
        for tab in ("BOM", "Wiring"):
            page.get_by_role("tab", name=tab).click()
            page.wait_for_load_state("networkidle")
            found |= set(IDENTIFIER.findall(page.get_by_role("tabpanel", name=tab).inner_text()))
        assert not found, f"{payload['control_system']}: engine identifiers on the page: {sorted(found)}"


def test_the_form_group_headings_sit_inside_their_cards(page: Page):
    """Each group of the requirement form is a card whose heading sits inside it, clear of its border (a bare legend straddles it)."""
    page.goto("/build?mode=live")
    form = page.get_by_test_id("requirement-form")
    expect(form).to_be_visible()
    groups = form.locator(":scope > fieldset")
    assert groups.count() >= 3
    for fs in groups.all():
        card, head = fs.bounding_box(), fs.locator(":scope > legend").bounding_box()
        assert card is not None and head is not None and head["width"] > 0
        assert head["y"] >= card["y"] + 8 and head["x"] >= card["x"] + 8, (card, head)
        assert head["x"] + head["width"] <= card["x"] + card["width"] - 8 + 0.5, (card, head)
