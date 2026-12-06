"""The one engine entry point used by all three modes.

    engine = Engine(catalogue, policy)
    result = engine.build(requirements)        -> Build | Refusal
    env    = engine.feasibility(requirements)  -> Feasibility (works on partial inputs)
    again  = engine.reevaluate(build, {"battery": "RF-BAT-..."})  -> Build | Refusal (ENG-123)

Every result carries run metadata (ENG-121): the same request on the same catalogue and policy
gives the same run_id, the same Monte Carlo seed and therefore the same numbers. The seed is the
policy's `monte_carlo_seed`: every request and every candidate draws the same samples (ENG-145).
"""
from __future__ import annotations

import hashlib
import math
from collections.abc import Callable

from . import margins as margins_mod
from .assembly import Selection
from .catalog.store import Catalogue
from .compat.links import VIDEO, failing_links, is_link_proof, link_shortfall
from .electrical import drives_can_gps, firmware_name, port_kinds
from .optimise import AvionicsPlan, Candidate, enumerate_candidates, evaluate, layouts_for, plan_avionics, rank
from .optimise.search import CAPABILITY_CHECKS, tie_checks, tie_key, tie_margins
from .physics import (
    ALTITUDE_SOLVER_CAP_M,
    CLIMB_SOLVER_CAP_MS,
    air_density,
    display_clamped,
    hover_state,
    packs_over_life,
    stand_thrust,
)
from .policy import Policy
from .roles import role_words
from .schema import (
    Build,
    BuildSummary,
    Category,
    ControlSystem,
    Feasibility,
    FibreKit,
    Layout,
    MarginsUsed,
    Objective,
    Part,
    Performance,
    Proof,
    ProofState,
    Refusal,
    RequirementSet,
    RunMeta,
    VideoSystem,
)
from .schema.components import required_any_for
from .version import __version__

# the words a refusal names a control system and an avionics role by, never their identifiers (docs/SERVICE.md: professional wording)
CONTROL_LABELS = {"radio_fpv": "radio FPV", "gps_autopilot": "GPS autopilot", "fibre_human": "fibre-optic, human pilot",
                  "fibre_ai_ground": "fibre-optic, AI ground station", "autonomous_onboard": "autonomous, onboard computer"}


def _joined(names: list[str], conjunction: str = "or") -> str:
    """'a', 'a or b', 'a, b or c' (or 'and'): the parts a refusal names, in order."""
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" {conjunction} " + names[-1] if names else ""


def _article(words: str) -> str:
    """'A radio FPV build', 'An autonomous ... build': the article the label's first sound takes."""
    return ("An " if words[:1].lower() in "aeiou" else "A ") + words


def _grouped(skipped: list[str]) -> list[str]:
    """The search's skip reasons as a refusal states them: each reason once, how many of the combinations tried it stopped, and one
    of them ('no ESC with the 25 % headroom over its 150.0 A full-throttle current (6 combinations, e.g. hexa 4.8 in KDE13218XF-105 on
    ...)'); a reason that names no combination ('<control system>: ...') as it stands."""
    by: dict[str, list[str]] = {}
    for s in sorted(set(skipped)):
        head, sep, why = s.rpartition(": ")
        if not sep or " in " not in head:
            by.setdefault(s, [])
            continue
        by.setdefault(why, []).append(head)
    out = []
    for why, heads in sorted(by.items(), key=lambda kv: -len(kv[1])):
        out.append(why if not heads else f"{why} ({len(heads)} combination{'s' if len(heads) > 1 else ''}, e.g. {heads[0]})")
    return out


def _pack_suffix(s: Selection) -> str:
    """How many of the battery the pack holds, after its name: ' x2' in parallel (as before), ' x2 in series', ' x4 (2 in series, 2
    strings in parallel)'; empty for one battery."""
    if s.packs_series > 1:
        return f" x{s.packs_total} ({s.pack_words()})" if s.packs_parallel > 1 else f" x{s.packs_series} in series"
    return f" x{s.packs_parallel}" if s.packs_parallel > 1 else ""


def _summary(c: Candidate, why_not: str | None = None) -> BuildSummary:
    s = c.sel
    return BuildSummary(
        layout=s.layout, prop_in=s.prop.diameter_in, cells=s.cells, rotors=s.rotors,
        motor=(s.powertrain.name if s.powertrain else s.motor.name), battery=s.battery.name + _pack_suffix(s),
        auw_g=c.asm.aircraft.takeoff_mass_g, hover_min=c.mission.hover_min if math.isfinite(c.mission.hover_min) else 0.0, range_km=c.mission.range_km,
        twr_derated=c.twr_derated, cost_aircraft_usd=round(c.cost_aircraft, 2) if c.cost_known("aircraft") else None, confidence=c.confidence.score,
        reliability=c.reliability,
        score_terms=dict(c.score_terms), why_not_chosen=why_not, selection=_selection_dict(c),
    )


def _cost_words(c: Candidate) -> str:
    """A candidate's aircraft cost in words: the sum of its priced parts, naming how many it could not price (ENG-159)."""
    n = len(c.unpriced.get("aircraft", []))
    if not c.cost_known("aircraft"):
        return "unpriced"
    return f"${c.cost_aircraft:,.0f}" + (f" with {n} {'part' if n == 1 else 'parts'} unpriced" if n else "")


def _selection_dict(c: Candidate) -> dict:
    """Everything needed to rebuild the candidate without a search (ENG-123). `integrated` lists the roles the stack's own receiver
    or VTX fills (ENG-140), only when there is one, so a build that takes no part from its board stores the selection it always did."""
    s = c.sel
    roles: dict[str, str] = {}
    if s.powertrain:
        roles["powertrain"] = s.powertrain.id
    else:
        roles["motor"] = s.motor.id
        if s.stack:
            roles["stack"] = s.stack.id
        else:
            roles["esc"] = s.esc.id
            roles["flight_controller"] = s.fc.id
    if s.powertrain and s.fc:
        roles["flight_controller"] = s.fc.id
    roles["propeller"] = s.prop.id
    roles["battery"] = s.battery.id
    if s.frame:
        roles["frame"] = s.frame.id
    out = {"layout": s.layout, "rotors": s.rotors, "packs_parallel": s.packs_parallel, "esc_units": s.esc_units,
           "roles": roles, "avionics": {r: c_.id for r, c_ in s.avionics.items()}, "ground_kit": {r: c_.id for r, c_ in s.ground_kit.items()},
           "fleet": {r: c_.id for r, c_ in s.fleet.items()},
           "frame_spec": None if s.frame else {"arms": s.frame_spec.arms, "wheelbase_mm": s.frame_spec.wheelbase_mm, "max_prop_in": s.frame_spec.max_prop_in,
                                              "motor_mount_patterns": s.frame_spec.motor_mount_patterns, "mass_g": s.frame_spec.mass_g} if s.frame_spec else None}
    if s.packs_series > 1:  # written only for batteries in series (DECISIONS.md section 9)
        out["packs_series"] = s.packs_series
    if s.integrated:
        out["integrated"] = list(s.integrated)
    return out


def esc_unmodelled_effect(hover_mode: str, thrust_source: str, rpm_source: str) -> str:
    """What a build without an ESC series resistance (the policy's class table empty, as its public view leaves it, and no sourced
    resistance on the ESC) leaves out, path by path: a matched thrust table and a measured full-throttle figure were measured at the ESC
    input with the bench's ESC, so they already include one; the coefficient model leaves out the ESC's I^2 R loss at hover and its
    drop at full throttle, so those figures read optimistic; the fallback efficiency counts motor and ESC together."""
    hover = {"table": "the hover power is the matched table's, measured with the bench's ESC, so it is unaffected",
             "model": "the hover power on the coefficient model leaves out the ESC's I^2 R loss, so it reads optimistic",
             "fallback": "the hover power on the fallback efficiency counts motor and ESC together, so it is unaffected"}.get(hover_mode, f"the hover path is {hover_mode}")
    thrust = ("the full-throttle thrust is a figure measured at the ESC input with the bench's ESC, so it is unaffected" if thrust_source in ("table", "published")
              else "the full-throttle thrust on the coefficient model leaves out the ESC's drop, so it and its rpm read optimistic" if thrust_source == "model"
              else "no full-throttle thrust is computed")
    rpm = "" if thrust_source == "model" or rpm_source != "model" else "; its rpm is the coefficient model's, which leaves out the ESC's drop, so it reads high"
    return f"no ESC series resistance modelled: {hover}; {thrust}{rpm}"


def _firmware(req: RequirementSet, c: Candidate) -> str:
    """The build's firmware for the outputs: the one it flies on its controller (`Selection.firmware`), which the proofs, the GPS
    pick and the wiring read too; for a controller that lists none, the mission's own."""
    return c.sel.firmware(req)


def _gps_firmware_relax(req: RequirementSet, c: Candidate, proof: Proof) -> list[str]:
    """What a user can change when the GPS proof refutes a CAN GPS because the build's firmware has no CAN driver (ENG-141): the firmware
    is the mission's (DECISIONS 2, `Selection.firmware`) and no field of the request, so the refusal names it and offers a GPS on a UART
    or no GPS; [] for any other proof or reason."""
    if proof.interface != "GPS to flight controller":
        return []
    fw = c.sel.firmware(req)
    if "CAN" not in port_kinds(getattr(c.sel.avionics.get("gps"), "interface", None)) or drives_can_gps(fw) is not False:
        return []
    cs = req.control_system.value if req.control_system is not None else "this"
    return [f"add a GPS on a UART to the catalogue ({firmware_name(fw)}, the firmware this {cs} {c.sel.layout} flies, has no CAN driver for a GPS)", "needs_gps"]


def _selection_words(s: Selection) -> str:
    """A selection in a few words: layout, propeller, motor, pack (and how many in parallel) and ESC."""
    unit = s.powertrain.name if s.powertrain else s.motor_spec.name
    esc = s.stack.name if s.stack else (s.esc.name if s.esc else "")
    return (f"{s.layout} on {s.prop.diameter_in:g} in, {unit}, {s.battery.name}" + _pack_suffix(s)
            + (f", {esc}" if esc else ""))


def _apart(x: float, y: float, fmt: Callable[[float, int], str], start: int, scale: float = 1.0) -> tuple[str, str]:
    """Two figures written with the decimals their difference needs (at least `start`; `scale` the factor `fmt` prints them at), so a
    why-not never names two equal figures, nor a rounding that overstates the gap ($715 against $716 for $715.49 against $715.50)."""
    gap = abs(x - y) * scale
    first = start if gap <= 0.0 else max(start, math.ceil(-math.log10(gap) - 1e-9))  # 1e-9: a gap of 0.01 held as 0.00999... still needs 2
    for d in range(first, first + 7):
        a, b = fmt(x, d), fmt(y, d)
        if a != b:
            return a, b
    return a, b


def _tie_words(a: Candidate, b: Candidate, checks: list[str], mine: str = "the build's", theirs: str = "this one's") -> str:
    """Why the build `a` leads `b` in a near tie (ENG-145): the capability check that decided (`optimise.search.tie_key`, on the checks
    both carry, `checks`), with both builds' figures (`mine` and `theirs` name them); else the mass, else the cost."""
    ma, mb = tie_margins(a, checks), tie_margins(b, checks)

    def pct(v: float, d: int) -> str:
        return f"{v * 100.0:+.{d}f} %"

    if [m for m, _n in ma] != [m for m, _n in mb]:
        i = next(j for j, (x, y) in enumerate(zip(ma, mb)) if x[0] != y[0])
        (xa, na), (xb, nb) = ma[i], mb[i]
        fa, fb = _apart(xa, xb, pct, 1, 100.0)
        rank_words = "" if i == 0 else f" (capability margin {i + 1} from the smallest; the smaller ones are equal)"
        if na == nb:
            return f"{CAPABILITY_CHECKS[na]}: {mine} {fa} against {theirs} {fb}{rank_words}"
        return f"the smallest capability margins: {mine} {CAPABILITY_CHECKS[na]} {fa} against {theirs} {CAPABILITY_CHECKS[nb]} {fb}{rank_words}"
    wa, wb = a.asm.aircraft.takeoff_mass_g, b.asm.aircraft.takeoff_mass_g
    if wa != wb:
        fa, fb = _apart(wa, wb, lambda v, d: f"{v:.{d}f} g", 0)
        return f"mass, the capability margins being equal: {mine} {fa} against {theirs} {fb}"
    if a.cost_aircraft != b.cost_aircraft:
        fa, fb = _apart(a.cost_aircraft, b.cost_aircraft, lambda v, d: f"${v:,.{d}f}", 0)
        return f"cost, the capability margins and the mass being equal: {mine} {fa} against {theirs} {fb}"
    return "the order found: the capability margins, the mass and the cost are equal"


# The order a refusal names a candidate's failures in. Thrust comes first: when the aircraft cannot lift the mass, every other failure
# is a consequence. A fibre spool shorter than the farthest point comes before the range, which it bounds (ENG-149).
_FAILURE_ORDER: dict[str, float] = {"thrust_to_weight": 0, "pack_power": 1, "altitude_rating": 1.5, "motor_out": 2, "tether_power": 2.5, "cruise_authority": 3, "range": 4, "link_range": 4.5,
                                    "endurance": 5, "tether_reserve": 5.5, "budget": 6, "sub_250g": 7, "max_dimension": 8, "pack_fraction": 9, "motor_thermal": 10,
                                    "throttle_headroom": 11, "climb": 12}


# the proofs that read the thrust the request demands (the pack's burst and its connector against the current at that thrust): on a
# request for more thrust than a combination makes they fail for that reason alone, and say nothing of the thrust it does make
DEMAND_PROOFS = frozenset({"Pack discharge rating", "Battery connector"})


def _short_of(value: float, asked: float | None, unit: str) -> str:
    """A figure that falls short of what was asked, printed short of it: to one decimal, or to as many (four at most) as show the
    shortfall when one would round it up to the figure asked. A refusal never reads '28.0 km is possible' against '28 km asked'.
    A figure that is not short of the one asked (or nothing was asked) is printed to one decimal."""
    if asked is None or value >= asked:
        return f"{value:.1f} {unit}"
    for digits in (1, 2, 3, 4):
        if round(value, digits) < asked:
            return f"{value:.{digits}f} {unit}"
    return f"{value:.4f} {unit}"


def _floor_words(req: RequirementSet, pol: Policy) -> str:
    """The thrust floor before any mission relief, in words: the wind's, or the request's own thrust-to-weight."""
    if margins_mod.asks_thrust(req, pol):
        return f"{margins_mod.thrust_floor(req, pol):.2f} on derated thrust, the request's thrust-to-weight {req.thrust_to_weight:g} on published thrust"
    return f"{pol.min_twr(req.wind.value):g} in {req.wind.value} wind"


def _mission_asked(req: RequirementSet, pol: Policy) -> tuple[float | None, float | None]:
    """The endurance and the range the ranking's margin term reads: the request's, or on a tether the pack's reserve minutes and no
    range (the flight time is the ground supply's and the aircraft holds over its station)."""
    return (pol.tether_reserve_min, None) if req.tethered() else (req.endurance_min, req.range_km)


def _carried_words(req: RequirementSet) -> str:
    """What the request asks the aircraft to lift, in words: its cargo, and the mission equipment and tether it states."""
    words = f"{req.payload_kg:g} kg cargo"
    if req.equipment_kg:
        words += f" and {req.equipment_kg:g} kg of mission equipment"
    if req.tethered():
        words += f" on {req.tether_m:g} m of tether ({(req.tether_m or 0.0) * (req.tether_g_per_m or 0.0) / 1000.0:.2f} kg)"
    return words


def _failures(c: Candidate, req: RequirementSet, pol: Policy) -> list[tuple[float, float, str]]:
    """A candidate's failing checks, proofs, short radio links and refused confidence as (order, ratio, name), sorted (`_FAILURE_ORDER`)."""
    bad: list[tuple[float, float, str]] = [(_FAILURE_ORDER.get(k.name, 20), k.ratio, k.name) for k in c.checks if not k.ok]
    bad += [(3.9 if p.interface == "Fibre length to mission" else 15, 0.5, f"compatibility: {p.interface}") for p in c.proofs
            if p.state == ProofState.FAIL and not is_link_proof(p)]
    if any(p.state == ProofState.FAIL and is_link_proof(p) for p in c.proofs):  # PHY-014: a radio link short of the farthest point, by its reach
        bad += [(_FAILURE_ORDER["link_range"], lc.ratio, "link_range") for lc in failing_links(c.sel.avionics_in_use(), c.sel.ground_kit, req, pol)]
    if c.confidence.refused:
        bad.append((16, c.confidence.score / max(pol.confidence_refuse_below, 1e-9), "confidence"))
    return sorted(bad)


def _checked(c: Candidate, req: RequirementSet, pol: Policy) -> list[tuple[float, float, str]]:
    """The candidate's failing checks and proofs, without the sampled confidence (ENG-145: no choice rests on the Monte Carlo sample)."""
    return [x for x in _failures(c, req, pol) if x[2] != "confidence"]


def _nearest(cands: list[Candidate], req: RequirementSet, pol: Policy) -> Candidate:
    """The candidate a refusal names as its nearest build: one whose only failure is the sampled confidence before all, the nearest of
    those by the capability margins, then mass, then cost (search.tie_key), never by the sample; otherwise the one with the fewest
    failing checks and proofs, then the least bad of them. A refusal's constraint, its summary and its derived margins are this
    candidate's (ENG-147). Assumes `cands` is not empty."""
    def closeness(c: Candidate) -> tuple[float, float]:
        f = _checked(c, req, pol)
        # every candidate of a search carries the same radios, so a short link ranks none above another; the airframe's failures do
        ratios = [r for _, r, n in f if n != "link_range"] or [r for _, r, _ in f]
        return (-len(f), min(ratios, default=1.0))

    sampled_only = [c for c in cands if not _checked(c, req, pol)]  # every check and proof passes; only the sampled confidence falls short
    if sampled_only:
        checks = tie_checks(sampled_only)
        return min(sampled_only, key=lambda c: tie_key(c, checks))
    return max(cands, key=closeness)


# The category a structural role takes when a swap names it (CAT-049); an avionics, ground-kit or fleet role takes the category of the
# part it holds now.
SWAP_ROLE_CATEGORY: dict[str, Category] = {"motor": Category.MOTOR, "propeller": Category.PROPELLER, "battery": Category.BATTERY, "esc": Category.ESC,
                                           "flight_controller": Category.FLIGHT_CONTROLLER, "stack": Category.STACK, "powertrain": Category.POWERTRAIN,
                                           "frame": Category.FRAME}


def _budget_note(c: Candidate) -> list[str]:
    """The build's notes on the checks it could not prove: a budget (ENG-159), the priced subtotal within the budget and how many
    parts in the budget's scope have no price; the motor's thermal check (ENG-146), when the motor states no current rating; none
    when every check is proved."""
    out: list[str] = []
    for k in c.checks:
        if not k.unverified:
            continue
        if k.name == "budget":
            out.append(f"budget unverified: {k.got}, against a budget of {k.asked}; the budget holds only if the parts without a price fit the rest")
        elif k.name == "motor_thermal":
            out.append(f"motor thermal unverified: {k.got}, so its hover current is not proved against one; the confidence does not sample it")
    return out


def _tie_note(c: Candidate) -> list[str]:
    """The build's own note on a near tie it won (ENG-145): the candidates, their scores and the rule's deciding key; none without."""
    if not c.tie or len(c.tie["members"]) < 2:
        return []
    others = [m for m in c.tie["members"] if m is not c.sel]
    scores = ", ".join(f"{x:.4f}" for x in c.tie["scores"])
    checks = ", ".join(CAPABILITY_CHECKS[k] for k in c.tie["checks"]) or "none"
    runner = c.tie.get("runner_up")
    decided = (_tie_words(c, runner, c.tie["checks"], "this build's", "the next one's") if runner is not None and runner is not c
               else c.tie["decided_by"])
    return [f"near tie: {len(c.tie['members'])} candidates score within the confidence term's sampling error of the top score, {c.tie['lead_score']:.4f} "
            f"({scores}; {c.tie['z']:g} standard errors at {c.tie['samples']} samples), so the Monte Carlo cannot order them; they are ranked by the "
            f"margins of the capability checks they all carry ({checks}), then mass, then cost (decided by {decided}), and this build leads "
            + "; ".join(_selection_words(o) for o in others)]


def _why_not(best: Candidate, alt: Candidate, objective: Objective) -> str:
    """The terms on which the chosen build beat this alternative (ENG-122); a near tie names the rule that ordered them (ENG-145)."""
    if best.tie:
        t = best.tie
        hit = next((j for j, m in enumerate(t["members"]) if m is alt.sel), None)
        if hit is not None:
            mine = next(j for j, m in enumerate(t["members"]) if m is best.sel)
            if alt.sel is t["lead"]:  # the top score lost the tie: this build's score lies within the sampling error of it
                where = (f"it has the top score, {alt.score:.4f}, and the build's {best.score:.4f} lies within {t['bands'][mine]:.4f} of it, the confidence "
                         "term's sampling error")
            else:
                where = (f"its score {alt.score:.4f} lies within {t['bands'][hit]:.4f} of the top score {t['lead_score']:.4f}, the confidence term's "
                         "sampling error")
            return f"a near tie: {where}, so the tie is ranked by {_tie_words(best, alt, t['checks'])}"
    if objective == Objective.CHEAP:
        if alt.score_terms.get("below_reliability_floor"):
            return "below the reliability floor for the cheap objective"
        if alt.score_terms.get("unpriced_parts") and not best.score_terms.get("unpriced_parts"):
            return f"a part without a price ({_cost_words(alt)}) against a fully priced build at {_cost_words(best)}"
        return f"costs {_cost_words(alt)} against {_cost_words(best)}"
    diffs = []
    for k in ("reliability", "confidence", "cost", "performance_margin", "hover_band", "mass"):
        d = best.score_terms.get(k, 0.0) - alt.score_terms.get(k, 0.0)
        if d > 1e-6:
            diffs.append((d, k))
    diffs.sort(reverse=True)
    labels = {"reliability": f"reliability {alt.reliability:.2f} vs {best.reliability:.2f}", "confidence": f"confidence {alt.confidence.score*100:.0f} % vs {best.confidence.score*100:.0f} %",
              "cost": f"cost {_cost_words(alt)} vs {_cost_words(best)}", "performance_margin": "less margin over the mission",
              "hover_band": "hover throttle further from the preferred band",
              "mass": (f"take-off mass {alt.asm.aircraft.takeoff_mass_g:.0f} g vs {best.asm.aircraft.takeoff_mass_g:.0f} g: heavier than the mission needs "
                       f"(the lightest that flies it weighs {best.score_terms.get('lightest_feasible_g', 0.0):.0f} g)")}
    return "; ".join(labels[k] for _, k in diffs[:2]) or "equal score; ranked lower by order"


class Engine:
    def __init__(self, catalogue: Catalogue, policy: Policy | None = None) -> None:
        self.cat = catalogue
        self.policy = policy or Policy()

    # ------------------------------------------------------------------ run identity (ENG-121)
    def run_meta(self, req: RequirementSet, pol: Policy) -> RunMeta:
        """Deterministic run id from the request, the effective policy, the catalogue and the engine version, and the Monte Carlo
        seed, the policy's `monte_carlo_seed`: every request and every candidate draws the same confidence samples (DECISIONS.md
        section 5), so a field no aircraft figure reads (sorties per day, quantity, technicians) never changes the aircraft, and a
        result moves only when a value it reads moves. No choice rests on the sample: candidates the sample cannot order are a near
        tie, ranked by a deterministic rule (`optimise.search.rank`, ENG-145)."""
        ph, ch = pol.hash(), self.cat.hash()
        digest = hashlib.sha256((req.model_dump_json() + ph + ch + __version__).encode()).hexdigest()
        return RunMeta(run_id=digest[:12], engine_version=__version__, policy_hash=ph, catalogue_hash=ch, seed=pol.monte_carlo_seed)

    # ------------------------------------------------------------------ build
    def effective_policy(self, req: RequirementSet) -> Policy:
        """The policy for this build: the chosen margin profile, then the user's overrides. Raises ValueError on bad overrides."""
        return self.policy.effective(req.margin_profile.value, req.margin_overrides)

    def _pins(self, req: RequirementSet) -> list[str]:
        """What the user pinned, named in a refusal's what_to_relax (ENG-106)."""
        pins = []
        if req.cells:
            pins.append(f"cells (pinned to {req.cells}S)")
        if req.prop_size_in:
            pins.append(f"prop_size_in (pinned to {req.prop_size_in:g} in)")
        if req.layout != Layout.AUTO:
            pins.append(f"layout (pinned to {req.layout.value})")
        return pins

    def build(self, req: RequirementSet, alternatives: int | None = None, max_candidates: int | None = None) -> Build | Refusal:
        """Best build for the request, or a refusal with numbers. `alternatives` and `max_candidates` are the
        caller's knobs (ENG-107); the policy supplies the default number of alternatives."""
        missing = req.missing_fields()
        if missing:
            return Refusal(constraint="inputs", asked="a build", possible="nothing until these are filled",
                           reason="required fields are empty", missing_fields=missing)
        try:
            pol = self.effective_policy(req)
        except ValueError as e:
            return Refusal(constraint="inputs", asked=f"margin overrides {req.margin_overrides}", possible="adjustable values inside their limits",
                           reason=str(e), what_to_relax=["margin_overrides"], missing_fields=[])
        n_alts = alternatives if alternatives is not None else pol.alternatives_default
        meta = self.run_meta(req, pol)
        margins = MarginsUsed(**self.policy.margins_used(req.margin_profile.value, req.margin_overrides))
        cands, skipped = enumerate_candidates(self.cat, pol, req, max_candidates=max_candidates, seed=meta.seed)
        ranked = rank(cands, pol, req.objective, req.mission_class.value, *_mission_asked(req, pol))
        if not ranked:
            r = self._refuse(req, cands, skipped, pol)
            if cands:  # the margins of the build the refusal names, at its own cruise speed (ENG-147)
                margins.derived = _nearest(cands, req, pol).derived
            r.margins = margins
            r.run = meta
            r.passes_under_profile = self._passes_under(req, r, pol)
            if r.passes_under_profile:
                r.what_to_relax = [f"margin profile: the nearest build passes under '{r.passes_under_profile}'"] + r.what_to_relax
            r.what_to_relax += [p for p in self._pins(req) if p not in r.what_to_relax]
            return r
        best = ranked[0]
        alts = self._alternatives(ranked, best, n_alts, req.objective)
        b = self._to_build(req, best, alts, pol, meta)
        margins.derived = best.derived
        b.margins = margins
        if margins.differs():
            b.warnings.insert(0, f"built with the '{margins.profile}' margin profile" + (" and user overrides" if margins.overrides else "")
                              + ": " + ", ".join(f"{k} {v[1]} (default {v[0]})" for k, v in margins.differs().items()))
        return b

    def _alternatives(self, ranked: list[Candidate], best: Candidate, n: int, objective: Objective) -> list[BuildSummary]:
        """Up to n alternatives, distinct in layout / prop / cells / packs. Diversity rule (ENG-104, DECISIONS.md): the best build of
        the other layout and the cheapest feasible build are always included when they exist and are not the best, the cheapest
        even when it shares the best's layout, prop, cells and packs (it then differs in parts, a pack size or a motor); so is every
        build of a near tie the best won (ENG-145), whatever it shares with the best, so the figures that decided the tie are shown."""
        seen = {best.key}
        chosen: list[Candidate] = []

        def take(c: Candidate) -> None:
            if c.key not in seen:
                seen.add(c.key)
                chosen.append(c)

        def keep(c: Candidate) -> None:  # always shown, even when it shares the best's layout, prop, cells and packs
            if c is not best and all(x is not c for x in chosen):
                seen.add(c.key)
                chosen.append(c)

        other = next((c for c in ranked if c.sel.layout != best.sel.layout), None)
        if other is not None:
            take(other)
        cheapest = min(ranked, key=lambda c: c.cost_aircraft)
        keep(cheapest)
        tied = [c for c in ranked if best.tie and any(m is c.sel for m in best.tie["members"])]
        for c in tied:
            keep(c)
        for c in ranked[1:]:
            if len(chosen) >= n:
                break
            take(c)
        always = [c for c in chosen if c is other or c is cheapest or any(c is t for t in tied)]  # added first, so kept by the cut
        chosen = chosen[:max(n, len(always))]
        chosen.sort(key=lambda c: c.score, reverse=True)
        return [_summary(c, _why_not(best, c, objective)) for c in chosen]

    def _passes_under(self, req: RequirementSet, r: Refusal, pol: Policy) -> str | None:
        """Re-run the search under the less conservative profiles; name the first that yields a build."""
        order = ["conservative", "standard", "minimal"]
        if req.margin_profile.value not in order:
            return None
        for name in order[order.index(req.margin_profile.value) + 1:]:
            try:
                pol2 = self.policy.effective(name, req.margin_overrides)
            except ValueError:
                return None
            cands, _ = enumerate_candidates(self.cat, pol2, req)
            if rank(cands, pol2, req.objective, req.mission_class.value, *_mission_asked(req, pol2)):
                return name
        return None

    # ------------------------------------------------------------------ reevaluate (ENG-123)
    def reevaluate(self, build: Build, swaps: dict[str, str], req: RequirementSet | None = None) -> Build | Refusal:
        """Swap parts by role (component ids from the catalogue) and recompute everything without a search.

        Roles: motor, propeller, battery, esc, flight_controller, stack, powertrain, frame, or any avionics /
        ground-kit / fleet role in the build. Assumes the build carries its selection and requirement (every
        Engine.build result does). A swap that breaks the physics or a proof comes back as a Refusal: the first failing
        requirement check names the constraint with its numbers; with no check failing, a radio link short of the
        mission's farthest point does (`link_range`: the distance needed and the distance the link reaches, PHY-014).
        Either way the reason prints by how much each short link falls short.
        """
        if build.selection is None or (req is None and build.requirement is None):
            raise ValueError("this build carries no selection / requirement; it cannot be re-evaluated")
        req = req or RequirementSet.model_validate(build.requirement)
        pol = self.effective_policy(req)
        sel = self._selection_from(build.selection, swaps)
        meta = self.run_meta(req.model_copy(update={"margin_overrides": {**req.margin_overrides, "__swaps__": str(sorted(swaps.items()))}}), pol) if swaps else self.run_meta(req, pol)
        plan = AvionicsPlan(aircraft=dict(sel.avionics), ground_kit=dict(sel.ground_kit))
        c = evaluate(self.cat, pol, req, sel, plan, seed=meta.seed)
        margins = MarginsUsed(**self.policy.margins_used(req.margin_profile.value, req.margin_overrides))
        margins.derived = c.derived
        if not c.feasible:
            fails = c.failing()
            k = next((k for k in c.checks if not k.ok), None)
            short = failing_links(c.sel.avionics_in_use(), c.sel.ground_kit, req, pol)
            sf = link_shortfall(short, best_of_catalogue=False) if short else None
            constraint, asked, possible = fails[0] if fails else "unknown", k.asked if k else "the swapped parts", k.got if k else "see the proofs"
            bad = next((p for p in c.proofs if p.state == ProofState.FAIL and not is_link_proof(p)), None)
            if sf is not None and k is None:  # PHY-014: no requirement check fails, so the short radio link leads, with its numbers
                constraint, asked, possible = "link_range", sf.asked, sf.possible
            elif k is None and bad is not None:  # a failing proof leads with its own figures, as a compatibility refusal of a search does
                constraint, asked = f"compatibility: {bad.interface}", f"{bad.interface}: {bad.requirement}"
                possible = f"{bad.chosen}: {bad.result}" + (f"; {bad.margin}" if bad.margin else "")
            return Refusal(constraint=constraint, asked=asked, possible=possible,
                           reason="the swapped parts do not meet: " + ", ".join(fails) + (f"; at the mission's farthest point {sf.short}" if sf else ""),
                           nearest_feasible=_summary(c), what_to_relax=["swap back or choose another part for: " + ", ".join(swaps)] + list(sf.relax if sf else ()),
                           margins=margins, run=meta)
        rank([c], pol, req.objective, req.mission_class.value, *_mission_asked(req, pol))
        b = self._to_build(req, c, [], pol, meta)
        b.margins = margins
        b.warnings.insert(0, "re-evaluated with swapped parts: " + ", ".join(f"{k} now {v}" for k, v in swaps.items()))
        return b

    def _check_swap(self, role: str, cid: str, current: str | None, on_board: bool = False) -> None:
        """A swap takes a sourced part of the role's own category (CAT-049): the category of the part the role holds now, else the
        category a structural role names, or a receiver's or VTX's when the build takes that part from its stack (`on_board`, ENG-140);
        `ValueError` naming what is wrong otherwise (the missing required fields and the fields without a reliable source of an
        unsourced part)."""
        comp = self.cat.get(cid)
        if current:
            want = self.cat.get(current).category if current in self.cat.components else None
        else:
            want = SWAP_ROLE_CATEGORY.get(role) or ({"receiver": Category.RECEIVER, "vtx": Category.VTX}.get(role) if on_board else None)
        if want is None:
            raise ValueError(f"no role '{role}' in this build to swap a part into")
        if comp.category != want:
            raise ValueError(f"{cid} is a {comp.category.value.replace('_', ' ')}, not a {want.value.replace('_', ' ')}: it cannot take the {role_words(role)} role")
        if not self.cat.is_sourced(comp):
            present = comp.spec_fields()
            missing = [f for f in comp.required_fields() if f not in present]
            missing += [" or ".join(g) for g in required_any_for(comp.category) if not any(f in present for f in g)]
            unsourced = comp.unsourced_fields(self.cat.publisher_of)
            said = ([f"missing {', '.join(missing)}"] if missing else []) + ([f"no reliable source for {', '.join(unsourced)}"] if unsourced else [])
            raise ValueError(f"{cid} is not sourced ({'; '.join(said) or 'it does not pass the provenance gate'}): it cannot enter a build")

    def _selection_from(self, sd: dict, swaps: dict[str, str]) -> Selection:
        roles = dict(sd["roles"])
        av = dict(sd.get("avionics", {}))
        gk = dict(sd.get("ground_kit", {}))
        fl = dict(sd.get("fleet", {}))
        for role, cid in swaps.items():
            if cid not in self.cat.components:
                raise ValueError(f"unknown component id {cid}")
            self._check_swap(role, cid, roles.get(role) or av.get(role) or gk.get(role) or fl.get(role), role in sd.get("integrated", ()))
            if role in roles or role in ("motor", "propeller", "battery", "esc", "flight_controller", "stack", "powertrain", "frame"):
                roles[role] = cid
            elif role in gk:
                gk[role] = cid
            elif role in fl:
                fl[role] = cid
            else:
                av[role] = cid
        get = self.cat.get
        motor = get(roles["motor"]) if "motor" in roles else None
        pt = get(roles["powertrain"]) if "powertrain" in roles else None
        stack = get(roles["stack"]) if "stack" in roles else None
        esc = get(roles["esc"]) if "esc" in roles else None
        fc = get(roles["flight_controller"]) if "flight_controller" in roles else None
        frame = get(roles["frame"]) if "frame" in roles and roles["frame"] in self.cat.components else None
        layout = sd["layout"]
        if roles["propeller"] in self.cat.components:
            prop = get(roles["propeller"])
        elif pt is not None and pt.prop is not None and pt.prop.id == roles["propeller"]:
            prop = pt.prop  # the propeller bundled with an integrated powertrain is not a catalogue component of its own
        else:
            raise ValueError(f"unknown component id {roles['propeller']}")
        return Selection(layout=layout, rotors=sd["rotors"], motor=motor if pt is None else None, prop=prop, battery=get(roles["battery"]),
                         esc=esc if stack is None else None, fc=fc if stack is None else None, stack=stack, powertrain=pt, frame=frame,
                         avionics={r: get(i) for r, i in av.items()}, ground_kit={r: get(i) for r, i in gk.items()}, fleet={r: get(i) for r, i in fl.items()},
                         packs_parallel=sd.get("packs_parallel", 1), packs_series=sd.get("packs_series", 1), integrated=tuple(sd.get("integrated", ())))

    # ------------------------------------------------------------------ result assembly
    def _to_build(self, req: RequirementSet, c: Candidate, alts: list[BuildSummary], pol: Policy | None = None, meta: RunMeta | None = None) -> Build:
        pol = pol or self.policy
        cat, s = self.cat, c.sel
        rho = air_density(req.altitude_m, req.temperature_c)
        hs = hover_state(c.asm.aircraft, rho)
        parts: list[Part] = []

        def part(role: str, comp, qty: float, bucket: str = "aircraft", why: str | None = None, priced: bool = True) -> None:
            # a line whose count the listings cannot be priced in is unpriced, as the cost leaves it (`search.evaluate`)
            price = cat.unit_price(comp.id) if priced else None
            summ = cat.summary(comp.id)
            best = cat.best_listing(comp.id)
            gone = cat.out_of_stock_listing(comp.id) if priced and price is None else None  # listed, but out of stock when read
            parts.append(Part(role=role, component_id=comp.id, name=comp.name, quantity=qty, unit_price_usd=price,
                              line_usd=(price * qty) if price is not None else None,
                              store=gone.store if gone else summ.best_store, url=gone.url if gone else summ.best_listing_url,
                              reliability=c.part_reliability.get(role), bucket=bucket, why=why,
                              price_retrieved_at=(gone or best).retrieved_at.isoformat() if (gone or best) else None,
                              price_stale=bool(best.stale) if best else False, out_of_stock=gone is not None,
                              last_price_usd=round(gone.price_usd / max(gone.units_per_listing, 1), 2) if gone else None))

        if s.frame:
            part("frame", s.frame, 1, why=f"{s.frame.arms} arms, {s.frame.wheelbase_mm:.0f} mm, takes {s.frame.max_prop_in:g} in")
        else:
            fs = s.frame_spec
            parts.append(Part(role="frame", component_id=fs.id, name=fs.name, quantity=1, bucket="aircraft",
                              reliability=pol.frame_spec_reliability,
                              why=f"specification only: motor pattern {', '.join(fs.motor_mount_patterns) or 'see motor'}; estimated {fs.mass_g:.0f} g"))
        if s.powertrain:
            part("powertrain", s.powertrain, s.rotors, why="integrated motor + ESC unit" + ("" if s.powertrain.prop else " (propeller chosen from the catalogue)"))
            if s.fc:
                part("flight_controller", s.fc, 1, why=", ".join(s.fc.firmware_support) or None)
        else:
            part("motor", s.motor, s.rotors, why=f"{s.motor.kv:g} KV, {s.cells}S, {s.prop.diameter_in:g} in")
            if s.stack:
                own = s.integrated_parts()  # ENG-140: the receiver and VTX on the board serve the build; they are no parts of their own
                carries = " and ".join(own_part.name for own_part in own.values())
                part("stack", s.stack, 1, why=f"{s.stack.esc.cont_current_a:.0f} A per channel, {s.stack.fc.uarts or '?'} UARTs" + (f"; on the board: {carries}" if own else ""))
            else:
                part("esc", s.esc, s.esc_units, why=f"{s.esc.cont_current_a:.0f} A continuous, {s.esc.channels} channel")
                part("flight_controller", s.fc, 1, why=", ".join(s.fc.firmware_support) or None)
        if not (s.powertrain and s.powertrain.prop is not None):
            packs = s.rotors / s.prop.units_per_pack if s.prop.units_per_pack else s.rotors
            part("propeller", s.prop, packs, why=f"{s.prop.diameter_in:g} x {s.prop.pitch_in:g} x {s.prop.blades}"
                 + ("" if s.prop.units_per_pack else f"; {s.rotors} propellers: the page states no pack size, so the line is unpriced"),
                 priced=bool(s.prop.units_per_pack))
        part("battery", s.battery, s.packs_total, why=f"{s.battery.cells}S {s.battery.capacity_mah:.0f} mAh {s.battery.chemistry}"
             + (f", {s.pack_words()}" + (f": a {s.cells}S pack" if s.packs_series > 1 else "") if s.packs_total > 1 else ""))
        for role, comp in s.avionics.items():
            part(role, comp, 1)
        for role, comp in s.ground_kit.items():
            part(role, comp, 1, bucket="ground_kit")
        for role, comp in s.fleet.items():
            part(role, comp, 1, bucket="fleet")

        ac = c.asm.aircraft
        # PHY-012: the candidate's one full-throttle point (loaded pack, ESC resistance), the figure its checks and its ranking read
        ft = c.full_throttle
        tmax_n = ft.thrust_per_rotor_n
        climb_disp, climb_clamped = display_clamped(c.climb_ms, CLIMB_SOLVER_CAP_MS, pol.climb_display_cap_ms, "m/s")
        ceil_disp, ceil_clamped = display_clamped(c.ceiling_m, ALTITUDE_SOLVER_CAP_M, pol.ceiling_display_cap_m, "m", 0)
        folded = None
        if s.frame and s.frame.folding and s.frame.folded_dims:
            folded = [s.frame.folded_dims.l_mm, s.frame.folded_dims.w_mm, s.frame.folded_dims.h_mm]
        life_packs = packs_over_life(req.design_life_flights, s.battery.cycle_life)
        notes = [f"propulsion figures from: {c.asm.rotor_source}",
                 f"thrust derate {pol.thrust_derate:g}; thrust-to-weight floor {_floor_words(req, pol)}"] + hs.notes + list(c.speed_notes) + list(c.range_notes)
        origin = {"table": "the matched thrust table", "published": "the published maximum", "model": "the coefficient model"}.get(ft.source, ft.source)
        notes += [f"full-throttle thrust {ft.thrust_per_rotor_n / 9.80665 * 1000.0:.0f} g per rotor from {origin}, {ft.rpm or 0.0:.0f} rpm ({ft.rpm_source.replace('_', ' ')})"] + ft.notes
        if ac.rotor.esc_note:  # where the ESC resistance came from (the record or eCalc's class), PHY-012
            notes.append(ac.rotor.esc_note)
        if c.sel.esc_spec is not None and ac.rotor.motor.esc_r_ohm == 0.0 and not pol.esc_resistance_by_class:
            notes.append(esc_unmodelled_effect(hs.mode, ft.source, ft.rpm_source))
        if c.asm.rating is not None and c.asm.rating.current_a is not None:  # the full-throttle current the ratings read (PHY-012)
            notes.append(c.asm.rating.note)
        if c.asm.pack_current is not None:  # the pack's full-throttle current the pack leads are sized for
            notes.append(c.asm.pack_current.note)
        stand = stand_thrust(ac.rotor, ac.pack)  # what a thrust stand carries on this propeller at full charge (WSH-010)
        notes.append(stand.note)
        if climb_clamped or ceil_clamped:
            notes.append("climb and/or ceiling sit on the solver's bound and are shown as '> cap'")
        if req.design_life_flights and life_packs is None:
            notes.append("pack cycle life not published: packs over the design life cannot be counted")
        elif life_packs:
            notes.append(f"{req.design_life_flights} flights at the datasheet cycle life of {s.battery.cycle_life} (assumed at the mission depth of discharge) consume {life_packs} pack(s)")
        if c.asm.cg is not None and not c.asm.cg.inside:
            notes += c.asm.cg.notes
        perf = Performance(
            auw_g=ac.takeoff_mass_g, empty_g=ac.empty_mass_g, cargo_g=ac.cargo_g, rotors=s.rotors, prop_in=s.prop.diameter_in,
            cells=s.cells, packs_series=s.packs_series, pack_v_nom=ac.pack.v_nom, hover_thrust_per_rotor_g=hs.thrust_per_rotor_n / 9.80665 * 1000.0,
            hover_throttle_fraction=(hs.thrust_per_rotor_n / (tmax_n * pol.thrust_derate)) if tmax_n else 0.0,
            hover_current_a=hs.pack_current_a, hover_power_w=hs.pack_w, motor_max_current_a=c.asm.motor_max_current_a or None, hover_duty=hs.duty,
            pack_full_throttle_current_a=c.asm.pack_current.current_a if c.asm.pack_current is not None else None,
            motor_max_current_source=c.asm.rating.source if c.asm.rating is not None and c.asm.rating.current_a is not None else None,
            stand_thrust_g=stand.thrust_g, hover_min=c.mission.hover_min,
            cruise_speed_kmh=c.cruise_speed_ms * 3.6, cruise_speed_origin=c.cruise_speed_origin,
            cruise_power_w=c.mission.cruise_power_w, cruise_min=c.mission.cruise_min, range_km=c.mission.range_km,
            twr_derated=c.twr_derated, twr_published=c.twr_published, climb_rate_ms=c.climb_ms, climb_rate_display=climb_disp, climb_rate_clamped=climb_clamped,
            landing_cell_v=c.mission.landing_cell_v, max_payload_g=max(0.0, c.max_payload_g), ceiling_m=c.ceiling_m, ceiling_display=ceil_disp, ceiling_clamped=ceil_clamped,
            cruise_authority=c.cruise_authority, mission_minutes=c.mission_minutes,
            design_life_flights=req.design_life_flights, wheelbase_mm=c.asm.geometry.wheelbase_mm,
            tip_clearance_mm=c.asm.geometry.tip_clearance_mm, overall_diameter_mm=c.asm.geometry.footprint_mm, footprint_folded_mm=folded,
            tip_mach=c.tip_mach, cg_offset_mm_full=c.asm.cg.x_takeoff_mm if c.asm.cg else None, cg_offset_mm_empty=c.asm.cg.x_end_mm if c.asm.cg else None,
            packs_over_life=life_packs, pack_cycle_life=s.battery.cycle_life, pack_wh=ac.pack.energy_wh, tethered=req.tethered(),
            efficiency_g_per_w=ac.takeoff_mass_g / max(hs.pack_w, 1e-9), notes=notes,
        )
        return Build(
            layout=s.layout, parts=parts, mass_table=c.asm.mass_table, performance=perf, proofs=c.proofs,
            requirement_checks=[{"check": k.name, "ok": k.ok, "asked": k.asked, "got": k.got, "margin": round(k.margin, 4), "unverified": k.unverified}
                                for k in c.checks],
            # dollars and cents at the boundary: the sum of the lines' prices carries binary dust (5637.329999999999)
            cost_aircraft_usd=round(c.cost_aircraft, 2) if c.cost_known("aircraft") else None,
            cost_ground_kit_usd=round(c.cost_ground, 2) if c.cost_known("ground_kit") else None,
            cost_fleet_usd=round(c.cost_fleet, 2) if c.cost_known("fleet") else None,
            unpriced_parts=[p.name for p in parts if p.line_usd is None],
            confidence=c.confidence, warnings=c.warnings + _budget_note(c) + _tie_note(c), alternatives=alts, firmware=_firmware(req, c),
            run=meta, requirement=req.model_dump(mode="json"), selection=_selection_dict(c), score_terms=dict(c.score_terms),
        )

    # ------------------------------------------------------------------ refusal
    def _covered_control_systems(self, req: RequirementSet, pol: Policy) -> list[str]:
        """The other control systems whose every avionics role the catalogue holds a part for on some layout this request allows
        (`plan_avionics` with nothing missing), as their labels: the requests a user can choose instead when the catalogue lacks a
        part of the one asked. A covered control system is no promise of a build: the mission's checks still decide."""
        out = []
        for cs in ControlSystem:
            if cs == req.control_system:
                continue
            alt = req.model_copy(update={"control_system": cs})
            if any(not plan_avionics(self.cat, alt, pol, rotors, rotors > 4).missing for _, rotors in layouts_for(alt)):
                out.append(CONTROL_LABELS.get(cs.value, cs.value))
        return out

    def _refuse(self, req: RequirementSet, cands: list[Candidate], skipped: list[str], pol: Policy | None = None) -> Refusal:
        pol = pol or self.policy
        if not cands:
            # ENG-142: when a receiver and a handset of the catalogue pair with nothing, the plan names the parts that would pair with them.
            # The plans are the search's: one per layout the request allows, with its rotor count and the PDB a hexa takes; those that
            # stopped the search are the ones whose reason is among the skips. Only when such a plan misses unpaired roles alone are the
            # parts that pair all there is to add; otherwise the catalogue lacks more
            plans = [plan_avionics(self.cat, req, pol, rotors, rotors > 4) for _, rotors in layouts_for(req)]
            cs = req.control_system.value if req.control_system is not None else "the control system"
            stopping = [p for p in plans if p.missing and f"{cs}: {p.why_missing()}" in skipped]
            relax = list(dict.fromkeys(x for p in (stopping or plans) for x in p.relax))
            absent = list(dict.fromkeys(role_words(r) for p in stopping for r in p.missing if r not in p.unpaired))
            unpaired = list(dict.fromkeys(p.unpaired[r] for p in stopping for r in p.missing if r in p.unpaired))
            if not (relax and stopping and all(r in p.unpaired for p in stopping for r in p.missing)):
                relax.append(f"add {_joined(absent, 'and')} to the catalogue" if absent else "add the parts the reason names to the catalogue")
            relax += [f"control system: {c}, whose every part the catalogue holds" for c in self._covered_control_systems(req, pol)]
            # the avionics skips are restated as the missing roles and the unpairing reasons; the rest are the combinations' own
            rest = [s.split(": ", 1)[1] if s.startswith(f"{cs}: ") else s for s in skipped if not (stopping and s.startswith(f"{cs}: "))]
            said = ([f"The catalogue has no {_joined(absent)}"] if absent else []) + unpaired + _grouped(rest)
            return Refusal(constraint="catalogue", asked=f"{_article(CONTROL_LABELS.get(cs, cs))} build",
                           possible="Nothing: the catalogue holds no complete combination for this request",
                           reason="; ".join(said[:6]) or "No candidate combination", what_to_relax=relax)
        nearest = _nearest(cands, req, pol)
        # the constraint and what to relax are the nearest's failing checks and proofs; the confidence only where nothing else fails
        near_fails = _checked(nearest, req, pol) or _failures(nearest, req, pol)
        name = near_fails[0][2] if near_fails else "unknown"
        failed_names = [n for _, _, n in near_fails]
        mt = margins_mod.thrust_floor(req, pol)
        if name == "thrust_to_weight" and margins_mod.asks_thrust(req, pol):
            # the floor is the request's own thrust-to-weight: what is possible is the highest any combination reaches, and the build
            # that reaches it, among those whose pack feeds the thrust and whose proofs hold
            fed = [c for c in cands if all(k.ok for k in c.checks if k.name == "pack_power")
                   and not any(p.state == ProofState.FAIL and not is_link_proof(p) and p.interface not in DEMAND_PROOFS for p in c.proofs)] or cands
            reach = max(fed, key=lambda c: c.twr_published)
            where = f"{reach.sel.layout}, {reach.sel.prop.diameter_in:g} in, {reach.sel.cells}S, {reach.asm.aircraft.takeoff_mass_g / 1000:.2f} kg"
            return Refusal(constraint="thrust_to_weight",
                           asked=f"thrust-to-weight {req.thrust_to_weight:g} on published thrust ({mt:.2f} after the derate)"
                                 + (f", carrying {_carried_words(req)}" if req.payload_kg or req.equipment_kg or req.tethered() else ""),
                           possible=f"{reach.twr_published:.2f} is the highest any catalogue combination reaches ({where}), {reach.twr_derated:.2f} after the derate",
                           reason="no motor and propeller combination in the catalogue produces that much thrust for the weight of the aircraft it builds",
                           nearest_feasible=_summary(reach),
                           what_to_relax=["thrust_to_weight", *(["payload"] if req.payload_kg else []), *(["equipment_kg"] if req.equipment_kg else []),
                                          "add propulsion with more thrust for its mass to the catalogue"])
        if name == "thrust_to_weight" or name == "pack_power":
            best = max(cands, key=lambda c: c.max_payload_g)
            best_pay = max(0.0, best.max_payload_g)
            lifters_twr = [c for c in cands if all(k.ok for k in c.checks if k.name in ("thrust_to_weight", "pack_power"))
                           and not any(p.state == ProofState.FAIL and not is_link_proof(p) for p in c.proofs)]  # a radio link lifts nothing
            if lifters_twr and not req.tethered() and (req.range_km or req.endurance_min):
                # the cargo can be lifted; the energy for the mission cannot also be carried
                r_best = max(c.mission.range_km for c in lifters_twr)
                e_best = max(c.mission.hover_min for c in lifters_twr)
                asked = f"{req.payload_kg:g} kg cargo over {req.range_km:g} km" if req.range_km else f"{req.payload_kg:g} kg cargo for {req.endurance_min:g} min"
                return Refusal(constraint="payload_and_range", asked=asked + f" at thrust-to-weight {mt:.2f} in {req.wind.value} wind",
                               possible=f"combinations that lift {req.payload_kg:g} kg at that margin reach at most {r_best:.1f} km / {e_best:.0f} min; a pack big enough for the mission pushes the mass over the thrust margin",
                               reason="lifting the cargo and carrying the energy for the mission cannot both be met with the propulsion in the catalogue",
                               nearest_feasible=_summary(nearest), what_to_relax=["range or endurance", "payload", "wind", "add larger propulsion to the catalogue"])
            stated_g = req.equipment_kg * 1000.0 + ((req.tether_m or 0.0) * (req.tether_g_per_m or 0.0) if req.tethered() else 0.0)
            where = f"({best.sel.layout}, {best.sel.prop.diameter_in:g} in, {best.sel.cells}S, {best.sel.battery.capacity_mah:.0f} mAh)"
            if stated_g > 0:  # the mass the request states beside the cargo is aircraft mass: the figure is all of it together
                together = max(0.0, best.max_payload_g + stated_g)
                possible = f"{together / 1000:.2f} kg of cargo, mission equipment and tether together is the most any catalogue combination lifts at that margin {where}"
                relax = ["payload", *(["equipment_kg"] if req.equipment_kg else []), *(["tether_m"] if req.tethered() else []), "wind", "add larger propulsion to the catalogue"]
            else:
                possible = f"{best_pay/1000:.2f} kg is the most any catalogue combination lifts at that margin {where}"
                relax = ["payload", "wind", "add larger propulsion to the catalogue"]
            return Refusal(constraint="payload", asked=f"{_carried_words(req)} at thrust-to-weight {mt:.2f} in {req.wind.value} wind", possible=possible,
                           reason="no motor and propeller combination in the catalogue produces enough thrust for this mass with the policy margin",
                           nearest_feasible=_summary(nearest), what_to_relax=relax)
        lifters = [c for c in cands if all(k.ok for k in c.checks if k.name in ("thrust_to_weight", "pack_power"))
                   and not any(p.state == ProofState.FAIL and not is_link_proof(p) for p in c.proofs)]
        if name == "link_range":  # PHY-014: every pairing the catalogue offers falls short; the plan kept the farthest-reaching one
            short = failing_links(nearest.sel.avionics_in_use(), nearest.sel.ground_kit, req, pol)
            sf = link_shortfall(short)
            relax = list(sf.relax)
            if req.video_system != VideoSystem.AUTO and any(lc.link == VIDEO for lc in short):
                relax.append(f"video_system (pinned to {req.video_system.value})")
            return Refusal(constraint="link_range", asked=sf.asked, possible=sf.possible,
                           reason="no pairing of the catalogue's radio parts reaches the mission's farthest point: " + sf.short,
                           nearest_feasible=_summary(nearest), what_to_relax=relax)
        if name == "cruise_authority":
            k = next(k for k in nearest.checks if k.name == "cruise_authority")
            return Refusal(constraint="cruise_authority", asked=k.asked, possible=f"{k.got} on the closest build; the aircraft lifts the mass but cannot push it through the air at that speed and gust with the policy margin",
                           reason="drag at cruise airspeed plus gust takes more thrust than the propulsion keeps in reserve",
                           nearest_feasible=_summary(nearest), what_to_relax=["cruise speed", "gust_ms / wind", "payload", "min_cruise_authority (margin override)"])
        if name == "tether_power":  # a tethered aircraft whose hover does not fit inside the tether's share
            def hover_w(c: Candidate) -> float:
                k = next(k for k in c.checks if k.name == "tether_power")
                return (req.tether_power_w or 0.0) * pol.tether_power_fraction / max(k.ratio, 1e-9)

            least = min((hover_w(c) for c in lifters), default=hover_w(nearest))
            return Refusal(constraint="tether_power", asked=f"hover within {pol.tether_power_fraction * 100:.0f} % of the tether's {req.tether_power_w:g} W, carrying {_carried_words(req)}",
                           possible=f"{least:.0f} W is the least any combination that lifts it hovers on",
                           reason="the tether delivers less power than the aircraft needs to hover with the policy's share kept for gusts and climb",
                           nearest_feasible=_summary(nearest),
                           what_to_relax=["tether_power_w", "equipment_kg", "tether_m", "tether_power_fraction (margin override)"])
        if name == "tether_reserve":
            best_min = max((c.mission.hover_min for c in lifters), default=0.0)
            return Refusal(constraint="tether_reserve", asked=f"{pol.tether_reserve_min:g} min of hover on the pack alone, the reserve to land when the ground power fails",
                           possible=f"{best_min:.1f} min is the most any combination that lifts the aircraft holds", reason="no pack in the catalogue holds the reserve at this mass",
                           nearest_feasible=_summary(nearest), what_to_relax=["tether_reserve_min (margin override)", "equipment_kg", "tether_m"])
        if name == "range":
            best_rng = max((c.mission.range_km for c in lifters), default=0.0)
            return Refusal(constraint="range", asked=f"{req.range_km:g} km", possible=f"{_short_of(best_rng, req.range_km, 'km')} is the most any combination that lifts the payload achieves",
                           reason="the energy the pack can carry does not cover the distance at this mass and speed",
                           nearest_feasible=_summary(nearest), what_to_relax=["range", "payload", "cruise speed", "reserve"])
        if name == "endurance":
            best_end = max((c.mission.hover_min for c in lifters), default=0.0)
            return Refusal(constraint="endurance", asked=f"{req.endurance_min:g} min", possible=f"{_short_of(best_end, req.endurance_min, 'min')} is the most any combination that lifts the payload achieves",
                           reason="no pack in the catalogue holds the energy for this time at this mass", nearest_feasible=_summary(nearest),
                           what_to_relax=["endurance", "payload", "reserve"])
        if name == "budget":
            # the cheapest combination that meets every other check and proof (the sampled confidence decides none of it)
            ok_else = [c for c in cands if all(k.ok for k in c.checks if k.name != "budget") and not any(p.state == ProofState.FAIL for p in c.proofs)]
            scope = req.budget_scope

            def in_scope(c: Candidate) -> float:
                return ((c.cost_aircraft if scope.aircraft else 0.0) + (c.cost_ground if scope.ground_kit else 0.0)
                        + ((c.cost_fleet + getattr(c, "cost_workshop", 0.0)) if scope.workshop else 0.0))

            cheapest = min(ok_else, key=in_scope, default=None)
            scope_text = ", ".join(k for k, v in (("aircraft", scope.aircraft), ("ground kit", scope.ground_kit), ("workshop", scope.workshop)) if v)
            if cheapest is None:  # none meets every other check and proof either: the nearest's cost and what else it fails
                possible = (f"${in_scope(nearest):,.0f} is the nearest build's cost, and it also fails "
                            + ", ".join(n for n in failed_names if n != "budget"))
            else:
                ws = getattr(cheapest, "cost_workshop", 0.0)
                ws_text = f"; the workshop that builds it is ${ws:,.0f} of that (WSH-014)" if scope.workshop and ws else ""
                possible = (f"${in_scope(cheapest):,.0f} is the cheapest build that meets every other check and proof{ws_text}; its confidence, "
                            f"{cheapest.confidence.score * 100:.1f} %, is under the {pol.confidence_refuse_below * 100:.0f} % floor"
                            if cheapest.confidence.refused else f"${in_scope(cheapest):,.0f} is the cheapest build that meets everything else{ws_text}")
            return Refusal(constraint="budget", asked=f"${req.budget_usd:,.0f} for {scope_text}", possible=possible,
                           reason=f"every combination that meets the mission costs more than the budget with {scope_text} in scope", nearest_feasible=_summary(nearest),
                           what_to_relax=["budget", "objective: cheap", "quantity"] + (["budget_scope.workshop"] if scope.workshop else []))
        if name == "altitude_rating":  # PHY-029: the motor or battery rated below the operating altitude, with the highest rating on offer
            def rating(c: Candidate) -> tuple[float, str] | None:
                rated = sorted((p.max_altitude_m, f"{what} {p.name}") for what, p in (("motor", c.sel.motor_spec), ("battery", c.sel.battery))
                               if p is not None and p.max_altitude_m is not None)
                return rated[0] if rated else None

            ok_else = [c for c in cands if all(k.ok for k in c.checks if k.name != "altitude_rating") and not any(p.state == ProofState.FAIL for p in c.proofs)]
            top_rated = max((r for c in (ok_else or cands) if (r := rating(c)) is not None), default=None)
            near_rated = rating(nearest)
            pool = "that meets every other check and proof" if ok_else else "in the catalogue for this request"
            possible = (f"{top_rated[0]:g} m: the highest altitude rating of any combination {pool} (its {top_rated[1]})" if top_rated is not None
                        else "no rating: none of the combinations states one")
            return Refusal(constraint="altitude_rating", asked=f"{req.altitude_m:g} m operating altitude", possible=possible,
                           reason=(f"the {near_rated[1]} is rated to {near_rated[0]:g} m, below the {req.altitude_m:g} m the mission flies at" if near_rated is not None
                                   else "the closest combination's parts are rated below the operating altitude"),
                           nearest_feasible=_summary(nearest),
                           what_to_relax=[f"altitude_m: at most {top_rated[0]:g} m" if top_rated is not None else "altitude_m",
                                          f"a motor and a battery rated to {req.altitude_m:g} m or more in the catalogue"])
        if name == "confidence":  # the nearest passes every check and proof: the sampled confidence alone falls under the floor
            sampled_only = [c for c in cands if not _checked(c, req, pol)]  # every check and proof passes; only the sample falls short
            top = max((c.confidence.score for c in sampled_only), default=nearest.confidence.score)
            return Refusal(constraint="confidence", asked=f"confidence of at least {pol.confidence_refuse_below * 100:.0f} %",
                           possible=f"{top * 100:.1f} % is the highest confidence of any combination that passes every requirement check and compatibility proof",
                           reason=("every combination that meets the requirement checks and the compatibility proofs fails a check in too many of the "
                                   f"{pol.monte_carlo_samples} confidence samples: its figures' uncertainty leaves too little margin"),
                           nearest_feasible=_summary(nearest),
                           what_to_relax=["confidence_refuse_below (margin override)", "payload", "range or endurance", "wind"])
        failing = next((p for p in nearest.proofs if p.state == ProofState.FAIL and f"compatibility: {p.interface}" == name), None)
        if failing is not None:  # rule 6: a compatibility refusal carries the failing proof's own figures, and what the user can change
            relax = list(failed_names) + [x for x in _gps_firmware_relax(req, nearest, failing) if x not in failed_names]
            return Refusal(constraint=name, asked=f"{failing.interface}: {failing.requirement}",
                           possible=f"{failing.chosen}: {failing.result}" + (f" ({failing.margin})" if failing.margin else ""),
                           reason="the closest combination still fails: " + ", ".join(failed_names), nearest_feasible=_summary(nearest), what_to_relax=relax)
        # a check with no branch of its own above: its own words, what it asks and what the closest combination gives (never a list printed raw)
        asked = "; ".join(str(k.asked) for k in nearest.checks if k.name == name) or name
        got = "; ".join(str(k.got) for k in nearest.checks if k.name == name)
        return Refusal(constraint=name, asked=asked, possible=f"{got} on the closest combination" if got else "see the nearest build",
                       reason="the closest combination still fails: " + ", ".join(failed_names), nearest_feasible=_summary(nearest), what_to_relax=failed_names)

    # ------------------------------------------------------------------ feasibility
    def feasibility(self, req: RequirementSet) -> Feasibility:
        env = Feasibility(missing_fields=req.missing_fields())
        if req.control_system is None:
            env.notes.append("choose a control system first; it decides what the aircraft must carry")
            return env
        probe = req.model_copy(update={"range_km": None, "endurance_min": None, "budget_usd": None})
        if probe.is_fibre() and probe.fibre_length_km is None:  # bounded by the catalogue's longest spool, never an assumed one (ENG-149)
            spools = [k.length_m for k in self.cat.of(Category.FIBRE_KIT) if isinstance(k, FibreKit)]
            if spools:
                probe = probe.model_copy(update={"fibre_length_km": max(spools) / 1000.0})
        try:
            pol = self.effective_policy(req)
        except ValueError as e:
            env.notes.append(f"margin overrides rejected: {e}")
            return env
        env.run = self.run_meta(probe, pol)
        env.margins = MarginsUsed(**self.policy.margins_used(req.margin_profile.value, req.margin_overrides))
        cands, skipped = enumerate_candidates(self.cat, pol, probe, seed=env.run.seed)
        if not cands:
            env.notes += sorted(set(skipped))[:5]
            return env
        # the lifetime-derived margins of the first candidate the search evaluated, at its own cruise speed: the floors that do not
        # depend on the cruise speed are every candidate's, the mission minutes and what rests on them that candidate's alone
        env.margins.derived = cands[0].derived
        lifters = [c for c in cands if all(k.ok for k in c.checks if k.name == "thrust_to_weight") and not any(p.state == ProofState.FAIL for p in c.proofs)]
        env.max_payload_g = max((c.max_payload_g for c in cands), default=None)
        if lifters:
            env.max_range_km = max(c.mission.range_km for c in lifters)
            env.max_endurance_min = max(c.mission.hover_min for c in lifters)
            # the lowest aircraft cost the catalogue can state: fully priced lifters only, a missing price is no low price (ENG-159)
            env.min_cost_usd = min((c.cost_aircraft for c in lifters if not c.unpriced.get("aircraft")), default=None)
            env.feasible_layouts = sorted({c.sel.layout for c in lifters})
            env.feasible_prop_sizes_in = sorted({c.sel.prop.diameter_in for c in lifters})
        else:
            env.notes.append("no catalogue combination lifts this payload at the required margin")
        return env
