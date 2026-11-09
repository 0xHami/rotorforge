"""Package pub-hdzero: HDZero (www.hd-zero.com, run by Divimath, Inc.) is a placeholder adapter. Its Terms & Conditions
(/terms-conditions, read 2026-11-07) say under Copyright 'The use of data mining, robots, or similar data gathering and extraction
tools on hd-zero.com ... is strictly prohibited', license the site only for shopping for personal items and forbid any commercial use
of the site's information unless HDZero permits it in advance. So the register row says `prohibits_automation`, the adapter has no
seeds and no product URL rule and names no part, discovery never fetches, and the register refuses the host before any request,
until HDZero permits in writing or the owner records an override (docs/TODO.md GAT-014).

Saved inputs: robots.txt whole and the terms page as a verbatim excerpt, both read on 2026-11-07 (tests_scrape/fixtures/hd-zero.com/).
No other page of HDZero is kept or copied here, not even as typed text: the home page read for the terms link stays in the raw store
(tests_scrape/fixtures/README.md). The sitemap and the pages behind the open-gate test are synthetic and name no HDZero product. The
two tests marked `on_the_captures` check, on the machine that holds the three captures (catalog_data/raw/www.hd-zero.com,
git-ignored; RAW_DIR names that folder's parent from a worktree), that both fixtures are verbatim excerpts of them, that the register
note's account of the reads holds, and that no text of the home page is in this package's files; elsewhere they are skipped, and no
other test depends on them. No test opens the network."""
from __future__ import annotations

import hashlib
import html as htmllib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from rotorforge_engine.catalog.access import load_register
from rotorforge_engine.schema.components import Category
from rotorforge_scrape import jobs
from rotorforge_scrape.access import AccessDenied, Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.base import SourceAdapter
from rotorforge_scrape.adapters.manufacturers import hdzero as hdzero_module
from rotorforge_scrape.adapters.manufacturers.hdzero import HDZERO
from rotorforge_scrape.browser import SHORT_PAGE_WORDS, detect_block, visible_words
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.jobs import HUMAN_NAMES_IT
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FIXTURES, FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
SITE = "https://www.hd-zero.com"
SITEMAP = SITE + "/sitemap.xml"
TERMS_URL = SITE + "/terms-conditions"
CONTACT_URL = SITE + "/contact"
REGISTER = REPO_ROOT / "catalog_data" / "access_register.json"
TERMS_EXCERPT = ("hd-zero.com", "terms-conditions_excerpt.html")
ROBOTS = ("hd-zero.com", "robots.txt")
OMITTED = "\n<!-- [passage omitted] -->\n"
# the clauses the row quotes, verbatim from the Terms & Conditions (the saved excerpt carries them)
ROBOTS_CLAUSE = ("The use of data mining, robots, or similar data gathering and extraction tools on hd-zero.com as well as the use of "
                 "hd-zero.com trademarks or service marks in meta-tags is strictly prohibited.")
LICENCE_CLAUSE = ("to access and use the Site by displaying it on your Internet browser only for the purpose of shopping for personal items sold "
                  "on the Site, and not for any commercial use or use on behalf of any third party, except as explicitly permitted by hd-zero.com in advance")
COMMERCIAL_CLAUSE = ("You may not make any commercial use of any of the information provided on the Site or make any use of the Site for the "
                     "benefit of another business unless explicitly permitted by hd-zero.com in advance.")
COPYRIGHT_LINE = "© 2013 ~ 2023 All rights reserved by Divimath,Inc."
# what the foxeer.com row quotes from Foxeer's terms: the same three clauses
FOXEER_QUOTES = ("The use of data mining, robots, or similar data gathering and extraction tools on Foxeer.com",
                 "only for the purpose of shopping for personal items sold on the Site",
                 "You may not make any commercial use of any of the information provided on the Site")
# the eleven passages of the terms excerpt: what each is, the start and the end of its text (the whole text when they are equal), its <p> elements
PASSAGES = (
    ("the head up to the generator meta", "", "", 0),
    ("the title", "Terms & Conditions | HDZERO", "Terms & Conditions | HDZERO", 0),
    ("the page heading", "Terms & Conditions", "Terms & Conditions", 1),
    ("the licence paragraph", "You acknowledge and warrant that you are at least 18 years old", "without notice to you.", 1),
    ("the 'Except as permitted' paragraph", "Except as permitted in the paragraph above,", "harmful to hd-zero.com's interests.", 1),
    ("the Copyright heading and paragraph", "Copyright All text, graphics, photographs or other images", "prosecuted to the full extent of the law.", 2),
    ("the footer's heading", "Conditions & Policy", "Conditions & Policy", 1),
    ("the footer's terms link", "Terms and Conditions", "Terms and Conditions", 1),
    ("the footer's contact link", "Contact", "Contact", 1),
    ("the footer's copyright line", COPYRIGHT_LINE, COPYRIGHT_LINE, 1),
    ("the closing tags", "", "", 0),
)
HELD_PAGE = f"category and MPN unknown to the frontier entry and to the page; {HUMAN_NAMES_IT}"  # jobs.py names a page from the page first (SCR-040)
HELD_FILE = f"category and MPN unknown; {HUMAN_NAMES_IT}"
# a synthetic product page: its own JSON-LD gives a category word, a part number and the brand; it names no HDZero product
SYNTHETIC_PAGE = ('<!doctype html><html><head><title>VTX</title><script type="application/ld+json">{"@context": "https://schema.org", "@type": "Product", '
                  '"name": "VTX", "sku": "A-1", "mpn": "A-1", "category": "VTX", "brand": {"@type": "Brand", "name": "HDZero"}}</script></head>'
                  "<body><h1>VTX</h1><p>A synthetic page for this test only: it shows a category word and a part number and names no product of any maker.</p>"
                  "</body></html>")

# The three captures of 2026-11-07, named by their sha256 as CaptureStore filed them
ROBOTS_SHA = "657a1a508624f7c3e39eb1230d2fe56f928e3ff4b148877f289d51807edd5945"
HOME_SHA = "29a4e52e389c7bc4c5aecb4bf5f5567120b4d0dfa710a0a43ddb9afd2b93f87b"
TERMS_SHA = "e3b9b7de0a788f3e65cda3c6d873c8b66f073b690345e565362d9e1dcc18863b"
CAPTURE_NAMES = (f"{ROBOTS_SHA}.txt", f"{HOME_SHA}.html", f"{TERMS_SHA}.html")


def captures_dir() -> Path | None:
    """The folder that holds the three captures and their index on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        folder = raw / "www.hd-zero.com"
        if all((folder / n).is_file() for n in (*CAPTURE_NAMES, "index.jsonl")):
            return folder
    return None


CAPTURES = captures_dir()
on_the_captures = pytest.mark.skipif(CAPTURES is None, reason="the captures of 2026-11-07 live under catalog_data/raw/www.hd-zero.com (git-ignored) on the machine that read them")


def page_text(markup: str) -> str:
    """The text a reader sees: scripts and styles dropped, every tag read as a space, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<(script|style)\b.*?</\1\s*>", " ", markup, flags=re.S | re.I)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def page_texts(markup: str) -> list[str]:
    """Every text a page shows or describes itself with: each text node and each meta or image `content`, `alt` or `title` text;
    scripts, styles and noscript blocks dropped, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<(script|style|noscript)\b.*?</\1\s*>", " ", markup, flags=re.S | re.I)
    nodes = re.split(r"<[^>]+>", markup)
    attrs = [v for tag in re.findall(r"<(?:meta|img)\b[^>]*>", markup, flags=re.I) for v in re.findall(r'\b(?:content|alt|title)\s*=\s*"([^"]*)"', tag, flags=re.I)]
    return [t for t in (re.sub(r"\s+", " ", htmllib.unescape(x)).strip() for x in nodes + attrs) if t]


def package_texts() -> dict[str, str]:
    """What this package keeps in the repository about HDZero, each raw and again with entities decoded and whitespace collapsed:
    the fixtures, this module, the adapter module, the register row and the README rows."""
    readme = (FIXTURES / "README.md").read_text()
    row = next(r for r in json.loads(REGISTER.read_text())["hosts"] if r["host"] == "hd-zero.com")
    files = {f"fixture {p.name}": p.read_text() for p in sorted((FIXTURES / "hd-zero.com").iterdir())}
    files |= {"this module": Path(__file__).read_text(), "the adapter": Path(hdzero_module.__file__).read_text(),
              "the register row": json.dumps(row, ensure_ascii=False), "the README rows": "\n".join(line for line in readme.splitlines() if "hd-zero.com" in line)}
    out: dict[str, str] = {}
    for name, text in files.items():
        out[name] = text + "\n" + re.sub(r"\s+", " ", htmllib.unescape(text))
    return out


def capture_index() -> dict[str, dict]:
    assert CAPTURES is not None
    return {r["sha256"]: r for r in reversed(list(map(json.loads, (CAPTURES / "index.jsonl").read_text().splitlines())))}  # the first read of each body: an unchanged re-read adds a later row


def note_of_the_row() -> str:
    row = Register().rule_for_host("hd-zero.com")
    assert row is not None and row.note is not None
    return row.note


def in_site_features(page: str, at: int) -> bool:
    """The text at `at` is a name in a "siteFeatures" list inside an inline script."""
    start = page.rfind('"siteFeatures":[', 0, at)
    return start != -1 and "]" not in page[start:at] and page.rfind("<script", 0, at) > page.rfind("</script", 0, at)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def override_register(tmp_path: Path) -> Path:
    """A temporary copy of the register whose hd-zero.com row carries a synthetic owner override: the gate open for one test."""
    data = json.loads(REGISTER.read_text())
    for r in data["hosts"]:
        if r["host"] == "hd-zero.com":
            r["override"] = {"by": "test", "date": "2026-11-07", "reason": "synthetic: the gate opened for this test only"}
    path = tmp_path / "access_register.json"
    path.write_text(json.dumps(data))
    return path


def sitemap_xml(urls: tuple[str, ...]) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>")


def discover_with_the_gate_open(rt) -> dict:
    saved = HDZERO.status, HDZERO.seeds
    try:
        HDZERO.status, HDZERO.seeds = "built", (HDZERO.extra["seed_when_permitted"],)
        return jobs.discover("hdzero", rt=rt)
    finally:
        HDZERO.status, HDZERO.seeds = saved


def test_hdzero_is_a_registered_placeholder_without_seeds():
    a = HDZERO
    assert REGISTRY["hdzero"] is a and a in adapters(kind="manufacturer", status="placeholder") and a not in adapters(status="built")
    assert a.status == "placeholder" and a.seeds == () and a.hosts == ("hd-zero.com",) and a.file_hosts == () and a.product_url_patterns == ()
    assert (a.publisher, a.brand, a.kind, a.platform, a.route.value, a.licence.value, a.publisher_class.value) == (
        "HDZero", "HDZero", "manufacturer", "custom", "http", "unknown", "manufacturer")
    assert "The use of data mining, robots, or similar data gathering and extraction tools on hd-zero.com" in a.note
    assert "only for the purpose of shopping for personal items" in a.note and "GAT-014" in a.note and "no part is named" in a.note
    assert a.describe()["status"] == "placeholder" and a.extra == {"seed_when_permitted": SITEMAP, "terms_url": TERMS_URL, "contact_url": CONTACT_URL}
    assert adapter_for_url(TERMS_URL) is a and adapter_for_url("https://hd-zero.com/") is a and {x.name for x in adapters_for_host("www.hd-zero.com")} == {"hdzero"}


def test_the_register_row_records_the_terms_and_refuses_the_host_before_any_fetch():
    data = json.loads(REGISTER.read_text())
    assert [r["host"] for r in data["hosts"]].count("hd-zero.com") == 1
    reg = Register()
    row = reg.rule_for_host("www.hd-zero.com")
    assert row is not None and row is reg.rule_for_host("hd-zero.com") and row.host == "hd-zero.com"
    assert (row.publisher, row.publisher_class) == ("HDZero (Divimath, Inc.)", "manufacturer")
    assert (row.terms.value, row.cost.value, row.robots.value, row.access.value, row.licence.value, row.read_on) == (
        "prohibits_automation", "free", "allowed", "http", "unknown", "2026-11-07")
    assert "/terms-conditions" in row.note and "GAT-014" in row.note and row.override is None
    for url in (SITEMAP, SITE + "/", "https://hd-zero.com/", SITE + "/a-page", SITE + "/a-manual.pdf"):
        with pytest.raises(AccessDenied, match="terms prohibit automated access"):
            reg.check(url)
    assert load_register(REGISTER)["hd-zero.com"].terms.value == "prohibits_automation"  # the engine reads the same row
    assert all(reg.rule_for_host(h) is not None for h in HDZERO.hosts + HDZERO.file_hosts)  # the registry rule: every host of an adapter has its row


def test_the_register_note_and_the_adapter_quote_the_saved_terms_page():
    """The verdict rests on the saved page, not on the note: every clause, name and link the note quotes is in the excerpt, each clause
    in its own paragraph and the robots clause in the Copyright section; the builder the note names is the page's generator; the
    foxeer.com row quotes the same three clauses with Foxeer.com in place of hd-zero.com."""
    markup = fixture_text(*TERMS_EXCERPT)
    text = page_text(markup)
    note = note_of_the_row()
    assert text.startswith("Terms & Conditions | HDZERO Terms & Conditions You acknowledge and warrant")
    for quote in (ROBOTS_CLAUSE, LICENCE_CLAUSE, COMMERCIAL_CLAUSE, COPYRIGHT_LINE, "'Terms and Conditions' under 'Conditions & Policy'"):
        assert quote in note, quote
    for quote in (ROBOTS_CLAUSE, LICENCE_CLAUSE, COMMERCIAL_CLAUSE, COPYRIGHT_LINE, "Conditions & Policy Terms and Conditions"):
        assert quote in text, quote
    licence = text[text.index("You acknowledge and warrant"):text.index("Except as permitted in the paragraph above")]
    except_as = text[text.index("Except as permitted in the paragraph above"):text.index("Copyright All text")]
    copyright_section = text[text.index("Copyright All text"):text.index("Conditions & Policy")]
    assert LICENCE_CLAUSE in licence and COMMERCIAL_CLAUSE in except_as and ROBOTS_CLAUSE in copyright_section
    assert "'Wix.com Website Builder'" in note and '<meta name="generator" content="Wix.com Website Builder"/>' in markup
    assert f'<a href="{TERMS_URL}" target="_self"' in markup and HDZERO.extra["terms_url"] == TERMS_URL and "(/terms-conditions" in note
    assert f'<a href="{CONTACT_URL}" target="_self"' in markup and HDZERO.extra["contact_url"] == CONTACT_URL and "the Contact page, /contact" in note
    foxeer = Register().rule_for_host("foxeer.com").note
    assert "row foxeer.com" in note
    for quote in FOXEER_QUOTES:
        assert quote in foxeer and quote.replace("Foxeer.com", "hd-zero.com") in text and quote.replace("Foxeer.com", "hd-zero.com") in note, quote
    for quote in ("The use of data mining, robots, or similar data gathering and extraction tools on hd-zero.com", "is strictly prohibited",
                  "only for the purpose of shopping for personal items"):
        assert quote in HDZERO.note and quote in text, quote


def test_robots_fixture_matches_the_register_claim():
    """The row says robots 'allowed': the saved file, whole (489 bytes, generated by the site builder), gives our token the '*' group,
    which allows / (so the three reads of 2026-11-07, the sitemap and any page) with only the lightbox query barred and no crawl
    delay; it bars PetalBot, gives dotbot and AhrefsBot, and no one else, a 10 s delay, and names the sitemap, the seed waiting in the
    placeholder's extra."""
    raw = fixture_bytes(*ROBOTS)
    text = raw.decode()
    row = Register().rule_for_host("hd-zero.com")
    assert len(raw) == 489 and "robots.txt (489 bytes" in row.note
    generated = "# Auto generated, go to SEO Tools > Robots.txt Editor to change this"
    assert text.splitlines()[-1] == generated and f"'{generated}'" in row.note
    lines = text.splitlines()
    for line in ("User-agent: *", "Allow: /", "Disallow: *?lightbox=", "Crawl-delay: 10", "Sitemap: https://www.hd-zero.com/sitemap.xml"):
        assert line in lines and f"'{line}'" in row.note, line
    robots = Robots.parse(text)
    assert robots.group_for("Rotorforge").agents == ["*"]
    rc = RobotsCache(None)
    rc.load_text("www.hd-zero.com", text)
    for u in (SITE + "/", TERMS_URL, SITE + "/robots.txt", SITEMAP, SITE + "/a-page", SITE + "/a-manual.pdf"):
        assert rc.allowed(u), u
    assert not rc.allowed(SITE + "/a-page?lightbox=dataItem-1")
    assert rc.crawl_delay("www.hd-zero.com") is None and rc.sitemaps("www.hd-zero.com") == [SITEMAP] == [HDZERO.extra["seed_when_permitted"]]
    assert not robots.allowed(SITE + "/", "PetalBot") and "PetalBot barred" in row.note
    assert robots.crawl_delay("dotbot") == 10 and robots.crawl_delay("AhrefsBot") == 10 and lines.count("Crawl-delay: 10") == 2
    assert sum(line.startswith("Crawl-delay") for line in lines) == 2 and "for dotbot and AhrefsBot only" in row.note
    assert rc.verdict(SITE + "/").value == "allowed" == row.robots.value


def test_discovery_skips_the_placeholder_and_a_filed_record_is_refused_without_a_request(tmp_path):
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"www.hd-zero.com": fixture_text(*ROBOTS)})
    rep = jobs.discover("hdzero", rt=rt)
    assert rep["added"] == 0 and rep["errors"] == [] and "placeholder" in rep["skipped"] and HDZERO.note in rep["skipped"]
    # a record that reached the frontier some other way, named by hand, is still refused by the register (no override on the row) before any request
    fr = Frontier(rt.settings.frontier_dir, "hdzero")
    fr.add(SITE + "/a-product", "product", meta={"category": "vtx", "mpn": "A-PRODUCT"})
    fr.save()
    out = jobs.refresh_specs("hdzero", rt=rt)
    assert (out["due"], out["fetched"], out["failed"], out["candidates"]) == (1, 0, 1, 0) and "terms prohibit automated access" in out["errors"][0]
    with pytest.raises(AccessDenied, match="terms prohibit automated access"):
        rt.fetcher.fetch(HDZERO.extra["seed_when_permitted"])  # the seed handed over by hand is refused too
    assert sess.calls == []


def test_the_placeholder_names_no_part():
    """No HDZero text may be gathered by a robot, so no rule names a part: any text, URL, SKU or handle gives no category and no MPN,
    and no URL is a product URL. The texts are the schema's own category names, alone and in pairs, and the shapes a first-keyword
    rule files wrongly: an antenna that names its receiver or VTX, an all-in-one board that names its VTX, a propeller or ESC that
    names the motor, a GPS receiver. The shared defaults the placeholder overrides name such texts and take a /products/ path."""
    names = [c.value.replace("_", " ") for c in Category]
    texts = [*names, *(f"{a} {b}" for a in names for b in names if a != b),
             "Receiver Antenna", "Antenna for Receiver", "VTX Antenna (2PCS)", "AIO Camera", "AIO Flight Controller with VTX", "5in1 Brushless Flight Controller",
             "Flight Controller", "Propellers", "Propellers for Motors", "ESC", "4in1 ESC for Motors", "GPS Module", "GPS Receiver", "Motor and Propeller Combo"]
    for t in texts:
        page = SITE + "/" + slug(t)
        for args in ((None, t), (None, None, t), (page,), (page, t, t, (t,))):
            assert HDZERO.category_of(*args) is None, args
        assert HDZERO.mpn_of(t) is None and HDZERO.mpn_of(t, t, slug(t)) is None and HDZERO.mpn_of(None, None, page) is None, t
    urls = (SITE + "/", SITE + "/a-product", SITE + "/a-product/", SITE + "/a-product?variant=1", SITE + "/a-product#reviews", "https://hd-zero.com/a-product",
            SITE + "/products/a-product", SITE + "/shop/a-product", SITEMAP, TERMS_URL, CONTACT_URL, SITE + "/a-manual.pdf", "https://other.example/products/a-product")
    assert not any(HDZERO.is_product_url(u) for u in urls)
    for u in urls:
        assert HDZERO.category_of(u) is None and HDZERO.mpn_of(None, None, u) is None, u
    for segment in ("a-product", "a-product?variant=1", "a-product#reviews", "a-manual.pdf"):  # what sitemap and link discovery hand over: the URL's last path segment
        assert HDZERO.mpn_of(None, None, segment) is None
    # what the overrides replace: the shared keyword guess files an antenna under the part it names, the shared MPN rule takes any SKU,
    # and the shared URL rule takes any /products/ path on the host
    assert SourceAdapter.category_of(HDZERO, None, None, "VTX Antenna (2PCS)") == "vtx" and SourceAdapter.category_of(HDZERO, None, None, "Receiver Antenna") == "receiver"
    assert SourceAdapter.mpn_of(HDZERO, "A Product", "SKU-1", "a-product") == "SKU-1"
    assert SourceAdapter(name="shared", hosts=("hd-zero.com",), publisher="HDZero", kind="manufacturer").is_product_url(SITE + "/products/a-product")


def test_with_the_gate_open_discovery_and_refresh_file_nothing(tmp_path):
    """Were the gate opened (a synthetic owner override in a temporary copy of the register) and the sitemap seed set, discovery would
    read the sitemap and file no page as a product, for the placeholder has no product URL rule; the one file the sitemap lists and a
    page filed by hand would be fetched and held for a human, the page although its own JSON-LD gives a category word, a part number
    and the brand, which the shared rules would file: no candidate. The sitemap and the pages are synthetic and name no HDZero product."""
    page, other, manual = SITE + "/a-product", SITE + "/a-page", SITE + "/a-manual.pdf"
    shared = SourceAdapter(name="shared", hosts=("hd-zero.com",), publisher="HDZero", kind="manufacturer", brand="HDZero")
    assert (shared.name_from_page(SYNTHETIC_PAGE, page)["category"], shared.name_from_page(SYNTHETIC_PAGE, page)["mpn"]) == ("vtx", "A-1")
    assert (HDZERO.name_from_page(SYNTHETIC_PAGE, page)["category"], HDZERO.name_from_page(SYNTHETIC_PAGE, page)["mpn"]) == (None, None)
    sess = FakeSession()
    sess.add(SITEMAP, 200, sitemap_xml((page, other, manual)), "application/xml")
    sess.add(page, 200, SYNTHETIC_PAGE)
    sess.add(manual, 200, b"%PDF-1.4\n% synthetic\n", "application/pdf")
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"www.hd-zero.com": fixture_text(*ROBOTS)}, register_path=override_register(tmp_path))
    rep = discover_with_the_gate_open(rt)
    assert rep["errors"] == [] and rep["added"] == 1 and sess.urls() == [SITEMAP]
    fr = Frontier(rt.settings.frontier_dir, "hdzero")
    assert {u: (r.kind, r.meta.get("category"), r.meta.get("mpn")) for u, r in fr.records.items()} == {manual: ("pdf", None, None)}
    fr.add(page, "product")  # a page that reached the frontier by hand, unnamed
    fr.save()
    out = jobs.refresh_specs("hdzero", rt=rt)
    assert (out["due"], out["fetched"], out["candidates"], out["errors"]) == (2, 2, 0, [])
    assert sorted((h["url"], h["why"]) for h in out["held"]) == sorted([(manual, HELD_FILE), (page, HELD_PAGE)])
    assert sorted(sess.urls()[1:]) == sorted([manual, page]) and HDZERO.status == "placeholder" and HDZERO.seeds == ()


def test_only_robots_txt_and_the_terms_passages_are_kept():
    """HDZero's terms forbid robots and any commercial use of the site's information, so the repository keeps of hd-zero.com only what
    the register verdict needs: robots.txt whole and eleven passages of the terms page, each the page's title, its heading, a terms
    paragraph the note quotes or a footer line the note names, and nothing else (no image, no script, no link but the footer's two).
    The README names exactly these two files, each with the sha256 of the capture it comes from (robots.txt is its capture whole, so
    its sha256 is its own) and the sizes; the home page stays in the raw store."""
    assert sorted(p.name for p in (FIXTURES / "hd-zero.com").iterdir()) == ["robots.txt", "terms-conditions_excerpt.html"]
    markup = fixture_text(*TERMS_EXCERPT)
    pieces = markup.split(OMITTED)
    assert len(pieces) == len(PASSAGES) == 11
    for piece, (what, start, end, paragraphs) in zip(pieces, PASSAGES, strict=True):
        text = page_text(piece)
        assert (text == start if start == end else text.startswith(start) and text.endswith(end)), what
        assert piece.count("<p ") == paragraphs, what
    assert pieces[0].startswith("<!DOCTYPE html>") and pieces[0].endswith('<meta name="generator" content="Wix.com Website Builder"/>') and pieces[-1] == "</body>\n</html>\n"
    assert re.findall(r'href="([^"]+)"', markup) == [TERMS_URL, CONTACT_URL] and "<img" not in markup and "<script" not in markup
    rows = [line for line in (FIXTURES / "README.md").read_text().splitlines() if line.startswith("| `hd-zero.com/")]
    assert [r.split("`")[1] for r in rows] == ["hd-zero.com/robots.txt", "hd-zero.com/terms-conditions_excerpt.html"]
    robots_row, terms_row = rows
    assert f"`catalog_data/raw/www.hd-zero.com/{hashlib.sha256(fixture_bytes(*ROBOTS)).hexdigest()}.txt`" in robots_row and "(489 B)" in robots_row
    assert f"`catalog_data/raw/www.hd-zero.com/{TERMS_SHA}.html`" in terms_row and f"({len(fixture_bytes(*TERMS_EXCERPT)):,} B)" in terms_row
    assert "846,359 B" in terms_row and "eleven verbatim passages" in terms_row and "stays in the raw store only" in robots_row


@on_the_captures
def test_the_fixtures_are_verbatim_excerpts_of_their_captures():
    """Provenance on the machine that read the pages: each capture is the file CaptureStore filed (its sha256 is its name; its row in
    index.jsonl gives the URL, the time, the status, the type, the size and the server the README and the note state), the index holds
    the three reads and no other (no product page), at least 5 s apart; robots.txt is its capture byte for byte and the terms excerpt is
    eleven passages of its capture in page order."""
    assert CAPTURES is not None
    for name in CAPTURE_NAMES:
        assert hashlib.sha256((CAPTURES / name).read_bytes()).hexdigest() == name.split(".")[0]
    index = capture_index()
    expected = {ROBOTS_SHA: (SITE + "/robots.txt", 200, "2026-11-07T18:37:56+00:00", "text/plain; charset=utf-8", 489),
                HOME_SHA: (SITE + "/", 200, "2026-11-07T18:38:05+00:00", "text/html; charset=UTF-8", 889435),
                TERMS_SHA: (TERMS_URL, 200, "2026-11-07T18:39:45+00:00", "text/html; charset=UTF-8", 846359)}
    assert set(index) == set(expected)
    for sha, (url, status, at, content_type, size) in expected.items():
        r = index[sha]
        assert (r["url"], r["status"], r["fetched_at"], r["content_type"], r["size"], r["headers"]["server"]) == (url, status, at, content_type, size, "cloudflare")
        assert (CAPTURES / Path(r["path"]).name).stat().st_size == size
    times = sorted(datetime.fromisoformat(r["fetched_at"]) for r in index.values())
    assert [(b - a).total_seconds() for a, b in zip(times, times[1:])] == [9.0, 100.0]
    note = note_of_the_row()
    assert "robots.txt at 18:37:56 UTC, the home page for the terms link at 18:38:05, the terms at 18:39:45" in note and "'server: cloudflare'" in note
    robots_row, terms_row = (line for line in (FIXTURES / "README.md").read_text().splitlines() if line.startswith("| `hd-zero.com/"))
    assert "| 2026-11-07 18:37:56 UTC |" in robots_row and "`text/plain; charset=utf-8`, `server: cloudflare`" in robots_row
    assert "| 2026-11-07 18:39:45 UTC |" in terms_row and "`text/html; charset=UTF-8`, `server: cloudflare`, 846,359 B" in terms_row
    assert fixture_bytes(*ROBOTS) == (CAPTURES / f"{ROBOTS_SHA}.txt").read_bytes()
    terms = (CAPTURES / f"{TERMS_SHA}.html").read_bytes()
    pieces = fixture_bytes(*TERMS_EXCERPT).split(OMITTED.encode())
    assert len(pieces) == 11 and all(terms.count(p) == 1 for p in pieces)
    assert [terms.index(p) for p in pieces] == sorted(terms.index(p) for p in pieces)  # in page order


@on_the_captures
def test_the_home_page_was_content_and_none_of_its_text_is_kept():
    """The register note's account of the home page, read on its capture: the block detector marked it 'CAPTCHA' on its index row,
    because the page has 179 visible words, under the 200-word short-page threshold, and 'captcha' twice, both times as a feature name
    in a siteFeatures list inside an inline script; with those two names left out the detector reads it as content. The terms page
    carries the same two names in 3,190 visible words and was not marked. Neither page prints a contact address. And no text of the
    home page that the terms page lacks, of two words or more, is in this package's files: the page stays in the raw store."""
    assert CAPTURES is not None
    index = capture_index()
    assert index[HOME_SHA]["headers"].get("x-rotorforge-blocked") == "CAPTCHA" and "x-rotorforge-blocked on its index row" in note_of_the_row()
    assert all("x-rotorforge-blocked" not in index[sha]["headers"] for sha in (ROBOTS_SHA, TERMS_SHA))
    home = (CAPTURES / f"{HOME_SHA}.html").read_text(encoding="utf-8")
    terms = (CAPTURES / f"{TERMS_SHA}.html").read_text(encoding="utf-8")
    note = note_of_the_row()
    assert SHORT_PAGE_WORDS == 200 and "the detector's 200-word short-page threshold" in note
    for page, words in ((home, 179), (terms, 3190)):
        assert visible_words(page) == words and f"{words:,} visible words" in note
        at = [m.start() for m in re.finditer("captcha", page, flags=re.I)]
        assert len(at) == 2 and all(page[i - 1:i + 8] == '"captcha"' and in_site_features(page, i) for i in at)
        assert "@" not in page_text(page) and "mailto:" not in page.lower()  # no contact address printed
    assert visible_words(home) < SHORT_PAGE_WORDS <= visible_words(terms)
    assert detect_block(200, None, home.replace('"captcha",', '"",')) is None and detect_block(200, None, terms) is None
    assert "with those two names left out the detector reads the page as content" in note and "The pages read print no contact address" in note
    terms_texts = set(page_texts(terms))
    home_only = {t for t in page_texts(home) if len(t.split()) >= 2 and t not in terms_texts}
    title = re.search(r"<title[^>]*>(.*?)</title>", home, flags=re.S)
    assert title is not None and re.sub(r"\s+", " ", htmllib.unescape(title.group(1))).strip() in home_only  # the page's own title, for one
    for name, kept in package_texts().items():
        assert sum(t in kept for t in home_only) == 0, f"text of HDZero's home page in {name}"
