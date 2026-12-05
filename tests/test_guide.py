"""OUT-010: the build guide in Markdown and HTML, for the fibre reference aircraft."""
from rotorforge_engine import RequirementSet
from rotorforge_engine.outputs import guide_html, guide_markdown
from rotorforge_engine.schema import Build


def test_fibre_guide_has_every_section_and_every_part(engine, cat, policy):
    req = RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")
    b = engine.build(req)
    assert isinstance(b, Build)
    md = guide_markdown(b, req, policy, cat, quantity=2)
    assert md.startswith("# Rotorforge build guide")
    for i in range(1, 10):  # eight sections at OUT-010, the ninth (software and simulation) with SIT-010
        assert f"## {i}." in md, f"section {i} missing"
    for p in b.parts:  # every part by name, including the frame spec, which is not a catalogue component
        assert p.name in md, p.name
    assert "Run `" in md and "policy" in md  # run metadata names the engine, policy and catalogue the guide was computed with
    html = guide_html(md, "Rotorforge build guide")
    assert "<h2" in html and "<table>" in html and "<title>Rotorforge build guide</title>" in html
    assert "Synthetic test catalogue" in md and "do not order from it" in html  # a guide computed on the fixture says so (API-017 / WEB-019)


def test_a_bucket_with_no_priced_line_reads_unpriced_in_the_guide(engine, cat, policy):
    """A parts-list bucket none of whose lines has a price has no total (None, never $0): the guide prints 'unpriced' for it and
    names its lines, where it raised on the missing number. On the sourced catalogue the ground kit of every build is such a
    bucket, so no guide was served for any of them."""
    req = RequirementSet(control_system="fibre_human", payload_kg=3, range_km=10, fibre_length_km=10, wind="moderate")
    b = engine.build(req)
    assert isinstance(b, Build)
    priced = guide_markdown(b, req, policy, cat)
    assert "; ground kit $" in priced and "ground kit unpriced" not in priced
    bare = b.model_copy(deep=True)
    kit = [p for p in bare.parts if p.bucket == "ground_kit"]
    assert kit
    for p in kit:
        p.unit_price_usd = None
    md = guide_markdown(bare, req, policy, cat)
    assert "; ground kit unpriced; fleet " in md and md.count("Aircraft $") == 1
    assert all(p.name in md.split("Unpriced: ", 1)[1].split("\n", 1)[0] for p in kit)
    for p in bare.parts:  # nothing priced at all: every bucket reads unpriced, and the guide is still whole
        p.unit_price_usd = None
    md = guide_markdown(bare, req, policy, cat)
    assert "Aircraft unpriced; ground kit unpriced; " in md and all(f"## {i}." in md for i in range(1, 10))
