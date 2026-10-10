from rotorforge_engine.confidence import evaluate
from rotorforge_engine.policy import Policy


NOM = {"twr_derated": 2.5, "hover_min": 30.0, "cruise_min": 25.0, "range_km": 12.0, "climb_ms": 8.0,
       "hover_current_fraction": 0.3, "policy_mass_share": 0.1, "parasite_share": 0.3, "avionics_power_share": 0.05, "hover_duty": 0.5}
REQ = {"min_twr": 2.1, "endurance_min": 20.0, "range_km": 10.0, "min_climb_ms": 3.0, "hover_current_fraction_max": 0.6, "auw_g": 5000, "max_duty": 0.8}


def test_no_uncertainty_gives_certainty():
    c = evaluate(NOM, {k: 1e-6 for k in ("thrust", "power", "capacity", "hardware_mass", "cd_a", "avionics_w")}, REQ, Policy())
    assert c.score == 1.0 and not c.flagged


def test_more_uncertainty_lowers_confidence_and_names_inputs():
    tight = evaluate(NOM, {"thrust": 0.03, "power": 0.05, "capacity": 0.03}, REQ, Policy())
    loose = evaluate(NOM, {"thrust": 0.30, "power": 0.30, "capacity": 0.30}, REQ, Policy())
    assert loose.score < tight.score
    assert loose.dominant_inputs  # something is named when there are failures


def test_marginal_requirement_is_near_half():
    nom = dict(NOM, twr_derated=2.1)  # exactly at the floor
    c = evaluate(nom, {"thrust": 0.1}, dict(REQ, endurance_min=0, range_km=0), Policy())
    assert 0.3 < c.pass_fraction_by_check["thrust_to_weight"] < 0.7
