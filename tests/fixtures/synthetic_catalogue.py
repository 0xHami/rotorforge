"""SYNTHETIC test catalogue. Not real parts, not real prices, not a data source.

Every record here is generated from the engine's own physics so the pipeline can be
tested end to end (table interpolation, coefficient calibration, geometry, proofs,
optimiser, refusals). Values are chosen to sit where real part classes sit so the
acceptance tests mean something, but NOTHING in this file may be copied into
catalog_data/. The single source record is named so it can never be mistaken for a
manufacturer.
"""
from __future__ import annotations

import math
from datetime import date

from rotorforge_engine.catalog.store import Catalogue
from rotorforge_engine.physics.motor import MotorModel
from rotorforge_engine.physics.propeller import PropModel
from rotorforge_engine.schema import (
    ESC,
    GPS,
    PDB,
    VTX,
    Antenna,
    Battery,
    BECOutput,
    Camera,
    Category,
    Compute,
    Derivation,
    Dims,
    FibreKit,
    FieldProvenance,
    FlightController,
    Frame,
    GroundItem,
    Licence,
    Listing,
    Motor,
    Powertrain,
    Propeller,
    PropMount,
    PublisherClass,
    Receiver,
    Regulator,
    Release,
    Sensor,
    Source,
    Stack,
    Terms,
    ThrustPoint,
    ThrustTable,
)

SRC = Source(id="src-synthetic-fixture", url="https://example.invalid/synthetic", publisher="SYNTHETIC TEST FIXTURE",
             publisher_class=PublisherClass.MANUFACTURER, licence=Licence.COMMERCIAL_OK, retrieved_at=date(2026, 10, 8),
             note="generated test data; not a real source", terms=Terms.PERMITS)
TODAY = date(2026, 10, 8)
RHO = 1.225


def prov(fields: list[str]) -> dict[str, FieldProvenance]:
    return {f: FieldProvenance(source_id=SRC.id, derivation=Derivation.STATED, retrieved_at=TODAY) for f in fields}


def all_prov(obj) -> dict[str, FieldProvenance]:
    return prov(list(obj.spec_fields().keys()))


# --------------------------------------------------------------------------- physics-consistent motors
def cp_from_ct(ct: float, fm: float) -> float:
    return ct**1.5 * math.sqrt(2.0 / math.pi) / fm


def solve_motor(kv: float, v: float, io: float, ct0: float, d_in: float, target_thrust_g: float, target_current_a: float) -> tuple[float, float, float]:
    """Rm and cp0 such that full throttle at v gives the target thrust AND current. Returns (rm, cp0, implied_fm)."""
    d_m = d_in * 0.0254
    t_n = target_thrust_g / 1000.0 * 9.80665
    n = math.sqrt(t_n / (ct0 * RHO * d_m**4))
    rpm = n * 60.0
    e = rpm / kv
    rm = max(0.002, (v - e) / target_current_a)
    kt = 60.0 / (2.0 * math.pi * kv)
    torque = kt * (target_current_a - io)
    p_shaft = torque * n * 2.0 * math.pi
    cp0 = p_shaft / (RHO * n**3 * d_m**5)
    fm = ct0**1.5 * math.sqrt(2.0 / math.pi) / cp0
    return rm, cp0, fm


def make_table(kv: float, rm: float, io: float, v: float, prop: PropModel, name: str) -> ThrustTable:
    mm = MotorModel(kv=kv, rm_ohm=rm, io_a=io)
    pts = []
    for duty in (0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 1.00):
        rpm = mm.max_rpm_at_voltage(v * duty, lambda r: prop.torque_at_rps(r / 60.0, RHO) or 0.0)
        t_n = prop.thrust_at_rps(rpm / 60.0, RHO)
        p_sh = prop.power_at_rps(rpm / 60.0, RHO)
        op = mm.operating_point(rpm, p_sh, v)
        pts.append(ThrustPoint(throttle_pct=duty * 100, thrust_g=t_n / 9.80665 * 1000, current_a=op["current_a"],
                               power_w=op["p_elec_w"], rpm=rpm, voltage_v=v, efficiency_g_w=(t_n / 9.80665 * 1000) / op["p_elec_w"]))
    return ThrustTable(voltage_v=v, prop_diameter_in=prop.diameter_in, prop_pitch_in=prop.pitch_in, prop_blades=prop.blades,
                       prop_name=name, points=pts, provenance=FieldProvenance(source_id=SRC.id, derivation=Derivation.STATED, retrieved_at=TODAY))


# spec: (id, name, kv, cells, prop_in, pitch, blades, ct0, fm, io, target_thrust_g at design V, mass, stator, shaft, patterns, screw, prop_mount, prop_range, max_current)
MOTORS = [
    ("RF-MOT-S1404", "Synthetic 1404 3800KV", 3800, (3, 4), 3.0, 2.5, 3, 0.22, 0.42, 0.6, 350, 8.0, (14, 4), 1.5, ["9x9"], "M2", PropMount.T_MOUNT, (2.5, 3.5), 16),
    ("RF-MOT-S2306", "Synthetic 2306 1755KV", 1755, (4, 6), 5.1, 4.6, 3, 0.25, 0.50, 1.6, 2000, 34.0, (22, 6), 5.0, ["16x16"], "M3", PropMount.SHAFT_5MM, (4.5, 5.5), 36),
    ("RF-MOT-S2807", "Synthetic 2807 1300KV", 1300, (4, 6), 7.0, 4.0, 3, 0.23, 0.55, 1.5, 2100, 58.0, (28, 7), 5.0, ["19x19"], "M3", PropMount.SHAFT_5MM, (6.0, 8.0), 48),
    ("RF-MOT-S3115", "Synthetic 3115 900KV", 900, (4, 6), 10.0, 4.5, 2, 0.14, 0.60, 1.2, 3000, 110.0, (31, 15), 5.0, ["19x19", "25x25"], "M3", PropMount.SHAFT_5MM, (9.0, 11.0), 50),
    ("RF-MOT-S4014", "Synthetic 4014 400KV", 400, (4, 6), 15.0, 5.0, 2, 0.12, 0.66, 0.6, 2300, 150.0, (40, 14), 6.0, ["25x25"], "M3", PropMount.M6_BOLT, (13.0, 16.0), 28),
    ("RF-MOT-S5008-340", "Synthetic 5008 340KV", 340, (6, 6), 17.0, 5.8, 2, 0.12, 0.68, 0.8, 3500, 128.0, (50, 8), 6.0, ["25x25", "30x30"], "M3", PropMount.M6_BOLT, (15.0, 17.0), 42),
    ("RF-MOT-S6007-320", "Synthetic 6007 320KV", 320, (6, 6), 18.0, 6.1, 2, 0.12, 0.69, 0.9, 4300, 155.0, (60, 7), 6.0, ["25x25", "30x30"], "M4", PropMount.M6_BOLT, (17.0, 18.0), 50),
    ("RF-MOT-S6007-160", "Synthetic 6007 160KV", 160, (12, 12), 21.0, 6.3, 2, 0.118, 0.70, 0.5, 5840, 159.0, (60, 7), 6.0, ["25x25", "30x30"], "M4", PropMount.M6_BOLT, (21.0, 22.0), 25),
    ("RF-MOT-S7005-115", "Synthetic 7005 115KV", 115, (12, 12), 24.0, 7.2, 2, 0.115, 0.71, 0.5, 7200, 230.0, (70, 5), 6.0, ["30x30"], "M4", PropMount.M6_BOLT, (22.0, 24.0), 32),
    ("RF-MOT-S8012-100", "Synthetic 8012 100KV", 100, (12, 12), 28.0, 9.2, 2, 0.112, 0.72, 0.5, 9000, 300.0, (80, 12), 8.0, ["30x30", "40x40"], "M4", PropMount.M6_BOLT, (26.0, 30.0), 38),
]

PROPS = [
    ("RF-PRP-S3025", "Synthetic 3x2.5x3 (T-mount)", 3.0, 2.5, 3, 1.5, PropMount.T_MOUNT, 4),
    ("RF-PRP-S5146", "Synthetic 5.1x4.6x3", 5.1, 4.6, 3, 4.0, PropMount.SHAFT_5MM, 4),
    ("RF-PRP-S7040", "Synthetic 7x4x3", 7.0, 4.0, 3, 9.0, PropMount.SHAFT_5MM, 4),
    ("RF-PRP-S1045", "Synthetic 10x4.5x2", 10.0, 4.5, 2, 14.0, PropMount.SHAFT_5MM, 2),
    ("RF-PRP-S1550", "Synthetic 15x5x2 CF", 15.0, 5.0, 2, 28.0, PropMount.M6_BOLT, 2),
    ("RF-PRP-S1758", "Synthetic 17x5.8x2 CF", 17.0, 5.8, 2, 36.0, PropMount.M6_BOLT, 2),
    ("RF-PRP-S1861", "Synthetic 18x6.1x2 CF", 18.0, 6.1, 2, 40.0, PropMount.M6_BOLT, 2),
    ("RF-PRP-S2163", "Synthetic 21x6.3x2 CF", 21.0, 6.3, 2, 45.0, PropMount.M6_BOLT, 2),
    ("RF-PRP-S2472", "Synthetic 24x7.2x2 CF", 24.0, 7.2, 2, 62.0, PropMount.M6_BOLT, 2),
    ("RF-PRP-S2892", "Synthetic 28x9.2x2 CF", 28.0, 9.2, 2, 90.0, PropMount.M6_BOLT, 2),
]

V_FOR_CELLS = lambda c: c * 3.7


def build_motors() -> tuple[list[Motor], list[Propeller]]:
    props: list[Propeller] = []
    for pid, name, d, pitch, blades, mass, mount, per_pack in PROPS:
        p = Propeller(id=pid, category=Category.PROPELLER, brand="Synthetic", mpn=pid, name=name, diameter_in=d, pitch_in=pitch,
                      blades=blades, mass_g_each=mass, mass_g=mass, mount=mount, material="CF", units_per_pack=per_pack)
        p.provenance = all_prov(p)
        props.append(p)
    motors: list[Motor] = []
    for (mid, name, kv, cells, d, pitch, blades, ct, fm, io, tmax, mass, stator, shaft, pats, screw, pmount, prange, imax) in MOTORS:
        v = V_FOR_CELLS(cells[1])
        rm, cp0, fm_impl = solve_motor(kv, v, io, ct, d, tmax, imax)
        pm = PropModel(d, pitch, blades, ct0=ct, cp0=cp0)
        tables = [make_table(kv, rm, io, v, pm, f"{d}x{pitch}x{blades}")]
        if cells[0] != cells[1]:
            tables.append(make_table(kv, rm, io, V_FOR_CELLS(cells[0]), pm, f"{d}x{pitch}x{blades}"))
        m = Motor(id=mid, category=Category.MOTOR, brand="Synthetic", mpn=mid, name=name, kv=kv, rm_ohm=round(rm, 4), io_a=io, io_at_v=10.0,
                  max_current_a=imax, cells_min=cells[0], cells_max=cells[1], stator_dia_mm=stator[0], stator_len_mm=stator[1], shaft_mm=shaft,
                  mount_patterns=pats, mount_screw=screw, prop_mount=pmount, prop_min_in=prange[0], prop_max_in=prange[1], mass_g=mass,
                  thrust_tables=tables, independent_tests=1, warranty_months=6, datasheet_url=SRC.url)
        m.provenance = all_prov(m)
        motors.append(m)
        # give the matching prop its coefficients from the same physics (as a calibrated catalogue would)
        for p in props:
            if abs(p.diameter_in - d) < 0.15 and p.ct0 is None:
                p.ct0, p.cp0 = ct, cp0
                p.provenance.update(prov(["ct0", "cp0"]))
    return motors, props


def build_rest() -> list:
    out: list = []
    bec5 = BECOutput(voltage_v=5.0, current_a=3.0)
    bec9 = BECOutput(voltage_v=9.0, current_a=2.0)
    bec12 = BECOutput(voltage_v=12.0, current_a=3.0)

    fc_bf = FlightController(id="RF-FC-SF405", category=Category.FLIGHT_CONTROLLER, brand="Synthetic", mpn="F405", name="Synthetic F405 (Betaflight/INAV)",
                             mount_mm="30.5x30.5", mcu="STM32F405", imus=["ICM42688"], uarts=6, motor_outputs=8, motor_pins=["B00", "B01", "B04", "B05", "B03", "B06", "B07", "B08"], firmware_support=["betaflight", "inav"],
                             offboard_capable=False, cells_min=3, cells_max=6, bec=[bec5, bec9], has_baro=True, has_osd=True, mass_g=10, power_w=1.5)
    fc_h7 = FlightController(id="RF-FC-SH743", category=Category.FLIGHT_CONTROLLER, brand="Synthetic", mpn="H743", name="Synthetic H743 (Betaflight/INAV/ArduPilot)",
                             mount_mm="30.5x30.5", mcu="STM32H743", imus=["ICM42688", "ICM42688"], uarts=7, motor_outputs=13, motor_pins=["B00", "B01", "A00", "A01", "A02", "A03", "D12", "D13"], firmware_support=["betaflight", "inav", "ardupilot"],
                             offboard_capable=True, cells_min=3, cells_max=8, bec=[bec5, bec9], has_baro=True, has_osd=True, mass_g=11, power_w=1.8)
    fc_px = FlightController(id="RF-FC-SPIX6C", category=Category.FLIGHT_CONTROLLER, brand="Synthetic", mpn="PIX6C", name="Synthetic Pixhawk-class (ArduPilot/PX4) with power module",
                             mount_mm="none", mcu="STM32H743", imus=["ICM42688", "BMI055"], uarts=6, motor_outputs=16, firmware_support=["ardupilot", "px4"],
                             offboard_capable=True, cells_min=2, cells_max=12, bec=[BECOutput(voltage_v=5.0, current_a=3.0)], has_baro=True, mass_g=70, power_w=2.5)
    esc35 = ESC(id="RF-ESC-S35x4", category=Category.ESC, brand="Synthetic", mpn="35A4", name="Synthetic 35 A 4-in-1 (20x20)", channels=4, cont_current_a=35, burst_current_a=45,
                cells_min=3, cells_max=6, protocols=["DShot600"], firmware="BLHeli_S", mount_mm="20x20", mass_g=9)
    esc50 = ESC(id="RF-ESC-S50x4", category=Category.ESC, brand="Synthetic", mpn="50A4", name="Synthetic 50 A 4-in-1 (30.5x30.5)", channels=4, cont_current_a=50, burst_current_a=60,
                cells_min=4, cells_max=6, protocols=["DShot600"], firmware="BLHeli_32", mount_mm="30.5x30.5", mass_g=14)
    esc65 = ESC(id="RF-ESC-S65x4", category=Category.ESC, brand="Synthetic", mpn="65A4", name="Synthetic 65 A 4-in-1 (30.5x30.5)", channels=4, cont_current_a=65, burst_current_a=80,
                cells_min=4, cells_max=8, protocols=["DShot600"], firmware="BLHeli_32", mount_mm="30.5x30.5", mass_g=22)
    esc40s = ESC(id="RF-ESC-S40", category=Category.ESC, brand="Synthetic", mpn="40S", name="Synthetic 40 A single ESC", channels=1, cont_current_a=40, burst_current_a=50,
                 cells_min=2, cells_max=6, protocols=["DShot600", "PWM"], firmware="AM32", mass_g=8)
    esc60hv = ESC(id="RF-ESC-S60HV", category=Category.ESC, brand="Synthetic", mpn="60HV", name="Synthetic 60 A HV single ESC (6-14S)", channels=1, cont_current_a=60, burst_current_a=80,
                  cells_min=6, cells_max=14, protocols=["PWM", "DShot"], mass_g=55)
    esc80hv = ESC(id="RF-ESC-S80HV", category=Category.ESC, brand="Synthetic", mpn="80HV", name="Synthetic 80 A HV single ESC (6-14S)", channels=1, cont_current_a=80, burst_current_a=100,
                  cells_min=6, cells_max=14, protocols=["PWM", "DShot"], mass_g=82)
    esc60x2 = ESC(id="RF-ESC-S60x2HV", category=Category.ESC, brand="Synthetic", mpn="60x2HV", name="Synthetic 60 A dual-channel HV ESC (6-14S)", channels=2, cont_current_a=60, burst_current_a=80,
                  cells_min=6, cells_max=14, protocols=["PWM", "DShot"], mass_g=95)  # ENG-064: three of these drive a hexa
    st_f405 = Stack(id="RF-STK-SF405-50", category=Category.STACK, brand="Synthetic", mpn="F405-50", name="Synthetic F405 + 50 A stack",
                    fc=fc_bf.model_copy(update={"id": "RF-FC-SF405B"}), esc=esc50.model_copy(update={"id": "RF-ESC-S50x4B"}), mass_g=24)
    st_mini = Stack(id="RF-STK-SF405M-35", category=Category.STACK, brand="Synthetic", mpn="F405M-35", name="Synthetic F405 mini + 35 A stack (20x20)",
                    fc=fc_bf.model_copy(update={"id": "RF-FC-SF405M", "mount_mm": "20x20", "mass_g": 6}), esc=esc35.model_copy(update={"id": "RF-ESC-S35x4B"}), mass_g=15)
    out += [fc_bf, fc_h7, fc_px, esc35, esc50, esc65, esc40s, esc60hv, esc80hv, esc60x2, st_f405, st_mini]
    # a stand-alone 12 V regulator so loads the board rails cannot carry (an onboard computer) get their own supply (ENG-054)
    out.append(Regulator(id="RF-REG-S12V5", category=Category.REGULATOR, brand="Synthetic", mpn="REG12V5", name="Synthetic 12 V 5 A regulator (3-14S in)",
                         input_v_min=10, input_v_max=60, output_v=12, cont_current_a=5, mass_g=25))

    # (id, name, arms, wheelbase, max prop, mass, motor patterns, stack mounts, camera width, MTOW, folding, folded dims, payload bay, landing gear height,
    #  arm thickness (plate arms) or None, arm tube diameter (tube arms) or None)
    frames = [
        ("RF-FRM-S3", "Synthetic 3-inch frame 142 mm", 4, 142, 3.0, 88, ["9x9"], ["20x20"], 19, 600, None, None, None, None, 3.0, None),
        ("RF-FRM-S35", "Synthetic 3.5-inch frame 155 mm", 4, 155, 3.5, 95, ["9x9"], ["20x20"], 19, 700, None, None, None, None, 3.5, None),
        ("RF-FRM-S5", "Synthetic 5-inch frame 224 mm", 4, 224, 5.1, 126, ["16x16"], ["30.5x30.5", "20x20"], 19, 1200, None, None, None, None, 5.0, None),
        ("RF-FRM-S7", "Synthetic 7-inch long-range frame 295 mm", 4, 295, 7.0, 185, ["19x19"], ["30.5x30.5"], 19, 2500, None, None, None, None, 6.0, None),
        ("RF-FRM-S10", "Synthetic 10-inch frame 430 mm", 4, 430, 10.0, 320, ["19x19", "25x25"], ["30.5x30.5"], 19, 4000, None, None, None, None, None, 16.0),
        ("RF-FRM-S15Q", "Synthetic 15-inch quad frame 680 mm", 4, 680, 15.0, 900, ["25x25"], ["30.5x30.5", "none"], None, 10000, None, None, None, None, None, 20.0),
        ("RF-FRM-S18H", "Synthetic 18-inch hexa frame 1100 mm", 6, 1100, 18.0, 1800, ["25x25", "30x30"], ["none"], None, 15000, None, None, None, None, None, 25.0),
        ("RF-FRM-S22H", "Synthetic 22-inch hexa frame 1400 mm", 6, 1400, 22.0, 2600, ["30x30"], ["none"], None, 20000, True, Dims(l_mm=700, w_mm=400, h_mm=350), Dims(l_mm=400, w_mm=300, h_mm=250), 260, None, 30.0),
        ("RF-FRM-S24H", "Synthetic 24-inch hexa frame 1600 mm", 6, 1600, 24.0, 3200, ["30x30", "40x40"], ["none"], None, 25000, True, Dims(l_mm=800, w_mm=450, h_mm=400), Dims(l_mm=450, w_mm=350, h_mm=300), 300, None, 30.0),
        ("RF-FRM-S21Q", "Synthetic 21-inch quad frame 1000 mm", 4, 1000, 21.0, 1600, ["25x25", "30x30"], ["none"], None, 12000, False, None, Dims(l_mm=350, w_mm=250, h_mm=200), 220, None, 25.0),
    ]
    for fid, name, arms, wb, mp, mass, pats, mounts, cam, mtow, folding, folded, bay, gear, arm_t, tube in frames:
        out.append(Frame(id=fid, category=Category.FRAME, brand="Synthetic", mpn=fid, name=name, arms=arms, wheelbase_mm=wb, max_prop_in=mp, mass_g=mass,
                         material="carbon", motor_mount_patterns=pats, stack_mounts=mounts, camera_width_mm=cam, max_takeoff_mass_g=mtow,
                         folding=folding, folded_dims=folded, payload_bay=bay, landing_gear_height_mm=gear, arm_thickness_mm=arm_t, arm_tube_diameter_mm=tube))

    bats = [
        ("RF-BAT-S4S850", "Synthetic 4S 850 mAh LiPo", "lipo", 4, 850, 120, 95, "XT30"),
        ("RF-BAT-S4S1500", "Synthetic 4S 1500 mAh LiPo", "lipo", 4, 1500, 100, 165, "XT60"),
        ("RF-BAT-S6S1300", "Synthetic 6S 1300 mAh LiPo", "lipo", 6, 1300, 120, 195, "XT60"),
        ("RF-BAT-S6S1550", "Synthetic 6S 1550 mAh LiPo", "lipo", 6, 1550, 100, 230, "XT60"),
        ("RF-BAT-S6S4000LI", "Synthetic 6S 4000 mAh Li-ion", "liion", 6, 4000, 10, 595, "XT60"),
        ("RF-BAT-S6S8000LI", "Synthetic 6S 8000 mAh Li-ion", "liion", 6, 8000, 8, 1090, "XT60"),
        ("RF-BAT-S6S10000", "Synthetic 6S 10000 mAh LiPo", "lipo", 6, 10000, 25, 1250, "XT90"),
        ("RF-BAT-S6S16000", "Synthetic 6S 16000 mAh LiPo", "lipo", 6, 16000, 25, 1900, "XT90"),
        ("RF-BAT-S12S10000", "Synthetic 12S 10000 mAh LiPo", "lipo", 12, 10000, 25, 2600, "AS150"),
        ("RF-BAT-S12S16000", "Synthetic 12S 16000 mAh LiPo", "lipo", 12, 16000, 25, 4100, "AS150"),
        ("RF-BAT-S12S22000", "Synthetic 12S 22000 mAh LiPo", "lipo", 12, 22000, 25, 5600, "AS150"),
        ("RF-BAT-S12S30000SS", "Synthetic 12S 30000 mAh semi-solid", "semisolid", 12, 30000, 25, 6900, "AS150"),
    ]
    for bid, name, chem, cells, cap, c, mass, conn in bats:
        out.append(Battery(id=bid, category=Category.BATTERY, brand="Synthetic", mpn=bid, name=name, chemistry=chem, cells=cells, capacity_mah=cap,
                           c_rating_cont=c, mass_g=mass, connector=conn, v_nom_per_cell={"lipo": 3.7, "liion": 3.6, "semisolid": 3.7}[chem],
                           v_max_per_cell=4.2, v_min_per_cell=3.3 if chem != "liion" else 2.8, hazmat_class="UN3480", dims=Dims(l_mm=100, w_mm=40, h_mm=30),
                           cycle_life={"lipo": 300, "liion": 500, "semisolid": 400}[chem]))

    out += [
        Receiver(id="RF-RX-SELRS24", category=Category.RECEIVER, brand="Synthetic", mpn="ELRS24", name="Synthetic ELRS 2.4 GHz receiver", protocol="ELRS", band_mhz=2400, output_protocol="CRSF", mass_g=1.0, power_w=0.5),
        Receiver(id="RF-RX-SELRS915", category=Category.RECEIVER, brand="Synthetic", mpn="ELRS915", name="Synthetic ELRS 915 MHz receiver", protocol="ELRS", band_mhz=915, output_protocol="CRSF", mass_g=2.0, power_w=0.6),
        VTX(id="RF-VTX-SAN16", category=Category.VTX, brand="Synthetic", mpn="AN16", name="Synthetic analog 1.6 W VTX", system="analog", power_mw_max=1600, antenna_connector="MMCX", cells_max=8, input_v_min=7, input_v_max=36, power_w=6, mass_g=12, camera_interface="CVBS"),
        VTX(id="RF-VTX-SDIG", category=Category.VTX, brand="Synthetic", mpn="DIG", name="Synthetic digital HD air unit", system="dji", power_mw_max=1000, antenna_connector="u.FL", cells_max=6, input_v_min=7, input_v_max=26, power_w=10, mass_g=36),
        Camera(id="RF-CAM-SAN19", category=Category.CAMERA, brand="Synthetic", mpn="AN19", name="Synthetic analog 19 mm camera", system="analog", body_width_mm=19, shutter="rolling", power_w=0.7, mass_g=6, interface="CVBS"),
        Camera(id="RF-CAM-SDIG", category=Category.CAMERA, brand="Synthetic", mpn="DIGC", name="Synthetic digital unit camera", system="dji", body_width_mm=20, shutter="rolling", power_w=0.0, mass_g=8),
        Camera(id="RF-CAM-SGSMIPI", category=Category.CAMERA, brand="Synthetic", mpn="GSMIPI", name="Synthetic global-shutter MIPI camera", system="mipi", shutter="global", resolution="1920x1200", power_w=1.0, mass_g=15, interface="MIPI"),
        Antenna(id="RF-ANT-SMMCX", category=Category.ANTENNA, brand="Synthetic", mpn="MMCX", name="Synthetic 5.8 GHz MMCX LHCP antenna", connector="MMCX", band_mhz=5800, polarisation="LHCP", mass_g=5),
        FibreKit(id="RF-FIB-S5", category=Category.FIBRE_KIT, brand="Synthetic", mpn="F5", name="Synthetic 5 km fibre kit", length_m=5000, spool_mass_g=475, airborne_unit_mass_g=60, fibre_g_per_m=0.08,
                 video_in=["CVBS", "HDMI"], control_out=["SBUS", "CRSF"], input_v_min=9, input_v_max=28, airborne_power_w=5, ground_video_out=["HDMI", "CVBS"], ground_control_in=["SBUS", "CRSF"], ground_unit_mass_g=400, mass_g=0),
        FibreKit(id="RF-FIB-S10", category=Category.FIBRE_KIT, brand="Synthetic", mpn="F10", name="Synthetic 10 km fibre kit", length_m=10000, spool_mass_g=950, airborne_unit_mass_g=60, fibre_g_per_m=0.08,
                 video_in=["CVBS", "HDMI"], control_out=["SBUS", "CRSF"], input_v_min=9, input_v_max=28, airborne_power_w=5, ground_video_out=["HDMI", "CVBS"], ground_control_in=["SBUS", "CRSF"], ground_unit_mass_g=400, mass_g=0),
        FibreKit(id="RF-FIB-S20", category=Category.FIBRE_KIT, brand="Synthetic", mpn="F20", name="Synthetic 20 km fibre kit", length_m=20000, spool_mass_g=1900, airborne_unit_mass_g=60, fibre_g_per_m=0.08,
                 video_in=["CVBS", "HDMI"], control_out=["SBUS", "CRSF"], input_v_min=9, input_v_max=28, airborne_power_w=5, ground_video_out=["HDMI", "CVBS"], ground_control_in=["SBUS", "CRSF"], ground_unit_mass_g=400, mass_g=0),
        Compute(id="RF-CMP-SORIN", category=Category.COMPUTE, brand="Synthetic", mpn="ORIN", name="Synthetic 67 TOPS onboard computer", model="orin-nano-class", tops=67, ram_gb=8, power_w_typ=15, power_w_max=25, input_v_min=7, input_v_max=20, csi_ports=2, usb_ports=4, uarts=2, mass_g=250),
        Sensor(id="RF-SEN-SRF", category=Category.SENSOR, brand="Synthetic", mpn="RF12", name="Synthetic 12 m lidar rangefinder", kind="rangefinder", interface="UART", range_m=12, power_w=0.6, mass_g=5),
        Sensor(id="RF-SEN-SOF", category=Category.SENSOR, brand="Synthetic", mpn="OF", name="Synthetic optical flow sensor", kind="optical_flow", interface="UART", power_w=0.3, mass_g=10),
        GPS(id="RF-GPS-SM10", category=Category.GPS, brand="Synthetic", mpn="M10", name="Synthetic M10 GPS + compass", constellations=["GPS", "GLONASS", "Galileo"], has_compass=True, interface="UART", power_w=0.4, mass_g=18),
        Release(id="RF-REL-S5", category=Category.RELEASE, brand="Synthetic", mpn="REL5", name="Synthetic 5 kg servo release", rated_load_kg=5, stall_current_a=1.5, voltage_v=6, mass_g=35),
        Release(id="RF-REL-S10", category=Category.RELEASE, brand="Synthetic", mpn="REL10", name="Synthetic 10 kg servo release", rated_load_kg=10, stall_current_a=2.5, voltage_v=7.4, mass_g=60),
        PDB(id="RF-PDB-S12S", category=Category.PDB, brand="Synthetic", mpn="PDB12S", name="Synthetic 12S 200 A PDB with 5 V / 12 V BEC", cont_current_a=200, cells_max=14, bec=[bec5, bec12], mass_g=60),
        PDB(id="RF-PDB-S6S", category=Category.PDB, brand="Synthetic", mpn="PDB6S", name="Synthetic 6S 100 A PDB with 5 V / 12 V BEC", cont_current_a=100, cells_max=6, bec=[bec5, bec12], mass_g=20),
        GroundItem(id="RF-RAD-SELRS", category=Category.RADIO, brand="Synthetic", mpn="RADIO", name="Synthetic ELRS dual-band radio handset", protocol="ELRS", bands_mhz=[2400, 915], mass_g=500),
        GroundItem(id="RF-RAD-SELRS24", category=Category.RADIO, brand="Synthetic", mpn="RADIO24", name="Synthetic ELRS 2.4 GHz-only radio handset", protocol="ELRS", bands_mhz=[2400], mass_g=420),
        GroundItem(id="RF-GOG-SAN", category=Category.GOGGLES, brand="Synthetic", mpn="GOGAN", name="Synthetic analog goggles", protocol="analog", video_systems=["analog"], mass_g=300),
        GroundItem(id="RF-GOG-SDIG", category=Category.GOGGLES, brand="Synthetic", mpn="GOGDIG", name="Synthetic digital HD goggles", protocol="dji", video_systems=["dji"], mass_g=400),
        GroundItem(id="RF-GOG-SMON", category=Category.GOGGLES, brand="Synthetic", mpn="MON7", name="Synthetic 7-inch ground monitor with speaker", protocol="hdmi", video_systems=["hdmi", "analog"], mass_g=600),
        GroundItem(id="RF-GC-SAI", category=Category.GROUND_COMPUTER, brand="Synthetic", mpn="GCAI", name="Synthetic ground AI computer (GPU)", mass_g=2000, power_w=150),
        GroundItem(id="RF-MSC-SBRIDGE", category=Category.MISC, brand="Synthetic", mpn="BRIDGE", name="Synthetic USB to SBUS/CRSF input bridge", kind="input_bridge", protocol="USB->SBUS/CRSF", mass_g=30, power_w=1),
        GroundItem(id="RF-CHG-S6", category=Category.CHARGER, brand="Synthetic", mpn="CHG6", name="Synthetic 6S dual charger", cells_max=6, power_w=650, channels=2, connectors=["XT60", "XT30"]),
        GroundItem(id="RF-CHG-S14", category=Category.CHARGER, brand="Synthetic", mpn="CHG14", name="Synthetic 14S 1600 W charger", cells_max=14, power_w=1600, channels=1, connectors=["AS150", "XT90"]),
        # workshop tools and consumables (11_WORKSHOP), synthetic like everything else here
        Tool(id="RF-TOL-SIRON60", category=Category.TOOL, brand="Synthetic", mpn="IRON60", name="Synthetic 60 W soldering station", subtype=ToolCategory.SOLDERING, per="technician", power_w=60),
        Tool(id="RF-TOL-SIRON100", category=Category.TOOL, brand="Synthetic", mpn="IRON100", name="Synthetic 100 W soldering station", subtype=ToolCategory.SOLDERING, per="technician", power_w=100),
        Tool(id="RF-TOL-SFUME", category=Category.TOOL, brand="Synthetic", mpn="FUME", name="Synthetic fume extractor", subtype=ToolCategory.REWORK, per="technician"),
        Tool(id="RF-TOL-SHOTAIR", category=Category.TOOL, brand="Synthetic", mpn="HOTAIR", name="Synthetic hot-air rework station", subtype=ToolCategory.REWORK, per="bench", power_w=700),
        Tool(id="RF-TOL-SESD", category=Category.TOOL, brand="Synthetic", mpn="ESD", name="Synthetic ESD mat and wrist strap", subtype=ToolCategory.ESD, per="technician"),
        Tool(id="RF-TOL-SHEX", category=Category.TOOL, brand="Synthetic", mpn="HEX", name="Synthetic hex driver set 1.5-4 mm", subtype=ToolCategory.HAND_TOOLS, per="technician"),
        Tool(id="RF-TOL-SHAND", category=Category.TOOL, brand="Synthetic", mpn="HAND", name="Synthetic cutter, stripper and tweezer set (8-30 AWG)", subtype=ToolCategory.HAND_TOOLS, per="technician", awg_min=8, awg_max=30),
        Tool(id="RF-TOL-SMETER", category=Category.TOOL, brand="Synthetic", mpn="METER", name="Synthetic digital multimeter 600 V", subtype=ToolCategory.MEASUREMENT, per="technician", voltage_max_v=600),
        Tool(id="RF-TOL-SSMOKE6", category=Category.TOOL, brand="Synthetic", mpn="SMOKE6", name="Synthetic smoke stopper 2-6S", subtype=ToolCategory.BATTERY_SAFETY, per="technician", cells_max=6),
        Tool(id="RF-TOL-SSMOKE14", category=Category.TOOL, brand="Synthetic", mpn="SMOKE14", name="Synthetic smoke stopper 6-14S", subtype=ToolCategory.BATTERY_SAFETY, per="technician", cells_max=14),
        Tool(id="RF-TOL-SPSU30", category=Category.TOOL, brand="Synthetic", mpn="PSU30", name="Synthetic bench supply 30 V 10 A", subtype=ToolCategory.POWER_SUPPLY, per="bench", voltage_max_v=30, current_max_a=10),
        Tool(id="RF-TOL-SPSU60", category=Category.TOOL, brand="Synthetic", mpn="PSU60", name="Synthetic bench supply 60 V 15 A", subtype=ToolCategory.POWER_SUPPLY, per="bench", voltage_max_v=60, current_max_a=15),
        Tool(id="RF-TOL-SSCOPE", category=Category.TOOL, brand="Synthetic", mpn="SCOPE", name="Synthetic inspection microscope", subtype=ToolCategory.MEASUREMENT, per="bench", priority="nice"),
        Tool(id="RF-TOL-SSTAND5", category=Category.TOOL, brand="Synthetic", mpn="STAND5", name="Synthetic 5 kg thrust stand", subtype=ToolCategory.THRUST_STAND, thrust_rating_g=5000),
        Tool(id="RF-TOL-SSTAND40", category=Category.TOOL, brand="Synthetic", mpn="STAND40", name="Synthetic 40 kg thrust stand", subtype=ToolCategory.THRUST_STAND, thrust_rating_g=40000),
        Tool(id="RF-TOL-STACH", category=Category.TOOL, brand="Synthetic", mpn="TACH", name="Synthetic optical tachometer", subtype=ToolCategory.MEASUREMENT),
        Tool(id="RF-TOL-SSCALE5", category=Category.TOOL, brand="Synthetic", mpn="SCALE5", name="Synthetic 5 kg / 1 g scale", subtype=ToolCategory.MEASUREMENT, capacity_g=5000, resolution_g=1),
        Tool(id="RF-TOL-SSCALE50", category=Category.TOOL, brand="Synthetic", mpn="SCALE50", name="Synthetic 50 kg / 10 g scale", subtype=ToolCategory.MEASUREMENT, capacity_g=50000, resolution_g=10),
        Tool(id="RF-TOL-SCHECK", category=Category.TOOL, brand="Synthetic", mpn="CHECK", name="Synthetic battery checker 2-14S", subtype=ToolCategory.BATTERY_SAFETY, cells_max=14),
        Tool(id="RF-TOL-SBAG", category=Category.TOOL, brand="Synthetic", mpn="BAG", name="Synthetic fireproof charging bag", subtype=ToolCategory.BATTERY_SAFETY),
        Tool(id="RF-TOL-SBOX", category=Category.TOOL, brand="Synthetic", mpn="BOX", name="Synthetic fireproof charging box (large packs)", subtype=ToolCategory.BATTERY_SAFETY),
        Tool(id="RF-TOL-SEXT", category=Category.TOOL, brand="Synthetic", mpn="EXT", name="Synthetic lithium-battery fire extinguisher", subtype=ToolCategory.BATTERY_SAFETY),
        Tool(id="RF-TOL-SCRIMP", category=Category.TOOL, brand="Synthetic", mpn="CRIMP", name="Synthetic heavy crimp tool (AS150/XT150, 4-10 AWG)", subtype=ToolCategory.CRIMPING, awg_min=4, awg_max=10, connector_types=["AS150", "XT150"]),
        Tool(id="RF-TOL-SBIN", category=Category.TOOL, brand="Synthetic", mpn="BIN", name="Synthetic parts bin", subtype=ToolCategory.STORAGE),
        Tool(id="RF-TOL-SSHELF", category=Category.TOOL, brand="Synthetic", mpn="SHELF", name="Synthetic shelving unit 1.5 m²", subtype=ToolCategory.STORAGE),
        Tool(id="RF-TOL-SPRINTER", category=Category.TOOL, brand="Synthetic", mpn="PRINTER", name="Synthetic enclosed printer (PA-CF capable)", subtype=ToolCategory.PRINTER, power_w=350, enclosed=True, materials=["PETG", "ASA", "PA-CF"]),
        Tool(id="RF-TOL-SSOLDER", category=Category.TOOL, brand="Synthetic", mpn="SOLDER", name="Synthetic solder 500 g", subtype=ToolCategory.CONSUMABLE, per="aircraft", unit="g"),
        Tool(id="RF-TOL-SSHRINK", category=Category.TOOL, brand="Synthetic", mpn="SHRINK", name="Synthetic heat-shrink assortment", subtype=ToolCategory.CONSUMABLE, per="aircraft", unit="m"),
        Tool(id="RF-TOL-SWIRE8", category=Category.TOOL, brand="Synthetic", mpn="WIRE8", name="Synthetic silicone wire 4-12 AWG (per metre)", subtype=ToolCategory.CONSUMABLE, per="aircraft", unit="m", awg_min=4, awg_max=12),
        Tool(id="RF-TOL-SWIRE14", category=Category.TOOL, brand="Synthetic", mpn="WIRE14", name="Synthetic silicone wire 14-24 AWG (per metre)", subtype=ToolCategory.CONSUMABLE, per="aircraft", unit="m", awg_min=14, awg_max=24),
        Tool(id="RF-TOL-SWIRE26", category=Category.TOOL, brand="Synthetic", mpn="WIRE26", name="Synthetic signal wire 26-28 AWG (per metre)", subtype=ToolCategory.CONSUMABLE, per="aircraft", unit="m", awg_min=26, awg_max=28),
        Tool(id="RF-TOL-SXT60", category=Category.TOOL, brand="Synthetic", mpn="XT60", name="Synthetic XT60 connector pairs", subtype=ToolCategory.CONSUMABLE, per="aircraft", unit="pairs", connector_types=["XT60"]),
        Tool(id="RF-TOL-SAS150", category=Category.TOOL, brand="Synthetic", mpn="AS150", name="Synthetic AS150 connector pair", subtype=ToolCategory.CONSUMABLE, per="aircraft", unit="pairs", connector_types=["AS150"]),
        Tool(id="RF-TOL-SLUG", category=Category.TOOL, brand="Synthetic", mpn="LUG", name="Synthetic copper lugs 8-10 AWG", subtype=ToolCategory.CONSUMABLE, per="aircraft", unit="pcs", awg_min=8, awg_max=10),
        Tool(id="RF-TOL-SZIP", category=Category.TOOL, brand="Synthetic", mpn="ZIP", name="Synthetic zip ties, pack of 100", subtype=ToolCategory.CONSUMABLE, per="aircraft", unit="pack of 100"),
        Tool(id="RF-TOL-SLOCK", category=Category.TOOL, brand="Synthetic", mpn="LOCK", name="Synthetic thread-lock, medium", subtype=ToolCategory.CONSUMABLE, per="aircraft", unit="tube"),
        Tool(id="RF-TOL-STAPE", category=Category.TOOL, brand="Synthetic", mpn="TAPE", name="Synthetic double-sided foam tape", subtype=ToolCategory.CONSUMABLE, per="aircraft", unit="roll"),
        Tool(id="RF-TOL-SFIL", category=Category.TOOL, brand="Synthetic", mpn="FIL", name="Synthetic PA-CF filament spool", subtype=ToolCategory.CONSUMABLE, per="aircraft", unit="spool", materials=["PA-CF"]),
    ]
    # an integrated 23-inch powertrain for the heavy end
    pt_motor = Motor(id="RF-MOT-SX6M", category=Category.MOTOR, brand="Synthetic", mpn="X6M", name="Synthetic X6-class motor", kv=130, rm_ohm=0.04, io_a=0.8, io_at_v=24,
                     max_current_a=45, cells_min=12, cells_max=14, shaft_mm=8, mount_patterns=["clamp"], prop_mount=PropMount.CLAMP, prop_min_in=23, prop_max_in=23, mass_g=560)
    rm, cp0_pt, _ = solve_motor(130, 44.4, 0.8, 0.115, 23.0, 10000, 45)
    pt_prop = PropModel(23.0, 8.8, 2, ct0=0.115, cp0=cp0_pt)
    pt_motor.rm_ohm = round(rm, 4)
    pt_motor.thrust_tables = [make_table(130, rm, 0.8, 44.4, pt_prop, "23x8.8x2")]
    pt_motor.provenance = all_prov(pt_motor)
    pt_esc = ESC(id="RF-ESC-SX6E", category=Category.ESC, brand="Synthetic", mpn="X6E", name="Synthetic X6-class ESC", channels=1, cont_current_a=60, burst_current_a=80, cells_min=12, cells_max=14, protocols=["PWM"], mass_g=0)
    pt_esc.provenance = all_prov(pt_esc)
    pt_prp = Propeller(id="RF-PRP-SX6P", category=Category.PROPELLER, brand="Synthetic", mpn="X6P", name="Synthetic 23x8.8 folding CF (clamp)", diameter_in=23, pitch_in=8.8, blades=2,
                       mass_g_each=70, mass_g=70, mount=PropMount.CLAMP, ct0=0.115, cp0=cp0_pt, units_per_pack=1)
    pt_prp.provenance = all_prov(pt_prp)
    out.append(Powertrain(id="RF-PWT-SX6", category=Category.POWERTRAIN, brand="Synthetic", mpn="X6", name="Synthetic X6-class integrated powertrain (motor + ESC + 23 in prop)",
                          motor=pt_motor, esc=pt_esc, prop=pt_prp, tube_diameter_mm=30, cells_min=12, cells_max=14, mass_g=900))
    # an integrated powertrain sold WITHOUT a propeller (ENG-063): the engine must pick a clamp-mount prop in its range
    x7_motor = Motor(id="RF-MOT-SX7M", category=Category.MOTOR, brand="Synthetic", mpn="X7M", name="Synthetic X7-class motor", kv=100, rm_ohm=0.03, io_a=0.9, io_at_v=24,
                     max_current_a=55, cells_min=12, cells_max=14, shaft_mm=8, mount_patterns=["clamp"], prop_mount=PropMount.CLAMP, prop_min_in=26, prop_max_in=28, mass_g=700)
    rm7, cp0_x7, _ = solve_motor(100, 44.4, 0.9, 0.112, 28.0, 9500, 55)  # deliberately less efficient than the 8012 so it never displaces the reference builds
    x7_prop_model = PropModel(28.0, 9.2, 2, ct0=0.112, cp0=cp0_x7)
    x7_motor.rm_ohm = round(rm7, 4)
    x7_motor.thrust_tables = [make_table(100, rm7, 0.9, 44.4, x7_prop_model, "28x9.2x2")]
    x7_motor.provenance = all_prov(x7_motor)
    x7_esc = ESC(id="RF-ESC-SX7E", category=Category.ESC, brand="Synthetic", mpn="X7E", name="Synthetic X7-class ESC", channels=1, cont_current_a=80, burst_current_a=100, cells_min=12, cells_max=14, protocols=["PWM"], mass_g=0)
    x7_esc.provenance = all_prov(x7_esc)
    out.append(Powertrain(id="RF-PWT-SX7", category=Category.POWERTRAIN, brand="Synthetic", mpn="X7", name="Synthetic X7-class integrated powertrain (motor + ESC, propeller sold separately)",
                          motor=x7_motor, esc=x7_esc, prop=None, tube_diameter_mm=35, cells_min=12, cells_max=14, mass_g=1050))
    clamp_prop = Propeller(id="RF-PRP-SX7P", category=Category.PROPELLER, brand="Synthetic", mpn="X7P", name="Synthetic 28x9.2 folding CF (clamp)", diameter_in=28, pitch_in=9.2, blades=2,
                           mass_g_each=95, mass_g=95, mount=PropMount.CLAMP, ct0=0.112, cp0=cp0_x7, units_per_pack=1)
    clamp_prop.provenance = all_prov(clamp_prop)
    out.append(clamp_prop)
    return out


PRICES = {  # synthetic USD unit prices
    "RF-TOL-SIRON60": 45, "RF-TOL-SIRON100": 120, "RF-TOL-SFUME": 40, "RF-TOL-SHOTAIR": 60, "RF-TOL-SESD": 25, "RF-TOL-SHEX": 30, "RF-TOL-SHAND": 35,
    "RF-TOL-SMETER": 40, "RF-TOL-SSMOKE6": 15, "RF-TOL-SSMOKE14": 35, "RF-TOL-SPSU30": 90, "RF-TOL-SPSU60": 260, "RF-TOL-SSCOPE": 150, "RF-TOL-SSTAND5": 350,
    "RF-TOL-SSTAND40": 1800, "RF-TOL-STACH": 25, "RF-TOL-SSCALE5": 30, "RF-TOL-SSCALE50": 60, "RF-TOL-SCHECK": 12, "RF-TOL-SBAG": 10, "RF-TOL-SBOX": 60,
    "RF-TOL-SEXT": 70, "RF-TOL-SCRIMP": 55, "RF-TOL-SBIN": 4, "RF-TOL-SSHELF": 120, "RF-TOL-SPRINTER": 900, "RF-TOL-SSOLDER": 0.06, "RF-TOL-SSHRINK": 3,
    "RF-TOL-SWIRE8": 2.5, "RF-TOL-SWIRE14": 1.0, "RF-TOL-SWIRE26": 0.4, "RF-TOL-SXT60": 1.6, "RF-TOL-SAS150": 12, "RF-TOL-SLUG": 0.8, "RF-TOL-SZIP": 6,
    "RF-TOL-SLOCK": 8, "RF-TOL-STAPE": 7, "RF-TOL-SFIL": 60,
    "RF-MOT-S1404": 14, "RF-MOT-S2306": 18, "RF-MOT-S2807": 24, "RF-MOT-S3115": 38, "RF-MOT-S4014": 60, "RF-MOT-S5008-340": 95,
    "RF-MOT-S6007-320": 120, "RF-MOT-S6007-160": 150, "RF-MOT-S7005-115": 210, "RF-MOT-S8012-100": 290, "RF-PWT-SX6": 420,
    "RF-PRP-S3025": 9, "RF-PRP-S5146": 12, "RF-PRP-S7040": 16, "RF-PRP-S1045": 14, "RF-PRP-S1550": 40, "RF-PRP-S1758": 55, "RF-PRP-S1861": 60,
    "RF-PRP-S2163": 85, "RF-PRP-S2472": 110, "RF-PRP-S2892": 150,
    "RF-FC-SF405": 45, "RF-FC-SH743": 75, "RF-FC-SPIX6C": 420, "RF-ESC-S35x4": 35, "RF-ESC-S50x4": 55, "RF-ESC-S65x4": 75, "RF-ESC-S40": 18,
    "RF-ESC-S60HV": 90, "RF-ESC-S80HV": 140, "RF-STK-SF405-50": 85, "RF-STK-SF405M-35": 70,
    "RF-FRM-S3": 40, "RF-FRM-S35": 45, "RF-FRM-S5": 45, "RF-FRM-S7": 70, "RF-FRM-S10": 120, "RF-FRM-S15Q": 260, "RF-FRM-S18H": 650, "RF-FRM-S22H": 900,
    "RF-FRM-S24H": 1200, "RF-FRM-S21Q": 700,
    "RF-BAT-S4S850": 18, "RF-BAT-S4S1500": 28, "RF-BAT-S6S1300": 30, "RF-BAT-S6S1550": 34, "RF-BAT-S6S4000LI": 60, "RF-BAT-S6S8000LI": 110,
    "RF-BAT-S6S10000": 140, "RF-BAT-S6S16000": 220, "RF-BAT-S12S10000": 330, "RF-BAT-S12S16000": 520, "RF-BAT-S12S22000": 700, "RF-BAT-S12S30000SS": 1100,
    "RF-RX-SELRS24": 15, "RF-RX-SELRS915": 25, "RF-VTX-SAN16": 30, "RF-VTX-SDIG": 230, "RF-CAM-SAN19": 25, "RF-CAM-SDIG": 0.01, "RF-CAM-SGSMIPI": 110,
    "RF-ANT-SMMCX": 12, "RF-FIB-S5": 420, "RF-FIB-S10": 750, "RF-FIB-S20": 1400, "RF-CMP-SORIN": 300, "RF-SEN-SRF": 40, "RF-SEN-SOF": 35, "RF-GPS-SM10": 30,
    "RF-REL-S5": 30, "RF-REL-S10": 60, "RF-PDB-S12S": 45, "RF-PDB-S6S": 20, "RF-RAD-SELRS": 180, "RF-RAD-SELRS24": 120, "RF-GOG-SAN": 300, "RF-GOG-SDIG": 500, "RF-GOG-SMON": 120,
    "RF-GC-SAI": 1500, "RF-MSC-SBRIDGE": 60, "RF-CHG-S6": 150, "RF-CHG-S14": 450, "RF-REG-S12V5": 20, "RF-ESC-S60x2HV": 150,
    "RF-PWT-SX7": 560, "RF-PRP-SX7P": 170,
}


from rotorforge_engine.schema.components import Tool, ToolCategory


def synthetic_catalogue() -> Catalogue:
    cat = Catalogue()
    cat.kind = "synthetic_fixture"
    cat.add_source(SRC)
    motors, props = build_motors()
    comps = motors + props + build_rest()
    for c in comps:
        if not c.provenance:
            c.provenance = all_prov(c)
        else:
            for k in c.spec_fields():
                c.provenance.setdefault(k, FieldProvenance(source_id=SRC.id, derivation=Derivation.STATED, retrieved_at=TODAY))
        # a stack's controller and ESC, a powertrain's motor, ESC and propeller: each sourced in its own right (CAT-049)
        for nested in (getattr(c, k, None) for k in ("fc", "esc", "motor", "prop") if isinstance(c, (Stack, Powertrain))):
            if nested is not None and not nested.provenance:
                nested.provenance = all_prov(nested)
        cat.add_component(c)
        price = PRICES.get(c.id)
        if price is not None:
            cat.add_listing(Listing(component_id=c.id, store="Synthetic US Store", url=f"https://example.invalid/us/{c.id}", price_usd=price,
                                    stock=50, ships_to_us=True, ships_from="US", rating=4.6, review_count=120, retrieved_at=TODAY))
            cat.add_listing(Listing(component_id=c.id, store="Synthetic CN Store", url=f"https://example.invalid/cn/{c.id}", price_usd=round(price * 0.75, 2),
                                    stock=500, ships_to_us=True, ships_from="CN", rating=4.4, review_count=800, retrieved_at=TODAY))
    cat.rebuild_summaries()
    return cat


if __name__ == "__main__":
    import json
    import sys

    cat = synthetic_catalogue()
    print(json.dumps(cat.stats(), indent=1))
    if len(sys.argv) > 1:
        cat.save_dir(sys.argv[1])
        print("saved to", sys.argv[1])
