"""Confidence = probability that every requirement is met, under the uncertainty of the inputs.

Each uncertain input is sampled around its nominal value with the 1-sigma given by its
provenance (or the policy fallback for estimated figures). Performance is re-derived to
first order for every sample (fast, vectorised), the per-check pass fractions are
reported, and the inputs whose deviations best separate failing from passing samples
are named as the dominant ones. The LLM writes English from this; it never changes it.
"""
from __future__ import annotations

import numpy as np

from ..policy import Policy
from ..schema import ConfidenceBreakdown


def evaluate(
    nominal: dict[str, float],
    uncertainties: dict[str, float],
    requirements: dict[str, float],
    policy: Policy,
    seed: int = 7,
) -> ConfidenceBreakdown:
    """
    nominal keys: twr_derated, hover_min, cruise_min, range_km, climb_ms, hover_current_fraction,
                  policy_mass_share (share of AUW that is policy-estimated), parasite_share (of cruise power)
    uncertainties keys (relative 1-sigma): thrust, power, capacity, hardware_mass, frame_mass, cd_a, avionics_w
    requirements keys: min_twr, endurance_min (optional), range_km (optional), min_climb_ms,
                       hover_current_fraction_max, sub_250 (optional, 1/0), auw_g (nominal), max_duty (optional)
    """
    rng = np.random.default_rng(seed)
    n = policy.monte_carlo_samples
    u = {k: float(v) for k, v in uncertainties.items()}
    g = lambda key, default: rng.normal(1.0, u.get(key, default), n)  # noqa: E731

    thrust = g("thrust", policy.fallback_uncertainty)
    power = g("power", policy.fallback_uncertainty)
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
    climb = nominal["climb_ms"] * np.clip((twr - 1.0) / max(nominal["twr_derated"] - 1.0, 1e-6), 0.0, None)
    hover_frac = nominal["hover_current_fraction"] * power * mass_factor**1.5
    auw = requirements.get("auw_g", 0.0) * mass_factor

    checks: dict[str, np.ndarray] = {"thrust_to_weight": twr >= requirements["min_twr"]}
    if requirements.get("min_cruise_authority") and nominal.get("cruise_authority"):
        ds = nominal.get("cruise_drag_share", 0.3)
        req_thrust_factor = (1.0 - ds) * mass_factor + ds * cda  # weight part moves with mass, drag part with CdA
        checks["cruise_authority"] = nominal["cruise_authority"] * thrust / req_thrust_factor >= requirements["min_cruise_authority"]
    if requirements.get("endurance_min"):
        checks["endurance"] = hover_min >= requirements["endurance_min"]
    if requirements.get("range_km"):
        checks["range"] = range_km >= requirements["range_km"]
    checks["climb"] = climb >= requirements["min_climb_ms"]
    checks["motor_thermal"] = hover_frac <= requirements["hover_current_fraction_max"]
    if requirements.get("sub_250"):
        checks["sub_250g"] = auw < 250.0
    if requirements.get("max_duty") and nominal.get("hover_duty"):
        duty = nominal["hover_duty"] * np.sqrt(mass_factor) / thrust**0.5
        checks["throttle_headroom"] = duty <= requirements["max_duty"]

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

    return ConfidenceBreakdown(
        score=score, samples=n, pass_fraction_by_check=pass_by, dominant_inputs=dominant,
        inputs_uncertainty={k: u.get(k, policy.fallback_uncertainty) for k in ("thrust", "power", "capacity", "hardware_mass", "cd_a", "avionics_w")},
        flagged=score < policy.confidence_flag_below, refused=score < policy.confidence_refuse_below,
    )
