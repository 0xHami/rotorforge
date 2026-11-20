"""Promote holds a part whose brand is not its maker (CLAUDE.md section 2 rule 3; DECISIONS.md section 6, one record per part).

Assumes the repository's access register classes ArduPilot and PX4 as firmware projects and Gemfan, EMAX, Holybro and Team
BlackSheep as manufacturers; the component names are the saved pages' own (EMAX's store page of a Gemfan propeller, Lumenier's
antenna for DJI goggles)."""

import pytest
from synthetic_catalogue import synthetic_catalogue

from rotorforge_engine.catalog.access import load_register
from rotorforge_engine.catalog.ingest.promote import Makers, bundle_reasons, maker_reasons, makers_from_register, plan_promotion
from rotorforge_engine.schema import Category
from rotorforge_engine.schema.components import ESC, Antenna, FlightController, Propeller

MAKERS = Makers(manufacturers=frozenset({"Gemfan", "EMAX", "DJI", "Holybro", "Lumenier", "Matek Systems", "Rush"}),
                firmware_projects=frozenset({"ArduPilot", "PX4"}))


def test_the_register_names_its_manufacturers_and_firmware_projects_without_brackets() -> None:
    m = makers_from_register(load_register(None))
    assert {"Gemfan", "EMAX", "Holybro", "Team BlackSheep", "HQProp", "Hobbywing"} <= m.manufacturers
    assert {"ArduPilot", "PX4"} <= m.firmware_projects
    assert not any("(" in n for n in m.manufacturers | m.firmware_projects)
    assert "RaceDayQuads" not in m.manufacturers  # a store sells parts, it makes none


@pytest.mark.parametrize(("model", "brand", "name", "named"), [
    (Propeller, "EMAX", "★2 Pairs Gemfan 6040 6x4 Inch Glass Fiber Nylon Three Blade Propeller Prop Black", "Gemfan"),
    (Propeller, "EMAX", "2 pairs GEMFAN 6045 Bullnose propeller", "Gemfan"),
    (Antenna, "Lumenier", "Lumenier Micro AXII HD 2 Antenna 5.8GHz Stubby for DJI Goggles - RP-SMA", None),
    (Antenna, "Lumenier", "Lumenier AXII antenna compatible with DJI goggles", None),
    (Propeller, "Gemfan", "Gemfan 6040 propeller", None),
    (FlightController, "Matek", "Matek H743-WING", None),
    (Propeller, "EMAX", "EMAX Avan Flow 5 inch propeller (Gemfanatic edition)", None),
    (Propeller, "EMAX", "EMAX propeller with a cleaning brush", None),
])
def test_a_name_that_names_another_maker_holds_the_part(model, brand, name, named) -> None:
    reasons = maker_reasons(model.model_construct(brand=brand, name=name), MAKERS)
    if named is None:
        assert reasons == []
    else:
        assert reasons == [f"its name names another maker, '{named}': a page selling another maker's part is no source for it"]


@pytest.mark.parametrize("brand", ["ArduPilot", "PX4", "px4"])
def test_a_board_filed_under_a_firmware_project_is_held(brand: str) -> None:
    reasons = maker_reasons(FlightController.model_construct(brand=brand, name="CUAV Nora"), MAKERS)
    assert reasons == [f"brand '{brand}' is a firmware project, not the part's maker: the board's maker is not read from its page"]


def test_the_plan_adds_the_maker_reason_to_a_part_it_would_otherwise_judge() -> None:
    fc = next(c for c in synthetic_catalogue().of("flight_controller"))
    record = fc.model_dump(mode="json")
    as_project = {**record, "brand": "ArduPilot", "mpn": "CUAV-NORA", "name": "CUAV Nora", "id": "RF-FC-00000001"}
    as_maker = {**record, "brand": "Holybro", "mpn": "PIX32V5", "name": "Holybro Pix32 v5", "id": "RF-FC-00000002"}
    plan = plan_promotion([as_project, as_maker], {}, makers=MAKERS)
    by_brand = {o.record["brand"]: o for o in plan.outcomes}
    assert not by_brand["ArduPilot"].promoted
    assert any("is a firmware project" in r for r in by_brand["ArduPilot"].reasons)
    assert not any("firmware project" in r or "another maker" in r for r in by_brand["Holybro"].reasons)


@pytest.mark.parametrize(("model", "name", "held"), [
    (ESC, "BLITZ H7 Pro Combo Set (E80 Pro 4-IN-1 ESC)", True), (ESC, "Borg Mini F7 Stack (60R 4-IN-1 ESC) - w/Rx", True),
    (FlightController, "SpeedyBee F405 V4 FC&ESC Stack", True), (FlightController, "Foxeer F722 FC/ESC bundle", True),
    (ESC, "SpeedyBee BLS-60A-30X30-4-IN-1-ESC", False), (FlightController, "Matek H743-WING", False),
    (Propeller, "Gemfan 5 inch propeller combo pack", False),  # a pack of one part: no board's figures to mix up
])
def test_a_board_read_from_a_combo_or_stack_page_is_held(model, name: str, held: bool) -> None:
    category = {ESC: Category.ESC, FlightController: Category.FLIGHT_CONTROLLER, Propeller: Category.PROPELLER}[model]
    reasons = bundle_reasons(model.model_construct(category=category, name=name))
    assert reasons == (["its page sells a combo or stack of several boards, whose weights and sizes are not read apart"] if held else [])
