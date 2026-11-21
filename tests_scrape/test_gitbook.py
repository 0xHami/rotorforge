"""The Holybro documentation on the Markdown route (CAT-031). docs.holybro.com is a GitBook site whose HTML holds the table of contents
only; every page is served as Markdown at <path>.md and llms.txt lists them all. These tests run on the two files the HttpFetcher saved on
2026-11-07 (llms.txt and the Pixhawk 6C specification page, byte for byte the captures named in tests_scrape/fixtures/README.md): the saved
page states the mass per case variant, so it becomes two flight-controller candidates, 'Pixhawk 6C (Aluminum Case)' at 59.3 g and
'Pixhawk 6C (Plastic Case)' at 34.6 g, each with processor, IMUs and UARTs as stated (3 general-purpose serial ports; the 2 GPS ports are
never added to them); llms.txt becomes the page list discovery files, with the pages that cannot become one part's record filed and held
with the reason; any page URL is routed to its .md rendering, in discovery, in the spec refresh and in the fetch command. A datasheet the
page links is filed after the page is parsed, with the page's cases, and read into one record per case (a synthetic PDF written in the
test). Its hold and cases follow the page's latest reading even when its host answers conditional GETs: a file the page renames is asked
whole at its next fetch, never answered 304 under its old names; a hold llms.txt no longer gives is lifted at the next discovery. The main
access register's docs.holybro.com row applies. The normaliser keys and readings the route added are shared by every parser, so the
last test reads other makers' saved pages with them (iFlight, SpeedyBee, PX4). No test opens the network."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from rotorforge_engine.catalog.ingest.base import RawCapture, read_candidates
from rotorforge_engine.catalog.ingest.firmware_targets import board_page_facts
from rotorforge_engine.catalog.ingest.merge import merge_candidates
from rotorforge_engine.schema import Derivation, parse_component
from rotorforge_scrape import cli, jobs
from rotorforge_scrape.adapters import REGISTRY
from rotorforge_scrape.adapters.base import SourceAdapter
from rotorforge_scrape.adapters.databases.px4 import PX4
from rotorforge_scrape.adapters.manufacturers.holybro import HOLYBRO, several_products
from rotorforge_scrape.adapters.manufacturers.iflight import IFLIGHT
from rotorforge_scrape.adapters.manufacturers.speedybee import SPEEDYBEE
from rotorforge_scrape.capture import ext_for
from rotorforge_scrape.discovery import linked_files, parse_sitemap
from rotorforge_scrape.frontier import Frontier

from .fakes import FakeResponse, FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
HOST = "https://docs.holybro.com"
LLMS = HOST + "/llms.txt"
SPEC_PAGE = HOST + "/autopilot/pixhawk-6c/technical-specification"
SPEC_MD = SPEC_PAGE + ".md"
MD = "text/markdown; charset=utf-8"
PAGES_FILED = 106  # of the 325 pages llms.txt lists on 2026-11-07: each part's own page and its specification pages (the list below)
HELD_NO_CATEGORY = 27  # 6 baseboard, 11 radio, 7 kit and 3 root-level pages
HELD_SEVERAL_PRODUCTS = 22  # the pages of 8 parts that document several products
SHARED = {"mcu", "imus", "uarts", "dims", "motor_outputs", "can_ports", "has_baro"}  # what the saved Pixhawk 6C page states for both case variants
READ = SHARED | {"mass_g"}  # and each variant's own mass
VARIANTS = [("PIXHAWK-6C (Aluminum Case)", "Pixhawk 6C (Aluminum Case)", 59.3), ("PIXHAWK-6C (Plastic Case)", "Pixhawk 6C (Plastic Case)", 34.6)]
UARTS_NOTE = "uarts 3 from '3 general purpose serial ports' (the page's '2 GPS ports' not added: a count is read as stated, never added to another)"
PDF_URL = HOST + "/files/pixhawk-6c.pdf"
PDF_ETAG = '"pdf-1"'  # the validator the datasheet's host serves in the conditional-GET tests
LINK = "\n[Pixhawk 6C datasheet](https://docs.holybro.com/files/pixhawk-6c.pdf)\n"  # a linked datasheet, added to the saved page for the tests
ONE_WEIGHT = ("* Weight (Aluminum Case): 59.3g\n* Weight (Plastic Case): 34.6g\n", "* Weight: 59.3g\n")  # the saved page edited to state one weight
CASES = [{"variant": "Aluminum Case", "mpn": "PIXHAWK-6C (Aluminum Case)", "name": "Pixhawk 6C (Aluminum Case)"},  # the page's records, as its files carry them
         {"variant": "Plastic Case", "mpn": "PIXHAWK-6C (Plastic Case)", "name": "Pixhawk 6C (Plastic Case)"}]
SHEET = ("Synthetic datasheet written for the test", "Processor: STM32H743", "Mounting: 30.5x30.5mm", "Weight: 59.3g")
# other makers' pages the shared normaliser reads (saved 2026-11-07, excerpts in tests_scrape/fixtures)
IFLIGHT_F745 = "https://shop.iflight.com/BLITZ-Mini-F745-Flight-Controller-Pro2142"
IFLIGHT_F4 = "https://shop.iflight.com/BLITZ-Mini-F4-Flight-Controller-Pro1662"
IFLIGHT_BORG_G4 = "https://shop.iflight.com/Borg-G4-1S-AIO-Pro2392"
IFLIGHT_DEFENDER = "https://shop.iflight.com/Defender-25-F411-AIO-Pro2235"
IFLIGHT_BORG_H7_STACK = "https://shop.iflight.com/Borg-H7-Stack-60-ESC-Pro3833"
SPEEDYBEE_F7 = "https://www.speedybee.com/speedybee-f7-v3-flight-controller/"
PX4_PIXHAWK_6C = "https://docs.px4.io/main/en/flight_controller/pixhawk6c.html"


def robots() -> dict[str, str]:
    return {"docs.holybro.com": fixture_text("docs.holybro.com", "robots.txt")}


def md_capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 7), content_type=MD, sha256="e" * 64, path="/tmp/page.md")


def html_capture(url: str) -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 7), content_type="text/html", sha256="f" * 64, path="/tmp/page.html")


def failing_parser(*args, **kwargs):
    """An adapter parser that fails, as a parser bug would."""
    raise ValueError("synthetic parser failure")


class ConditionalSession(FakeSession):
    """A FakeSession that answers a conditional GET as a server keeping validators does: 304 with no body when the request's
    If-None-Match is the ETag the route serves; any other request gets the route as it is."""

    def get(self, url, headers=None, timeout=None, allow_redirects=True):
        r = super().get(url, headers, timeout)
        etag = r.headers.get("ETag")
        if etag and (headers or {}).get("If-None-Match") == etag:
            return FakeResponse(304, b"", {"ETag": etag})
        return r


def asked_whole(sess: FakeSession, url: str) -> bool:
    """The session's last request was for `url` and sent no validator: an unconditional GET."""
    last_url, headers = sess.calls[-1]
    return last_url == url and "If-None-Match" not in headers and "If-Modified-Since" not in headers


def datasheet_pdf(lines: tuple[str, ...] = SHEET) -> bytes:
    """A one-page text PDF of the given lines, written with fpdf2 (the API's PDF writer, rotorforge_api/pdf.py); its text is synthetic."""
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    for line in lines:
        pdf.cell(text=line, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def test_holybro_markdown_page_yields_one_flight_controller_candidate_per_case_variant():
    """The acceptance of CAT-031 on the saved page: processor, IMUs, UARTs and mass. The page states the mass per case ('Weight (Aluminum
    Case): 59.3g', 'Weight (Plastic Case): 34.6g'), so it gives one candidate per case, each with its own mass and every other field shared."""
    text = fixture_text("docs.holybro.com", "page_pixhawk-6c_technical-specification.md")
    assert "&#x20;" in text and "# Agent Instructions" in text and "84.8 \\* 44 \\* 12.4 mm" in text  # saved as served: GitBook's entities, escapes and appended agent section
    recs = HOLYBRO.parse_many(md_capture(SPEC_MD), text.encode(), "flight_controller", "PIXHAWK-6C", "Pixhawk 6C")
    assert [(r.mpn, r.name, r.fields["mass_g"]) for r in recs] == VARIANTS
    px4 = board_page_facts(fixture_text("docs.px4.io", "pixhawk6c_excerpt.html"))
    ids = set()
    for rec, label in zip(recs, ("Aluminum Case", "Plastic Case"), strict=True):
        assert rec.brand == "Holybro" and rec.category == "flight_controller" and rec.derivation.value == "parsed_markdown" and rec.source.publisher == "Holybro"
        f = rec.fields
        assert f["mcu"] == "STM32H743" and f["imus"] == ["ICM-42688-P", "BMI088"] and f["uarts"] == 3  # processor, IMUs and UARTs, as stated
        assert f["dims"] == {"l_mm": 84.8, "w_mm": 44.0, "h_mm": 12.4} and f["motor_outputs"] == 16 and f["can_ports"] == 2 and f["has_baro"] is True
        assert set(f) == READ  # no cell range from the voltage ratings, no current from 'IO Processor'
        # the UART count is the figure the page states, '3 general purpose serial ports', read as the board-page parser reads the same phrase on
        # PX4's page of this board; the '2 GPS ports' are not added to it (that would be a reading of the page, not a figure on it)
        assert UARTS_NOTE in rec.notes and (px4["uarts"], px4["uarts_from"]) == (f["uarts"], "3 general purpose serial ports")
        # the variant key and the statement read for it, in the record's notes; the other case's figure is on its own record, not here
        assert rec.notes[-1] == (f"variant: {label} (the page states mass_g per variant: Aluminum Case, Plastic Case); read for it: 'Weight ({label}): {f['mass_g']:g}g'; "
                                 "every other field is the page's statement for all variants")
        assert "Weight (Aluminum Case)" not in rec.unmapped and "Weight (Plastic Case)" not in rec.unmapped
        assert rec.unmapped["IO Processor"] == "STM32F103" and rec.unmapped["Mag"] == "IST8310" and rec.unmapped["Barometer"] == "MS5611"  # the barometer's part name beside has_baro
        assert rec.unmapped["Accel/Gyro"] == "BMI088 (BMI055 discontinued due to the end of production of the sensor)"  # the remark on the second IMU stays
        assert rec.unmapped["Max input voltage"] == "6V" and rec.unmapped["USB Power Input"] == "4.75~5.25V"  # an escaped tilde is a tilde
        # every field is read as stated: nothing computed
        assert rec.field_derivation == {} and rec.field_derived_from == {} and rec.field_note == {}
        assert "motor_outputs 16 from '16- PWM servo outputs'" in rec.notes and "can_ports 2 from '2 CAN Buses'" in rec.notes
        assert not any("IO Processor" in n for n in rec.notes)  # a chip that names no field (CAT-028): no reading to refuse, the statement stays in unmapped
        comp = parse_component(rec.to_component_dict())
        assert comp.id.startswith("RF-FC-") and comp.datasheet_url == SPEC_MD and set(comp.provenance) == set(f) and comp.mass_g == f["mass_g"]
        assert all(p.derivation == Derivation.PARSED_MARKDOWN and p.retrieved_at == date(2026, 11, 7) and p.derived_from == [] for p in comp.provenance.values())
        publishers = {rec.source.id: rec.source.publisher_class}
        assert comp.unsourced_fields(publishers) == [] and comp.is_sourced(publishers)  # every field the record needs, each sourced
        ids.add(comp.id)
    assert len(ids) == 2 and recs[0].source is recs[1].source  # two parts, one page
    # read as one record (`parse_specs`), the page gives the part without a mass: both figures stay visible and a note names the variants
    part = HOLYBRO.parse_specs(md_capture(SPEC_MD), text.encode(), "flight_controller", "PIXHAWK-6C", "Pixhawk 6C")
    assert set(part.fields) == SHARED and part.unmapped["Weight (Aluminum Case)"] == "59.3g" and part.unmapped["Weight (Plastic Case)"] == "34.6g"
    assert part.notes[-1] == "the page states mass_g per variant (Aluminum Case, Plastic Case): one record per variant; not read for the part, the statements kept in unmapped"


def test_holybro_llms_txt_yields_the_page_list():
    text = fixture_text("docs.holybro.com", "llms.txt")
    assert text.count(".md)") == 325 and "# Agent Instructions" in text and "index.md?ask=" in text
    entries = HOLYBRO.index_entries(text, LLMS)
    urls = [u for u, _ in entries]
    assert len(urls) == len(set(urls)) == PAGES_FILED and all(u.startswith(HOST + "/") and u.endswith(".md") for u in urls)
    meta = dict(entries)
    assert meta[SPEC_MD] == {"category": "flight_controller", "mpn": "PIXHAWK-6C", "title": "Pixhawk 6C", "page": "Technical Specification"}
    assert meta[HOST + "/autopilot/pixhawk-6c.md"] == {"category": "flight_controller", "mpn": "PIXHAWK-6C", "title": "Pixhawk 6C", "page": "Pixhawk 6C"}
    six_c = [u.removeprefix(HOST) for u in urls if "/autopilot/pixhawk-6c/" in u or u.endswith("/pixhawk-6c.md")]
    assert six_c == ["/autopilot/pixhawk-6c.md", "/autopilot/pixhawk-6c/overview.md", "/autopilot/pixhawk-6c/technical-specification.md", "/autopilot/pixhawk-6c/dimensions.md"]
    # the part's own page and its specification pages; ports, wiring, set-up, firmware and download pages state no specification
    assert not any(u.endswith(("/pixhawk-6c-ports.md", "/sample-wiring-diagram.md", "/supported-firmware.md", "/download.md", "/power-monitor-and-scale.md")) for u in urls)
    assert meta[HOST + "/autopilot/pixhawk-6x/dimensions.md"]["mpn"] == "PIXHAWK-6X" and HOST + "/autopilot/pixhawk-6x/dimensions/rev-8-current.md" not in meta
    assert meta[HOST + "/autopilot/kakute-h7-v1-v2-mini/kakute-h7-v2/overview.md"] == {"category": "flight_controller", "mpn": "KAKUTE-H7-V2", "title": "Kakute H7 v2", "page": "Overview"}
    assert meta[HOST + "/autopilot/durandal/overview-and-technical-specification.md"]["mpn"] == "DURANDAL" and meta[HOST + "/autopilot/kakute-h743-wing/dimensions.md"]["mpn"] == "KAKUTE-H743-WING"
    # family pages speak of several parts: neither they nor their own pages are filed; their parts are
    for family in ("/autopilot/kakute-h7-v1-v2-mini", "/gps-and-rtk-system/f9p-h-rtk-series", "/gps-and-rtk-system/m8n-m9n-m10-gps", "/autopilot/pixhawk-baseboards"):
        assert HOST + family + ".md" not in meta, family
    assert HOST + "/autopilot/kakute-h7-v1-v2-mini/kakute-h7-version-difference.md" not in meta and HOST + "/autopilot/kakute-h7-v1-v2-mini/kakute-h7-mini.md" in meta
    assert meta[HOST + "/gps-and-rtk-system/f9p-h-rtk-series/dronecan-f9p/specification.md"] == {"category": "gps", "mpn": "DRONECAN-F9P", "title": "DroneCAN F9P", "page": "Specification"}
    assert meta[HOST + "/peripherals/as1318c-airspeed-sensor.md"] == {"category": "sensor", "mpn": "AS1318C-AIRSPEED-SENSOR", "title": "AS1318C Airspeed Sensor", "page": "AS1318C Airspeed Sensor"}
    assert meta[HOST + "/drone-development-kit/px4-vision-dev-kit-v1.5.md"]["mpn"] == "PX4-VISION-DEV-KIT-V1.5"
    # a how-to or ports page with a sub-page of its own is no part: 'Multiple Point to Point Setup with Sik Radio' (a downloads page below it) and
    # 'Pixhawk Baseboard v2 Ports' (a PWM note below it) are not filed, and the SiK radio, no longer read as a family, is filed itself
    assert not any(u.endswith(("/multiple-point-to-point-setup-with-sik-radio.md", "/pixhawk-baseboard-v2-ports.md", "/pwm-signal-voltage-mod.md")) for u in urls)
    assert meta[HOST + "/radio/sik-telemetry-radio-v3.md"] == {"category": None, "mpn": "SIK-TELEMETRY-RADIO-V3", "title": "SiK Telemetry Radio V3", "page": "SiK Telemetry Radio V3",
                                                             "held": "the radio section names no category: held for a human"}
    # no section names a category, or the section's carrier boards are no flight controllers: filed and fetched, then held for a human (no keyword guessing)
    no_category = {u.removeprefix(HOST): m["held"] for u, m in entries if m["category"] is None}
    assert {"/ubec.md", "/pmw3901-optical-flow-sensor.md", "/radio/microhard-radio/specification.md", "/drone-development-kit/s500-frame-kit.md",
            "/autopilot/pixhawk-baseboards/pixhawk-jetson-baseboard/overview-and-specification.md"} <= set(no_category) and len(no_category) == HELD_NO_CATEGORY
    assert no_category["/ubec.md"] == "a page at the root of the site names no category: held for a human"
    assert no_category["/autopilot/pixhawk-baseboards/pixhawk-rpi-cm4-5-baseboard.md"] == "carrier boards in the autopilot section are no flight controllers: held for a human"
    # a part whose pages document several products has no single MPN: its pages are filed and fetched, then held, so no product's figures land on another's id
    several = {u.removeprefix(HOST): m for u, m in entries if m["category"] is not None and m.get("held")}
    assert len(several) == HELD_SEVERAL_PRODUCTS and all(m["mpn"] is None and "documents several products" in m["held"] for m in several.values())
    assert {m["title"] for m in several.values()} == {"H-RTK NEO-F9P Series (RM3100 Compass)", "H-RTK ZED-F9P Series (RM3100 Compass)", "Standard F9P (UART)", "Standard M10/M9N/M8N GPS",
                                                      "Micro M10/M9N GPS", "DroneCAN M9N/M8N", "MS4525DO & MS5525DSO I2C Airspeed Sensor", "Power Module"}
    assert several["/gps-and-rtk-system/zed-f9p-h-rtk-series/specification.md"] == {
        "category": "gps", "mpn": None, "title": "H-RTK ZED-F9P Series (RM3100 Compass)", "page": "Specification",
        "held": "the page documents several products ('H-RTK ZED-F9P Series (RM3100 Compass)'), so it has no single MPN: held for a human"}
    assert several["/gps-and-rtk-system/m8n-m9n-m10-gps/standard-m10-m9n-m8n-gps/dimension.md"]["held"].startswith("the page documents several products ('Standard M10/M9N/M8N GPS')")
    assert "F9P Rover Lite, F9P Helical and F9P Base" in several["/gps-and-rtk-system/f9p-h-rtk-series/standard-f9p-uart.md"]["held"]
    assert "PM07" in several["/power-module-and-pdb/power-module.md"]["held"] and several["/power-module-and-pdb/power-module.md"]["category"] == "pdb"
    assert several_products("MS4525DO & MS5525DSO I2C Airspeed Sensor", "x") and several_products("Micro M10/M9N GPS", "x") and several_products("Pixhawk 6C", "pixhawk-6c") is None
    assert several_products("Kakute H7 v2", "kakute-h7-v2") is None and several_products("JSS-LD-24-200 Radar Range Finder", "x") is None
    assert len([u for u, m in entries if not m.get("held")]) == PAGES_FILED - HELD_NO_CATEGORY - HELD_SEVERAL_PRODUCTS
    assert {m["category"] for _, m in entries} == {"flight_controller", "gps", "sensor", "pdb", None} and all(m["title"] and m["page"] and (m["mpn"] or m.get("held")) for _, m in entries)
    # company pages, the landing page, comparisons, how-to pages, LED meanings and GitBook's ask endpoint are no parts
    assert not any("/company/" in u or "/esc/" in u or "comparison" in u or "gps-led-and-buzzer" in u for u in urls)
    assert not any(u.endswith(("/welcome.md", "/index.md", "software-toggle.md", "esc-3d-file-downloads.md")) for u in urls)


def test_holybro_routes_every_page_to_its_markdown_rendering():
    a = HOLYBRO
    assert a.spec_url(SPEC_PAGE) == SPEC_MD and a.spec_url(SPEC_PAGE + "/") == SPEC_MD and a.spec_url(SPEC_MD) == SPEC_MD
    assert a.spec_url(SPEC_PAGE + "?x=1#ports") == SPEC_MD and a.spec_url(HOST + "/drone-development-kit/px4-vision-dev-kit-v1.5") == HOST + "/drone-development-kit/px4-vision-dev-kit-v1.5.md"
    for unchanged in (LLMS, HOST + "/sitemap.xml", HOST + "/", HOST, HOST + "/files/pixhawk6c.pdf", "https://holybro.com/products/pixhawk-6c"):
        assert a.spec_url(unchanged) == unchanged, unchanged
    assert a.is_product_url(SPEC_MD) and a.is_product_url(SPEC_PAGE) and a.is_product_url(HOST + "/autopilot/kakute-h7-v1-v2-mini/kakute-h7-v2/supported-firmware/inav-vtx+-and-bluetooth-setup.md")
    assert not a.is_product_url(HOST + "/files/pixhawk6c.pdf") and not a.is_product_url(HOST + "/company/about-us.md") and not a.is_product_url(HOST + "/esc/current-sensor-scale.md")
    assert a.category_of(SPEC_MD) == "flight_controller" and a.category_of(HOST + "/autopilot/pixhawk-baseboards/pixhawk-jetson-baseboard.md") is None
    assert a.mpn_of(None, None, SPEC_MD) == "PIXHAWK-6C" and a.mpn_of(None, None, HOST + "/ubec.md") == "UBEC" and a.mpn_of(None, None, "technical-specification.md") is None
    # a query or a fragment names no part (SCR-047), on the .md rendering's path as on the page's
    assert a.mpn_of(None, None, "/autopilot/pixhawk-6c/technical-specification.md?ask=x#ports") == "PIXHAWK-6C" and a.category_of(SPEC_MD + "?ask=x#ports") == "flight_controller"
    base = SourceAdapter(name="x", hosts=("x.example",), publisher="X", kind="manufacturer")
    assert base.spec_url("https://x.example/p/xy-2207") == "https://x.example/p/xy-2207"  # every other adapter reads the page at its own URL
    assert ext_for(MD, HOST + "/autopilot/pixhawk-6c") == "md" and ext_for("text/plain", SPEC_MD) == "txt"


def test_markdown_link_targets_are_read_only_in_a_markdown_page():
    """discovery.linked_files reads Markdown link targets only when the caller says the page is Markdown (the spec refresh passes
    is_markdown of the answer). A GitBook .md page gives its link targets after its HTML links; an HTML page gives its HTML links and image
    sources alone, whatever text it carries, so an HTML adapter's linked files are what they were before the Markdown route."""
    md = "See the [datasheet](https://docs.holybro.com/files/6c.pdf \"PDF\"), the [page](/autopilot/pixhawk-6c), a [drawing](</files/6c%20dims.pdf>) and ![](https://files.example.invalid/i.png)."
    assert linked_files(md, SPEC_MD, (".pdf",), markdown=True) == [HOST + "/files/6c.pdf", HOST + "/files/6c%20dims.pdf"]  # resolved against the page
    assert linked_files(md, SPEC_MD, (".pdf",)) == []  # the same text read as HTML: no href, no file
    html = '<html><body><a href="/files/a.pdf">A</a><p>Copy [b](/files/b.pdf) here</p><script>var s = "[c](/files/c.pdf)";</script></body></html>'  # synthetic
    assert linked_files(html, SPEC_PAGE, (".pdf",)) == [HOST + "/files/a.pdf"]
    assert linked_files(html, SPEC_PAGE, (".pdf",), markdown=True) == [HOST + "/files/a.pdf", HOST + "/files/b.pdf", HOST + "/files/c.pdf"]
    # a fragment never reaches the server (SCR-047): a target that carries one is the file without it, listed once beside the same file's HTML link
    frag = '<a href="/files/6c.pdf">PDF</a>, the [datasheet, page 2](https://docs.holybro.com/files/6c.pdf#page=2) and the [drawing](/files/6c-dims.pdf#top)'
    assert linked_files(frag, SPEC_MD, (".pdf",), markdown=True) == [HOST + "/files/6c.pdf", HOST + "/files/6c-dims.pdf"]
    # saved HTML pages keep their lists exactly: SpeedyBee's two manuals, KDE's five PDFs, APC's 387 .dat files
    speedybee = linked_files(fixture_text("speedybee.com", "product_f7-v3-flight-controller_excerpt.html"), "https://www.speedybee.com/speedybee-f7-v3-flight-controller/", (".pdf", ".dat"))
    manuals = "https://store-fhxxhuiq8q.mybigcommerce.com/product_images/img_SpeedyBee_F7V3_Stack/SpeedyBee_F7V3_Stack_Manual_"
    assert speedybee == [manuals + "EN.pdf", manuals + "CN.pdf"]
    kde = linked_files(fixture_text("kdedirect.com", "product_kde6213xf-108_excerpt.html"), "https://www.kdedirect.com/products/kde6213xf-108", (".pdf", ".dat"))
    assert len(kde) == 5 and all(u.startswith("https://cdn.shopify.com/s/files/1/0496/8205/files/") for u in kde)
    apc = linked_files(fixture_text("apcprop.com", "performance-data_excerpt.html"), "https://www.apcprop.com/technical-information/performance-data/", (".dat",))
    assert len(apc) == 387 and all(u.startswith("https://www.apcprop.com/") and u.lower().endswith(".dat") for u in apc)


def test_holybro_discovery_files_the_markdown_pages_from_llms_txt(tmp_path):
    assert REGISTRY["holybro"] is HOLYBRO and HOLYBRO.status == "built" and HOLYBRO.seeds == (LLMS,) and HOLYBRO.route.value == "http" and HOLYBRO.kind == "manufacturer"
    assert parse_sitemap(fixture_bytes("docs.holybro.com", "sitemap.xml")) == ([], [HOST + "/sitemap-pages.xml"]) and "not a seed" in HOLYBRO.extra["sitemap"]  # the same pages without the tree
    sess = FakeSession()
    sess.add(LLMS, 200, fixture_bytes("docs.holybro.com", "llms.txt"), MD)
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots())
    rep = jobs.discover("holybro", rt=rt)
    assert rep["errors"] == [] and rep["skipped"] is None and rep["added"] == PAGES_FILED
    fr = Frontier(rt.settings.frontier_dir, "holybro")
    assert all(u.endswith(".md") and r.kind == "product" and r.status == "discovered" and r.parent_url == LLMS for u, r in fr.records.items())
    assert fr.records[SPEC_MD].meta == {"category": "flight_controller", "mpn": "PIXHAWK-6C", "title": "Pixhawk 6C", "page": "Technical Specification"}
    assert sess.urls() == [LLMS] and rt.fetcher.pacer.state("docs.holybro.com").requests == 1  # one request: the whole page list
    assert jobs.discover("holybro", rt=rt)["added"] == 0 and fr.records[SPEC_MD].meta["mpn"] == "PIXHAWK-6C"  # re-discovery adds nothing


def test_holybro_refresh_specs_reads_the_markdown_pages_into_a_candidate_file(tmp_path):
    body = fixture_text("docs.holybro.com", "page_pixhawk-6c_technical-specification.md") + LINK
    sess = FakeSession()
    sess.add(LLMS, 200, fixture_bytes("docs.holybro.com", "llms.txt"), MD)
    sess.add(SPEC_MD, 200, body, MD, ETag='"hb-1"')
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots())
    jobs.discover("holybro", rt=rt)
    rep = jobs.refresh_specs("holybro", rt=rt)
    # the fake session serves the one saved page: the other discovered pages answer 404 and are marked gone; the pages without a category would be held
    assert rep["fetched"] == 1 and rep["gone"] == PAGES_FILED - 1 and rep["candidates"] == 2 and rep["held"] == [] and rep["errors"] == [] and rep["blocked"] == 0 and rep["linked"] == 1
    srcs, items = read_candidates(rep["candidates_file"])
    assert [(c["mpn"], c["name"], c["mass_g"]) for c in items] == VARIANTS and len({c["id"] for c in items}) == 2  # one candidate per case, from the one page
    for c in items:
        assert c["id"].startswith("RF-FC-") and c["brand"] == "Holybro" and c["category"] == "flight_controller"
        assert c["mcu"] == "STM32H743" and c["imus"] == ["ICM-42688-P", "BMI088"] and c["uarts"] == 3 and c["motor_outputs"] == 16
        assert set(c["provenance"]) == READ and all(p["derivation"] == "parsed_markdown" and "derived_from" not in p for p in c["provenance"].values())
        assert c["datasheet_url"] == SPEC_MD and c["capture"]["path"].endswith(".md") and f"variant: {c['name'].removeprefix('Pixhawk 6C (').rstrip(')')} (" in c["notes"]
    assert len(srcs) == 1 and srcs[0].terms.value == "silent" and srcs[0].access.value == "http" and srcs[0].publisher_class.value == "manufacturer" and srcs[0].cost.value == "free"
    fr = Frontier(rt.settings.frontier_dir, "holybro")
    rec = fr.records[SPEC_MD]
    assert rec.status == "fetched" and rec.etag == '"hb-1"' and rec.content_sha
    pdf = fr.records[PDF_URL]
    # the datasheet is filed after the page is parsed, with the page's cases: it is read once per case, so no figure of it lands on a
    # 'PIXHAWK-6C' that no record of the page has (the next test reads it)
    assert pdf.kind == "pdf" and pdf.parent_url == SPEC_MD and pdf.meta == {"category": "flight_controller", "mpn": "PIXHAWK-6C", "title": "Pixhawk 6C", "variants": CASES}


def test_a_datasheet_the_page_links_gives_its_figures_to_both_case_records(tmp_path):
    """A datasheet linked from a page that gives one record per case speaks of the whole part: the spec refresh reads it into one record
    per case, on the cases' component ids, and none under the bare 'PIXHAWK-6C' that no record of the page has. Merged with the page's
    records, each case carries the datasheet's figures beside its own; the plastic case's mass disagrees with the datasheet's single mass,
    and the merge flags that source conflict instead of choosing."""
    sess = FakeSession()
    sess.add(LLMS, 200, fixture_bytes("docs.holybro.com", "llms.txt"), MD)
    sess.add(SPEC_MD, 200, fixture_text("docs.holybro.com", "page_pixhawk-6c_technical-specification.md") + LINK, MD)
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots())
    jobs.discover("holybro", rt=rt)
    first = jobs.refresh_specs("holybro", rt=rt)  # the page: one record per case, and the datasheet filed with the cases
    assert first["candidates"] == 2 and first["linked"] == 1 and Frontier(rt.settings.frontier_dir, "holybro").records[PDF_URL].meta["variants"] == CASES
    srcs, pages = read_candidates(first["candidates_file"])
    sess.add(PDF_URL, 200, datasheet_pdf(), "application/pdf")
    rt.now = NOW + timedelta(hours=1)  # the next run, an hour later: the datasheet is due, the page is not
    second = jobs.refresh_specs("holybro", rt=rt)
    assert second["fetched"] == 1 and second["candidates"] == 2 and second["errors"] == [] and second["held"] == [] and sess.urls()[-1] == PDF_URL
    srcs2, sheets = read_candidates(second["candidates_file"])
    assert [(c["mpn"], c["name"]) for c in sheets] == [(m, n) for m, n, _ in VARIANTS] and [c["id"] for c in sheets] == [c["id"] for c in pages]
    assert "PIXHAWK-6C" not in {c["mpn"] for c in pages + sheets}  # no record under the part's bare MPN
    for c, case in zip(sheets, CASES, strict=True):
        assert (c["mcu"], c["mount_mm"], c["mass_g"]) == ("STM32H743", "30.5x30.5", 59.3) and c["datasheet_url"] == PDF_URL and c["capture"]["path"].endswith(".pdf")
        assert set(c["provenance"]) == {"mcu", "mount_mm", "mass_g"} and all(p["derivation"] == "parsed_pdf" and p["source_id"] == srcs2[0].id for p in c["provenance"].values())
        assert (f"variant: {case['variant']} (the page that links this document, {SPEC_MD}, states fields per variant: Aluminum Case, Plastic Case); every field is "
                "this document's statement for the whole part, the same for all variants") in c["notes"]
    merged, conflicts = merge_candidates(pages + sheets, {s.id: s.publisher_class for s in srcs + srcs2})
    by_mpn = {c["mpn"]: c for c in merged}
    assert sorted(by_mpn) == [m for m, _, _ in VARIANTS]  # two components, one per case
    alu, plastic = by_mpn["PIXHAWK-6C (Aluminum Case)"], by_mpn["PIXHAWK-6C (Plastic Case)"]
    for c in (alu, plastic):
        assert c["mount_mm"] == "30.5x30.5" and c["provenance"]["mount_mm"]["source_id"] == srcs2[0].id  # the datasheet's figure on each case
        assert c["uarts"] == 3 and c["provenance"]["uarts"]["source_id"] == srcs[0].id and c["mcu"] == "STM32H743"  # the page's figures stay
    assert alu["mass_g"] == 59.3 and alu["source_conflict"] is False  # the page and the datasheet agree on the aluminium case
    assert plastic["source_conflict"] is True and [(f.component_id, f.detail) for f in conflicts] == [(plastic["id"], "mass_g: 34.6 vs 59.3 across 2 sources")]


def test_the_files_a_page_links_follow_its_latest_reading(tmp_path, monkeypatch):
    """A page whose parse fails gives no record, so the part its datasheet's figures belong to is unknown: the datasheet is filed held with
    the reason, fetched and saved, and gives no candidate. The page's next reading lifts the hold and files the cases; a later reading that
    states one weight (the saved page edited for the test) takes the cases away. The datasheet's host answers conditional GETs (an ETag,
    then 304 to a request that sends it back; Holybro's own .md pages carry no validator in the saved captures). Each change of the
    datasheet's names drops its validators and makes it due, so its next request is unconditional and it is read under the page's latest
    names: one record per case after the hold is lifted, the part's one record after the cases are taken away. While its names stay,
    it is asked with its ETag and the 304 reads nothing."""
    page = fixture_text("docs.holybro.com", "page_pixhawk-6c_technical-specification.md")
    sess = ConditionalSession()
    sess.add(LLMS, 200, fixture_bytes("docs.holybro.com", "llms.txt"), MD)
    sess.add(SPEC_MD, 200, page + LINK, MD)  # without a validator, as Holybro serves its .md pages
    sess.add(PDF_URL, 200, datasheet_pdf(), "application/pdf", ETag=PDF_ETAG)
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots())
    jobs.discover("holybro", rt=rt)
    monkeypatch.setattr(type(HOLYBRO), "parse_many", failing_parser)  # on the class: undoing a patch on the shared instance would leave the method on it
    failed = jobs.refresh_specs("holybro", rt=rt)
    hold = "the page that links it was not parsed (ValueError), so the part its figures belong to is unknown: held for a human"
    assert failed["candidates"] == 0 and failed["linked"] == 1 and failed["renamed"] == 0 and failed["errors"] == [f"{SPEC_MD}: parse failed: ValueError: synthetic parser failure"]
    assert Frontier(rt.settings.frontier_dir, "holybro").records[PDF_URL].meta == {"category": "flight_controller", "mpn": "PIXHAWK-6C", "title": "Pixhawk 6C", "held": hold}
    monkeypatch.undo()
    rt.now = NOW + timedelta(days=31)  # the page is due again
    second = jobs.refresh_specs("holybro", rt=rt)  # the datasheet first (never fetched): held; then the page, read this time
    assert second["fetched"] == 2 and second["held"] == [{"url": PDF_URL, "why": hold}] and second["renamed"] == 1
    assert [c["mpn"] for c in read_candidates(second["candidates_file"])[1]] == [c["mpn"] for c in CASES]  # the page's records; the held datasheet gave none
    pdf = Frontier(rt.settings.frontier_dir, "holybro").records[PDF_URL]
    assert pdf.status == "fetched" and pdf.content_sha and pdf.meta["variants"] == CASES and "held" not in pdf.meta  # fetched and saved under the hold, then renamed
    assert pdf.etag is None and pdf.last_modified is None and pdf.next_due is None  # no validator kept, due at once
    rt.now = NOW + timedelta(days=32)  # the next day's run: only the datasheet is due
    third = jobs.refresh_specs("holybro", rt=rt)
    assert third["due"] == third["fetched"] == 1 and third["unchanged"] == 0 and third["errors"] == [] and asked_whole(sess, PDF_URL)
    assert [(c["mpn"], c["datasheet_url"]) for c in read_candidates(third["candidates_file"])[1]] == [(case["mpn"], PDF_URL) for case in CASES]  # one record per case
    assert Frontier(rt.settings.frontier_dir, "holybro").records[PDF_URL].etag == PDF_ETAG  # kept again for the next conditional request
    one_weight = page.replace(*ONE_WEIGHT)
    assert one_weight != page
    sess.add(SPEC_MD, 200, one_weight + LINK, MD)
    rt.now = NOW + timedelta(days=62)  # the page is due (day 61) before the datasheet (day 62)
    fourth = jobs.refresh_specs("holybro", rt=rt)
    assert fourth["fetched"] == 2 and fourth["unchanged"] == 0 and fourth["renamed"] == 1 and fourth["errors"] == [] and asked_whole(sess, PDF_URL)  # later in the same run
    assert [(c["mpn"], c["datasheet_url"]) for c in read_candidates(fourth["candidates_file"])[1]] == [
        ("PIXHAWK-6C", SPEC_MD), ("PIXHAWK-6C", PDF_URL)]  # the page's one record and the datasheet's, on one component id
    assert "variants" not in Frontier(rt.settings.frontier_dir, "holybro").records[PDF_URL].meta
    rt.now = NOW + timedelta(days=93)  # both due, the page first (same date, URL order); nothing renames the datasheet now
    fifth = jobs.refresh_specs("holybro", rt=rt)
    assert fifth["fetched"] == fifth["unchanged"] == 1 and fifth["renamed"] == 0 and sess.calls[-1] == (PDF_URL, {"User-Agent": rt.settings.user_agent, "If-None-Match": PDF_ETAG})
    assert [(c["mpn"], c["datasheet_url"]) for c in read_candidates(fifth["candidates_file"])[1]] == [("PIXHAWK-6C", SPEC_MD)]  # the 304 read nothing


def test_a_datasheet_read_before_its_page_states_cases_is_read_again_once_per_case(tmp_path):
    """The variants arrive later. The page states one weight (the saved page edited for the test) when the datasheet is first read, so
    the datasheet gives the part's one record and its host's ETag is kept. A month later the page states the mass per case (the saved
    page): it gives the two case records and files the cases on the datasheet, which loses its ETag and is asked whole later in the same
    run, so its figures land on both case ids instead of only under the bare 'PIXHAWK-6C' that no record of the page has. With the names
    unchanged, the next month's request is conditional and its 304 reads nothing."""
    page = fixture_text("docs.holybro.com", "page_pixhawk-6c_technical-specification.md")
    sess = ConditionalSession()
    sess.add(LLMS, 200, fixture_bytes("docs.holybro.com", "llms.txt"), MD)
    sess.add(SPEC_MD, 200, page.replace(*ONE_WEIGHT) + LINK, MD)
    sess.add(PDF_URL, 200, datasheet_pdf(), "application/pdf", ETag=PDF_ETAG)
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots())
    jobs.discover("holybro", rt=rt)
    first = jobs.refresh_specs("holybro", rt=rt)  # the page's one record; the datasheet filed under the part's name
    assert first["linked"] == 1 and first["renamed"] == 0 and [c["mpn"] for c in read_candidates(first["candidates_file"])[1]] == ["PIXHAWK-6C"]
    rt.now = NOW + timedelta(days=1)
    second = jobs.refresh_specs("holybro", rt=rt)  # the datasheet, read as the part's one record
    assert second["fetched"] == 1 and [(c["mpn"], c["datasheet_url"]) for c in read_candidates(second["candidates_file"])[1]] == [("PIXHAWK-6C", PDF_URL)]
    assert Frontier(rt.settings.frontier_dir, "holybro").records[PDF_URL].etag == PDF_ETAG
    sess.add(SPEC_MD, 200, page + LINK, MD)  # the page now states the mass per case
    rt.now = NOW + timedelta(days=31)  # the page is due (day 30) before the datasheet (day 31)
    third = jobs.refresh_specs("holybro", rt=rt)
    assert third["fetched"] == 2 and third["unchanged"] == 0 and third["renamed"] == 1 and third["errors"] == [] and third["held"] == [] and asked_whole(sess, PDF_URL)
    _, items = read_candidates(third["candidates_file"])
    pages, sheets = [c for c in items if c["datasheet_url"] == SPEC_MD], [c for c in items if c["datasheet_url"] == PDF_URL]
    assert [(c["mpn"], c["mass_g"]) for c in pages] == [(m, g) for m, _, g in VARIANTS]
    assert [c["mpn"] for c in sheets] == [m for m, _, _ in VARIANTS] and [c["id"] for c in sheets] == [c["id"] for c in pages]  # the datasheet's records on the case ids
    for c, case in zip(sheets, CASES, strict=True):
        assert (c["mcu"], c["mount_mm"], c["mass_g"]) == ("STM32H743", "30.5x30.5", 59.3) and f"variant: {case['variant']} (the page that links this document" in c["notes"]
    rt.now = NOW + timedelta(days=62)  # both due, the page first (same date, URL order); the names are unchanged
    fourth = jobs.refresh_specs("holybro", rt=rt)
    assert fourth["fetched"] == fourth["unchanged"] == 1 and fourth["renamed"] == 0 and sess.calls[-1] == (PDF_URL, {"User-Agent": rt.settings.user_agent, "If-None-Match": PDF_ETAG})
    assert [c["datasheet_url"] for c in read_candidates(fourth["candidates_file"])[1]] == [SPEC_MD, SPEC_MD]


def test_a_renamed_file_keeps_no_validator_and_is_due_unless_blocked_gone_or_backing_off(tmp_path):
    """What a page's renaming does to a linked file in each state the frontier holds. Fetched: no ETag or Last-Modified kept, due at once.
    In its failure backoff: no validator kept, the retry time kept. Blocked or gone: stays so, never due. Filed and never fetched: nothing
    to drop, still due. A reading that leaves the names as they were changes nothing: the file keeps its validators and its schedule."""
    fr = Frontier(tmp_path, "holybro")
    name = {"category": "flight_controller", "mpn": "PIXHAWK-6C", "title": "Pixhawk 6C"}
    modified = "Sat, 07 Nov 2026 18:48:09 GMT"
    url = {s: f"{HOST}/files/{s}.pdf" for s in ("same", "fetched", "backoff", "blocked", "gone", "new")}
    for s in ("same", "fetched", "backoff", "blocked", "gone"):
        fr.add(url[s], "pdf", parent_url=SPEC_MD, meta=name)
        fr.mark_fetched(url[s], "a" * 64, PDF_ETAG, modified, NOW)
    fr.add(url["new"], "pdf", parent_url=SPEC_MD, meta=name)
    fr.mark_failed(url["backoff"], "HTTP 503", NOW)
    fr.mark_blocked(url["blocked"], "challenge page")
    fr.mark_gone(url["gone"], 404)
    out = {"linked": 0, "renamed": 0}
    jobs._file_linked(fr, [url["same"]], SPEC_MD, name, out)  # the names it has
    jobs._file_linked(fr, [url[s] for s in ("fetched", "backoff", "blocked", "gone", "new")], SPEC_MD, name, out, variants=CASES)  # the page gave its cases
    r = {s: fr.records[u] for s, u in url.items()}
    later = NOW + timedelta(days=1)
    assert out == {"linked": 6, "renamed": 5} and "variants" not in r["same"].meta and all(r[s].meta["variants"] == CASES for s in url if s != "same")
    assert (r["same"].etag, r["same"].last_modified, r["same"].next_due) == (PDF_ETAG, modified, (NOW + timedelta(days=30)).isoformat(timespec="seconds"))
    assert all(r[s].etag is None and r[s].last_modified is None for s in url if s != "same")
    assert r["fetched"].next_due is None and r["fetched"].is_due(NOW)
    assert r["backoff"].next_due == (NOW + timedelta(hours=24)).isoformat(timespec="seconds") and not r["backoff"].is_due(NOW) and r["backoff"].is_due(later)
    assert r["blocked"].status == "blocked" and not r["blocked"].is_due(later) and r["gone"].status == "gone" and not r["gone"].is_due(later)
    assert r["new"].status == "discovered" and r["new"].is_due(NOW) and not r["same"].is_due(later)


def test_rediscovery_lifts_a_hold_llms_txt_no_longer_gives(tmp_path):
    """A hold Holybro's index reader gives a page is its statement on each reading of llms.txt. The saved llms.txt holds the Standard
    M10/M9N/M8N GPS pages (several products): the overview is fetched, saved and held. When llms.txt names the part as one product (the
    saved file with that title edited for the test), re-discovery lifts the hold, names the part and makes the saved page due at once,
    so the next refresh reads it into a candidate instead of a month later; a reading that gives the hold again sets it again."""
    title = "Standard M10/M9N/M8N GPS"
    overview = HOST + "/gps-and-rtk-system/m8n-m9n-m10-gps/standard-m10-m9n-m8n-gps/overview.md"
    llms = fixture_text("docs.holybro.com", "llms.txt")
    edited = llms.replace(f"[{title}]", "[Standard M10 GPS]")
    assert llms.count(f"[{title}]") == 1 and edited != llms
    renamed = len([u for u, m in HOLYBRO.index_entries(llms, LLMS) if m["title"] == title])  # the part's filed pages: its own page and its specification pages
    held = f"the page documents several products ('{title}'), so it has no single MPN: held for a human"
    sess = FakeSession()
    sess.add(LLMS, 200, llms, MD)
    sess.add(overview, 200, "# Overview\n\n* Weight: 32g\n", MD)  # synthetic page body
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots())
    assert jobs.discover("holybro", rt=rt)["renamed"] == 0
    first = jobs.refresh_specs("holybro", rt=rt)
    assert first["fetched"] == 1 and first["held"] == [{"url": overview, "why": held}] and first["candidates"] == 0
    rec = Frontier(rt.settings.frontier_dir, "holybro").records[overview]
    assert rec.status == "fetched" and rec.content_sha and rec.meta["held"] == held and rec.next_due == (NOW + timedelta(days=30)).isoformat(timespec="seconds")
    sess.add(LLMS, 200, edited, MD)
    rt.now = NOW + timedelta(days=7)  # the next discovery
    again = jobs.discover("holybro", rt=rt)
    assert again["errors"] == [] and again["added"] == 0 and again["renamed"] == renamed > 1
    rec = Frontier(rt.settings.frontier_dir, "holybro").records[overview]
    assert rec.meta == {"category": "gps", "mpn": "STANDARD-M10-M9N-M8N-GPS", "title": "Standard M10 GPS", "page": "Overview"}  # the hold lifted
    assert rec.next_due is None and rec.is_due(rt.now)
    second = jobs.refresh_specs("holybro", rt=rt)
    assert second["fetched"] == 1 and second["held"] == [] and second["errors"] == []
    assert [(c["mpn"], c["name"], c["mass_g"]) for c in read_candidates(second["candidates_file"])[1]] == [("STANDARD-M10-M9N-M8N-GPS", "Standard M10 GPS", 32)]
    sess.add(LLMS, 200, llms, MD)
    rt.now = NOW + timedelta(days=14)
    assert jobs.discover("holybro", rt=rt)["renamed"] == renamed
    rec = Frontier(rt.settings.frontier_dir, "holybro").records[overview]
    assert rec.meta["held"] == held and rec.meta["title"] == title and rec.is_due(rt.now)
    assert jobs.refresh_specs("holybro", rt=rt)["held"] == [{"url": overview, "why": held}]


def test_a_page_read_as_one_record_names_its_files_whether_or_not_its_parse_succeeds(tmp_path, monkeypatch):
    """The hold after a failed parse is for a page the adapter may split into several records (`parse_many`). A page the adapter reads as
    one record is named by its frontier entry, so its datasheets are filed under that name when its parse fails as when it succeeds, and
    none carries variants: KDE Direct's saved product page (five datasheets) through the spec refresh."""
    kde_page = "https://www.kdedirect.com/products/kde6213xf-108"
    name = {"category": "motor", "mpn": "KDE6213XF-108", "title": "KDE6213XF-108"}
    for broken in (False, True):
        sess = FakeSession()
        sess.add(kde_page, 200, fixture_text("kdedirect.com", "product_kde6213xf-108_excerpt.html"))
        rt = make_runtime(tmp_path / str(broken), sess, NOW)
        fr = Frontier(rt.settings.frontier_dir, "kde")
        fr.add(kde_page, "product", meta=name)
        fr.save()
        if broken:
            monkeypatch.setattr(type(REGISTRY["kde"]), "parse_specs", failing_parser)
        rep = jobs.refresh_specs("kde", rt=rt)
        assert rep["fetched"] == 1 and rep["linked"] == 5 and rep["candidates"] == (0 if broken else 1), broken
        assert rep["errors"] == ([f"{kde_page}: parse failed: ValueError: synthetic parser failure"] if broken else []), broken
        pdfs = [r for r in Frontier(rt.settings.frontier_dir, "kde").records.values() if r.kind == "pdf"]
        assert len(pdfs) == 5 and all(r.meta == name and r.parent_url == kde_page for r in pdfs), broken


def test_a_page_url_in_the_frontier_or_the_fetch_command_is_read_at_its_markdown_rendering(tmp_path, monkeypatch, capsys):
    page = fixture_text("docs.holybro.com", "page_pixhawk-6c_technical-specification.md")
    sess = FakeSession()
    sess.add(SPEC_MD, 200, page, MD)
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots())
    fr = Frontier(rt.settings.frontier_dir, "holybro")
    fr.add(SPEC_PAGE, "product", meta={"category": "flight_controller", "mpn": "PIXHAWK-6C", "title": "Pixhawk 6C"})  # a page URL, as a person would file it
    fr.save()
    assert jobs.refresh_specs("holybro", rt=rt, dry_run=True)["would_fetch"] == [SPEC_MD] and sess.urls() == []  # the plan names the URL the run fetches
    rep = jobs.refresh_specs("holybro", rt=rt)
    assert rep["fetched"] == 1 and rep["candidates"] == 2 and sess.urls() == [SPEC_MD]  # the HTML shell is never fetched
    _, items = read_candidates(rep["candidates_file"])
    assert [(c["mpn"], c["name"], c["mass_g"]) for c in items] == VARIANTS and all(c["datasheet_url"] == SPEC_MD and c["uarts"] == 3 for c in items)
    assert Frontier(rt.settings.frontier_dir, "holybro").records[SPEC_PAGE].status == "fetched"
    # the fetch command writes what the page gives: one candidate per case, the MPN and name it is given followed by the variant
    sess2 = FakeSession()
    sess2.add(SPEC_MD, 200, page, MD)
    monkeypatch.setattr(jobs, "runtime", lambda *args, **kwargs: make_runtime(tmp_path / "cli", sess2, NOW, robots_texts=robots()))
    out = tmp_path / "pixhawk-6c.json"
    assert cli.main(["fetch", "--url", SPEC_PAGE, "--category", "flight_controller", "--brand", "Holybro", "--mpn", "PIXHAWK-6C", "--name", "Pixhawk 6C", "--publisher", "Holybro",
                     "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert sess2.urls() == [SPEC_MD] and printed.count("RF-FC-") == 2 and "PIXHAWK-6C (Plastic Case)" in printed
    srcs2, items2 = read_candidates(out)
    assert [(c["mpn"], c["name"], c["mass_g"]) for c in items2] == VARIANTS and [c["id"] for c in items2] == [c["id"] for c in items]
    assert all(c["mcu"] == "STM32H743" and c["uarts"] == 3 and c["provenance"]["imus"]["derivation"] == "parsed_markdown" for c in items2) and srcs2[0].terms.value == "silent"


class NoRequest:
    """A session that fails the test on any request: a reparse reads the capture store and nothing else."""

    def get(self, url, headers=None, timeout=None, allow_redirects=True):
        raise AssertionError(f"a reparse must not request anything; it asked for {url}")


def test_reparse_reads_the_markdown_route_as_the_spec_refresh_does(tmp_path):
    """reparse (SCR-042) names and parses each saved capture as the spec refresh does, so the Markdown route gives the same candidates
    without a request: a page URL a person filed is read at the capture of its .md rendering (`spec_url`, where the refresh saved it)
    and gives the two case records; the datasheet the page linked gives one record per case from the cases its frontier entry carries,
    never one under the bare 'PIXHAWK-6C'; a page llms.txt holds stays held with the reason."""
    several = HOST + "/gps-and-rtk-system/m8n-m9n-m10-gps/standard-m10-m9n-m8n-gps/overview.md"
    entry = dict(HOLYBRO.index_entries(fixture_text("docs.holybro.com", "llms.txt"), LLMS))[several]
    sess = FakeSession()
    sess.add(SPEC_MD, 200, fixture_text("docs.holybro.com", "page_pixhawk-6c_technical-specification.md") + LINK, MD)
    sess.add(several, 200, "# Overview\n\n* Weight: 32g\n", MD)  # synthetic page body: what a held page says is never read
    sess.add(PDF_URL, 200, datasheet_pdf(), "application/pdf")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots())
    fr = Frontier(rt.settings.frontier_dir, "holybro")
    fr.add(SPEC_PAGE, "product", meta={"category": "flight_controller", "mpn": "PIXHAWK-6C", "title": "Pixhawk 6C"})  # a page URL, as a person would file it
    fr.add(several, "product", meta=entry)
    fr.save()
    first = jobs.refresh_specs("holybro", rt=rt)  # the page's two case records and the held page; the datasheet filed with the cases
    rt.now = NOW + timedelta(hours=1)
    second = jobs.refresh_specs("holybro", rt=rt)  # the datasheet, once per case
    assert (first["candidates"], first["held"], second["candidates"]) == (2, [{"url": several, "why": entry["held"]}], 2) and sess.urls() == [SPEC_MD, several, PDF_URL]
    refreshed = read_candidates(first["candidates_file"])[1] + read_candidates(second["candidates_file"])[1]
    later = make_runtime(tmp_path, NoRequest(), NOW + timedelta(days=1), robots_texts=robots())
    plan = jobs.reparse("holybro", rt=later, dry_run=True)
    assert plan["would_parse"] == [SPEC_MD, several, PDF_URL] and plan["records"] == plan["captures"] == 3 and plan["no_capture"] == 0
    rep = jobs.reparse("holybro", rt=later)
    assert rep["reparsed"] == 3 and rep["candidates"] == 4 and rep["errors"] == [] and rep["held"] == [{"url": several, "why": entry["held"]}] and later.fetcher.log == []
    _, items = read_candidates(rep["candidates_file"])

    def key(c: dict) -> tuple:
        return c["id"], c["mpn"], c["name"], c["datasheet_url"], c["mass_g"], c["mcu"], c["capture"]["sha256"]

    assert [key(c) for c in items] == [key(c) for c in refreshed]
    assert [(c["mpn"], c["datasheet_url"]) for c in items] == [(m, SPEC_MD) for m, _, _ in VARIANTS] + [(m, PDF_URL) for m, _, _ in VARIANTS]


def test_holybro_pages_that_cannot_become_one_record_are_saved_and_held_with_the_reason(tmp_path):
    """A page of a part documenting several products and a page in a section without a category are fetched and saved verbatim, then held
    with the adapter's reason instead of becoming a candidate; a datasheet linked from the held page inherits the reason and no MPN."""
    several = HOST + "/gps-and-rtk-system/m8n-m9n-m10-gps/standard-m10-m9n-m8n-gps/overview.md"
    radio = HOST + "/radio/sik-telemetry-radio-v3.md"
    body = "# Overview\n\n* Weight: 32g\n\n[datasheet](https://docs.holybro.com/files/m10-m9n-m8n.pdf)\n"  # synthetic page body: what a held page says is never read
    sess = FakeSession()
    sess.add(LLMS, 200, fixture_bytes("docs.holybro.com", "llms.txt"), MD)
    sess.add(SPEC_MD, 200, fixture_text("docs.holybro.com", "page_pixhawk-6c_technical-specification.md"), MD)
    sess.add(several, 200, body, MD)
    sess.add(radio, 200, "# SiK Telemetry Radio V3\n\n* Weight: 15g\n", MD)
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots())
    jobs.discover("holybro", rt=rt)
    rep = jobs.refresh_specs("holybro", rt=rt)
    assert rep["fetched"] == 3 and rep["candidates"] == 2 and rep["errors"] == [] and rep["linked"] == 1
    held = {h["url"]: h["why"] for h in rep["held"]}
    assert held == {several: "the page documents several products ('Standard M10/M9N/M8N GPS'), so it has no single MPN: held for a human",
                    radio: "the radio section names no category: held for a human"}
    _, items = read_candidates(rep["candidates_file"])
    assert [c["mpn"] for c in items] == ["PIXHAWK-6C (Aluminum Case)", "PIXHAWK-6C (Plastic Case)"]  # the held pages gave no candidate
    fr = Frontier(rt.settings.frontier_dir, "holybro")
    assert fr.records[several].status == "fetched" and fr.records[several].content_sha and fr.records[radio].status == "fetched"  # saved for a later read
    pdf = fr.records[HOST + "/files/m10-m9n-m8n.pdf"]
    assert pdf.parent_url == several and pdf.meta["mpn"] is None and pdf.meta["held"] == held[several] and pdf.meta["category"] == "gps"


def test_the_shared_normaliser_reads_other_makers_saved_pages_as_they_state_them():
    """The keys and readings the normaliser learned for this route apply to every parser: 'Barometer', 'Barometers' and 'Baro' give
    has_baro from a bare answer only, 'FMU Processor' gives mcu, 'Accel/Gyro' gives imus, and an IMU statement is read only when every
    name in it is a sensor's. So they are checked on other makers' pages saved 2026-11-07. iFlight prints four barometer answers:
    'Barometer: DPS310' gives True with the part name kept in unmapped, 'Barometer: Yes' True, 'Baro: NO' False, and 'Barometer: N/A'
    leaves has_baro absent with the statement kept, never True. SpeedyBee's 'Barometer: BMP280' gives True with the part name kept. On
    PX4's board page the generic parser's barometer, processor and IMU readings stay left out of the record (firmware_boards keeps mass
    and dimensions only from it) and the statement behind every reading left out stays in unmapped, value and all. The two iFlight AIO
    boards name no category on iFlight's store (the adapter holds them); their flight-controller blocks are read here as a flight
    controller's statements. iFlight's Borg H7 stack page states its flight controller's 'Barometer: SPA06-003': a stack's model holds no
    has_baro, so on the stack record the key names no field and the statement stays in unmapped, as before the key was learned."""
    a = IFLIGHT
    assert a.category_of(IFLIGHT_F745) == a.category_of(IFLIGHT_F4) == "flight_controller" and a.category_of(IFLIGHT_BORG_G4) is None and a.category_of(IFLIGHT_DEFENDER) is None
    f745 = a.parse_specs(html_capture(IFLIGHT_F745), fixture_bytes("shop.iflight.com", "product_blitz-mini-f745_excerpt.html"), "flight_controller", "BLITZ MINI F745",
                         "BLITZ Mini F745 Flight Controller")
    assert f745.fields["has_baro"] is True and f745.unmapped["Barometer"] == "DPS310"
    assert f745.fields["mcu"] == "STM32F745" and f745.fields["imus"] == ["ICM42688"] and f745.fields["uarts"] == 6 and f745.fields["mass_g"] == 4.8
    f4 = a.parse_specs(html_capture(IFLIGHT_F4), fixture_bytes("shop.iflight.com", "product_blitz-mini-f4_excerpt.html"), "flight_controller", "BLITZ MINI F4",
                       "BLITZ Mini F4 Flight Controller")
    assert f4.fields["has_baro"] is False and "Baro" not in f4.unmapped  # the bare answer is the whole statement
    assert f4.fields["mcu"] == "STM32F405" and f4.fields["imus"] == ["MPU6000"] and f4.fields["uarts"] == 6 and f4.fields["mass_g"] == 5.0
    borg = a.parse_specs(html_capture(IFLIGHT_BORG_G4), fixture_bytes("shop.iflight.com", "product_borg-g4-1s-aio_excerpt.html"), "flight_controller", "BORG G4", "Borg G4 1S AIO")
    assert "has_baro" not in borg.fields and borg.unmapped["Barometer"] == "N/A"  # no answer: absent, never True
    assert borg.fields["mcu"] == "STM32G473" and borg.fields["imus"] == ["ICM42688"]
    defender = a.parse_specs(html_capture(IFLIGHT_DEFENDER), fixture_bytes("shop.iflight.com", "product_defender-25-f411-aio_excerpt.html"), "flight_controller", "DEFENDER 25",
                             "Defender 25 F411 AIO")
    assert defender.fields["has_baro"] is True and "Barometer" not in defender.unmapped and defender.fields["mcu"] == "STM32F411"
    assert a.category_of(IFLIGHT_BORG_H7_STACK) == "stack"
    stack = a.parse_specs(html_capture(IFLIGHT_BORG_H7_STACK), fixture_bytes("shop.iflight.com", "product_borg-h7-stack-60_excerpt.html"), "stack", "BORG H7 STACK 60",
                          "Borg H7 Stack (60 4-IN-1 ESC)")
    assert "has_baro" not in stack.fields and stack.unmapped["Barometer"] == "SPA06-003" and "has_baro" not in stack.to_component_dict()["provenance"]
    sb = SPEEDYBEE.parse_specs(html_capture(SPEEDYBEE_F7), fixture_bytes("speedybee.com", "product_f7-v3-flight-controller_excerpt.html"), "flight_controller",
                               "F7-V3-FLIGHT-CONTROLLER", "SpeedyBee F7 V3 Flight Controller")
    assert sb.fields["has_baro"] is True and sb.unmapped["Barometer"] == "BMP280" and sb.fields["mcu"] == "STM32F722" and sb.fields["imus"] == ["BMI270"]
    px4 = PX4.parse_specs(html_capture(PX4_PIXHAWK_6C), fixture_bytes("docs.px4.io", "pixhawk6c_excerpt.html"), "flight_controller", "PIXHAWK6C", "Holybro Pixhawk 6C (FMUv6C)")
    assert "has_baro" not in px4.fields and px4.fields["mcu"] == "STM32H743"  # board_page_facts' processor; the generic parser's readings are left out
    assert px4.unmapped["FMU Processor"].startswith("STM32H743") and px4.unmapped["Accel/Gyro"] == "ICM-42688-P" and px4.unmapped["Barometer"] == "MS5611"
    assert px4.unmapped["IO Processor"].startswith("STM32F103") and px4.unmapped["Max input voltage"] == "6V"
    assert "Voltage Ratings" not in px4.unmapped  # it heads a nested list, read item by item (CAT-028), never one run-on value
    assert any(n.startswith("key/value parser also read") and "has_baro" in n and n.endswith("the statements stay in unmapped") for n in px4.notes)
