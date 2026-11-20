"""Reliability index per component, 0..1, computed from data rather than brand lists.

Inputs (DECISIONS.md §5): completeness of the manufacturer's own published data,
independent test coverage, aggregated store ratings and review volume, warranty or
support presence, sourcing depth, price stability from the listing history (ENG-092),
minus the owner's recorded field failure reports (ENG-091). The weights live in the policy
(`reliability_weights`). Margin-to-limits is applied at build level.
"""
from __future__ import annotations

import math

from ..catalog.store import Catalogue
from ..policy import Policy
from ..schema import AirUnit, Category, ComponentBase

# Fields that matter for each category: the share present and sourced is "data completeness".
KEY_FIELDS: dict[Category, list[str]] = {
    Category.MOTOR: ["kv", "mass_g", "max_current_a", "cells_min", "cells_max", "shaft_mm", "mount_patterns", "thrust_tables", "rm_ohm", "io_a", "prop_max_in"],
    Category.PROPELLER: ["diameter_in", "pitch_in", "blades", "mass_g_each", "mount", "ct0", "cp0"],
    Category.POWERTRAIN: ["mass_g", "cells_min", "cells_max", "tube_diameter_mm"],
    Category.ESC: ["cont_current_a", "burst_current_a", "cells_min", "cells_max", "protocols", "mass_g", "bec"],
    Category.FLIGHT_CONTROLLER: ["mount_mm", "mcu", "uarts", "motor_outputs", "firmware_support", "offboard_capable", "mass_g", "imus"],
    Category.STACK: ["mass_g", "fc", "esc"],
    Category.FRAME: ["arms", "wheelbase_mm", "max_prop_in", "mass_g", "motor_mount_patterns", "stack_mounts", "material", "max_takeoff_mass_g"],
    Category.BATTERY: ["chemistry", "cells", "capacity_mah", "c_rating_cont", "mass_g", "connector", "dims", "ir_mohm_per_cell"],
    Category.RECEIVER: ["protocol", "band_mhz", "mass_g", "output_protocol"],
    Category.VTX: ["system", "power_mw_max", "antenna_connector", "mass_g", "power_w", "cells_max"],
    Category.CAMERA: ["system", "body_width_mm", "shutter", "mass_g", "power_w", "interface"],
    Category.ANTENNA: ["connector", "band_mhz", "polarisation", "mass_g"],
    Category.FIBRE_KIT: ["length_m", "spool_mass_g", "video_in", "control_out", "airborne_power_w", "input_v_min"],
    Category.COMPUTE: ["power_w_typ", "power_w_max", "mass_g", "tops", "csi_ports", "input_v_min"],
    Category.SENSOR: ["kind", "interface", "range_m", "mass_g", "power_w"],
    Category.GPS: ["constellations", "has_compass", "interface", "mass_g"],
    Category.RELEASE: ["rated_load_kg", "stall_current_a", "mass_g"],
    Category.PDB: ["cont_current_a", "cells_max", "bec", "mass_g"],
    Category.REGULATOR: ["input_v_min", "input_v_max", "output_v", "cont_current_a", "mass_g"],
}
# a closed link's air unit (ENG-142): its link and stated range stand where an open receiver's protocol and band do
AIR_UNIT_KEY_FIELDS = ["closed_link", "max_range_km", "mass_g", "output_protocol"]


def data_completeness(c: ComponentBase, cat: Catalogue) -> float:
    keys = AIR_UNIT_KEY_FIELDS if isinstance(c, AirUnit) else KEY_FIELDS.get(c.category, ["mass_g"])
    pub = cat.publisher_of
    present = 0
    for k in keys:
        v = getattr(c, k, None)
        if v in (None, [], "", {}):
            continue
        p = c.provenance.get(k)
        if cat.allow_unsourced or (p is not None and p.source_id in pub and pub[p.source_id].value != "unsourced"):
            present += 1
    return present / len(keys)


def failure_penalty(c: ComponentBase, cat: Catalogue, policy: Policy) -> float:
    """Deduction for owner-recorded field failures (ENG-091): count x penalty, capped. Not a failure rate."""
    reports = cat.failure_reports.get(c.id, [])
    n = sum(r.count for r in reports)
    return min(policy.failure_report_penalty_max, policy.failure_report_penalty * n) if n else 0.0


def reliability_index(c: ComponentBase, cat: Catalogue, policy: Policy) -> tuple[float, dict[str, float]]:
    """Reliability index and its parts; memoised on the catalogue for the policy inputs it depends on (ENG-103)."""
    key = (id(c), policy.min_us_seller_bonus, policy.failure_report_penalty, policy.failure_report_penalty_max,
           tuple(sorted(policy.reliability_weights.items())))
    cache = getattr(cat, "_rel_cache", None)
    if cache is not None and key in cache:
        score, parts = cache[key]
        return score, dict(parts)
    score, parts = _reliability_index(c, cat, policy)
    if cache is not None:
        cache[key] = (score, dict(parts))
    return score, parts


def _reliability_index(c: ComponentBase, cat: Catalogue, policy: Policy) -> tuple[float, dict[str, float]]:
    s = cat.summary(c.id)
    parts: dict[str, float] = {}
    parts["data_completeness"] = data_completeness(c, cat)
    parts["independent_tests"] = min(1.0, c.independent_tests / 2.0)
    parts["store_rating"] = (s.weighted_rating / 5.0) if s.weighted_rating is not None else 0.5
    parts["review_volume"] = min(1.0, math.log10(1 + s.review_count) / 3.0)
    depth = min(1.0, s.seller_count / 3.0)
    if s.us_seller_count:
        depth = min(1.0, depth + policy.min_us_seller_bonus)
    parts["sourcing_depth"] = depth
    parts["support"] = 1.0 if (c.warranty_months or 0) >= 6 else (0.5 if c.datasheet_url else 0.0)
    parts["price_stability"] = s.price_stability if s.price_stability is not None else 0.5  # neutral without history
    score = sum(parts.get(k, 0.0) * w for k, w in policy.reliability_weights.items())
    if c.source_conflict:
        score *= 0.5
        parts["source_conflict_penalty"] = 0.5
    pen = failure_penalty(c, cat, policy)
    if pen:
        parts["failure_report_penalty"] = pen
        score = max(0.0, score - pen)
    return score, parts
