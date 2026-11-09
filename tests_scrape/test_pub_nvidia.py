"""Package pub-nvidia: NVIDIA (www.nvidia.com and developer.nvidia.com, the Jetson publisher) is a placeholder adapter. NVIDIA's Terms
of Service (/en-us/about-nvidia/terms-of-service/, 'v. July 15, 2026', read 2026-11-07) govern 'www.nvidia.com, rapids.ai,
nventures.ai, jetson-ai-lab.com, and other NVIDIA operated websites where these Terms are linked'. Section 3.2 forbids '(f) use any
robot, spider, scraper, crawler, data mining tool, ...' to access, acquire, copy or monitor the site and '(a) ... use it for any
commercial purpose'. Section 3.1 licenses the site's materials 'for your personal, non-commercial internal use only unless specifically
licensed to do otherwise by NVIDIA in writing'. So the nvidia.com row says `prohibits_automation` with licence `private_use`. No page
of developer.nvidia.com was read (the three reads were the two robots.txt files and the terms page), and the terms do not name that
host, so its row says `unknown`. The adapter has no seeds and names no part, discovery never fetches, and the register refuses both
hosts (and the NVIDIA subdomains that inherit their rows) before any request, until NVIDIA permits in writing or the owner records
an override (docs/TODO.md GAT-014).

Both robots.txt files split their rules for every agent over two `User-agent: *` groups: the first holds 'Allow: /' and the second
the disallows. RFC 9309 section 2.2.1 combines the groups that match one agent, so the matcher reads both (a reading of the first
group alone would have allowed /admin/ and the gated PDFs).

Saved inputs: both robots.txt files whole and the terms page as eleven verbatim passages, all three read on 2026-11-07
(tests_scrape/fixtures/developer.nvidia.com/, tests_scrape/fixtures/nvidia.com/). No other page of NVIDIA's is kept or copied here,
not even as typed text: the terms forbid it (tests_scrape/fixtures/README.md). The pages, sitemaps and product texts in the tests are
synthetic and name no NVIDIA product. The test marked `on_the_captures` checks that the fixtures are verbatim copies and excerpts of
their captures, on the machine that holds them (catalog_data/raw/<host>, git-ignored); elsewhere it is skipped, and no other test
depends on it. No test opens the network."""
from __future__ import annotations

import hashlib
import html as htmllib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from rotorforge_engine.schema.components import Category
from rotorforge_engine.schema.provenance import AccessRoute, CostClass, Licence, RobotsState, Terms
from rotorforge_scrape import jobs
from rotorforge_scrape.access import AccessDenied, Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host
from rotorforge_scrape.adapters.base import SourceAdapter
from rotorforge_scrape.adapters.manufacturers.nvidia import NVIDIA
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.jobs import HUMAN_NAMES_IT
from rotorforge_scrape.robots import Robots, RobotsCache
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FIXTURES, FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
WWW = "https://www.nvidia.com/"
DEV = "https://developer.nvidia.com/"
TERMS_URL = WWW + "en-us/about-nvidia/terms-of-service/"
WWW_SITEMAP = WWW + "sitemap_index.xml"
DEV_SITEMAP = DEV + "sitemap_index.xml"
OTHER_SITEMAPS = ("https://build.nvidia.com/sitemap.xml", "https://docs.nvidia.com/bsp-sitemap.xml", "https://docs.nvidia.com/nvidia_sitemap_index.xml",
                  "https://docs.nvidia.com/s3-sitemap-index.xml")  # the other Sitemap lines of developer.nvidia.com's robots.txt
WWW_PAGE = WWW + "en-us/a-page/"  # pages of each site's shape; the paths are placeholders, no NVIDIA product
DEV_PAGE = DEV + "a-page"
TERMS_EXCERPT = ("nvidia.com", "terms-of-service_excerpt.html")
WWW_ROBOTS = ("nvidia.com", "robots.txt")
DEV_ROBOTS = ("developer.nvidia.com", "robots.txt")
OMITTED = "\n<!-- [passage omitted] -->\n"
HELD_PAGE = f"category and MPN unknown to the frontier entry and to the page; {HUMAN_NAMES_IT}"  # jobs.py names a page from the page first (SCR-040)
HELD_FILE = f"category and MPN unknown; {HUMAN_NAMES_IT}"

# the clauses the verdict rests on, as the saved terms page prints them
SCOPE_CLAUSE = ("govern your access to and use of www.nvidia.com, rapids.ai, nventures.ai, jetson-ai-lab.com, and other NVIDIA operated websites "
                "where these Terms are linked")
SCRAPER_CLAUSE = ("use any robot, spider, scraper, crawler, data mining tool, data gathering or extraction tool, or any other automatic device, program, "
                  "algorithm or methodology, or any similar or equivalent manual process, to access, acquire, copy or monitor any portion of the Site")
SCRAPER_WORDS = "use any robot, spider, scraper, crawler, data mining tool, data gathering or extraction tool"  # the adapter note's short quote
COMMERCIAL_CLAUSE = "modify the Site or use it for any commercial purpose"
LICENCE_CLAUSE = "for your personal, non-commercial internal use only unless specifically licensed to do otherwise by NVIDIA in writing"
COPYING_CLAUSE = "You agree to prevent any unauthorized copying of the Site or its Materials."
NO_OTHER_LICENCE = "NVIDIA and its suppliers do not grant any license or right to you"
NOTICE_ADDRESS = "NVIDIA Corporation, ATTN: Legal, 2788 San Tomas Expressway, Santa Clara, California, 95051"
NOTICE_EMAIL = "legalnotices@nvidia.com"
VERSION = "v. July 15, 2026"
FOOTER_LINK = f'<a href="{TERMS_URL}" target="_blank" rel="noopener noreferrer">Terms of Service</a>'

# The three captures of 2026-11-07 the fixtures come from, named by their sha256 as CaptureStore filed them, under the host they were read from
DEV_ROBOTS_SHA = "a221012ed37e844af211105107cd515481de1e4863a3ffff2bd53a4f882750e7"
WWW_ROBOTS_SHA = "5069f0e6713ea599a59d48d5fb160ac859af14dcce9ec2a87fb9f554fe0f7125"
TERMS_SHA = "9aae67155a7ae47bb8ce7516a37b0b2bc9f6377fd972814a61bf4c0490e6eeae"
CAPTURES = {"developer.nvidia.com": (f"{DEV_ROBOTS_SHA}.txt",), "www.nvidia.com": (f"{WWW_ROBOTS_SHA}.txt", f"{TERMS_SHA}.html")}


def captures_root() -> Path | None:
    """The raw folder that holds all three captures on this machine (RAW_DIR, else the repository's catalog_data/raw), or None."""
    for raw in (ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"):
        if all((raw / host / name).is_file() for host, names in CAPTURES.items() for name in names):
            return raw
    return None


RAW = captures_root()
on_the_captures = pytest.mark.skipif(RAW is None, reason="the captures of 2026-11-07 live under catalog_data/raw/<host> (git-ignored) on the machine that read them")


def page_text(markup: str) -> str:
    """The text a reader sees: scripts dropped, every tag read as a space, entities decoded, whitespace collapsed."""
    markup = re.sub(r"<script\b.*?</script>", " ", markup, flags=re.S)
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def robots_texts() -> dict[str, str]:
    return {"developer.nvidia.com": fixture_text(*DEV_ROBOTS), "www.nvidia.com": fixture_text(*WWW_ROBOTS)}


def override_register(tmp_path: Path) -> Path:
    """A temporary copy of the register whose two NVIDIA rows carry a synthetic owner override: the gate open for one test."""
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    for r in data["hosts"]:
        if r["host"] in ("nvidia.com", "developer.nvidia.com"):
            r["override"] = {"by": "test", "date": "2026-11-07", "reason": "synthetic: the gate opened for this test only"}
    path = tmp_path / "access_register.json"
    path.write_text(json.dumps(data))
    return path


def sitemap_index(children: list[str]) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(f"<sitemap><loc>{c}</loc></sitemap>" for c in children) + "</sitemapindex>")


def urlset(urls: list[str]) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>")


def synthetic_page(title: str) -> str:
    """A page of the generic shape a product page has: a JSON-LD Product with a name, a SKU and NVIDIA as its brand, a title, a heading
    and a paragraph of text (a page under 15 visible words with a script is read as a JavaScript shell, `browser.detect_block`)."""
    ld = json.dumps({"@context": "https://schema.org", "@type": "Product", "name": title, "sku": "A-1", "brand": {"@type": "Brand", "name": "NVIDIA"}})
    return (f'<!doctype html><html><head><title>{title}</title><script type="application/ld+json">{ld}</script></head>'
            f"<body><h1>{title}</h1><p>A synthetic page of the generic shape a product page has, with a heading, a paragraph and structured "
            f"data, which names no part of any maker.</p></body></html>")


def discover_with_the_gate_open(rt) -> dict:
    saved = NVIDIA.status, NVIDIA.seeds
    try:
        NVIDIA.status, NVIDIA.seeds = "built", tuple(NVIDIA.extra["seed_when_permitted"])
        return jobs.discover("nvidia", rt=rt)
    finally:
        NVIDIA.status, NVIDIA.seeds = saved


# ---------------------------------------------------------------- the adapter and the register rows

def test_nvidia_is_a_registered_placeholder_without_seeds():
    a = NVIDIA
    assert REGISTRY["nvidia"] is a and a in adapters(kind="manufacturer", status="placeholder") and a not in adapters(status="built")
    assert a.status == "placeholder" and a.seeds == () and a.hosts == ("developer.nvidia.com", "nvidia.com") and a.file_hosts == ()
    assert a.product_url_patterns == ()  # no URL rule either: it would be written on saved pages of the site, which the terms forbid copying
    assert (a.publisher, a.brand, a.kind, a.platform, a.route.value, a.licence.value) == ("NVIDIA", "NVIDIA", "manufacturer", "custom", "http", "unknown")
    assert SCRAPER_WORDS in a.note and COMMERCIAL_CLAUSE in a.note and LICENCE_CLAUSE in a.note and "GAT-014" in a.note and "no part is named" in a.note
    assert a.describe()["status"] == "placeholder" and a.extra["terms_url"] == TERMS_URL
    assert tuple(a.extra["seed_when_permitted"]) == (WWW_SITEMAP, DEV_SITEMAP)  # the sitemap indexes the two robots.txt files name
    for url in (WWW_PAGE, DEV_PAGE, "https://nvidia.com/a-page", "https://docs.nvidia.com/a-page"):
        assert adapter_for_url(url) is a, url
    assert {x.name for x in adapters_for_host("www.nvidia.com")} == {x.name for x in adapters_for_host("developer.nvidia.com")} == {"nvidia"}


def test_the_register_rows_record_the_terms_and_refuse_both_hosts_before_any_fetch():
    data = json.loads((REPO_ROOT / "catalog_data" / "access_register.json").read_text())
    hosts = [r["host"] for r in data["hosts"]]
    assert hosts.count("nvidia.com") == 1 and hosts.count("developer.nvidia.com") == 1 and "www.nvidia.com" not in hosts
    reg = Register()
    www, dev = reg.rule_for_host("www.nvidia.com"), reg.rule_for_host("developer.nvidia.com")
    assert www is not None and dev is not None and (www.host, dev.host) == ("nvidia.com", "developer.nvidia.com")
    assert www.publisher == dev.publisher == "NVIDIA" and www.publisher_class == dev.publisher_class == "manufacturer"
    assert (www.terms, www.cost, www.robots, www.access, www.licence, www.read_on, www.override) == (
        Terms.PROHIBITS_AUTOMATION, CostClass.FREE, RobotsState.ALLOWED, AccessRoute.HTTP, Licence.PRIVATE_USE, "2026-11-07", None)
    assert (dev.terms, dev.cost, dev.robots, dev.access, dev.licence, dev.read_on, dev.override) == (
        Terms.UNKNOWN, CostClass.FREE, RobotsState.ALLOWED, AccessRoute.HTTP, Licence.UNKNOWN, "2026-11-07", None)
    assert "/en-us/about-nvidia/terms-of-service/" in www.note and "GAT-014" in www.note and "GAT-014" in dev.note
    # the corporate host, the bare domain and the subdomains the developer site's Sitemap lines name inherit the nvidia.com row
    for url in (WWW_PAGE, "https://nvidia.com/a-page", WWW_SITEMAP, TERMS_URL, *OTHER_SITEMAPS):
        with pytest.raises(AccessDenied, match="terms prohibit automated access"):
            reg.check(url)
    for url in (DEV_PAGE, DEV_SITEMAP, DEV + "robots.txt"):
        with pytest.raises(AccessDenied, match="terms not read yet"):
            reg.check(url)
    assert all(reg.rule_for_host(h) is not None for h in NVIDIA.hosts + NVIDIA.file_hosts)  # the registry rule: every host of an adapter has its row


def test_the_register_notes_and_the_adapter_quote_the_saved_terms_page():
    """The verdict rests on the saved page, not on the notes: every clause, address and date the nvidia.com note quotes is in the
    excerpt; the scraping and commercial-use clauses sit in section 3.2, the licence in 3.1, the notice address in 14.1; the page is the
    one the site's footer links. The scope names www.nvidia.com and never developer.nvidia.com, which is why that host's row says unknown."""
    markup = fixture_text(*TERMS_EXCERPT)
    text = page_text(markup)
    reg = Register()
    www, dev = reg.rule_for_host("nvidia.com").note, reg.rule_for_host("developer.nvidia.com").note
    assert text.startswith("Legal Notices Trademarks, Licenses, and More | NVIDIA Terms of Service PLEASE READ THESE TERMS CAREFULLY BEFORE USING THIS SITE.")
    for quote in (SCOPE_CLAUSE, SCRAPER_CLAUSE, COMMERCIAL_CLAUSE, LICENCE_CLAUSE, COPYING_CLAUSE, NO_OTHER_LICENCE, NOTICE_ADDRESS, NOTICE_EMAIL, VERSION):
        assert quote in www and quote in text, quote
    s3 = text[text.index("3. License Grant and Restrictions"):text.index("4. Ownership; No Other Licenses")]
    assert "3.1 License Grant. You may have the option to download one copy of the software and materials found on the Site" in s3 and LICENCE_CLAUSE in s3
    assert "3.2 Use Restrictions." in s3 and "(a) " + COMMERCIAL_CLAUSE in s3 and "(f) " + SCRAPER_CLAUSE in s3 and COPYING_CLAUSE in s3
    assert NO_OTHER_LICENCE in text[text.index("4. Ownership; No Other Licenses"):]
    assert NOTICE_ADDRESS + " with a copy of the notice emailed to " + NOTICE_EMAIL in text[text.index("14.1 Informal Resolution."):]
    assert text.index(VERSION) > text.index("17. Trademark Information")
    assert f'<link rel="canonical" href="{TERMS_URL}">' in markup and FOOTER_LINK in markup and NVIDIA.extra["terms_url"] == TERMS_URL
    assert "developer.nvidia.com" not in markup  # the terms name no developer host
    for quote in (SCOPE_CLAUSE, VERSION, "No page of developer.nvidia.com was read", "prohibits_automation"):
        assert quote in dev, quote
    assert "'# Welcome to NVIDIA Developer Zone'" in dev and "# Welcome to NVIDIA Developer Zone" in fixture_text(*DEV_ROBOTS)
    assert SCRAPER_WORDS in SCRAPER_CLAUSE and LICENCE_CLAUSE in NVIDIA.note and COMMERCIAL_CLAUSE in NVIDIA.note


def test_only_the_terms_and_robots_files_are_kept():
    """No page of NVIDIA's other than the terms is in the repository: the fixture folders hold the two robots.txt files and the excerpt."""
    assert sorted(p.name for p in (FIXTURES / "nvidia.com").iterdir()) == ["robots.txt", "terms-of-service_excerpt.html"]
    assert sorted(p.name for p in (FIXTURES / "developer.nvidia.com").iterdir()) == ["robots.txt"]
    assert len(fixture_text(*TERMS_EXCERPT).split(OMITTED)) == 11


def test_discovery_skips_the_placeholder_and_filed_records_are_refused_without_a_request(tmp_path):
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots_texts())
    rep = jobs.discover("nvidia", rt=rt)
    assert rep["added"] == 0 and rep["errors"] == [] and "placeholder" in rep["skipped"] and NVIDIA.note in rep["skipped"]
    # records that reached the frontier some other way, named by hand, are still refused by the register (no override on either row) before any request
    fr = Frontier(rt.settings.frontier_dir, "nvidia")
    fr.add(WWW_PAGE, "product", meta={"category": "compute", "mpn": "A-MODULE"})
    fr.add(DEV_PAGE, "product", meta={"category": "ground_computer", "mpn": "A-KIT"})
    fr.save()
    out = jobs.refresh_specs("nvidia", rt=rt)
    assert (out["due"], out["fetched"], out["failed"], out["candidates"]) == (2, 0, 2, 0)
    assert sorted(out["errors"]) == sorted(["nvidia.com: terms prohibit automated access; use the API or paid route in docs/SOURCES.md, or record an owner override",
                                            "developer.nvidia.com: terms not read yet (register row says 'unknown'); read them, set terms, or record an owner override"])
    assert sess.calls == []


# ---------------------------------------------------------------- robots.txt: two groups for every agent, combined (RFC 9309)

def test_robots_fixtures_match_the_register_claims_with_both_groups_read():
    """The rows say robots 'allowed'. Each file gives our token no group of its own and two `*` groups: the first opens with 'Allow: /'
    (the three reads of 2026-11-07, the sitemaps and llms.txt included), the second lists the disallows. RFC 9309 section 2.2.1 combines
    groups that match one agent into one, so the second group's rules apply: the developer site's CMS paths, admin, search, user and
    '/buy-jetson?' pages, and www.nvidia.com's gated content, forms, academy login and tracking parameters are barred. Read alone, the
    first group would allow them. Neither file sets a crawl delay."""
    dev_text, www_text = fixture_text(*DEV_ROBOTS), fixture_text(*WWW_ROBOTS)
    for text, first_rules, second_count in ((dev_text, ["/", "/llms.txt$", "/*/llms.txt$", "/*.md$"], 110), (www_text, ["/"], 55)):
        robots = Robots.parse(text)
        stars = [g for g in robots.groups if "*" in g.agents]
        assert len(stars) == 2 and [r.pattern for r in stars[0].rules] == first_rules and all(r.allow for r in stars[0].rules)
        assert len(stars[1].rules) == second_count
        combined = robots.group_for("Rotorforge")
        assert combined.agents == ["*"] and [(r.allow, r.pattern) for r in combined.rules] == [(r.allow, r.pattern) for g in stars for r in g.rules]
        assert combined.crawl_delay is None
    rc = RobotsCache(None)
    for host, text in robots_texts().items():
        rc.load_text(host, text)
    for u in (DEV, DEV + "robots.txt", DEV_PAGE, DEV_SITEMAP, DEV + "llms.txt", DEV + "a-page.md",
              WWW, WWW + "robots.txt", TERMS_URL, WWW_PAGE, WWW_SITEMAP, WWW + "llms.txt"):
        assert rc.allowed(u), u
    barred = (DEV + "admin/", DEV + "search/a", DEV + "user/a", DEV + "node/add/", DEV + "taxonomy/term/1", DEV + "buy-jetson?a=1", DEV + "pt-br/a-page",
              DEV + "install.php", DEV + "includes/a.inc", DEV + "a-font.woff2",
              WWW + "content/gated-pdfs/a.pdf", WWW + "gated-resources/a", WWW + "admin/", WWW + "forms/a", WWW + "en-us/training/academy/login/",
              WWW_PAGE + "?page=2", WWW_PAGE + "?ref=a", WWW_PAGE + "?utm_source=a")
    for u in barred:
        assert not rc.allowed(u), u
    for text, host in ((dev_text, DEV), (www_text, WWW)):  # each file's first group alone allows its barred paths: the reason the groups are combined
        first = next(g for g in Robots.parse(text).groups if "*" in g.agents)
        assert all(Robots([first], []).allowed(u) for u in barred if u.startswith(host))
    assert rc.crawl_delay("developer.nvidia.com") is None and rc.crawl_delay("www.nvidia.com") is None
    assert rc.sitemaps("www.nvidia.com") == [WWW_SITEMAP] and rc.sitemaps("developer.nvidia.com") == [DEV_SITEMAP, WWW_SITEMAP, *OTHER_SITEMAPS]
    dev_robots = Robots.parse(dev_text)  # the search engines' group bars the Markdown copies our group allows
    assert dev_robots.allowed(DEV + "a-page.md") and not dev_robots.allowed(DEV + "a-page.md", "Googlebot") and not dev_robots.allowed(DEV + "a-page.md", "Bingbot")
    reg = Register()
    assert rc.verdict(WWW_PAGE) == RobotsState.ALLOWED == reg.rule_for_host("nvidia.com").robots
    assert rc.verdict(DEV_PAGE) == RobotsState.ALLOWED == reg.rule_for_host("developer.nvidia.com").robots


def test_groups_for_one_agent_are_combined_and_the_longest_crawl_delay_kept():
    """Synthetic files: RFC 9309 section 2.2.1 for a named agent and for `*`. A file with one group per agent reads as before; a named
    agent's groups exclude the `*` groups; a crawl delay stated in any of the combined groups is kept, the longest when two differ."""
    text = ("User-agent: *\nAllow: /\nCrawl-delay: 2\n\nUser-agent: Rotorforge\nDisallow: /a/\n\nUser-agent: *\nDisallow: /b/\nCrawl-delay: 7\n\n"
            "User-agent: rotorforge\nAllow: /a/open\n")
    robots = Robots.parse(text)
    ours = robots.group_for("Rotorforge")
    assert [(r.allow, r.pattern) for r in ours.rules] == [(False, "/a/"), (True, "/a/open")] and ours.crawl_delay is None
    assert not robots.allowed("https://h/a/x") and robots.allowed("https://h/a/open") and robots.allowed("https://h/b/x")  # the `*` groups do not apply to us
    others = robots.group_for("SomeBot")
    assert others.agents == ["*"] and [(r.allow, r.pattern) for r in others.rules] == [(True, "/"), (False, "/b/")] and others.crawl_delay == 7.0
    assert not robots.allowed("https://h/b/x", "SomeBot") and robots.allowed("https://h/a/x", "SomeBot")
    single = Robots.parse("User-agent: *\nDisallow: /c/\nCrawl-delay: 3\n")
    assert single.group_for("Rotorforge") is single.groups[0] and single.crawl_delay() == 3.0
    assert Robots.parse("User-agent: SomeBot\nDisallow: /\n").group_for("Rotorforge") is None


# ---------------------------------------------------------------- the placeholder names no part

def test_the_placeholder_names_no_part():
    """No NVIDIA product text may be crawled, scraped or copied, so no rule names a part: any text, URL, SKU or handle gives no category
    and no MPN, and no URL is a product page. The texts are the schema's own category names, alone and in pairs, and generic shapes of
    the parts this publisher would fill (an onboard computer module, a developer kit, a ground computer) and of the ones a first-keyword
    rule files wrongly (a camera module, a GPS receiver, an antenna that names its receiver). The shared defaults the placeholder
    overrides name such texts and would take any page under '/products/' for a product page."""
    names = [c.value.replace("_", " ") for c in Category]
    texts = [*names, *(f"{a} {b}" for a in names for b in names if a != b),
             "Module", "System on Module", "Developer Kit", "Developer Kit with Module", "AI Computer", "Embedded AI Computer", "Carrier Board",
             "Module Data Sheet", "Onboard Computer with Camera Connectors", "Ground Station Computer", "Camera Module", "GPS Receiver", "Receiver Antenna"]
    for t in texts:
        for site in (WWW + "en-us/", DEV):
            page = site + slug(t)
            for args in ((None, t), (None, None, t), (page,), (page, t, t, (t,))):
                assert NVIDIA.category_of(*args) is None, args
            assert not NVIDIA.is_product_url(page), page
            assert NVIDIA.mpn_of(t) is None and NVIDIA.mpn_of(t, t, slug(t)) is None and NVIDIA.mpn_of(None, None, page) is None, t
    pages = (WWW, WWW_PAGE, DEV, DEV_PAGE, TERMS_URL, WWW_SITEMAP, DEV_SITEMAP, WWW + "en-us/products/a-page/", WWW + "en-us/a-page/?a=1#b",
             "https://nvidia.com/a-page", "https://docs.nvidia.com/a-page", "https://other.example/a-page")
    assert not any(NVIDIA.is_product_url(u) for u in pages)
    for u in pages:
        assert NVIDIA.category_of(u) is None and NVIDIA.mpn_of(None, None, u) is None, u
    for segment in ("a-page", "a-page?a=1", "a-page#a"):  # what sitemap and link discovery hand over: the URL's last path segment
        assert NVIDIA.mpn_of(None, None, segment) is None
    named = {t: SourceAdapter.category_of(NVIDIA, None, None, t) for t in ("Camera Module", "GPS Receiver", "Receiver Antenna", "Flight Controller")}
    assert all(named.values()) and SourceAdapter.mpn_of(NVIDIA, "A Module", "SKU-1", "a-module") == "SKU-1"  # what the overrides replace
    default = SourceAdapter(name="x", hosts=NVIDIA.hosts, publisher="x", kind="manufacturer")
    assert default.is_product_url(WWW + "en-us/products/a-page/") and not NVIDIA.is_product_url(WWW + "en-us/products/a-page/")
    # a fetched page that states its name in JSON-LD, a title and a heading is still named by nothing
    page = NVIDIA.name_from_page(synthetic_page("Developer Kit"), WWW_PAGE)
    assert (page["category"], page["mpn"], page["held"]) == (None, None, None)


def test_with_the_gate_open_discovery_and_refresh_file_nothing(tmp_path):
    """Were the gate opened (a synthetic owner override on both rows in a temporary copy of the register) and the robots-named sitemap
    indexes made the seeds, discovery would read the sitemaps and file no page, since no URL is a product page; a file a sitemap lists
    (a PDF) is filed without a name, and the spec refresh would fetch it and a page filed by some other route and hold both for a
    human: no candidate. The sitemaps, pages and file are synthetic and name no NVIDIA product."""
    child, a_file = WWW + "a-child-sitemap.xml", WWW + "en-us/a-file.pdf"
    sess = FakeSession()
    sess.add(WWW_SITEMAP, 200, sitemap_index([child]), "application/xml")
    sess.add(child, 200, urlset([WWW_PAGE, WWW + "en-us/another-page/", a_file]), "application/xml")
    sess.add(DEV_SITEMAP, 200, urlset([DEV_PAGE, DEV + "another-page"]), "application/xml")
    sess.add(a_file, 200, b"%PDF-1.4 synthetic", "application/pdf")
    sess.add(WWW_PAGE, 200, synthetic_page("Developer Kit"))
    rt = make_runtime(tmp_path, sess, NOW, robots_texts=robots_texts(), register_path=override_register(tmp_path))
    rep = discover_with_the_gate_open(rt)
    assert rep["errors"] == [] and rep["added"] == 1
    assert set(sess.urls()) == {WWW_SITEMAP, child, DEV_SITEMAP, *OTHER_SITEMAPS}  # sitemaps only (the other hosts answer 404 here): no page is requested
    fr = Frontier(rt.settings.frontier_dir, "nvidia")
    assert {u: (r.kind, r.meta.get("category"), r.meta.get("mpn")) for u, r in fr.records.items()} == {a_file: ("pdf", None, None)}
    fr.add(WWW_PAGE, "product")  # a page filed by some other route, without a name
    fr.save()
    before = len(sess.calls)
    out = jobs.refresh_specs("nvidia", rt=rt)
    assert (out["due"], out["fetched"], out["candidates"], out["errors"]) == (2, 2, 0, [])
    assert sorted((h["url"], h["why"]) for h in out["held"]) == sorted([(a_file, HELD_FILE), (WWW_PAGE, HELD_PAGE)])
    assert sorted(sess.urls()[before:]) == sorted([a_file, WWW_PAGE])
    assert NVIDIA.status == "placeholder" and NVIDIA.seeds == ()


# ---------------------------------------------------------------- provenance of the fixtures

@on_the_captures
def test_the_fixtures_are_verbatim_copies_and_excerpts_of_their_captures():
    """Provenance on the machine that read the pages: each capture is the file CaptureStore filed (its sha256 is its name, its first row
    in the host's index.jsonl gives the URL and the time of the read); the three reads were one at a time and at least 5 s apart; the
    robots fixtures are the captures whole and the terms excerpt is eleven passages of its capture in page order."""
    for host, names in CAPTURES.items():
        for name in names:
            assert hashlib.sha256((RAW / host / name).read_bytes()).hexdigest() == name.split(".")[0]
    rows: dict[str, dict] = {}
    for host in CAPTURES:
        for r in map(json.loads, (RAW / host / "index.jsonl").read_text().splitlines()):
            rows.setdefault(r["sha256"], r)
    reads = [(rows[s]["url"], rows[s]["status"], rows[s]["fetched_at"]) for s in (DEV_ROBOTS_SHA, WWW_ROBOTS_SHA, TERMS_SHA)]
    assert reads == [(DEV + "robots.txt", 200, "2026-11-07T19:08:34+00:00"), (WWW + "robots.txt", 200, "2026-11-07T19:08:45+00:00"),
                     (TERMS_URL, 200, "2026-11-07T19:08:58+00:00")]
    times = [datetime.fromisoformat(t) for *_, t in reads]
    assert all((b - a).total_seconds() >= 5 for a, b in zip(times, times[1:], strict=False))
    assert fixture_bytes(*DEV_ROBOTS) == (RAW / "developer.nvidia.com" / f"{DEV_ROBOTS_SHA}.txt").read_bytes()
    assert fixture_bytes(*WWW_ROBOTS) == (RAW / "www.nvidia.com" / f"{WWW_ROBOTS_SHA}.txt").read_bytes()
    terms = (RAW / "www.nvidia.com" / f"{TERMS_SHA}.html").read_bytes()
    pieces = fixture_bytes(*TERMS_EXCERPT).split(OMITTED.encode())
    assert len(pieces) == 11 and all(terms.count(p) == 1 for p in pieces)
    assert [terms.index(p) for p in pieces] == sorted(terms.index(p) for p in pieces)  # in page order
