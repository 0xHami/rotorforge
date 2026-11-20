"""Betaflight targets (SCR-016; feeds CAT-016 and CAT-029), in both repository layouts the engine parses (`parse_betaflight_target`):

* unified targets, github.com/betaflight/unified-targets, `configs/default/<MFR>-<BOARD>.config` (Betaflight 4.0 to 4.4): resource lines
  → motor outputs and pins, UARTs; the `# Betaflight / <MCU>` header; the baro, OSD chip and blackbox device the target wires (chip-select
  or card-detect resources) or names as the blackbox device, never from a driver declaration (`#define USE_*`) or a bus setting alone; a
  baro the target turns off (`baro_hardware = NONE`) is not stated, and no IMU is (below). The directory is listed once through the GitHub contents API
  (api.github.com, register terms `api_only`, 60 requests per hour unauthenticated; 433 entries on 2026-10-10) and each target file is
  read from raw.githubusercontent.com. This is the first seed.
* config headers, github.com/betaflight/config (repository record of 2026-11-07: default branch master, GPL-3.0),
  `configs/<MFR>/<BOARD>/config.h` (Betaflight 4.5+): `#define MOTORn_PIN`, `UARTn_TX/RX_PIN`, `FC_TARGET_MCU` and the devices'
  chip-select pins. In either layout a `USE_GYRO_*`, `USE_ACC_*` or `USE_ACCGYRO_*` define is a driver the build supports, never the IMU
  the board carries, one as much as several (the NERO header declares the MPU6500 driver, the board's unified target the ICM20602), so no
  IMU is filed: the drivers and the wired gyros are the reason, in the notes and unmapped (CAT-048). The second seed is GitHub's recursive tree listing of the default branch (`CONFIG_TREE`, SCR-045): every
  path of the repository in one request, where the contents API lists one folder per request (1 + 145 listings and one more per board,
  over the 60 unauthenticated requests an hour). The listing of 2026-11-07 (one request, not truncated) holds 1,437 entries: 145 folders
  under `configs` named by manufacturer id (SPBE, HBRO, MTKS ...), 638 board folders, each with its `config.h`, and four other files in
  board folders (ARKE/ARK_FPV/config.c, two config.mk, a linker script). Each `configs/<MFR>/<BOARD>/config.h` blob is filed at
  `https://raw.githubusercontent.com/betaflight/config/master/<path>`; folders and other files file nothing. A board folder's name may
  hold a hyphen (LMNR/LUXHDAIO-G4, the only one of the 638). A board folder's contents listing files its `config.h` entry at the
  `download_url` the same way. A record at a header's raw URL is parsed with the header parser (the content picks the parser, the path
  names the manufacturer and the board).

Brand is the manufacturer id Betaflight publishes in the file, or the manufacturer folder a header sits in (HBRO, MTKS, SPBE ...), MPN the
board name. Mapping the id to the maker's name needs Betaflight's own manufacturer table (not read yet; see the notes). Pins from a header
are written in the CLI resource form (PB6 → B06), the form the generated CLI uses (OUT-022)."""
from __future__ import annotations

import json
import re

from rotorforge_engine.catalog.ingest.base import CandidateRecord, RawCapture, make_source
from rotorforge_engine.catalog.ingest.firmware_targets import parse_betaflight_target
from rotorforge_engine.schema.provenance import AccessRoute, Derivation, Licence, PublisherClass

from .. import register
from ..base import SourceAdapter
from .firmware_boards import BRAND_NOTE, FC_FIELDS

LISTING = "https://api.github.com/repos/betaflight/unified-targets/contents/configs/default"
CONFIG_TREE = "https://api.github.com/repos/betaflight/config/git/trees/master?recursive=1"  # GitHub's recursive tree listing of betaflight/config: every path in one request
_TARGET = re.compile(r"(?:^|/)([A-Z0-9]{2,4})-([A-Z0-9_]+)\.config(?:$|[?#])", re.I)
_HEADER = re.compile(r"(?:^|/)configs/([A-Z0-9]{2,4})/([A-Z0-9_-]+)/config\.h(?:$|[?#])", re.I)  # a board folder may hold a hyphen (LMNR/LUXHDAIO-G4)
_TREES = re.compile(r"^https://api\.github\.com/repos/([^/?#]+)/([^/?#]+)/git/trees/([^/?#]+)(?:[?#]|$)")  # owner, repository, the branch listed
_UNVERIFIED = (0, [], False)  # no resource lines or pin defines of that kind, no device of that kind wired or named in the file: a missing figure, not a zero


class BetaflightAdapter(SourceAdapter):
    firmware = "betaflight"

    def category_of(self, url=None, product_type=None, title=None, tags=()):
        return "flight_controller"

    def target_of(self, text: str | None) -> tuple[str, str] | None:
        """(manufacturer id, board name) from a target's file name or path: HBRO-KAKUTEH7.config → ('HBRO', 'KAKUTEH7');
        configs/SPBE/SPEEDYBEEF405V4/config.h → ('SPBE', 'SPEEDYBEEF405V4'); configs/LMNR/LUXHDAIO-G4/config.h → ('LMNR', 'LUXHDAIO-G4').
        A folder without its config.h is not a target."""
        if text:
            m = _TARGET.search(text) or _HEADER.search(text)
            if m:
                return m.group(1).upper(), m.group(2).upper()
        return None

    def mpn_of(self, title, sku=None, handle=None):
        for text in (title, handle, sku):
            t = self.target_of(text)
            if t:
                return t[1]
        return None

    def index_entries(self, body: str, seed: str, base: str | None = None) -> list[tuple[str, dict]]:
        """A GitHub listing → one record per target file at its raw URL, named by `target_of`.

        A contents listing (a JSON array) files each file entry at its `download_url`: a `<MFR>-<BOARD>.config` by its name, a `config.h`
        by the manufacturer and board folders in its path. A recursive tree listing (a JSON object with a `tree` array, the `CONFIG_TREE`
        seed) files each blob at `configs/<MFR>/<BOARD>/config.h` at `https://raw.githubusercontent.com/<owner>/<repo>/<branch>/<path>`,
        with owner, repository and branch from the trees URL in `seed`; a tree listing read for a seed that is not a trees URL files nothing.
        Anything else is left out: a directory (a manufacturer or board folder, any tree entry), another file (a stray `.txt`, a file
        without extension, a README, a board folder's config.c, config.mk or linker script), a header outside that layout, an API error
        object. `base` is not read: every URL a listing gives is absolute, and the raw URLs come from the seed. Assumes the trees seed
        names a branch, which raw URLs take (a tree id would not serve), and that a listing GitHub marks
        `truncated` lists only part of the tree, so it files the headers it holds."""
        try:
            data = json.loads(body)
        except ValueError:
            return []
        if isinstance(data, dict) and isinstance(data.get("tree"), list):
            return self._tree_entries(data["tree"], seed)
        if not isinstance(data, list):
            return []
        out = []
        for e in data:
            if not isinstance(e, dict) or e.get("type") != "file":
                continue
            url = e.get("download_url")
            t = self.target_of(e.get("name")) or (self.target_of(url) if url else None)
            if url and t and self.is_product_url(url):
                out.append((url, self._meta(t, header=bool(_HEADER.search(url)))))
        return out

    def _tree_entries(self, tree: list, seed: str) -> list[tuple[str, dict]]:
        """The `tree` array of a recursive tree listing → one record per `configs/<MFR>/<BOARD>/config.h` blob (the path from the
        repository root) at its raw URL on the branch the trees seed lists; nothing when the seed is not a trees URL."""
        m = _TREES.match(seed)
        if not m:
            return []
        owner, repo, branch = m.groups()
        out = []
        for e in tree:
            if not isinstance(e, dict) or e.get("type") != "blob" or not isinstance(e.get("path"), str) or not _HEADER.match(e["path"]):
                continue
            url = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{e['path']}"
            t = self.target_of(url)
            if t and self.is_product_url(url):
                out.append((url, self._meta(t, header=True)))
        return out

    @staticmethod
    def _meta(t: tuple[str, str], header: bool) -> dict:
        """The frontier meta of a target file, the same through every listing: category, the board name as MPN, the manufacturer id and
        the title the file goes by (`SPBE/SPEEDYBEEF405V4/config.h` for a header, `HBRO-KAKUTEH7` for a unified target)."""
        title = f"{t[0]}/{t[1]}/config.h" if header else f"{t[0]}-{t[1]}"
        return {"category": "flight_controller", "mpn": t[1], "manufacturer_id": t[0], "title": title}

    def parse_specs(self, cap: RawCapture, content: bytes, category: str, mpn: str, name: str | None = None) -> CandidateRecord:
        """One target file in either layout → one candidate through the engine's parsers; the content picks the parser. Zero counts (no resource
        lines or pin defines of that kind) are a missing figure, not a measured zero, and are left out, as is a device the file does not wire
        or name (a False boolean); the booleans kept are devices the target's default configuration wires, as published."""
        text = content.decode("utf-8", "replace")
        parsed = parse_betaflight_target(text)
        fmt = parsed["target_format"]
        from_name = self.target_of(cap.url) or (None, None)
        brand = parsed.get("manufacturer_id") or from_name[0] or self.publisher
        board = parsed.get("board_name") or from_name[1] or mpn
        fields = {k: v for k, v in parsed.items() if k in FC_FIELDS and v is not None and v not in _UNVERIFIED}
        unmapped = {k: json.dumps(v) if not isinstance(v, str) else v for k, v in parsed.items() if k not in FC_FIELDS}
        unmapped["target"] = f"{brand}-{board}"
        title = f"{brand}/{board}/config.h" if fmt == "config.h" else f"{brand}-{board}.config"
        src = make_source(cap.url, self.publisher, PublisherClass.FIRMWARE_PROJECT, self.licence, title=title, retrieved_at=cap.fetched_at)
        rec = CandidateRecord(category="flight_controller", brand=brand, mpn=board, name=name or f"{brand}-{board}", fields=fields, derivation=Derivation.STATED,
                              unmapped=unmapped, source=src, capture=cap)
        if fmt == "config.h":
            rec.notes.append(f"Betaflight config.h header {brand}/{board} (betaflight/config layout): motor_outputs and motor_pins count the MOTORn_PIN defines, pins written in the CLI "
                             f"resource form (PB6 → B06); uarts the distinct UARTn with a TX or RX pin (a define naming a port pin; NONE is no pin); mcu from FC_TARGET_MCU; no "
                             f"imus: a USE_GYRO_*, USE_ACC_* or USE_ACCGYRO_* define is a driver the build supports, not the sensor the board carries, one as much as several; "
                             f"has_baro / has_osd / has_blackbox are the devices the header wires a chip-select or card-detect pin for "
                             f"(BARO_CS_PIN, MAX7456_SPI_CS_PIN, FLASH_CS_PIN, SDCARD_SPI_CS_PIN, SDCARD_DETECT_PIN) or names as DEFAULT_BLACKBOX_DEVICE; a driver declaration "
                             f"(USE_BARO*, USE_MAX7456, USE_FLASH*, USE_SDCARD*) or a bus assignment (BARO_I2C_INSTANCE) alone is no fitted device")
        elif fmt == "unified":
            rec.notes.append(f"Betaflight unified target {brand}-{board}: motor_outputs and motor_pins count the MOTOR resources, uarts the SERIAL_TX/RX indices, mcu from the "
                             f"'# Betaflight / <MCU>' header; has_baro / has_osd / has_blackbox are the devices the target wires a chip-select or card-detect resource for "
                             f"(BARO_CS, OSD_CS, FLASH_CS, SDCARD_CS, SDCARD_DETECT) or sets as blackbox_device; a baro turned off by baro_hardware = NONE is not stated; a "
                             f"driver declaration (#define USE_BARO*, USE_MAX7456; USE_GYRO_*, USE_ACC_*, USE_ACCGYRO_*, so no imus) or a bus setting (baro_bustype, "
                             f"baro_i2c_device) alone is no fitted device")
        else:
            rec.notes.append("target layout not recognised (neither a unified-target .config nor a betaflight/config config.h): nothing beyond the firmware is stated")
        if "imus_unread" in parsed:  # the drivers and the wired gyros, also in unmapped (CAT-048)
            rec.notes.append(f"imus not read: {parsed['imus_unread']}")
        dropped = sorted(k for k, v in parsed.items() if k in FC_FIELDS and v in _UNVERIFIED)
        if dropped:
            rec.notes.append(f"left out as unverified (no resource lines or pin defines of that kind, no device of that kind wired or named; a driver declaration or a bus "
                             f"assignment alone is no device): {', '.join(dropped)}")
        rec.notes.append("brand is the manufacturer id Betaflight publishes (HBRO = the id, not the maker's name): " + BRAND_NOTE)
        return rec


BETAFLIGHT = register(BetaflightAdapter(
    name="betaflight_targets", hosts=("raw.githubusercontent.com", "api.github.com"), publisher="Betaflight", kind="database",
    publisher_class=PublisherClass.FIRMWARE_PROJECT, platform="custom", licence=Licence.UNKNOWN, route=AccessRoute.API, seeds=(LISTING, CONFIG_TREE),
    product_url_patterns=(r"raw\.githubusercontent\.com/betaflight/unified-targets/[^?#]+/configs/default/[A-Za-z0-9_-]+\.config$",
                          r"raw\.githubusercontent\.com/betaflight/config/[^?#]+/configs/[A-Za-z0-9]{2,4}/[A-Za-z0-9_-]+/config\.h$"),
    status="built", note="target files (licence unknown, the raw.githubusercontent.com row's: a unified-targets file prints no licence line, SCR-048), "
                         "listed through the GitHub API (api_only, 60 req/h unauthenticated) and read raw, from two seeds: the unified-targets "
                         "directory (433 targets at the live pass 2026-10-10) and betaflight/config's recursive tree listing, every path in one request (1,437 entries "
                         "on 2026-11-07: 638 configs/<MFR>/<BOARD>/config.h headers under 145 manufacturer folders): " + CONFIG_TREE))
