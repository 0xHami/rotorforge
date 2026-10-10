"""SunnySky (SCR-014): two publishers of the same brand. The manufacturer's site rcsunnysky.com serves plain HTTP only (HTTPS refused, bare
host without DNS), so its terms could not be read on 2026-10-10 (unknown); www.rcsunnysky.com's robots.txt disallows everything, the
English host en.rcsunnysky.com (per-KV spec tables and test reports at /<series>/<id>.html) allows product pages. The US arm's
Shopify store sunnyskyusa.com publishes terms whose §12(i) prohibits spidering, crawling and scraping. Placeholder, no seeds, until the
owner reads the manufacturer's terms in a browser (and decides on a robots_override for www) or obtains permission for the US store."""
from __future__ import annotations

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

SUNNYSKY = register(SourceAdapter(
    name="sunnysky", hosts=("rcsunnysky.com", "sunnyskyusa.com"), publisher="SunnySky", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(),
    product_url_patterns=(r"en\.rcsunnysky\.com/[a-z0-9-]+/\d+\.html$", r"sunnyskyusa\.com/(?:collections/[a-z0-9-]+/)?products/[a-z0-9-]+$"), brand="SunnySky",
    mpn_pattern=r"\b([XVMREA]\d{4}(?:[- ]?(?:III|II|IV|V\d?|S|R|L|HV))?)(?=[^A-Za-z0-9]|$)",  # X2216-III, X3108S, V2806, x5230-v3; '_' may follow (page titles)
    status="placeholder", extra={"platform_detail": "rcsunnysky.com custom (HTTP only); sunnyskyusa.com shopify"},
    note="terms unknown on the manufacturer's site (HTTPS refused, read in a browser needed; www robots disallows /, en. allows product pages) and prohibit on the "
         "US store (Shopify template §12(i) 'spider, crawl, or scrape', read 2026-10-10); no fetch"))

ADAPTERS = (SUNNYSKY,)
