"""SIT-009: the generated Betaflight CLI against saved unified-target configs (tests/fixtures/ingest/firmware)."""
from __future__ import annotations

from rotorforge_engine.outputs.firmware import betaflight_cli
from rotorforge_sitl.betaflight_check import Finding, has_errors, parse_cli, summarise, validate_betaflight_cli

FOUR_MOTOR_TARGET = """# Betaflight / STM32F411 (S411) 4.3.0
board_name TESTF411
manufacturer_id TEST
resource MOTOR 1 B00
resource MOTOR 2 B01
resource MOTOR 3 A00
resource MOTOR 4 A01
resource SERIAL_TX 1 A09
resource SERIAL_RX 1 A10
"""

NO_UART_TARGET = """# Betaflight / STM32F405 (S405) 4.3.0
board_name BARE
manufacturer_id TEST
resource MOTOR 1 B00
resource MOTOR 2 B01
resource MOTOR 3 A00
resource MOTOR 4 A01
"""


def codes(findings, severity=None):
    return [f.code for f in findings if severity is None or f.severity == severity]


def test_parse_cli_reads_settings_mixer_and_skips_comments(trainer_cli):
    cli = parse_cli(trainer_cli)
    assert cli.mixer == "QUADX" and cli.settings["motor_pwm_protocol"] == "DSHOT600" and cli.settings["serialrx_provider"] == "CRSF"
    assert "save" not in cli.settings and cli.settings["vbat_max_cell_voltage"] == "420"


def test_trainer_cli_fits_every_saved_target(trainer_cli, target_configs):
    assert len(target_configs) >= 3
    for name, text in target_configs.items():
        findings = validate_betaflight_cli(trainer_cli, text)
        assert not has_errors(findings), (name, summarise(findings))
        assert "motor_outputs_ok" in codes(findings) and "uarts_ok" in codes(findings), name
        assert findings[0].code == "target" and name.split("-")[1] in findings[0].message


def test_f405_target_warns_about_bidirectional_dshot(trainer_cli, target_configs):
    f4 = target_configs["SPBE-SPEEDYBEEF405V4"]
    h7 = target_configs["MTKS-MATEKH743"]
    assert "bidir_on_f4" in codes(validate_betaflight_cli(trainer_cli, f4), "warning")
    assert "bidir_on_f4" not in codes(validate_betaflight_cli(trainer_cli, h7))


def test_hexa_mixer_on_a_four_output_board_is_an_error(fibre_hexa, target_configs):
    build, req = fibre_hexa
    cli = betaflight_cli(build, req)
    assert "mixer HEXX" in cli
    findings = validate_betaflight_cli(cli, FOUR_MOTOR_TARGET)
    assert has_errors(findings) and "motor_outputs" in codes(findings, "error")
    assert any("needs 6 motor outputs" in f.message and "has 4" in f.message for f in findings)
    # the same CLI on the 8-output H743 passes the mixer check
    ok = validate_betaflight_cli(cli, target_configs["MTKS-MATEKH743"])
    assert "motor_outputs_ok" in codes(ok) and not has_errors(ok)


def test_esc_channel_count_against_the_mixer(trainer_cli, target_configs):
    h7 = target_configs["MTKS-MATEKH743"]
    assert "esc_channels" not in codes(validate_betaflight_cli(trainer_cli, h7, esc_channels=4))
    hexa_cli = [ln if not ln.startswith("mixer") else "mixer HEXX" for ln in trainer_cli]
    f = validate_betaflight_cli(hexa_cli, h7, esc_channels=4)
    assert "esc_channels" in codes(f, "warning") and any("2 units" in x.message for x in f)


def test_bidir_without_dshot_and_vbat_order_are_errors(target_configs):
    h7 = target_configs["MTKS-MATEKH743"]
    cli = ["set motor_pwm_protocol = ONESHOT125", "set dshot_bidir = ON", "set vbat_min_cell_voltage = 360", "set vbat_warning_cell_voltage = 350",
           "set vbat_max_cell_voltage = 420", "set serialrx_provider = CRSF", "mixer QUADX", "save"]
    f = validate_betaflight_cli(cli, h7)
    assert {"bidir_needs_dshot", "vbat_order"} <= set(codes(f, "error"))


def test_missing_uart_and_missing_mixer(target_configs):
    cli = ["set serialrx_provider = CRSF", "set motor_pwm_protocol = DSHOT600", "set vbat_min_cell_voltage = 330", "set vbat_warning_cell_voltage = 350", "set vbat_max_cell_voltage = 420"]
    f = validate_betaflight_cli(cli, NO_UART_TARGET)
    assert {"mixer_missing", "no_uart"} <= set(codes(f, "error"))


def test_single_uart_and_gps_rescue_are_warnings(trainer_cli):
    cli = ["set failsafe_procedure = GPS-RESCUE" if "failsafe_procedure" in ln else ln for ln in trainer_cli]
    f = validate_betaflight_cli(cli, FOUR_MOTOR_TARGET)
    assert not has_errors(f)
    assert {"one_uart", "gps_rescue_needs_gps"} <= set(codes(f, "warning"))


def test_unknown_fields_are_unverified_not_passed():
    cli = ["set motor_pwm_protocol = DSHOT600", "set serialrx_provider = CRSF", "mixer QUADX"]
    f = validate_betaflight_cli(cli, "board_name NOTHING\n")
    assert {"motor_outputs_unknown", "mcu_unknown", "vbat_missing"} <= set(codes(f, "unverified"))
    assert "uarts_unknown" in codes(f, "unverified") or "no_uart" in codes(f, "error")
    assert isinstance(f[0], Finding) and "[info] target" in summarise(f)
