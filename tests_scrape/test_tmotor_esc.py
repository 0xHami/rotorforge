"""A T-Motor ESC's supply window, cells and channel count as its page prints them (DECISIONS.md section 6, CAT-070): the one
'Support Voltage' line gives the window and the cells, and three motor cables one channel, computed. The pages are verbatim
excerpts of the saved captures."""
from __future__ import annotations

from rotorforge_engine.schema.provenance import Derivation
from rotorforge_scrape.adapters.manufacturers.tmotor import TMOTOR, esc_figures

from .test_required_fields import fixture_text, held_for, read

TM = "https://store.tmotor.com/product/"


def test_the_alpha_page_gives_its_window_its_cells_and_one_channel() -> None:
    page = fixture_text("store.tmotor.com", "product_alpha-40a-6s-esc_excerpt.html")
    assert "<td>Support Voltage(6S)</td><td>18-25.2V</td>" in page and "<td>Motor Cable</td><td>Silicone wire-deep orange-16AWG-65MM*3PCS</td>" in page
    alpha = read(TMOTOR, "store.tmotor.com", "product_alpha-40a-6s-esc_excerpt.html", TM + "alpha-40a-6s-esc.html", "esc", "ALPHA 40A 6S", "T-Motor ALPHA 40A 6S")[0]
    assert {f: alpha.fields.get(f) for f in ("input_v_min", "input_v_max", "cells_min", "cells_max", "channels")} == {
        "input_v_min": 18.0, "input_v_max": 25.2, "cells_min": None, "cells_max": 6, "channels": 1}
    assert alpha.field_derivation == {"channels": Derivation.COMPUTED}  # the window and the cells are stated
    assert alpha.field_note["channels"] == ("channels 1: the page's 'Motor Cable: Silicone wire-deep orange-16AWG-65MM*3PCS' prints 3 motor cables, "
                                            "the three phases of one motor")
    assert alpha.field_note["cells_max"] == "cells_max 6 as named in 'Support Voltage(6S): 18-25.2V'; the line names no fewest count"
    assert "Support Voltage(6S)" not in alpha.unmapped and "Motor Cable" in alpha.unmapped  # the cable line stays: it gave a computed field
    assert held_for(alpha) == []


def test_a_page_that_prints_no_motor_cable_count_is_held_for_its_channels() -> None:
    """T-Motor's V150A ('Output Cable: Silicone Wire-Orange-10AWG-100mm') and THUNDER 300A 24S print no count of motor cables and
    name no count in words: their window and cells read, their channels do not, and each is held for that field alone."""
    v150 = read(TMOTOR, "store.tmotor.com", "product_v150a-esc_excerpt.html", TM + "v150a-bldc-foc-drone-esc.html", "esc", "V150A", "T-Motor V150A")[0]
    assert {f: v150.fields.get(f) for f in ("cont_current_a", "input_v_min", "input_v_max", "cells_min", "cells_max")} == {
        "cont_current_a": 70.0, "input_v_min": 18.0, "input_v_max": 60.0, "cells_min": 6, "cells_max": 14}
    assert v150.field_note["cells_min"] == "cells 6 to 14 as printed in 'Support Voltage: 18~60V (6~14S)'"
    thunder = read(TMOTOR, "store.tmotor.com", "product_thunder-300a-24s-esc_excerpt.html", TM + "thunder-300A-24s-manned-aircraft-esc.html", "esc",
                   "THUNDER 300A 24S", "T-Motor THUNDER 300A 24S")[0]
    assert (thunder.fields["cont_current_a"], thunder.fields["cells_min"], thunder.fields["cells_max"]) == (150.0, 14, 24)
    assert "input_v_min" not in thunder.fields and "input_v_max" not in thunder.fields  # 'Support Voltage: 14~24S' prints no volts
    for rec in (v150, thunder):
        assert "channels" not in rec.fields and held_for(rec) == ["missing required field 'channels'"], rec.mpn


def test_esc_figures_read_only_what_the_line_settles() -> None:
    assert esc_figures({}, {"Support Voltage": "12~24S (Max 105V)"})[0] == {"cells_min": 12, "cells_max": 24, "input_v_max": 105.0}
    # 24 cells at 4.2 V are 100.8 V, above the 100 V the same line prints: the top is not filed, and the note says why
    values, notes, _how, used = esc_figures({}, {"Support Voltage(24S)": "40-100V"})
    assert values == {"cells_max": 24, "input_v_min": 40.0} and used == ["Support Voltage(24S)"]
    assert notes["input_v_min"].endswith("its top, 100 V, is below the 24 cells the line names at 4.2 V a cell (100.8 V), so no input_v_max is filed")
    assert esc_figures({}, {"Support Voltage(12S)": "18-52.2V"})[0] == {"cells_max": 12, "input_v_min": 18.0, "input_v_max": 52.2}
    assert esc_figures({"cells_min": 3, "cells_max": 6, "input_v_min": 9.0, "input_v_max": 26.0, "channels": 4}, {"Support Voltage": "12~24S", "Motor Cable": "x*3PCS"})[0] == {}
    assert esc_figures({}, {"Support Voltage": "12~24S", "Support Voltage(6S)": "18-25.2V"})[0] == {}  # two lines: none is picked
    assert esc_figures({}, {"Motor Cable": "Silicone wire-16AWG-65MM*6PCS"})[0] == {"channels": 2}  # six cables: two motors
    assert esc_figures({}, {"Motor Cable": "Silicone wire-16AWG-65MM*4PCS"})[0] == {}  # no whole number of three-phase motors
    assert esc_figures({}, {"Motor Wire": "Silicone wire-black-10AWG-150mm", "Power Cable": "x*3PCS"})[0] == {}  # no count on the motor line


def test_kdes_one_three_wire_control_lead_gives_one_channel() -> None:
    """KDE's UAS35HVC prints 'ESC Control Lead: 22 AWG, 3-Wire JR (W-R-B)': one control lead of three wires takes one throttle signal,
    so the ESC drives one motor (computed, CAT-071). Two control lead lines, a lead that is no three-wire lead and a typed count give
    nothing."""
    from rotorforge_engine.catalog.ingest.base import CandidateRecord
    from rotorforge_scrape.adapters.manufacturers.kde import KDE, _one_control_lead

    assert "ESC Control Lead" in fixture_text("kdedirect.com", "product_kde-uas35hvc_excerpt.html")
    kde = read(KDE, "kdedirect.com", "product_kde-uas35hvc_excerpt.html", "https://www.kdedirect.com/products/kde-uas35hvc", "esc", "KDE-UAS35HVC")[0]
    assert (kde.fields["channels"], kde.field_derivation["channels"], kde.fields["cont_current_a"]) == (1, Derivation.COMPUTED, 35.0)
    assert held_for(kde) == []

    def rec(unmapped: dict[str, str], fields: dict | None = None) -> CandidateRecord:
        return _one_control_lead(CandidateRecord("esc", "KDE Direct", "X", "X", fields=dict(fields or {}), unmapped=unmapped))

    assert rec({"ESC Control Lead": "22 AWG, 3-Wire JR (W-R-B)"}).fields == {"channels": 1}
    assert rec({"ESC Control Lead": "22 AWG, 3-Wire JR", "ESC Control Leads": "22 AWG, 3-Wire JR"}).fields == {}
    assert rec({"ESC Control Lead": "CAN bus, 4-pin"}).fields == {}
    assert rec({"ESC Programming Lead": "22 AWG, 3-Wire JR (O-R-B)"}).fields == {}
    assert rec({"ESC Control Lead": "22 AWG, 3-Wire JR"}, {"channels": 4}).fields == {"channels": 4}
