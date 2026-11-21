"""The propeller plausibility check catches a misread unit, never a real propeller: makers publish pitch up to twice the diameter
(APC's 8x10E, 5x7.5E and 6x10E each have a PER3 performance file), while a pitch in mm read as inches is some 25 times the figure."""
import pytest

from rotorforge_engine.catalog.validate import ValidationReport, validate_propeller
from rotorforge_engine.schema.components import Propeller


@pytest.mark.parametrize(("d", "p", "ok"), [(8.0, 10.0, True), (5.0, 7.5, True), (6.0, 10.0, True), (5.0, 4.5, True),
                                            (5.0, 127.0, False), (10.0, 1.0, False)])
def test_a_propellers_pitch_ratio_is_plausible_up_to_twice_its_diameter(d: float, p: float, ok: bool) -> None:
    rep = ValidationReport()
    validate_propeller(Propeller.model_construct(id="RF-PRP-TEST", diameter_in=d, pitch_in=p, ct0=None), rep)
    assert (rep.errors("RF-PRP-TEST") == []) is ok
