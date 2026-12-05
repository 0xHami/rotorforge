"""Component spec records: one authoritative record per part.

Store listings are a separate layer (`listings.py`). Spec fields are plain typed
values so the physics code stays simple; `provenance` maps every spec field name to
its `FieldProvenance`. `is_sourced()` is the gate the engine applies before a part
may appear in a build.
"""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from .provenance import FieldProvenance, PublisherClass


class Category(str, Enum):
    MOTOR = "motor"
    PROPELLER = "propeller"
    POWERTRAIN = "powertrain"  # integrated motor + ESC (+ prop) unit
    ESC = "esc"
    FLIGHT_CONTROLLER = "flight_controller"
    STACK = "stack"  # FC + ESC sold as one unit
    FRAME = "frame"
    BATTERY = "battery"
    RECEIVER = "receiver"
    VTX = "vtx"
    CAMERA = "camera"
    ANTENNA = "antenna"
    FIBRE_KIT = "fibre_kit"
    COMPUTE = "compute"
    SENSOR = "sensor"
    GPS = "gps"
    RELEASE = "release"  # servo cargo release
    PDB = "pdb"
    REGULATOR = "regulator"  # stand-alone voltage regulator (BEC module) for loads the pack and FC rails cannot feed
    RADIO = "radio"  # handset (ground kit)
    GOGGLES = "goggles"  # or monitor (ground kit)
    GROUND_COMPUTER = "ground_computer"  # AI ground station (ground kit)
    CHARGER = "charger"  # fleet-shared
    MISC = "misc"
    TOOL = "tool"  # workshop equipment and consumables (11_WORKSHOP); chargers stay in CHARGER because builds carry them


class ToolCategory(str, Enum):
    SOLDERING = "soldering"
    REWORK = "rework"
    ESD = "esd"
    HAND_TOOLS = "hand_tools"
    MEASUREMENT = "measurement"  # multimeter, scope, tachometer, scale
    POWER_SUPPLY = "power_supply"
    BATTERY_SAFETY = "battery_safety"  # bags, boxes, extinguisher, smoke stopper, checker
    THRUST_STAND = "thrust_stand"
    CRIMPING = "crimping"
    STORAGE = "storage"
    CONSUMABLE = "consumable"  # solder, heat-shrink, wire by AWG, connectors, zip ties, thread-lock, filament
    PRINTER = "printer"


class Dims(BaseModel):
    """Bounding dimensions in mm (length, width, height)."""

    l_mm: float
    w_mm: float
    h_mm: float


class ThrustPoint(BaseModel):
    throttle_pct: float | None = None
    thrust_g: float
    current_a: float | None = None
    power_w: float | None = None
    rpm: float | None = None
    voltage_v: float | None = None
    efficiency_g_w: float | None = None


class ThrustTable(BaseModel):
    """A published or measured thrust table for one motor + prop + voltage."""

    voltage_v: float
    prop_diameter_in: float
    prop_pitch_in: float | None = None
    prop_blades: int = 2
    prop_name: str | None = None
    points: list[ThrustPoint]
    provenance: FieldProvenance

    @model_validator(mode="after")
    def _non_empty(self) -> ThrustTable:
        if not self.points:
            raise ValueError("thrust table needs at least one point")
        return self


class PropMount(str, Enum):
    SHAFT_5MM = "shaft_5mm"  # M5 nut on a 5 mm shaft
    SHAFT_1_5MM = "shaft_1.5mm"
    T_MOUNT = "t_mount"  # M2 screws, 1404-class
    M6_BOLT = "m6_bolt"  # folding-prop clamp bolts
    M8_BOLT = "m8_bolt"
    CLAMP = "clamp"  # integrated powertrain clamp


class ComponentBase(BaseModel):
    id: str = Field(..., pattern=r"^RF-[A-Z]+-[A-Za-z0-9-]+$")
    category: Category
    brand: str
    mpn: str
    name: str
    mass_g: float | None = None
    dims: Dims | None = None
    provenance: dict[str, FieldProvenance] = Field(default_factory=dict)
    # Reliability inputs that live on the spec record (listing-side inputs are aggregated
    # at load time from the listing layer).
    datasheet_url: str | None = None
    warranty_months: int | None = None
    independent_tests: int = 0  # number of professional-database tests covering this part
    source_conflict: bool = False  # two reliable sources disagree on a field
    notes: str | None = None
    # Identifiers for listing matching (docs/ACQUISITION.md). gtin is a published fact and carries
    # provenance like any spec field; sku_aliases are store part numbers learned by the matcher, not a spec.
    gtin: str | None = Field(None, description="GTIN / UPC / EAN as published by the manufacturer.")
    sku_aliases: list[str] = Field(default_factory=list, description="Store SKUs or alternative part numbers known to denote this part.")

    def spec_fields(self) -> dict[str, object]:
        """Non-null spec fields that must carry provenance."""
        skip = {
            "id", "category", "brand", "mpn", "name", "provenance", "datasheet_url",
            "warranty_months", "independent_tests", "source_conflict", "notes", "sku_aliases",
        }
        return {k: v for k, v in self.model_dump().items() if k not in skip and v is not None and v != [] and v != {}}

    def unsourced_fields(self, publisher_of: dict[str, PublisherClass]) -> list[str]:
        """Fields with no provenance, or provenance from a non-reliable publisher."""
        from .provenance import is_reliable

        bad: list[str] = []
        for k in self.spec_fields():
            p = self.provenance.get(k)
            if p is None:
                bad.append(k)
                continue
            pc = publisher_of.get(p.source_id)
            if pc is None or not is_reliable(pc):
                bad.append(k)
        return bad

    def required_fields(self) -> list[str]:
        """The fields this record must carry, sourced, before it may take part in a build (`required_for`)."""
        return required_for(self.category)

    def is_sourced(self, publisher_of: dict[str, PublisherClass]) -> bool:
        """Sourced = the record's minimum fields are present (each of `required_fields`, one of each `required_any_for` group) and
        every present field is reliably sourced."""
        present = self.spec_fields()
        for req in self.required_fields():
            if req not in present:
                return False
        if any(not any(f in present for f in group) for group in required_any_for(self.category)):
            return False
        return not self.unsourced_fields(publisher_of)


# Minimum fields a record must carry (sourced) before it may take part in a build.
REQUIRED_FIELDS: dict[Category, list[str]] = {
    Category.MOTOR: ["kv", "mass_g", "cells_min", "cells_max"],
    Category.PROPELLER: ["diameter_in", "pitch_in", "blades"],
    Category.POWERTRAIN: ["mass_g", "cells_min", "cells_max"],
    Category.ESC: ["cont_current_a", "channels", "mass_g"],
    Category.FLIGHT_CONTROLLER: ["mass_g"],
    Category.STACK: ["mass_g"],
    Category.FRAME: ["arms", "wheelbase_mm", "max_prop_in", "mass_g"],
    Category.BATTERY: ["chemistry", "cells", "capacity_mah", "mass_g"],
    Category.RECEIVER: ["protocol", "band_mhz", "mass_g"],
    Category.VTX: ["system", "mass_g"],
    Category.CAMERA: ["system", "mass_g"],
    Category.ANTENNA: ["connector", "mass_g"],
    Category.FIBRE_KIT: ["length_m", "spool_mass_g"],
    Category.COMPUTE: ["power_w_typ", "mass_g"],
    Category.SENSOR: ["kind", "mass_g"],
    Category.GPS: ["mass_g"],
    Category.RELEASE: ["rated_load_kg", "mass_g"],
    Category.PDB: ["cont_current_a", "cells_max", "mass_g"],
    Category.REGULATOR: ["input_v_min", "input_v_max", "output_v", "cont_current_a", "mass_g"],
    Category.RADIO: ["protocol"],
    Category.GOGGLES: ["protocol"],
    Category.GROUND_COMPUTER: ["power_w"],
    Category.CHARGER: ["cells_max"],
    Category.MISC: ["mass_g"],
    Category.TOOL: [],  # by subtype: TOOL_REQUIRED_FIELDS (Tool.is_sourced)
}


# Field groups of which a record must carry one (sourced) before it may take part in a build (ENG-146): a propeller states its mass
# per propeller (`mass_g_each`) or as listed (`mass_g`), and the mass table reads either; no part that flies counts a mass as zero.
REQUIRED_ANY_FIELDS: dict[Category, list[tuple[str, ...]]] = {
    Category.PROPELLER: [("mass_g_each", "mass_g")],
}


def required_any_for(category: Category) -> list[tuple[str, ...]]:
    """The field groups of `category` of which the sourced gate requires one each (`REQUIRED_ANY_FIELDS`)."""
    return list(REQUIRED_ANY_FIELDS.get(category, []))


def required_for(category: Category, closed_link: bool = False) -> list[str]:
    """The fields the sourced gate requires of a record of `category` (`REQUIRED_FIELDS`); a receiver or radio handset of a
    closed link (ENG-142) names its link in place of an open protocol and band."""
    base = list(REQUIRED_FIELDS.get(category, ["mass_g"]))
    if not closed_link or category not in (Category.RECEIVER, Category.RADIO):
        return base
    return ["closed_link"] + [f for f in base if f not in ("protocol", "band_mhz")]


class Motor(ComponentBase):
    category: Literal[Category.MOTOR] = Category.MOTOR
    kv: float
    rm_ohm: float | None = Field(None, description="Equivalent DC resistance used in V = E + I*Rm")
    io_a: float | None = Field(None, description="No-load current at io_at_v")
    io_at_v: float | None = None
    max_current_a: float | None = None
    max_power_w: float | None = None
    cells_min: int | None = None
    cells_max: int | None = None
    stator_dia_mm: float | None = None
    stator_len_mm: float | None = None
    shaft_mm: float | None = None
    mount_patterns: list[str] = Field(default_factory=list, description='e.g. ["16x16", "19x19"]')
    mount_screw: str | None = Field(None, description="M2 / M3 / M4")
    prop_mount: PropMount | None = None
    prop_min_in: float | None = None
    prop_max_in: float | None = None
    max_altitude_m: float | None = None
    thrust_tables: list[ThrustTable] = Field(default_factory=list)

    def unsourced_fields(self, publisher_of: dict[str, PublisherClass]) -> list[str]:
        """The motor's fields as on every record; each thrust table by its own provenance ('thrust_tables[1]'), so no entry on the
        motor stands for a table another document published (CAT-049)."""
        from .provenance import is_reliable

        bad = [f for f in super().unsourced_fields(publisher_of) if f != "thrust_tables"]
        for i, t in enumerate(self.thrust_tables):
            pc = publisher_of.get(t.provenance.source_id)
            if pc is None or not is_reliable(pc):
                bad.append(f"thrust_tables[{i}]")
        return bad


class Propeller(ComponentBase):
    category: Literal[Category.PROPELLER] = Category.PROPELLER
    diameter_in: float
    pitch_in: float
    blades: int = 2
    mass_g_each: float | None = None
    mount: PropMount | None = None
    bore_mm: float | None = None
    material: str | None = None
    # Static aerodynamic coefficients (SI, n in rev/s): T = ct0*rho*n^2*D^4, P = cp0*rho*n^3*D^5.
    ct0: float | None = None
    cp0: float | None = None
    # Optional advance-ratio curves (e.g. from APC PER3 files): parallel lists.
    j_curve: list[float] | None = None
    ct_curve: list[float] | None = None
    cp_curve: list[float] | None = None
    units_per_pack: int | None = None  # propellers per pack as the page states it; None when it states none (the parts list counts propellers)


class Battery(ComponentBase):
    category: Literal[Category.BATTERY] = Category.BATTERY
    chemistry: Literal["lipo", "lihv", "liion", "semisolid", "life"]
    cells: int
    capacity_mah: float
    c_rating_cont: float | None = None
    c_rating_burst: float | None = None
    ir_mohm_per_cell: float | None = None
    v_nom_per_cell: float | None = None
    v_max_per_cell: float | None = None
    v_min_per_cell: float | None = None
    connector: str | None = None  # XT30 / XT60 / XT90 / AS150 / XT150 / EC5 ...
    cycle_life: int | None = None
    hazmat_class: str | None = None  # UN3480
    max_altitude_m: float | None = None


class BECOutput(BaseModel):
    voltage_v: float
    current_a: float


class ESC(ComponentBase):
    category: Literal[Category.ESC] = Category.ESC
    channels: int | None = Field(None, description="The motors the ESC drives, as its page counts them ('Continuous Current: 60A * 4' on a 4-in-1 "
                                                    "board); None when the page states no count, never assumed. REQUIRED_FIELDS asks it, so an ESC "
                                                    "without a stated count is held, and a stack's ESC without one makes the channel proof UNVERIFIED.")
    cont_current_a: float  # per channel
    burst_current_a: float | None = None
    cells_min: int | None = None
    cells_max: int | None = None
    input_v_min: float | None = Field(None, description="Lowest supply voltage the page states, volts ('Support Voltage(12S): 18-50.4V' is 18).")
    input_v_max: float | None = Field(None, description="Highest supply voltage the page states, volts. The pack's voltage from empty to full "
                                                        "charge must lie inside a stated window ('Pack voltage to ESC').")
    protocols: list[str] = Field(default_factory=list)  # DShot600, PWM, OneShot ...
    firmware: str | None = None  # BLHeli_32, AM32, proprietary
    bec: list[BECOutput] = Field(default_factory=list)
    mount_mm: str | None = None  # "30.5x30.5", "20x20", None for standalone
    telemetry: bool | None = None
    input_connector: str | None = None
    resistance_ohm: float | None = Field(None, description="Series resistance of one channel (switches and traces), ohms, as the manufacturer states it; "
                                                           "the ESC's loss is I^2 R at the motor current (PHY-012). Absent: the policy's class table.")


class FlightController(ComponentBase):
    category: Literal[Category.FLIGHT_CONTROLLER] = Category.FLIGHT_CONTROLLER
    mount_mm: str | None = None
    mcu: str | None = None
    imus: list[str] = Field(default_factory=list)
    uarts: int | None = None
    motor_outputs: int | None = None
    motor_pins: list[str] = Field(default_factory=list, description="Motor output pins in Betaflight resource order, from the unified target config (CAT-016), e.g. ['B00', 'B01']; used for the resource mapping in the generated CLI (OUT-022).")
    firmware_support: list[str] = Field(default_factory=list)  # betaflight, inav, ardupilot, px4
    offboard_capable: bool | None = None  # accepts MAVLink position/velocity commands
    cells_min: int | None = None
    cells_max: int | None = None
    bec: list[BECOutput] = Field(default_factory=list)
    has_baro: bool | None = None
    has_osd: bool | None = None
    has_blackbox: bool | None = None
    can_ports: int | None = None
    power_w: float | None = None


class Powertrain(ComponentBase):
    """Integrated motor + ESC (+ prop) unit, e.g. Hobbywing X-series."""

    category: Literal[Category.POWERTRAIN] = Category.POWERTRAIN
    motor: Motor
    esc: ESC
    prop: Propeller | None = None
    tube_diameter_mm: float | None = None  # arm tube clamp size
    cells_min: int | None = None
    cells_max: int | None = None

    def unsourced_fields(self, publisher_of: dict[str, PublisherClass]) -> list[str]:
        """The unit's own fields as on every record; its motor, ESC and propeller field by field from their own provenance
        ('motor.kv'), so no entry on the unit stands for a nested record's fields (CAT-049)."""
        bad = [f for f in super().unsourced_fields(publisher_of) if f not in ("motor", "esc", "prop")]
        for role, part in (("motor", self.motor), ("esc", self.esc), ("prop", self.prop)):
            if part is not None:
                bad += [f"{role}.{f}" for f in part.unsourced_fields(publisher_of)]
        return bad


class Frame(ComponentBase):
    category: Literal[Category.FRAME] = Category.FRAME
    arms: int  # 4 or 6
    wheelbase_mm: float
    max_prop_in: float
    material: str | None = None
    arm_thickness_mm: float | None = None
    arm_tube_diameter_mm: float | None = None
    motor_mount_patterns: list[str] = Field(default_factory=list)
    stack_mounts: list[str] = Field(default_factory=list)
    camera_width_mm: float | None = None
    battery_bay: Dims | None = None
    payload_bay: Dims | None = None  # space under the frame for cargo (ENG-042)
    landing_gear_height_mm: float | None = None  # ground clearance under the frame plate (ENG-042)
    max_takeoff_mass_g: float | None = None
    payload_rails: bool | None = None
    folding: bool | None = None
    folded_dims: Dims | None = None  # transport footprint when folded (ENG-043)


class Receiver(ComponentBase):
    category: Literal[Category.RECEIVER] = Category.RECEIVER
    protocol: str  # ELRS, CRSF (TBS), SBUS ...
    band_mhz: float  # 2400 or 915
    output_protocol: str | None = None  # CRSF / SBUS
    antenna: str | None = None
    power_w: float | None = None
    # link range (PHY-014): the maker's own figures, absent until published
    sensitivity_dbm: float | None = Field(None, description="Receive sensitivity the manufacturer prints, dBm.")
    sensitivity_mode: str | None = Field(None, description="The packet rate or mode the sensitivity is quoted at, as printed.")
    antenna_gain_dbi: float | None = Field(None, description="Gain of the receiver's own antenna, dBi.")
    max_range_km: float | None = Field(None, description="Maximum range the manufacturer states for the link, km.")


CLOSED_LINK_DOC = ("The closed digital link the part belongs to, named by the maker's own pairing statement (the air unit and the handset the "
                   "maker says pair), as '<brand> <link>'; a part of a closed link pairs only with a part of the same closed link (ENG-142).")


class AirUnit(ComponentBase):
    """The air end of a closed digital link (ENG-142): a receiver whose handset is the one its maker pairs it with (SIYI's HM30
    air unit with the MK32, CubePilot's Herelink air unit with its controller), not one that speaks an open protocol. A record of
    the receiver category that names a `closed_link` is parsed as this model; it needs no open protocol or band, and its video
    input (`video_in`), when the maker prints one, makes it the build's video transmitter too: the link carries control and video."""

    category: Literal[Category.RECEIVER] = Category.RECEIVER
    closed_link: str = Field(..., description=CLOSED_LINK_DOC)
    protocol: str | None = Field(None, description="The link's name when the maker gives one as a protocol; pairing reads the closed link.")
    band_mhz: float | None = Field(None, description="The RF band the maker prints for the link, MHz, when it prints one.")
    output_protocol: str | None = None  # the RC output to the flight controller (SBUS ...)
    antenna: str | None = None
    power_w: float | None = None
    sensitivity_dbm: float | None = Field(None, description="Receive sensitivity the manufacturer prints, dBm.")
    sensitivity_mode: str | None = Field(None, description="The mode the sensitivity is quoted at, as printed.")
    antenna_gain_dbi: float | None = Field(None, description="Gain of the air unit's own antenna, dBi.")
    max_range_km: float | None = Field(None, description="Maximum range the manufacturer states for the link, km; it governs the link proof when no budget figures are printed.")
    video_in: list[str] = Field(default_factory=list, description="The camera video inputs the air unit takes, by interface (Ethernet, HDMI), as the maker prints them.")

    def required_fields(self) -> list[str]:
        return required_for(Category.RECEIVER, closed_link=True)


class VTX(ComponentBase):
    category: Literal[Category.VTX] = Category.VTX
    system: Literal["analog", "dji", "walksnail", "hdzero"]
    band_mhz: float = 5800
    power_mw_max: float | None = None  # the highest RF output power level printed, mW
    antenna_connector: str | None = None  # MMCX, u.FL, SMA
    cells_max: int | None = None  # direct pack voltage limit; None = needs regulated supply
    input_v_min: float | None = None
    input_v_max: float | None = None
    power_w: float | None = None
    camera_interface: str | None = None  # CVBS, digital-unit camera
    # link range (PHY-014)
    antenna_gain_dbi: float | None = Field(None, description="Gain of the antenna the unit carries or ships with, dBi; a separate antenna component's gain takes its place.")
    max_range_km: float | None = Field(None, description="Maximum range the manufacturer states for the video link, km.")


INTEGRATED_ROLES = ("receiver", "vtx")  # the parts a stack or AIO board may carry on itself (ENG-140)


class Stack(ComponentBase):
    """Flight controller + ESC sold together; an AIO board is one too. A board whose maker's page states a receiver or a video
    transmitter on it carries that part as `receiver` or `vtx` (ENG-140): a record of the receiver or VTX schema with its own id,
    name and field provenance, like `fc` and `esc`. Its mass is in the stack's."""

    category: Literal[Category.STACK] = Category.STACK
    fc: FlightController
    esc: ESC
    receiver: Receiver | None = Field(None, description="The receiver built into the board, with its protocol and band as the receiver schema names them, when the maker's page states one (ENG-140).")
    vtx: VTX | None = Field(None, description="The video transmitter built into the board, with its video system and power as the VTX schema names them, when the maker's page states one (ENG-140).")

    def integrated(self) -> dict[str, ComponentBase]:
        """The receiver and video transmitter the board carries, by role ('receiver', 'vtx'); empty for a plain stack."""
        return {role: part for role in INTEGRATED_ROLES if (part := getattr(self, role)) is not None}

    def unsourced_fields(self, publisher_of: dict[str, PublisherClass]) -> list[str]:
        """The stack's own fields as on every record; its flight controller, its ESC and an integrated receiver or VTX field by field
        from their own provenance ('fc.uarts', 'receiver.protocol'), so a part on the board is sourced the way a separate one is and
        no entry on the stack stands for a nested record's fields (CAT-049)."""
        bad = [f for f in super().unsourced_fields(publisher_of) if f not in INTEGRATED_ROLES and f not in ("fc", "esc")]
        for role, part in (("fc", self.fc), ("esc", self.esc), *self.integrated().items()):
            bad += [f"{role}.{f}" for f in part.unsourced_fields(publisher_of)]
        return bad


class Camera(ComponentBase):
    category: Literal[Category.CAMERA] = Category.CAMERA
    system: Literal["analog", "dji", "walksnail", "hdzero", "mipi", "usb", "ethernet"]
    body_width_mm: float | None = None
    shutter: Literal["global", "rolling"] | None = None
    resolution: str | None = None
    power_w: float | None = None
    interface: str | None = None


class Antenna(ComponentBase):
    category: Literal[Category.ANTENNA] = Category.ANTENNA
    connector: str
    band_mhz: float
    polarisation: str | None = None
    gain_dbi: float | None = Field(None, description="Gain the manufacturer prints, dBi (link range, PHY-014).")


class FibreKit(ComponentBase):
    category: Literal[Category.FIBRE_KIT] = Category.FIBRE_KIT
    length_m: float
    spool_mass_g: float  # airborne spool incl. canister
    airborne_unit_mass_g: float | None = None
    fibre_g_per_m: float | None = None  # the fibre's mass per metre as the kit's maker states it: the rate it pays out at
    fibre_diameter_mm: float | None = None  # the fibre's printed diameter; a mass per metre only through a sourced density (PHY-018)
    video_in: list[str] = Field(default_factory=list)  # CVBS, HDMI, IP
    control_out: list[str] = Field(default_factory=list)  # SBUS, CRSF, PPM
    input_v_min: float | None = None
    input_v_max: float | None = None
    airborne_power_w: float | None = None
    ground_video_out: list[str] = Field(default_factory=list)
    ground_control_in: list[str] = Field(default_factory=list)
    ground_unit_mass_g: float | None = None


class Compute(ComponentBase):
    category: Literal[Category.COMPUTE] = Category.COMPUTE
    model: str | None = None
    tops: float | None = None
    ram_gb: float | None = None
    power_w_typ: float
    power_w_max: float | None = None
    input_v_min: float | None = None
    input_v_max: float | None = None
    csi_ports: int | None = None
    usb_ports: int | None = None
    uarts: int | None = None


class Sensor(ComponentBase):
    category: Literal[Category.SENSOR] = Category.SENSOR
    kind: Literal["rangefinder", "optical_flow", "depth_camera", "compass", "airspeed", "other"]
    interface: str | None = None  # UART, I2C, CAN, USB
    range_m: float | None = None
    power_w: float | None = None


class GPS(ComponentBase):
    category: Literal[Category.GPS] = Category.GPS
    constellations: list[str] = Field(default_factory=list)
    has_compass: bool | None = None
    interface: str | None = None
    power_w: float | None = None


class Release(ComponentBase):
    category: Literal[Category.RELEASE] = Category.RELEASE
    rated_load_kg: float
    stall_current_a: float | None = None
    voltage_v: float | None = None


class PDB(ComponentBase):
    category: Literal[Category.PDB] = Category.PDB
    cont_current_a: float
    cells_max: int
    bec: list[BECOutput] = Field(default_factory=list)


class Regulator(ComponentBase):
    """Stand-alone voltage regulator: feeds a load whose input range the pack and the FC/ESC/PDB rails cannot cover."""

    category: Literal[Category.REGULATOR] = Category.REGULATOR
    input_v_min: float
    input_v_max: float
    output_v: float
    cont_current_a: float
    adjustable_output: bool | None = None


class GroundItem(ComponentBase):
    """Radio handset, goggles/monitor, ground computer, charger, misc: ground kit and fleet gear."""

    category: Literal[
        Category.RADIO, Category.GOGGLES, Category.GROUND_COMPUTER, Category.CHARGER, Category.MISC
    ]
    protocol: str | None = None  # radio: ELRS/CRSF; goggles: analog/dji/...
    cells_max: int | None = None  # charger
    power_w: float | None = None
    channels: int | None = None
    kind: str | None = None  # misc subtype, e.g. "input_bridge" (USB -> SBUS/CRSF for the AI ground station)
    bands_mhz: list[float] = Field(default_factory=list)  # radio handset: RF bands it transmits on (2400, 915 ...)
    video_systems: list[str] = Field(default_factory=list)  # goggles / monitor: video inputs it displays (analog, dji, hdzero, walksnail, hdmi)
    connectors: list[str] = Field(default_factory=list)  # charger: pack connectors it accepts (XT60, XT90, AS150 ...)
    # link range (PHY-014): radio handset transmit side, goggles / monitor receive side; the maker's own figures
    power_mw_max: float | None = Field(None, description="Radio handset: the highest RF output power level the manufacturer prints, mW.")
    sensitivity_dbm: float | None = Field(None, description="Goggles / monitor: receive sensitivity the manufacturer prints, dBm.")
    sensitivity_mode: str | None = Field(None, description="Goggles / monitor: the mode the sensitivity is quoted at, as printed.")
    antenna_gain_dbi: float | None = Field(None, description="Gain of the antenna the handset, goggles or monitor carries or ships with, dBi.")
    max_range_km: float | None = Field(None, description="Maximum range the manufacturer states for the link, km.")
    closed_link: str | None = Field(None, description="Radio handset of a closed digital link: " + CLOSED_LINK_DOC)
    screen_in: float | None = Field(None, description="Radio handset: the diagonal of its own screen, inches, as the maker prints it ('Monitor Size: 7-inch', "
                                                       "'Screen: 5.46 inch'); the display a closed link's handset shows the link's video on (ENG-142).")

    def required_fields(self) -> list[str]:
        """A handset of a closed link names its link in place of an open protocol (ENG-142)."""
        return required_for(self.category, closed_link=bool(self.closed_link))


class Tool(ComponentBase):
    """Workshop equipment or a consumable (11_WORKSHOP). `subtype`, `per`, `priority`, `rules` and `unit` are workshop policy, not
    published specs, so they need no provenance; the specs that matter for a rule (iron wattage, supply voltage and current,
    stand rating, scale capacity, smoke-stopper cells) do, and the subtype says which are required for the sourced gate."""

    category: Literal[Category.TOOL] = Category.TOOL
    subtype: ToolCategory
    per: Literal["technician", "bench", "shop", "aircraft"] = "shop"
    priority: Literal["must", "nice"] = "must"
    rules: list[str] = Field(default_factory=list, description="The workshop rules this tool satisfies, by name (outputs/workshop.py).")
    unit: str | None = Field(None, description="Consumables: the unit the quantity counts (m, pcs, g, spool).")
    power_w: float | None = None  # soldering station, hot air, printer
    voltage_max_v: float | None = None  # bench supply
    current_max_a: float | None = None  # bench supply
    cells_max: int | None = None  # smoke stopper, battery checker
    thrust_rating_g: float | None = None  # thrust stand
    capacity_g: float | None = None  # scale
    resolution_g: float | None = None  # scale
    awg_min: int | None = None  # crimper / stripper range: thickest wire (smallest AWG number)
    awg_max: int | None = None  # thinnest wire
    connector_types: list[str] = Field(default_factory=list)  # crimper dies, connector packs
    materials: list[str] = Field(default_factory=list)  # printer: PETG, ASA, PA-CF
    enclosed: bool | None = None  # printer

    def spec_fields(self) -> dict[str, object]:
        skip = {"subtype", "per", "priority", "rules", "unit"}
        return {k: v for k, v in super().spec_fields().items() if k not in skip}

    def is_sourced(self, publisher_of: dict[str, PublisherClass]) -> bool:
        present = self.spec_fields()
        for req in TOOL_REQUIRED_FIELDS.get(self.subtype, []):
            if req not in present:
                return False
        return not self.unsourced_fields(publisher_of)


# Specs a tool must carry, by subtype, before a workshop rule may rely on it (WSH-002).
TOOL_REQUIRED_FIELDS: dict[ToolCategory, list[str]] = {
    ToolCategory.SOLDERING: ["power_w"],
    ToolCategory.POWER_SUPPLY: ["voltage_max_v", "current_max_a"],
    ToolCategory.THRUST_STAND: ["thrust_rating_g"],
    ToolCategory.PRINTER: ["materials"],
}


Component = (
    Motor | Propeller | Powertrain | ESC | FlightController | Stack | Frame | Battery
    | Receiver | AirUnit | VTX | Camera | Antenna | FibreKit | Compute | Sensor | GPS | Release | PDB
    | Regulator | GroundItem | Tool
)
RECEIVER_MODELS = (Receiver, AirUnit)  # the receiver category's two shapes: an open protocol, or the air end of a closed link (ENG-142)

CATEGORY_MODEL: dict[Category, type[ComponentBase]] = {
    Category.MOTOR: Motor,
    Category.PROPELLER: Propeller,
    Category.POWERTRAIN: Powertrain,
    Category.ESC: ESC,
    Category.FLIGHT_CONTROLLER: FlightController,
    Category.STACK: Stack,
    Category.FRAME: Frame,
    Category.BATTERY: Battery,
    Category.RECEIVER: Receiver,
    Category.VTX: VTX,
    Category.CAMERA: Camera,
    Category.ANTENNA: Antenna,
    Category.FIBRE_KIT: FibreKit,
    Category.COMPUTE: Compute,
    Category.SENSOR: Sensor,
    Category.GPS: GPS,
    Category.RELEASE: Release,
    Category.PDB: PDB,
    Category.REGULATOR: Regulator,
    Category.RADIO: GroundItem,
    Category.GOGGLES: GroundItem,
    Category.GROUND_COMPUTER: GroundItem,
    Category.CHARGER: GroundItem,
    Category.MISC: GroundItem,
    Category.TOOL: Tool,
}


def parse_component(data: dict) -> ComponentBase:
    """The record as its category's model; a receiver that names a closed link is the closed link's air unit (`AirUnit`)."""
    cat = Category(data["category"])
    if cat == Category.RECEIVER and data.get("closed_link"):
        return AirUnit.model_validate(data)
    return CATEGORY_MODEL[cat].model_validate(data)


def closed_link_of(c: object) -> str | None:
    """The closed link a part belongs to (ENG-142), case and spacing aside so two records of one link compare equal; None for
    a part of an open protocol."""
    name = getattr(c, "closed_link", None)
    return " ".join(name.split()).casefold() if isinstance(name, str) and name.strip() else None


def camera_output(cam: Camera) -> str:
    """The video a camera gives a transmitter or a link: CVBS for an analog camera, else its interface or, without one, its system."""
    return {"analog": "CVBS"}.get(cam.system, cam.interface or cam.system)


def takes_camera(video_in: list[str], cam: Camera) -> bool:
    """A video input list (a fibre kit's, an air unit's) takes this camera: its output (`camera_output`) is one of the inputs,
    case, spaces and hyphens aside."""
    def key(s: str) -> str:
        return s.lower().replace(" ", "").replace("-", "")
    return key(camera_output(cam)) in {key(v) for v in video_in}
