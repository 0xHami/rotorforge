"""The propeller plausibility check catches a misread unit, never a real propeller: makers publish pitch up to twice the diameter
(APC's 8x10E, 5x7.5E and 6x10E each have a PER3 performance file), while a pitch in mm read as inches is some 25 times the figure; a
propeller's mass scales with its diameter squared, from HQProp's 31 mm whoop at 0.16 g to APC's heavy 10x10M at 70.87 g, while a
decimal slip falls a tenfold outside (HQProp's own 8 in slow-flyer page prints 0.41 g)."""
import pytest

from rotorforge_engine.catalog.validate import ValidationReport, validate_propeller
from rotorforge_engine.schema.components import Propeller


@pytest.mark.parametrize(("d", "p", "ok"), [(8.0, 10.0, True), (5.0, 7.5, True), (6.0, 10.0, True), (5.0, 4.5, True),
                                            (5.0, 127.0, False), (10.0, 1.0, False)])
def test_a_propellers_pitch_ratio_is_plausible_up_to_twice_its_diameter(d: float, p: float, ok: bool) -> None:
    rep = ValidationReport()
    validate_propeller(Propeller.model_construct(id="RF-PRP-TEST", diameter_in=d, pitch_in=p, ct0=None), rep)
    assert (rep.errors("RF-PRP-TEST") == []) is ok


@pytest.mark.parametrize(("d", "m", "ok"), [(1.2, 0.16, True), (1.4, 0.13, True), (5.1, 4.0, True), (10.0, 70.87, True), (30.0, 260.0, True),
                                            (40.0, 900.0, True), (8.0, 0.41, False), (5.0, 0.4, False), (5.0, 40.0, False)])
def test_a_propellers_mass_is_plausible_for_its_diameter(d: float, m: float, ok: bool) -> None:
    """Saved pages: HQProp's 1.2X1.1X3 whoop (0.16 g) and U1.4X1 (0.13 g), APC's 10x10M (70.87 g); HQProp's 8X4.1SF-CRN page prints
    'Weight : 0.41g' for an 8 in propeller. The rest are constructed: a 5 in at a tenth and ten times its usual 4 g, a 30 in and a 40 in
    heavy-lift blade (no size bounds the check)."""
    rep = ValidationReport()
    validate_propeller(Propeller.model_construct(id="RF-PRP-TEST", diameter_in=d, pitch_in=d / 2, ct0=None, mass_g_each=m), rep)
    assert (rep.errors("RF-PRP-TEST") == []) is ok
