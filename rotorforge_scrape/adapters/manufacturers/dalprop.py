"""DALPROP (SCR-013, batch B): placeholder. dalprop.com, the brand's former domain (product pages were `/<slug>-g-<n>.html`),
answered with a 302 to a HugeDomains domain-sale page on 2026-10-10; dalprops.com, the other domain once associated with
the brand, does not resolve; search finds resellers only. There is no official site to read terms from, so nothing is
fetched. DALPROP names props by size code (TJ5045, T5045BN, T5146.5, 7040): that code is the MPN."""
from __future__ import annotations

import re

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, url_handle

SIZE_CODE = re.compile(r"(?<![a-z0-9])([TFJ]{0,2}\d{4}(?:\.\d)?(?:C|BN|V2)?)(?![a-z0-9])", re.I)  # TJ5045, T5045BN, T5146.5, 7040


class DalpropAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        return "propeller"

    def mpn_of(self, title, sku=None, handle=None):
        for text in (title, url_handle(handle)):  # the handle never carries its query or fragment (SCR-047)
            if text:
                m = SIZE_CODE.search(text.rsplit("/", 1)[-1].replace("-", " "))
                if m:
                    return m.group(1).upper()
        return sku or None


DALPROP = register(DalpropAdapter(
    name="dalprop", hosts=("dalprop.com",), publisher="DALPROP", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(r"dalprop\.com/[A-Za-z0-9-]+-g-\d+\.html$",), brand="DALPROP",
    status="placeholder", note="no official site: dalprop.com is parked (302 to a HugeDomains sale page, 2026-10-10), dalprops.com does not resolve; "
                               "terms unknown, nothing to fetch. The owner may know the current domain."))
