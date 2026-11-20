"""Adapters and the registry (SCR-012..016, SCR-022..024): every built adapter's hosts are permitted by the register, every
gated store is refused by it, KDE and APC classify and name parts, the Shopify store path yields listing candidates."""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

import pytest

from rotorforge_engine.catalog.ingest.base import RawCapture
from rotorforge_engine.schema.provenance import Licence, Terms
from rotorforge_scrape.access import AccessDenied, Register
from rotorforge_scrape.adapters import REGISTRY, adapter_for_url, adapters, adapters_for_host, host_class_of
from rotorforge_scrape.adapters.base import guess_category, host_key
from rotorforge_scrape.adapters.manufacturers.apc import APC
from rotorforge_scrape.adapters.manufacturers.kde import KDE
from rotorforge_scrape.adapters.stores import KDE_STORE
from rotorforge_scrape.gated import REGISTRY as GATED
from rotorforge_scrape.gated import GatedSource
from rotorforge_scrape.platforms import shopify_products
from rotorforge_scrape.settings import REPO_ROOT

from .fakes import fixture_bytes, fixture_text

KDE_PRODUCT = "https://www.kdedirect.com/products/kde6213xf-108"
# SCR-048: a row reads commercial_ok only when its terms do not prohibit automation and the publisher's own saved page grants
# commercial use. The check reads no word for or against a grant. GRANT_EVIDENCE is a closed table with one entry per row that reads
# commercial_ok (SavedGrant): the passage the note quotes, the committed excerpt of a capture of the row's own host that holds it (its
# fixtures README line names the capture), and the note as it was read with them. A passage is a grant only when it reads whole as a
# licence link (LICENCE_LINK): the attributes of an HTML link whose rel is "license", which by the HTML standard names the licence of
# the page's main content, then at most the badge image's alt text, "Creative Commons License" or the licence's own name. The link
# names one of PUBLIC_LICENCES by its own URL, each a standing grant to anyone of commercial use and adaptation that waits on no one;
# its own terms (crediting the author, sharing adaptations alike) are the user's to keep. In the excerpt the passage is a licence
# link as written, outside any comment (rel and href side by side; with a badge, they close the start tag and the image follows at
# once, nothing between), and every licence link
# of the page says nothing but its licence (carries_its_licence_alone: attributes that carry no text, holding nothing, the badge or
# the licence's name) and names the same licence. Anything else leaves the grant in doubt and the answer is no grant, with the
# passage quoted (GrantVerdict.why): a row the table lacks, a note other than the one read, a passage the note or the excerpt does
# not hold, an excerpt of another host, a link that stands beside other words than those read with it (SavedGrant.beside, which the
# note quotes), any other wording.
QUOTED = re.compile(r"(?:^|(?<=[\s(\[]))'(?=\S)(?P<s>.+?)(?<=\S)'(?=$|[\s)\].,;:!?])|‘(?P<c>[^’]+)’")
LICENCE_LINK = re.compile(r'rel="license" href="(?P<url>[^"<>]+)"(?:><img alt="(?P<alt>[^"<>]+)")?')
BADGE = "Creative Commons License"  # the alt text of the badge Creative Commons' licence chooser gives
PUBLIC_LICENCES: dict[str, str] = {
    f"{scheme}://creativecommons.org/{path}/{version}/": f"{name} {version}"
    for scheme in ("https", "http")
    for path, name, versions in (("licenses/by", "CC BY", ("1.0", "2.0", "2.5", "3.0", "4.0")),
                                 ("licenses/by-sa", "CC BY-SA", ("1.0", "2.0", "2.5", "3.0", "4.0")),
                                 ("publicdomain/zero", "CC0", ("1.0",)))
    for version in versions}
FIXTURES = Path("tests_scrape") / "fixtures"


@dataclass(frozen=True)
class SavedGrant:
    """A row's grant on record: the passage its note quotes, the committed excerpt (a path under tests_scrape/fixtures/<host>/) of a
    capture of the row's own host that holds it, the note as it was read with them, and what the licence link's parent element holds
    besides the link, as read (the note quotes it when it holds anything)."""
    passage: str
    excerpt: str
    note: str
    beside: str = ""


@dataclass(frozen=True)
class GrantVerdict:
    """The grant check's answer for one row: granted or not, the passage read (the saved grant, else the first passage the note
    quotes, None when it quotes none), and why, quoting the passage."""
    granted: bool
    passage: str | None
    why: str


GRANT_EVIDENCE: dict[str, SavedGrant] = {
    "ardupilot.org": SavedGrant(
        passage='rel="license" href="https://creativecommons.org/licenses/by-sa/3.0/"><img alt="Creative Commons License"',
        excerpt="tests_scrape/fixtures/ardupilot.org/common-holybro-pixhawk6C_excerpt.html",
        note=("Open documentation; every page's footer links its licence: 'rel=\"license\" href=\"https://creativecommons.org/licenses/by-sa/3.0/\">"
              "<img alt=\"Creative Commons License\"' (CC BY-SA 3.0) beside '© Copyright 2024, ArduPilot Dev Team.' (174 saved pages, read 2026-10-10 "
              "and 2026-11-07; the board page's footer kept in tests_scrape/fixtures/ardupilot.org/common-holybro-pixhawk6C_excerpt.html); robots.txt "
              "allows everything."),
        beside="© Copyright 2024, ArduPilot Dev Team."),
}


LINK_ATTRIBUTES = {"rel", "href", "style", "class", "id", "target"}  # what a licence link's start tag may carry: no text
BADGE_ATTRIBUTES = {"alt", "src", "style", "class", "id", "width", "height", "border"}  # what the badge's image tag may carry beside its alt


@dataclass(frozen=True)
class _Tag:
    """A start tag as written in a page: its element, its attributes in order and its text."""
    element: str
    attrs: tuple[tuple[str, str | None], ...]
    text: str

    def attr(self, name: str) -> str | None:
        """The first `name` attribute's value, as a browser reads a repeated attribute."""
        return next((v for k, v in self.attrs if k == name), None)

    def names(self) -> list[str]:
        return [k for k, _ in self.attrs]


VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}  # elements without an end tag


@dataclass
class _Link:
    """A licence link as written: its start tag; for an a element what it holds up to its end tag, in order (start tags, and text,
    a comment, a declaration or an end tag as its text); `badge` when the first thing it holds is an image whose start tag begins
    where the link's start tag ends, nothing at all between; and what its parent element holds besides the link (`beside`: tags
    and text as written, entities read, whitespace read as one space)."""
    start: _Tag
    held: list[_Tag | str] = field(default_factory=list)
    badge: _Tag | None = None
    around: list[str] = field(default_factory=list)

    @property
    def beside(self) -> str:
        return flat("".join(self.around))


class _LicenceLinks(HTMLParser):
    """The licence links of a page: each start tag whose rel (its first rel attribute) names "license". A tag inside a comment, a
    script or a style is none. Each open element keeps what it holds outside a licence link, so a link's parent tells what stands
    beside it; the page itself is the outermost element; an end tag closes the elements opened after its own, and an element left
    open holds the rest of the page."""

    def __init__(self, page: str) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[_Link] = []
        self._lines = [0] + [i + 1 for i, c in enumerate(page) if c == "\n"]
        self._open: _Link | None = None
        self._end = 0
        self._stack: list[tuple[str, list[str]]] = [("#document", [])]  # never closed: no end tag names it
        self.feed(page)
        self.close()

    def _at(self) -> int:
        line, column = self.getpos()
        return self._lines[line - 1] + column

    def _note(self, text: str) -> None:
        """Something written outside any licence link: in a link, its link holds it; else every open element does."""
        if self._open is not None:
            self._open.held.append(text)
        else:
            for _tag, held in self._stack:
                held.append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        this = _Tag(tag, tuple(attrs), self.get_starttag_text() or "")
        licence = "license" in (this.attr("rel") or "").lower().split()
        if self._open is not None:
            if tag == "img" and not self._open.held and self._at() == self._end:
                self._open.badge = this
            self._open.held.append(this)
            if licence:
                self.links.append(_Link(this))
            return
        if licence:
            link = _Link(this, around=self._stack[-1][1])
            self.links.append(link)
            if tag == "a":
                self._open, self._end = link, self._at() + len(this.text)
                return
        else:
            self._note(this.text)
        if tag not in VOID:
            self._stack.append((tag, []))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)  # a void element written '<img ... />' holds nothing and closes nothing

    def handle_endtag(self, tag: str) -> None:
        if self._open is not None:
            if tag == "a":
                self._open = None
            else:
                self._open.held.append(f"</{tag}>")
            return
        if any(open_tag == tag for open_tag, _ in self._stack):
            while self._stack.pop()[0] != tag:
                pass
        self._note(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        self._note(data)

    def handle_comment(self, data: str) -> None:
        self._note(f"<!--{data}-->")

    def handle_decl(self, decl: str) -> None:
        self._note(f"<!{decl}>")

    def unknown_decl(self, data: str) -> None:
        self._note(f"<![{data}]>")

    def handle_pi(self, data: str) -> None:
        self._note(f"<?{data}>")


def carries_its_licence_alone(link: _Link) -> bool:
    """Whether a licence link says nothing but its licence: an a or link element whose attributes are rel, href and attributes that
    carry no text (LINK_ATTRIBUTES), none twice, holding nothing, the badge image alone (its alt the badge's text or the licence's
    name, its other attributes carrying no text) or the licence's name or the badge's text as its text."""
    names = link.start.names()
    if link.start.element not in ("a", "link") or not set(names) <= LINK_ATTRIBUTES or len(names) != len(set(names)):
        return False
    licence = PUBLIC_LICENCES.get(link.start.attr("href") or "")
    tags = [h for h in link.held if isinstance(h, _Tag)]
    if flat("".join(h for h in link.held if isinstance(h, str))) not in ("", BADGE, licence):
        return False
    if not tags:
        return True
    badge = tags[0]
    badge_names = badge.names()
    return (len(tags) == 1 and badge.element == "img" and set(badge_names) <= BADGE_ATTRIBUTES and len(badge_names) == len(set(badge_names))
            and badge.attr("alt") in (BADGE, licence))


def holds_the_passage(link: _Link, url: str, alt: str | None) -> bool:
    """Whether the licence link stands in the page as the passage quotes it: its start tag holds rel "license" and href `url` side by
    side; with `alt`, they close the start tag and the badge's image follows at once, opening with that alt."""
    part, text = f'rel="license" href="{url}"', flat(link.start.text)
    if alt is None:
        return f" {part}" in text
    return text.endswith(f" {part}>") and link.badge is not None and flat(link.badge.text).startswith(f'<img alt="{alt}"')


def quoted_passages(note: str | None) -> list[str]:
    """The passages a note quotes in single quotes (an apostrophe inside or after a word opens none) or in curly ones."""
    return [q.group("s") or q.group("c") for q in QUOTED.finditer(note or "")]


def flat(text: str) -> str:
    """`text` with every run of whitespace read as one space."""
    return " ".join(text.split())


def grant_verdict(host: str, note: str | None, evidence: Mapping[str, SavedGrant] = GRANT_EVIDENCE, root: Path = REPO_ROOT) -> GrantVerdict:
    """Whether the row of `host` with `note` holds a grant (the comment above). Assumes `root` holds tests_scrape/fixtures with its
    README; no word of the note is read but the passage it quotes."""
    text = note or ""
    saved = evidence.get(host)
    if saved is None:
        offered = next(iter(quoted_passages(text)), None)
        return GrantVerdict(False, offered, f"{host}: no saved grant is on record (GRANT_EVIDENCE)"
                            + (f"; the note quotes '{offered}'" if offered else "; the note quotes no passage"))
    passage = saved.passage

    def doubt(why: str) -> GrantVerdict:
        return GrantVerdict(False, passage, f"{host}: '{passage}' is no grant: {why}")

    if text != saved.note:
        return doubt("the note is not the one read with the saved grant; read the grant again and record the note in GRANT_EVIDENCE")
    if f"'{passage}'" not in text or (saved.beside and f"'{saved.beside}'" not in text):
        return doubt("the note does not quote it" + (f" and what stands beside it, '{saved.beside}'" if saved.beside else ""))
    path = Path(saved.excerpt)
    parts = path.parts
    if path.is_absolute() or parts[:2] != FIXTURES.parts or len(parts) != 4 or parts[2] not in (host, f"www.{host}") or ".." in parts:
        return doubt(f"{saved.excerpt} is not an excerpt of a capture of {host}'s own pages under {FIXTURES}/{host}/")
    excerpt = root / path
    if excerpt.is_symlink() or not excerpt.is_file():
        return doubt(f"{saved.excerpt} is not a committed file")
    readme = root / FIXTURES / "README.md"
    if not readme.is_file() or f"`{parts[2]}/{parts[3]}`" not in readme.read_text("utf-8"):
        return doubt(f"no line of {FIXTURES}/README.md names {parts[2]}/{parts[3]} and its capture")
    m = LICENCE_LINK.fullmatch(passage)
    if m is None:
        return doubt('it is not the attributes of a link whose rel is "license", with the badge\'s alt text at most')
    url, alt = m.group("url"), m.group("alt")
    name = PUBLIC_LICENCES.get(url)
    if name is None:
        return doubt(f"{url} is not the URL of a public licence that grants commercial use and adaptation (PUBLIC_LICENCES)")
    if alt is not None and alt not in (BADGE, name):
        return doubt(f"the badge text '{alt}' is neither '{BADGE}' nor '{name}'")
    links = _LicenceLinks(excerpt.read_text("utf-8", "replace")).links
    if not links:
        return doubt(f"{saved.excerpt} holds it in no licence link: the page has none")
    extra = next((link for link in links if not carries_its_licence_alone(link)), None)
    if extra is not None:
        return doubt(f"a licence link of {saved.excerpt} says more than its licence: '{flat(extra.start.text)}'")
    named = {link.start.attr("href") for link in links}
    if named != {url}:
        return doubt(f"the licence links of {saved.excerpt} name {sorted(str(h) for h in named)}, not {url} alone")
    holding = [link for link in links if holds_the_passage(link, url, alt)]
    if not holding:
        return doubt(f"{saved.excerpt} holds it in no licence link as written (rel and href side by side; with a badge, closing the start tag and the image at once)")
    if not any(link.beside == saved.beside for link in holding):
        return doubt(f"the link stands beside '{holding[0].beside}', not what was read with it, '{saved.beside}'")
    return GrantVerdict(True, passage, f"{host}: '{passage}' links {name}, in {saved.excerpt}")


def ungranted_commercial_rows(reg: Register, evidence: Mapping[str, SavedGrant] = GRANT_EVIDENCE, root: Path = REPO_ROOT) -> list[str]:
    """The hosts whose row reads commercial_ok while its terms prohibit automation or the grant check finds no grant: each reads
    unknown."""
    return sorted(h for h, r in reg.rules.items() if r.licence is Licence.COMMERCIAL_OK
                  and (r.terms is Terms.PROHIBITS_AUTOMATION or not grant_verdict(h, r.note, evidence, root).granted))


def gated_licence_mismatches(reg: Register, sources: Iterable[GatedSource] = GATED) -> list[str]:
    """The gated sources whose declared licence is not the licence of their own register row (`register_host`), or not unknown when
    they name no row (their records take the row of the page they come from)."""
    out: list[str] = []
    for g in sources:
        row = reg.rule_for_host(g.register_host) if g.register_host else None
        if Licence(g.licence) is not (row.licence if row else Licence.UNKNOWN):
            out.append(g.key)
    return out


def test_registry_is_consistent_with_the_access_register():
    reg = Register()
    assert len(REGISTRY) >= 13 and {"kde", "apc", "kde_store", "ardupilot_hw", "px4_hw", "betaflight_targets", "ecalc", "mqtb"} <= set(REGISTRY)
    for a in adapters(status="built"):
        for host in a.hosts + a.file_hosts:
            assert reg.rule_for_host(host) is not None, f"{a.name}: {host} has no register row"
            if a.seeds:
                reg.check(f"https://{host}/")  # a built adapter with seeds is one the register permits
    for a in adapters(kind="store", status="gated"):
        assert a.seeds == (), f"{a.name} is gated but has seeds"
        with pytest.raises(AccessDenied):
            reg.check(f"https://www.{a.hosts[0]}/products.json")
    for a in adapters(status="gated"):
        assert a.seeds == ()
    assert all(a.describe()["kind"] in ("manufacturer", "store", "database") for a in REGISTRY.values())
    assert ungranted_commercial_rows(reg) == [], "a commercial_ok row quotes the publisher's grant in its note and its terms do not prohibit automation, else it reads unknown (SCR-048)"
    for a in REGISTRY.values():  # an adapter that declares a licence declares the row licence of its first host, where its records come from
        if a.licence is not Licence.UNKNOWN:
            row = reg.rule_for_host(a.hosts[0])
            assert row is not None and row.licence is a.licence, f"{a.name} declares {a.licence.value}; the {a.hosts[0]} row reads {row.licence.value if row else None}"
    assert gated_licence_mismatches(reg) == [], "a gated source declares its own row's licence, or unknown when it names no row"


def test_lookups_by_host_url_and_pacing_class():
    assert {a.name for a in adapters_for_host("www.kdedirect.com")} == {"kde", "kde_store"}
    assert adapter_for_url(KDE_PRODUCT, kind="manufacturer").name == "kde" and adapter_for_url(KDE_PRODUCT, kind="store").name == "kde_store"
    assert adapter_for_url("https://cdn.shopify.com/s/files/1/0496/8205/files/KDE6213-108kV.pdf").name in {"kde", "emax"}  # a CDN shared by publishers: the linking page names the publisher
    assert adapter_for_url("https://nowhere.example/x") is None
    assert host_class_of("www.kdedirect.com") == "store" and host_class_of("www.apcprop.com") == "manufacturer" and host_class_of("miniquadtestbench.com") == "database"
    assert host_class_of("unknown.example") == "manufacturer"
    assert host_key("https://WWW.KDEDirect.com:443/x") == "kdedirect.com"
    assert guess_category(None, "F7 Flight Controller") == "flight_controller" and guess_category("Brushless Motors") == "motor" and guess_category("Wires") is None


def test_kde_adapter_classifies_and_names_parts():
    assert KDE.is_product_url(KDE_PRODUCT) and not KDE.is_product_url("https://www.kdedirect.com/pages/about") and not KDE.is_product_url("https://other.example/products/x")
    assert KDE.category_of(product_type="Brushless Motors") == "motor" and KDE.category_of(product_type="Electronic Speed Controllers") == "esc"
    assert KDE.category_of(product_type="Propeller Blades") == "propeller" and KDE.category_of(product_type="KDECAN Bus Wires") is None
    assert KDE.mpn_of("KDE6213XF-108 Brushless Motor for Heavy-Lift Electric Multi-Rotor (UAS) Series") == "KDE6213XF-108"
    assert KDE.mpn_of("KDE-125UVC-USA Electronic Speed Controller (ESC)", sku="KDE-125UVC-USA") == "KDE-125UVC-USA"
    assert KDE.mpn_of("Something else", sku=None) is None
    assert KDE.seeds == ("https://www.kdedirect.com/products.json",) and KDE.platform == "shopify" and KDE.route.value == "structured"
    cap = RawCapture(url=KDE_PRODUCT, fetched_at=__import__("datetime").date(2026, 10, 10), content_type="text/html", sha256="x" * 64, path="/tmp/x.html")
    rec = KDE.parse_specs(cap, fixture_bytes("kdedirect.com", "product_kde6213xf-108_excerpt.html"), "motor", "KDE6213XF-108")
    assert rec.brand == "KDE Direct" and rec.fields["kv"] == 108 and rec.source.publisher == "KDE Direct"


def test_apc_adapter_names_dat_files():
    assert APC.is_product_url("https://www.apcprop.com/files/PER3_10x45MR.dat") and APC.is_product_url("https://www.apcprop.com/files/PER3_10x45MR.DAT") and APC.category_of() == "propeller"
    assert not APC.is_product_url("https://www.apcprop.com/files/PER2_MAXPE.DAT")  # PER2 summaries are not the per-propeller tables the engine parses
    assert APC.mpn_of("https://www.apcprop.com/files/PER3_10x45MR.dat") == "10X45MR" and APC.mpn_of("/files/PER2_MAXPE.DAT") is None
    assert APC.mpn_of("PER3_18x8E.dat") == "18X8E"
    assert APC.seeds[0].startswith("https://www.apcprop.com/technical-information/")


def test_shopify_store_yields_listing_candidates_from_products_json():
    prods = shopify_products(fixture_bytes("kdedirect.com", "products_limit3.json"), "https://www.kdedirect.com/")
    cands = KDE_STORE.listings_from_products(prods, __import__("datetime").date(2026, 10, 10))
    assert len(cands) >= 3 and all(c.store == "kde_store" and c.method == "platform" and c.currency == "USD" for c in cands)
    motor = next(c for c in cands if c.sku == "KDE6213XF-108")
    assert motor.brand == "KDE Direct" and motor.mpn == "KDE6213XF-108" and motor.category == "motor" and motor.price > 0 and motor.availability in ("in_stock", "out_of_stock")
    assert motor.url.startswith("https://www.kdedirect.com/products/kde6213xf-108") and motor.units == 1 and not motor.units_inferred
    esc = next(c for c in cands if c.sku == "KDE-125UVC-USA")
    assert esc.category == "esc"
    assert KDE_STORE.products_json_url(2) == "https://www.kdedirect.com/products.json?limit=250&page=2"
    assert KDE_STORE.shipping.estimate(299.0) == (None, "shipping policy not read; estimate unavailable")
    gated = REGISTRY["racedayquads"]
    assert gated.status == "gated" and gated.shipping.ships_from == "US" and "GAT-014" in gated.note


def test_robots_fixture_matches_the_register_claims():
    """The register says kdedirect.com robots 'allowed' and apcprop.com disallows only /wp-admin/: the saved files agree."""
    assert "Disallow: /wp-admin/" in fixture_text("apcprop.com", "robots.txt") and "Disallow: /files" not in fixture_text("apcprop.com", "robots.txt")
    assert "Disallow: /products.json" not in fixture_text("kdedirect.com", "robots.txt")
