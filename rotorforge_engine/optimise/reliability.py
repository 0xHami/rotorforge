"""Reliability index per component, 0..1, computed from data rather than brand lists.

Inputs (DECISIONS.md §4): completeness of the manufacturer's own published data,
independent test coverage, aggregated store ratings and review volume, warranty or
support presence, sourcing depth. Margin-to-limits is applied at build level.
"""
from __future__ import annotations

import math

from ..catalog.store import Catalogue
from ..policy import Policy
from ..schema import Category, ComponentBase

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
}


def data_completeness(c: ComponentBase, cat: Catalogue) -> float:
    keys = KEY_FIELDS.get(c.category, ["mass_g"])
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


def reliability_index(c: ComponentBase, cat: Catalogue, policy: Policy) -> tuple[float, dict[str, float]]:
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
    weights = {"data_completeness": 0.35, "independent_tests": 0.15, "store_rating": 0.15,
               "review_volume": 0.10, "sourcing_depth": 0.15, "support": 0.10}
    score = sum(parts[k] * w for k, w in weights.items())
    if c.source_conflict:
        score *= 0.5
        parts["source_conflict_penalty"] = 0.5
    return score, parts
