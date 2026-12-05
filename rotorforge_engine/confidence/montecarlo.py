"""Confidence = probability that every requirement is met, under the uncertainty of the inputs.

Each uncertain input is sampled around its nominal value with the 1-sigma given by its
provenance (or the policy fallback for estimated figures). Performance is re-derived to
first order for every sample (fast, vectorised), the per-check pass fractions are
reported, each check's distance from its limit in standard deviations is reported
(ENG-112), and the inputs whose deviations best separate failing from passing samples
are named as the dominant ones. Thrust and power errors of the rotor unit are sampled
with the policy correlation (ENG-111): a unit that makes less thrust than published
usually also draws more power. The LLM writes English from this; it never changes it.
"""
from __future__ import annotations

import math

import numpy as np

from ..policy import Policy
from ..schema import ConfidenceBreakdown


def _sigma_margin(values: np.ndarray, limit: float, upper_is_pass: bool) -> float:
    """(nominal distance to the limit) / (spread of the sampled value); positive = on the passing side. Samples that are not finite
    (the infinite hover current of a power the pack cannot give, PHY-017) have no spread: the margin is infinite, on the side
    their mean sits."""
    if not np.isfinite(values).all():
        return float("inf") if ((float(np.mean(values)) >= limit) == upper_is_pass) else float("-inf")
    sd = float(values.std())
    if sd < 1e-12:
        return float("inf") if ((values.mean() >= limit) == upper_is_pass) else float("-inf")
    d = (float(values.mean()) - limit) / sd
    return d if upper_is_pass else -d


def evaluate(
    nominal: dict[str, float],
    uncertainties: dict[str, float],
    requirements: dict[str, float],
    policy: Policy,
    seed: int = 7,
) -> ConfidenceBreakdown:
    """
    nominal keys: twr_derated, hover_min, cruise_min, range_km, climb_ms, hover_current_fraction (absent when the motor states no
                  current rating: no thermal check is sampled, never one that passes on no data, ENG-146),
                  policy_mass_share (share of AUW that is policy-estimated), parasite_share (of cruise power),
                  range_cap_km (optional: a fibre aircraft's spool, which bounds the range of every sample)
    uncertainties keys (relative 1-sigma): thrust, power, capacity, hardware_mass, frame_mass, cd_a, avionics_w
    requirements keys: min_twr, endurance_min (optional), range_km (optional), tether_power_w and tether_reserve_min (a tethered
                       aircraft: its hover power, nominal hover_power_w, within the tether's share, and its pack's own minutes),
                       min_climb_ms (0: no climb check),
                       hover_current_fraction_max, sub_250 (optional, 1/0), auw_g (nominal), max_duty (optional)
    The seed makes the result reproducible for a given run (ENG-121).
    """
    rng = np.random.default_rng(seed)
    n = policy.monte_carlo_samples
    u = {k: float(v) for k, v in uncertainties.items()}
    g = lambda key, default: rng.normal(1.0, u.get(key, default), n)

    # correlated thrust / power errors of the rotor unit (ENG-111)
    corr = max(-1.0, min(1.0, policy.thrust_power_correlation))
    z1 = rng.standard_normal(n)
    z2 = rng.standard_normal(n)
    thrust = 1.0 + u.get("thrust", policy.fallback_uncertainty) * z1
    power = 1.0 + u.get("power", policy.fallback_uncertainty) * (corr * z1 + math.sqrt(max(0.0, 1.0 - corr * corr)) * z2)
    capacity = g("capacity", 0.05)
    pol_mass = g("hardware_mass", policy.fallback_uncertainty)  # applies to the policy-estimated share of AUW
    cda = g("cd_a", 0.30)
    avionics = g("avionics_w", 0.10)

    share = nominal.get("policy_mass_share", 0.05)
    mass_factor = (1.0 - share) + share * pol_mass
    avionics_share = nominal.get("avionics_power_share", 0.05)
    parasite = nominal.get("parasite_share", 0.3)

    twr = nominal["twr_derated"] * thrust / mass_factor
    hover_power_factor = ((1.0 - avionics_share) * power * mass_factor**1.5 + avionics_share * avionics)
    cruise_power_factor = ((1.0 - avionics_share) * power * ((1.0 - parasite) * mass_factor**1.5 + parasite * cda) + avionics_share * avionics)
    hover_min = nominal["hover_min"] * capacity / hover_power_factor
    cruise_min = nominal["cruise_min"] * capacity / cruise_power_factor
    range_km = nominal["range_km"] * cruise_min / max(nominal["cruise_min"], 1e-9)
    if nominal.get("range_cap_km"):  # a fibre aircraft's spool bounds every sample's range (ENG-149)
        range_km = np.minimum(range_km, nominal["range_cap_km"])
    climb = nominal["climb_ms"] * np.clip((twr - 1.0) / max(nominal["twr_derated"] - 1.0, 1e-6), 0.0, None)
    hcf = nominal.get("hover_current_fraction")
    auw = requirements.get("auw_g", 0.0) * mass_factor

    checks: dict[str, np.ndarray] = {"thrust_to_weight": twr >= requirements["min_twr"]}
    margins: dict[str, float] = {"thrust_to_weight": _sigma_margin(twr, requirements["min_twr"], True)}
    if requirements.get("min_cruise_authority") and nominal.get("cruise_authority"):
        ds = nominal.get("cruise_drag_share", 0.3)
        req_thrust_factor = (1.0 - ds) * mass_factor + ds * cda  # weight part moves with mass, drag part with CdA
        ca = nominal["cruise_authority"] * thrust / req_thrust_factor
        checks["cruise_authority"] = ca >= requirements["min_cruise_authority"]
        margins["cruise_authority"] = _sigma_margin(ca, requirements["min_cruise_authority"], True)
    if requirements.get("endurance_min"):
        checks["endurance"] = hover_min >= requirements["endurance_min"]
        margins["endurance"] = _sigma_margin(hover_min, requirements["endurance_min"], True)
    if requirements.get("range_km"):
        checks["range"] = range_km >= requirements["range_km"]
        margins["range"] = _sigma_margin(range_km, requirements["range_km"], True)
    if requirements.get("tether_power_w") and nominal.get("hover_power_w"):  # a tethered aircraft: the hover inside the tether's share
        hover_w = nominal["hover_power_w"] * hover_power_factor
        checks["tether_power"] = hover_w <= requirements["tether_power_w"]
        margins["tether_power"] = _sigma_margin(hover_w, requirements["tether_power_w"], False)
    if requirements.get("tether_reserve_min"):  # and the pack alone the reserve that brings it down
        checks["tether_reserve"] = hover_min >= requirements["tether_reserve_min"]
        margins["tether_reserve"] = _sigma_margin(hover_min, requirements["tether_reserve_min"], True)
    if requirements.get("min_climb_ms"):  # a floor of 0 asks no climb (search.evaluate carries no climb check either)
        checks["climb"] = climb >= requirements["min_climb_ms"]
        margins["climb"] = _sigma_margin(climb, requirements["min_climb_ms"], True)
    if hcf is not None:
        hover_frac = hcf * power * mass_factor**1.5
        checks["motor_thermal"] = hover_frac <= requirements["hover_current_fraction_max"]
        margins["motor_thermal"] = _sigma_margin(hover_frac, requirements["hover_current_fraction_max"], False)
    if requirements.get("sub_250"):
        checks["sub_250g"] = auw < 250.0
        margins["sub_250g"] = _sigma_margin(auw, 250.0, False)
    if requirements.get("max_duty") and nominal.get("hover_duty"):
        duty = nominal["hover_duty"] * np.sqrt(mass_factor) / thrust**0.5
        checks["throttle_headroom"] = duty <= requirements["max_duty"]
        margins["throttle_headroom"] = _sigma_margin(duty, requirements["max_duty"], False)

    all_pass = np.ones(n, dtype=bool)
    for arr in checks.values():
        all_pass &= arr
    score = float(all_pass.mean())
    pass_by = {k: float(v.mean()) for k, v in checks.items()}

    dominant: list[str] = []
    if 0.0 < score < 1.0:
        fails = ~all_pass
        samples = {"thrust": thrust, "power": power, "capacity": capacity, "hardware_mass": pol_mass, "cd_a": cda, "avionics_w": avionics}
        sep = []
        for k, arr in samples.items():
            d = abs(arr[fails].mean() - arr[all_pass].mean()) / (arr.std() + 1e-9)
            sep.append((d, k))
        sep.sort(reverse=True)
        dominant = [k for d, k in sep if d > 0.2][:3]

    finite = {k: (round(v, 2) if math.isfinite(v) else (99.0 if v > 0 else -99.0)) for k, v in margins.items()}
    return ConfidenceBreakdown(
        score=score, samples=n, pass_fraction_by_check=pass_by, dominant_inputs=dominant,
        inputs_uncertainty={k: u.get(k, policy.fallback_uncertainty) for k in ("thrust", "power", "capacity", "hardware_mass", "cd_a", "avionics_w")},
        flagged=score < policy.confidence_flag_below, refused=score < policy.confidence_refuse_below,
        sigma_margin_by_check=finite, thrust_power_correlation=corr,
    )
