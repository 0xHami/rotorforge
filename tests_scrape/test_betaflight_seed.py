"""Package betaflight-seed (SCR-045) on saved inputs: betaflight/config's headers seeded from GitHub's recursive tree listing (`CONFIG_TREE`,
every path in one request), next to the unified-targets seed. The tree excerpt (fixtures/api.github.com/betaflight-config_tree_excerpt.json)
holds 37 of the 1,437 entries the listing returned on 2026-11-07, each byte for byte: the repository's own files and folders, then the
manufacturer folder, board folder and every file of seven boards, among them the four other files board folders hold (config.c, two
config.mk, a linker script) and the one board folder whose name carries a hyphen (LMNR/LUXHDAIO-G4). The unified-targets listing excerpt,
the board folder's contents listing, the repository record, the Kakute H7 unified target and the SpeedyBee header are the firmware rounds'
saved files. Nothing here opens the network (the conftest blocks sockets)."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from rotorforge_engine.catalog.ingest.base import read_candidates
from rotorforge_scrape import jobs
from rotorforge_scrape.access import Register
from rotorforge_scrape.adapters import adapter_for_url
from rotorforge_scrape.adapters.databases import BETAFLIGHT
from rotorforge_scrape.adapters.databases.betaflight import CONFIG_TREE, LISTING
from rotorforge_scrape.frontier import Frontier

from .fakes import FakeSession, fixture_bytes, fixture_text, make_runtime

NOW = datetime(2026, 11, 7, 23, 0, tzinfo=UTC)
TREE = ("api.github.com", "betaflight-config_tree_excerpt.json")
UNIFIED_LISTING = ("api.github.com", "unified-targets_configs_default_excerpt.json")
BOARD_FOLDER = ("api.github.com", "betaflight-config_configs_SPBE_SPEEDYBEEF405V4.json")
CONFIGS = "https://api.github.com/repos/betaflight/config/contents/configs"
RAW = "https://raw.githubusercontent.com/betaflight/config/master/"
BF_HEADER = RAW + "configs/SPBE/SPEEDYBEEF405V4/config.h"
KAKUTE_UNIFIED = "https://raw.githubusercontent.com/betaflight/unified-targets/master/configs/default/HBRO-KAKUTEH7.config"
KAKUTE_HEADER = RAW + "configs/HBRO/KAKUTEH7/config.h"
ENGINE_FW = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "ingest" / "firmware"  # the real SpeedyBee header lives with the engine's parser fixtures
# the seven boards of the excerpt in the listing's order, as <manufacturer folder>/<board folder>
BOARDS = ["ARKE/ARK_FPV", "CUST/OPENN657V1", "HBRO/KAKUTEH7", "LMNR/LUXHDAIO-G4", "RASP/RASPBERRY_PI_UAVFC", "SPBE/SPEEDYBEEF405V4", "ZEXM/ZEX_ATHENA_STD_PRO"]


def tree() -> dict:
    return json.loads(fixture_bytes(*TREE))


def is_header(entry: dict) -> bool:
    return entry["type"] == "blob" and entry["path"].rsplit("/", 1)[-1] == "config.h"


def meta(path: str) -> dict:
    """What a header's path names: configs/<MFR>/<BOARD>/config.h → the manufacturer id and the board name."""
    _, mfr, board, _ = path.split("/")
    return {"category": "flight_controller", "mpn": board, "manufacturer_id": mfr, "title": f"{mfr}/{board}/config.h"}


def git_blob(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def test_the_tree_excerpt_files_one_record_per_config_h_with_the_board_from_the_path():
    """SCR-045: every `configs/<MFR>/<BOARD>/config.h` blob of the saved listing is filed once, in the listing's order, at its raw URL on the
    branch the seed lists (the repository's default branch), with the manufacturer folder as the id and the board folder as the MPN; the
    hyphen in LUXHDAIO-G4 stays. The SPEEDYBEEF405V4 record is the very record the board folder's contents listing files."""
    body = fixture_text(*TREE)
    data = json.loads(body)
    assert list(data) == ["sha", "url", "tree", "truncated"] and data["truncated"] is False and data["url"].endswith(f"/git/trees/{data['sha']}")
    assert len(data["tree"]) == 37 and all(e["url"].endswith(f"/git/{e['type']}s/{e['sha']}") for e in data["tree"])
    headers = [e["path"] for e in data["tree"] if is_header(e)]
    assert headers == [f"configs/{b}/config.h" for b in BOARDS]
    filed = BETAFLIGHT.index_entries(body, CONFIG_TREE)
    assert filed == [(RAW + p, meta(p)) for p in headers]
    sp = (BF_HEADER, {"category": "flight_controller", "mpn": "SPEEDYBEEF405V4", "manufacturer_id": "SPBE", "title": "SPBE/SPEEDYBEEF405V4/config.h"})
    assert sp in filed and BETAFLIGHT.index_entries(fixture_text(*BOARD_FOLDER), CONFIGS + "/SPBE/SPEEDYBEEF405V4") == [sp]
    assert (RAW + "configs/LMNR/LUXHDAIO-G4/config.h", {"category": "flight_controller", "mpn": "LUXHDAIO-G4", "manufacturer_id": "LMNR",
                                                         "title": "LMNR/LUXHDAIO-G4/config.h"}) in filed
    assert BETAFLIGHT.target_of("configs/LMNR/LUXHDAIO-G4/config.h") == ("LMNR", "LUXHDAIO-G4")
    assert all(BETAFLIGHT.is_product_url(u) and adapter_for_url(u).name == "betaflight_targets" and BETAFLIGHT.mpn_of(u) == m["mpn"] for u, m in filed)
    repo = json.loads(fixture_bytes("api.github.com", "betaflight-config_repo.json"))
    assert all(u.startswith(f"https://raw.githubusercontent.com/{repo['full_name']}/{repo['default_branch']}/configs/") for u, _ in filed)


def test_the_listed_header_is_the_saved_file():
    """The tree names the SpeedyBee header by git blob id and size: the board folder's contents listing, an independent request, gives the
    same pair, and the engine's fixture hashes to it. The record the seed files is the file the header tests read."""
    entry = next(e for e in tree()["tree"] if e["path"] == "configs/SPBE/SPEEDYBEEF405V4/config.h")
    listed = json.loads(fixture_bytes(*BOARD_FOLDER))[0]
    data = (ENGINE_FW / "SPEEDYBEEF405V4_config.h").read_bytes()
    assert entry["sha"] == listed["sha"] == git_blob(data) == "40446e721c438a25f26e39b20c6f57d7eaeb3fcc"
    assert entry["size"] == listed["size"] == len(data) == 3396 and entry["mode"] == "100644"


def test_folders_and_other_files_file_nothing():
    """The 30 entries of the excerpt that are not a header file nothing, each alone in the listing: 17 folders (the repository's own, `configs`,
    seven manufacturer and seven board folders) and 13 other files (the repository's own files and workflows, ARK_FPV's config.c, the
    config.mk of OPENN657V1 and RASPBERRY_PI_UAVFC, and the latter's linker script). A header path outside the layout files nothing either:
    the saved SpeedyBee entry moved one folder too shallow, one too deep, under another root and without its manufacturer folder, and the
    same path as a folder entry (all five synthetic)."""
    data = tree()
    rest = [e for e in data["tree"] if not is_header(e)]
    assert len(rest) == 30 and Counter(e["type"] for e in rest) == {"tree": 17, "blob": 13}
    assert [e["path"] for e in rest if e["type"] == "blob" and e["path"].startswith("configs/")] == [
        "configs/ARKE/ARK_FPV/config.c", "configs/CUST/OPENN657V1/config.mk", "configs/RASP/RASPBERRY_PI_UAVFC/config.mk", "configs/RASP/RASPBERRY_PI_UAVFC/pico_flash_mem.ld"]
    for e in rest:
        assert BETAFLIGHT.index_entries(json.dumps({**data, "tree": [e]}), CONFIG_TREE) == [], e["path"]
    assert len(BETAFLIGHT.index_entries(json.dumps(data), CONFIG_TREE)) == sum(map(is_header, data["tree"])) == 7
    sp = next(e for e in data["tree"] if e["path"] == "configs/SPBE/SPEEDYBEEF405V4/config.h")
    for path in ("configs/SPBE/config.h", "configs/SPBE/SPEEDYBEEF405V4/docs/config.h", "docs/configs/SPBE/SPEEDYBEEF405V4/config.h", "configs/SPEEDYBEEF405V4/config.h"):
        assert BETAFLIGHT.index_entries(json.dumps({**data, "tree": [{**sp, "path": path}]}), CONFIG_TREE) == [], path
    assert BETAFLIGHT.index_entries(json.dumps({**data, "tree": [{**sp, "type": "tree"}]}), CONFIG_TREE) == []


def test_the_raw_branch_comes_from_the_trees_seed():
    """Owner, repository and branch of the raw URL come from the trees URL the body answered: the same listing read for another branch's seed
    (synthetic) files that branch's raw URLs with the same names, and read for a contents seed it files nothing. An API error object and a
    body that is not JSON (both synthetic) file nothing for the trees seed."""
    body = fixture_text(*TREE)
    other = BETAFLIGHT.index_entries(body, CONFIG_TREE.replace("/trees/master?", "/trees/next?"))
    assert [u for u, _ in other] == [f"https://raw.githubusercontent.com/betaflight/config/next/configs/{b}/config.h" for b in BOARDS]
    assert [m for _, m in other] == [m for _, m in BETAFLIGHT.index_entries(body, CONFIG_TREE)]
    assert BETAFLIGHT.index_entries(body, LISTING) == [] and BETAFLIGHT.index_entries(body, CONFIGS) == []
    assert BETAFLIGHT.index_entries('{"message": "API rate limit exceeded"}', CONFIG_TREE) == [] and BETAFLIGHT.index_entries("not json", CONFIG_TREE) == []


def test_the_adapter_lists_both_seeds_through_the_api_row():
    """The tree is the second seed, after the unified-targets listing; both sit on api.github.com, whose register row (api_only) lets them
    through, and the note names both."""
    assert BETAFLIGHT.seeds == (LISTING, CONFIG_TREE) and CONFIG_TREE == "https://api.github.com/repos/betaflight/config/git/trees/master?recursive=1"
    assert adapter_for_url(CONFIG_TREE).name == "betaflight_targets" and adapter_for_url(LISTING).name == "betaflight_targets"
    reg = Register()
    assert reg.check(CONFIG_TREE).terms.value == reg.check(LISTING).terms.value == "api_only"
    assert CONFIG_TREE in BETAFLIGHT.note and "unified-targets" in BETAFLIGHT.note and "configs/<MFR>/<BOARD>/config.h" in BETAFLIGHT.note


def test_discover_reads_both_seeds_and_the_unified_targets_still_file(tmp_path):
    """SCR-045 end to end on the saved listings: discovery reads the unified-targets directory, then the tree, one request each, and files the
    seventeen unified targets exactly as the unified listing files them alone, plus one record per header. KAKUTEH7 is in both repositories
    and is filed once per file, under one manufacturer id and board name. Specs then reads the SpeedyBee header and the Kakute H7 unified
    target into candidates through the two parsers; the other records answer 404 here and are gone."""
    sess = FakeSession()
    sess.add(LISTING, 200, fixture_bytes(*UNIFIED_LISTING), "application/json; charset=utf-8")
    sess.add(CONFIG_TREE, 200, fixture_bytes(*TREE), "application/json; charset=utf-8")
    rt = make_runtime(tmp_path, sess, NOW)
    rep = jobs.discover("betaflight_targets", rt=rt)
    assert rep["errors"] == [] and rep["seeds"] == [LISTING, CONFIG_TREE] and sess.urls() == [LISTING, CONFIG_TREE] and rep["added"] == 24
    fr = Frontier(rt.settings.frontier_dir, "betaflight_targets")
    unified = {u: r.meta for u, r in fr.records.items() if r.parent_url == LISTING}
    headers = {u: r.meta for u, r in fr.records.items() if r.parent_url == CONFIG_TREE}
    assert len(fr.records) == len(unified) + len(headers) == 24 and all(r.kind == "product" for r in fr.records.values())
    assert unified == dict(BETAFLIGHT.index_entries(fixture_text(*UNIFIED_LISTING), LISTING)) and len(unified) == 17
    assert unified[KAKUTE_UNIFIED] == {"category": "flight_controller", "mpn": "KAKUTEH7", "manufacturer_id": "HBRO", "title": "HBRO-KAKUTEH7"}
    assert headers == {RAW + f"configs/{b}/config.h": meta(f"configs/{b}/config.h") for b in BOARDS}
    assert headers[KAKUTE_HEADER] == {"category": "flight_controller", "mpn": "KAKUTEH7", "manufacturer_id": "HBRO", "title": "HBRO/KAKUTEH7/config.h"}
    sess.add(BF_HEADER, 200, (ENGINE_FW / "SPEEDYBEEF405V4_config.h").read_bytes(), "text/plain; charset=utf-8")
    sess.add(KAKUTE_UNIFIED, 200, fixture_bytes("raw.githubusercontent.com", "HBRO-KAKUTEH7.config"), "text/plain; charset=utf-8")
    rep = jobs.refresh_specs("betaflight_targets", rt=rt)
    assert rep["fetched"] == 2 and rep["gone"] == 22 and rep["candidates"] == 2 and rep["held"] == [] and rep["errors"] == []
    sources, comps = read_candidates(rep["candidates_file"])
    by_url = {c["datasheet_url"]: c for c in comps}
    sp, kk = by_url[BF_HEADER], by_url[KAKUTE_UNIFIED]
    assert sp["brand"] == "SPBE" and sp["mpn"] == "SPEEDYBEEF405V4" and sp["mcu"] == "STM32F405" and sp["motor_outputs"] == 8 and sp["uarts"] == 6
    assert sp["motor_pins"][:2] == ["B06", "B07"] and '"target_format": "config.h"' in sp["notes"]
    assert kk["brand"] == "HBRO" and kk["mpn"] == "KAKUTEH7" and kk["mcu"] == "STM32H743" and kk["motor_outputs"] == 8 and '"target_format": "unified"' in kk["notes"]
    assert sorted(s.title for s in sources) == ["HBRO-KAKUTEH7.config", "SPBE/SPEEDYBEEF405V4/config.h"] and all(s.publisher == "Betaflight" for s in sources)
