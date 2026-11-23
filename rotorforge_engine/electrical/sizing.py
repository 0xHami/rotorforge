"""Electrical sizing: ESC headroom, pack discharge margin, wire gauge, connector class, BEC and UART budgets."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from ..policy import Policy

# AWG -> cross-section mm^2 (silicone wire sizes common in this field)
# copper section of each American Wire Gauge, mm² (ASTM B258); 0 is 1/0, -1 2/0, -2 3/0 and -3 4/0, so a thicker wire is a smaller number
AWG_MM2 = {30: 0.051, 28: 0.081, 26: 0.129, 24: 0.205, 22: 0.326, 20: 0.518, 18: 0.823,
           16: 1.31, 14: 2.08, 12: 3.31, 10: 5.26, 8: 8.37, 6: 13.3, 4: 21.2, 2: 33.6, 1: 42.4, 0: 53.5, -1: 67.4, -2: 85.0, -3: 107.2}


def awg_label(awg: int) -> str:
    """The gauge as it is written: '8' for 8 AWG, '1/0' for 0, '4/0' for -3."""
    return f"{1 - awg}/0" if awg <= 0 else str(awg)


def conductor_for_current(current_a: float, policy: Policy) -> tuple[int, int, float]:
    """(gauge, conductors in parallel, copper section mm²) that carry the current at the policy's density (ENG-158, CLAUDE.md section 2:
    no caps): the thinnest single wire of `AWG_MM2` that carries it, else parallel runs of the thickest, as many as the section needs."""
    need_mm2 = current_a / policy.wire_current_density_a_per_mm2
    for awg in sorted(AWG_MM2, reverse=True):  # thin to thick
        if AWG_MM2[awg] >= need_mm2:
            return awg, 1, AWG_MM2[awg]
    thick = min(AWG_MM2)
    runs = math.ceil(need_mm2 / AWG_MM2[thick])
    return thick, runs, runs * AWG_MM2[thick]


def conductor_words(current_a: float, policy: Policy) -> str:
    """A conductor in words: '8 AWG', or '3 x 4/0 AWG in parallel (321.6 mm²)' past the thickest single wire."""
    awg, runs, mm2 = conductor_for_current(current_a, policy)
    return f"{awg_label(awg)} AWG" if runs == 1 else f"{runs} x {awg_label(awg)} AWG in parallel ({mm2:.1f} mm²)"


@dataclass
class ElectricalCheck:
    name: str
    ok: bool
    requirement: str
    chosen: str
    margin: str


def wire_awg_for_current(current_a: float, policy: Policy) -> int:
    """The gauge of the conductor that carries the current (`conductor_for_current`); past the thickest single wire, the gauge of the
    parallel runs."""
    return conductor_for_current(current_a, policy)[0]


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
        f"{what}, {need:.1f} A with the policy headroom of {policy.esc_headroom*100:.0f} %",
        f"ESC {esc_cont_a:.0f} A continuous per channel",
        f"{pct:.0f} % above {above}" if ok else f"ESC is {need - esc_cont_a:.1f} A short of the policy headroom",
    )


BEYOND_PACK = "more than the pack can give at its nominal voltage (past its most power, V^2 / 4R)"


def amps_words(current_a: float, digits: int = 0) -> str:
    """A current as a proof states it: '41 A', or, for the infinite current of a power the pack cannot give at its nominal
    voltage behind its resistance (`PackModel.current_at_nominal`, PHY-017), words saying so."""
    return f"{current_a:.{digits}f} A" if math.isfinite(current_a) else BEYOND_PACK


def pack_discharge_check(hover_current_a: float, max_total_current_a: float, pack_cont_a: float | None, pack_burst_a: float | None, policy: Policy) -> ElectricalCheck:
    """Continuous rating against hover draw with margin; burst rating against the draw at the thrust the mission demands. Both
    currents are the pack's at its nominal voltage behind its resistance (PHY-017); an infinite one is a power the pack cannot give."""
    if pack_cont_a is None:
        return ElectricalCheck("Pack discharge rating", True, f"hover {amps_words(hover_current_a)}, peak {amps_words(max_total_current_a)}",
                               "C rating not in catalogue", "cannot verify - C rating missing")
    burst = pack_burst_a if pack_burst_a is not None else pack_cont_a * policy.pack_burst_factor_default
    need_cont = hover_current_a * policy.battery_c_margin
    ok = pack_cont_a >= need_cont and burst >= max_total_current_a
    return ElectricalCheck(
        "Pack discharge rating", ok,
        f"hover {amps_words(hover_current_a)} x {policy.battery_c_margin:.2f} = {amps_words(need_cont)} continuous; peak {amps_words(max_total_current_a)} momentary",
        f"pack {pack_cont_a:.0f} A continuous, {burst:.0f} A burst",
        f"{pack_cont_a / max(hover_current_a, 1e-9):.1f} x hover draw continuous" if ok else ("continuous rating too low for hover" if pack_cont_a < need_cont else "burst rating below the full-throttle draw"),
    )


def connector_check(pack_connector: str | None, hover_current_a: float, max_total_current_a: float, policy: Policy) -> ElectricalCheck:
    needed = connector_for_current(max(hover_current_a * policy.connector_cont_margin, max_total_current_a / policy.connector_peak_factor), policy)
    if pack_connector is None:
        return ElectricalCheck("Battery connector", True, f"hover {amps_words(hover_current_a)}, peak {amps_words(max_total_current_a)}", "connector not in catalogue", "cannot verify")
    fam = pack_connector.split("/")[0].strip().split(" ")[0].upper()
    limit = policy.connector_limits_a.get(fam)
    if limit is None:
        return ElectricalCheck("Battery connector", True, f"hover {amps_words(hover_current_a)}", pack_connector, "connector family not rated in policy")
    ok_cont = limit >= hover_current_a * policy.connector_cont_margin
    ok_peak = limit * policy.connector_peak_factor >= max_total_current_a
    ok = ok_cont and ok_peak
    return ElectricalCheck("Battery connector", ok,
                           f"hover {amps_words(hover_current_a)} x {policy.connector_cont_margin:.1f}; peak {amps_words(max_total_current_a)} within {policy.connector_peak_factor:.0f} x the rating",
                           f"{pack_connector} rated {limit:.0f} A continuous",
                           f"{limit - hover_current_a:.0f} A spare at hover" if ok else ("a pack that gives the current" if not math.isfinite(max_total_current_a) else f"use {needed}"))


@dataclass
class RailLoad:
    """A load and the input range it accepts (None = not in the catalogue). `power_w` is its continuous draw, None when the record
    states none (its output's budget is then unproved); `momentary_a` the most it draws for a moment (a servo's stall, ENG-152)."""

    role: str
    name: str
    power_w: float | None
    input_v_min: float | None
    input_v_max: float | None
    cells_max: int | None
    momentary_a: float | None = None

    def current_at(self, volts: float) -> float | None:
        """The current the load takes from a `volts` output: its draw over the voltage, or its momentary current where that is
        larger; None when it states neither."""
        cont = self.power_w / volts if self.power_w is not None else None
        if self.momentary_a is not None:
            return max(cont or 0.0, self.momentary_a)
        return cont

    def draws_nothing(self) -> bool:
        """A load that states it draws nothing (0 W and no momentary current) needs no supply."""
        return self.power_w == 0 and not self.momentary_a


@dataclass
class OutputPlan:
    """Where each load runs (`assign_outputs`, ENG-152): `placed` the output index of each load on an output, `direct` the loads the
    pack feeds, `unmet` the loads no output is in range of, `overloaded` those in range of outputs with no current to spare,
    `unproved` those whose missing bounds leave their supply unproved, `undrawn` per output the loads on it that state no draw, and
    `drawn` per output the current its loads take with the headroom."""

    placed: dict[str, int] = field(default_factory=dict)
    direct: list[RailLoad] = field(default_factory=list)
    unmet: list[RailLoad] = field(default_factory=list)
    overloaded: list[RailLoad] = field(default_factory=list)
    unproved: list[RailLoad] = field(default_factory=list)
    undrawn: dict[int, list[str]] = field(default_factory=dict)
    drawn: dict[int, float] = field(default_factory=dict)


def cell_window(chemistry: str, v_min_per_cell: float | None, v_max_per_cell: float | None, policy: Policy) -> tuple[float, float, dict[str, str]]:
    """One cell's empty and full voltage, with where each came from: the record's v_min_per_cell and v_max_per_cell, else the
    chemistry's OCV curve at empty and full charge (the policy's `ocv_per_cell`, ENG-151)."""
    from ..physics.battery import PackModel

    curve = PackModel(chemistry, 1, 1.0, policy.ocv_per_cell[chemistry], ir_mohm_per_cell=0.0)  # one cell, for the OCV curve alone
    src: dict[str, str] = {}
    if v_min_per_cell:
        empty, src["empty_cell_v"] = float(v_min_per_cell), "the battery record's v_min_per_cell"
    else:
        empty, src["empty_cell_v"] = curve.ocv_cell(0.0), f"the policy's {chemistry} OCV curve at empty charge (ocv_per_cell)"
    if v_max_per_cell:
        full, src["full_cell_v"] = float(v_max_per_cell), "the battery record's v_max_per_cell"
    else:
        full, src["full_cell_v"] = curve.ocv_cell(1.0), f"the policy's {chemistry} OCV curve at full charge (ocv_per_cell)"
    return empty, full, src


def pack_window(bat, policy: Policy) -> tuple[float, float]:
    """The pack's voltage from empty to full charge (ENG-151): cells x `cell_window`. Assumes a Battery record (chemistry, cells and
    the optional per-cell figures)."""
    empty, full, _ = cell_window(bat.chemistry, bat.v_min_per_cell, bat.v_max_per_cell, policy)
    return round(bat.cells * empty, 6), round(bat.cells * full, 6)


def range_holds(lo: float, hi: float, v_min: float | None, v_max: float | None) -> bool | None:
    """Whether every voltage from lo to hi lies inside a stated input range, compared exactly (ENG-151): False when a stated bound
    is crossed, None when no stated bound is crossed but a bound the answer needs is absent, True when both are stated and hold."""
    if (v_min is not None and lo < v_min) or (v_max is not None and hi > v_max):
        return False
    if v_min is None or v_max is None:
        return None
    return True


def range_words(v_min: float | None, v_max: float | None) -> str:
    """A load's input range in words, naming a side the catalogue does not state."""
    if v_min is not None and v_max is not None:
        return f"{v_min:g}-{v_max:g} V"
    if v_min is not None:
        return f"{v_min:g} V minimum, no maximum in the catalogue"
    if v_max is not None:
        return f"{v_max:g} V maximum, no minimum in the catalogue"
    return "no input range in the catalogue"


def feeds_direct(ld: RailLoad, window: tuple[float, float], cells: int) -> bool | None:
    """Whether the pack feeds the load straight across its window: by the cell count the load states it takes when it states one,
    else by its input range (`range_holds`); None when the load states neither or a bound the window needs is absent."""
    if ld.cells_max is not None:
        return cells <= ld.cells_max
    if ld.input_v_min is None and ld.input_v_max is None:
        return None
    return range_holds(window[0], window[1], ld.input_v_min, ld.input_v_max)


def rail_assignment(loads: list[RailLoad], bec_outputs: list[tuple[float, float]], window: tuple[float, float],
                    cells: int) -> tuple[dict[float, float], list[RailLoad], list[RailLoad], list[RailLoad]]:
    """Which loads run straight from the pack, which board or regulator output each other load uses, which have none, and which
    the catalogue cannot place (ENG-151).

    A load runs from the pack when its stated range holds the pack's whole window, empty to full (`feeds_direct`); otherwise it takes
    the highest output exactly inside its stated range. Returns (rail watts by voltage, loads fed from the pack or an output, loads no
    output can feed, loads whose missing bounds leave their supply unproved). A load that draws nothing needs no supply."""
    rails: dict[float, float] = {}
    served: list[RailLoad] = []
    unmet: list[RailLoad] = []
    unproved: list[RailLoad] = []
    for ld in loads:
        if ld.draws_nothing():
            continue
        direct = feeds_direct(ld, window, cells)
        if direct:
            served.append(ld)
            continue
        fits = [(range_holds(bv, bv, ld.input_v_min, ld.input_v_max), bv) for bv, _ in bec_outputs]
        usable = [bv for fit, bv in fits if fit]
        if usable:
            v = max(usable)
            rails[v] = rails.get(v, 0.0) + (ld.power_w or 0.0)  # a draw the record does not state adds none here; assign_outputs names it
            served.append(ld)
        elif direct is None or any(fit is None for fit, _ in fits):
            unproved.append(ld)
        else:
            unmet.append(ld)
    return rails, served, unmet, unproved


CSI_CAMERA_ROLES = ("cam_down", "cam_fwd")  # an autonomous build's cameras, fed by its onboard computer over CSI or USB


def loads_of(avionics: dict) -> list[RailLoad]:
    """Every load among the avionics with the input range it publishes (ENG-152): a part's stated draw, None when it states none; an
    onboard computer at its maximum draw (else its typical) plus the cameras it feeds over CSI or USB, which are no loads of their own;
    a fibre kit's airborne unit at its airborne_power_w; a release servo at its stated voltage, its stall current a momentary load.
    Regulators are supplies; a part whose schema has no power figure (an antenna, a PDB) draws through another part and is no load."""
    out: list[RailLoad] = []
    fed = [role for role in CSI_CAMERA_ROLES if role in avionics and "compute" in avionics and getattr(avionics[role], "system", None) in ("mipi", "usb")]
    for role, c in avionics.items():
        kind = getattr(getattr(c, "category", None), "value", None)
        if kind == "regulator" or role in fed:
            continue
        if kind == "fibre_kit":
            out.append(RailLoad(role, f"{c.name} airborne unit", c.airborne_power_w, c.input_v_min, c.input_v_max, None))
            continue
        if kind == "release":
            volts = getattr(c, "voltage_v", None)
            out.append(RailLoad(role, c.name, None, volts, volts, None, momentary_a=getattr(c, "stall_current_a", None)))
            continue
        if kind == "compute":
            own = c.power_w_max if getattr(c, "power_w_max", None) is not None else c.power_w_typ
            extra = [getattr(avionics[r], "power_w", None) for r in fed]
            total = None if own is None or any(x is None for x in extra) else float(own) + sum(float(x) for x in extra if x is not None)
            name = c.name + (f" with {' and '.join(avionics[r].name for r in fed)}" if fed else "")
            out.append(RailLoad(role, name, total, getattr(c, "input_v_min", None), getattr(c, "input_v_max", None), getattr(c, "cells_max", None)))
            continue
        if "power_w" not in type(c).model_fields:
            continue
        pw = getattr(c, "power_w", None)
        out.append(RailLoad(role, c.name, float(pw) if pw is not None else None, getattr(c, "input_v_min", None), getattr(c, "input_v_max", None),
                            getattr(c, "cells_max", None)))
    return out


def board_outputs(*boards) -> list[tuple[float, float, str]]:
    """(volts, amps, the board's name) of every BEC output on the given boards (ESC, flight controller, PDB); None entries are
    skipped. Each output is its own supply: two at one voltage are never pooled (ENG-152)."""
    outs: list[tuple[float, float, str]] = []
    for c in boards:
        for b in (getattr(c, "bec", None) or []):
            outs.append((b.voltage_v, b.current_a, c.name))
    return outs


def assign_outputs(loads: list[RailLoad], outputs: list[tuple[float, float, str]], window: tuple[float, float], cells: int,
                   headroom: float) -> OutputPlan:
    """Each load on one output with its own budget (ENG-152). A load the pack feeds needs none (`feeds_direct`); every other load
    takes, largest current first, the output exactly inside its stated range (`range_holds`) with the most current to spare once its
    current x (1 + headroom) is on it. A load in range of outputs none of which can carry it is overloaded (it needs its own
    regulator); one in range of none is unmet; one whose missing bound leaves the fit open is unproved. A load stating no draw takes
    an output by its range and is named in `undrawn`, so that output's budget is unproved; a load that draws nothing needs none."""
    plan = OutputPlan()
    spare = {i: a for i, (_v, a, _n) in enumerate(outputs)}
    waiting: list[tuple[RailLoad, list[int]]] = []
    for ld in loads:
        if ld.draws_nothing():
            continue
        direct = feeds_direct(ld, window, cells)
        if direct:
            plan.direct.append(ld)
            continue
        fits = [(range_holds(v, v, ld.input_v_min, ld.input_v_max), i) for i, (v, _a, _n) in enumerate(outputs)]
        in_range = [i for fit, i in fits if fit]
        if in_range:
            waiting.append((ld, in_range))
        elif direct is None or any(fit is None for fit, _ in fits):
            plan.unproved.append(ld)
        else:
            plan.unmet.append(ld)

    def need(ld: RailLoad, i: int) -> float | None:
        cur = ld.current_at(outputs[i][0])
        return None if cur is None else cur * (1.0 + headroom)

    waiting.sort(key=lambda w: -max((need(w[0], i) or 0.0) for i in w[1]))
    for ld, in_range in waiting:
        if ld.power_w is None and ld.momentary_a is None:  # placed by its range; its draw is not in the catalogue
            i = max(in_range, key=lambda j: spare[j])
            plan.placed[ld.role] = i
            plan.undrawn.setdefault(i, []).append(ld.role)
            continue
        able = [i for i in in_range if (need(ld, i) or 0.0) <= spare[i]]
        if not able:
            plan.overloaded.append(ld)
            continue
        i = max(able, key=lambda j: spare[j] - (need(ld, j) or 0.0))
        spare[i] -= need(ld, i) or 0.0
        plan.drawn[i] = plan.drawn.get(i, 0.0) + (need(ld, i) or 0.0)
        plan.placed[ld.role] = i
    return plan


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


_UART_NAMES = {"uart", "usart", "serial", "ttl", "ttlserial", "ttluart"}
_CAN_NAMES = {"can", "canbus", "canfd", "dronecan", "uavcan"}  # DroneCAN and UAVCAN are protocols on a CAN bus


def port_kinds(interface: str | None) -> list[str]:
    """The ports an interface field names, in order, each as 'UART', 'CAN' or the name as printed in capitals: 'UART / I2C' gives
    ['UART', 'I2C'], 'DroneCAN' ['CAN']. Empty when the field is absent."""
    if not interface:
        return []
    out: list[str] = []
    for token in re.split(r"\s*(?:/|,|\+|&|\band\b|\bor\b)\s*", interface, flags=re.I):
        word = token.strip()
        if not word:
            continue
        key = re.sub(r"[\s_-]", "", word.lower()).replace("²", "2")
        kind = "UART" if key in _UART_NAMES else ("CAN" if key in _CAN_NAMES else ("I2C" if key == "i2c" else word.upper()))
        if kind not in out:
            out.append(kind)
    return out


# Whether a firmware runs a GPS on a CAN port (ENG-141): ArduPilot (its DroneCAN driver) and PX4 (its UAVCAN / DroneCAN driver) do;
# Betaflight has no CAN driver. A firmware not named here, INAV among them, or an absent one leaves a CAN GPS UNVERIFIED (rule 5).
CAN_GPS_FIRMWARE: dict[str, bool] = {"ardupilot": True, "px4": True, "betaflight": False}
FIRMWARE_NAMES = {"ardupilot": "ArduPilot", "px4": "PX4", "betaflight": "Betaflight", "inav": "INAV"}


def drives_can_gps(firmware: str | None) -> bool | None:
    """Whether the firmware runs a GPS on a CAN port (`CAN_GPS_FIRMWARE`); None for a firmware the table does not name or none."""
    return CAN_GPS_FIRMWARE.get((firmware or "").lower())


def firmware_name(firmware: str | None) -> str:
    """The firmware as its project spells it ('ardupilot' gives 'ArduPilot'); 'n/a' when absent."""
    return FIRMWARE_NAMES.get((firmware or "").lower(), firmware or "n/a")


def _uart_port(uarts: int | None) -> tuple[str, str]:
    """(state, why) of a UART for a GPS: the controller's stated UART count. The budget is the serial ports proof's."""
    if uarts is None:
        return "unverified", "the controller's UART count is not in the catalogue"
    if uarts < 1:
        return "fail", "the controller states no UART"
    return "ok", "a UART, counted in the serial ports proof"


def sensor_port(interface: str | None, uarts: int | None, can_ports: int | None, firmware: str | None,
                listed: bool = True) -> tuple[str | None, str, str]:
    """The flight-controller port a rangefinder or optical-flow sensor takes by the interfaces it prints (ENG-144), as (port, state,
    why), state 'ok', 'fail' or 'unverified': a UART when it prints one (TTL serial; the controller's UART count, the budget the
    serial ports proof's); a CAN port when it prints CAN and no UART (the controller's CAN count and a firmware that drives a CAN
    device, as a GPS's is judged); an I2C bus when it prints I2C alone, which stays unverified since the controller schema counts
    no I2C buses; anything else (RS-232 or RS-485 alone, which a controller's TTL UART does not take) unverified, naming what it
    prints. An absent interface is unverified."""
    kinds = port_kinds(interface)
    if not kinds:
        return None, "unverified", "the sensor's interface is not in the catalogue"
    if "UART" in kinds:
        state, why = _uart_port(uarts)
        return "UART", state, why
    if "CAN" in kinds:
        state, why = _can_port(can_ports, firmware, listed)
        return "CAN", state, why
    if "I2C" in kinds:
        return "I2C", "unverified", "an I2C bus: the controller schema counts no I2C buses"
    return kinds[0], "unverified", f"it prints {interface}, which a flight controller's TTL UART does not take without a converter"


def _can_port(can_ports: int | None, firmware: str | None, listed: bool = True) -> tuple[str, str]:
    """(state, why) of a CAN port for a GPS: the controller states one and the build's firmware drives a GPS on it
    (`CAN_GPS_FIRMWARE`). A firmware without a CAN driver is 'fail' whatever the port count; an absent count, an absent firmware,
    one the table does not name, or one the controller does not list (`listed` False: it lists no firmware, so whether it runs
    the build's is not in the catalogue) is 'unverified'."""
    drives = drives_can_gps(firmware)
    name = firmware_name(firmware)
    if drives is False:
        return "fail", f"{name} has no CAN driver for a GPS"
    if can_ports is None:
        return "unverified", "the controller's CAN port count is not in the catalogue"
    if can_ports < 1:
        return "fail", "the controller states no CAN port"
    stated = f"the controller states {can_ports} CAN port{'s' if can_ports != 1 else ''}"
    if drives is None:
        unknown = "the build's firmware is not in the catalogue" if not firmware else f"whether {name} drives a GPS on a CAN port is not settled"
        return "unverified", f"{stated}, but {unknown}"
    if not listed:
        return "unverified", f"{stated} and {name} drives a CAN GPS, but the controller lists no firmware, so whether it runs {name} is not in the catalogue"
    return "ok", f"CAN bus: {stated} and {name} drives a CAN GPS"


def gps_port(interface: str | None, uarts: int | None, can_ports: int | None, firmware: str | None,
             listed: bool = True) -> tuple[str | None, str, str]:
    """The flight-controller port a GPS takes by its interface (ENG-141), as (port, state, why); state is 'ok', 'fail' or
    'unverified'. Each port the interface offers is judged on its own: a UART by the controller's UART count, a CAN port by its CAN
    port count and by the build's firmware (`firmware`, `_can_port`: ArduPilot and PX4 drive a CAN GPS, Betaflight does not; `listed`
    False when the controller lists no firmware, so whether it runs the build's is not settled). The
    GPS takes the best of them: an 'ok' port, a CAN port before a UART (it leaves the UART free), else one the figures cannot
    settle, else 'fail'; when no offered port is 'ok' the why names each ('UART: ...; CAN: ...') and a tie names both ('UART or
    CAN'). A port the controller states it has none of is 'fail'; an absent interface, count or firmware, or an interface the
    controller schema carries no port count for is 'unverified' (CLAUDE.md rule 5), never a FAIL while another port may fit. The
    UART budget itself is the serial ports proof's (`uart_check`, `gps_uart_need`)."""
    kinds = port_kinds(interface)
    if not kinds:
        return None, "unverified", "the GPS interface is not in the catalogue"
    judged: dict[str, tuple[str, str]] = {}
    for kind in kinds:
        if kind == "CAN":
            judged[kind] = _can_port(can_ports, firmware, listed)
        elif kind == "UART":
            judged[kind] = _uart_port(uarts)
    if not judged:
        return kinds[0], "unverified", f"the controller schema carries no {kinds[0]} port count"
    order = {"ok": 0, "unverified": 1, "fail": 2}
    port = min(judged, key=lambda k: (order[judged[k][0]], k != "CAN"))
    state, why = judged[port]
    if state != "ok" and len(judged) > 1:
        tied = [k for k, (s, _) in judged.items() if s == state]
        port = " or ".join(tied)
        why = "; ".join(f"{k}: {w}" for k, (_, w) in judged.items())
    return port, state, why


def gps_uart_need(interface: str | None, uarts: int | None, can_ports: int | None, firmware: str | None, listed: bool = True) -> tuple[str, str]:
    """Whether a GPS takes one of the controller's UARTs, for the serial ports proof (ENG-141), as (need, why): 'yes' when it offers a
    UART and no CAN port can take it instead (`_can_port` refutes it); 'maybe' with the reason when that cannot be settled: its
    interface is absent, or it offers a CAN port too whose count or firmware driver is not settled; 'no' when it takes a CAN port
    or offers no UART."""
    kinds = port_kinds(interface)
    if not kinds:
        return "maybe", "the GPS interface is not in the catalogue"
    if "UART" not in kinds:
        return "no", ""
    if "CAN" in kinds:
        state, why = _can_port(can_ports, firmware, listed)
        if state == "ok":
            return "no", ""
        if state == "unverified":
            return "maybe", f"the GPS may take a CAN port instead ({why})"
    return "yes", ""


def uart_check(uarts_available: int | None, uarts_needed: int, what: list[str]) -> ElectricalCheck:
    if uarts_available is None:
        return ElectricalCheck("Serial ports", True, f"{uarts_needed} needed ({', '.join(what)})", "UART count not in catalogue", "cannot verify")
    ok = uarts_available >= uarts_needed
    return ElectricalCheck("Serial ports", ok, f"{uarts_needed} UARTs needed ({', '.join(what)})", f"{uarts_available} UARTs",
                           f"{uarts_available - uarts_needed} spare" if ok else "not enough serial ports")


def motor_outputs_check(outputs_fc: int | None, esc_channels_total: int | None, rotors: int) -> list[ElectricalCheck]:
    """The flight controller's motor outputs and the ESC channels against the rotors; a count the catalogue does not hold (None) gives a
    check that cannot verify (the caller's UNVERIFIED), never a pass on an assumed count."""
    out = []
    if outputs_fc is None:
        out.append(ElectricalCheck("Flight controller motor outputs", True, f"{rotors} rotors", "output count not in catalogue", "cannot verify"))
    else:
        out.append(ElectricalCheck("Flight controller motor outputs", outputs_fc >= rotors, f"{rotors} rotors", f"{outputs_fc} motor outputs",
                                   "" if outputs_fc >= rotors else "the board cannot drive this many motors"))
    if esc_channels_total is None:
        out.append(ElectricalCheck("ESC channels", True, f"{rotors} rotors", "ESC channel count not in catalogue", "cannot verify"))
    else:
        out.append(ElectricalCheck("ESC channels", esc_channels_total >= rotors, f"{rotors} rotors", f"{esc_channels_total} ESC channels",
                                   "" if esc_channels_total >= rotors else "a 4-in-1 drives four motors; use one ESC per arm or a 6-channel board"))
    return out


def hardware_mass_g(frame_g: float, motors_g: float, escs_g: float, max_pack_current_a: float, policy: Policy) -> float:
    return policy.hardware_mass_fixed_g + policy.hardware_mass_fraction * (frame_g + motors_g + escs_g) + policy.hardware_mass_per_amp_g * max_pack_current_a
