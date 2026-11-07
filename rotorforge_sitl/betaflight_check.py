"""Betaflight configuration validation (docs/SERVICE.md SIT-009): the generated CLI against a target's resources.

``validate_betaflight_cli(cli_lines, target_config_text)`` parses the engine's generated CLI
(``rotorforge_engine.outputs.firmware.betaflight_cli``) and a unified-target config (CAT-016,
``parse_betaflight_config``) and returns findings:

* error   — the configuration cannot work on this target (mixer needs more motor outputs than the board has,
            bidirectional DShot without a DShot protocol, cell voltage thresholds out of order, a receiver
            protocol with no UART).
* warning — it works with a limitation worth knowing (bidirectional DShot on an F4 limits the loop rate;
            an ESC with fewer channels than the mixer needs more ESCs; a single UART leaves no port for an
            HD VTX or GPS).
* info    — what the target offers (board, MCU, outputs, UARTs).

Nothing is invented: a target field the parser could not find is reported as unverified, not passed.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from rotorforge_engine.catalog.ingest.firmware_targets import parse_betaflight_config

MIXER_MOTORS: dict[str, int] = {"QUADX": 4, "QUADP": 4, "QUADX1234": 4, "HEXX": 6, "HEXP": 6, "HEX6X": 6, "OCTOX8": 8, "OCTOFLATX": 8, "OCTOFLATP": 8, "Y6": 6, "Y4": 4, "TRI": 3, "BI": 2}
DSHOT_PROTOCOLS = {"DSHOT150", "DSHOT300", "DSHOT600", "PROSHOT1000"}
KNOWN_PROTOCOLS = DSHOT_PROTOCOLS | {"PWM", "ONESHOT125", "ONESHOT42", "MULTISHOT", "BRUSHED", "DISABLED"}
F4_MCUS = re.compile(r"STM32F4\d\d")


@dataclass(frozen=True)
class Finding:
    severity: str  # error | warning | info | unverified
    code: str
    message: str
    line: str | None = None


@dataclass(frozen=True)
class ParsedCli:
    settings: dict[str, str]
    mixer: str | None
    features: list[str]
    lines: list[str]


def parse_cli(cli_lines: Sequence[str]) -> ParsedCli:
    """``set key = value``, ``mixer NAME`` and ``feature NAME`` lines from a generated CLI; comments and ``save`` are skipped."""
    settings: dict[str, str] = {}
    mixer: str | None = None
    features: list[str] = []
    for raw in cli_lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^set\s+([a-z0-9_]+)\s*=\s*(\S+)$", line, re.I)
        if m:
            settings[m.group(1).lower()] = m.group(2)
            continue
        m = re.match(r"^mixer\s+(\S+)$", line, re.I)
        if m:
            mixer = m.group(1).upper()
            continue
        m = re.match(r"^feature\s+(-?\S+)$", line, re.I)
        if m:
            features.append(m.group(1).upper())
    return ParsedCli(settings=settings, mixer=mixer, features=features, lines=list(cli_lines))


def validate_betaflight_cli(cli_lines: Sequence[str], target_config_text: str, esc_channels: int | None = None) -> list[Finding]:
    """Findings for a generated Betaflight CLI on one unified-target config; ``esc_channels`` (the chosen ESC's channel count) adds the ESC-vs-mixer check."""
    cli = parse_cli(cli_lines)
    target = parse_betaflight_config(target_config_text)
    out: list[Finding] = []
    board = target.get("board_name", "?")
    mcu = target.get("mcu")
    motor_outputs = target.get("motor_outputs")
    uarts = target.get("uarts")
    out.append(Finding("info", "target", f"target {board} ({target.get('manufacturer_id', '?')}), MCU {mcu or 'unverified'}, {motor_outputs} motor outputs, {uarts} UARTs"))

    # mixer vs motor outputs
    if cli.mixer is None:
        out.append(Finding("error", "mixer_missing", "the CLI sets no mixer"))
    else:
        need = MIXER_MOTORS.get(cli.mixer)
        if need is None:
            out.append(Finding("unverified", "mixer_unknown", f"mixer {cli.mixer} is not in the motor-count table", f"mixer {cli.mixer}"))
        elif not motor_outputs:
            out.append(Finding("unverified", "motor_outputs_unknown", f"the target config lists no MOTOR resources; mixer {cli.mixer} needs {need}", f"mixer {cli.mixer}"))
        elif motor_outputs < need:
            out.append(Finding("error", "motor_outputs", f"mixer {cli.mixer} needs {need} motor outputs; {board} has {motor_outputs}", f"mixer {cli.mixer}"))
        else:
            out.append(Finding("info", "motor_outputs_ok", f"mixer {cli.mixer} needs {need} motor outputs; {board} has {motor_outputs}", f"mixer {cli.mixer}"))
        if need is not None and esc_channels is not None and esc_channels < need:
            out.append(Finding("warning", "esc_channels", f"mixer {cli.mixer} needs {need} ESC channels; the chosen ESC has {esc_channels} (use {-(-need // esc_channels)} units or single ESCs)", f"mixer {cli.mixer}"))

    # motor protocol
    proto = cli.settings.get("motor_pwm_protocol", "").upper()
    bidir = cli.settings.get("dshot_bidir", "").upper() == "ON"
    if proto and proto not in KNOWN_PROTOCOLS:
        out.append(Finding("unverified", "protocol_unknown", f"motor protocol {proto} is not one Betaflight lists", f"set motor_pwm_protocol = {proto}"))
    if bidir and proto not in DSHOT_PROTOCOLS:
        out.append(Finding("error", "bidir_needs_dshot", f"dshot_bidir = ON needs a DShot protocol; the CLI sets {proto or 'none'}", "set dshot_bidir = ON"))
    if bidir and mcu and F4_MCUS.search(mcu):
        out.append(Finding("warning", "bidir_on_f4", f"bidirectional DShot on {mcu} limits the PID loop to 4 kHz and costs CPU; fine for a trainer, confirm pid_process_denom", "set dshot_bidir = ON"))
    if proto in DSHOT_PROTOCOLS and mcu is None:
        out.append(Finding("unverified", "mcu_unknown", "MCU not found in the target config; DShot timing feasibility unverified"))

    # receiver UART
    rx = cli.settings.get("serialrx_provider")
    if rx:
        if uarts is None:
            out.append(Finding("unverified", "uarts_unknown", f"serial receiver {rx} needs a UART; the target config lists none", f"set serialrx_provider = {rx}"))
        elif uarts == 0:
            out.append(Finding("error", "no_uart", f"serial receiver {rx} needs a UART; {board} lists none", f"set serialrx_provider = {rx}"))
        elif uarts == 1:
            out.append(Finding("warning", "one_uart", f"{board} has one UART: the {rx} receiver takes it, leaving none for an HD VTX (MSP) or GPS", f"set serialrx_provider = {rx}"))
        else:
            out.append(Finding("info", "uarts_ok", f"{uarts} UARTs: {rx} receiver plus HD VTX / GPS fit", f"set serialrx_provider = {rx}"))

    # battery thresholds (in the CLI itself)
    try:
        vmin = int(cli.settings["vbat_min_cell_voltage"])
        vwarn = int(cli.settings["vbat_warning_cell_voltage"])
        vmax = int(cli.settings["vbat_max_cell_voltage"])
    except (KeyError, ValueError):
        out.append(Finding("unverified", "vbat_missing", "the CLI does not set all three vbat cell voltages"))
    else:
        if not vmin < vwarn < vmax:
            out.append(Finding("error", "vbat_order", f"vbat cell voltages must satisfy min < warning < max; got {vmin} < {vwarn} < {vmax}"))
        if vmax > 440:
            out.append(Finding("warning", "vbat_max_high", f"vbat_max_cell_voltage {vmax} is above LiHV's 435; check the chemistry"))

    # failsafe
    fs = cli.settings.get("failsafe_procedure", "").upper()
    if fs == "GPS-RESCUE":
        out.append(Finding("warning", "gps_rescue_needs_gps", "failsafe_procedure GPS-RESCUE needs a GPS on a UART and a fix before arming; the target config cannot confirm a GPS", "set failsafe_procedure = GPS-RESCUE"))
    elif fs and fs not in ("DROP", "AUTO-LAND"):
        out.append(Finding("unverified", "failsafe_unknown", f"failsafe_procedure {fs} is not one Betaflight lists", f"set failsafe_procedure = {fs}"))
    return out


def has_errors(findings: Sequence[Finding]) -> bool:
    return any(f.severity == "error" for f in findings)


def summarise(findings: Sequence[Finding]) -> str:
    return "\n".join(f"[{f.severity}] {f.code}: {f.message}" for f in findings)
