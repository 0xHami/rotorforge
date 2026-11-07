"""SITL runner (docs/SERVICE.md SIT-001..003): parameter files, the frame model from the build, the container, the mission.

Pipeline for one build:

1. ``ardupilot_params(build, req)`` (the engine's generated set) is written as an ArduPilot ``.parm`` file.
2. ``sitl_overlay`` adds the harness's own, recorded overrides: SITL sensor drivers in place of hardware ones,
   a scaled battery so the failsafe trips inside a short run, WPNAV_SPEED for the cruise leg.
3. ``frame_json_from_build`` writes the SITL multicopter model (mass, diagonal, disc area, hover power and
   voltage, pack capacity, hover throttle, expo/PWM/spin from the parameter file) so the simulated hover
   throttle and battery drain follow the build, not SITL's 3 kg default.
4. ``start_sitl`` runs the image with ``--model x:frame.json`` (``hexax`` for a hexa: the engine generates
   FRAME_TYPE 1 = X, and SITL's ``quad``/``hexa`` templates are the plus layouts). The JSON path is relative to the
   container's working directory because SITL's filesystem layer maps absolute paths under its CWD.
5. ``run_mission`` flies: GUIDED, arm, take off, hover, cruise out and back at the build's cruise speed, wait for
   the battery failsafe, land; it reads MOT_THST_HOVER after the hover and reports everything in a ``SitlReport``.

Nothing here opens the network; the image build does. Time inside the mission is simulated time read from the
autopilot (time_boot_ms), so ``--speedup`` shortens wall time without changing the numbers.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import socket
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from ..companion.link import (
    EKF_POS_HORIZ_ABS,
    EKF_POS_HORIZ_REL,
    EKF_PRED_POS_HORIZ_ABS,
    EKF_PRED_POS_HORIZ_REL,
    MAV_LANDED_STATE_ON_GROUND,
    Limits,
    MavlinkLink,
    Setpoint,
)

DEFAULT_IMAGE = os.environ.get("ROTORFORGE_SITL_IMAGE", "rotorforge-sitl:latest")
SITL_HOME_LAT, SITL_HOME_LON = -35.363261, 149.165230  # ArduPilot's CMAC test field; the altitude follows the build's requirement
BASE_PORT = 5760
CONTAINER_PARAMS = "/opt/ardupilot/params"
FAILSAFE_MODES = ("LAND", "RTL", "SMART_RTL")
PARAMS_DIR = Path(__file__).resolve().parent / "params"


class SitlUnavailable(RuntimeError):
    """Docker or the SITL image is missing; tests skip with this reason."""


# --- parameter files ----------------------------------------------------------------------------------------------
def write_param_file(params: Mapping[str, float | int | str], path: str | Path, header: str | None = None) -> Path:
    """Write an ArduPilot ``.parm`` file (``NAME VALUE`` per line, ``#`` comments). Values keep their Python type's text."""
    p = Path(path)
    lines: list[str] = []
    if header:
        lines.extend(f"# {h}" for h in header.splitlines())
    for name, value in params.items():
        if not name or " " in name:
            raise ValueError(f"bad parameter name {name!r}")
        lines.append(f"{name} {_fmt(value)}")
    p.write_text("\n".join(lines) + "\n")
    return p


def _fmt(value: float | int | str) -> str:
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value) if value != int(value) or abs(value) >= 1e15 else f"{value:.1f}"
    return str(value)


def read_param_file(path: str | Path) -> dict[str, float | int | str]:
    """Parse a ``.parm`` file (space-, tab- or comma-separated; ``#`` comments). Integers come back as int, other numbers as float."""
    out: dict[str, float | int | str] = {}
    for raw in Path(path).read_text().splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.replace(",", " ").split()
        if len(parts) < 2:
            raise ValueError(f"cannot parse parameter line {raw!r}")
        name, text = parts[0], parts[1]
        out[name] = _parse_value(text)
    return out


def _parse_value(text: str) -> float | int | str:
    try:
        f = float(text)
    except ValueError:
        return text
    if "." not in text and "e" not in text.lower():
        return int(text)
    return f


def frame_class_for(params: Mapping[str, Any]) -> str:
    """'quad' or 'hexa' from FRAME_CLASS (1 / 2). Anything else is refused: the product is quad and hexa only."""
    fc = int(params.get("FRAME_CLASS", 1))
    if fc == 1:
        return "quad"
    if fc == 2:
        return "hexa"
    raise ValueError(f"FRAME_CLASS {fc} is not quad (1) or hexa (2)")


def sitl_model_name(frame: str, frame_type: int = 1) -> str:
    """SITL frame template for a frame class and ArduPilot FRAME_TYPE (0 plus, 1 X). SITL's 'quad'/'hexa' are the plus layouts."""
    table = {("quad", 0): "quad", ("quad", 1): "x", ("hexa", 0): "hexa", ("hexa", 1): "hexax"}
    try:
        return table[(frame, int(frame_type))]
    except KeyError as exc:
        raise ValueError(f"no SITL template for frame {frame!r} with FRAME_TYPE {frame_type}") from exc


# --- frame model from the build ---------------------------------------------------------------------------------------
@dataclass(frozen=True)
class FrameJson:
    """The SITL multicopter model (``--model x:/work/frame.json``) with the origin of every value."""

    model: str
    values: dict[str, float]
    provenance: dict[str, str]

    def write(self, path: str | Path) -> Path:
        p = Path(path)
        p.write_text(json.dumps(self.values, indent=2) + "\n")
        return p


def frame_json_from_build(build: Any, params: Mapping[str, Any], *, battery_scale: float = 1.0) -> FrameJson:
    """SITL frame JSON (keys as in ArduPilot's libraries/SITL/SIM_Frame.cpp) from a Build and its parameter set.

    * mass = AUW; diagonal_size = wheelbase; num_motors = rotors; disc_area = rotors x pi (prop radius)^2.
    * refVoltage / refCurrent = the pack voltage and current at hover (the model derives induced velocity, hence
      max thrust and the current draw, from this hover power); refAlt = the requirement's altitude.
    * hoverThrOut = 1 / twr_published: hover thrust over full-throttle published thrust at the table voltage; this is
      the same quantity the engine seeds as MOT_THST_HOVER (hover fraction of derated thrust x derate).
    * maxVoltage = MOT_BAT_VOLT_MAX (cells x 4.2 V); battCapacityAh = BATT_CAPACITY / 1000 x battery_scale.
    * propExpo, pwmMin/Max, spin_min/max copied from the parameter file so the simulator and the autopilot agree
      (ArduPilot defaults when the file does not set them).
    Pack internal resistance is not in the build: SITL's default refBatRes applies (recorded).
    """
    p = build.performance
    req = build.requirement or {}
    prov: dict[str, str] = {}
    v: dict[str, float] = {}
    v["mass"] = round(p.auw_g / 1000.0, 4)
    prov["mass"] = f"auw_g {p.auw_g:.0f} g (cargo and spool included)"
    v["diagonal_size"] = round(p.wheelbase_mm / 1000.0, 4)
    prov["diagonal_size"] = f"wheelbase_mm {p.wheelbase_mm:.0f}"
    v["num_motors"] = int(p.rotors)
    prov["num_motors"] = f"rotors {p.rotors}"
    r_m = p.prop_in * 0.0254 / 2.0
    v["disc_area"] = round(p.rotors * math.pi * r_m * r_m, 5)
    prov["disc_area"] = f"{p.rotors} x pi x ({p.prop_in:g} in / 2)^2"
    v["refVoltage"] = round(float(p.pack_v_nom), 3)
    prov["refVoltage"] = f"pack_v_nom {p.pack_v_nom:.1f} V (the thrust table's voltage)"
    v["refCurrent"] = round(p.hover_power_w / p.pack_v_nom, 3)
    prov["refCurrent"] = f"hover_power_w {p.hover_power_w:.0f} W / pack_v_nom (avionics included; SITL puts it all through the motors)"
    alt = float(req.get("altitude_m", 0.0) or 0.0)
    v["refAlt"] = alt
    prov["refAlt"] = f"requirement altitude_m {alt:g}"
    v["refTempC"] = float(req.get("temperature_c", 25.0) or 25.0)
    prov["refTempC"] = "requirement temperature_c (unused by SITL)"
    if p.twr_published and p.twr_published > 0:
        v["hoverThrOut"] = round(1.0 / p.twr_published, 4)
        prov["hoverThrOut"] = f"1 / twr_published {p.twr_published:.3f} = hover thrust / full-throttle published thrust"
    else:
        v["hoverThrOut"] = round(float(p.hover_throttle_fraction), 4)
        prov["hoverThrOut"] = "hover_throttle_fraction (twr_published absent)"
    v["maxVoltage"] = float(params.get("MOT_BAT_VOLT_MAX", round(p.cells * 4.2, 1)))
    prov["maxVoltage"] = "MOT_BAT_VOLT_MAX" if "MOT_BAT_VOLT_MAX" in params else "cells x 4.2 V"
    cap_mah = float(params.get("BATT_CAPACITY", 0) or 0)
    v["battCapacityAh"] = round(cap_mah / 1000.0 * battery_scale, 4)
    prov["battCapacityAh"] = f"BATT_CAPACITY {cap_mah:.0f} mAh x battery_scale {battery_scale:g}" if cap_mah else "BATT_CAPACITY 0: unlimited pack (no failsafe can trip)"
    v["propExpo"] = float(params.get("MOT_THST_EXPO", 0.65))
    prov["propExpo"] = "MOT_THST_EXPO" if "MOT_THST_EXPO" in params else "ArduPilot default MOT_THST_EXPO 0.65"
    v["pwmMin"] = float(params.get("MOT_PWM_MIN", 1000))
    v["pwmMax"] = float(params.get("MOT_PWM_MAX", 2000))
    prov["pwmMin/pwmMax"] = "MOT_PWM_MIN/MAX" if "MOT_PWM_MIN" in params else "ArduPilot defaults 1000/2000"
    v["spin_min"] = float(params.get("MOT_SPIN_MIN", 0.15))
    v["spin_max"] = float(params.get("MOT_SPIN_MAX", 0.95))
    prov["spin_min/spin_max"] = "MOT_SPIN_MIN/MAX" if "MOT_SPIN_MIN" in params else "ArduPilot defaults 0.15/0.95"
    prov["refBatRes"] = "not set: SITL default (pack internal resistance is not in the build)"
    prov["mdrag_coef/refRotRate/slew_max"] = "not set: SITL defaults (not build figures)"
    frame = frame_class_for(params)
    model = sitl_model_name(frame, int(params.get("FRAME_TYPE", 1)))
    if int(p.rotors) != {"quad": 4, "hexa": 6}[frame]:
        raise ValueError(f"build has {p.rotors} rotors but FRAME_CLASS says {frame}")
    return FrameJson(model=model, values=v, provenance=prov)


# --- overlay ------------------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Overlay:
    values: dict[str, float | int | str]
    reasons: dict[str, str]


def sitl_overlay(params: Mapping[str, Any], build: Any, *, battery_scale: float = 1.0, cruise_speed_ms: float | None = None, ekf_gps_fallback: bool = False,
                 rangefinder_max_m: float = 12.0, speedup: float = 1.0) -> Overlay:
    """The harness's recorded overrides on top of the generated set. Each key carries its reason.

    * hardware sensor drivers -> SITL drivers (FLOW_TYPE 10 + SIM_FLOW_ENABLE, RNGFND1_TYPE 100, SIM_TERRAIN 0);
    * battery_scale < 1 scales BATT_CAPACITY, BATT_LOW_MAH and BATT_CRT_MAH together so the reserve fraction is unchanged
      while the failsafe trips within a short run;
    * WPNAV_SPEED from the build's cruise speed so the GUIDED cruise leg can reach it (ArduPilot's default is 10 m/s);
    * ekf_gps_fallback puts the EKF horizontal sources back on GPS (3) when a GPS-less set cannot arm in SITL;
    * a generated FS_GCS_ENABLE (the companion is the GCS on an onboard-autonomy build) keeps its action, but FS_GCS_TIMEOUT is scaled by
      the speed-up: the harness's heartbeat runs at wall-clock rate, so 5 simulated seconds pass in 0.5 s of wall time at speed-up 10;
    * RNGFND1_MAX from the generated set wins over the harness assumption when the set carries one.
    """
    values: dict[str, float | int | str] = {}
    reasons: dict[str, str] = {}
    if params.get("FLOW_TYPE", 0) not in (0, None):
        values["FLOW_TYPE"] = 10
        values["SIM_FLOW_ENABLE"] = 1
        values["SIM_TERRAIN"] = 0
        reasons["FLOW_TYPE"] = f"hardware flow driver {params['FLOW_TYPE']} -> SITL flow sensor (10) with SIM_FLOW_ENABLE 1, flat terrain"
    if params.get("RNGFND1_TYPE", 0) not in (0, None):
        values["RNGFND1_TYPE"] = 100
        generated_max = params.get("RNGFND1_MAX")
        rf_max = float(generated_max) if generated_max else float(rangefinder_max_m)
        values["RNGFND1_MAX"] = rf_max  # metres (Copter 4.6+ names; RNGFND1_MAX_CM does not exist in 4.7)
        values["RNGFND1_MIN"] = 0.05
        reasons["RNGFND1_TYPE"] = (f"hardware rangefinder driver {params['RNGFND1_TYPE']} -> SITL rangefinder (100); RNGFND1_MAX {rf_max:g} m "
                                   + ("from the generated set (the chosen rangefinder's range)" if generated_max else "is a harness assumption (the generated set has no range)")
                                   + " and sets ArduPilot's flow-navigation ceiling 0.7 x max - 1 m")
    if params.get("FS_GCS_ENABLE", 0) not in (0, None) and speedup > 1.0:
        values["FS_GCS_TIMEOUT"] = round(5.0 * speedup, 1)
        reasons["FS_GCS_TIMEOUT"] = (f"FS_GCS_ENABLE {params['FS_GCS_ENABLE']} in the generated set keeps its action (land); the harness is the GCS and heartbeats at wall-clock rate, "
                                     f"so the 5 s timeout is scaled by the speed-up {speedup:g} (simulated seconds). Unchanged on the aircraft.")
    if battery_scale != 1.0:
        for key in ("BATT_CAPACITY", "BATT_LOW_MAH", "BATT_CRT_MAH"):
            if params.get(key):
                values[key] = round(float(params[key]) * battery_scale)
        reasons["BATT_CAPACITY"] = f"pack scaled by {battery_scale:g} with BATT_LOW_MAH/BATT_CRT_MAH so the reserve fraction is unchanged and the failsafe trips within the run"
    if cruise_speed_ms is not None:
        values["WPNAV_SPEED"] = round(cruise_speed_ms * 100)
        reasons["WPNAV_SPEED"] = f"cruise speed {cruise_speed_ms * 3.6:.0f} km/h from the build (ArduPilot default 1000 cm/s would cap the leg)"
    if ekf_gps_fallback:
        values["EK3_SRC1_POSXY"] = 3
        values["EK3_SRC1_VELXY"] = 3
        reasons["EK3_SRC1_POSXY"] = "GPS-less EKF sources could not arm in SITL from the ground; horizontal sources put back on the simulated GPS for this run"
    return Overlay(values=values, reasons=reasons)


# --- docker -----------------------------------------------------------------------------------------------------------------------
def docker_available(timeout_s: float = 15.0) -> tuple[bool, str]:
    exe = shutil.which("docker")
    if exe is None:
        return False, "docker is not on PATH"
    try:
        r = subprocess.run([exe, "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=timeout_s)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return False, f"docker info failed: {exc}"
    if r.returncode != 0:
        return False, f"docker daemon not reachable: {r.stderr.strip()[:200]}"
    return True, r.stdout.strip()


def image_available(image: str = DEFAULT_IMAGE, timeout_s: float = 15.0) -> tuple[bool, str]:
    ok, why = docker_available(timeout_s)
    if not ok:
        return False, why
    r = subprocess.run(["docker", "image", "inspect", image, "--format", "{{.Id}}"], capture_output=True, text=True, timeout=timeout_s)
    if r.returncode != 0:
        return False, f"image {image} not built (run `make sitl`)"
    return True, r.stdout.strip()


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def pick_instance(start: int = 0) -> int:
    """First SITL instance whose ports (5760 + 10 i .. +3) are free on this host."""
    for i in range(start, start + 50):
        if all(_port_free(BASE_PORT + 10 * i + k) for k in (0, 2, 3)):
            return i
    raise SitlUnavailable("no free SITL port range")


@dataclass
class SitlProcess:
    """A running SITL container. ``stop()`` always removes it; ``pause()``/``unpause()`` freeze the autopilot (for lost-link tests)."""

    container: str
    port: int
    workdir: Path
    log_path: Path
    model: str
    command: list[str]
    proc: subprocess.Popen[bytes] | None = None

    def logs(self, tail: int = 40) -> list[str]:
        try:
            return self.log_path.read_text(errors="replace").splitlines()[-tail:]
        except OSError:
            return []

    def pause(self) -> None:
        subprocess.run(["docker", "pause", self.container], check=True, capture_output=True, timeout=20)

    def unpause(self) -> None:
        subprocess.run(["docker", "unpause", self.container], check=True, capture_output=True, timeout=20)

    def running(self) -> bool:
        r = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", self.container], capture_output=True, text=True, timeout=20)
        return r.returncode == 0 and r.stdout.strip() == "true"

    def stop(self) -> None:
        subprocess.run(["docker", "rm", "-f", self.container], capture_output=True, timeout=60)
        if self.proc is not None:
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def start_sitl(params_file: str | Path, model: str, frame_json_file: str | Path | None = None, *, speedup: float = 10.0, instance: int | None = None,
               image: str = DEFAULT_IMAGE, home: tuple[float, float, float, float] | None = None, workdir: str | Path | None = None, wipe: bool = True,
               connect_timeout_s: float = 60.0) -> SitlProcess:
    """Start SITL in Docker (host networking; SERIAL0 on TCP 5760 + 10 x instance) with copter.parm (+ copter-hexa.parm) and the
    build's file as defaults, and the frame JSON as the model. Returns once the TCP port accepts connections."""
    ok, why = image_available(image)
    if not ok:
        raise SitlUnavailable(why)
    work = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="rf-sitl-"))
    work.mkdir(parents=True, exist_ok=True)
    params_in = Path(params_file)
    if params_in.resolve().parent != work.resolve():
        shutil.copy(params_in, work / "build.parm")
    else:
        params_in.rename(work / "build.parm") if params_in.name != "build.parm" else None
    model_arg = model
    if frame_json_file is not None:
        fj = Path(frame_json_file)
        if fj.resolve().parent != work.resolve():
            shutil.copy(fj, work / "frame.json")
        elif fj.name != "frame.json":
            fj.rename(work / "frame.json")
        # relative to the container's working directory (/work): SITL's filesystem layer maps absolute paths under the CWD
        model_arg = f"{model}:frame.json"
    inst = pick_instance() if instance is None else instance
    port = BASE_PORT + 10 * inst
    defaults = [f"{CONTAINER_PARAMS}/copter.parm"]
    if model.startswith("hexa"):
        defaults.append(f"{CONTAINER_PARAMS}/copter-hexa.parm")
    defaults.append("/work/build.parm")
    lat, lon, alt, yaw = home if home is not None else (SITL_HOME_LAT, SITL_HOME_LON, 0.0, 0.0)
    name = f"rf-sitl-{uuid.uuid4().hex[:8]}"
    cmd = ["docker", "run", "--rm", "--name", name, "--network", "host", "--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/work",
           "-v", f"{work.resolve()}:/work", image, "--model", model_arg, "--speedup", f"{speedup:g}", "--home", f"{lat},{lon},{alt},{yaw}",
           "--serial0", "tcp:0", "-I", str(inst), "--defaults", ",".join(defaults)]
    if wipe:
        cmd.insert(cmd.index("--model"), "-w")
    log_path = work / "sitl.log"
    log = open(log_path, "wb")  # noqa: SIM115 - handed to Popen
    proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
    sitl = SitlProcess(container=name, port=port, workdir=work, log_path=log_path, model=model_arg, command=cmd, proc=proc)
    deadline = time.monotonic() + connect_timeout_s
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            sitl.stop()
            raise SitlUnavailable(f"SITL exited early (code {proc.returncode}): {' | '.join(sitl.logs(10))}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return sitl
        except OSError:
            time.sleep(0.3)
    sitl.stop()
    raise SitlUnavailable(f"SITL did not open port {port} within {connect_timeout_s:.0f} s: {' | '.join(sitl.logs(10))}")


# --- the mission ----------------------------------------------------------------------------------------------------------------------
@dataclass
class SitlReport:
    """Everything one run measured. ``ok`` is True only when every assertion in ``failures`` passed (the list is then empty)."""

    build_layout: str
    frame: str
    model: str
    image: str
    firmware_version: str | None
    speedup: float
    params_loaded: int
    overlay: dict[str, float | int | str]
    overlay_reasons: dict[str, str]
    frame_json: dict[str, float]
    frame_json_provenance: dict[str, str]
    limits: dict[str, float]
    heartbeat_s: float | None = None
    prearm_ok: bool | None = None
    ekf_flags_at_arm: int | None = None
    prearm_messages: list[str] = field(default_factory=list)
    guided_ok: bool = False
    armed: bool = False
    arm_sim_time_s: float | None = None
    takeoff_alt_m: float | None = None
    flow_ceiling_m: float | None = None
    takeoff_reached: bool = False
    hover_s: float = 0.0
    hover_throttle_seed: float | None = None
    hover_throttle_learned: float | None = None
    hover_throttle_observed_mean: float | None = None
    hover_throttle_samples: list[float] = field(default_factory=list)
    hover_band_pct: float = 15.0
    hover_within_band: bool | None = None
    hover_current_a: float | None = None
    cruise_speed_target_ms: float | None = None
    cruise_speed_limit_ms: float | None = None  # the autopilot's own limit when one applies (optical-flow navigation)
    cruise_speed_expected_ms: float | None = None  # min(target, limit)
    cruise_speed_max_ms: float | None = None
    cruise_speed_mean_ms: float | None = None
    battery_capacity_mah: float | None = None
    battery_low_mah: float | None = None
    battery_low_volt: float | None = None
    failsafe_mode: str | None = None
    failsafe_sim_time_s: float | None = None
    failsafe_text: str | None = None
    failsafe_remaining_pct: float | None = None
    failsafe_consumed_mah: float | None = None
    failsafe_voltage_v: float | None = None
    failsafe_trigger: str | None = None
    landed: bool = False
    disarmed: bool = False
    modes_seen: list[str] = field(default_factory=list)
    statustexts: list[str] = field(default_factory=list)
    container_log_tail: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    wall_s: float = 0.0

    @property
    def ok(self) -> bool:
        return not self.failures

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["ok"] = self.ok
        return d


@dataclass(frozen=True)
class MissionPlan:
    """The scripted mission. Durations are simulated seconds."""

    takeoff_alt_m: float = 10.0
    hover_s: float = 60.0
    cruise_s: float = 30.0
    battery_minutes: float = 3.0  # simulated pack size: minutes of hover current to the reserve
    hover_band_pct: float = 15.0
    failsafe_wait_s: float = 360.0
    land_wait_s: float = 180.0
    ready_wait_s: float = 180.0
    lost_link_s: float = 3.0
    # GPS-less sets (EK3_SRC1_POSXY 0): the EKF has no horizontal position on the ground, so GUIDED cannot arm; the harness arms in
    # ALT_HOLD, climbs on the throttle stick (RC override, as the GCS) to this height, waits for the EKF's relative position, then GUIDED
    flow_handover_alt_m: float = 5.0
    rc_climb_pwm: int = 1700
    ekf_relative_wait_s: float = 90.0
    # ArduPilot caps altitude during flow navigation at 0.7 x RNGFND1_MAX - 1 m (EKF3 getHeightControlLimit); the generated set names the
    # rangefinder type but not its range, so the harness assumes this range (metres) and records it. A 12 m lidar allows 7.4 m.
    rangefinder_max_m: float = 12.0
    flow_ceiling_fraction: float = 0.85  # fly the flow build at this fraction of the autopilot's own ceiling


def battery_scale_for(build: Any, params: Mapping[str, Any], minutes: float) -> float:
    """Scale that makes the pack last ``minutes`` of hover current to the reserve (1.0 when the pack is already that small or unknown)."""
    cap = float(params.get("BATT_CAPACITY", 0) or 0)
    low = float(params.get("BATT_LOW_MAH", 0) or 0)
    if cap <= 0:
        return 1.0
    usable_frac = max(0.05, (cap - low) / cap)
    hover_a = float(build.performance.hover_current_a)
    wanted_cap = hover_a * minutes / 60.0 * 1000.0 / usable_frac
    return min(1.0, wanted_cap / cap)


def run_mission(build: Any, req: Any, *, plan: MissionPlan | None = None, speedup: float = 10.0, image: str = DEFAULT_IMAGE, instance: int | None = None,
                workdir: str | Path | None = None, keep_workdir: bool = False, ekf_gps_fallback: bool = False, log: Callable[[str], None] | None = None,
                params: Mapping[str, float | int | str] | None = None) -> SitlReport:
    """Fly one build through the scripted mission in SITL and return the report. ``params`` overrides the generated set (default:
    ``ardupilot_params(build, req)``). Raises ``SitlUnavailable`` when Docker or the image is missing; everything else is in the report."""
    from rotorforge_engine.outputs.firmware import ardupilot_params

    plan = plan or MissionPlan()
    say = log or (lambda s: None)
    t_wall0 = time.monotonic()
    generated = dict(params) if params is not None else ardupilot_params(build, req)
    frame = frame_class_for(generated)
    scale = battery_scale_for(build, generated, plan.battery_minutes)
    cruise_ms = float(build.performance.cruise_speed_kmh) / 3.6
    if generated.get("RNGFND1_MAX"):  # the chosen rangefinder's range, emitted by the engine since the 09-13 round, sets the flow ceiling the harness plans with
        plan = replace(plan, rangefinder_max_m=float(generated["RNGFND1_MAX"]))
    overlay = sitl_overlay(generated, build, battery_scale=scale, cruise_speed_ms=cruise_ms, ekf_gps_fallback=ekf_gps_fallback, rangefinder_max_m=plan.rangefinder_max_m, speedup=speedup)
    effective: dict[str, float | int | str] = {**generated, **overlay.values}
    fj = frame_json_from_build(build, effective, battery_scale=1.0)  # BATT_CAPACITY in `effective` is already scaled
    limits = Limits.from_build(build, effective)
    work = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="rf-sitl-"))
    work.mkdir(parents=True, exist_ok=True)
    write_param_file(effective, work / "build.parm", header=f"Rotorforge generated ArduPilot parameters, {build.layout}, with SITL overlay {sorted(overlay.values)}")
    fj.write(work / "frame.json")
    report = SitlReport(build_layout=build.layout, frame=frame, model=fj.model, image=image, firmware_version=None, speedup=speedup, params_loaded=len(effective),
                        overlay=dict(overlay.values), overlay_reasons=dict(overlay.reasons), frame_json=dict(fj.values), frame_json_provenance=dict(fj.provenance),
                        limits={k: v for k, v in asdict(limits).items() if k != "origin"}, hover_band_pct=plan.hover_band_pct,
                        hover_throttle_seed=float(generated.get("MOT_THST_HOVER", 0)) or None, takeoff_alt_m=plan.takeoff_alt_m,
                        battery_capacity_mah=float(effective.get("BATT_CAPACITY", 0) or 0) or None, battery_low_mah=float(effective.get("BATT_LOW_MAH", 0) or 0) or None,
                        battery_low_volt=float(effective.get("BATT_LOW_VOLT", 0) or 0) or None)
    report.notes.append(f"battery scaled by {scale:.4f}: {report.battery_capacity_mah:.0f} mAh pack, reserve {report.battery_low_mah:.0f} mAh ({plan.battery_minutes:g} min of hover current)" if scale < 1 else "battery at the build's capacity")
    say(f"frame {frame} -> SITL model {fj.model}; params {len(effective)}; overlay {sorted(overlay.values)}; battery scale {scale:.3f}")
    alt0 = float(fj.values.get("refAlt", 0.0))
    sitl = start_sitl(work / "build.parm", fj.model, work / "frame.json", speedup=speedup, instance=instance, image=image, home=(SITL_HOME_LAT, SITL_HOME_LON, alt0, 0.0), workdir=work)
    link = MavlinkLink(f"tcp:127.0.0.1:{sitl.port}", limits, lost_link_s=plan.lost_link_s, source_system=255, source_component=190)  # the harness is the GCS
    try:
        _fly(link, sitl, build, effective, plan, speedup, report, say)
    except Exception as exc:
        report.failures.append(f"exception: {type(exc).__name__}: {exc}")
    finally:
        report.firmware_version = link.autopilot_version
        report.statustexts = [s for _, s in link.telemetry.statustexts]
        report.modes_seen = [m for _, m in link.telemetry.mode_history]
        link.close()
        report.container_log_tail = [ln for ln in sitl.logs(60) if "Loaded defaults" not in ln][-25:]
        sitl.stop()
        report.wall_s = time.monotonic() - t_wall0
        if not keep_workdir and workdir is None:
            shutil.rmtree(work, ignore_errors=True)
    return report


def _guided_takeoff(link: MavlinkLink, plan: MissionPlan, report: SitlReport, say: Callable[[str], None], wall: Callable[[float], float]) -> bool:
    """GPS-aided sets: GUIDED, arm, MAV_CMD_NAV_TAKEOFF to the mission altitude."""
    tele = link.telemetry
    report.guided_ok = link.set_mode("GUIDED")
    if not report.guided_ok:
        report.failures.append(f"GUIDED refused: {link.statustexts_matching('Mode change')[-3:]}")
        return False
    report.armed = link.arm(timeout_s=15)
    report.arm_sim_time_s = tele.sim_time_s
    if not report.armed:
        report.prearm_messages = link.statustexts_matching("PreArm") + link.statustexts_matching("Arm:")
        report.failures.append(f"arming refused: {report.prearm_messages[-5:]}")
        return False
    # DISARM_DELAY (10 sim s) would disarm an idle vehicle: take off at once
    if not link.takeoff(plan.takeoff_alt_m):
        report.failures.append("takeoff command refused")
        return False
    report.takeoff_reached = link.wait_for(lambda t: t.rel_alt_m is not None and t.rel_alt_m >= plan.takeoff_alt_m * 0.95, wall(90))
    say(f"takeoff reached={report.takeoff_reached} alt {tele.rel_alt_m}")
    if not report.takeoff_reached:
        report.failures.append(f"did not reach {plan.takeoff_alt_m:g} m (alt {tele.rel_alt_m})")
        return False
    return True


def _flow_takeoff(link: MavlinkLink, plan: MissionPlan, report: SitlReport, say: Callable[[str], None], wall: Callable[[float], float]) -> bool:
    """GPS-less sets (optical flow): arm in ALT_HOLD, climb on the throttle stick to the handover height, wait for the EKF's relative
    position (flow needs height and motion), switch to GUIDED and finish the climb with velocity setpoints. ArduPilot's documented
    procedure for flow-only flight; the companion computer must do the same on the real aircraft."""
    tele = link.telemetry
    ceiling = 0.7 * plan.rangefinder_max_m - 1.0  # EKF3 getHeightControlLimit for optical-flow navigation
    target_alt = min(plan.takeoff_alt_m, plan.flow_ceiling_fraction * ceiling)
    handover = min(plan.flow_handover_alt_m, 0.6 * ceiling)
    report.takeoff_alt_m = target_alt
    report.flow_ceiling_m = ceiling
    report.notes.append("GPS-less EKF sources: GUIDED cannot arm on the ground (no horizontal position until the flow sensor sees motion); "
                        f"armed in ALT_HOLD, climbed on the throttle stick to {handover:.1f} m, waited for the EKF relative position, then GUIDED")
    report.notes.append(f"flow navigation ceiling {ceiling:.1f} m = 0.7 x RNGFND1_MAX {plan.rangefinder_max_m:g} m - 1 (ArduPilot EKF3); mission altitude {target_alt:.1f} m "
                        f"instead of {plan.takeoff_alt_m:g} m. RNGFND1_MAX is the generated set's when it carries one (the chosen rangefinder's range), else the harness assumption")
    if not link.set_mode("ALT_HOLD"):
        report.failures.append("ALT_HOLD refused")
        return False
    report.armed = link.arm(timeout_s=15)
    report.arm_sim_time_s = tele.sim_time_s
    if not report.armed:
        report.prearm_messages = link.statustexts_matching("PreArm") + link.statustexts_matching("Arm:")
        report.failures.append(f"arming refused in ALT_HOLD: {report.prearm_messages[-5:]}")
        return False
    deadline = time.monotonic() + wall(60)
    while time.monotonic() < deadline and (tele.rel_alt_m or 0.0) < handover:
        link.rc_override([1500, 1500, plan.rc_climb_pwm, 1500, None, None, None, None])
        if not tele.armed:
            report.failures.append("disarmed during the stick climb (RC override not honoured?)")
            return False
        time.sleep(0.05)
    if (tele.rel_alt_m or 0.0) < handover:
        report.failures.append(f"stick climb did not reach {handover:.1f} m (alt {tele.rel_alt_m})")
        return False
    say(f"stick climb reached {tele.rel_alt_m:.1f} m; waiting for the EKF relative position")
    rel_bits = EKF_POS_HORIZ_REL | EKF_PRED_POS_HORIZ_REL
    deadline = time.monotonic() + wall(plan.ekf_relative_wait_s)
    while time.monotonic() < deadline and not ((tele.ekf_flags or 0) & rel_bits):
        link.rc_override([1500, 1500, 1500, 1500, None, None, None, None])
        time.sleep(0.05)
    report.ekf_flags_at_arm = tele.ekf_flags
    if not ((tele.ekf_flags or 0) & rel_bits):
        report.failures.append(f"EKF never reported a relative horizontal position in the air (flags {tele.ekf_flags})")
        return False
    report.guided_ok = link.set_mode("GUIDED")
    say(f"ekf flags {tele.ekf_flags}; GUIDED {report.guided_ok} at {tele.rel_alt_m:.1f} m")
    if not report.guided_ok:
        report.failures.append(f"GUIDED refused in the air: {link.statustexts_matching('Mode change')[-3:]}")
        return False
    deadline = time.monotonic() + wall(60)
    while time.monotonic() < deadline and (tele.rel_alt_m or 0.0) < target_alt * 0.95:
        link.send_velocity(Setpoint(vz=-1.0))
        time.sleep(0.05)
    report.takeoff_reached = (tele.rel_alt_m or 0.0) >= target_alt * 0.95
    hold_start = tele.sim_time_s or 0.0  # 3 simulated seconds of zero velocity so the hover starts still
    stop = time.monotonic() + wall(3)
    while time.monotonic() < stop and (tele.sim_time_s or 0.0) - hold_start < 3.0:
        link.send_velocity(Setpoint())
        time.sleep(0.05)
    say(f"takeoff reached={report.takeoff_reached} alt {tele.rel_alt_m} (target {target_alt:.1f} m under the {ceiling:.1f} m flow ceiling)")
    if not report.takeoff_reached:
        report.failures.append(f"did not reach {target_alt:.1f} m in GUIDED (alt {tele.rel_alt_m})")
        return False
    return True


def _fly(link: MavlinkLink, sitl: SitlProcess, build: Any, params: Mapping[str, Any], plan: MissionPlan, speedup: float, report: SitlReport, say: Callable[[str], None]) -> None:
    tele = link.telemetry
    wall = lambda sim_s: sim_s / max(speedup, 0.1) * 3 + 15

    report.heartbeat_s = link.connect(timeout_s=90)
    say(f"heartbeat after {report.heartbeat_s:.2f} s wall")

    # readiness: ArduPilot's prearm-healthy bit in SYS_STATUS and, for GPS-aided sets, an EKF horizontal position (GUIDED refuses to
    # arm without one: "Need Position Estimate"). GPS-less (flow) sets never have one on the ground: see _flow_takeoff.
    gps_less = int(params.get("EK3_SRC1_POSXY", 3) or 0) == 0
    pos_bits = 0 if gps_less else (EKF_POS_HORIZ_ABS | EKF_PRED_POS_HORIZ_ABS)
    ready = link.wait_for(lambda t: t.prearm_ok is True and ((t.ekf_flags or 0) & pos_bits) == pos_bits, wall(plan.ready_wait_s))
    report.prearm_ok = bool(tele.prearm_ok)
    report.ekf_flags_at_arm = tele.ekf_flags
    report.prearm_messages = link.statustexts_matching("PreArm")
    say(f"ready={ready} prearm ok={report.prearm_ok}, gps fix {tele.gps_fix}, ekf flags {tele.ekf_flags} (need {pos_bits}), sim {tele.sim_time_s}")
    if not ready:
        report.failures.append(f"not ready to arm within {plan.ready_wait_s:g} sim s: prearm {tele.prearm_ok}, ekf flags {tele.ekf_flags} "
                               f"(need {'nothing more' if gps_less else 'an absolute horizontal position'}); {report.prearm_messages[-5:]}")
        return

    if gps_less:
        if not _flow_takeoff(link, plan, report, say, wall):
            return
    else:
        if not _guided_takeoff(link, plan, report, say, wall):
            return

    # hover: sample the throttle out and the learned hover throttle
    t_start = tele.sim_time_s or 0.0
    settle = 10.0
    samples: list[float] = []
    currents: list[float] = []
    learned: float | None = None
    deadline = time.monotonic() + wall(plan.hover_s + settle)
    while time.monotonic() < deadline:
        now = tele.sim_time_s or 0.0
        if now - t_start >= plan.hover_s + settle:
            break
        if now - t_start >= settle and tele.throttle_pct is not None:
            samples.append(tele.throttle_pct / 100.0)
            if tele.battery_a is not None:
                currents.append(tele.battery_a)
        if tele.mode != "GUIDED":
            report.failures.append(f"left GUIDED during the hover: {tele.mode}")
            break
        time.sleep(0.5 / max(speedup, 1))
    try:
        learned = link.get_param("MOT_THST_HOVER")
    except Exception as exc:
        report.notes.append(f"MOT_THST_HOVER read failed: {exc}")
    report.hover_s = (tele.sim_time_s or 0.0) - t_start - settle
    report.hover_throttle_learned = learned
    report.hover_throttle_samples = samples[:: max(1, len(samples) // 20)]
    report.hover_throttle_observed_mean = sum(samples) / len(samples) if samples else None
    report.hover_current_a = sum(currents) / len(currents) if currents else None
    seed = report.hover_throttle_seed
    if learned is not None and seed:
        report.hover_within_band = abs(learned - seed) / seed <= plan.hover_band_pct / 100.0
        if not report.hover_within_band:
            report.failures.append(f"learned hover throttle {learned:.3f} is {100 * (learned - seed) / seed:+.0f}% from the seed {seed:.2f} (band +/-{plan.hover_band_pct:g}%)")
    say(f"hover {report.hover_s:.0f} s: learned MOT_THST_HOVER {learned}, observed mean {report.hover_throttle_observed_mean}, seed {seed}, current {report.hover_current_a}")

    # cruise out and back at the build's cruise speed
    cruise = link.limits.max_speed_ms
    report.cruise_speed_target_ms = cruise
    report.cruise_speed_expected_ms = cruise
    if int(params.get("EK3_SRC1_POSXY", 3) or 0) == 0 and int(params.get("EK3_SRC1_VELXY", 3) or 0) == 5:
        # optical-flow navigation: EKF3 limits ground speed to (EK3_FLOW_MAX - 1 rad/s) x height above ground (getEkfControlLimits)
        try:
            max_flow = link.get_param("EK3_FLOW_MAX")
            alt = tele.rel_alt_m or report.takeoff_alt_m or 0.0
            report.cruise_speed_limit_ms = max(0.0, (max_flow - 1.0) * alt)
            report.cruise_speed_expected_ms = min(cruise, report.cruise_speed_limit_ms)
            report.notes.append(f"optical-flow navigation limits ground speed to (EK3_FLOW_MAX {max_flow:g} rad/s - 1) x {alt:.1f} m = {report.cruise_speed_limit_ms:.1f} m/s; "
                                f"the build's cruise speed is {cruise:.1f} m/s" + (" and cannot be reached under flow navigation at this height" if report.cruise_speed_limit_ms < cruise else ""))
        except Exception as exc:
            report.notes.append(f"EK3_FLOW_MAX read failed: {exc}")
    speeds: list[float] = []
    for direction in (1.0, -1.0):
        leg_start = tele.sim_time_s or 0.0
        leg_deadline = time.monotonic() + wall(plan.cruise_s / 2)
        while time.monotonic() < leg_deadline and (tele.sim_time_s or 0.0) - leg_start < plan.cruise_s / 2:
            link.send_velocity(Setpoint(vx=direction * cruise))
            gs = tele.ground_speed_ms()
            if gs is not None and (tele.sim_time_s or 0.0) - leg_start > plan.cruise_s / 4:
                speeds.append(gs)
            if tele.mode != "GUIDED":
                break
            time.sleep(0.05)
        if tele.mode != "GUIDED":
            break
    stop_start = tele.sim_time_s or 0.0
    while (tele.sim_time_s or 0.0) - stop_start < 5 and tele.mode == "GUIDED":
        link.send_velocity(Setpoint())
        time.sleep(0.05)
    report.cruise_speed_max_ms = max(speeds) if speeds else None
    report.cruise_speed_mean_ms = sum(speeds) / len(speeds) if speeds else None
    say(f"cruise target {cruise:.1f} m/s: max {report.cruise_speed_max_ms}, mean {report.cruise_speed_mean_ms}")

    # battery failsafe: hover until the autopilot changes mode on its own
    if tele.mode == "GUIDED":
        link.wait_for(lambda t: t.mode in FAILSAFE_MODES, wall(plan.failsafe_wait_s))
    if tele.mode in FAILSAFE_MODES:
        report.failsafe_mode = tele.mode
        report.failsafe_sim_time_s = tele.sim_time_s
        report.failsafe_remaining_pct = tele.battery_remaining_pct
        report.failsafe_consumed_mah = tele.battery_consumed_mah
        report.failsafe_voltage_v = tele.battery_v
        texts = link.statustexts_matching("Battery") + link.statustexts_matching("Failsafe")
        report.failsafe_text = texts[-1] if texts else None
        cap, low, lowv = report.battery_capacity_mah, report.battery_low_mah, report.battery_low_volt
        if report.failsafe_voltage_v is not None and lowv and report.failsafe_voltage_v <= lowv + 0.3:
            report.failsafe_trigger = f"voltage {report.failsafe_voltage_v:.2f} V at BATT_LOW_VOLT {lowv:g} V"
        elif cap and low and report.failsafe_consumed_mah is not None and report.failsafe_consumed_mah >= (cap - low) * 0.9:
            report.failsafe_trigger = f"capacity: {report.failsafe_consumed_mah:.0f} mAh used of {cap:.0f}, reserve {low:.0f} mAh (remaining {report.failsafe_remaining_pct}%)"
        else:
            report.failsafe_trigger = "unclear from telemetry (see failsafe_text)"
        if report.failsafe_mode != "LAND":
            report.failures.append(f"battery failsafe action was {report.failsafe_mode}, expected LAND")
    else:
        report.failures.append(f"no battery failsafe within {plan.failsafe_wait_s:g} sim s (mode {tele.mode}, remaining {tele.battery_remaining_pct}%, {tele.battery_v} V)")
        link.land()
    say(f"failsafe mode {report.failsafe_mode} at {report.failsafe_sim_time_s}: {report.failsafe_text}; trigger {report.failsafe_trigger}")

    # landing
    report.landed = link.wait_for(lambda t: t.landed_state == MAV_LANDED_STATE_ON_GROUND or (not t.armed), wall(plan.land_wait_s))
    report.disarmed = link.wait_for(lambda t: not t.armed, wall(60))
    say(f"landed={report.landed} disarmed={report.disarmed}")
    if not report.landed:
        report.failures.append("did not land")
