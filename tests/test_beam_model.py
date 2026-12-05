"""The search's beam ranks a motor and propeller pair by the rotor model's thrust the motor can drive, never by a reliability tie: a 2306
FPV motor (2550 KV) on a 5 in propeller outranks a 2814 motor built for 12 to 15 in propellers (775 KV), which lifts a fraction of it
there; a motor's thrust stops at the power its rated current draws; and beside the strongest pairs the beam keeps the most efficient
pairs able to make the class's reference thrust and the lightest pairs able to carry the request. The KDE figures are KDE's published motor constants; the propeller's coefficients are
APC's PER3 5x4.5E; the motors named by a letter are constructed."""
from rotorforge_engine import Policy, RequirementSet
from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.optimise.search import _beam, _modelled_thrust_g
from rotorforge_engine.schema.components import Motor, Propeller


def _motor(mpn: str, kv: float, rm: float, io: float, mass: float, cells: tuple[int, int], max_a: float | None) -> Motor:
    return Motor.model_construct(id=f"RF-MOT-{mpn}", brand="KDE Direct", mpn=mpn, name=mpn, kv=kv, rm_ohm=rm, io_a=io, io_at_v=10.0, mass_g=mass,
                                 cells_min=cells[0], cells_max=cells[1], max_current_a=max_a, prop_min_in=None, prop_max_in=15.0, thrust_tables=[],
                                 shaft_mm=None, prop_mount=None, mount_patterns=[], provenance={})


def test_a_pair_without_published_thrust_is_ranked_by_the_rotor_model() -> None:
    small = _motor("KDE2306XF-2550", 2550.0, 0.044, 1.2, 33.0, (2, 5), 34.0)
    big = _motor("KDE2814XF-775", 775.0, 0.117, 0.4, 112.0, (3, 5), 30.0)
    prop = Propeller.model_construct(id="RF-PRP-APC5X45E", brand="APC", mpn="5X45E", name="APC 5x4.5E", diameter_in=5.0, pitch_in=4.5, blades=2,
                                     ct0=0.1225, cp0=0.0581, mass_g_each=3.97, mount=None, bore_mm=None, j_curve=None, ct_curve=None, cp_curve=None,
                                     units_per_pack=None, provenance={})
    cat, pol, req = Catalogue(), Policy(), RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm")
    t_small, t_big = _modelled_thrust_g(cat, pol, req, small, prop), _modelled_thrust_g(cat, pol, req, big, prop)
    assert t_small > 3 * t_big > 0  # the 2550 KV motor turns the 5 in propeller far faster on its own cells
    kept = _beam(cat, pol.model_copy(update={"search_beam_per_class": 1}), req, 4, [(big, prop, None), (small, prop, None)])
    assert [m.mpn for m, _, _ in kept] == ["KDE2306XF-2550"]


PROP = Propeller.model_construct(id="RF-PRP-APC5X45E", brand="APC", mpn="5X45E", name="APC 5x4.5E", diameter_in=5.0, pitch_in=4.5, blades=2,
                                 ct0=0.1225, cp0=0.0581, mass_g_each=3.97, mount=None, bore_mm=None, j_curve=None, ct_curve=None, cp_curve=None,
                                 units_per_pack=None, provenance={})
FPV = (Catalogue(), Policy(), RequirementSet(control_system="radio_fpv", prop_size_in=5, wind="calm"))


def test_a_motors_thrust_stops_at_the_power_its_rated_current_draws() -> None:
    """KDE's 2306XF-2550 at 5S (18.5 V) on the 5x4.5E would draw more than its rated 34 A at full throttle: its ranking thrust is the
    propeller's at 34 A x 18.5 V, power growing as thrust to the 3/2, below the uncapped model's."""
    cat, pol, req = FPV
    rated = _modelled_thrust_g(cat, pol, req, _motor("KDE2306XF-2550", 2550.0, 0.044, 1.2, 33.0, (2, 5), 34.0), PROP)
    free = _modelled_thrust_g(cat, pol, req, _motor("KDE2306XF-2550", 2550.0, 0.044, 1.2, 33.0, (2, 5), None), PROP)
    assert 0 < rated < 0.85 * free


def test_the_beam_keeps_the_strongest_the_most_efficient_and_the_lightest_able_pair() -> None:
    """Five constructed motors on the 5x4.5E, a beam of one. C lifts less than the weight of its own motor and propeller at the
    thrust-to-weight floor and is left out, named. Of the four that fly, D lifts most per gram and is kept by lift; D is also the most
    efficient of the pairs that make the class's reference thrust (the median thrust of the four over the floor, which A and D make
    and B and E do not); A, the lightest pair that carries the empty aircraft, is kept by lightness (DECISIONS.md section 5); B and
    the weak E are none of the three."""
    cat, pol, req = FPV
    motors = [_motor("A-2550", 2550.0, 0.044, 1.2, 33.0, (2, 5), 34.0), _motor("D-1950", 1950.0, 0.05, 0.8, 36.0, (4, 6), 33.0),
              _motor("B-1700", 1700.0, 0.06, 0.6, 38.0, (4, 6), 30.0), _motor("C-775", 775.0, 0.117, 0.4, 112.0, (3, 5), 30.0),
              _motor("E-900", 900.0, 0.1, 0.4, 90.0, (3, 5), 25.0)]
    grounded: list = []
    kept = _beam(cat, pol.model_copy(update={"search_beam_per_class": 1}), req, 4, [(m, PROP, None) for m in motors], None, grounded)
    assert [m.mpn for m, _, _ in kept] == ["D-1950", "A-2550"] and [m.mpn for m, _ in grounded] == ["C-775"]
    every = _beam(cat, pol.model_copy(update={"search_beam_per_class": 0}), req, 4, [(m, PROP, None) for m in motors])
    assert len(every) == 5  # no beam: every pair
