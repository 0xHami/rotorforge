"""The one engine entry point used by all three modes.

    engine = Engine(catalogue, policy)
    result = engine.build(requirements)        -> Build | Refusal
    env    = engine.feasibility(requirements)  -> Feasibility (works on partial inputs)
"""
from __future__ import annotations

import math

from .catalog.store import Catalogue
from .optimise import Candidate, enumerate_candidates, rank
from .physics import air_density, hover_state
from .policy import Policy
from .schema import (Build, BuildSummary, Category, ControlSystem, Feasibility, MarginsUsed, MissionClass, Objective,
                     Part, Performance, ProofState, Refusal, RequirementSet)


def _summary(c: Candidate) -> BuildSummary:
    s = c.sel
    return BuildSummary(
        layout=s.layout, prop_in=s.prop.diameter_in, cells=s.battery.cells, rotors=s.rotors,
        motor=(s.powertrain.name if s.powertrain else s.motor.name), battery=s.battery.name,
        auw_g=c.asm.aircraft.takeoff_mass_g, hover_min=c.mission.hover_min if math.isfinite(c.mission.hover_min) else 0.0, range_km=c.mission.range_km,
        twr_derated=c.twr_derated, cost_aircraft_usd=c.cost_aircraft, confidence=c.confidence.score, reliability=c.reliability,
    )


def _firmware(req: RequirementSet, c: Candidate) -> str:
    fc = c.sel.fc_spec
    fw = [f.lower() for f in (fc.firmware_support if fc else [])]
    if req.control_system == ControlSystem.AUTONOMOUS_ONBOARD or c.sel.rotors == 6 or req.motor_out_tolerance:
        return "ardupilot" if ("ardupilot" in fw or not fw) else ("px4" if "px4" in fw else fw[0])
    return "betaflight" if ("betaflight" in fw or not fw) else fw[0]


class Engine:
    def __init__(self, catalogue: Catalogue, policy: Policy | None = None) -> None:
        self.cat = catalogue
        self.policy = policy or Policy()

    # ------------------------------------------------------------------ build
    def effective_policy(self, req: RequirementSet) -> Policy:
        """The policy for this build: the chosen margin profile, then the user's overrides. Raises ValueError on bad overrides."""
        return self.policy.effective(req.margin_profile.value, req.margin_overrides)

    def build(self, req: RequirementSet, alternatives: int = 4) -> Build | Refusal:
        missing = req.missing_fields()
        if missing:
            return Refusal(constraint="inputs", asked="a build", possible="nothing until these are filled",
                           reason="required fields are empty", missing_fields=missing)
        try:
            pol = self.effective_policy(req)
        except ValueError as e:
            return Refusal(constraint="inputs", asked=f"margin overrides {req.margin_overrides}", possible="adjustable values inside their limits",
                           reason=str(e), what_to_relax=["margin_overrides"], missing_fields=[])
        margins = MarginsUsed(**self.policy.margins_used(req.margin_profile.value, req.margin_overrides))
        cands, skipped = enumerate_candidates(self.cat, pol, req)
        ranked = rank(cands, pol, req.objective, req.mission_class.value, req.endurance_min, req.range_km)
        if not ranked:
            r = self._refuse(req, cands, skipped, pol)
            if cands:
                margins.derived = cands[0].derived
            r.margins = margins
            r.passes_under_profile = self._passes_under(req, r, pol)
            if r.passes_under_profile:
                r.what_to_relax = [f"margin profile: the nearest build passes under '{r.passes_under_profile}'"] + r.what_to_relax
            return r
        best = ranked[0]
        seen = {best.key}
        alts = []
        for c in ranked[1:]:
            if c.key in seen:
                continue
            seen.add(c.key)
            alts.append(_summary(c))
            if len(alts) >= alternatives:
                break
        b = self._to_build(req, best, alts, pol)
        margins.derived = best.derived
        b.margins = margins
        if margins.differs():
            b.warnings.insert(0, f"built with the '{margins.profile}' margin profile" + (" and user overrides" if margins.overrides else "")
                              + ": " + ", ".join(f"{k} {v[1]} (default {v[0]})" for k, v in margins.differs().items()))
        return b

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
            if rank(cands, pol2, req.objective, req.mission_class.value, req.endurance_min, req.range_km):
                return name
        return None

    def _to_build(self, req: RequirementSet, c: Candidate, alts: list[BuildSummary], pol: Policy | None = None) -> Build:
        pol = pol or self.policy
        cat, s = self.cat, c.sel
        rho = air_density(req.altitude_m, req.temperature_c)
        hs = hover_state(c.asm.aircraft, rho)
        parts: list[Part] = []

        def part(role: str, comp, qty: float, bucket: str = "aircraft", why: str | None = None) -> None:
            price = cat.unit_price(comp.id)
            summ = cat.summary(comp.id)
            parts.append(Part(role=role, component_id=comp.id, name=comp.name, quantity=qty, unit_price_usd=price,
                              line_usd=(price * qty) if price is not None else None, store=summ.best_store, url=summ.best_listing_url,
                              reliability=c.part_reliability.get(role), bucket=bucket, why=why))

        if s.frame:
            part("frame", s.frame, 1, why=f"{s.frame.arms} arms, {s.frame.wheelbase_mm:.0f} mm, takes {s.frame.max_prop_in:g} in")
        else:
            fs = s.frame_spec
            parts.append(Part(role="frame", component_id=fs.id, name=fs.name, quantity=1, bucket="aircraft",
                              reliability=pol.frame_spec_reliability,
                              why=f"specification only: motor pattern {', '.join(fs.motor_mount_patterns) or 'see motor'}; estimated {fs.mass_g:.0f} g"))
        if s.powertrain:
            part("powertrain", s.powertrain, s.rotors, why="integrated motor + ESC unit")
        else:
            part("motor", s.motor, s.rotors, why=f"{s.motor.kv:g} KV, {s.battery.cells}S, {s.prop.diameter_in:g} in")
            if s.stack:
                part("stack", s.stack, 1, why=f"{s.stack.esc.cont_current_a:.0f} A per channel, {s.stack.fc.uarts or '?'} UARTs")
            else:
                part("esc", s.esc, s.esc_units, why=f"{s.esc.cont_current_a:.0f} A continuous, {s.esc.channels} channel")
                part("flight_controller", s.fc, 1, why=", ".join(s.fc.firmware_support) or None)
        if not (s.powertrain and s.powertrain.prop is not None):
            part("propeller", s.prop, s.rotors / max(s.prop.units_per_pack, 1), why=f"{s.prop.diameter_in:g} x {s.prop.pitch_in:g} x {s.prop.blades}")
        part("battery", s.battery, s.packs_parallel, why=f"{s.battery.cells}S {s.battery.capacity_mah:.0f} mAh {s.battery.chemistry}")
        for role, comp in s.avionics.items():
            part(role, comp, 1)
        for role, comp in s.ground_kit.items():
            part(role, comp, 1, bucket="ground_kit")
        for role, comp in s.fleet.items():
            part(role, comp, 1, bucket="fleet")

        ac = c.asm.aircraft
        tmax_n, _ = ac.rotor.max_thrust_n(rho, ac.pack.v_nom)
        perf = Performance(
            auw_g=ac.takeoff_mass_g, empty_g=ac.empty_mass_g, cargo_g=ac.cargo_g, rotors=s.rotors, prop_in=s.prop.diameter_in,
            cells=s.battery.cells, pack_v_nom=ac.pack.v_nom, hover_thrust_per_rotor_g=hs.thrust_per_rotor_n / 9.80665 * 1000.0,
            hover_throttle_fraction=(hs.thrust_per_rotor_n / (tmax_n * pol.thrust_derate)) if tmax_n else 0.0,
            hover_current_a=hs.pack_current_a, hover_power_w=hs.pack_w, hover_min=c.mission.hover_min,
            cruise_speed_kmh=req.cruise_speed_kmh or pol.cruise_speed_kmh_default[req.mission_class.value],
            cruise_power_w=c.mission.cruise_power_w, cruise_min=c.mission.cruise_min, range_km=c.mission.range_km,
            twr_derated=c.twr_derated, twr_published=c.twr_published, climb_rate_ms=c.climb_ms, landing_cell_v=c.mission.landing_cell_v,
            max_payload_g=max(0.0, c.max_payload_g), ceiling_m=c.ceiling_m, cruise_authority=c.cruise_authority, mission_minutes=c.mission_minutes,
            design_life_flights=req.design_life_flights, wheelbase_mm=c.asm.geometry.wheelbase_mm,
            tip_clearance_mm=c.asm.geometry.tip_clearance_mm, pack_wh=ac.pack.energy_wh,
            efficiency_g_per_w=ac.takeoff_mass_g / max(hs.pack_w, 1e-9),
            notes=[f"propulsion figures from: {c.asm.rotor_source}", f"thrust derate {pol.thrust_derate:g}; thrust-to-weight floor {pol.min_twr(req.wind.value):g} in {req.wind.value} wind"] + hs.notes,
        )
        return Build(
            layout=s.layout, parts=parts, mass_table=c.asm.mass_table, performance=perf, proofs=c.proofs,
            requirement_checks=[{"check": k.name, "ok": k.ok, "asked": k.asked, "got": k.got} for k in c.checks],
            cost_aircraft_usd=c.cost_aircraft, cost_ground_kit_usd=c.cost_ground, cost_fleet_usd=c.cost_fleet,
            confidence=c.confidence, warnings=c.warnings, alternatives=alts, firmware=_firmware(req, c),
        )

    # ------------------------------------------------------------------ refusal
    def _refuse(self, req: RequirementSet, cands: list[Candidate], skipped: list[str], pol: Policy | None = None) -> Refusal:
        pol = pol or self.policy
        if not cands:
            return Refusal(constraint="catalogue", asked=f"a {req.control_system.value} build",
                           possible="nothing: the catalogue has no complete combination for this request",
                           reason="; ".join(sorted(set(skipped))[:6]) or "no candidates", what_to_relax=["add components to the catalogue"])
        # nearest: the candidate whose worst failed check is least bad. Thrust comes first:
        # when the aircraft cannot lift the mass, every other failure is a consequence.
        order = {"thrust_to_weight": 0, "pack_power": 1, "cruise_authority": 2, "range": 3, "endurance": 4, "budget": 5, "sub_250g": 6, "max_dimension": 7,
                 "pack_fraction": 8, "motor_thermal": 9, "throttle_headroom": 10, "climb": 11}

        def failures(c: Candidate) -> list[tuple[int, float, str]]:
            bad = [(order.get(k.name, 20), k.ratio, k.name) for k in c.checks if not k.ok]
            bad += [(15, 0.5, f"compatibility: {p.interface}") for p in c.proofs if p.state == ProofState.FAIL]
            if c.confidence.refused:
                bad.append((16, c.confidence.score / max(pol.confidence_refuse_below, 1e-9), "confidence"))
            return sorted(bad)

        def closeness(c: Candidate) -> tuple[float, float]:
            f = failures(c)
            return (-len(f), min((r for _, r, _ in f), default=1.0))

        nearest = max(cands, key=closeness)
        near_fails = failures(nearest)
        name = near_fails[0][2] if near_fails else "unknown"
        failed_names = [n for _, _, n in near_fails]
        mt = pol.min_twr(req.wind.value)
        if name == "thrust_to_weight" or name == "pack_power":
            best = max(cands, key=lambda c: c.max_payload_g)
            best_pay = max(0.0, best.max_payload_g)
            lifters_twr = [c for c in cands if all(k.ok for k in c.checks if k.name in ("thrust_to_weight", "pack_power"))
                           and not any(p.state == ProofState.FAIL for p in c.proofs)]
            if lifters_twr and (req.range_km or req.endurance_min):
                # the cargo can be lifted; the energy for the mission cannot also be carried
                r_best = max(c.mission.range_km for c in lifters_twr)
                e_best = max(c.mission.hover_min for c in lifters_twr)
                asked = f"{req.payload_kg:g} kg cargo over {req.range_km:g} km" if req.range_km else f"{req.payload_kg:g} kg cargo for {req.endurance_min:g} min"
                return Refusal(constraint="payload_and_range", asked=asked + f" at thrust-to-weight {mt:.2f} in {req.wind.value} wind",
                               possible=f"combinations that lift {req.payload_kg:g} kg at that margin reach at most {r_best:.1f} km / {e_best:.0f} min; a pack big enough for the mission pushes the mass over the thrust margin",
                               reason="lifting the cargo and carrying the energy for the mission cannot both be met with the propulsion in the catalogue",
                               nearest_feasible=_summary(nearest), what_to_relax=["range or endurance", "payload", "wind", "add larger propulsion to the catalogue"])
            return Refusal(constraint="payload", asked=f"{req.payload_kg:g} kg cargo at thrust-to-weight {mt:.2f} in {req.wind.value} wind",
                           possible=f"{best_pay/1000:.2f} kg is the most any catalogue combination lifts at that margin ({best.sel.layout}, {best.sel.prop.diameter_in:g} in, {best.sel.battery.cells}S, {best.sel.battery.capacity_mah:.0f} mAh)",
                           reason="no motor and propeller combination in the catalogue produces enough thrust for this mass with the policy margin",
                           nearest_feasible=_summary(nearest), what_to_relax=["payload", "wind", "add larger propulsion to the catalogue"])
        lifters = [c for c in cands if all(k.ok for k in c.checks if k.name in ("thrust_to_weight", "pack_power"))
                   and not any(p.state == ProofState.FAIL for p in c.proofs)]
        if name == "cruise_authority":
            k = [k for k in nearest.checks if k.name == "cruise_authority"][0]
            return Refusal(constraint="cruise_authority", asked=k.asked, possible=f"{k.got} on the closest build; the aircraft lifts the mass but cannot push it through the air at that speed and gust with the policy margin",
                           reason="drag at cruise airspeed plus gust takes more thrust than the propulsion keeps in reserve",
                           nearest_feasible=_summary(nearest), what_to_relax=["cruise speed", "gust_ms / wind", "payload", "min_cruise_authority (margin override)"])
        if name == "range":
            best_rng = max((c.mission.range_km for c in lifters), default=0.0)
            return Refusal(constraint="range", asked=f"{req.range_km:g} km", possible=f"{best_rng:.1f} km is the most any combination that lifts the payload achieves",
                           reason="the energy the pack can carry does not cover the distance at this mass and speed",
                           nearest_feasible=_summary(nearest), what_to_relax=["range", "payload", "cruise speed", "reserve"])
        if name == "endurance":
            best_end = max((c.mission.hover_min for c in lifters), default=0.0)
            return Refusal(constraint="endurance", asked=f"{req.endurance_min:g} min", possible=f"{best_end:.1f} min is the most any combination that lifts the payload achieves",
                           reason="no pack in the catalogue holds the energy for this time at this mass", nearest_feasible=_summary(nearest),
                           what_to_relax=["endurance", "payload", "reserve"])
        if name == "budget":
            ok_else = [c for c in cands if all(k.ok for k in c.checks if k.name != "budget") and not any(p.state == ProofState.FAIL for p in c.proofs) and not c.confidence.refused]
            min_cost = min((c.cost_aircraft for c in ok_else), default=float("nan"))
            return Refusal(constraint="budget", asked=f"${req.budget_usd:,.0f}", possible=f"${min_cost:,.0f} is the cheapest build that meets everything else",
                           reason="every combination that meets the mission costs more than the budget", nearest_feasible=_summary(nearest),
                           what_to_relax=["budget", "objective: cheap", "quantity"])
        return Refusal(constraint=name, asked=str([k.asked for k in nearest.checks if k.name == name] or name),
                       possible=str([k.got for k in nearest.checks if k.name == name] or "see nearest build"),
                       reason="the closest combination still fails: " + ", ".join(failed_names), nearest_feasible=_summary(nearest), what_to_relax=failed_names)

    # ------------------------------------------------------------------ feasibility
    def feasibility(self, req: RequirementSet) -> Feasibility:
        env = Feasibility(missing_fields=req.missing_fields())
        if req.control_system is None:
            env.notes.append("choose a control system first; it decides what the aircraft must carry")
            return env
        probe = req.model_copy(update={"range_km": None, "endurance_min": None, "budget_usd": None})
        if probe.is_fibre() and probe.fibre_length_km is None:
            probe = probe.model_copy(update={"fibre_length_km": 1.0})
        try:
            pol = self.effective_policy(req)
        except ValueError as e:
            env.notes.append(f"margin overrides rejected: {e}")
            return env
        cands, skipped = enumerate_candidates(self.cat, pol, probe)
        if not cands:
            env.notes += sorted(set(skipped))[:5]
            return env
        lifters = [c for c in cands if all(k.ok for k in c.checks if k.name == "thrust_to_weight") and not any(p.state == ProofState.FAIL for p in c.proofs)]
        env.max_payload_g = max((c.max_payload_g for c in cands), default=None)
        if lifters:
            env.max_range_km = max(c.mission.range_km for c in lifters)
            env.max_endurance_min = max(c.mission.hover_min for c in lifters)
            env.min_cost_usd = min(c.cost_aircraft for c in lifters)
            env.feasible_layouts = sorted({c.sel.layout for c in lifters})
            env.feasible_prop_sizes_in = sorted({c.sel.prop.diameter_in for c in lifters})
        else:
            env.notes.append("no catalogue combination lifts this payload at the required margin")
        return env
