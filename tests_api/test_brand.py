"""WEB-032: the logo over HTTP. The still mark is the tab icon of every page, of the guide and of the API's documentation; the
animated mark is a file; the pages carry the mark inline, in the theme's colours."""
from __future__ import annotations

import xml.etree.ElementTree as ET

from rotorforge_engine.outputs import brand

from .conftest import build_request

SVG = "{http://www.w3.org/2000/svg}"


def test_the_favicon_and_the_logo_are_served_as_svg(client):
    icon = client.get("/favicon.svg")
    assert icon.status_code == 200 and icon.headers["content-type"].startswith("image/svg+xml") and "max-age" in icon.headers["cache-control"]
    assert icon.text == brand.logo_svg(animated=False, square=True)
    root = ET.fromstring(icon.text)
    assert root.tag == f"{SVG}svg" and len(list(root.iter(f"{SVG}path"))) == 13 and "animation" not in icon.text
    logo = client.get("/logo.svg")
    assert logo.status_code == 200 and logo.text == brand.logo_svg() and "@keyframes rfl-spin" in logo.text
    assert "/favicon.svg" not in client.get("/openapi.json").json()["paths"]  # the mark is no part of the API's schema


def test_every_page_and_the_api_documentation_carry_the_mark(client):
    for path in ("/", "/build", "/designs", "/workshop", "/catalogue", "/admin/policy"):
        page = client.get(path)
        assert page.status_code == 200, path
        assert "href=\"/favicon.svg\"" in page.text or "href='/favicon.svg'" in page.text, path
        if "front end is not built" not in page.text:  # the templates are there: the header carries the inline mark in the theme's colours
            assert 'data-testid="logo"' in page.text and "fill:var(--rf-logo-body)" in page.text and "fill:var(--rf-logo-ring)" in page.text, path
            assert "M12 2v6" not in page.text, path  # the former mark, a star in a square, is gone
    docs = client.get("/docs")
    assert docs.status_code == 200 and 'href="/favicon.svg"' in docs.text and "Rotorforge API" in docs.text and "swagger-ui" in docs.text
    home = client.get("/").text
    if "front end is not built" not in home:
        assert 'data-testid="logo-hero"' in home  # and the home page's hero carries it large


def test_the_guide_is_headed_by_the_logo_and_still_comes_as_a_pdf(client):
    rid = client.post("/api/build", json=build_request()).json()["run"]["run_id"]
    page = client.get(f"/api/builds/{rid}/guide", params={"format": "html"})
    assert page.status_code == 200 and '<header class="brand"><svg ' in page.text and "<span>Rotorforge</span>" in page.text
    pdf = client.get(f"/api/builds/{rid}/guide", params={"format": "pdf"})
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf" and pdf.content[:5] == b"%PDF-" and len(pdf.content) > 5000


def test_every_page_ends_with_the_footer_and_its_contact(client):
    """WEB-033: the footer names the company with its site and gives the founder's address."""
    for path in ("/", "/build", "/designs", "/workshop", "/catalogue", "/admin/policy"):
        page = client.get(path).text
        if "front end is not built" in page:
            continue
        assert 'data-testid="site-footer"' in page and 'href="https://kohirc.com"' in page and 'href="mailto:hkohi@kohirc.com"' in page, path
        assert "Hamed Kohi, founder of KRC and builder of Rotorforge" in page and "Rotorforge is a product of" in page, path
        assert 'class="flex min-h-screen flex-col' in page and "flex-1" in page and 'class="mt-auto' in page, path  # a column the main area fills: the footer rests at the bottom
