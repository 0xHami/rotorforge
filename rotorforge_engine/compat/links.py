"""Radio link range (PHY-014): every RF link the mission flies on, checked at the mission's farthest point.

The links: on `radio_fpv` the control link (radio handset to receiver) and the video link (VTX, through the antenna
fitted to it when there is one, to the goggles or monitor); on a fibre build the RF backup link (radio handset to
receiver) that takes over on a fibre break, its video going down the fibre. `autonomous_onboard` flies without RF:
its receiver and development video are bench and development links, never checked against the mission.

The farthest point from the pilot is `range_km`: the engine's mission range is the distance reached from the launch
point (`physics/performance.py` `simulate`: half the distance flown on a round trip, all of it one way) and the range
check compares that with `range_km`. A requirement without `range_km` has no farthest point, so no link-range proof is
made, just as no range check is.

Each link is compared field against field (CLAUDE.md rule 5): transmit power, both antenna gains, the receiver's
sensitivity and the band give the budget reach (`physics/link.py`) with the policy fade margin; the lowest maximum
range a maker states for either end bounds it. A stated maximum range below the need refutes the link on its own;
any other missing figure leaves it UNVERIFIED, naming the field.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ..physics.link import BUDGET, STATED, LinkBudget, dbm_from_mw, link_budget
from ..policy import Policy
from ..schema import VTX, ComponentBase, ControlSystem, Proof, ProofState, Receiver, RequirementSet

CONTROL = "Control link range"
VIDEO = "Video link range"
RF_BACKUP = "RF backup link range"
LINK_INTERFACES = (CONTROL, VIDEO, RF_BACKUP)

# the transmitting and receiving role of each link, as the plan names them; they label a missing field
_ROLES = {CONTROL: ("radio", "receiver"), VIDEO: ("vtx", "goggles"), RF_BACKUP: ("radio", "receiver")}
_LABEL = {CONTROL: "control", VIDEO: "video", RF_BACKUP: "RF backup"}


def farthest_point_m(req: RequirementSet) -> float | None:
    """Distance from the pilot to the mission's farthest point, metres: `range_km` for a round trip and one way
    alike (the engine's mission range is the distance reached, module docstring). None when the requirement states
    no range."""
    return req.range_km * 1000.0 if req.range_km else None


@dataclass(frozen=True)
class LinkCheck:
    """One RF link at the mission's farthest point, with every figure the proof and a refusal print."""

    link: str  # CONTROL | VIDEO | RF_BACKUP, the proof's interface
    tx_name: str
    rx_name: str
    need_m: float
    freq_mhz: float
    fade_margin_db: float
    tx_mw: float | None
    tx_gain_dbi: float | None
    rx_gain_dbi: float | None
    sensitivity_dbm: float | None
    sensitivity_mode: str | None
    stated_max_m: float | None  # the lowest maximum range a maker states for either end
    stated_by: str | None  # the part whose maker states it
    budget: LinkBudget | None  # None while a budget figure is missing
    missing: tuple[str, ...]  # absent fields as "<role> <field> (<part>)"

    @property
    def label(self) -> str:
        return _LABEL[self.link]

    @property
    def reach_m(self) -> float | None:
        """The distance the link reaches: the budget reach bounded by the stated maximum range, or the stated range
        alone when it falls short of the need; None when the figures cannot say."""
        if self.budget is not None:
            return self.budget.reach_m
        if self.stated_max_m is not None and self.stated_max_m < self.need_m:
            return self.stated_max_m
        return None

    @property
    def governed_by(self) -> str | None:
        """BUDGET or STATED: which limit sets the reach."""
        if self.budget is not None:
            return self.budget.governed_by
        return STATED if self.reach_m is not None else None

    @property
    def state(self) -> ProofState:
        reach = self.reach_m
        if reach is None:
            return ProofState.UNVERIFIED
        return ProofState.OK if reach >= self.need_m else ProofState.FAIL

    @property
    def ratio(self) -> float:
        """Reach over need (>= 1 passes); 0 when the reach is unknown."""
        reach = self.reach_m
        return reach / self.need_m if reach is not None else 0.0

    def limit_text(self) -> str:
        """What sets the reach, in words."""
        if self.governed_by == STATED:
            text = f"{self.stated_by}'s stated maximum range"
            if self.budget is not None:
                text += f"; the budget alone allows {self.budget.budget_reach_m / 1000.0:.2f} km"
            return text
        return f"link budget with the {self.fade_margin_db:g} dB fade margin"


def _positive(v: float | None) -> float | None:
    return v if v is not None and v > 0 else None


def check_link(link: str, tx: ComponentBase, rx: ComponentBase, freq_mhz: float, need_m: float, fade_margin_db: float,
               tx_antenna: ComponentBase | None = None) -> LinkCheck:
    """One link from its parts' own fields. Assumes `tx` carries `power_mw_max`, `antenna_gain_dbi` and
    `max_range_km` (VTX, radio handset) and `rx` carries `sensitivity_dbm`, `sensitivity_mode`, `antenna_gain_dbi`
    and `max_range_km` (receiver, goggles or monitor). An antenna fitted to the transmitter (`tx_antenna`, an Antenna
    with `gain_dbi`) replaces the gain of the unit's own antenna. A power or band that is not positive counts as
    missing. The budget is free space between the antennas (`physics/link.py`)."""
    tx_role, rx_role = _ROLES[link]
    missing: list[str] = []
    tx_mw = _positive(getattr(tx, "power_mw_max", None))
    if tx_mw is None:
        missing.append(f"{tx_role} power_mw_max ({tx.name})")
    if tx_antenna is not None:
        tx_gain = getattr(tx_antenna, "gain_dbi", None)
        if tx_gain is None:
            missing.append(f"antenna gain_dbi ({tx_antenna.name})")
    else:
        tx_gain = getattr(tx, "antenna_gain_dbi", None)
        if tx_gain is None:
            missing.append(f"{tx_role} antenna_gain_dbi ({tx.name})")
    rx_gain = getattr(rx, "antenna_gain_dbi", None)
    if rx_gain is None:
        missing.append(f"{rx_role} antenna_gain_dbi ({rx.name})")
    sens = getattr(rx, "sensitivity_dbm", None)
    if sens is None:
        missing.append(f"{rx_role} sensitivity_dbm ({rx.name})")
    freq = _positive(freq_mhz)
    if freq is None:
        missing.append(f"band_mhz ({rx.name if link != VIDEO else tx.name})")
    stated = [(r * 1000.0, part.name) for part in (tx, rx) if (r := _positive(getattr(part, "max_range_km", None))) is not None]
    stated_max_m: float | None = min(stated)[0] if stated else None
    stated_by: str | None = min(stated)[1] if stated else None
    budget = None
    if tx_mw is not None and tx_gain is not None and rx_gain is not None and sens is not None and freq is not None:
        budget = link_budget(dbm_from_mw(tx_mw), tx_gain, rx_gain, sens, fade_margin_db, freq * 1e6, need_m, stated_max_m)
    return LinkCheck(link=link, tx_name=tx.name + (f" with {tx_antenna.name}" if tx_antenna is not None else ""), rx_name=rx.name,
                     need_m=need_m, freq_mhz=freq_mhz, fade_margin_db=fade_margin_db, tx_mw=tx_mw, tx_gain_dbi=tx_gain,
                     rx_gain_dbi=rx_gain, sensitivity_dbm=sens, sensitivity_mode=getattr(rx, "sensitivity_mode", None),
                     stated_max_m=stated_max_m, stated_by=stated_by, budget=budget, missing=tuple(missing))


def link_tier(lc: LinkCheck | None) -> int:
    """Selection order of a link: 0 verified to reach (or nothing to check), 1 unverified, 2 refuted."""
    if lc is None or lc.state == ProofState.OK:
        return 0
    return 1 if lc.state == ProofState.UNVERIFIED else 2


def mission_links(avionics: dict[str, ComponentBase], ground_kit: dict[str, ComponentBase], req: RequirementSet,
                  policy: Policy) -> list[LinkCheck]:
    """The RF links of a selection that the mission flies on (module docstring), each at the farthest point with the
    policy fade margin. Empty when the requirement states no range or the control system flies without RF."""
    need_m = farthest_point_m(req)
    if need_m is None or req.control_system == ControlSystem.AUTONOMOUS_ONBOARD:
        return []
    fade = policy.link_fade_margin_db
    out: list[LinkCheck] = []
    rx, radio = avionics.get("receiver"), ground_kit.get("radio")
    if isinstance(rx, Receiver) and radio is not None:
        out.append(check_link(RF_BACKUP if req.is_fibre() else CONTROL, radio, rx, rx.band_mhz, need_m, fade))
    vtx, gog = avionics.get("vtx"), ground_kit.get("goggles")
    if req.control_system == ControlSystem.RADIO_FPV and isinstance(vtx, VTX) and gog is not None:
        out.append(check_link(VIDEO, vtx, gog, vtx.band_mhz, need_m, fade, tx_antenna=avionics.get("antenna")))
    return out


def failing_links(avionics: dict[str, ComponentBase], ground_kit: dict[str, ComponentBase], req: RequirementSet,
                  policy: Policy) -> list[LinkCheck]:
    """The mission links of a selection (`mission_links`) that fall short of the farthest point: the ones whose FAIL
    proof refuses the build."""
    return [lc for lc in mission_links(avionics, ground_kit, req, policy) if lc.state == ProofState.FAIL]


@dataclass(frozen=True)
class LinkShortfall:
    """What a refusal says about the radio links that fall short of the farthest point (CLAUDE.md rule 6): what was
    asked, how far each link reaches with the parts that make it, by how much each falls short, and what to relax."""

    asked: str
    possible: str
    short: str
    relax: tuple[str, ...]


def link_shortfall(short: Sequence[LinkCheck], best_of_catalogue: bool = True) -> LinkShortfall:
    """The refusal text for `short`, links that each FAIL at the same farthest point (`failing_links`), so both refusal
    paths print the same numbers. `best_of_catalogue`: the links are the farthest-reaching pairing the catalogue offers
    for the build (a search, where the planner keeps that pairing when every pairing falls short); False for the parts
    a reevaluation was given. The fade margin to relax is the one the links were checked with."""
    need_km = short[0].need_m / 1000.0

    def whose(lc: LinkCheck) -> str:
        return f"the best {lc.label} link the catalogue offers for this build" if best_of_catalogue else f"the {lc.label} link"

    relax = ["range_km"]
    budget_bound = [lc for lc in short if lc.governed_by == BUDGET]
    if budget_bound:
        relax += [f"link_fade_margin_db (margin override, {budget_bound[0].fade_margin_db:g} dB now)",
                  "add a transmitter with more power, a receiver with better sensitivity or higher-gain antennas to the catalogue"]
    relax += [f"add {lc.label} link parts whose makers state a range of at least {need_km:g} km to the catalogue" for lc in short if lc.governed_by == STATED]
    return LinkShortfall(
        asked="; ".join(f"the {lc.label} link to reach {need_km:g} km, the mission's farthest point" for lc in short),
        possible="; ".join(f"{(lc.reach_m or 0.0) / 1000.0:.2f} km is the farthest {whose(lc)} reaches, {lc.tx_name} to {lc.rx_name} ({lc.limit_text()})"
                           for lc in short),
        short="; ".join(f"the {lc.label} link falls {(lc.need_m - (lc.reach_m or 0.0)) / 1000.0:.2f} km short" for lc in short),
        relax=tuple(relax))


def _fmt(v: float | None, unit: str, spec: str = "g") -> str:
    return "n/a" if v is None else f"{v:{spec}} {unit}"


def link_proof(lc: LinkCheck, one_way: bool) -> Proof:
    """The compatibility proof of one link: OK with the reach and the distance needed, FAIL with both numbers,
    UNVERIFIED naming the absent fields."""
    need_km = lc.need_m / 1000.0
    mode = f" at {lc.sensitivity_mode}" if lc.sensitivity_mode else ""
    tx_dbm = f" ({dbm_from_mw(lc.tx_mw):.1f} dBm)" if lc.tx_mw is not None else ""
    chosen = (f"{lc.tx_name}: {_fmt(lc.tx_mw, 'mW')}{tx_dbm}, antenna {_fmt(lc.tx_gain_dbi, 'dBi')}; "
              f"{lc.rx_name}: sensitivity {_fmt(lc.sensitivity_dbm, 'dBm')}{mode}, antenna {_fmt(lc.rx_gain_dbi, 'dBi')}; {lc.freq_mhz:g} MHz")
    requirement = f"reach {need_km:g} km, the farthest point of the {'one-way' if one_way else 'round-trip'} mission"
    state = lc.state
    reach = lc.reach_m
    if state == ProofState.UNVERIFIED or reach is None:
        stated = f"; the maker states {lc.stated_max_m / 1000.0:g} km ({lc.stated_by})" if lc.stated_max_m is not None else ""
        return Proof(interface=lc.link, requirement=requirement, chosen=chosen, state=ProofState.UNVERIFIED, result="Cannot verify",
                     margin="missing: " + ", ".join(lc.missing) + stated + "; check by hand before ordering")
    db_text = ""
    if lc.budget is not None and lc.governed_by == BUDGET:
        db_text = (f"; {lc.budget.margin_at_need_db:+.1f} dB at {need_km:g} km against the {lc.budget.sensitivity_dbm:g} dBm sensitivity"
                   f" plus the {lc.fade_margin_db:g} dB fade margin")
    tail = ("; missing: " + ", ".join(lc.missing)) if lc.missing else ""
    if state == ProofState.OK:
        return Proof(interface=lc.link, requirement=requirement, chosen=chosen, state=state, result="Reaches the farthest point",
                     margin=f"reaches {reach / 1000.0:.2f} km against {need_km:g} km needed ({lc.limit_text()}){db_text}")
    return Proof(interface=lc.link, requirement=requirement, chosen=chosen, state=ProofState.FAIL, result="Falls short of the farthest point",
                 margin=f"reaches {reach / 1000.0:.2f} km, {need_km:g} km needed ({lc.limit_text()}){db_text}{tail}")


def link_proofs(avionics: dict[str, ComponentBase], ground_kit: dict[str, ComponentBase], req: RequirementSet,
                policy: Policy) -> list[Proof]:
    """One proof per mission RF link (`mission_links`)."""
    return [link_proof(lc, bool(req.one_way)) for lc in mission_links(avionics, ground_kit, req, policy)]


def is_link_proof(p: Proof) -> bool:
    """A proof made here (by its interface name): the refusal logic tells a radio link from the airframe's proofs."""
    return p.interface in LINK_INTERFACES


__all__ = ["CONTROL", "LINK_INTERFACES", "RF_BACKUP", "VIDEO", "LinkCheck", "LinkShortfall", "check_link", "failing_links", "farthest_point_m",
           "is_link_proof", "link_proof", "link_proofs", "link_shortfall", "link_tier", "mission_links"]
