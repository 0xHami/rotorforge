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
from ..electrical import RailLoad, assign_outputs, board_becs, board_outputs, gps_port, loads_of, pack_window, rail_assignment, range_holds  # noqa: F401  (re-exported for the search)
from ..policy import Policy
from ..schema import (
    RECEIVER_MODELS,
    VTX,
    AirUnit,
    Battery,
    Camera,
    Category,
    ComponentBase,
    ControlSystem,
    FibreKit,
    FlightController,
    Objective,
    Receiver,
    Regulator,
    RequirementSet,
    Sensor,
    Stack,
    VideoSystem,
    closed_link_of,
    takes_camera,
)
from .reliability import reliability_index


@dataclass
class AvionicsPlan:
    aircraft: dict[str, ComponentBase] = field(default_factory=dict)  # role -> component
    ground_kit: dict[str, ComponentBase] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)  # roles the catalogue could not fill
    notes: list[str] = field(default_factory=list)
    integrated: list[str] = field(default_factory=list)  # roles the stack's own receiver or VTX fills (ENG-140)
    unpaired: dict[str, str] = field(default_factory=dict)  # missing role -> why: its parts are in the catalogue and pair with nothing (ENG-142)
    relax: list[str] = field(default_factory=list)  # what to add to the catalogue so a receiver and a handset pair

    def why_missing(self) -> str:
        """Why the plan is incomplete (CLAUDE.md rule 6): the roles the catalogue holds no part for ('catalogue has no goggles'), then
        each role whose parts the catalogue holds but that pair with nothing (`unpaired`), with its reason."""
        roles = list(dict.fromkeys(self.missing))
        absent = [r for r in roles if r not in self.unpaired]
        return "; ".join(([f"catalogue has no {', '.join(absent)}"] if absent else []) + list(dict.fromkeys(self.unpaired[r] for r in roles if r in self.unpaired)))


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


def _radio_fits(r: ComponentBase, rx: ComponentBase) -> bool:
    """A handset fits a receiver when both name the same closed link (ENG-142), or, both of an open protocol, they share the
    protocol and the handset transmits on the receiver's band within 5 % (a handset that lists no band passes here and is
    UNVERIFIED in its proof). A part of a closed link never fits a part of an open protocol, nor one of another closed link."""
    link_r, link_rx = closed_link_of(r), closed_link_of(rx)
    if link_r is not None or link_rx is not None:
        return link_r is not None and link_r == link_rx
    proto, band = getattr(rx, "protocol", None), getattr(rx, "band_mhz", None)
    if not proto or (getattr(r, "protocol", None) or "").lower() != proto.lower():
        return False
    bands = getattr(r, "bands_mhz", None) or []
    return not bands or (band is not None and any(abs(b - band) / max(band, 1e-9) < 0.05 for b in bands))


_NO_PROTOCOL = "no protocol in the catalogue"


def _link_of(c: ComponentBase) -> tuple[bool, str]:
    """(closed, text): the link a receiver or handset pairs by (`_radio_fits`), as a refusal names it: 'the closed link SIYI HM30', or
    its open protocol on the band or bands it prints ('ELRS 2400 MHz', 'ELRS 2400/915 MHz'), the protocol alone without a band."""
    if closed_link_of(c) is not None:
        return True, f"the closed link {getattr(c, 'closed_link', None)}"
    band = getattr(c, "band_mhz", None)
    bands = list(getattr(c, "bands_mhz", None) or ([] if band is None else [band]))
    proto = getattr(c, "protocol", None) or _NO_PROTOCOL
    return False, f"{proto} {'/'.join(f'{b:g}' for b in bands)} MHz" if bands and proto != _NO_PROTOCOL else proto


def _unpaired(receivers: Sequence[ComponentBase], radios: Sequence[ComponentBase]) -> tuple[str, list[str]]:
    """(why, what to add) when the catalogue holds receivers and handsets and none of them pair (ENG-142, CLAUDE.md rule 6): each side
    by the links its parts pair by (`_link_of`, up to three names per link), and per link the part that would pair with it: a closed
    link's other end, a handset or receiver on an open link's protocol and band. Assumes both sides are non-empty and no pair fits."""
    def by_link(parts: Sequence[ComponentBase]) -> dict[tuple[bool, str], list[str]]:
        out: dict[tuple[bool, str], list[str]] = {}
        for p in parts:
            out.setdefault(_link_of(p), []).append(p.name)
        return out

    def listed(groups: dict[tuple[bool, str], list[str]]) -> str:
        return ", ".join(f"{text} ({', '.join(names[:3])}{f' and {len(names) - 3} more' if len(names) > 3 else ''})" for (_, text), names in groups.items())

    rx_links, radio_links = by_link(receivers), by_link(radios)
    why = ("no receiver and radio handset in the catalogue pair (a part of a closed link pairs only with a part of its own link, an open receiver "
           f"with a handset of its protocol on its band): receivers on {listed(rx_links)}; handsets on {listed(radio_links)}")
    relax = [f"add the radio handset of {text} to the catalogue" if closed else f"add a radio handset on {text} to the catalogue"
             for closed, text in rx_links if closed or text != _NO_PROTOCOL]
    relax += [f"add the air unit of {text} to the catalogue" if closed else f"add a receiver on {text} to the catalogue"
              for closed, text in radio_links if closed or text != _NO_PROTOCOL]  # a handset that prints no protocol names no receiver to add
    return why, relax


def _long_range(rx: ComponentBase) -> bool:
    """A receiver on a long-range band (under 1 GHz), the RF backup a fibre build prefers; a closed link that prints no band is not."""
    band = getattr(rx, "band_mhz", None)
    return band is not None and band < 1000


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


def plan_avionics(cat: Catalogue, req: RequirementSet, policy: Policy, rotors: int, need_pdb: bool, stack: Stack | None = None) -> AvionicsPlan:
    """The avionics the control system needs, chosen by objective. Every RF link the mission flies on is checked at the
    farthest point (compat/links.py): a verified link is preferred over an unverified one and a refuted one is taken
    only when nothing else reaches, the farthest-reaching, whose FAIL proof then refuses the build.

    `stack`: the stack or AIO board of the candidate (ENG-140). Its own receiver joins the receivers when a handset of the
    catalogue fits it, its own VTX the transmitters the request allows when the catalogue holds a camera of its video system and
    goggles that show it (`own_video`); when the board's part is among those the plan would choose from (the best link tier, the
    long-range band of a fibre backup, the objective's video system) it fills the role and no separate part is added
    (`AvionicsPlan.integrated`), so a board whose receiver speaks another protocol than the handsets, whose VTX is of another
    video system than the request takes, or whose VTX's video no camera or goggles of the catalogue carry, still gets a separate
    one."""
    plan = AvionicsPlan()
    obj = req.objective
    cs = req.control_system
    far_m = farthest_point_m(req) if cs != ControlSystem.AUTONOMOUS_ONBOARD else None  # autonomy flies without RF
    fade = policy.link_fade_margin_db
    own_rx = stack.receiver if stack is not None else None
    own_vtx = stack.vtx if stack is not None else None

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

    receivers = [r for r in cat.of(Category.RECEIVER) if isinstance(r, RECEIVER_MODELS)]
    vtxs = [v for v in cat.of(Category.VTX) if isinstance(v, VTX)]
    cams = cat.of(Category.CAMERA)
    ants = cat.of(Category.ANTENNA)
    radios = [g for g in cat.of(Category.RADIO)]
    goggles = [g for g in cat.of(Category.GOGGLES)]
    board = stack.name if stack is not None else "the stack"

    def complete_digital(units: list[VTX]) -> list[VTX]:
        """Digital video units for which a camera of the same system and goggles that show it both exist."""
        out = []
        for v in units:
            if v.system == "analog":
                continue
            if any(c.system == v.system for c in cams) and any(_shows(g, v.system) for g in goggles):
                out.append(v)
        return out

    def lacking(system: str) -> list[str]:
        """What the catalogue lacks for a transmitter of this video system: a camera of the system, goggles that show it."""
        return ([f"no {system} camera"] if not any(getattr(c, "system", None) == system for c in cams) else []) + (
            [f"no goggles that show {system} video"] if not any(_shows(g, system) for g in goggles) else [])

    def own_video() -> VTX | None:
        """The board's own VTX when the catalogue holds a camera of its video system and goggles that show it (ENG-140), as the board's
        receiver needs a handset that fits it (`own_receiver`): a transmitter whose video no camera gives or no goggles show is no
        transmitter the plan can use, so a separate one is fitted. The note says why when the request takes the board's video system."""
        if own_vtx is None:
            return None
        lacks = lacking(own_vtx.system)
        if not lacks:
            return own_vtx
        wanted = {VideoSystem.ANALOG: own_vtx.system == "analog", VideoSystem.DIGITAL: own_vtx.system != "analog"}.get(req.video_system, True)
        if wanted:
            plan.notes.append(f"video transmitter: the {own_vtx.system} transmitter on {board} is not used: the catalogue has {' and '.join(lacks)}")
        return None

    def video_choice(own: VTX | None = None) -> tuple[list[VTX], list[VTX], str | None]:
        """(the transmitters the request allows, the ones the objective prefers, the note naming that preference); the board's
        own VTX (`own`, ENG-140) is one of the transmitters."""
        units = vtxs + ([own] if own is not None else [])
        if req.video_system == VideoSystem.ANALOG:
            return [v for v in units if v.system == "analog"], [], None
        if req.video_system == VideoSystem.DIGITAL:
            return [v for v in units if v.system != "analog"], [], None
        # auto (ENG-081): best-reliable takes a complete digital set when the catalogue has one; cheap takes analog
        if obj == Objective.CHEAP:
            return list(units), [v for v in units if v.system == "analog"], "video system: analog chosen for the cheap objective"
        return list(units), complete_digital(units), "video system: digital chosen for best-reliable (a complete digital set exists in the catalogue)"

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
        """The goggles that show the transmitter's video system; none when the catalogue holds none that do: the ground station is not
        modelled beyond what pairs with the aircraft (DECISIONS.md section 2), so the build then carries no goggles, never wrong ones."""
        return [g for g in goggles if _shows(g, vtx.system)]

    def video_link(vtx: VTX, ant: ComponentBase | None, gog: ComponentBase) -> LinkCheck | None:
        return check_link(VIDEO, vtx, gog, vtx.band_mhz, far_m, fade, tx_antenna=ant) if far_m is not None else None

    def video_kit(vtx_role: str, cam_role: str, ant_role: str, gog_role: str, allowed: list[VTX], preferred: list[VTX] | None = None,
                  note: str | None = None, optional: bool = False, own: VTX | None = None) -> None:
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
        vtx: ComponentBase | None
        if own is not None and any(v is own for v in pool):  # ENG-140: the board's own transmitter is among those the plan would take
            vtx = own
            plan.integrated.append(vtx_role)
            plan.notes.append(f"video transmitter: the {own.system} transmitter on {board}; no separate video transmitter")
        else:
            vtx = want(vtx_role, [v for v in pool if v is not own], optional=optional)
        if isinstance(vtx, VTX):
            want(cam_role, [c for c in cams if getattr(c, "system", None) == vtx.system], optional=optional)
            ant = None
            if vtx.system == "analog":
                ant = want(ant_role, _link_pool([(a, [video_link(vtx, a, g) for g in goggles_for(vtx)]) for a in antennas_for(vtx) if a is not None]), optional=optional)
            shown = goggles_for(vtx)
            if shown:
                want(gog_role, _link_pool([(g, [video_link(vtx, ant, g)]) for g in shown]), "ground_kit", optional=optional)
            else:
                plan.notes.append(f"{gog_role}: no goggles in the catalogue show {vtx.system} video; the pilot's goggles must (the ground station "
                                  "is not modelled)")

    def radios_for(rx: ComponentBase) -> list[ComponentBase]:
        """The handsets that fit a receiver (`_radio_fits`). When none fits, an open receiver falls back to the open handsets,
        whose FAIL proof then names the mismatch; a closed link's air unit falls back to nothing, and a closed handset is never
        a fallback (ENG-142)."""
        fits = [r for r in radios if _radio_fits(r, rx)]
        if fits or closed_link_of(rx) is not None:
            return fits
        return [r for r in radios if closed_link_of(r) is None]

    def flyable(rx: ComponentBase) -> bool:
        """A receiver some handset of the catalogue can fly (`radios_for`): a closed link's air unit only with a handset of its own
        link (ENG-142)."""
        return bool(radios_for(rx))

    def control_link(link: str, radio: ComponentBase, rx: ComponentBase) -> LinkCheck | None:
        return check_link(link, radio, rx, getattr(rx, "band_mhz", None), far_m, fade) if far_m is not None else None

    def receiver_pool(link: str, cands: Sequence[ComponentBase]) -> list[ComponentBase]:
        """Receivers by their best pairing with a handset that fits them (`_link_pool`); every receiver without a farthest point."""
        if far_m is None:
            return list(cands)
        return _link_pool([(r, [control_link(link, t, r) for t in radios_for(r)]) for r in cands])

    def radio_for(link: str, rx: ComponentBase) -> None:
        want("radio", _link_pool([(t, [control_link(link, t, rx)]) for t in radios_for(rx)]), "ground_kit")

    def own_receiver() -> Receiver | None:
        """The board's own receiver when a handset of the catalogue fits it (ENG-140): one no handset binds to is no receiver
        the plan needs."""
        return own_rx if own_rx is not None and any(_radio_fits(t, own_rx) for t in radios) else None

    def take_receiver(link: str, long_range: bool = False) -> ComponentBase | None:
        """The receiver of `link`: the catalogue's receivers a handset can fly (`flyable`; when none can, the open ones, so the
        missing handset is named) by link tier (`receiver_pool`), the long-range band first for a fibre build's backup
        (`long_range`), then by objective; the board's own receiver when it is among them (ENG-140). When the catalogue's receivers
        are all air units of closed links and no handset of their links is in it, none is fitted and the missing role is the radio
        of the link, not the receiver the catalogue holds (ENG-142); `explain_unpaired` says why."""
        own = own_receiver()
        flown = [r for r in receivers if flyable(r)]
        open_rx = [r for r in receivers if closed_link_of(r) is None]
        if not flown and own is None and receivers and not open_rx:
            plan.missing.append("radio")
            return None
        cands = flown or open_rx
        pool = receiver_pool(link, cands + ([own] if own is not None else []))
        if long_range:
            pool = [r for r in pool if _long_range(r)] or pool
        if own is not None and any(r is own for r in pool):
            plan.integrated.append("receiver")
            plan.notes.append(f"receiver: the {own.protocol} {own.band_mhz:g} MHz receiver on {board}; no separate receiver")
            return own
        return want("receiver", [r for r in pool if r is not own])

    def explain_unpaired() -> None:
        """When the receiver or the radio is missing although the catalogue holds receivers (or the board carries one) and handsets,
        because none of them pair (ENG-142), the role is unpaired, not absent: the reason names both sides' links and what would pair
        with each (`_unpaired`), so the refusal says what to add (CLAUDE.md rule 6). An open receiver whose handsets speak another
        open protocol is flown with them and refused by its pairing proof instead (`radios_for`)."""
        roles = [r for r in ("receiver", "radio") if r in plan.missing]
        pool = receivers + ([own_rx] if own_rx is not None else [])
        if not roles or not pool or not radios or own_receiver() is not None or any(flyable(r) for r in receivers):
            return
        why, relax = _unpaired(pool, radios)
        plan.unpaired.update({role: why for role in roles})
        plan.relax += [x for x in relax if x not in plan.relax]

    def closed_video(rx: ComponentBase | None) -> list[ComponentBase]:
        """The cameras a closed link's air unit takes on its video input (ENG-142): the link then carries the video to its handset
        and no separate transmitter is fitted. Empty for an open receiver, an air unit without a printed video input, or a request
        pinned to analog video."""
        if not isinstance(rx, AirUnit) or not rx.video_in or req.video_system == VideoSystem.ANALOG:
            return []
        fits: list[ComponentBase] = [c for c in cams if isinstance(c, Camera) and takes_camera(rx.video_in, c)]
        if not fits:
            plan.notes.append(f"video: {rx.name} takes {', '.join(rx.video_in)} video and no camera in the catalogue gives it, so a separate video transmitter is fitted")
        return fits

    if cs == ControlSystem.RADIO_FPV:
        rx = take_receiver(CONTROL)
        carried = closed_video(rx)
        if isinstance(rx, AirUnit) and carried:
            want("camera", carried)
            plan.notes.append(f"video: {rx.name} carries the camera's video over the closed link {rx.closed_link} to its handset; no separate video transmitter")
        else:
            board_vtx = own_video()
            video_kit("vtx", "camera", "antenna", "goggles", *video_choice(board_vtx), own=board_vtx)
        if isinstance(rx, RECEIVER_MODELS):
            radio_for(CONTROL, rx)
        explain_unpaired()

    elif cs == ControlSystem.GPS_AUTOPILOT:
        # an autopilot on GPS, supervised over a radio link (DECISIONS.md section 2): the control link as on radio FPV, proved at the
        # farthest point; the video optional (a closed link's air unit carries a camera's, else a transmitter, camera and goggles
        # where the catalogue pairs them; none when the request asks for none); a release when the cargo is left at the far end
        rx = take_receiver(CONTROL)
        if req.video_system == VideoSystem.NONE:
            plan.notes.append("video: none asked; the aircraft is flown by sight and telemetry")
        else:
            carried = closed_video(rx)
            if isinstance(rx, AirUnit) and carried:
                want("camera", carried)
                plan.notes.append(f"video: {rx.name} carries the camera's video over the closed link {rx.closed_link} to its handset; no separate video transmitter")
            else:
                board_vtx = own_video()
                video_kit("vtx", "camera", "antenna", "goggles", *video_choice(board_vtx), optional=True, own=board_vtx)
        if req.payload_kg > 0 and req.return_empty and not req.one_way:
            want("release", [r for r in cat.of(Category.RELEASE) if getattr(r, "rated_load_kg", 0) >= req.payload_kg])
        if isinstance(rx, RECEIVER_MODELS):
            radio_for(CONTROL, rx)
        explain_unpaired()

    elif cs in (ControlSystem.FIBRE_HUMAN, ControlSystem.FIBRE_AI_GROUND):
        # the spool covers the farther of the fibre length asked and the farthest point (ENG-149, DECISIONS.md section 2); with no spool
        # that long the longest is planned, so its proof fails naming both distances
        need_m = max(req.fibre_length_km or 0.0, req.range_km or 0.0) * 1000.0
        spools = [k for k in cat.of(Category.FIBRE_KIT) if isinstance(k, FibreKit)]
        kits = sorted((k for k in spools if k.length_m >= need_m), key=lambda k: k.length_m)  # shortest sufficient spool is lightest
        if not kits and spools:
            kits = [max(spools, key=lambda k: k.length_m)]
        kit = want("fibre_kit", kits[:3])
        if isinstance(kit, FibreKit):
            accepts = {x.upper() for x in kit.video_in}
            if "CVBS" in accepts or not accepts:
                cam_c = [c for c in cams if c.system == "analog"]
            else:
                cam_c = [c for c in cams if (c.interface or "").upper() in accepts or c.system.upper() in accepts]
            want("camera", cam_c)
            outs = {o.lower() for o in kit.ground_video_out}
            monitors = [g for g in goggles if any(_shows(g, o) for o in outs)] if outs else []
            if cs == ControlSystem.FIBRE_HUMAN and monitors:  # the AI ground station watches the video itself (DECISIONS.md section 2)
                want("monitor", monitors, "ground_kit")
            elif cs == ControlSystem.FIBRE_HUMAN:
                plan.notes.append(f"monitor: no goggles or monitor in the catalogue show the ground unit's {', '.join(kit.ground_video_out) or 'video'}; "
                                  "the pilot's must (the ground station is not modelled)")
        elif cs == ControlSystem.FIBRE_HUMAN:
            want("monitor", goggles, "ground_kit")
        rx = take_receiver(RF_BACKUP, long_range=True)  # long-range band for the RF failsafe, inside the best link tier
        if req.payload_kg > 0:
            want("release", [r for r in cat.of(Category.RELEASE) if getattr(r, "rated_load_kg", 0) >= req.payload_kg])
        if isinstance(rx, RECEIVER_MODELS):
            radio_for(RF_BACKUP, rx)
        explain_unpaired()
        # the AI ground station (computer, input bridge, the robot that holds the handset) is custom and not modelled: nothing is picked

    elif cs == ControlSystem.AUTONOMOUS_ONBOARD:
        want("compute", cat.of(Category.COMPUTE))
        gs = [c for c in cams if c.shutter == "global" and c.system in ("mipi", "usb", "ethernet")]
        want("cam_down", gs)
        want("cam_fwd", gs)
        sens = cat.of(Category.SENSOR)
        want("rangefinder", [s for s in sens if isinstance(s, Sensor) and s.kind == "rangefinder"])
        want("optical_flow", [s for s in sens if isinstance(s, Sensor) and s.kind == "optical_flow"])
        # the bench and development link, not required by the mission: a receiver and a handset that pair (ENG-142), the board's
        # own receiver first (ENG-140); when none pairs, neither is fitted and the note says why
        own = own_receiver()
        paired = [r for r in receivers if any(_radio_fits(t, r) for t in radios)]
        dev_rx: ComponentBase | None = own if own is not None else _pick(cat, policy, paired, obj)
        if own is not None:
            plan.integrated.append("receiver")
            plan.notes.append(f"receiver: the {own.protocol} {own.band_mhz:g} MHz receiver on {board}; no separate receiver")
        elif dev_rx is not None:
            plan.aircraft["receiver"] = dev_rx
        if dev_rx is not None:
            plan.notes.append("RF receiver fitted for bench and development safety only; the mission runs without it")
        elif receivers or radios:
            plan.notes.append("no receiver and handset in the catalogue pair, so no development link is fitted; the mission runs without it")
        if req.payload_kg > 0:
            want("release", [r for r in cat.of(Category.RELEASE) if getattr(r, "rated_load_kg", 0) >= req.payload_kg])
        if dev_rx is not None:
            radio_for(CONTROL, dev_rx)
        if req.dev_video:  # ENG-083: analog video for development monitoring, never part of the mission
            video_kit("dev_vtx", "dev_camera", "dev_antenna", "dev_goggles", [v for v in vtxs if v.system == "analog"], optional=True)
            plan.notes.append("development video transmitter fitted at the user's request; the mission does not use it")

    if req.carries_gps():  # asked for, or the control system flies on one (`gps_autopilot`)
        want("gps", cat.of(Category.GPS))
    if need_pdb:
        want("pdb", cat.of(Category.PDB))
    return plan


# ----------------------------------------------------------------------------- per-candidate picks
def pick_gps(cat: Catalogue, policy: Policy, fc: FlightController | None, objective: Objective, firmware: str | None,
             listed: bool = True) -> ComponentBase | None:
    """The GPS for this candidate's flight controller and firmware (ENG-141; `listed` False when the controller lists no firmware and
    the build takes the mission's), ranked by the GPS proof's own rule (`gps_port`): those
    whose port the controller states and the firmware drives first, then those the figures cannot settle, a refuted one only when
    every GPS is refuted (its FAIL proof then refuses the build); by objective inside the tier. None when the catalogue has no GPS."""
    gpses = cat.of(Category.GPS)
    if not gpses:
        return None
    tier = {"ok": 0, "unverified": 1, "fail": 2}
    ranked = [(g, tier[gps_port(getattr(g, "interface", None), fc.uarts if fc else None, fc.can_ports if fc else None, firmware, listed)[1]]) for g in gpses]
    best = min(t for _, t in ranked)
    return _pick(cat, policy, [g for g, t in ranked if t == best], objective)


def gps_note(gps: ComponentBase, fc: FlightController, firmware: str | None, listed: bool = True) -> str:
    """The note when the candidate's GPS (`pick_gps`) replaces the plan's, worded from the GPS proof's verdict (`gps_port`): the port
    it takes when the controller states it; why its port cannot be settled when no GPS of the catalogue is proved to fit; why it is
    refuted when every GPS is."""
    iface = getattr(gps, "interface", None)
    port, verdict, why = gps_port(iface, fc.uarts, fc.can_ports, firmware, listed)
    if verdict == "ok":
        return f"GPS: {gps.name}, whose interface ({iface}) takes a {port} port on {fc.name}: {why}"
    if verdict == "unverified":
        return f"GPS: {gps.name}; no GPS in the catalogue is proved to take a port of {fc.name}, and this one's port cannot be settled: {why}"
    return f"GPS: {gps.name}; every GPS in the catalogue is refuted on {fc.name}: {why}"


def pick_charger(cat: Catalogue, policy: Policy, bat: Battery, objective: Objective) -> ComponentBase | None:
    """Fleet-bucket charger for this pack: cell count covered, matching connector preferred (ENG-073)."""
    chargers = [c for c in cat.of(Category.CHARGER) if (getattr(c, "cells_max", None) or 0) >= bat.cells]
    if not chargers:
        return None
    fam = (bat.connector or "").split("/")[0].strip().split(" ")[0].upper()
    matching = [c for c in chargers if fam and fam in {x.split(" ")[0].upper() for x in (getattr(c, "connectors", None) or [])}]
    return _pick(cat, policy, matching or chargers, objective)


def pick_pdb(cat: Catalogue, policy: Policy, bat: Battery, objective: Objective) -> ComponentBase | None:
    """The PDB for this candidate's pack (ENG-150): one rated for its cells (`cells_max` at or above the pack's), picked by the
    objective; None when the catalogue holds none, so the plan's stays and its 'PDB to battery' proof fails naming both."""
    rated = [p for p in cat.of(Category.PDB) if (getattr(p, "cells_max", None) or 0) >= bat.cells]
    return _pick(cat, policy, rated, objective) if rated else None


def add_regulators(cat: Catalogue, policy: Policy, avionics: dict[str, ComponentBase], outputs: list[tuple[float, float, str]],
                   bat: Battery, objective: Objective) -> tuple[dict[str, ComponentBase], list[str]]:
    """Stand-alone regulators for loads no pack voltage or board output can feed (ENG-054): a load with no output in its range, and
    one in range of outputs none of which can carry it with the BEC headroom (`assign_outputs`: each load on one output, ENG-152).

    A regulator qualifies when its input range holds the pack's whole window, empty to full charge (`pack_window`), its output sits
    exactly inside the load's stated input range, and its continuous current carries the load's current (an onboard computer at its
    maximum with the cameras it feeds, a servo's stall) with the headroom (ENG-151). A load whose draw or bounds are not in the
    catalogue gets none: its proof says what is missing. Returns {f"regulator_{role}": Regulator} and notes; loads still without
    a supply are left to the proofs (WARN).
    """
    regs = [r for r in cat.of(Category.REGULATOR) if isinstance(r, Regulator)]
    added: dict[str, ComponentBase] = {}
    notes: list[str] = []
    if not regs:
        return added, notes
    window = pack_window(bat, policy)
    plan = assign_outputs(loads_of(avionics), outputs, window, bat.cells, policy.bec_headroom)
    for ld in plan.unmet + plan.overloaded:
        ok = [r for r in regs if range_holds(window[0], window[1], r.input_v_min, r.input_v_max)
              and range_holds(r.output_v, r.output_v, ld.input_v_min, ld.input_v_max)
              and (cur := ld.current_at(r.output_v)) is not None and r.cont_current_a >= cur * (1.0 + policy.bec_headroom)]
        pick = _pick(cat, policy, ok, objective)
        if pick is not None and isinstance(pick, Regulator):
            added[f"regulator_{ld.role}"] = pick
            notes.append(f"{ld.role} fed by its own regulator {pick.name} ({pick.output_v:g} V, {pick.cont_current_a:g} A)")
    return added, notes
