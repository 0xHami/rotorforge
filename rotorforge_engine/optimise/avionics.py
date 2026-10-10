"""Control-system-first: which avionics a build must carry, chosen from the catalogue by objective."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..catalog.store import Catalogue
from ..policy import Policy
from ..schema import (VTX, Antenna, Camera, Category, ComponentBase, ControlSystem, FibreKit,
                      GroundItem, Objective, Receiver, RequirementSet, Sensor, VideoSystem)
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


def plan_avionics(cat: Catalogue, req: RequirementSet, policy: Policy, rotors: int, need_pdb: bool) -> AvionicsPlan:
    plan = AvionicsPlan()
    obj = req.objective
    cs = req.control_system

    def want(role: str, cands: list[ComponentBase], bucket: str = "aircraft") -> ComponentBase | None:
        c = _pick(cat, policy, cands, obj)
        if c is None:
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

    def video_choice() -> list[VTX]:
        if req.video_system == VideoSystem.ANALOG:
            return [v for v in vtxs if v.system == "analog"]
        if req.video_system == VideoSystem.DIGITAL:
            return [v for v in vtxs if v.system != "analog"]
        return list(vtxs)

    if cs == ControlSystem.RADIO_FPV:
        rx = want("receiver", receivers)
        vtx = want("vtx", video_choice())
        if isinstance(vtx, VTX):
            want("camera", [c for c in cams if c.system == vtx.system])
            if vtx.system == "analog":
                want("antenna", [a for a in ants if vtx.antenna_connector and a.connector.split(" ")[0].lower() == vtx.antenna_connector.split(" ")[0].lower()] or ants)
            want("goggles", [g for g in goggles if (g.protocol or "").lower() == vtx.system] or goggles, "ground_kit")
        if isinstance(rx, Receiver):
            want("radio", [r for r in radios if (r.protocol or "").lower() == rx.protocol.lower()] or radios, "ground_kit")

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
        rx_c = [r for r in receivers if r.band_mhz < 1000] or receivers  # long-range band for the RF failsafe
        rx = want("receiver", rx_c)
        if req.payload_kg > 0:
            want("release", [r for r in cat.of(Category.RELEASE) if getattr(r, "rated_load_kg", 0) >= req.payload_kg])
        if isinstance(rx, Receiver):
            want("radio", [r for r in radios if (r.protocol or "").lower() == rx.protocol.lower()] or radios, "ground_kit")
        want("monitor", goggles, "ground_kit")
        if cs == ControlSystem.FIBRE_AI_GROUND:
            want("ground_computer", cat.of(Category.GROUND_COMPUTER), "ground_kit")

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

    if req.needs_gps:
        want("gps", cat.of(Category.GPS))
    if need_pdb:
        want("pdb", cat.of(Category.PDB))
    return plan
