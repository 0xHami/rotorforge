"""Package prohibit-cleanup: SCR-046 and SCR-048.

SCR-046, a publisher whose terms prohibit automation keeps no copied product text. caddxfpv.com's Terms of Service forbid crawling,
scraping and copying, so the `caddx` placeholder names no part, as the `betafpv` one does: any title, URL, SKU or handle gives no
category and no MPN; with a synthetic owner override, discovery files each product unnamed and the spec refresh holds every page for a
human; a record filed by hand is refused by the register before any request. The products, pages and texts here are synthetic and name
no CaddxFPV product. On the machine that holds the captures of 2026-11-07 (catalog_data/raw, git-ignored; RAW_DIR when set) three tests
more run: the caddxfpv.com fixtures are verbatim excerpts of their captures, named by sha256, and no product handle or title the saved
home page links is kept in the code, the tests, the caddxfpv.com fixtures, the fixtures README, the register or the Markdown docs.
Elsewhere they are skipped; nothing else depends on them.

SCR-048, register licences say what the publisher grants. A row reads commercial_ok only when its terms do not prohibit automation
and its grant is on record (GRANT_EVIDENCE in test_adapters.py, a closed table): the passage its note quotes, the committed excerpt of
a capture of the row's own host that holds it (named by a fixtures README line), and the note as it was read with them. The check
reads no word for or against a grant: a passage is a grant only when it reads whole as an HTML licence link (rel "license") to a
public licence of PUBLIC_LICENCES that grants anyone commercial use and adaptation, standing in that link in the excerpt, every
licence link of the page naming the same licence. Anything else leaves the grant in doubt and the answer is no grant, with the
passage quoted: a grant that waits on someone or something, that names a time, a place, a platform or a price, that the note says
ended, a licence that names no content, a quote the note gives to a reseller or an old page, a plain-language grant, a note other
than the one read. Shown on the reviewer's notes and the notes earlier rounds refused, as register rows and with their passages on
record in synthetic excerpts; on synthetic licence links, each refused for one reason; on every row of the register flipped to
commercial_ok; and on ArduPilot's grant in its committed excerpt (the board page's footer) and, on the machine that holds the
captures, on every page saved. Adapters and gated sources declare the licence of their own row (a gated source without a row
declares unknown), and each record takes its row's, Betaflight's too: its row quotes the notice the betaflight/config headers print
but reads unknown, since a unified target prints none. A candidates file keeps the licence each source was filed with (it records
what was filed); promote and the ingest upload give each source the licence of its row when they register it, and so does the
service when it merges the sources of its database, so a licence filed under an older row never reaches the catalogue. Only KRC's
own measurement keeps the licence it was filed with (publisher class measured_inhouse and a file URL that names no host, as `ingest
measured` files a thrust-stand run); a source filed with that class on a web host, or at a file URL that names any host, follows its
row like any other, unknown where no row covers it. Shown on the stored candidates (Happymodel's 25 sources, filed while its row read
commercial_ok, among them), on synthetic files under temporary registers and on the committed sourced catalogue; the API side is
tests_api/test_prohibit_cleanup.py. No test opens the network."""
from __future__ import annotations

import dataclasses
import hashlib
import html as htmllib
import json
import re
import shutil
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from rotorforge_engine.catalog.access import licence_from_register, rule_for_url
from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, make_source, read_candidates
from rotorforge_engine.catalog.ingest.cli import main as ingest_main
from rotorforge_engine.catalog.ingest.measured import import_thrust_stand
from rotorforge_engine.schema.components import Category
from rotorforge_engine.schema.provenance import Licence, PublisherClass, Source
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import REGISTRY
from rotorforge_scrape.adapters.base import SourceAdapter
from rotorforge_scrape.adapters.databases.betaflight import BETAFLIGHT
from rotorforge_scrape.adapters.databases.px4 import PX4
from rotorforge_scrape.adapters.manufacturers.caddx import CADDX
from rotorforge_scrape.frontier import Frontier
from rotorforge_scrape.gated import REGISTRY as GATED
from rotorforge_scrape.gated import get as gated_source
from rotorforge_scrape.http import apply_rule
from rotorforge_scrape.jobs import HUMAN_NAMES_IT
from rotorforge_scrape.settings import REPO_ROOT, ScrapeSettings

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime
from .test_adapters import BADGE, GRANT_EVIDENCE, PUBLIC_LICENCES, SavedGrant, gated_licence_mismatches, grant_verdict, quoted_passages, ungranted_commercial_rows

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
SITE = "https://www.caddxfpv.com/"
PRODUCTS_JSON = SITE + "products.json"
PRODUCTS_PAGE_1 = PRODUCTS_JSON + "?limit=250&page=1"
PRODUCT = SITE + "products/a-product"  # a product page of the store's shape; the handle is a placeholder, no CaddxFPV product
ROBOTS = ("caddxfpv.com", "robots.txt")
TERMS_EXCERPT = ("caddxfpv.com", "terms-of-service_excerpt.html")
OMITTED = "\n<!-- [passage omitted] -->\n"
HELD = f"category and MPN unknown to the frontier entry and to the page; {HUMAN_NAMES_IT}"
REGISTER = REPO_ROOT / "catalog_data" / "access_register.json"
CANDIDATES = REPO_ROOT / "catalog_data" / "candidates"
SOURCED = REPO_ROOT / "catalog_data" / "sourced"
ENGINE_FW = REPO_ROOT / "tests" / "fixtures" / "ingest" / "firmware"
HEADER_URL = "https://raw.githubusercontent.com/betaflight/config/master/configs/SPBE/SPEEDYBEEF405V4/config.h"  # the committed config.h, as published
UNIFIED_URL = "https://raw.githubusercontent.com/betaflight/unified-targets/master/configs/default/HBRO-KAKUTEH7.config"
PX4_PAGE = "https://docs.px4.io/main/en/flight_controller/pixhawk6c.html"
KDE_FILE = "https://cdn.shopify.com/s/files/1/0496/8205/files/a-sheet.pdf"  # a file at KDE Direct's CDN path, the name a placeholder
HAPPYMODEL_FILED = "happymodel_20261109T041933.json"  # main's live pass of 2026-11-09, filed while the happymodel.cn row read commercial_ok

# The three captures of 2026-11-07 behind the caddxfpv.com row, named by their sha256 as CaptureStore filed them
CADDX_ROBOTS_SHA = "434c8dddb610983848c6ad261a9db8510dafe5177fd8b39a7345abb22ec00b60"  # caddxfpv.com/robots.txt, 17:40:59 UTC
CADDX_HOME_SHA = "c3d649c05f4a784da06f0b3fa738440d139e6af6e0a1df96f71fc41ad7ee3dfa"  # www.caddxfpv.com/, 17:41:19 UTC: kept in the raw store only
CADDX_TERMS_SHA = "d6f0fc68762511c7b5560f8770e80942e03b6ea55653487841351637664f363d"  # www.caddxfpv.com/pages/terms-of-service, 17:41:32 UTC
CADDX_CAPTURE_NAMES = {CADDX_ROBOTS_SHA: ("caddxfpv.com", ".txt"), CADDX_HOME_SHA: ("www.caddxfpv.com", ".html"), CADDX_TERMS_SHA: ("www.caddxfpv.com", ".html")}

# SCR-048: the rows that read commercial_ok and now read unknown, with the words of the note that say why
SET_UNKNOWN = {
    "kdedirect.com": "Licence unknown: the clause permits copying for those purposes alone",  # quotes a permission for one purpose
    "store.tmotor.com": "'Copyright © 2003-2026 T-MOTOR, All rights reserved.'",
    "uav-en.tmotor.com": "'Copyright © 2003-2026 T-motor, All rights reserved.'",
    "en.tmotor.com": "print only T-Motor's copyright line",
    "apcprop.com": "'copyright © 2026 APC PROPELLERS · MADE IN THE USA SINCE 1989'",
    "cdn.shopify.com": "the CDN prints no grant of its own",
    "docs.px4.io": "The board pages print no licence",
    "api.github.com": "the replies (directory and tree listings) carry no grant",
    "firmware.ardupilot.org": "Nothing from the host was saved and no grant is quoted",
    "ecb.europa.eu": "not saved or quoted, and the rates file carries no grant",
    "raw.githubusercontent.com": "a unified-targets .config file prints no licence line",  # quotes a notice that covers only betaflight/config's headers
    "happymodel.cn": "the footer's copyright line is the only rights statement",
}
ARDUPILOT_GRANT = 'rel="license" href="https://creativecommons.org/licenses/by-sa/3.0/"><img alt="Creative Commons License"'
ARDUPILOT_EXCERPT = ("ardupilot.org", "common-holybro-pixhawk6C_excerpt.html")
ARDUPILOT_BOARD_SHA = "636c19d0168fc926fd625ea696d90d71fdd0502449c8bdb33ab79e673acefc23"  # the board page of 2026-10-10 the excerpt is cut from
KDE_CLAUSE = "'for the purposes of ordering or promoting KDE Direct products'"
# Betaflight's notice as the betaflight/config headers print it across their comment lines (configs/SPBE/SPEEDYBEEF405V4/config.h, read
# 2026-11-07, whole in tests/fixtures/ingest/firmware/SPEEDYBEEF405V4_config.h), quoted by the raw.githubusercontent.com row
GPL_NOTICE = ("Betaflight is free software. You can redistribute this software and/or modify this software under the terms of the GNU General "
              "Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version.")
COMMENT_LEAD = re.compile(r"^[\s/*#]+")
GRANT = "Content may be used for any purpose"  # a grant in plain words, of no licence: in doubt even on a saved page
# P1 of the review: what the grant waits on, or a limit on it, in words the earlier check never listed
REVIEW_WAITS = (
    "subject to our review", "once vetted by us", "if we say yes", "with our sanction", "with our leave", "upon our nod", "with our green light",
    "with our endorsement", "upon verification", "on application", "upon enrolment", "after signing up", "once you log in", "upon login",
    "by logged-in users", "with a valid key", "with a Pro plan", "for a charge", "at a cost", "for a small charge", "for a consideration",
    "against invoice", "after a quote", "under NDA", "upon signature of an NDA", "when we have signed off", "at our pleasure",
    "revocable at any time", "until we say otherwise", "in the United States", "for thirty days", "for a limited time", "on our platform")
# the same, in words neither check lists: a wait, an approval, an ended grant, a scope
OWN_WAITS = (
    "pending our say", "once the board has met", "after the probation period", "should we concur", "on our nod of assent", "after we countersign",
    "on a case-by-case footing", "while stocks last", "as our counsel advises", "save where we object", "barring our veto", "on the strength of a ticket",
    "for holders of a seat", "for subscribers to the Gold tier", "with a token", "once the invoice clears", "after a handshake", "within the EU",
    "during the beta", "through 2025 only", "on our app", "until the grant lapses", "until superseded", "had it not been rescinded")
# P2 of the review: the note says, after the quote, that the grant ended or is false
ENDED_LATER = ("That grant has ended.", "That grant was terminated.", "That grant was cancelled.", "That grant was removed.", "It was superseded.",
               "It was replaced in 2025 by all rights reserved.", "That grant no longer applies.", "See below. That page was withdrawn.", "Not so.",
               "This is false.", "The publisher took it back in March.", "Gone since the redesign.")
# P3 of the review: a licence that names no content, and a quote the note gives to a reseller, an old page or another site
NOT_THE_CONTENT = ("Footer: 'Theme by Foo, MIT License'", "Footer: 'Powered by WordPress under the GPL'", "Footer: 'Built with Hugo, Apache License 2.0'",
                   f"A reseller page says '{GRANT}'", f"The old page read '{GRANT}'", f"Until 2024 the page read '{GRANT}'", f"Another site's terms: '{GRANT}'",
                   "Footer: 'Icons by Bar, CC BY 4.0'", "A forum post quotes 'Content may be used commercially'")
# what earlier rounds refused, plain-language grants among them: no grant either, on record or not
EARLIER_NOTES = (
    None, "Product pages carry the tables; copyright line only.", "no grant: the footer reads 'Copyright 2026 A Maker, All rights reserved.'",
    "licence: 'Copyright © 2003-2026 T-MOTOR, All rights reserved.'", "the terms permit 'copying'", "licence " + "x " * 100 + "'a quoted passage'",
    "the terms grant 'You may not copy the data unless explicitly permitted by us'", "licensed under 'Creative Commons Attribution-NonCommercial 4.0'",
    "the footer: 'licensed under CC BY-NC 4.0'", "the terms: 'you may copy the data for personal use'", "a licence 'only for the purpose of shopping'",
    "its copyright clause permits copying 'for the purposes of ordering parts'", "the footer: 'This data is not in the public domain'",
    "the terms: 'Content may be reused for any purpose with written approval'", "Terms: 'Content may be used commercially if licensed'",
    "The terms formerly read: 'Content may be used for any purpose'", "the footer: 'This content is licensed under CC BY 4.0, since revoked'",
    "the terms grant: 'you may copy the data for any purpose'", "the footer: 'released under CC BY-SA 4.0'",
    "the licence: 'Permission is hereby granted, free of charge, to any person obtaining a copy of this software'",
    "the header: 'This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License'")
# a licence link on a saved page, refused for one reason each: (passage, the page's footer, the reason's words)
LINK = 'rel="license" href="https://creativecommons.org/licenses/by/4.0/"'
REFUSED_LINKS = (
    ('rel="license" href="https://creativecommons.org/licenses/by-nc/4.0/"', None, "is not the URL of a public licence"),
    ('rel="license" href="https://creativecommons.org/licenses/by-nc-sa/3.0/"', None, "is not the URL of a public licence"),
    ('rel="license" href="https://creativecommons.org/licenses/by-nd/4.0/"', None, "is not the URL of a public licence"),
    ('rel="license" href="https://creativecommons.org/licenses/by-sa/3.0/de/"', None, "is not the URL of a public licence"),
    ('rel="license" href="https://creativecommons.org/licenses/by-sa/3.0/deed.en"', None, "is not the URL of a public licence"),
    ('rel="license" href="https://creativecommons.org/licenses/by/4.0/?scope=photos"', None, "is not the URL of a public licence"),
    ('rel="license" href="https://creativecommons.org.example/licenses/by/4.0/"', None, "is not the URL of a public licence"),
    ('rel="license" href="https://opensource.org/licenses/MIT"', None, "is not the URL of a public licence"),
    ('rel="license nofollow" href="https://creativecommons.org/licenses/by/4.0/"', None, "is not the attributes of a link"),
    ('href="https://creativecommons.org/licenses/by/4.0/" rel="license"', None, "is not the attributes of a link"),
    (LINK + '><img alt="Creative Commons License (photos excepted)"', None, "the badge text"),
    (LINK + '><img alt="CC BY-SA 4.0"', None, "the badge text"),
    (LINK + " subject to our review", None, "is not the attributes of a link"),
    (LINK + '>Theme by Foo', None, "is not the attributes of a link"),
    (LINK, f"<footer><!-- <a {LINK}> --><p>Copyright 2026 A Maker</p></footer>", "holds it in no licence link"),
    (LINK, f"<footer><p>{LINK}</p></footer>", "holds it in no licence link"),
    (LINK, f'<footer><a rel="nofollow" {LINK}>CC BY 4.0</a></footer>', "holds it in no licence link"),
    (LINK + '><img alt="Creative Commons License"', f'<footer><a {LINK}>Theme by Foo <img alt="Creative Commons License"></a></footer>',
     "says more than its licence"),
    (LINK, f'<footer><a {LINK}>CC BY 4.0</a> <a rel="license" href="https://creativecommons.org/licenses/by-nc/4.0/"></a></footer>', "name ["),
    (LINK, f'<head><link rel="license"></head><footer><a {LINK}>CC BY 4.0</a></footer>', "name ["),
    (LINK, f'<footer><a {LINK} title="photographs excepted">CC BY 4.0</a></footer>', "says more than its licence"),
    (LINK, f'<footer><a title="for the text alone" {LINK}>CC BY 4.0</a></footer>', "says more than its licence"),
    (LINK, f'<footer><a rel="license" {LINK}>CC BY 4.0</a></footer>', "says more than its licence"),
    (LINK + '><img alt="Creative Commons License"', f'<footer><a {LINK}><![CDATA[ the text alone ]]><img alt="Creative Commons License"></a></footer>',
     "says more than its licence"),
    (LINK + '><img alt="Creative Commons License"', f'<footer><a {LINK}><?until 2025?><img alt="Creative Commons License"></a></footer>',
     "says more than its licence"),
    (LINK + '><img alt="Creative Commons License"', f'<footer><a {LINK}><img alt="Creative Commons License" title="photographs excepted"></a></footer>',
     "says more than its licence"),
    (LINK + '><img alt="Creative Commons License"', f'<footer><a {LINK}><img alt="Creative Commons License"> except the photographs</a></footer>',
     "says more than its licence"),
    (LINK + '><img alt="Creative Commons License"', f'<footer><a {LINK}><img alt="Creative Commons License"><!-- until 2025 --></a></footer>',
     "says more than its licence"),
    (LINK, f'<footer><a {LINK}>CC BY 4.0 for the text alone</a></footer>', "says more than its licence"),
    (LINK, f'<footer><a {LINK}><span>CC BY 4.0</span></a></footer>', "says more than its licence"),
    (LINK, f'<footer><a {LINK}>CC BY 4.0</a> <a {LINK} title="photographs excepted"></a></footer>', "says more than its licence"),
    (LINK, f'<footer><a {LINK}>CC BY 4.0</a> <form {LINK}></form></footer>', "says more than its licence"),
    (LINK, f'<footer><a {LINK}>CC BY 4.0</footer>', "says more than its licence"),
    (LINK + '><img alt="Creative Commons License"', f'<footer><a {LINK}></a><img alt="Creative Commons License"></footer>', "holds it in no licence link"),
    (LINK + '><img alt="Creative Commons License"', f'<footer><a {LINK} target="_blank"><img alt="Creative Commons License"></a></footer>',
     "holds it in no licence link as written"),
    (LINK + '><img alt="Creative Commons License"', f'<footer><a {LINK}>\n<img alt="Creative Commons License"></a></footer>', "holds it in no licence link as written"),
    (LINK + '><img alt="Creative Commons License"', f'<footer><a {LINK}><img alt="Creative Commons License"><img src="terms-banner.png"></a></footer>',
     "says more than its licence"),
    (LINK + '><img alt="Creative Commons License"', f'<footer><a {LINK}><img alt="Creative Commons License"><br></a></footer>', "says more than its licence"),
    (LINK, '<footer><a rel="license" class="cc" href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a></footer>',
     "holds it in no licence link as written"),
    (LINK + '><img alt="Creative Commons License"', f'<footer><a {LINK}><img alt="CC BY 4.0"></a></footer>', "holds it in no licence link as written"),
    (LINK + '><img alt="Creative Commons License"', f'<footer><a {LINK}><img src="b.png" alt="Creative Commons License"></a></footer>',
     "holds it in no licence link as written"),
    (LINK, f"<footer>Theme by Foo <a {LINK}></a></footer>", "the link stands beside 'Theme by Foo'"),
    (LINK, f"<footer><p><a {LINK}></a> Photographs excepted.</p></footer>", "the link stands beside 'Photographs excepted.'"),
    (LINK, f"<footer><p><a {LINK}></a><b>until 2025</b></p></footer>", "the link stands beside '<b>until 2025</b>'"),
    (LINK, f"<footer><a {LINK}></a><!-- revoked --></footer>", "the link stands beside '<!-- revoked -->'"),
)
# a licence link on a saved page that is a grant: (passage, the page's footer, the licence it names, what its parent holds beside it)
GRANTED_LINKS = (
    (LINK, f"<footer><a {LINK}>CC BY 4.0</a></footer>", "CC BY 4.0", ""),
    ('rel="license" href="http://creativecommons.org/licenses/by-sa/3.0/"><img alt="Creative Commons License"',
     ('<footer><a style="float:right;" rel="license" href="http://creativecommons.org/licenses/by-sa/3.0/"><img alt="Creative Commons License" '
      'style="border-width:0" src="https://i.creativecommons.org/l/by-sa/3.0/88x31.png" /></a>&#169; A Maker</footer>'), "CC BY-SA 3.0", "© A Maker"),
    ('rel="license" href="https://creativecommons.org/publicdomain/zero/1.0/"><img alt="CC0 1.0"',
     '<footer><a rel="license" href="https://creativecommons.org/publicdomain/zero/1.0/"><img alt="CC0 1.0" src="cc0.png"></a></footer>', "CC0 1.0", ""),
    (LINK, f'<head><link {LINK}></head><body><p>Specifications</p><footer><a {LINK}>CC BY 4.0</a></footer></body>', "CC BY 4.0", ""),
    (LINK, f'<footer><a\n   {LINK}\n   >CC BY 4.0</a></footer>', "CC BY 4.0", ""),
    (LINK, f'<footer><p>Copyright 2026 A Maker. <a {LINK}>CC BY 4.0</a></p></footer>', "CC BY 4.0", "Copyright 2026 A Maker."),
    (LINK, f'<footer><a {LINK} target="_blank" class="licence">CC BY 4.0</a></footer>', "CC BY 4.0", ""),
    (LINK + '><img alt="Creative Commons License"', f'<footer><a class="badge" {LINK}><img alt="Creative Commons License"\n src="b.png">\n</a></footer>',
     "CC BY 4.0", ""),
)

def raw_dirs() -> tuple[Path, ...]:
    """Where captures live on this machine: RAW_DIR, else the repository's catalog_data/raw."""
    return ScrapeSettings.from_env().raw_dir, REPO_ROOT / "catalog_data" / "raw"


def caddx_captures() -> dict[str, Path] | None:
    """The three caddxfpv.com captures by sha256, when one raw folder holds them all."""
    for raw in raw_dirs():
        found = {sha: raw / host / f"{sha}{ext}" for sha, (host, ext) in CADDX_CAPTURE_NAMES.items()}
        if all(p.is_file() for p in found.values()):
            return found
    return None


def ardupilot_captures() -> Path | None:
    for raw in raw_dirs():
        if (raw / "ardupilot.org" / "index.jsonl").is_file():
            return raw / "ardupilot.org"
    return None


CADDX_CAPTURES = caddx_captures()
ARDUPILOT_CAPTURES = ardupilot_captures()
on_the_caddx_captures = pytest.mark.skipif(CADDX_CAPTURES is None, reason="the caddxfpv.com captures of 2026-11-07 live under catalog_data/raw (git-ignored) on the machine that read them")
on_the_ardupilot_captures = pytest.mark.skipif(ARDUPILOT_CAPTURES is None, reason="the ardupilot.org captures live under catalog_data/raw (git-ignored) on the machine that read them")


def index_rows(folder: Path) -> list[dict]:
    return [json.loads(line) for line in (folder / "index.jsonl").read_text().splitlines() if line.strip()]


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def register_with(tmp_path: Path, name: str = "access_register.json", **rows: dict) -> Path:
    """A temporary copy of the register with some rows changed (host -> the keys to set) or added (a host the register lacks)."""
    data = json.loads(REGISTER.read_text())
    for r in data["hosts"]:
        r.update(rows.pop(r["host"], {}))
    data["hosts"] += [{"host": h, "publisher": "Synthetic", "publisher_class": "manufacturer", "terms": "silent", **keys} for h, keys in rows.items()]
    path = tmp_path / name
    path.write_text(json.dumps(data))
    return path


def products_json(picks: dict[str, str]) -> str:
    """A synthetic products.json page: placeholder handles and generic titles, an empty product type, one variant each."""
    return json.dumps({"products": [{"id": i, "handle": h, "title": t, "vendor": "CaddxFPV", "product_type": "", "tags": [],
                                     "variants": [{"id": 100 + i, "title": "Default Title", "sku": "", "available": True}]}
                                    for i, (h, t) in enumerate(picks.items())]})


def discover_with_the_gate_open(rt) -> dict:
    saved = CADDX.status, CADDX.seeds
    try:
        CADDX.status, CADDX.seeds = "built", (CADDX.extra["seed_when_permitted"],)
        return jobs.discover("caddx", rt=rt)
    finally:
        CADDX.status, CADDX.seeds = saved


def capture(url: str, content_type: str = "text/plain") -> RawCapture:
    return RawCapture(url=url, fetched_at=date(2026, 11, 7), content_type=content_type, sha256="0" * 64, path="/tmp/x")


def prints_the_notice(text: str) -> bool:
    """True when a target file prints GPL_NOTICE: each line read without its comment lead ('/*', ' * ', '//', '#') and the lines joined
    by single spaces, so the notice may wrap at any word."""
    return GPL_NOTICE in " ".join(" ".join(COMMENT_LEAD.sub("", line) for line in text.splitlines()).split())


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------- SCR-046: the caddx placeholder holds every text

def test_the_caddx_placeholder_names_no_part():
    """No CaddxFPV product text may be crawled, scraped or copied, so no rule names a part: any text, URL, SKU or handle gives no
    category and no MPN. The texts are the schema's own category names, alone and in pairs, and the shapes a first-keyword rule files
    wrongly: an antenna that names its receiver or VTX, an all-in-one board that names its VTX, a propeller or ESC that names the motor, a
    GPS receiver. A product URL with a variant query or a fragment is the same page and no second product. The shared defaults the
    placeholder overrides name such texts."""
    names = [c.value.replace("_", " ") for c in Category]
    texts = [*names, *(f"{a} {b}" for a in names for b in names if a != b),
             "Receiver Antenna", "Antenna for Receiver", "VTX Antenna (2PCS)", "AIO Camera", "AIO Flight Controller with VTX", "5in1 Brushless Flight Controller",
             "Flight Controller", "Propellers", "Propellers for Motors", "ESC", "4in1 ESC for Motors", "GPS Module", "GPS Receiver", "Motor and Propeller Combo"]
    for t in texts:
        page = SITE + "products/" + slug(t)
        for args in ((None, t), (None, None, t), (page,), (page, t, t, (t,))):
            assert CADDX.category_of(*args) is None, args
        assert CADDX.mpn_of(t) is None and CADDX.mpn_of(t, t, slug(t)) is None and CADDX.mpn_of(None, None, page) is None, t
    pages = (PRODUCT, PRODUCT + "/", SITE + "collections/a-collection/products/a-product", "https://caddxfpv.com/products/a-product", SITE + "products/a_product")
    same_pages = (PRODUCT + "?variant=1", PRODUCT + "#reviews", SITE + "collections/a-collection/products/a-product?variant=1")
    others = (SITE, PRODUCTS_JSON, SITE + "collections/a-collection", SITE + "pages/terms-of-service", SITE + "products/{{handle}}", "https://other.example/products/a-product")
    assert all(CADDX.is_product_url(u) for u in pages) and not any(CADDX.is_product_url(u) for u in same_pages + others)
    for u in pages + same_pages + others:
        assert CADDX.category_of(u) is None and CADDX.mpn_of(None, None, u) is None, u
    for segment in ("a-product", "a-product?variant=1", "a-product#reviews"):  # what sitemap and link discovery hand over: the URL's last path segment
        assert CADDX.mpn_of(None, None, segment) is None and CADDX.mpn_of("A Product", " SKU-1 ", segment) is None
    named = {t: SourceAdapter.category_of(CADDX, None, None, t) for t in ("Receiver Antenna", "VTX Antenna (2PCS)", "4in1 ESC for Motors", "GPS Receiver")}
    assert all(named.values()) and SourceAdapter.mpn_of(CADDX, "A Product", "SKU-1", "a-product") == "SKU-1"  # what the overrides replace
    assert not hasattr(CADDX, "brand_of") and type(CADDX).parse_specs is SourceAdapter.parse_specs  # no rule written on the store's texts


def test_with_the_gate_open_caddx_discovery_and_refresh_file_nothing(tmp_path):
    """Were the gate opened (a synthetic owner override in a temporary copy of the register) and the products.json seed set, discovery
    would file each product with no category and no MPN, and the spec refresh would fetch each page and hold it for a human: no
    candidate. The products and pages are synthetic and name no CaddxFPV product."""
    picks = {"a-receiver-antenna": "Receiver Antenna", "an-aio-board": "AIO Flight Controller with VTX", "a-camera": "Camera"}
    sess = FakeSession()
    sess.add(PRODUCTS_PAGE_1, 200, products_json(picks), "application/json")
    for h, t in picks.items():
        sess.add(SITE + "products/" + h, 200, f"<!doctype html><html><head><title>{t}</title></head><body><h1>{t}</h1></body></html>")
    override = {"override": {"by": "test", "date": "2026-11-07", "reason": "synthetic: the gate opened for this test only"}}
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"www.caddxfpv.com": fixture_text(*ROBOTS)}, register_path=register_with(tmp_path, **{"caddxfpv.com": override}))
    rep = discover_with_the_gate_open(rt)
    assert rep["errors"] == [] and rep["added"] == 3 and sess.urls() == [PRODUCTS_PAGE_1]
    fr = Frontier(rt.settings.frontier_dir, "caddx")
    assert {u: (r.kind, r.meta["category"], r.meta["mpn"]) for u, r in fr.records.items()} == {SITE + "products/" + h: ("product", None, None) for h in picks}
    out = jobs.refresh_specs("caddx", rt=rt)
    assert (out["due"], out["fetched"], out["candidates"], out["errors"]) == (3, 3, 0, [])
    assert sorted((h["url"], h["why"]) for h in out["held"]) == sorted((SITE + "products/" + h, HELD) for h in picks)
    assert sorted(sess.urls()[1:]) == sorted(SITE + "products/" + h for h in picks)
    assert CADDX.status == "placeholder" and CADDX.seeds == ()


def test_a_caddx_record_filed_by_hand_is_refused_before_any_request(tmp_path):
    """Without an override a record that reached the frontier some other way, named by hand, is refused by the register before any request."""
    sess = FakeSession()
    rt = make_runtime(tmp_path, sess, NOW, robots_texts={"www.caddxfpv.com": fixture_text(*ROBOTS)})
    assert jobs.discover("caddx", rt=rt)["added"] == 0
    fr = Frontier(rt.settings.frontier_dir, "caddx")
    fr.add(PRODUCT, "product", meta={"category": "vtx", "mpn": "A-PRODUCT"})
    fr.save()
    out = jobs.refresh_specs("caddx", rt=rt)
    assert (out["due"], out["fetched"], out["failed"], out["candidates"]) == (1, 0, 1, 0) and "terms prohibit automated access" in out["errors"][0]
    assert sess.calls == []


@on_the_caddx_captures
def test_the_caddx_fixtures_are_verbatim_excerpts_of_their_captures():
    """Provenance on the machine that read the pages: each capture is the file CaptureStore filed (its sha256 is its name; its row in
    index.jsonl gives the URL, the status and the time of the read); robots.txt is the capture whole, byte for byte; the terms excerpt is
    seven passages of the capture, each found once, in page order."""
    for sha, path in CADDX_CAPTURES.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == sha
    rows = {r["sha256"]: r for folder in {p.parent for p in CADDX_CAPTURES.values()} for r in index_rows(folder)}
    assert [(rows[s]["url"], rows[s]["status"], rows[s]["fetched_at"]) for s in (CADDX_ROBOTS_SHA, CADDX_HOME_SHA, CADDX_TERMS_SHA)] == [
        ("https://caddxfpv.com/robots.txt", 200, "2026-11-07T17:40:59+00:00"), (SITE, 200, "2026-11-07T17:41:19+00:00"),
        (SITE + "pages/terms-of-service", 200, "2026-11-07T17:41:32+00:00")]
    assert fixture_bytes(*ROBOTS) == CADDX_CAPTURES[CADDX_ROBOTS_SHA].read_bytes()
    terms = CADDX_CAPTURES[CADDX_TERMS_SHA].read_bytes()
    pieces = fixture_bytes(*TERMS_EXCERPT).split(OMITTED.encode())
    assert len(pieces) == 7 and all(terms.count(p) == 1 for p in pieces)
    assert [terms.index(p) for p in pieces] == sorted(terms.index(p) for p in pieces)


def home_page_texts() -> tuple[set[str], set[str]]:
    """The product handles the saved caddxfpv.com home page links and the titles of three words or more it shows (the image text and
    the label of each product link)."""
    page = CADDX_CAPTURES[CADDX_HOME_SHA].read_text("utf-8", "replace")
    handles = {h.lower() for h in re.findall(r"/products/([a-z0-9_-]+)", page, re.I)}
    titles = set()
    for m in re.finditer(r'<a\b[^>]*href="[^"]*/products/[^"]+"[^>]*>(.*?)</a>', page, re.S | re.I):
        titles.update(htmllib.unescape(alt).strip() for alt in re.findall(r'alt="([^"]+)"', m.group(1)))
        titles.add(" ".join(htmllib.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).split()))
    return handles, {t for t in titles if len(t.split()) >= 3}


def kept_texts(files: list[Path]) -> list[tuple[str, list[str]]]:
    """Each file that holds a handle or a title of the saved home page, with the first five it holds."""
    handles, titles = home_page_texts()
    out = []
    for path in files:
        text = path.read_text("utf-8")
        low = text.lower()
        kept = sorted(h for h in handles if h in low) + sorted(t for t in titles if t in text)
        if kept:
            out.append((str(path.relative_to(REPO_ROOT)), kept[:5]))
    return out


@on_the_caddx_captures
def test_no_product_text_of_the_saved_home_page_is_kept():
    """The saved home page links 144 product handles and shows 228 titles of three words or more. None of them is in the repository's
    code or tests, the caddxfpv.com fixtures, the fixtures README or the register: the terms forbid copying them. Other publishers' saved
    pages are their own text and are not searched (Axisflying's sitemap names a product of its own with one of these handles)."""
    handles, titles = home_page_texts()
    assert len(handles) == 144 and all(len(h) >= 8 and re.search(r"[-_]", h) for h in handles) and len(titles) == 228
    files = [p for d in ("rotorforge_engine", "rotorforge_scrape", "rotorforge_api", "scripts", "tests", "tests_scrape") for p in (REPO_ROOT / d).rglob("*.py")]
    files += [*(REPO_ROOT / "tests_scrape" / "fixtures" / "caddxfpv.com").iterdir(), REPO_ROOT / "tests_scrape" / "fixtures" / "README.md", REGISTER]
    assert kept_texts(files) == []


@on_the_caddx_captures
def test_no_product_text_of_the_saved_home_page_is_in_the_docs():
    """Nor is any of them in the Markdown docs (docs/*.md and the root files): an open item's example is written with a placeholder
    handle, as the tests are."""
    assert kept_texts([*sorted((REPO_ROOT / "docs").glob("*.md")), *sorted(REPO_ROOT.glob("*.md"))]) == []


# ---------------------------------------------------------------- SCR-048: a commercial_ok row has its saved grant on record

def on_record(tmp_path: Path, host: str, passage: str, footer: str | None = None, note: str | None = None, readme: bool = True,
              folder: str | None = None, beside: str = "", whole: str | None = None) -> tuple[dict[str, SavedGrant], Path, str]:
    """A synthetic grant on record for `host`: a fixtures root under tmp_path whose excerpt of `folder` (the host's own by default) is
    a page whose footer holds the passage (in an empty licence link by default), or the text `whole`, its README line, and the entry
    with the note as read (the passage quoted, and what stands beside the link)."""
    root = tmp_path / "root"
    folder = folder or host
    page = root / "tests_scrape" / "fixtures" / folder / "terms_excerpt.html"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(whole if whole is not None else f"<!doctype html><html><head><title>A Maker</title></head><body><main><p>Specifications</p></main>"
                    f"{footer if footer is not None else f'<footer><a {passage}></a></footer>'}</body></html>")
    if readme:
        (root / "tests_scrape" / "fixtures" / "README.md").write_text(f"| `{folder}/terms_excerpt.html` | synthetic | for a test |\n")
    note = note if note is not None else f"The footer of every page reads '{passage}'" + (f" beside '{beside}'." if beside else ".")
    return {host: SavedGrant(passage, f"tests_scrape/fixtures/{folder}/terms_excerpt.html", note, beside)}, root, note


def test_the_register_holds_one_commercial_ok_row_and_its_grant_is_on_record(tmp_path):
    """On the register as it stands no row fails the check (test_adapters.py): ArduPilot's is the one commercial_ok row, GRANT_EVIDENCE
    holds it alone, and its verdict names CC BY-SA 3.0 from the committed excerpt. No other note's passage is a grant: every other
    row, flipped to commercial_ok with terms silent, fails, each with the passage its note quotes, and so does every row this package
    set to unknown, were it commercial_ok with its note as it reads now. A row whose terms prohibit automation fails with its grant on
    record; a synthetic row with no grant on record fails whatever it quotes."""
    reg = Register()
    assert ungranted_commercial_rows(reg) == []
    assert {h for h, r in reg.rules.items() if r.licence is Licence.COMMERCIAL_OK} == set(GRANT_EVIDENCE) == {"ardupilot.org"}
    v = grant_verdict("ardupilot.org", reg.rules["ardupilot.org"].note)
    assert v.granted and v.passage == ARDUPILOT_GRANT and "links CC BY-SA 3.0, in tests_scrape/fixtures/ardupilot.org/" in v.why
    for host, row in reg.rules.items():
        if host != "ardupilot.org":
            verdict = grant_verdict(host, row.note)
            first = next(iter(quoted_passages(row.note)), None)
            assert not verdict.granted and verdict.passage == first and (first is None or f"'{first}'" in verdict.why), host
    flipped = Register(register_with(tmp_path, **{h: {"licence": "commercial_ok", "terms": "silent"} for h in reg.rules}))
    assert set(flipped.rules) == set(reg.rules) and ungranted_commercial_rows(flipped) == sorted(set(reg.rules) - {"ardupilot.org"})
    for host in SET_UNKNOWN:
        assert ungranted_commercial_rows(Register(register_with(tmp_path, **{host: {"licence": "commercial_ok"}}))) == [host], host
    prohibits = Register(register_with(tmp_path, **{"ardupilot.org": {"terms": "prohibits_automation"}}))
    assert ungranted_commercial_rows(prohibits) == ["ardupilot.org"]
    rows = {"unquoted.example": {"licence": "commercial_ok", "note": "Product pages carry the tables; copyright line only."},
            "quoted.example": {"licence": "commercial_ok", "note": f"The footer reads '{ARDUPILOT_GRANT}'."}}
    assert ungranted_commercial_rows(Register(register_with(tmp_path, **rows))) == ["quoted.example", "unquoted.example"]
    assert KDE_CLAUSE in reg.rules["kdedirect.com"].note and "GAT-013" not in reg.rules["kdedirect.com"].note


def test_no_wording_of_a_note_is_a_grant(tmp_path):
    """The review's notes (P1: a grant that waits on someone or something, or names a time, a place, a platform or a price; P2: a note
    that says after the quote that the grant ended; P3: a licence that names no content, a quote the note gives to a reseller, an old
    page or another site), the same in words no check lists, and the notes earlier rounds refused, plain-language grants among them,
    are each no grant: as commercial_ok rows of a register none is on record and each fails, its verdict quoting the passage; and with
    the passage on record, held by a synthetic excerpt of the host's own and the note as read, none is a licence link."""
    notes = [*(f"Terms: '{GRANT} {w}'" for w in REVIEW_WAITS + OWN_WAITS), "Terms: 'Content may be used commercially at a price we set'",
             *(f"Terms: '{GRANT}'. {e}" for e in ENDED_LATER), *NOT_THE_CONTENT, *EARLIER_NOTES]
    assert len(notes) == len(set(notes)) == 100
    rows = {f"n{i}.example": {"licence": "commercial_ok", "note": n} for i, n in enumerate(notes)}
    reg = Register(register_with(tmp_path, **rows))
    assert ungranted_commercial_rows(reg) == sorted(rows), "a note's words make no grant: no saved grant of these hosts is on record"
    for host, row in rows.items():
        verdict = grant_verdict(host, row["note"])
        passages = quoted_passages(row["note"])
        assert not verdict.granted and verdict.passage == (passages[0] if passages else None), row["note"]
        assert (f"; the note quotes '{passages[0]}'" if passages else "; the note quotes no passage") in verdict.why, row["note"]
    for i, note in enumerate(notes):
        for passage in quoted_passages(note):
            host = f"p{i}.example"
            evidence, root, read = on_record(tmp_path / host, host, passage, footer=f"<footer><p>{passage}</p></footer>", note=note)
            verdict = grant_verdict(host, read, evidence, root)
            assert not verdict.granted and "is not the attributes of a link" in verdict.why and f"'{passage}'" in verdict.why, note


def test_a_grant_is_a_licence_link_to_a_public_licence_read_whole(tmp_path):
    """With its passage on record, a row holds a grant only when the passage is a licence link to a public licence that grants anyone
    commercial use and adaptation (CC BY, CC BY-SA, CC0), with the badge's alt text at most, standing in that link on the saved page,
    every licence link of which names the same licence. A non-commercial, no-derivatives, ported or software licence, a URL with a
    query or on another host, other attributes, a word after the link, other badge text, the passage in a comment or in text, a rel a
    browser does not read, anything between the link and its badge, text, a comment or another tag in the link, a second licence on
    the page, a licence link on the page that says more than its licence, each leave the grant in doubt: no grant, with the passage
    quoted and the reason. So do a waiting word put inside a licence link, an excerpt of another host's pages or
    outside the fixtures, one no README line names, one not committed or a symbolic link, a note other than the one read (the
    review's endings added to it, a space changed) and a note that does not quote the passage."""
    host = "maker.example"
    for passage, footer, name, beside_text in GRANTED_LINKS:
        evidence, root, note = on_record(tmp_path / f"g{len(name)}{len(footer)}", host, passage, footer, beside=beside_text)
        verdict = grant_verdict(host, note, evidence, root)
        assert verdict.granted and verdict.passage == passage and f"links {name}, in " in verdict.why, passage
    for i, (passage, footer, why) in enumerate(REFUSED_LINKS):
        evidence, root, note = on_record(tmp_path / f"r{i}", host, passage, footer)
        verdict = grant_verdict(host, note, evidence, root)
        assert not verdict.granted and verdict.passage == passage and f"'{passage}' is no grant: " in verdict.why and why in verdict.why, (passage, verdict.why)
    for i, wait in enumerate(REVIEW_WAITS + OWN_WAITS):  # a waiting word inside a licence link: no licence link whole
        passage = f"{LINK}>{wait}"
        evidence, root, note = on_record(tmp_path / f"w{i}", host, passage, f"<footer><a {passage}</a></footer>")
        assert not grant_verdict(host, note, evidence, root).granted, wait
    evidence, root, note = on_record(tmp_path / "base", host, LINK)
    assert grant_verdict(host, note, evidence, root).granted
    for later in ENDED_LATER:
        assert "the note is not the one read" in grant_verdict(host, f"{note} {later}", evidence, root).why, later
    assert "the note is not the one read" in grant_verdict(host, note.replace(" ", "  ", 1), evidence, root).why
    quoting_nothing = {host: dataclasses.replace(evidence[host], note="The footer links its licence.")}
    assert "the note does not quote it" in grant_verdict(host, "The footer links its licence.", quoting_nothing, root).why
    beside, beside_root, beside_note = on_record(tmp_path / "beside", host, LINK, f"<footer><p>Copyright 2026 A Maker. <a {LINK}></a></p></footer>",
                                                 beside="Copyright 2026 A Maker.")
    assert grant_verdict(host, beside_note, beside, beside_root).granted
    for whole in (f"Theme by Foo <a {LINK}></a>", f"<a {LINK}></a> Photographs excepted.", f"<a {LINK}></a>"):  # a page of no element: the page holds the link
        bare, bare_root, bare_note = on_record(tmp_path / f"bare{len(whole)}", host, LINK, whole=whole)
        assert grant_verdict(host, bare_note, bare, bare_root).granted is (whole == f"<a {LINK}></a>"), whole
    unquoted = {host: dataclasses.replace(beside[host], note=f"The footer reads '{LINK}'.")}
    assert "and what stands beside it, 'Copyright 2026 A Maker.'" in grant_verdict(host, f"The footer reads '{LINK}'.", unquoted, beside_root).why
    other, other_root, other_note = on_record(tmp_path / "other", host, LINK, folder="reseller.example")
    assert "is not an excerpt of a capture of maker.example's own pages" in grant_verdict(host, other_note, other, other_root).why
    www, www_root, www_note = on_record(tmp_path / "www", host, LINK, folder="www.maker.example")
    assert grant_verdict(host, www_note, www, www_root).granted
    for excerpt in ("catalog_data/raw/maker.example/terms.html", "/tmp/terms_excerpt.html", "tests_scrape/fixtures/maker.example/../terms.html",
                    "tests_scrape/fixtures/terms_excerpt.html"):
        moved = {host: dataclasses.replace(evidence[host], excerpt=excerpt)}
        assert "is not an excerpt of a capture of maker.example's own pages" in grant_verdict(host, note, moved, root).why, excerpt
    unnamed, unnamed_root, unnamed_note = on_record(tmp_path / "unnamed", host, LINK, readme=False)
    assert "names maker.example/terms_excerpt.html" in grant_verdict(host, unnamed_note, unnamed, unnamed_root).why
    missing = {host: dataclasses.replace(evidence[host], excerpt="tests_scrape/fixtures/maker.example/gone.html")}
    assert "is not a committed file" in grant_verdict(host, note, missing, root).why
    linked = root / "tests_scrape" / "fixtures" / host / "linked.html"
    linked.symlink_to(root / "tests_scrape" / "fixtures" / host / "terms_excerpt.html")
    (root / "tests_scrape" / "fixtures" / "README.md").write_text(f"| `{host}/terms_excerpt.html` | synthetic |\n| `{host}/linked.html` | synthetic |\n")
    assert "is not a committed file" in grant_verdict(host, note, {host: dataclasses.replace(evidence[host], excerpt=f"tests_scrape/fixtures/{host}/linked.html")}, root).why
    assert BADGE == "Creative Commons License" and set(PUBLIC_LICENCES.values()) == {
        *(f"CC BY {v}" for v in ("1.0", "2.0", "2.5", "3.0", "4.0")), *(f"CC BY-SA {v}" for v in ("1.0", "2.0", "2.5", "3.0", "4.0")), "CC0 1.0"}


def test_ardupilots_real_grant_holds_only_as_read(tmp_path):
    """The ardupilot.org row on temporary registers: its note with any of the review's endings added, its passage quoted by a note that
    gives it to a reseller or an old page: each fails the check, the verdict quoting the passage. In a copy of the fixtures, words put
    beside the excerpt's licence link leave the grant in doubt. The register as it stands passes."""
    note = Register().rules["ardupilot.org"].note
    assert ungranted_commercial_rows(Register(register_with(tmp_path, **{"ardupilot.org": {"note": note}}))) == []
    for later in ENDED_LATER:
        reg = Register(register_with(tmp_path, **{"ardupilot.org": {"note": f"{note} {later}"}}))
        assert ungranted_commercial_rows(reg) == ["ardupilot.org"], later
        assert f"'{ARDUPILOT_GRANT}' is no grant: the note is not the one read" in grant_verdict("ardupilot.org", reg.rules["ardupilot.org"].note).why
    for told in (f"A reseller page says '{ARDUPILOT_GRANT}'.", f"The old page read '{ARDUPILOT_GRANT}' until 2024.", f"Another site's footer: '{ARDUPILOT_GRANT}'."):
        assert ungranted_commercial_rows(Register(register_with(tmp_path, **{"ardupilot.org": {"note": told}}))) == ["ardupilot.org"], told
    root = tmp_path / "root"  # the committed excerpt with words put beside the link, in a copy of the fixtures
    shutil.copytree(REPO_ROOT / "tests_scrape" / "fixtures" / "ardupilot.org", root / "tests_scrape" / "fixtures" / "ardupilot.org")
    shutil.copy(REPO_ROOT / "tests_scrape" / "fixtures" / "README.md", root / "tests_scrape" / "fixtures" / "README.md")
    page = root / "tests_scrape" / "fixtures" / "/".join(ARDUPILOT_EXCERPT)
    assert grant_verdict("ardupilot.org", note, root=root).granted
    text = page.read_text()
    for put in ("Photographs excepted. ", "<b>Text only</b>", "<!-- until 2025 -->"):
        page.write_text(text.replace("&#169; Copyright 2024, ArduPilot Dev Team.</p>", f"&#169; Copyright 2024, ArduPilot Dev Team.{put}</p>", 1))
        assert "the link stands beside" in grant_verdict("ardupilot.org", note, root=root).why, put


def test_the_rows_without_a_quoted_grant_read_unknown_and_say_why():
    """Each row this package set to unknown says why in its note; KDE Direct's reads its clause, a permission for one purpose, as no
    grant, and waits on no one's answer."""
    reg = Register()
    for host, why in SET_UNKNOWN.items():
        row = reg.rules[host]
        assert row.licence is Licence.UNKNOWN and why in row.note and "unknown" in row.note, host
    assert not any("GAT-013" in (r.note or "") for r in reg.rules.values())


def test_the_quoted_notice_is_the_publishers_own_text():
    """The raw.githubusercontent.com row quotes the notice the committed config.h prints across its comment lines (the published file
    byte for byte, CAT-029): no grant the check reads, and a unified target prints none, so the row reads unknown."""
    header = (ENGINE_FW / "SPEEDYBEEF405V4_config.h").read_text()
    row = Register().rules["raw.githubusercontent.com"]
    assert GPL_NOTICE in quoted_passages(row.note) and row.licence is Licence.UNKNOWN
    assert not grant_verdict("raw.githubusercontent.com", row.note).granted
    assert " * Betaflight is free software. You can redistribute this software\n * and/or modify" in header  # wrapped in the file as published
    assert prints_the_notice(header) and not prints_the_notice(fixture_text("raw.githubusercontent.com", "HBRO-KAKUTEH7.config"))


def test_the_ardupilot_grant_is_in_its_committed_excerpt():
    """The excerpt of the board page keeps the page's footer: the licence link the ardupilot.org row quotes and the copyright line
    beside it, between omitted-passage markers after the article; its README line names the capture and the block. The article the
    adapter reads ends at the footer, as on the page."""
    page = fixture_text(*ARDUPILOT_EXCERPT)
    assert page.count(ARDUPILOT_GRANT) == 1 and "&#169; Copyright 2024, ArduPilot Dev Team.</p>" in page
    assert page.index('itemprop="articleBody"') < page.index("<footer>") < page.index(ARDUPILOT_GRANT) < page.index("</footer>")
    line = next(r for r in (REPO_ROOT / "tests_scrape" / "fixtures" / "README.md").read_text().splitlines() if f"`{'/'.join(ARDUPILOT_EXCERPT)}`" in r)
    assert "636c19d0" in line and 'role="contentinfo"' in line and "SCR-048" in line
    assert GRANT_EVIDENCE["ardupilot.org"].excerpt == "tests_scrape/fixtures/" + "/".join(ARDUPILOT_EXCERPT)


@on_the_ardupilot_captures
def test_the_ardupilot_excerpt_keeps_its_capture_footer():
    """On the machine that holds the captures: the board page of 2026-10-10 is the file CaptureStore filed (its sha256 is its name),
    and the excerpt's footer block, between its omitted-passage markers, is in it once, after the page's one footer start tag."""
    capture = ARDUPILOT_CAPTURES / f"{ARDUPILOT_BOARD_SHA}.html"
    body = capture.read_bytes()
    assert hashlib.sha256(body).hexdigest() == ARDUPILOT_BOARD_SHA
    pieces = fixture_bytes(*ARDUPILOT_EXCERPT).split(OMITTED.encode())
    footer = pieces[1]
    assert len(pieces) == 3 and pieces[0].endswith(b"          <footer>") and footer.startswith(b'  <div role="contentinfo">') and body.count(footer) == 1
    assert body.index(b"          <footer>") < body.index(footer)


@on_the_ardupilot_captures
def test_the_ardupilot_grant_is_on_every_saved_page():
    """The ardupilot.org row quotes the licence link of the pages' footer: it is on every page saved (174 captures of 172 pages on
    2026-10-10 and 2026-11-07, and any saved since), the newest capture of each page among them, beside the copyright line the row
    quotes. A page saved without it would say the grant ended."""
    rows = [r for r in index_rows(ARDUPILOT_CAPTURES) if r["url"].endswith(".html")]
    pages = sorted({r["sha256"] for r in rows})
    newest = {r["url"]: r["sha256"] for r in sorted(rows, key=lambda r: r["fetched_at"])}
    assert len(pages) >= 174 and len(newest) >= 172 and set(newest.values()) <= set(pages)
    for sha in pages:
        body = (ARDUPILOT_CAPTURES / f"{sha}.html").read_bytes()
        assert ARDUPILOT_GRANT.encode() in body and "© Copyright 2024, ArduPilot Dev Team." in htmllib.unescape(body.decode("utf-8", "replace")), sha


def test_adapters_and_records_follow_the_rows():
    """An adapter that leaves the licence unknown lets each record take its row's: unknown now on every host this package changed, KDE
    Direct's own pages and its files on cdn.shopify.com among them. PX4 and Betaflight declare their rows' unknown, ArduPilot its row's
    commercial_ok. A Betaflight record carries the row's unknown whether its file prints the notice or not."""
    reg = Register()
    for name in ("tmotor", "tmotor_uav", "apc", "kde", "kde_store", "emax", "px4_hw", "betaflight_targets", "happymodel"):
        assert REGISTRY[name].licence is Licence.UNKNOWN, name
    assert REGISTRY["ardupilot_hw"].licence is Licence.COMMERCIAL_OK is reg.rule_for_host("ardupilot.org").licence
    urls = ("https://store.tmotor.com/product/a-motor.html", "https://uav-en.tmotor.com/2026/a_0101/1.html", "https://en.tmotor.com/uploadfile/2026/0101/a.jpg",
            "https://www.apcprop.com/files/PER3_10x45MR.dat", KDE_FILE, "https://www.kdedirect.com/products/a-motor", PX4_PAGE,
            "https://www.happymodel.cn/index.php/2026/01/01/a-part/")
    for url, expected in [*((u, Licence.UNKNOWN) for u in urls), ("https://ardupilot.org/copter/docs/common-a-board.html", Licence.COMMERCIAL_OK)]:
        rec = CandidateRecord(category="motor", brand="A", mpn="M-1", name="A M-1", source=make_source(url, "A", PublisherClass.MANUFACTURER))
        apply_rule(rec, reg.check(url))
        assert rec.source.licence is expected, url
    page = fixture_bytes("docs.px4.io", "pixhawk6c_excerpt.html")
    assert PX4.parse_specs(capture(PX4_PAGE, "text/html"), page, "flight_controller", "PIXHAWK6C").source.licence is Licence.UNKNOWN
    row = reg.rule_for_host("raw.githubusercontent.com")
    h = BETAFLIGHT.parse_specs(capture(HEADER_URL), (ENGINE_FW / "SPEEDYBEEF405V4_config.h").read_bytes(), "flight_controller", "SPEEDYBEEF405V4")
    u = BETAFLIGHT.parse_specs(capture(UNIFIED_URL), fixture_bytes("raw.githubusercontent.com", "HBRO-KAKUTEH7.config"), "flight_controller", "KAKUTEH7")
    for rec in (h, u):
        apply_rule(rec, row)
        assert rec.source.licence is Licence.UNKNOWN, rec.source.url


def test_promote_gives_every_stored_source_its_rows_licence(tmp_path, capsys):
    """The stored candidates keep the licence each source was filed with: files written while their rows read commercial_ok still read
    it, Happymodel's 25 among them, with Betaflight's, KDE Direct's, T-Motor's, APC's and PX4's, whatever a later re-read of the same
    pages filed. Promote registers each with its row's licence: in the catalogue it writes no source carries commercial_ok but
    ArduPilot's, whose row quotes its licence, eCalc's sources keep their row's private use, the run reports how many licences changed,
    and the stored files are left as they were. Promote reads the stored directory itself: it holds a record the schema refuses and skips
    one that names no brand or MPN (CAT-038), and every source of every file reaches the catalogue it writes."""
    reg = Register()
    files = sorted(CANDIDATES.glob("*.json"))
    before = {p.name: sha256(p) for p in files}
    filed: dict[str, Source] = {}
    for path in files:  # in name order, as promote reads them: a source filed twice carries its later filing
        filed.update((s.id, s) for s in read_candidates(path)[0])
    happy, _ = read_candidates(CANDIDATES / HAPPYMODEL_FILED)
    assert len(happy) == 25 and {s.licence for s in happy} == {Licence.COMMERCIAL_OK} and reg.rule_for_host("www.happymodel.cn").licence is Licence.UNKNOWN
    def granted_then(s: Source) -> bool:  # filed as commercial_ok where no row grants it now
        return s.licence is Licence.COMMERCIAL_OK and getattr(rule_for_url(s.url, reg.rules), "licence", Licence.UNKNOWN) is Licence.UNKNOWN
    stale = {sid for sid, s in filed.items() if granted_then(s)}  # each source's newest filing
    hosts = {(urlsplit(s.url).hostname or "").removeprefix("www.") for path in files for s in read_candidates(path)[0] if granted_then(s)}
    assert {"happymodel.cn", "raw.githubusercontent.com", "kdedirect.com", "cdn.shopify.com", "store.tmotor.com", "apcprop.com", "docs.px4.io"} <= hosts
    assert ingest_main(["promote", "--candidates", str(CANDIDATES), "--out", str(tmp_path / "sourced")]) == 0
    report = capsys.readouterr().out
    written = {s["id"]: s for s in json.loads((tmp_path / "sourced" / "sources.json").read_text())}
    assert set(written) == set(filed)
    assert all(s["licence"] == licence_from_register(filed[sid], reg.rules).value for sid, s in written.items())
    assert {sid for sid in stale if written[sid]["licence"] == "unknown"} == stale and all(written[s.id]["licence"] == "unknown" for s in happy)
    assert {urlsplit(s["url"]).hostname for s in written.values() if s["licence"] == "commercial_ok"} == {"ardupilot.org"}
    assert {s["licence"] for s in written.values() if urlsplit(s["url"]).hostname == "www.ecalc.ch"} == {"private_use"}
    assert f"commercial_ok -> unknown {len(stale)}" in report.split("licences from the access register: ")[1].splitlines()[0]
    assert {p.name: sha256(p) for p in files} == before


def test_a_licence_filed_under_an_older_row_follows_the_row(tmp_path, capsys):
    """A candidates file written while a row read commercial_ok keeps that licence; once the row reads unknown, promote writes unknown,
    and a source the catalogue already holds follows the row at the next promote with no candidate naming it. A row that reads private_use
    gives private use; a source filed as private_use keeps it where its row reads unknown (unknown would let it ship in a public
    catalogue, whose audit flags private use only) and takes the licence of a row that grants. A source no row covers carries unknown.
    KRC's own thrust-stand run, filed as `ingest measured` files it (publisher class measured_inhouse, a file:/// URL), keeps its own
    licence under every register; a source filed with that class on a web host, or at a file:// URL that names a publisher's host, is not
    KRC's file and follows its host's row like any other: commercial_ok while the row granted, unknown once it does not. The candidates
    files are not changed. Hosts, parts, rows and the thrust-stand run are synthetic."""
    grant = "The terms grant: 'you may copy the data for any purpose' (synthetic)."
    old = Register(register_with(tmp_path, "old.json", **{"maker.example": {"licence": "commercial_ok", "note": grant}, "calc.example": {"licence": "private_use"},
                                                           "other.example": {"licence": "unknown"}}))
    new = register_with(tmp_path, "new.json", **{"maker.example": {"licence": "unknown"}, "calc.example": {"licence": "unknown"},
                                                 "other.example": {"licence": "commercial_ok", "note": grant}})

    def filed(url: str, licence: Licence = Licence.UNKNOWN, publisher_class: PublisherClass = PublisherClass.MANUFACTURER) -> Source:
        rec = CandidateRecord(category="motor", brand="A Maker", mpn="M-1", name="A motor", source=make_source(url, "A Maker", publisher_class, licence))
        apply_rule(rec, old.rule_for_host(urlsplit(url).hostname or ""))  # the row at crawl time fills a licence the parser left unknown
        assert rec.source is not None
        return rec.source

    run = tmp_path / "run-1.csv"  # a synthetic thrust-stand run
    run.write_text("throttle,thrust_g,current_a,voltage_v\n0.5,1200,4.1,25.0\n1.0,3600,19.0,24.2\n")
    stand = import_thrust_stand(run, "A Maker", "M-1", "10x4.5x2", measured_by="A Tester", measured_on=date(2026, 11, 1))[1]
    assert (stand.publisher_class, urlsplit(stand.url).scheme, stand.licence) == (PublisherClass.MEASURED_INHOUSE, "file", Licence.COMMERCIAL_OK)
    disguised = stand.model_copy(update={"id": "src-disguised", "url": "file://www.maker.example/files/run-1.csv"})  # a file URL naming a publisher's host
    assert licence_from_register(stand, Register(new).rules) is Licence.COMMERCIAL_OK and licence_from_register(disguised, Register(new).rules) is Licence.UNKNOWN
    srcs = {"maker": filed("https://www.maker.example/products/m-1"), "calc": filed("https://calc.example/m-1"),
            "other": filed("https://www.other.example/files/m-1.pdf", Licence.PRIVATE_USE), "nowhere": filed("https://nowhere.example/m-1", Licence.COMMERCIAL_OK),
            "stand": stand, "posing": filed("https://www.maker.example/files/run-1.csv", Licence.COMMERCIAL_OK, PublisherClass.MEASURED_INHOUSE)}
    cand = tmp_path / "candidates"
    cand.mkdir()
    (cand / "a_20261101T000000.json").write_text(json.dumps({"sources": [s.model_dump(mode="json") for s in srcs.values()], "components": []}))
    stored = read_candidates(cand / "a_20261101T000000.json")[0]
    assert [s.licence.value for s in stored] == ["commercial_ok", "private_use", "private_use", "commercial_ok", "commercial_ok", "commercial_ok"]  # as filed under the old rows
    before = sha256(cand / "a_20261101T000000.json")
    out = tmp_path / "sourced"

    def licences() -> dict[str, str]:
        by_id = {s["id"]: s["licence"] for s in json.loads((out / "sources.json").read_text())}
        return {k: by_id[s.id] for k, s in srcs.items()}

    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(out), "--register", str(old.path)]) == 0
    assert licences() == {"maker": "commercial_ok", "calc": "private_use", "other": "private_use", "nowhere": "unknown", "stand": "commercial_ok", "posing": "commercial_ok"}
    assert "licences from the access register: 1 changed (commercial_ok -> unknown 1)" in capsys.readouterr().out
    assert ingest_main(["promote", "--candidates", str(cand), "--out", str(tmp_path / "again"), "--register", str(new)]) == 0
    assert "licences from the access register: 4 changed (commercial_ok -> unknown 3, private_use -> commercial_ok 1)" in capsys.readouterr().out
    empty = tmp_path / "none"
    empty.mkdir()
    assert ingest_main(["promote", "--candidates", str(empty), "--out", str(out), "--register", str(new)]) == 0  # the catalogue's own sources follow
    assert licences() == {"maker": "unknown", "calc": "private_use", "other": "commercial_ok", "nowhere": "unknown", "stand": "commercial_ok", "posing": "unknown"}
    assert "licences from the access register: 3 changed (commercial_ok -> unknown 2, private_use -> commercial_ok 1)" in capsys.readouterr().out
    assert sha256(cand / "a_20261101T000000.json") == before


def test_only_a_file_url_without_a_host_is_krcs_own_measurement(tmp_path):
    """KRC's own thrust-stand run, filed as `ingest measured` files it (publisher class measured_inhouse, file:///<path>), keeps its
    licence. The same run at a file URL that names a host, one no row covers, localhost, or a user name, is not shown to be KRC's own
    file: it takes the licence of the row that covers its host, unknown where none does. A web URL no row covers gives unknown too.
    The run and the hosts are synthetic."""
    run = tmp_path / "run-1.csv"
    run.write_text("throttle,thrust_g,current_a,voltage_v\n0.5,1200,4.1,25.0\n1.0,3600,19.0,24.2\n")
    stand = import_thrust_stand(run, "A Maker", "M-1", "10x4.5x2", measured_by="A Tester", measured_on=date(2026, 11, 1))[1]
    assert urlsplit(stand.url).netloc == "" and stand.licence is Licence.COMMERCIAL_OK
    rules = Register().rules
    assert licence_from_register(stand, rules) is Licence.COMMERCIAL_OK
    path = urlsplit(stand.url).path
    for url in (f"file://www.unlisted.example{path}", f"file://unlisted.example{path}", f"file://localhost{path}", f"file://someone@{path}",
                f"file://someone@unlisted.example{path}", f"file://unlisted.example:8080{path}", "https://unlisted.example/files/run-1.csv"):
        moved = stand.model_copy(update={"url": url})
        assert rule_for_url(url, rules) is None and licence_from_register(moved, rules) is Licence.UNKNOWN, url
    for url in (f"file://ardupilot.org{path}", f"file://someone@www.ardupilot.org{path}"):  # a host a row covers takes that row's licence
        assert licence_from_register(stand.model_copy(update={"url": url}), rules) is rules["ardupilot.org"].licence, url


def test_the_served_catalogue_carries_its_rows_licences(tmp_path):
    """The committed catalogue is what promote writes under the register as it stands: each source of catalog_data/sourced carries its
    row's licence (KDE Direct's page and datasheet and the T-Motor page: unknown), and promote over a copy with no candidates changes no
    licence."""
    reg = Register()
    stored = json.loads((SOURCED / "sources.json").read_text())
    assert stored and all(s["licence"] == licence_from_register(Source.model_validate(s), reg.rules).value for s in stored)
    kde_and_tmotor = [s for s in stored if urlsplit(s["url"]).hostname in ("www.kdedirect.com", "cdn.shopify.com", "store.tmotor.com")]
    assert kde_and_tmotor and {s["licence"] for s in kde_and_tmotor} == {"unknown"}
    copy = tmp_path / "sourced"
    shutil.copytree(SOURCED, copy)
    empty = tmp_path / "none"
    empty.mkdir()
    assert ingest_main(["promote", "--candidates", str(empty), "--out", str(copy)]) == 0
    assert {s["id"]: s["licence"] for s in json.loads((copy / "sources.json").read_text())} == {s["id"]: s["licence"] for s in stored}


def test_gated_sources_declare_their_rows_licence():
    """A gated source declares the licence of its own register row, or unknown when it names none: the image transcriber's tables carry
    the licence of the page they come from (the T-Motor rows: unknown), Keepa's listings the amazon.com row's (unknown), and AliExpress
    has no row; eCalc keeps its row's private use. The consistency check fails each of the three as it read before (commercial_ok), and a
    private-use declaration with no row behind it."""
    reg = Register()
    assert {g.key: (g.licence, g.register_host) for g in GATED} == {"ecalc": ("private_use", "ecalc.ch"), "anthropic_api": ("unknown", None),
                                                                     "keepa": ("unknown", "amazon.com"), "aliexpress": ("unknown", None)}
    assert reg.rule_for_host("ecalc.ch").licence is Licence.PRIVATE_USE and reg.rule_for_host("amazon.com").licence is Licence.UNKNOWN
    assert gated_licence_mismatches(reg) == []
    before = [dataclasses.replace(gated_source(k), licence="commercial_ok") for k in ("anthropic_api", "keepa", "aliexpress")]
    assert gated_licence_mismatches(reg, before) == ["anthropic_api", "keepa", "aliexpress"]
    assert gated_licence_mismatches(reg, [dataclasses.replace(gated_source("ecalc"), register_host=None)]) == ["ecalc"]
