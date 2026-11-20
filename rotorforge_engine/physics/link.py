"""Radio link range (PHY-014): free-space path loss, received power and the distance a link reaches.

Pure functions on numbers; `compat/links.py` reads the components and the mission. Free space only, between the two
antennas, with no cable or mismatch loss: the losses beyond free space (multipath, body shadowing, polarisation and
antenna pattern) are the policy fade margin, which the caller passes in.

    FSPL (dB) = 20 log10(d / m) + 20 log10(f / Hz) + 20 log10(4 pi / c) = 20 log10(d) + 20 log10(f) - 147.55
    P_rx (dBm) = P_tx (dBm) + G_tx (dBi) + G_rx (dBi) - FSPL
    reach: the d at which P_rx = sensitivity + fade margin; a stated maximum range bounds it (the lower governs).
    stated reach: a maker's stated range read as the zero-margin reach, shortened by the fade margin: d = stated x 10^(-margin / 20).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

SPEED_OF_LIGHT_MS = 299_792_458.0  # exact: the SI definition of the metre
FSPL_CONSTANT_DB = 20.0 * math.log10(4.0 * math.pi / SPEED_OF_LIGHT_MS)  # -147.55 dB for d in metres and f in hertz

BUDGET = "link budget"
STATED = "stated maximum range"
STATED_LESS_FADE = "stated maximum range less the fade margin"


def dbm_from_mw(power_mw: float) -> float:
    """Power in dBm from milliwatts, 10 log10(P / 1 mW). Assumes P > 0."""
    return 10.0 * math.log10(power_mw)


def fspl_db(distance_m: float, freq_hz: float) -> float:
    """Free-space path loss between isotropic antennas, dB. Assumes d > 0 and f > 0 and the far field (d many
    wavelengths): 20 log10(d m) + 20 log10(f Hz) - 147.55."""
    return 20.0 * math.log10(distance_m) + 20.0 * math.log10(freq_hz) + FSPL_CONSTANT_DB


def received_dbm(tx_dbm: float, tx_gain_dbi: float, rx_gain_dbi: float, distance_m: float, freq_hz: float) -> float:
    """Power at the receiver input, dBm: transmit power plus both antenna gains minus free-space path loss. Assumes
    the antennas face each other at their stated gain and no cable, connector or mismatch loss."""
    return tx_dbm + tx_gain_dbi + rx_gain_dbi - fspl_db(distance_m, freq_hz)


def budget_reach_m(tx_dbm: float, tx_gain_dbi: float, rx_gain_dbi: float, sensitivity_dbm: float, fade_margin_db: float,
                   freq_hz: float) -> float:
    """Distance at which the received power falls to the sensitivity plus the fade margin, metres: the free-space
    loss equation solved for d. Assumes the same free-space conditions as `received_dbm`."""
    allowed_loss_db = tx_dbm + tx_gain_dbi + rx_gain_dbi - sensitivity_dbm - fade_margin_db
    return 10.0 ** ((allowed_loss_db - 20.0 * math.log10(freq_hz) - FSPL_CONSTANT_DB) / 20.0)


def faded_stated_range_m(stated_max_m: float, fade_margin_db: float) -> float:
    """A maker's stated maximum range shortened by the fade margin, metres: stated x 10^(-margin / 20). Assumes the stated range is
    the distance at which the received power falls to the sensitivity (stated unobstructed and free of interference, so with no
    margin) and free space between the antennas as in `budget_reach_m`, where the received power falls 20 dB per decade of
    distance: keeping the margin above the sensitivity reaches a tenth of the stated range at 20 dB, all of it at 0 dB."""
    return stated_max_m * 10.0 ** (-fade_margin_db / 20.0)


@dataclass(frozen=True)
class LinkBudget:
    """One link evaluated at the distance the mission needs; every number the proof and the refusal print."""

    freq_hz: float
    tx_dbm: float
    tx_gain_dbi: float
    rx_gain_dbi: float
    sensitivity_dbm: float
    fade_margin_db: float
    need_m: float
    budget_reach_m: float
    stated_max_m: float | None  # the lowest maximum range a maker states for this link, if any
    reach_m: float  # the lower of the budget reach and the stated maximum range
    governed_by: str  # BUDGET or STATED
    received_dbm_at_need: float
    required_dbm: float  # sensitivity + fade margin

    @property
    def passes(self) -> bool:
        return self.reach_m >= self.need_m

    @property
    def margin_at_need_db(self) -> float:
        """Received power at the needed distance above (+) or below (-) the sensitivity plus the fade margin."""
        return self.received_dbm_at_need - self.required_dbm


def link_budget(tx_dbm: float, tx_gain_dbi: float, rx_gain_dbi: float, sensitivity_dbm: float, fade_margin_db: float,
                freq_hz: float, need_m: float, stated_max_m: float | None = None) -> LinkBudget:
    """The link at the needed distance: received power there, the budget reach, and the reach after a stated maximum
    range bounds it (the lower of the two governs, and the result names which). Assumes need_m > 0, freq_hz > 0."""
    reach_budget = budget_reach_m(tx_dbm, tx_gain_dbi, rx_gain_dbi, sensitivity_dbm, fade_margin_db, freq_hz)
    stated_wins = stated_max_m is not None and stated_max_m < reach_budget
    return LinkBudget(
        freq_hz=freq_hz, tx_dbm=tx_dbm, tx_gain_dbi=tx_gain_dbi, rx_gain_dbi=rx_gain_dbi, sensitivity_dbm=sensitivity_dbm,
        fade_margin_db=fade_margin_db, need_m=need_m, budget_reach_m=reach_budget, stated_max_m=stated_max_m,
        reach_m=stated_max_m if stated_wins and stated_max_m is not None else reach_budget,
        governed_by=STATED if stated_wins else BUDGET,
        received_dbm_at_need=received_dbm(tx_dbm, tx_gain_dbi, rx_gain_dbi, need_m, freq_hz),
        required_dbm=sensitivity_dbm + fade_margin_db,
    )


__all__ = ["BUDGET", "FSPL_CONSTANT_DB", "SPEED_OF_LIGHT_MS", "STATED", "STATED_LESS_FADE", "LinkBudget", "budget_reach_m", "dbm_from_mw",
           "faded_stated_range_m", "fspl_db", "link_budget", "received_dbm"]
