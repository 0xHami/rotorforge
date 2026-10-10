"""Hobbywing (SCR-013): www.hobbywing.com is a custom CMS (product pages /products/<slug>, category pages /products?id=<n>, no sitemap, no
platform JSON; datasheets and manuals are PDFs per SOURCES.md). The site publishes no terms of use, but the website statement on
/about/legal_counsel (关于好盈科技股份网站的声明 §3) forbids, without Hobbywing's prior written permission, copying, distributing,
transmitting, loading onto other servers, storing in an information retrieval system or any commercial use of the site's content
(personal non-commercial download/print excepted). No automation clause; a parts catalogue is a retrieval system for a commercial
product, so the register row says prohibits_automation until the owner obtains written permission. robots.txt allows /products/.
Placeholder, no seeds."""
from __future__ import annotations

from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

HOBBYWING = register(SourceAdapter(
    name="hobbywing", hosts=("hobbywing.com",), publisher="Hobbywing", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=(), product_url_patterns=(r"hobbywing\.com/products/[a-z0-9_-]+$",), brand="Hobbywing",
    mpn_pattern=r"\b((?:XRotor|X-?Rotor|Platinum|FlyFun|Skywalker|SeaKing|Xerun|QuicRun|EzRun)[- ]?(?:Pro[- ]?)?[A-Z0-9][A-Z0-9.-]*)\b",
    status="placeholder",
    note="terms prohibit: the website statement (/about/legal_counsel §3) forbids copying or storing site content in a retrieval system or using it commercially without "
         "written permission (read 2026-10-10); owner e-mail for permission before any fetch; robots allowed"))

ADAPTERS = (HOBBYWING,)
