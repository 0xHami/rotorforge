"""Control-system-first: which avionics a build must carry, chosen from the catalogue by objective.

Also the per-candidate picks that depend on the propulsion choice: the charger for the fleet
bucket (cells, connector) and stand-alone regulators for loads the pack and the board rails
cannot feed (ENG-054).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..catalog.store import Catalogue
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


def _pick(cat: Catalogue, policy: Policy, items: list[ComponentBase], objective: Objective) -> ComponentBase | None:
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


def plan_avionics(cat: Catalogue, req: RequirementSet, policy: Policy, rotors: int, need_pdb: bool) -> AvionicsPlan:
    plan = AvionicsPlan()
    obj = req.objective
    cs = req.control_system

    def want(role: str, cands: list[ComponentBase], bucket: str = "aircraft", optional: bool = False) -> ComponentBase | None:
        c = _pick(cat, policy, cands, obj)
        if c is None:
            if optional:
                plan.notes.append(f"optional {role}: nothing suitable in the catalogue")
            else:
                plan.missing.append(role)
            return None
        (plan.aircraft if bucket == "aircraft" else plan.ground_kit)[role] = c
        return c

    receivers = cat.of(Category.RECEIVER)
    vtxs = cat.of(Category.VTX)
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

    def video_choice() -> list[VTX]:
        if req.video_system == VideoSystem.ANALOG:
            return [v for v in vtxs if v.system == "analog"]
        if req.video_system == VideoSystem.DIGITAL:
            return [v for v in vtxs if v.system != "analog"]
        # auto (ENG-081): best-reliable takes a complete digital set when the catalogue has one; cheap takes analog
        if obj == Objective.CHEAP:
            analog = [v for v in vtxs if v.system == "analog"]
            if analog:
                plan.notes.append("video system: analog chosen for the cheap objective")
                return analog
        else:
            digital = complete_digital()
            if digital:
                plan.notes.append("video system: digital chosen for best-reliable (a complete digital set exists in the catalogue)")
                return digital
        return list(vtxs)

    def video_kit(vtx_role: str, cam_role: str, ant_role: str, gog_role: str, candidates: list[VTX], optional: bool = False) -> None:
        vtx = want(vtx_role, candidates, optional=optional)
        if isinstance(vtx, VTX):
            want(cam_role, [c for c in cams if c.system == vtx.system], optional=optional)
            if vtx.system == "analog":
                want(ant_role, [a for a in ants if vtx.antenna_connector and a.connector.split(" ")[0].lower() == vtx.antenna_connector.split(" ")[0].lower()] or ants, optional=optional)
            want(gog_role, [g for g in goggles if _shows(g, vtx.system)] or goggles, "ground_kit", optional=optional)

    if cs == ControlSystem.RADIO_FPV:
        rx = want("receiver", receivers)
        video_kit("vtx", "camera", "antenna", "goggles", video_choice())
        if isinstance(rx, Receiver):
            want("radio", [r for r in radios if _radio_fits(r, rx)] or radios, "ground_kit")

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
        rx_c = [r for r in receivers if r.band_mhz < 1000] or receivers  # long-range band for the RF failsafe
        rx = want("receiver", rx_c)
        if req.payload_kg > 0:
            want("release", [r for r in cat.of(Category.RELEASE) if getattr(r, "rated_load_kg", 0) >= req.payload_kg])
        if isinstance(rx, Receiver):
            want("radio", [r for r in radios if _radio_fits(r, rx)] or radios, "ground_kit")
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
