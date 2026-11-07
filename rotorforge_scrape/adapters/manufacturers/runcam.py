"""RunCam (runcam.com): a Shopify store since June 2026 (www.runcam.com answers 301 to runcam.com). Discovery is `products.json`
(169 products on one page on 2026-11-07); product pages are `/products/<handle>`. Terms: none published, the privacy policy is
silent on automated access, robots.txt allows the product pages and `products.json` (register row read 2026-11-07). Licence: none
published, the only rights statement is the footer's '© 2026 RunCam', so the register row and this adapter both say unknown.

What a product page publishes: the cameras read (Phoenix 2 SP V3, Racer Nano 4) carry a two-column "Specs" table in their own
section (`<section id="specs">`, rows `<th scope="row">Weight</th><td>7.5g</td>`); the engine's HTML parser reads Weight (mass_g)
and Dimensions (dims) from it. `parse_specs` hands the parser that section only, so the store's mega-menu product cards and the
"Unit: mm" caption of the dimension drawing on the same page are never read as this product's facts. Three readings the engine's
normaliser does not make are taken from the same table: a camera's Signal System naming NTSC or PAL (the analog television
standards) gives `system` analog, filed as computed with the phrase in the notes; the Shutter row gives `shutter` when it names
rolling or global, filed as parsed_html (the printed word in the schema's vocabulary) with the row in the notes; the body width is
the dimensions' first two figures when they agree (a square face: 19x19x21 mm is 19 mm wide), filed as computed with a note. The
RunCam Link and WiFiLink2 pages carry no Specs table: the Link's specification is run-together text in the page's JSON-LD and meta
description ("... Dimensions 29x29x13 mm Net Weight 18.8 g"), which the engine's parsers do not read, and neither page names a video
system. A page without a Specs table, or whose table lacks a field the category's schema requires (a camera's or VTX's `system`), is
held with the reason, so promote never meets a record the schema refuses. Manual PDFs are linked on dl.runcam.cn, a host with no
register row (not read).

Category and MPN come from RunCam's own product data, in this order: the store's `customs-lens` tag names no part (lenses titled by
the camera they fit, 'FOV 140 Degree for RunCam Night Eagle series'); a title that names another maker and not RunCam names no part:
the store also sells DJI's own parts and parts made to fit them, whose maker its data does not state ('DJI O3 Air Unit Antenna',
DJI's name and DJI's description; 'Compatible DJI O3 Antenna', no maker named; both under Shopify's default vendor '我的商店'), and a
reseller's page is no source for another maker's part; the product type DIY is a camera (the WebCam Nano and the 'IPC 5MP 10X Optical
Zoom Lens Module'); a title word naming an accessory, a spare, merchandise or a warehouse duplicate ('Lens For Phoenix 2 SP V5',
'Case for RunCam Swift', 'RunCam Swift(German warehouse)') names no part; then ELRS receivers, antennas, the digital air units
(RunCam Link, WiFiLink, WiFiLink2: vtx; the WiFiLink-RX ground receiver names no part) and the FPV camera families (Phoenix, Robin,
Racer, Nano, Eagle, Swift, Owl, Split, Hybrid, SKYPLUS, PZ0420) or the product type 'FPV Camera'. Everything else names no part:
action, helmet and scope cameras have no role in a build. Every product named is RunCam's by RunCam's own data: its title names
RunCam, or the store's vendor field says 'Runcam' (the SkyGuy ELRS receivers, filed in RunCam's SKYGUY collection, and the IPC zoom
module). The MPN is RunCam's SKU (the first variant's, as on the page), else the handle without its 'runcam-' prefix."""
from __future__ import annotations

import re
from collections.abc import Iterable

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture
from rotorforge_engine.catalog.ingest.fetch import HELD_PREFIX, ingest_capture
from rotorforge_engine.catalog.ingest.html_tables import spec_pairs
from rotorforge_engine.catalog.ingest.normalise import canonical_key
from rotorforge_engine.schema.components import CATEGORY_MODEL, Category
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

SITE = "https://runcam.com/"
_SPECS_SECTION = re.compile(r"<section\b[^>]*\bid=[\"']specs[\"'][^>]*>.*?</section>", re.S | re.I)
_SPECS_TABLE = re.compile(r"<table\b[^>]*\bclass=[\"'][^\"']*runcam-detail-specs__table[^\"']*[\"'][^>]*>.*?</table>", re.S | re.I)
NO_SPECS_TABLE = ("the page carries no Specs table (section#specs); its description, where it has one, is run-together text in the page's "
                  "JSON-LD and meta tags, which the engine's parsers do not read")

# whole words in a title that make the product an accessory, a spare, merchandise or a stock-location duplicate of another product,
# whatever camera it also names (products.json of 2026-11-07)
NOT_A_PART = frozenset({
    "lens", "lenses", "hood", "cable", "cables", "wire", "cord", "case", "mount", "mounts", "bracket", "brackets", "clip", "rail", "adapter",
    "pcb", "pcbs", "board", "ring", "filter", "protector", "glass", "battery", "charger", "remote", "card", "strap", "pad", "bag", "banner",
    "flag", "airgate", "shirt", "kit", "set", "covers", "otg", "dvr", "tracker", "order", "replacement", "warehouse",
})
# the other makers RunCam's titles name (products.json of 2026-11-07: DJI's O3 and O4 air units, TBS's Unify Pro); a title naming one
# and not RunCam is another maker's part or one made to fit it, and RunCam's data does not name its maker
OTHER_MAKERS = frozenset({"dji", "tbs"})
# the FPV camera families of RunCam's titles; a title word starting with one names a camera ('Nano 4', 'Racer 3', 'PZ0420H')
CAMERA_FAMILIES = ("phoenix", "robin", "racer", "nano", "eagle", "swift", "owl", "split", "hybrid", "skyplus", "pz0420")
SIGNAL_SYSTEM_KEYS = frozenset({"signal system"})
_ANALOG_STANDARD = re.compile(r"\b(?:NTSC|PAL)\b", re.I)


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", text.lower()) if w]


def _key(k: str) -> str:
    return re.sub(r"\s+", " ", k.strip().lower().rstrip(":")).strip()


def specs_html(html: str) -> str | None:
    """The product's own Specs section (the table in it), or None when the page has none."""
    m = _SPECS_SECTION.search(html) or _SPECS_TABLE.search(html)
    return m.group(0) if m else None


def model_required(category: str) -> list[str]:
    """Spec fields the category's schema model requires (no default): a candidate without one is refused by `parse_component`."""
    model = CATEGORY_MODEL[Category(category)]
    return [n for n, f in model.model_fields.items() if f.is_required() and n not in ("id", "category", "brand", "mpn", "name")]


def camera_system(pairs: dict[str, str]) -> tuple[str, str] | None:
    """('analog', the row's key) when the table's Signal System names NTSC or PAL, the analog television standards; None otherwise."""
    for k, v in pairs.items():
        if _key(k) in SIGNAL_SYSTEM_KEYS and _ANALOG_STANDARD.search(v):
            return "analog", k
    return None


def shutter_of(pairs: dict[str, str]) -> tuple[str, str] | None:
    """('rolling' | 'global', the row's key) when the Shutter row names exactly one of the two; None otherwise."""
    for k, v in pairs.items():
        if _key(k) == "shutter":
            kinds = set(_words(v)) & {"rolling", "global"}
            if len(kinds) == 1:
                return kinds.pop(), k
    return None


def square_face_width(dims: dict | None) -> float | None:
    """A body's width when the dimensions' first two figures agree (19x19x21 mm: 19); None when they differ or are absent."""
    if not dims:
        return None
    l_mm, w_mm = dims.get("l_mm"), dims.get("w_mm")
    return w_mm if l_mm is not None and w_mm is not None and abs(l_mm - w_mm) < 1e-9 else None


class RunCamAdapter(SourceAdapter):
    def category_of(self, url: str | None = None, product_type: str | None = None, title: str | None = None, tags: Iterable[str] = ()) -> str | None:
        text = title or (url.rstrip("/").rsplit("/", 1)[-1].split("?")[0] if url else "")
        words = _words(text)
        ptype = (product_type or "").strip().lower()
        if "customs-lens" in {t.strip().lower() for t in tags}:
            return None  # a lens titled by the camera it fits
        if OTHER_MAKERS.intersection(words) and not any(w.startswith("runcam") for w in words):
            return None  # another maker's part ('DJI O3 Air Unit Antenna') or one made to fit it whose maker is not stated
        if ptype == "diy":
            return "camera"  # the WebCam Nano and the IPC zoom camera module
        if NOT_A_PART.intersection(words):
            return None
        if ptype == "elrs receiver" or ("receiver" in words and {"elrs", "expresslrs"} & set(words)):
            return "receiver"
        if "antenna" in words:
            return "antenna"
        if {"wifilink", "wifilink2"} & set(words) or ("link" in words and "air" in words and "unit" in words):
            return None if {"rx", "receiver"} & set(words) else "vtx"
        if any(w.startswith(f) for w in words for f in CAMERA_FAMILIES) or ptype == "fpv camera":
            return "camera"
        return None

    def mpn_of(self, title: str | None, sku: str | None = None, handle: str | None = None) -> str | None:
        if sku and sku.strip():
            return sku.strip().upper()
        if handle:
            slug = handle.rstrip("/").rsplit("/", 1)[-1].split("?")[0].lower()
            slug = slug.removeprefix("runcam-")
            if re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug):
                return slug.upper()
        return None

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """The product's Specs table through the engine's HTML parser, then the camera readings above. Assumes an HTML product page of
        RunCam's 2026 theme, whose table sits in `<section id="specs">` (no PDF is filed: the manuals' host has no register row). Held (a
        `held:` note) when there is no table or a field the category's schema requires is absent."""
        html = content.decode("utf-8", "replace")
        table = specs_html(html)
        rec = ingest_capture(cap, (table or "").encode("utf-8"), category, self.brand or self.publisher, mpn, self.publisher, self.publisher_class,
                             self.licence, name)
        if table is None:
            rec.notes.append(HELD_PREFIX + NO_SPECS_TABLE)
            return rec
        pairs = spec_pairs(table)
        if category == "camera":
            self._camera_readings(rec, pairs)
        missing = [f for f in model_required(category) if f not in rec.fields]
        if missing:
            rec.notes.append(f"{HELD_PREFIX}the Specs table prints no {', '.join(missing)}, which the {category} schema requires")
        return rec

    @staticmethod
    def _camera_readings(rec: CandidateRecord, pairs: dict[str, str]) -> None:
        """System, shutter and body width from the camera's Specs rows; a field the engine's parser already filled is left as it is."""
        system = camera_system(pairs)
        if system and "system" not in rec.fields:
            value, key = system
            rec.fields["system"] = value
            rec.field_derivation["system"] = Derivation.COMPUTED
            rec.notes.append(f"system '{value}' from '{key}: {pairs[key]}' (NTSC and PAL are the analog television standards)")
            rec.unmapped.pop(key, None)
        shutter = shutter_of(pairs)
        if shutter and "shutter" not in rec.fields:
            value, key = shutter
            rec.fields["shutter"] = value
            rec.field_derivation["shutter"] = Derivation.PARSED_HTML  # the printed word, in the schema's vocabulary
            rec.notes.append(f"shutter '{value}' from '{key}: {pairs[key]}'")
            rec.unmapped.pop(key, None)
        width = square_face_width(rec.fields.get("dims"))
        if width is not None and "body_width_mm" not in rec.fields:
            row = next((k for k in pairs if canonical_key(k, "camera") == "dims"), None)  # the row the parser read `dims` from
            printed = f"'{row}: {pairs[row]}'" if row else "the dimensions"
            rec.fields["body_width_mm"] = width
            rec.field_derivation["body_width_mm"] = Derivation.COMPUTED
            rec.notes.append(f"body_width_mm {width:g} from {printed} (the first two figures agree: a square face)")


RUNCAM = register(RunCamAdapter(
    name="runcam", hosts=("runcam.com",), publisher="RunCam", kind="manufacturer", publisher_class=PublisherClass.MANUFACTURER, platform="shopify",
    licence=Licence.UNKNOWN, route=AccessRoute.STRUCTURED, seeds=(SITE + "products.json",),
    product_url_patterns=(r"(?<![\w.])(?:www\.)?runcam\.com/products/[^/?#\s]+",), brand="RunCam", status="built",
    extra={"specs_section": "section#specs", "manual_host": "dl.runcam.cn (no register row; not read)"},
    note="Shopify store; terms: none published (/policies/terms-of-service 404, the footer lists only the privacy policy, which is silent on "
         "automated access), no licence published (footer '© 2026 RunCam' only: licence unknown), robots allow (register 2026-11-07). Pages "
         "with a Specs table: the parser reads mass_g and dims, the adapter reads system analog from 'Signal System: NTSC / PAL' (computed), "
         "shutter (parsed_html) and the body width of a square face (computed), each with the printed row in the notes. A title naming "
         "another maker (DJI, TBS) and not RunCam names no part. The RunCam Link and WiFiLink2 pages have no Specs table and name no video "
         "system: held, so RunCam fills no VTX"))
