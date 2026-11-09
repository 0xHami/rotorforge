"""Package fade-source (SCR-051): the source of the link fade margin, read through the register. The `link_fade_margin_db`
meaning cites Campbell Scientific application note 3RF-F, The Link Budget and Fade Margin (9/16), section 8. The note's host,
s.campbellsci.com (Campbell Scientific's document server), has no robots.txt: it answers 404. The site's terms are two pages of
its policies menu on www.campbellsci.com: the Copyright Policy (/copyright) and the Terms and Conditions (/terms), the terms of
sale. Neither says anything on robots, crawling, scraping or automated access, so the terms are silent. The copyright policy
permits viewing and printing for one's own use and reserves reproduction, and the one licence the Terms and Conditions grant is a
customer's, to use Products, so no licence is granted for the site's content. The register row therefore says terms `silent`,
robots `none`, licence `unknown`, read 2026-11-09, and the note is kept only as an excerpt: the passages the tests read.

Saved inputs (tests_scrape/fixtures/, README there): the 404 page s.campbellsci.com/robots.txt answered and www.campbellsci.com's
robots.txt, whole and byte for byte; the copyright policy and the Terms and Conditions as five verbatim passages each, each body
whole; the note as four passages of the text pdfplumber extracts from the PDF. All five were read on 2026-11-09 by five GETs at
least 8 s apart, the note's through the register once the row was set. The test marked `on_the_captures` checks the capture
indexes and that every fixture is verbatim from its capture, on the machine that holds them (catalog_data/raw/s.campbellsci.com
and catalog_data/raw/www.campbellsci.com, git-ignored); elsewhere it is skipped, and no other test depends on it. The fetch test
runs on a fake session with a synthetic body. No test opens the network."""
from __future__ import annotations

import hashlib
import html as htmllib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from rotorforge_engine import Policy
from rotorforge_engine.catalog.access import load_register
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Licence, RobotsState, Terms
from rotorforge_scrape.access import AccessDenied, Register
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FIXTURES, FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 9, 23, 0, tzinfo=UTC)
S = "s.campbellsci.com"  # the document server: the register row and its fixture folder
WWW = "www.campbellsci.com"  # the site whose policy governs it: no register row
FX_S, FX_W = S, "campbellsci.com"  # fixture folders (the bare domain for the www host, as the other www hosts here)
NOTE_URL = f"https://{S}/documents/us/technical-papers/link-budget.pdf"
S_ROBOTS_URL = f"https://{S}/robots.txt"
WWW_ROBOTS_URL = f"https://{WWW}/robots.txt"
COPYRIGHT_URL = f"https://{WWW}/copyright"
TERMS_URL = f"https://{WWW}/terms"
SITEMAP = f"https://{WWW}/sitemap.xml"
REGISTER_PATH = REPO_ROOT / "catalog_data" / "access_register.json"
NOTE_EXCERPT = (FX_S, "link-budget_excerpt.txt")
S_ROBOTS = (FX_S, "robots-txt_404.html")
WWW_ROBOTS = (FX_W, "robots.txt")
COPYRIGHT = (FX_W, "copyright_excerpt.html")
TERMS = (FX_W, "terms_excerpt.html")
HTML_OMITTED = "\n<!-- [passage omitted] -->\n"
TEXT_OMITTED = "\n[passage omitted]\n"
UA = "Rotorforge/0.1 (+kohihamed3@gmail.com; catalogue research)"
# Every word a clause on automated access would use, and a licence grant over content (the 'silent' and 'unknown' verdicts)
AUTOMATION = re.compile(r"\b(robots?|bots?|crawl\w*|scrap\w*|spider\w*|automat\w*|data mining|harvest\w*|extract\w*)\b", re.I)
CONTENT_LICENCE = re.compile(r"licen[cs]\w*|creative commons|you may (copy|reproduce|reuse)|permission is granted", re.I)

# The five captures of 2026-11-09, named by their sha256 as CaptureStore filed them
S_ROBOTS_SHA = "b7a51c447a1c23822a96499409606d1b793c97b04eed5f64d5799ac86e20cb36"
WWW_ROBOTS_SHA = "5a9dd300b6d7cedc91c0e1586c9a5020b3fa3c5c75dfa8c53c4825ab2336a798"
COPYRIGHT_SHA = "59a49aa1e45c83b7be9d508d0c8eba2da5dfd4986eb556fea1ea5d0c3bc2e973"
NOTE_SHA = "5605641c138040661cca125d7f253d437ee096cfba597a94584ac1a7e43e8eaf"
TERMS_SHA = "10677ac2022d09d57181a47211f022ab2c17084260b31c8ee30ee76dc2f5fc40"
S_CAPTURES = (f"{S_ROBOTS_SHA}.html", f"{NOTE_SHA}.pdf")
W_CAPTURES = (f"{WWW_ROBOTS_SHA}.txt", f"{COPYRIGHT_SHA}.html", f"{TERMS_SHA}.html")

# The policy's clauses the register note quotes, word for word
OWNERSHIP = "We own the copyright to all text, images, and videos on this site unless otherwise noted."
MAY_VIEW = "View product specifications, blog articles, case studies, support documentation, and videos."
MAY_PRINT = "Print materials (e.g., manuals, specification sheets) for your own use."
NO_COPYING = "Reproduce, modify, distribute, publicly display, or create derivative works from our content without written permission."
NO_ALTERING = "Alter our documents (e.g., change instructions or data in a PDF) and republish them as your own."

# The Terms and Conditions' clauses the register note quotes, word for word: who they bind, every sentence that names the website,
# and the one licence they grant
T_SUBTITLE = "These terms and conditions apply to Campbell Scientific, Inc., Logan, UT, USA"
T_UPDATED = "Last updated on November 2, 2026"
T_SCOPE = "They apply to all products, supplies, or services (collectively, “Products”) furnished by Campbell Scientific, Inc., (“Company” or “Seller”) to any Campbell Scientific, Inc. customer"
T_AGREE = "In ordering, receiving, or accepting Products, Customer agrees to these General Terms and Conditions."
T_RETURNS = "Products not available for purchase from Company price lists or on Company's website"
T_INFO = "all information contained on Company's website, are issued, displayed, made available, or published for general information only"
T_LINKS = "Through Company's website, Customer may be able to link to other websites that are not under Company's control."
T_UPTIME = ("Every effort is made to keep Company's website up and running smoothly. However, Company takes no responsibility for, and will not be liable for, "
            "the website being temporarily unavailable due to technical issues.")
T_LICENCE = "Company hereby grants to Customer, and Customer hereby accepts, a non-exclusive, transferable, royalty‑free license for use of Products."
# The page's sections in order, as its own 'On this page' list links them (h2, with four h3 under Product Use and Discounts)
T_SECTIONS = ("application", "prices-quotations", "payment-terms", "taxes", "minimum-orders-and-custom-invoicing-fees", "order-acceptance",
              "change-order-and-cancellation-policy", "blanket-purchase-orders", "cancellation-of-special-orders", "shipping-policy", "storage-fee",
              "risk-and-title", "services", "accredited-calibration", "limited-warranty", "factory-repair", "restocks-returns", "product-use",
              "network-security-and-connectivity", "field-services-liability-waiver", "field-services-limited-warranty",
              "field-services-disclaimer-of-warranty", "end-user-and-end-use-information", "security-interest", "resale", "serial-number",
              "limitation-of-liability", "indemnification", "license-of-intellectual-property-rights", "confidentiality", "time-limitation", "disclaimer",
              "default", "assignment", "termination", "survival", "choice-of-law-venue", "attorneys-fees", "no-waiver", "discounts", "quantity",
              "educational-institutions", "select-software-products-only", "priority-of-terms")


def captures_dirs() -> tuple[Path, Path] | None:
    """The folders holding both hosts' captures and indexes on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        s_dir, w_dir = raw / S, raw / WWW
        if all((s_dir / n).is_file() for n in (*S_CAPTURES, "index.jsonl")) and all((w_dir / n).is_file() for n in (*W_CAPTURES, "index.jsonl")):
            return s_dir, w_dir
    return None


CAPTURES = captures_dirs()
on_the_captures = pytest.mark.skipif(CAPTURES is None, reason="the captures of 2026-11-09 live under catalog_data/raw/s.campbellsci.com and catalog_data/raw/www.campbellsci.com (git-ignored) on the machine that read them")


def page_text(markup: str) -> str:
    """The text a reader sees: scripts dropped, every tag and comment read as a space, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<script\b.*?</script>", " ", markup, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def collapse(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def row():
    r = Register().rule_for_host(S)
    assert r is not None
    return r


def meaning() -> str:
    return Policy.model_fields["link_fade_margin_db"].description or ""


# ---------------------------------------------------------------- the register row

def test_the_register_row_records_the_reads_and_allows_the_host():
    data = json.loads(REGISTER_PATH.read_text())
    hosts = [r["host"] for r in data["hosts"]]
    assert hosts.count(S) == 1 and FX_W not in hosts and WWW not in hosts  # the www host has no row of its own
    reg = Register()
    r = reg.rule_for_host(S)
    assert r is not None and r.host == S and r.publisher == "Campbell Scientific" and r.publisher_class == "manufacturer"
    assert (r.terms, r.cost, r.robots, r.access, r.licence, r.read_on, r.override) == (
        Terms.SILENT, CostClass.FREE, RobotsState.NONE, AccessRoute.HTTP, Licence.UNKNOWN, "2026-11-09", None)
    assert reg.robots_override(S) is None and reg.cost_flag(NOTE_URL) is None
    for words in ("/documents/us/technical-papers/link-budget.pdf, dated 9/16", "the source of the link_fade_margin_db default (PHY-014)", "not catalogue data",
                  "The site's terms are two pages of its policies menu, both read.", "https://www.campbellsci.com/copyright", "read 2026-11-09 04:23 UTC",
                  "its URL came from a web search, so the home page was not read", "https://www.campbellsci.com/terms", "read 2026-11-09 04:59 UTC",
                  "Neither page says anything on robots, crawling, scraping or automated access: silent, read at the robots pacing", "So the licence is unknown",
                  "the note is kept only as an excerpt", "/".join(NOTE_EXCERPT), "www.campbellsci.com has no row of its own: only its robots.txt and the two policy pages were read",
                  UA, "Five plain GETs", "one at a time and at least 8 s apart, none redirected or blocked", "04:23:29 UTC, 404", "04:23:37 UTC, 200",
                  "04:23:46 UTC, 200, 79,368 bytes", "through the register, robots and pacing once this row was set from those three reads",
                  "04:31:39 UTC, 200, application/pdf, 869,816 bytes", "Last-Modified Wed, 19 Oct 2022 16:01:11 GMT", "the terms page (04:59:44 UTC, 200, 150,977 bytes",
                  S_ROBOTS_SHA, WWW_ROBOTS_SHA, COPYRIGHT_SHA, NOTE_SHA, TERMS_SHA,
                  "the same bytes as a plain GET of 2026-11-07 19:04 UTC took before robots.txt and the terms were read"):
        assert words in (r.note or ""), words
    for url in (NOTE_URL, f"https://{S}/documents/us/manuals/a-manual.pdf"):  # the row allows the host: any document path
        assert reg.check(url) is r
    for url in (f"https://{WWW}/", COPYRIGHT_URL, TERMS_URL, f"https://{WWW}/documents", "https://campbellsci.com/"):
        with pytest.raises(AccessDenied, match="no row in the access register"):
            reg.check(url)
    assert load_register(REGISTER_PATH)[S].terms == Terms.SILENT  # the engine reads the same row


def test_robots_fixtures_match_the_register_claims():
    """robots 'none' for s.campbellsci.com: the saved answer to /robots.txt is the capture byte for byte (its sha256 is the
    capture's name), Apache's own 404 page, so no rule applies and every path of the host is allowed. www.campbellsci.com's file is
    its capture byte for byte too: one group, `*`, which our token falls under: 'Allow: /' and six Disallow lines, no crawl delay,
    one sitemap. It allows the copyright and terms pages read for the terms and bars the six paths: every claim of the note about it."""
    raw404 = fixture_bytes(*S_ROBOTS)
    assert hashlib.sha256(raw404).hexdigest() == S_ROBOTS_SHA and len(raw404) == 280
    page = raw404.decode("iso-8859-1")
    assert "<title>404 Not Found</title>" in page and "<address>Apache/2.4.58 (Ubuntu) Server at s.campbellsci.com Port 443</address>" in page
    rc = RobotsCache(None)
    rc.load_text(S, page, 404)
    assert rc.verdict(NOTE_URL) == RobotsState.NONE == row().robots
    assert rc.allowed(NOTE_URL) and rc.allowed(f"https://{S}/documents/") and rc.crawl_delay(S) is None and rc.sitemaps(S) == []

    raw = fixture_bytes(*WWW_ROBOTS)
    assert hashlib.sha256(raw).hexdigest() == WWW_ROBOTS_SHA and len(raw) == 198
    text = raw.decode()
    lines = text.splitlines()
    assert [line for line in lines if line.startswith("User-agent:")] == ["User-agent: *"] and Robots.parse(text).group_for("Rotorforge").agents == ["*"]
    assert [line for line in lines if line.startswith("Allow:")] == ["Allow: /"]
    barred = ["/api/", "/auth/", "/customer-center/", "/site-management/", "/checkout", "/cart"]
    assert [line for line in lines if line.startswith("Disallow:")] == [f"Disallow: {p}" for p in barred]
    rc.load_text(WWW, text)
    for u in (WWW_ROBOTS_URL, COPYRIGHT_URL, TERMS_URL, f"https://{WWW}/", f"https://{WWW}/documents", f"https://{WWW}/policies"):
        assert rc.allowed(u), u
    for u in (f"https://{WWW}/api/a", f"https://{WWW}/auth/microsoft?return_to=%2Fcopyright", f"https://{WWW}/customer-center/", f"https://{WWW}/site-management/a",
              f"https://{WWW}/checkout", f"https://{WWW}/checkout/a", f"https://{WWW}/cart", f"https://{WWW}/cart?a=1"):
        assert not rc.allowed(u), u
    assert rc.crawl_delay(WWW) is None and rc.sitemaps(WWW) == [SITEMAP] and rc.verdict(COPYRIGHT_URL) == rc.verdict(TERMS_URL) == RobotsState.ALLOWED
    note = row().note or ""
    for claim in ("No robots.txt: /robots.txt answers 404 with Apache's own 'Not Found' page, so no rule applies (RFC 9309)",
                  "robots.txt of www.campbellsci.com (198 bytes) has one group, 'User-agent: *'",
                  "'Allow: /' with /api/, /auth/, /customer-center/, /site-management/, /checkout and /cart barred", "no Crawl-delay", f"Sitemap: {SITEMAP}",
                  "the copyright and terms pages are allowed"):
        assert claim in note, claim


def test_the_register_note_quotes_the_saved_copyright_policy():
    """The verdict rests on the saved page, not on the note. Every clause the note quotes is in the excerpt, each in its section:
    the two things the reader may do (view; print for one's own use) are the whole 'What You Can Do' list, and copying is the
    first thing the reader may not do. The policy body is in the excerpt whole, from its date to its last paragraph, and names no
    robot, crawler, scraper or automated access (silent) and grants no licence (licence unknown). The menu links the page read, the
    Terms and Conditions (read too, the next test) and the policies the note says were not read."""
    markup = fixture_text(*COPYRIGHT)
    text = page_text(markup)
    note = row().note or ""
    for quote in (OWNERSHIP, MAY_VIEW, MAY_PRINT, NO_COPYING, NO_ALTERING, "Last updated on 24 March 2026", "Policy for text, graphics, software, and trademarks",
                  "Need permission?", "info@campbellsci.com", "Cellular Data Service Terms", "Terms and Conditions", "ISO Certifications", "Privacy Policy"):
        assert quote in note and quote in text, quote
    assert text.startswith("Copyright Policy Policy for text, graphics, software, and trademarks Policies Cellular Data Service Terms Terms and Conditions Copyright Policy ISO Certifications Privacy Policy Last updated on 24 March 2026")
    body = text[text.index("Last updated on 24 March 2026"):text.index("We're here to help.") + len("We're here to help.")]
    can = body[body.index("What You Can Do") + len("What You Can Do"):body.index("What You Can't Do")].strip()
    assert can == f"{MAY_VIEW} {MAY_PRINT}"  # the reader's whole grant
    cannot = body[body.index("What You Can't Do") + len("What You Can't Do"):body.index("Software and Downloads")].strip()
    assert cannot == f"{NO_COPYING} {NO_ALTERING}"
    assert body.index("Welcome") < body.index(OWNERSHIP) < body.index("What You Can Do")
    assert body.endswith("Need permission? Do you have a question about these policies or wonder if it's OK to use something of ours? Please contact us at info@campbellsci.com . We're here to help.")
    assert AUTOMATION.search(body) is None  # silent
    assert CONTENT_LICENCE.search(body) is None  # no licence
    assert row().terms == Terms.SILENT and row().licence == Licence.UNKNOWN
    for tag in ('<h1 data-slot="title" class="text-3xl sm:text-4xl text-pretty font-bold text-primary"><!--[-->Copyright Policy<!--]--></h1>',
                '<a href="/copyright" aria-current="page"', '<a href="/terms"', '<a href="/cell-terms"', '<a href="/iso-certifications"', '<a href="/privacy"',
                '<a href="mailto:info@campbellsci.com"'):
        assert tag in markup, tag
    for words in ("Neither page says anything on robots, crawling, scraping or automated access: silent",
                  "No licence is granted for the site's content: the Copyright Policy grants viewing, and printing for one's own use",
                  "Questions on use go to info@campbellsci.com ('Need permission?')",
                  "The menu's other policies, Cellular Data Service Terms (/cell-terms), ISO Certifications and Privacy Policy, are not read"):
        assert words in note, words


def test_the_register_note_quotes_the_saved_terms_and_conditions():
    """The site's page called Terms and Conditions is read too, so the 'silent' verdict covers both of the site's terms pages. The
    excerpt holds the terms body whole, from its date to its closing paragraph, with every section the page's own 'On this page'
    list links (the capture test checks that list against the capture). They are the terms of sale, binding a customer who orders,
    receives or accepts Products. The website appears in them in five sentences only: a returns exclusion and four in Disclaimer
    (general information only, links to other sites, two on the site being temporarily unavailable); none is on access. Nothing
    in the body names a robot, crawler, scraper or automated access (silent). The one licence they grant is a customer's, to use
    Products, and the only other grants are the security interest a customer grants Company and the bar on sublicensing, so no
    licence covers the site's content (licence unknown). Every clause the note quotes is in the excerpt and in the note."""
    markup = fixture_text(*TERMS)
    text = page_text(markup)
    note = row().note or ""
    assert text.startswith(f"Terms and Conditions {T_SUBTITLE} Policies Cellular Data Service Terms Terms and Conditions Copyright Policy ISO Certifications "
                           f"Privacy Policy {T_UPDATED} Download the PDF version of these Terms and Conditions Application These General Terms and Conditions")
    for tag in ('<h1 data-slot="title" class="text-3xl sm:text-4xl text-pretty font-bold text-primary"><!--[-->Terms and Conditions<!--]--></h1>',
                '<a href="/terms" aria-current="page"', '<a href="/copyright"', '<a href="https://s.campbellsci.com/documents/us/miscellaneous/terms.pdf"'):
        assert tag in markup, tag
    # the body is whole: every section of the page's list, in order, from Application to Priority of Terms and its closing line;
    # 40 of them are top-level sections (the note's '40 sections')
    assert tuple(re.findall(r'<h[23] id="([^"]+)"', markup)) == T_SECTIONS and len(re.findall(r'<h2 id="', markup)) == 40
    body = text[text.index(T_UPDATED):]
    assert body.endswith("shall govern. For more information, call (435) 227-9090 or email orders@campbellsci.com .")
    sentences = re.split(r"(?<=[.!?])\s+", body)
    # who they bind: the terms of sale
    application = body[body.index("Application") + len("Application"):body.index("Prices/Quotations")]
    assert T_SCOPE in application and T_AGREE in application
    # every sentence that names the website: a returns exclusion and four in Disclaimer; none is on access
    website = [s for s in sentences if re.search(r"web ?site", s, re.I)]
    assert len(website) == 5 and T_RETURNS in website[0] and website[0].startswith("Products that may not be returned include")
    assert T_INFO in website[1] and website[1].startswith("Disclaimer While Company endeavors") and website[2] == T_LINKS
    assert " ".join(website[3:]) == T_UPTIME
    disclaimer = body[body.index("Disclaimer While Company endeavors"):body.index("Default Upon material default")]
    assert T_INFO in disclaimer and T_LINKS in disclaimer and T_UPTIME in disclaimer
    assert AUTOMATION.search(body) is None  # silent
    # the grants: the customer's licence to use Products, its security interest to Company, the bar on sublicensing
    grants = [s for s in sentences if re.search(r"\bgrant", s, re.I)]
    assert len(grants) == 3 and grants[1] == f"License of Intellectual Property Rights {T_LICENCE}"
    assert grants[0].startswith("Security Interest By acceptance of Products, Customer grants Company a security interest in Products")
    assert grants[2].startswith("Customer shall not be entitled to grant or purport to grant to any third party any sublicense")
    assert not [s for s in sentences if CONTENT_LICENCE.search(s) and re.search(r"web ?site|content|text|images|documents", s, re.I)]  # none covers content
    assert row().terms == Terms.SILENT and row().licence == Licence.UNKNOWN
    for quote in (T_SUBTITLE, T_UPDATED, T_SCOPE, T_AGREE, T_RETURNS, T_INFO, T_LINKS, T_UPTIME, T_LICENCE):
        assert quote in note and quote in text, quote
    for words in ("The Terms and Conditions (https://www.campbellsci.com/terms, the menu's 'Terms and Conditions'", "are the terms of sale",
                  "Their 40 sections name the website only in a returns exclusion", "the one licence in the Terms and Conditions is a customer's, for Products",
                  "nor the PDF version the Terms and Conditions link (/documents/us/miscellaneous/terms.pdf on this host)"):
        assert words in note, words


# ---------------------------------------------------------------- the saved note and the policy meaning

def test_the_saved_note_carries_the_policy_meanings_citation_and_numbers():
    """The meaning cites the note by code, title, date and section and quotes 'minimum fade margin of 20 to 30 dB'; it sets 20 dB
    (the low end) for the conservative and standard profiles and 10 dB, under which the note calls for every option to improve the
    margin, for the minimal one. Each of these is in the saved excerpt: the cover, the heading '8. Conclusions' and the paragraph
    after it. The note's fade margin is the received power less the receiver's sensitivity, which is the margin the meaning names."""
    excerpt = fixture_text(*NOTE_EXCERPT)
    passages = excerpt.removesuffix("\n").split(TEXT_OMITTED)
    assert len(passages) == 4
    cover, free_space, definition, section8 = passages
    text = collapse(excerpt)
    m = meaning()
    # the citation: code, title, date and section, each on the saved pages
    assert "Campbell Scientific application note 3RF-F, The Link Budget and Fade Margin (9/16, section 8)" in m
    assert "App. Note Code: 3RF-F" in cover and "9/16" in cover.splitlines() and "The Link Budget and Fade Margin" in collapse(cover)
    assert "Copyright©2016CampbellScientific,Inc." in re.sub(r"\s", "", cover)
    assert definition.endswith("\n8. Conclusions") and section8.startswith("If a highly reliable, mission critical RF telemetry link is required")
    # the quote, word for word, and the numbers the meaning takes from it
    assert "'minimum fade margin of 20 to 30 dB'" in m and "minimum fade margin of 20 to 30 dB" in collapse(section8)
    band = re.search(r"the design goal should be for a minimum fade margin of (\d+) to (\d+) dB", collapse(section8))
    floor = re.search(r"fade margin of less than (\d+) dB, one should exercise all possible options to improve upon this figure", collapse(section8))
    assert band and floor and "highly reliable, mission critical" in m
    low, high, under = int(band.group(1)), int(band.group(2)), int(floor.group(1))
    quoted = re.search(r"'minimum fade margin of (\d+) to (\d+) dB'", m)
    low_end = re.search(r"(\d+) dB is the low end of the 'minimum fade margin", m)
    minimal = re.search(r"a margin under (\d+) dB calls for every possible option to improve it: (\d+) dB is the minimal profile's value", m)
    assert quoted and low_end and minimal
    assert (int(quoted.group(1)), int(quoted.group(2)), int(low_end.group(1))) == (low, high, low) == (20, 30, 20)
    assert (int(minimal.group(1)), int(minimal.group(2))) == (under, under) == (10, 10)
    assert "the note's 20 to 30 dB is a minimum to design for" in m
    # the values in force are those numbers: in the code and in the saved policy file
    p = Policy()
    assert p.link_fade_margin_db == p.effective("conservative").link_fade_margin_db == p.effective("standard").link_fade_margin_db == low
    assert p.effective("minimal").link_fade_margin_db == under
    saved = Policy.load(REPO_ROOT / "catalog_data" / "policy" / "default.json")
    assert saved.link_fade_margin_db == low and saved.effective("minimal").link_fade_margin_db == under
    # the margin is measured as the note measures it: received power less sensitivity (its worked example: -89 - (-119) = 30 dB)
    worked = re.search(r"Fade Margin = P – Rx Sensitivity = \(–(\d+) dBm\) – \(–(\d+) dBm\) = (\d+) dB", definition)
    assert worked and -int(worked.group(1)) - -int(worked.group(2)) == int(worked.group(3)) == 30
    assert "the free-space received power must exceed the receiver's sensitivity by this much" in m
    # only passages are kept: no bullet, introduction or address of the note
    assert "32.45+20log" in free_space.replace(" ", "") and "FSL = 107.2 dB" in free_space
    for absent in ("Use an antenna with a higher gain", "1. Introduction", "Logan, Utah", "Table of Contents"):
        assert absent not in text, absent


def test_the_note_is_fetched_through_the_register_robots_and_pacing(tmp_path):
    """With the row set and the host's robots.txt a 404, a fetch of the note passes the register, robots and pacing and is filed;
    a page of www.campbellsci.com, which has no row, is refused before any request. The body is synthetic, not the note."""
    body = b"%PDF-1.4\n% synthetic: a placeholder body made for this test only, not the note\n%%EOF\n"
    sess = FakeSession()
    sess.add(NOTE_URL, 200, body, "application/pdf", **{"Last-Modified": "Wed, 19 Oct 2022 16:01:11 GMT"})
    rt = make_runtime(tmp_path, sess, NOW)
    rt.fetcher.robots.load_text(S, fixture_bytes(*S_ROBOTS).decode("iso-8859-1"), 404)
    res = rt.fetcher.fetch(NOTE_URL)
    assert res.status == 200 and res.rule is not None and res.rule.host == S and res.rule.terms == Terms.SILENT
    assert res.capture is not None and Path(res.capture.path).read_bytes() == body and res.capture.headers["last-modified"] == "Wed, 19 Oct 2022 16:01:11 GMT"
    assert Path(res.capture.path).parent == tmp_path / "raw" / S
    for url in (COPYRIGHT_URL, TERMS_URL, f"https://{WWW}/documents"):
        with pytest.raises(AccessDenied, match="no row in the access register"):
            rt.fetcher.fetch(url)
    assert sess.urls() == [NOTE_URL]


# ---------------------------------------------------------------- provenance

@on_the_captures
def test_the_capture_indexes_record_the_five_reads_and_the_fixtures_are_verbatim():
    """On the machine that read Campbell Scientific: s.campbellsci.com's index.jsonl holds its two reads and www.campbellsci.com's
    its three, and nothing else, each filed by CaptureStore under its sha256, one at a time and at least 8 s apart; the row's read
    date is the terms reads' (UTC). The robots fixtures are their captures byte for byte; the copyright and terms excerpts are five
    passages each of their captures in page order, each found once. The terms page's own 'On this page' list links exactly the
    sections of the excerpt, which are all the page's sections, so the excerpt's terms body is whole. Neither policy page names a
    robot, crawler, scraper or automated access anywhere in its markup, scripts included. The note's excerpt is four passages of the
    text pdfplumber extracts from the PDF capture, in page order, each found once."""
    assert CAPTURES is not None
    s_dir, w_dir = CAPTURES
    s_index = [json.loads(line) for line in (s_dir / "index.jsonl").read_text().splitlines() if line.strip()]
    w_index = [json.loads(line) for line in (w_dir / "index.jsonl").read_text().splitlines() if line.strip()]
    assert [(r["url"], r["host"], r["status"], r["fetched_at"]) for r in s_index] == [(S_ROBOTS_URL, S, 404, "2026-11-09T04:23:29+00:00"),
                                                                                    (NOTE_URL, S, 200, "2026-11-09T04:31:39+00:00")]
    assert [(r["url"], r["host"], r["status"], r["fetched_at"]) for r in w_index] == [(WWW_ROBOTS_URL, WWW, 200, "2026-11-09T04:23:37+00:00"),
                                                                                    (COPYRIGHT_URL, WWW, 200, "2026-11-09T04:23:46+00:00"),
                                                                                    (TERMS_URL, WWW, 200, "2026-11-09T04:59:44+00:00")]
    times = sorted(datetime.fromisoformat(r["fetched_at"]) for r in s_index + w_index)
    assert all((b - a).total_seconds() >= 8 for a, b in zip(times, times[1:]))
    assert all(r["fetched_at"].startswith(row().read_on or "-") for r in w_index[1:])
    s_robots, note = s_index
    w_robots, copyright_page, terms_page = w_index
    assert (s_robots["sha256"], s_robots["size"], s_robots["content_type"]) == (S_ROBOTS_SHA, 280, "text/html; charset=iso-8859-1")
    assert (note["sha256"], note["size"], note["content_type"]) == (NOTE_SHA, 869816, "application/pdf")
    assert note["headers"]["last-modified"] == "Wed, 19 Oct 2022 16:01:11 GMT"
    assert (w_robots["sha256"], w_robots["size"], w_robots["content_type"]) == (WWW_ROBOTS_SHA, 198, "text/plain; charset=utf-8")
    assert (copyright_page["sha256"], copyright_page["size"], copyright_page["content_type"]) == (COPYRIGHT_SHA, 79368, "text/html;charset=utf-8")
    assert (terms_page["sha256"], terms_page["size"], terms_page["content_type"]) == (TERMS_SHA, 150977, "text/html;charset=utf-8")
    for folder, names in ((s_dir, S_CAPTURES), (w_dir, W_CAPTURES)):
        for name in names:
            assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == name.split(".")[0]
    assert (s_dir / S_CAPTURES[0]).read_bytes() == fixture_bytes(*S_ROBOTS) and (w_dir / W_CAPTURES[0]).read_bytes() == fixture_bytes(*WWW_ROBOTS)
    for capture, excerpt in ((W_CAPTURES[1], COPYRIGHT), (W_CAPTURES[2], TERMS)):
        page = (w_dir / capture).read_bytes()
        pieces = fixture_bytes(*excerpt).removesuffix(b"\n").split(HTML_OMITTED.encode())
        assert len(pieces) == 5 and all(page.count(p) == 1 for p in pieces), excerpt
        assert [page.index(p) for p in pieces] == sorted(page.index(p) for p in pieces), excerpt
        assert AUTOMATION.search(page.decode()) is None, excerpt  # silent: the whole page, scripts and attributes included
    terms_markup = (w_dir / W_CAPTURES[2]).read_text(encoding="utf-8")
    assert tuple(re.findall(r'<a href="#([^"]+)" data-slot="link"', terms_markup)) == T_SECTIONS == tuple(re.findall(r'<h[23] id="([^"]+)"', terms_markup))
    pdfplumber = pytest.importorskip("pdfplumber")
    with pdfplumber.open(s_dir / S_CAPTURES[1]) as pdf:
        assert len(pdf.pages) == 18
        text = "\n".join(p.extract_text() or "" for p in pdf.pages)
    passages = fixture_text(*NOTE_EXCERPT).removesuffix("\n").split(TEXT_OMITTED)
    assert len(passages) == 4 and all(text.count(p) == 1 for p in passages)
    assert [text.index(p) for p in passages] == sorted(text.index(p) for p in passages)


def test_fixture_files_are_documented():
    readme = (FIXTURES / "README.md").read_text()
    assert sorted(p.name for p in (FIXTURES / FX_S).iterdir()) == ["link-budget_excerpt.txt", "robots-txt_404.html"]
    assert sorted(p.name for p in (FIXTURES / FX_W).iterdir()) == ["copyright_excerpt.html", "robots.txt", "terms_excerpt.html"]
    for folder, name in (S_ROBOTS, WWW_ROBOTS, COPYRIGHT, TERMS, NOTE_EXCERPT):
        assert f"`{folder}/{name}`" in readme, name
    link = REPO_ROOT / "tests" / "fixtures" / "link"
    assert not any(p.suffix.lower() == ".pdf" for p in link.iterdir())  # the note is kept only as the excerpt above
    assert "tests_scrape/fixtures/s.campbellsci.com/link-budget_excerpt.txt" in (link / "README.md").read_text()
