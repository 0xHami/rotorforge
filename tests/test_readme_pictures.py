"""OUT-029: the README's pictures and results are the library's. Every picture under `docs/assets/` is the one `scripts/readme_assets.py`
draws from the records today, self-contained and well formed; the README's results block is the one written from the records; every
picture and record the README links to exists. A number changed in a record and not drawn again fails here.

The pictures are drawn again in memory and compared with the files, so nothing is written by this test."""
from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import readme_assets as ra

from rotorforge_engine.outputs.brand import logo_data, logo_svg
from rotorforge_engine.outputs.card import card_svg

ASSETS = ROOT / "docs" / "assets"
SVG = "{http://www.w3.org/2000/svg}"


@pytest.fixture(scope="module")
def facts() -> dict:
    return ra.library_facts(ROOT)


def _words(text: str) -> str:
    return " | ".join("".join(t.itertext()) for t in ET.fromstring(text).iter(f"{SVG}text"))


def test_the_library_holds_the_seeded_profiles_and_every_design_stands_at_the_confidence_it_asks(facts):
    assert len(facts["profiles"]) == 27 and facts["types"] == 21 and facts["reference"] == 6
    assert facts["profiles_built"] == facts["types_built"] + facts["reference_built"] == sum(1 for d in facts["designs"] if d["origin"] != "generated")
    for d in facts["designs"]:
        assert d["confidence"]["score"] >= d["confidence_asked"] == 0.9, d["id"]
        assert d["verifications"] and d["verifications"][-1]["by"], d["id"]  # none without who verified it
        assert set(d["outputs"].values()) == {"ok"} and d["workshop"]["lines"] > 0, d["id"]
    assert facts["kept"] == facts["by_origin"].get("generated", 0)  # every generated design is in a run's report, and every kept one is a record


def test_every_picture_is_the_one_drawn_from_the_records_today(facts):
    shown = {d["id"]: d for d in facts["designs"]}
    expected = {ASSETS / "designs" / f"{d['id']}.svg": card_svg(d) for d in facts["designs"]}
    expected.update({ASSETS / "designs" / f"{Path(p['file']).stem}.svg": card_svg(p) for p in facts["profiles"] if p["outcome"] != "build"})
    expected.update({ASSETS / "badges" / f"{name}.svg": text for name, text in ra.badges(facts).items()})
    expected.update({ASSETS / "hero.svg": ra.hero_svg(facts, shown["t07-heavy-cinema-hexacopter"]), ASSETS / "logo.svg": logo_svg(), ASSETS / "pipeline.svg": ra.pipeline_svg(facts),
                     ASSETS / "fleet.svg": ra.fleet_svg(facts), ASSETS / "scale.svg": ra.scale_svg(facts)})
    on_disk = {p for sub in ("", "designs", "badges") for p in (ASSETS / sub).glob("*.svg")}
    assert on_disk == set(expected), "run `python scripts/designs.py pictures`: " + ", ".join(sorted(p.name for p in on_disk ^ set(expected)))
    stale = [p.name for p, text in expected.items() if p.read_text() != text + "\n"]
    assert stale == [], f"run `python scripts/designs.py pictures`: {stale[:8]}"


def test_every_picture_is_well_formed_fetches_nothing_and_runs_nothing():
    files = sorted(ASSETS.rglob("*.svg"))
    assert len(files) >= 27 + 8 + 4
    for f in files:
        text = f.read_text()
        root = ET.fromstring(text)
        assert root.tag == f"{SVG}svg" and root.get("role") == "img" and root.get("aria-label"), f.name
        assert not list(root.iter(f"{SVG}script")) and not list(root.iter(f"{SVG}image")) and not list(root.iter(f"{SVG}foreignObject")), f.name
        assert re.findall(r"https?://[^\s\"'<)]+", text) == ["http://www.w3.org/2000/svg"] and "@import" not in text, f.name
        assert "prefers-color-scheme: dark" in text, f.name  # light or dark with the page
        assert "—" not in text and "–" not in text, f.name  # no dash glyph other than a hyphen


def test_the_banner_the_badges_and_the_chart_state_the_librarys_own_numbers(facts):
    hero = _words((ASSETS / "hero.svg").read_text())
    assert f"{facts['profiles_built']} of 27" in hero and f"{facts['by_origin'].get('generated', 0)}" in hero and f"{facts['parts']:,}" in hero
    heavy = next(d for d in facts["designs"] if d["id"] == "t07-heavy-cinema-hexacopter")
    assert f"{heavy['aircraft']['auw_g'] / 1000:.2f} kg" in hero and f"{heavy['confidence']['score'] * 100:.1f} %" in hero and "Heavy cinema hexacopter" in hero
    banner = (ASSETS / "hero.svg").read_text()
    assert "prefers-reduced-motion: reduce" in banner  # the propellers stand still for a reader who asks for less motion
    assert logo_data()["parts"]["body"]["d"] in banner and "@keyframes rfl-spin" in banner and "M12 2v6" not in banner  # the logo, not the former star
    assert (ASSETS / "logo.svg").read_text() == logo_svg() + "\n"
    assert f"{facts['types_built']} of 21" in _words((ASSETS / "badges" / "types.svg").read_text())
    assert f"{facts['reference_built']} of 6" in _words((ASSETS / "badges" / "reference.svg").read_text())
    assert "90 % or more" in _words((ASSETS / "badges" / "confidence.svg").read_text())
    chart = ET.fromstring((ASSETS / "scale.svg").read_text())
    dots = [c for c in chart.iter(f"{SVG}circle") if (c.get("fill") or "").startswith("var(--s-") and c.get("stroke") == "var(--surface)"]
    assert len(dots) == len(facts["designs"])  # one dot for every design, each with its ring of the surface
    words = _words((ASSETS / "scale.svg").read_text())
    for series, n in facts["by_origin"].items():
        assert f"{ra.SERIES[series][2]} ({n})" in words  # the legend names every series with its count
    lightest = min(facts["designs"], key=lambda d: d["aircraft"]["auw_g"])
    assert f"{lightest['aircraft']['auw_g'] / 1000:.2f} kg" in words and "logarithmic" in words
    fleet = _words((ASSETS / "fleet.svg").read_text())
    for d in facts["designs"]:
        if d["origin"] != "generated":
            assert f"{d['aircraft']['auw_g'] / 1000:.2f} kg" in fleet, d["id"]


def test_the_readmes_results_are_written_from_the_records(facts):
    readme = (ROOT / "README.md").read_text()
    assert ra.BEGIN in readme and ra.END in readme
    block = readme[readme.index(ra.BEGIN):readme.index(ra.END) + len(ra.END)]
    assert block == ra.readme_block(facts), "run `python scripts/designs.py pictures`: the README's results are not the records'"
    assert f"**{facts['types_built']} of the 21 types build at 90 % confidence or more**" in block
    for p in facts["profiles"]:  # every profile has its row, a build with its confidence and a refusal with what is possible
        row = next(line for line in block.splitlines() if line.startswith("| ") and p["name"][1:] in line)
        assert (f"**{p['confidence'] * 100:.1f} %**" in row) if p["outcome"] == "build" else ("refused on" in row and p["possible"][1:40] in row), p["name"]
        # who verified it: on its row, or once under its table when the whole table is one verifier's on one day
        assert f"{p['verified_by']}, {p['verified_on']}" in row or f"Every answer in this table was verified by {p['verified_by']} on {p['verified_on']}." in block, p["name"]
    assert "Rotorforge_Reference_Drone_Types.pdf" in readme and (ROOT / "Rotorforge_Reference_Drone_Types.pdf").exists()
    assert "—" not in readme and "–" not in readme


def test_every_picture_and_record_the_readme_links_to_exists():
    readme = (ROOT / "README.md").read_text()
    targets = set(re.findall(r'(?:src|srcset|href)="([^"#:]+)"', readme)) | {t for t in re.findall(r"\]\(([^)#:]+)\)", readme)}
    missing = sorted(t for t in targets if not (ROOT / t).exists())
    assert missing == [], missing
    assert len([t for t in targets if t.startswith("docs/assets/designs/")]) >= 27
    screens = sorted(t for t in targets if t.startswith("docs/assets/screens/"))
    assert len(screens) == 8 and all(t.replace("-dark", "-light") in screens for t in screens)  # every screenshot in the light and the dark theme
