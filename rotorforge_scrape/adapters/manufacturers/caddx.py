"""Caddx and Walksnail (SCR-013 pattern): placeholder. caddxfpv.com (the bare host answers 301 to www.caddxfpv.com) is the Shopify
store of CaddxFPV, the maker of the Caddx analog cameras and the Walksnail digital video system (Avatar, Moonlight and Ascent
cameras, VTX modules and goggles). Its Terms of Service (/pages/terms-of-service, read 2026-11-07) are the Shopify template:
SECTION 12 prohibits using 'the site or its content' '(i) to spam, phish, pharm, pretext, spider, crawl, or scrape' and SECTION 2
forbids reproducing or copying 'any portion of the Service' 'without express written permission by us': `prohibits_automation` in
the register, the same gate as the Holybro store, Diatone and SunnySky USA (docs/SOURCES.md GAT-014). robots.txt is the 2026
Shopify storefront file and allows the product pages and /products.json. No seeds, no fetch until Caddx permits in writing or the
owner records an override; then discovery is `products.json` (the seed in `extra`) like KDE Direct and CNHL.

What the product pages print was not read: no product page was fetched. The naming rules below were written against the 141
products the home-page menu listed on 2026-11-07 (45 named, 96 held, each as named by hand; the capture stays in the raw store)
and are tested on 45 of their titles and handles: category from the title (then the handle, then the product type); kits (camera
and VTX on one page), complete aircraft, video receivers, the repeater, gimbals, GoFilm, spares, cables, accessories, merchandise
and another maker's propellers (HQProp) held; the brand from the publisher's product line (Walksnail when the title or handle names
Walksnail or Avatar, Caddx otherwise); the MPN from the variant SKU, else the handle, else the title, without the brand words and
the 'only' the store adds to single-item listings."""
from __future__ import annotations

import re
from collections.abc import Iterable

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import ingest_capture
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter, url_path

# words that make an item something other than one catalogue part, whatever part word it also carries (from the menu of 2026-11-07)
NOT_A_PART = frozenset({
    "kit", "kits", "toolkit",  # a camera and a VTX on one page; a tool set
    "drone", "drones", "whoop", "whoops", "rtf", "bnf", "pnp",  # complete aircraft and power kits
    "gimbal", "gimbals", "gm1", "gm2", "gm3", "gofilm", "repeater", "vrx",  # no catalogue category: gimbals, the GoFilm, range repeaters, video receivers
    "cable", "cables", "cord", "foam", "bag", "case", "canopy", "hook", "lens", "lenses", "filter", "filters", "fan", "bracket", "adapter",
    "cover", "parts", "replacement", "spare", "spares", "accessories", "accessory", "guards", "guard", "storage", "splitter", "joystick",
    "extension", "upgrade",  # spares and accessories
    "logo", "sticker", "keychain", "hoodie", "sweatshirt", "tee", "cap", "strap",  # merchandise
    "payment", "payments",  # the store's payment page sits under /products/
})
OTHER_MAKERS = frozenset({"hqprop", "hq"})  # propellers HQProp makes, sold here: HQProp's own adapter is their source, not a resale page
GROUND_SIDE = frozenset({"goggles", "goggle", "vrx", "repeater"})  # an antenna for these is ground gear, not an aircraft part
WALKSNAIL_WORDS = frozenset({"walksnail", "avatar"})
BRAND_TOKENS = frozenset({"walksnail", "caddxfpv", "caddx", "cadx", "only"})  # left out of the MPN: brand words and the store's 'only'
PRODUCT_PATH = re.compile(r"/products/([a-z0-9_-]+)/?$", re.I)


def words(text: str | None) -> list[str]:
    """Lower-case words of a title or handle ('Walksnail Avatar HD Goggles X Only', 'cadx-caddxf4_aio_elrs' → …, 'f4', 'aio', 'elrs')."""
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def handle_of(url_or_handle: str | None) -> str | None:
    """'https://www.caddxfpv.com/products/walksnail-moonlight-vtx?variant=1' → 'walksnail-moonlight-vtx'; a bare handle stays itself.
    The query and the fragment are never part of it, of a URL, a path or a bare handle ('walksnail-moonlight-vtx?variant=1', SCR-047)."""
    if not url_or_handle:
        return None
    path = url_path(url_or_handle.strip())
    if "/" not in path:
        return path.lower() or None
    m = PRODUCT_PATH.search(path)
    return m.group(1).lower() if m else None


def classify(text: str | None) -> tuple[str, str | None]:
    """('part', category) | ('held', None) | ('none', None) for one title, handle or product type. Words after 'for' name what the
    item fits, not the item: 'Polar Antenna for Vista' is an antenna, 'Bag for … Goggles X' a bag."""
    w = words(text)
    if not w:
        return "none", None
    head = w[: w.index("for")] if "for" in w else w
    # 'Dual Antennas' / 'Single Antenna' name a variant of a VTX or kit ('Avatar HD VTX V2 Module (Dual Antennas Version)'), not an antenna
    hs = {t for i, t in enumerate(head) if not (t in ("antenna", "antennas") and i and head[i - 1] in ("dual", "single"))}
    if hs & NOT_A_PART or hs & OTHER_MAKERS or any(a == "beta" and b == "test" for a, b in zip(head, head[1:])):
        return "held", None
    if hs & {"charger", "chargers"}:
        return "part", "charger"
    if hs & {"antenna", "antennas"}:
        return ("held", None) if set(w) & GROUND_SIDE else ("part", "antenna")
    if hs & {"goggles", "goggle"}:
        return ("held", None) if "battery" in hs else ("part", "goggles")
    if hs & {"camera", "cameras"}:
        return "part", "camera"
    if "vtx" in hs or ("module" in hs and "avatar" in hs):  # Walksnail names the VTX alone a 'Module' ('Avatar HD VTX V2 Module')
        return "part", "vtx"
    if "gps" in hs:
        return "part", "gps"
    if "aio" in hs:
        return "part", "stack"
    if any(a == "flight" and b == "controller" for a, b in zip(head, head[1:])):
        return "part", "flight_controller"
    if hs & {"motor", "motors"}:
        return "part", "motor"
    if hs & {"propeller", "propellers", "prop", "props"}:
        return "part", "propeller"
    if hs & {"battery", "batteries", "lipo"}:
        return "part", "battery"
    if "frame" in hs:
        return "part", "frame"
    return "none", None


class CaddxAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        """The title decides when it names a part or holds the item; else the handle in the URL; else the product type. No keyword
        guess beyond these words: an item none of them names is held for a human."""
        for text in (title, handle_of(url), product_type):
            verdict, category = classify(text)
            if verdict == "part":
                return category
            if verdict == "held":
                return None
        return None

    def brand_of(self, title: str | None = None, handle: str | None = None) -> str:
        """Walksnail for the Walksnail product lines (the title or handle names Walksnail or Avatar), else Caddx, the store's owner."""
        return "Walksnail" if WALKSNAIL_WORDS & set(words(title) + words(handle_of(handle))) else "Caddx"

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        """The variant SKU (the publisher's code) when there is one; else the handle, else the title, without the brand words and
        'only' ('walksnail-avatar-hd-goggles-x-only' → AVATAR-HD-GOGGLES-X); None when nothing is left."""
        if sku and sku.strip():
            return sku.strip().upper()
        h = handle_of(handle)
        tokens = [t for t in h.split("-") if t and t not in BRAND_TOKENS] if h else [t for t in words(title) if t not in BRAND_TOKENS]
        return "-".join(tokens).upper() or None

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """The engine's parsers on the page; the brand is the product line's (brand_of on the title, else the page's handle)."""
        return ingest_capture(cap, content, category, self.brand_of(name, cap.url), mpn, self.publisher, self.publisher_class, self.licence, name)


CADDX = register(CaddxAdapter(
    name="caddx", hosts=("caddxfpv.com",), publisher="CaddxFPV (Caddx and Walksnail)", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER,
    platform="shopify", licence=Licence.UNKNOWN, route=AccessRoute.STRUCTURED, seeds=(),
    product_url_patterns=(r"caddxfpv\.com/(?:collections/[a-z0-9-]+/)?products/[a-z0-9_-]+/?$",), brand="Caddx", status="placeholder",
    extra={"seed_when_built": "https://www.caddxfpv.com/products.json", "terms": "https://www.caddxfpv.com/pages/terms-of-service",
           "contact": "service@caddxfpv.com (Terms of Service, SECTION 20)"},
    note="terms prohibit automation: Shopify template SECTION 12 (i) 'spider, crawl, or scrape' and SECTION 2 'without express written permission by us' "
         "(Terms of Service, read 2026-11-07); robots allow. No fetch until Caddx permits in writing or the owner records an override (GAT-014)."))

ADAPTERS = (CADDX,)
