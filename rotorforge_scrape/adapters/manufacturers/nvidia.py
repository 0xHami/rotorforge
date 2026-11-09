"""NVIDIA (pub-nvidia): placeholder. NVIDIA publishes the Jetson modules and developer kits on its own hosts, www.nvidia.com and
developer.nvidia.com. Its Terms of Service (/en-us/about-nvidia/terms-of-service/, the footer's 'Terms of Service', '(v. July 15,
2026)', read 2026-11-07) 'govern your access to and use of www.nvidia.com, rapids.ai, nventures.ai, jetson-ai-lab.com, and other NVIDIA
operated websites where these Terms are linked'. Section 3.2 says you may not '(a) modify the Site or use it for any commercial purpose'
nor '(f) use any robot, spider, scraper, crawler, data mining tool, data gathering or extraction tool, or any other automatic device,
program, algorithm or methodology, or any similar or equivalent manual process, to access, acquire, copy or monitor any portion of the
Site'. Section 3.1 licenses the site's materials 'for your personal, non-commercial internal use only unless specifically licensed to do
otherwise by NVIDIA in writing' (verbatim in tests_scrape/fixtures/nvidia.com/terms-of-service_excerpt.html). So the nvidia.com row
says `prohibits_automation` with licence `private_use`, the gate of the BETAFPV and Caddx stores. The terms do not name
developer.nvidia.com, and no page of that host was read (the three reads were the two robots.txt files and the terms page), so which
terms it links is not established: its row says `unknown`, which also refuses every fetch. Both robots.txt files allow / for every
agent; the subdomains without a row of their own (docs.nvidia.com, build.nvidia.com) inherit the nvidia.com row and are refused too.
No seeds and no fetch until NVIDIA permits in writing or the owner records an override (GAT-014); then the seeds are the two sitemap
indexes the robots.txt files name (`extra['seed_when_permitted']`).

The adapter names no part: `category_of` and `mpn_of` give None for every input and no URL is a product page (`product_url_patterns`
is empty), so a record that reaches the frontier by any route is held for a human, never filed. A naming rule, and a rule for which
URLs are product pages, rests on the publisher's own pages, and the terms forbid crawling NVIDIA's site and copying any part of it, so
no rule can be written or tested yet. The day the gate opens, saved excerpts of the module and developer-kit pages show what NVIDIA
prints (the compute schema needs `power_w_typ` and `mass_g`, a ground computer `power_w`), and the rules are written and tested on
them. The adapter's licence is unknown so that each host's row decides (`http.apply_rule` copies the row's licence onto a source the
adapter leaves unknown)."""
from __future__ import annotations

from collections.abc import Iterable

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

TERMS_URL = "https://www.nvidia.com/en-us/about-nvidia/terms-of-service/"
# the sitemap indexes the robots.txt files of the two hosts name (read 2026-11-07); developer.nvidia.com's file names both
SITEMAPS = ("https://www.nvidia.com/sitemap_index.xml", "https://developer.nvidia.com/sitemap_index.xml")


class NVIDIAAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """None for every input. Assumes nothing about NVIDIA's texts: none may be crawled, scraped or copied until the gate opens
        (GAT-014), so no rule can say which part a text names. Overrides the shared keyword guess (`base.guess_category`), which files a
        text under its first keyword and so would file a camera module as a camera."""
        return None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """None for every input, for the same reason: which of NVIDIA's keys (a part number on a page, a URL segment) names one part is
        unknown until the pages can be read. Overrides the shared default, which takes any SKU it is given."""
        return None


NVIDIA = register(NVIDIAAdapter(
    name="nvidia", hosts=("developer.nvidia.com", "nvidia.com"), publisher="NVIDIA", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER,
    platform="custom", licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(), brand="NVIDIA", status="placeholder",
    extra={"seed_when_permitted": SITEMAPS, "terms_url": TERMS_URL,
           "developer_terms": "not established: no page of developer.nvidia.com was read; the terms its pages link are read in a browser (GAT-014)"},
    note="terms prohibit automation on nvidia.com: Terms of Service (v. July 15, 2026, read 2026-11-07) section 3.2 (f) 'use any robot, spider, scraper, "
         "crawler, data mining tool, data gathering or extraction tool' and (a) 'modify the Site or use it for any commercial purpose'; section 3.1 "
         "licenses the materials 'for your personal, non-commercial internal use only unless specifically licensed to do otherwise by NVIDIA in writing'. "
         "developer.nvidia.com's terms not established (unknown); robots allow on both. No fetch until NVIDIA permits in writing or the owner records "
         "an override (GAT-014); no part is named until then."))

ADAPTERS = (NVIDIA,)
