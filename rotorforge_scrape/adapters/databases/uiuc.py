"""UIUC Propeller Data Site (SCR-016, CAT-030): m-selig.ae.illinois.edu/props, wind-tunnel propeller measurements in four volumes
of plain-text files (static CT and CP against RPM, CT and CP against J at one RPM, digitised geometry), plus the whole database as
one zip. Publisher class professional_database; terms read 2026-10-10 on the index page: no terms of use and no statement on
automated access or copying, only the copyright line "© 1994 - 2026 UIUC Applied Aerodynamics Group" and the citation request
"The recommended way to cite this webpage in a publication is: J.B. Brandt, R.W. Deters, G.K. Ananda, O.D. Dantsker, and M.S.
Selig (insert date downloaded), UIUC Propeller Database, Vols 1-4, University of Illinois at Urbana-Champaign, Department of
Aerospace Engineering, retrieved from https://m-selig.ae.illinois.edu/props/propDB.html" → terms `silent`; no robots.txt (HTTP
404); register row read 2026-10-10.

The index page links the four volume pages and the zip, not the data files, so the volume pages are the seeds. Discovery reads a
volume page (`index_entries`): one `product` record per static and sweep file it links, named for the propeller the page lists
it under, with the page's own lines for that file in the frontier meta (`volume_page`, `size_line`, `volume_blades`, beside the
brand and series); geometry files are left out because the schema has no field for them. `parse_specs` gets that meta from
`refresh_specs` (`reads_frontier_meta`) and hands the file to the engine's `uiuc_dat.propeller_candidate`, the builder the
archive route (`uiuc_dat.archive_candidates`) uses too. A UIUC record carries:

- category propeller; brand: the volume page's heading; mpn: UIUC's key for the propeller (APCSF_8X3.8, DA4022_5X3.75_3B: the
  file name without its run, its kind and a 'specN' specimen infix), the same for all of a propeller's files, so they land on one
  component id, and not the maker's part number; name: the page's brand, series and size; datasheet_url: the file;
- diameter_in and pitch_in from the volume page's size line above the link, never from the file name alone: twelve names print
  millimetres or drop the decimal point (kpf_96x70 is "96 mm X 70 mm", ancf_125x6 is "12.5 x 6"). blades where the name ('3b'),
  a page line ('(3 blade)', '2-Blade') or the volume introduction ('2-bladed') states it; ct0 and cp0 from a static file (the
  median over its RPM points); j_curve, ct_curve and cp_curve from a sweep file (every row at the RPM its name ends in); each
  with derivation parsed_dat and the file as its source;
- notes: the citation UIUC asks for (also the source's note), size_from and blades_from with the page, what was read, and the
  volume, file kind, run and RPM as unmapped fields.

A record whose size the page cannot settle is held with the reason, never filed with a guessed size: no size line above the link
(whatever the name prints), a diameter without a pitch (the Crazyflie, NR640, Plantraco Tri-Turbofan and Union U-80 lines), a
line that disagrees with the name, or a frontier entry that carries no page line (discovered before the page's lines were
recorded: discovery again records them). Each discovery's reading of the page replaces the last one in the frontier meta of every
file the page links, a size line it no longer states above the link included (`jobs.discover`), so a record never takes a size
line its page has since dropped from above the link. A propeller has one static file and several sweeps at different RPM:
merged, its record keeps the curves of the first sweep in candidates order, whose provenance names that file and so its RPM
(nothing in the engine reads the curves yet). UIUC publishes no mass, mount, bore, material or pack count, and no pack count is
assumed (DECISIONS.md section 6); a propeller states its mass to be sourced (ENG-146), so no UIUC record promotes alone, and one that
states no blades (the DA4022 3b and 4b infixes and Micro Invent's '2-Blade' line state them) would be held for them too. No UIUC record
joins the maker's propeller it measured yet, which needs the maker's part number as an alias of UIUC's key (CAT-043). Volume 1 (read 2026-11-07) lists 139 propellers in 1,114 files under nine brand headings. The
whole database is one zip (`BULK_ZIP`); its saved capture enters the candidates without crawling a file
(`scripts/uiuc_candidates.py`)."""
from __future__ import annotations

from urllib.parse import urljoin

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, make_source
from rotorforge_engine.catalog.ingest.uiuc_dat import CITATION, data_file_name, page_blades, page_links, page_title, propeller_candidate, volume_of
from rotorforge_engine.schema.provenance import AccessRoute, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter

HOST = "m-selig.ae.illinois.edu"
INDEX = f"https://{HOST}/props/propDB.html"
VOLUME_PAGES = tuple(f"https://{HOST}/props/volume-{n}/propDB-volume-{n}.html" for n in (1, 2, 3, 4))
BULK_ZIP = f"https://{HOST}/props/download/UIUC-propDB.zip"
# UIUC file-name family code → (brand heading, series line) as the volume 1 page lists them (read 2026-11-07; the saved excerpt
# holds one propeller of every series). A record takes its brand and series from its own volume page's lines (frontier meta); the
# table names only a record held because those lines are not known, and a code outside it is named by the code itself.
FAMILIES: dict[str, tuple[str, str | None]] = {
    "ance": ("Aeronaut", "Carbon Electric"),
    "apccf": ("APC", "Carbon Fiber"), "apcsf": ("APC", "Slow Flyer"), "apcsp": ("APC", "Sport"), "apce": ("APC", "Thin Electric"), "apc29ff": ("APC", "29 Free Flight"),
    "grcp": ("Graupner", "CAM Prop"), "grcsp": ("Graupner", "CAM Slim"), "grsn": ("Graupner", "Super Nylon"),
    "gwsdd": ("GWS", "Direct-Drive"), "gwssf": ("GWS", "Slow Flyer"),
    "kavfk": ("Kavon", "FK"), "kyosho": ("Kyosho", "Kyosho"),
    "ma": ("Master Airscrew", None), "mae": ("Master Airscrew", "Electric"), "magf": ("Master Airscrew", "G/F"), "mas": ("Master Airscrew", "Scimitar"),
    "rusp": ("Rev Up", "Special Prop Series"), "zin": ("Zingali", None),
}


class UIUCAdapter(SourceAdapter):
    reads_frontier_meta = True  # parse_specs takes the volume page's lines for the file from the frontier meta (CAT-039)

    def category_of(self, url=None, product_type=None, title=None, tags=()):
        return "propeller"

    def mpn_of(self, title, sku=None, handle=None):
        """UIUC's key for the propeller of a data-file name, upper-cased: apcsf_8x3.8_static_2777rd.txt → APCSF_8X3.8, and the same
        for its sweep and geometry files; da4022_5x3.75_3b_static_0690md.txt → DA4022_5X3.75_3B; a 'specN' specimen infix is left
        out (`data_file_name`). It names the propeller in UIUC's files, not the maker's part number and not a size. A volume or
        index page has none."""
        for text in (title, handle, sku):
            info = data_file_name(text) if text else None
            if info:
                return info["key"].upper()
        return None

    def index_entries(self, body: str, seed: str, base: str | None = None) -> list[tuple[str, dict]]:
        """A volume page → one record per static and sweep data file it links, filed under the propeller the page lists it for, with
        the page's own lines for the file: brand heading, series line, the size line above the link (`size_line`, None when the
        page states none), the reference it names, the blade count the introduction states (`volume_blades`) and the page itself
        (`volume_page`), so that `parse_specs` takes the size from the page. Geometry files are left out (no schema field); the page
        itself is not filed, it holds no data of its own and discovery re-reads the seeds. The links resolve against `base`, the URL
        that served the page (the seed when None); the volume and `volume_page` are the seed's."""
        intro = page_blades(body)
        out: list[tuple[str, dict]] = []
        for href, e in page_links(body).items():
            info = data_file_name(href)
            if info is None or info["kind"] not in ("static", "sweep"):
                continue
            url = urljoin(base or seed, href)
            if not self.is_product_url(url):
                continue
            out.append((url, {"category": "propeller", "mpn": info["key"].upper(), "title": page_title(e["brand"], e["series"], e["size"], info), "brand": e["brand"],
                              "series": e["series"], "file": info["kind"], "run": info["run"], "rpm": info["rpm"], "volume": volume_of(seed), "reference": e["reference"],
                              "volume_page": seed, "size_line": e["size"], "volume_blades": list(intro) if intro else None}))
        return out

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None, meta: dict | None = None) -> CandidateRecord:
        """One data file → one propeller candidate through the engine's `propeller_candidate`, with the volume page's lines for the file
        from the frontier `meta` that discovery wrote (`index_entries`): the size and pitch from the page's size line, the blade
        count where the name, a page line or the volume introduction states it, ct0 / cp0 (static file) or the J curves (sweep
        file) from the body. Without the page's lines (a frontier entry from before they were recorded, or no meta) the record is
        held with the reason: the file name alone never gives the size. `mpn` is the frontier's reading of the same name; a file
        name that is not UIUC's layout is refused."""
        info = data_file_name(cap.url)
        if info is None:
            raise ValueError(f"{cap.url}: not a UIUC data file name (<prop>_static_<run>.txt, <prop>_<run>_<rpm>.txt or <prop>_geom.txt)")
        meta = meta or {}
        entry = None
        if meta.get("volume_page") and meta.get("brand"):
            entry = {"page": meta["volume_page"], "brand": meta["brand"], "series": meta.get("series"), "size": meta.get("size_line"), "intro": meta.get("volume_blades")}
        brand, series = FAMILIES.get(info["family"], (info["family"].upper(), None))
        src = make_source(cap.url, self.publisher, PublisherClass.PRO_DATABASE, self.licence, title=cap.url.rsplit("/", 1)[-1], retrieved_at=cap.fetched_at)
        return propeller_candidate(cap.url, content.decode("utf-8", "replace"), entry, src, cap, name=name, brand=brand, series=series)


UIUC = register(UIUCAdapter(
    name="uiuc", hosts=(HOST,), publisher="UIUC Applied Aerodynamics Group", kind="database", publisher_class=PublisherClass.PRO_DATABASE, platform="custom",
    licence=Licence.UNKNOWN, route=AccessRoute.HTTP, seeds=VOLUME_PAGES, product_url_patterns=(r"m-selig\.ae\.illinois\.edu/props/volume-\d+/data/[^/?#]+\.txt$",),
    status="built",
    note="terms silent (citation requested, copyright line; read 2026-10-10), no robots.txt; the four volume pages are the seeds, the engine's uiuc_dat parser reads the files "
         "(CAT-030); volume 1 read 2026-11-07: 139 propellers, 1,114 files",
    extra={"index": INDEX, "bulk_download": BULK_ZIP, "cost": "free", "citation": "cite as: " + CITATION.format(downloaded="<date downloaded>"),
           "terms_evidence": "index page: '© 1994 - 2026 UIUC Applied Aerodynamics Group'; 'The recommended way to cite this webpage in a publication is: ...'"}))
