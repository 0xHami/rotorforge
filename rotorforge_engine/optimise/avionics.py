"""Control-system-first: which avionics a build must carry, chosen from the catalogue by objective.

Also the per-candidate picks that depend on the propulsion choice: the charger for the fleet
bucket (cells, connector) and stand-alone regulators for loads the pack and the board rails
cannot feed (ENG-054).
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from ..catalog.store import Catalogue
from ..compat.links import CONTROL, RF_BACKUP, VIDEO, LinkCheck, check_link, farthest_point_m, link_tier
from ..electrical import RailLoad, board_becs, loads_of, rail_assignment  # noqa: F401  (re-exported for the search)
from ..policy import Policy
from ..schema import (
    VTX,
    Battery,
    Category,
    ComponentBase,
    ControlSystem,
    FibreKit,
    Objective,
    Receiver,
    Regulator,
    RequirementSet,
    Sensor,
    VideoSystem,
)
from .reliability import reliability_index


@dataclass
class AvionicsPlan:
    aircraft: dict[str, ComponentBase] = field(default_factory=dict)  # role -> component
    ground_kit: dict[str, ComponentBase] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)  # roles the catalogue could not fill
    notes: list[str] = field(default_factory=list)


def _pick(cat: Catalogue, policy: Policy, items: Sequence[ComponentBase], objective: Objective) -> ComponentBase | None:
    if not items:
        return None
    scored = []
    for c in items:
        r, _ = reliability_index(c, cat, policy)
        p = cat.unit_price(c.id)
        scored.append((c, r, p))
    if objective == Objective.CHEAP:
        priced = [s for s in scored if s[2] is not None and s[1] >= policy.reliability_floor_cheap]
        if priced:
            return min(priced, key=lambda s: s[2])[0]
    # best reliable: highest index, price breaks ties
    return max(scored, key=lambda s: (round(s[1], 3), -(s[2] if s[2] is not None else 1e9)))[0]


def _shows(g: ComponentBase, system: str) -> bool:
    """Goggles / monitor display this video system (video_systems list, or the legacy protocol field)."""
    systems = {s.lower() for s in (getattr(g, "video_systems", None) or [])}
    if systems:
        return system.lower() in systems
    return (getattr(g, "protocol", "") or "").lower() == system.lower()


def _radio_fits(r: ComponentBase, rx: Receiver) -> bool:
    if (r.protocol or "").lower() != rx.protocol.lower():
        return False
    bands = getattr(r, "bands_mhz", None) or []
    return not bands or any(abs(b - rx.band_mhz) / max(rx.band_mhz, 1e-9) < 0.05 for b in bands)


def _link_pool(options: list[tuple[ComponentBase, list[LinkCheck | None]]]) -> list[ComponentBase]:
    """The options of the best link tier (PHY-014). Each option carries the link of every pairing it allows; its tier
    is its best pairing's: verified to reach the farthest point (or nothing to check) before unverified, and refuted
    only when every option is refuted, then as the single option that reaches farthest, so its FAIL proof refuses the
    build with the numbers and the nearest build (CLAUDE.md rule 6)."""
    if not options:
        return []
    scored: list[tuple[ComponentBase, int, float]] = []
    for c, links in options:
        tier = min((link_tier(lc) for lc in links), default=0)
        reach = max(((lc.reach_m or 0.0) for lc in links if lc is not None), default=0.0)
        scored.append((c, tier, reach))
    best = min(t for _, t, _ in scored)
    if best < 2:
        return [c for c, t, _ in scored if t == best]
    return [max(scored, key=lambda s: s[2])[0]]


def plan_avionics(cat: Catalogue, req: RequirementSet, policy: Policy, rotors: int, need_pdb: bool) -> AvionicsPlan:
    """The avionics the control system needs, chosen by objective. Every RF link the mission flies on is checked at the
    farthest point (compat/links.py): a verified link is preferred over an unverified one and a refuted one is taken
    only when nothing else reaches, the farthest-reaching, whose FAIL proof then refuses the build."""
    plan = AvionicsPlan()
    obj = req.objective
    cs = req.control_system
    far_m = farthest_point_m(req) if cs != ControlSystem.AUTONOMOUS_ONBOARD else None  # autonomy flies without RF
    fade = policy.link_fade_margin_db

    def want(role: str, cands: Sequence[ComponentBase], bucket: str = "aircraft", optional: bool = False) -> ComponentBase | None:
        c = _pick(cat, policy, cands, obj)
        if c is None:
            if optional:
                plan.notes.append(f"optional {role}: nothing suitable in the catalogue")
            else:
                plan.missing.append(role)
            return None
        (plan.aircraft if bucket == "aircraft" else plan.ground_kit)[role] = c
        return c

    receivers = [r for r in cat.of(Category.RECEIVER) if isinstance(r, Receiver)]
    vtxs = [v for v in cat.of(Category.VTX) if isinstance(v, VTX)]
    cams = cat.of(Category.CAMERA)
    ants = cat.of(Category.ANTENNA)
    radios = [g for g in cat.of(Category.RADIO)]
    goggles = [g for g in cat.of(Category.GOGGLES)]

    def complete_digital() -> list[VTX]:
        """Digital video units for which a camera of the same system and goggles that show it both exist."""
        out = []
        for v in vtxs:
            if v.system == "analog":
                continue
            if any(c.system == v.system for c in cams) and any(_shows(g, v.system) for g in goggles):
                out.append(v)
        return out

    def video_choice() -> tuple[list[VTX], list[VTX], str | None]:
        """(the transmitters the request allows, the ones the objective prefers, the note naming that preference)."""
        if req.video_system == VideoSystem.ANALOG:
            return [v for v in vtxs if v.system == "analog"], [], None
        if req.video_system == VideoSystem.DIGITAL:
            return [v for v in vtxs if v.system != "analog"], [], None
        # auto (ENG-081): best-reliable takes a complete digital set when the catalogue has one; cheap takes analog
        if obj == Objective.CHEAP:
            return list(vtxs), [v for v in vtxs if v.system == "analog"], "video system: analog chosen for the cheap objective"
        return list(vtxs), complete_digital(), "video system: digital chosen for best-reliable (a complete digital set exists in the catalogue)"

    def antennas_for(vtx: VTX) -> list[ComponentBase | None]:
        """The antennas an analog transmitter may carry (same fitting, else any); a digital unit keeps its own (None)."""
        if vtx.system != "analog":
            return [None]
        fits = [a for a in ants if vtx.antenna_connector and getattr(a, "connector", "").split(" ")[0].lower() == vtx.antenna_connector.split(" ")[0].lower()]
        return list(fits or ants) or [None]

    def antenna_representatives(vtx: VTX) -> list[ComponentBase | None]:
        """The antennas that decide a transmitter's best link: the budget grows with the antenna gain, so the highest
        published gain stands for every antenna with a gain, and one antenna without a published gain stands for all such
        (their links rest on the stated ranges alone). Exact for the tier and the reach, and linear in the antennas."""
        opts = antennas_for(vtx)
        gained = [a for a in opts if a is not None and getattr(a, "gain_dbi", None) is not None]
        rest = [a for a in opts if a is None or getattr(a, "gain_dbi", None) is None]
        return ([max(gained, key=lambda a: getattr(a, "gain_dbi", 0.0))] if gained else []) + rest[:1]

    def goggles_for(vtx: VTX) -> list[ComponentBase]:
        return [g for g in goggles if _shows(g, vtx.system)] or goggles

    def video_link(vtx: VTX, ant: ComponentBase | None, gog: ComponentBase) -> LinkCheck | None:
        return check_link(VIDEO, vtx, gog, vtx.band_mhz, far_m, fade, tx_antenna=ant) if far_m is not None else None

    def video_kit(vtx_role: str, cam_role: str, ant_role: str, gog_role: str, allowed: list[VTX], preferred: list[VTX] | None = None,
                  note: str | None = None, optional: bool = False) -> None:
        links = {v.id: [video_link(v, a, g) for a in antenna_representatives(v) for g in goggles_for(v)] for v in allowed} if far_m is not None else {v.id: [] for v in allowed}
        pool = _link_pool([(v, links[v.id]) for v in allowed])
        pref_ids = {v.id for v in preferred or []}
        pref = [v for v in pool if v.id in pref_ids]
        if pref:
            pool = pref
            if note:
                plan.notes.append(note)
        elif pref_ids and far_m is not None:
            words = ("verified to reach it", "unverified", "refuted")
            t_pref = min((link_tier(lc) for i in pref_ids for lc in links.get(i, [])), default=0)
            t_pool = min((link_tier(lc) for v in pool for lc in links[v.id]), default=0)
            plan.notes.append(f"video system: the objective's preferred system is passed over; its video link to the {far_m / 1000.0:g} km farthest point is "
                              f"{words[t_pref]}, another system's is {words[t_pool]}")
        vtx = want(vtx_role, pool, optional=optional)
        if isinstance(vtx, VTX):
            want(cam_role, [c for c in cams if getattr(c, "system", None) == vtx.system], optional=optional)
            ant = None
            if vtx.system == "analog":
                ant = want(ant_role, _link_pool([(a, [video_link(vtx, a, g) for g in goggles_for(vtx)]) for a in antennas_for(vtx) if a is not None]), optional=optional)
            want(gog_role, _link_pool([(g, [video_link(vtx, ant, g)]) for g in goggles_for(vtx)]), "ground_kit", optional=optional)

    def radios_for(rx: Receiver) -> list[ComponentBase]:
        return [r for r in radios if _radio_fits(r, rx)] or radios

    def control_link(link: str, radio: ComponentBase, rx: Receiver) -> LinkCheck | None:
        return check_link(link, radio, rx, rx.band_mhz, far_m, fade) if far_m is not None else None

    def receiver_pool(link: str) -> list[ComponentBase]:
        """Receivers by their best pairing with a handset that fits them (`_link_pool`); every receiver without a farthest point."""
        if far_m is None:
            return list(receivers)
        return _link_pool([(r, [control_link(link, t, r) for t in radios_for(r)]) for r in receivers])

    def radio_for(link: str, rx: Receiver) -> None:
        want("radio", _link_pool([(t, [control_link(link, t, rx)]) for t in radios_for(rx)]), "ground_kit")

    if cs == ControlSystem.RADIO_FPV:
        rx = want("receiver", receiver_pool(CONTROL))
        video_kit("vtx", "camera", "antenna", "goggles", *video_choice())
        if isinstance(rx, Receiver):
            radio_for(CONTROL, rx)

    elif cs in (ControlSystem.FIBRE_HUMAN, ControlSystem.FIBRE_AI_GROUND):
        need_m = (req.fibre_length_km or 0.0) * 1000.0
        kits = [k for k in cat.of(Category.FIBRE_KIT) if isinstance(k, FibreKit) and k.length_m >= need_m]
        kits.sort(key=lambda k: k.length_m)  # shortest sufficient spool is lightest
        kit = want("fibre_kit", kits[:3] if kits else [])
        if isinstance(kit, FibreKit):
            accepts = {x.upper() for x in kit.video_in}
            if "CVBS" in accepts or not accepts:
                cam_c = [c for c in cams if c.system == "analog"]
            else:
                cam_c = [c for c in cams if (c.interface or "").upper() in accepts or c.system.upper() in accepts]
            want("camera", cam_c)
            outs = {o.lower() for o in kit.ground_video_out}
            monitors = [g for g in goggles if any(_shows(g, o) for o in outs)] if outs else []
            want("monitor", monitors or goggles, "ground_kit")
        else:
            want("monitor", goggles, "ground_kit")
        pool = receiver_pool(RF_BACKUP)
        rx_c = [r for r in pool if isinstance(r, Receiver) and r.band_mhz < 1000] or pool  # long-range band for the RF failsafe, inside the best link tier
        rx = want("receiver", rx_c)
        if req.payload_kg > 0:
            want("release", [r for r in cat.of(Category.RELEASE) if getattr(r, "rated_load_kg", 0) >= req.payload_kg])
        if isinstance(rx, Receiver):
            radio_for(RF_BACKUP, rx)
        if cs == ControlSystem.FIBRE_AI_GROUND:
            want("ground_computer", cat.of(Category.GROUND_COMPUTER), "ground_kit")
            bridges = [m for m in cat.of(Category.MISC) if (getattr(m, "kind", "") or "").lower() == "input_bridge"]
            want("input_bridge", bridges, "ground_kit", optional=True)  # ENG-082: the AI computer's stick output into the ground unit

    elif cs == ControlSystem.AUTONOMOUS_ONBOARD:
        want("compute", cat.of(Category.COMPUTE))
        gs = [c for c in cams if c.shutter == "global" and c.system in ("mipi", "usb", "ethernet")]
        want("cam_down", gs)
        want("cam_fwd", gs)
        sens = cat.of(Category.SENSOR)
        want("rangefinder", [s for s in sens if isinstance(s, Sensor) and s.kind == "rangefinder"])
        want("optical_flow", [s for s in sens if isinstance(s, Sensor) and s.kind == "optical_flow"])
        if receivers:  # safety link for bench and development; not required by the mission
            rx = _pick(cat, policy, receivers, obj)
            if rx is not None:
                plan.aircraft["receiver"] = rx
                plan.notes.append("RF receiver fitted for bench and development safety only; the mission runs without it")
        if req.payload_kg > 0:
            want("release", [r for r in cat.of(Category.RELEASE) if getattr(r, "rated_load_kg", 0) >= req.payload_kg])
        want("radio", radios, "ground_kit")
        if req.dev_video:  # ENG-083: analog video for development monitoring, never part of the mission
            video_kit("dev_vtx", "dev_camera", "dev_antenna", "dev_goggles", [v for v in vtxs if v.system == "analog"], optional=True)
            plan.notes.append("development video transmitter fitted at the user's request; the mission does not use it")

    if req.needs_gps:
        want("gps", cat.of(Category.GPS))
    if need_pdb:
        want("pdb", cat.of(Category.PDB))
    return plan


# ----------------------------------------------------------------------------- per-candidate picks
def pick_charger(cat: Catalogue, policy: Policy, bat: Battery, objective: Objective) -> ComponentBase | None:
    """Fleet-bucket charger for this pack: cell count covered, matching connector preferred (ENG-073)."""
    chargers = [c for c in cat.of(Category.CHARGER) if (getattr(c, "cells_max", None) or 0) >= bat.cells]
    if not chargers:
        return None
    fam = (bat.connector or "").split("/")[0].strip().split(" ")[0].upper()
    matching = [c for c in chargers if fam and fam in {x.split(" ")[0].upper() for x in (getattr(c, "connectors", None) or [])}]
    return _pick(cat, policy, matching or chargers, objective)


def add_regulators(cat: Catalogue, policy: Policy, avionics: dict[str, ComponentBase], becs: list[tuple[float, float]],
                   bat: Battery, v_pack: float, objective: Objective) -> tuple[dict[str, ComponentBase], list[str]]:
    """Stand-alone regulators for loads no pack voltage or board rail can feed, or whose rail is overloaded (ENG-054).

    A regulator qualifies when its input range covers the pack from full charge to nominal, its output sits inside the
    load's input range, and its continuous current carries the load with the policy BEC headroom. Returns
    {f"regulator_{role}": Regulator} and notes; loads that still have no supply are left to the proofs (WARN).
    """
    regs = [r for r in cat.of(Category.REGULATOR) if isinstance(r, Regulator)]
    added: dict[str, ComponentBase] = {}
    notes: list[str] = []
    if not regs:
        return added, notes
    loads = loads_of(avionics)
    rails, served, unmet = rail_assignment(loads, becs, v_pack, bat.cells)
    # rails that a board BEC cannot carry with headroom are treated as unmet for their loads
    overloaded_v = {v for v, w in rails.items() if sum(a for bv, a in becs if abs(bv - v) < 0.6) < w / v * (1.0 + policy.bec_headroom)}
    need = list(unmet)
    for ld in served:
        if ld.input_v_min is None or (ld.input_v_min <= v_pack <= (ld.input_v_max or 1e9)) or (ld.cells_max is not None and bat.cells <= ld.cells_max):
            continue
        usable = [bv for bv, _ in becs if bv >= ld.input_v_min - 0.3 and (ld.input_v_max is None or bv <= ld.input_v_max + 0.3)]
        if usable and max(usable) in overloaded_v:
            need.append(ld)
    v_full = bat.cells * (bat.v_max_per_cell or 4.2)
    for ld in need:
        ok = []
        for r in regs:
            if not (r.input_v_min <= v_pack and r.input_v_max >= v_full):
                continue
            if ld.input_v_min is not None and not (ld.input_v_min - 0.3 <= r.output_v <= (ld.input_v_max or 1e9) + 0.3):
                continue
            if r.cont_current_a < ld.power_w / r.output_v * (1.0 + policy.bec_headroom):
                continue
            ok.append(r)
        pick = _pick(cat, policy, ok, objective)
        if pick is not None:
            added[f"regulator_{ld.role}"] = pick
            notes.append(f"{ld.role} fed by its own regulator {pick.name} ({pick.output_v:g} V, {pick.cont_current_a:g} A)")
            becs = becs + [(pick.output_v, pick.cont_current_a)]
    return added, notes
