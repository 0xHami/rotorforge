"""The search's beam ranks a motor and propeller pair with no published thrust at that diameter by the rotor model's thrust, never by a
reliability tie: a 2306 FPV motor (2550 KV) on a 5 in propeller outranks a 2814 motor built for 12 to 15 in propellers (775 KV), which
lifts a fraction of it there. The figures are KDE's published motor constants; the propeller's coefficients are APC's PER3 5x4.5E."""
from rotorforge_engine import Policy, RequirementSet
from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.optimise.search import _beam, _modelled_thrust_g
from rotorforge_engine.schema.components import Motor, Propeller


def _motor(mpn: str, kv: float, rm: float, io: float, mass: float, cells: tuple[int, int], max_a: float) -> Motor:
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
