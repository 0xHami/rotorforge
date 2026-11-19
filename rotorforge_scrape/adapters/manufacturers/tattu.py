"""Tattu / Gens ace / Grepow (SCR-013, batch B): placeholder covering both publisher hosts.

genstattu.com is Grepow's BigCommerce store for Tattu and Gens ace packs (product pages `/<slug>/` or `/<slug>.html`, the
capacity in the slug). Its terms are silent and robots allow the product paths, but on 2026-10-10 the one product page
fetched over HTTP came back as a CAPTCHA page (the block detector stopped the host; nothing was retried). The route is
therefore the browser (UC, SCR-005) or the owner's decision, not HTTP: no seeds until then.

grepow.com is the corporate site (series pages under /uav-battery/, /fpv-battery/, /semi-solid-state-battery/ with
spec tables). Its Terms of Service license the site 'only for the purpose of shopping and not for any commercial use'
and forbid reproducing or distributing its information: `prohibits_automation` in the register, no fetch until Grepow
permits or the owner records an override. Pack titles carry no part number (the page's item number is not in the slug),
so `mpn_of` returns the SKU when a parser hands one over, else None (held for a human)."""
from __future__ import annotations

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter


class TattuAdapter(SourceAdapter):
    def category_of(self, url=None, product_type=None, title=None, tags=()):
        blob = " ".join(t for t in (product_type, title, self.url_text(url)) if t).lower()  # never the host (SCR-052)
        if "charger" in blob or "imars" in blob:
            return "charger"
        if any(k in blob for k in ("mah", "lipo", "battery", "li-ion", "lihv", "semi-solid")):
            return "battery"
        return super().category_of(url, product_type, title, tags)


TATTU = register(TattuAdapter(
    name="tattu", hosts=("genstattu.com", "grepow.com"), publisher="Grepow (Tattu / Gens ace)", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER,
    platform="custom", licence=Licence.UNKNOWN, route=AccessRoute.BROWSER, seeds=(),
    product_url_patterns=(r"genstattu\.com/(?:tattu|gens-?ace)-[a-z0-9-]*\d+mah[a-z0-9-]*(?:/|\.html)$", r"grepow\.com/(?:uav|fpv|semi-solid-state)-battery/[a-z0-9-]+\.html$"),
    brand="Tattu", status="placeholder",
    note="needs browser: genstattu.com (BigCommerce; terms silent, robots allow) answered the HTTP fetch of a product page with a CAPTCHA page on 2026-10-10 — "
         "stopped, not retried; grepow.com terms prohibit automation ('only for the purpose of shopping and not for any commercial use') — no fetch."))
