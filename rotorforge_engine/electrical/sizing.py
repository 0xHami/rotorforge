"""Electrical sizing: ESC headroom, pack discharge margin, wire gauge, connector class, BEC and UART budgets."""
from __future__ import annotations

from dataclasses import dataclass

from ..policy import Policy

# AWG -> cross-section mm^2 (silicone wire sizes common in this field)
AWG_MM2 = {30: 0.051, 28: 0.081, 26: 0.129, 24: 0.205, 22: 0.326, 20: 0.518, 18: 0.823,
           16: 1.31, 14: 2.08, 12: 3.31, 10: 5.26, 8: 8.37, 6: 13.3, 4: 21.2}


@dataclass
class ElectricalCheck:
    name: str
    ok: bool
    requirement: str
    chosen: str
    margin: str


def wire_awg_for_current(current_a: float, policy: Policy) -> int:
    need_mm2 = current_a / policy.wire_current_density_a_per_mm2
    for awg in sorted(AWG_MM2, reverse=True):  # thin to thick
        if AWG_MM2[awg] >= need_mm2:
            return awg
    return 4


def connector_for_current(current_a: float, policy: Policy) -> str:
    order = ["XT30", "XT60", "XT90", "AS150"]
    for c in order:
        if policy.connector_limits_a.get(c, 0) >= current_a:
            return c
    return "AS150 (parallel) / bus bar"


def esc_check(full_throttle_current_a: float, esc_cont_a: float, policy: Policy, source: str = "") -> ElectricalCheck:
    """The ESC's continuous rating per channel against the motor's full-throttle current with the policy headroom. Assumes the
    current is the one the ratings read (`performance.rating_current`: the build's own propeller at full charge, an upper estimate);
    `source` 'motor_rating' names it as the motor's rated current, which a maker states, where no figure measured at full throttle on
    the propeller gives the current (a rating, not a measured full-throttle current); 'part_throttle' as the lower limit a point measured
    below full throttle sets, where that holds it."""
    need = full_throttle_current_a * (1.0 + policy.esc_headroom)
    ok = esc_cont_a >= need
    pct = (esc_cont_a / full_throttle_current_a - 1.0) * 100.0 if full_throttle_current_a > 0 else float("inf")
    rated = (f"the motor's rated {full_throttle_current_a:.1f} A per motor (no figure measured at full throttle on this propeller states a "
             "current)")
    least = (f"at least {full_throttle_current_a:.1f} A per motor, a point measured below full throttle on this propeller (no figure gives the "
             "full-throttle current)")
    words = {"motor_rating": (rated, "the motor's rated current"), "part_throttle": (least, "that lower limit")}
    what, above = words.get(source, (f"full throttle {full_throttle_current_a:.1f} A per motor at full charge", "the full-throttle current"))
    return ElectricalCheck(
        "Motor current to ESC", ok,
        f"{what}, policy headroom {policy.esc_headroom*100:.0f} % -> {need:.1f} A",
        f"ESC {esc_cont_a:.0f} A continuous per channel",
        f"{pct:.0f} % above {above}" if ok else f"ESC is {need - esc_cont_a:.1f} A short of the policy headroom",
    )


def pack_discharge_check(hover_current_a: float, max_total_current_a: float, pack_cont_a: float | None, pack_burst_a: float | None, policy: Policy) -> ElectricalCheck:
    """Continuous rating against hover draw with margin; burst rating against the full-throttle draw."""
    if pack_cont_a is None:
        return ElectricalCheck("Pack discharge rating", True, f"hover {hover_current_a:.0f} A, peak {max_total_current_a:.0f} A",
                               "C rating not in catalogue", "cannot verify - C rating missing")
    burst = pack_burst_a if pack_burst_a is not None else pack_cont_a * policy.pack_burst_factor_default
    need_cont = hover_current_a * policy.battery_c_margin
    ok = pack_cont_a >= need_cont and burst >= max_total_current_a
    return ElectricalCheck(
        "Pack discharge rating", ok,
        f"hover {hover_current_a:.0f} A x {policy.battery_c_margin:.2f} = {need_cont:.0f} A continuous; peak {max_total_current_a:.0f} A momentary",
        f"pack {pack_cont_a:.0f} A continuous, {burst:.0f} A burst",
        f"{pack_cont_a / max(hover_current_a, 1e-9):.1f} x hover draw continuous" if ok else ("continuous rating too low for hover" if pack_cont_a < need_cont else "burst rating below the full-throttle draw"),
    )


def connector_check(pack_connector: str | None, hover_current_a: float, max_total_current_a: float, policy: Policy) -> ElectricalCheck:
    needed = connector_for_current(max(hover_current_a * policy.connector_cont_margin, max_total_current_a / policy.connector_peak_factor), policy)
    if pack_connector is None:
        return ElectricalCheck("Battery connector", True, f"hover {hover_current_a:.0f} A, peak {max_total_current_a:.0f} A", "connector not in catalogue", "cannot verify")
    fam = pack_connector.split("/")[0].strip().split(" ")[0].upper()
    limit = policy.connector_limits_a.get(fam)
    if limit is None:
        return ElectricalCheck("Battery connector", True, f"hover {hover_current_a:.0f} A", pack_connector, "connector family not rated in policy")
    ok_cont = limit >= hover_current_a * policy.connector_cont_margin
    ok_peak = limit * policy.connector_peak_factor >= max_total_current_a
    ok = ok_cont and ok_peak
    return ElectricalCheck("Battery connector", ok,
                           f"hover {hover_current_a:.0f} A x {policy.connector_cont_margin:.1f}; peak {max_total_current_a:.0f} A within {policy.connector_peak_factor:.0f} x the rating",
                           f"{pack_connector} rated {limit:.0f} A continuous",
                           f"{limit - hover_current_a:.0f} A spare at hover" if ok else f"use {needed}")


@dataclass
class RailLoad:
    """A continuous load and the input range it accepts (None = not in the catalogue)."""

    role: str
    name: str
    power_w: float
    input_v_min: float | None
    input_v_max: float | None
    cells_max: int | None


def rail_assignment(loads: list[RailLoad], bec_outputs: list[tuple[float, float]], v_pack: float, cells: int,
                    tolerance_v: float = 0.3) -> tuple[dict[float, float], list[RailLoad], list[RailLoad]]:
    """Which loads run straight from the pack, which rail each other load uses, and which have no rail at all.

    A load whose published input range (or cell rating) covers the pack voltage is fed directly. Otherwise it
    takes the highest BEC/regulator output inside its range. Returns (rail watts by voltage, loads fed
    directly or by a rail, loads with no usable supply). A load with no input data at all is treated as
    direct and left to the proofs to flag as UNVERIFIED.
    """
    rails: dict[float, float] = {}
    served: list[RailLoad] = []
    unmet: list[RailLoad] = []
    for ld in loads:
        if ld.power_w <= 0:
            continue
        direct = (ld.input_v_min is not None and ld.input_v_max is not None and ld.input_v_min <= v_pack <= ld.input_v_max) or \
                 (ld.cells_max is not None and cells <= ld.cells_max)
        if direct or (ld.input_v_min is None and ld.cells_max is None):
            served.append(ld)
            continue
        usable = [bv for bv, _ in bec_outputs if (ld.input_v_min is None or bv >= ld.input_v_min - tolerance_v) and (ld.input_v_max is None or bv <= ld.input_v_max + tolerance_v)]
        if usable:
            v = max(usable)
            rails[v] = rails.get(v, 0.0) + ld.power_w
            served.append(ld)
        else:
            unmet.append(ld)
    return rails, served, unmet


def loads_of(avionics: dict) -> list[RailLoad]:
    """Continuous loads among the avionics with the input range each publishes; regulators are supplies, not loads."""
    out: list[RailLoad] = []
    for role, c in avionics.items():
        if getattr(c, "category", None) is not None and getattr(c.category, "value", c.category) == "regulator":
            continue
        pw = getattr(c, "power_w", None) or getattr(c, "power_w_typ", None)
        if not pw:
            continue
        out.append(RailLoad(role, c.name, float(pw), getattr(c, "input_v_min", None), getattr(c, "input_v_max", None), getattr(c, "cells_max", None)))
    return out


def board_becs(*boards) -> list[tuple[float, float]]:
    """(volts, amps) of every BEC output on the given boards (ESC, flight controller, PDB); None entries are skipped."""
    becs: list[tuple[float, float]] = []
    for c in boards:
        for b in (getattr(c, "bec", None) or []):
            becs.append((b.voltage_v, b.current_a))
    return becs


def bec_check(rail_loads_w: dict[float, float], bec_outputs: list[tuple[float, float]], policy: Policy) -> list[ElectricalCheck]:
    """rail_loads_w: {voltage: watts}. bec_outputs: [(voltage, amps)]."""
    out = []
    for v, w in rail_loads_w.items():
        amps_needed = w / v * (1.0 + policy.bec_headroom)
        avail = sum(a for bv, a in bec_outputs if abs(bv - v) < 0.6)
        ok = avail >= amps_needed
        out.append(ElectricalCheck(f"{v:g} V rail budget", ok, f"{w:.1f} W -> {amps_needed:.2f} A with headroom",
                                   f"BEC provides {avail:.1f} A at {v:g} V" if avail else f"no {v:g} V BEC",
                                   "" if ok else "add a dedicated regulator for this rail"))
    return out


def uart_check(uarts_available: int | None, uarts_needed: int, what: list[str]) -> ElectricalCheck:
    if uarts_available is None:
        return ElectricalCheck("Serial ports", True, f"{uarts_needed} needed ({', '.join(what)})", "UART count not in catalogue", "cannot verify")
    ok = uarts_available >= uarts_needed
    return ElectricalCheck("Serial ports", ok, f"{uarts_needed} UARTs needed ({', '.join(what)})", f"{uarts_available} UARTs",
                           f"{uarts_available - uarts_needed} spare" if ok else "not enough serial ports")


def motor_outputs_check(outputs_fc: int | None, esc_channels_total: int, rotors: int) -> list[ElectricalCheck]:
    out = []
    if outputs_fc is None:
        out.append(ElectricalCheck("Flight controller motor outputs", True, f"{rotors} rotors", "output count not in catalogue", "cannot verify"))
    else:
        out.append(ElectricalCheck("Flight controller motor outputs", outputs_fc >= rotors, f"{rotors} rotors", f"{outputs_fc} motor outputs",
                                   "" if outputs_fc >= rotors else "the board cannot drive this many motors"))
    out.append(ElectricalCheck("ESC channels", esc_channels_total >= rotors, f"{rotors} rotors", f"{esc_channels_total} ESC channels",
                               "" if esc_channels_total >= rotors else "a 4-in-1 drives four motors; use one ESC per arm or a 6-channel board"))
    return out


def hardware_mass_g(frame_g: float, motors_g: float, escs_g: float, max_pack_current_a: float, policy: Policy) -> float:
    return policy.hardware_mass_fixed_g + policy.hardware_mass_fraction * (frame_g + motors_g + escs_g) + policy.hardware_mass_per_amp_g * max_pack_current_a
