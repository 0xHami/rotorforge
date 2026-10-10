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
