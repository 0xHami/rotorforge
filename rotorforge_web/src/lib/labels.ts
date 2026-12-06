// User-facing labels for machine values (docs/SERVICE.md: sentence case, professional wording, no engine identifiers on the
// pages). A value with no entry in a table below is turned into words by `humanize`, so a newer engine's key still reads.

const CATALOGUE_KINDS: Record<string, string> = {
  sourced: "Sourced catalogue",
  synthetic_fixture: "Synthetic test catalogue",
  injected: "Injected catalogue",
};

export function catalogueKindLabel(kind: string | null | undefined): string {
  if (!kind) return "Catalogue";
  return CATALOGUE_KINDS[kind] ?? humanize(kind);
}

/** First letter upper-cased, the rest untouched (identifiers and units keep their spelling). */
export function sentence(text: string | null | undefined): string {
  if (!text) return "";
  return text.charAt(0).toUpperCase() + text.slice(1);
}

// words an identifier spells in lower case that read in capitals or another form
const WORDS: Record<string, string> = {
  esc: "ESC", escs: "ESCs", bec: "BEC", fc: "FC", gps: "GPS", vtx: "VTX", rx: "RX", pdb: "PDB", cg: "CG", usb: "USB", uart: "UART",
  uarts: "UARTs", twr: "thrust-to-weight", db: "(dB)", ms: "(m/s)", kv: "KV", mah: "(mAh)", rpm: "rpm", fpv: "FPV", ai: "AI", rf: "RF",
  auw: "all-up mass", cd: "Cd", pct: "(%)", kmh: "(km/h)", w: "(W)", min: "min", max: "max", mm: "(mm)", kg: "(kg)", c: "C",
  km: "(km)", g: "(g)", usd: "(USD)", a: "(A)", v: "(V)", ohm: "(ohm)", in: "(in)", m: "(m)", mhz: "(MHz)", dia: "diameter", len: "length", mw: "(mW)", dbi: "(dBi)", dbm: "(dBm)", ip: "IP", id: "ID", mpn: "part number",
};

/** An identifier in words: 'flight_controller' -> 'Flight controller', 'esc_headroom' -> 'ESC headroom', 'link_fade_margin_db' ->
 *  'Link fade margin (dB)'. */
export function humanize(id: string | null | undefined): string {
  if (!id) return "";
  const words = id.split(/[_\s]+/).filter(Boolean).map((w) => WORDS[w.toLowerCase()] ?? w.toLowerCase());
  return sentence(words.join(" "));
}

const ROLES: Record<string, string> = {
  frame: "Frame", motor: "Motor", esc: "ESC", flight_controller: "Flight controller", stack: "Stack", propeller: "Propeller",
  battery: "Battery", powertrain: "Powertrain", fibre_kit: "Fibre-optic kit", camera: "Camera", receiver: "Receiver", vtx: "Video transmitter",
  antenna: "Antenna", gps: "GPS", compute: "Onboard computer", sensor: "Sensor", release: "Cargo release", pdb: "Power distribution board",
  regulator: "Regulator", radio: "Radio handset", goggles: "Goggles", monitor: "Monitor", ground_computer: "Ground computer",
  input_bridge: "Input bridge", charger: "Charger", rangefinder: "Rangefinder", optical_flow: "Optical-flow sensor", downward_camera: "Downward camera",
  forward_camera: "Forward camera", misc: "Other",
};

/** A part's role as the page names it ('flight_controller' -> 'Flight controller'). */
export function roleLabel(role: string | null | undefined): string {
  if (!role) return "";
  return ROLES[role] ?? humanize(role);
}

const CHECKS: Record<string, string> = {
  thrust_to_weight: "Thrust-to-weight", cruise_authority: "Cruise authority", range: "Range", endurance: "Endurance", climb: "Climb rate",
  motor_thermal: "Motor heat at hover", throttle_headroom: "Throttle headroom at hover", pack_fraction: "Battery share of the mass",
  pack_power: "Pack power", motor_out: "Motor-out survival", budget: "Budget", sub_250g: "Under 250 g", max_dimension: "Largest dimension",
  link_range: "Radio link range", confidence: "Confidence", frame_rating: "Frame rating", payload_and_range: "Payload and range",
  payload: "Payload", catalogue: "Catalogue", altitude_rating: "Altitude rating",
  tether_power: "Hover power on the tether", tether_reserve: "Reserve on the pack",
};

/** A requirement check or refusal constraint by its label ('thrust_to_weight' -> 'Thrust-to-weight'). */
export function checkLabel(check: string | null | undefined): string {
  if (!check) return "";
  if (check.startsWith("compatibility: ")) return sentence(check.slice("compatibility: ".length));
  return CHECKS[check] ?? humanize(check);
}

const MARGINS: Record<string, string> = {
  battery_c_margin: "Battery C-rating margin", bec_headroom: "BEC headroom", confidence_flag_below: "Flag a confidence below",
  confidence_refuse_below: "Refuse a confidence below", connector_cont_margin: "Connector continuous-current margin", pdb_cont_margin: "PDB continuous-current margin", esc_headroom: "ESC current headroom",
  hover_current_fraction_max: "Hover current, share of the motor rating", link_fade_margin_db: "Radio link fade margin (dB)",
  max_duty_hover: "Throttle duty at hover, at most", max_pack_mass_fraction: "Battery share of the mass, at most", min_climb_rate_ms: "Climb rate, at least (m/s)",
  min_twr_calm: "Thrust-to-weight in calm air", min_twr_moderate: "Thrust-to-weight in moderate wind", min_twr_strong: "Thrust-to-weight in strong wind",
  thrust_derate: "Thrust derate", tip_clearance_fraction: "Propeller tip clearance (share of diameter)", reserve_pct: "Reserve at landing (%)",
  connector_peak_factor: "Connector peak-current factor", tip_clearance_min_mm: "Propeller tip clearance, at least (mm)",
  headwind_fraction_one_way: "Headwind share of the wind, one way", headwind_fraction_round_trip: "Headwind share of the wind, round trip",
  wind_ms_calm: "Calm wind speed (m/s)", wind_ms_moderate: "Moderate wind speed (m/s)", wind_ms_strong: "Strong wind speed (m/s)",
  ceiling_twr: "Thrust-to-weight that sets the ceiling", twr_at_voltage: "Pack voltage the thrust-to-weight is read at",
  min_twr_transit: "Thrust-to-weight for a transit mission", min_cruise_authority: "Cruise authority, at least",
  hover_share_threshold: "Hover share below which a mission is transit", gust_factor: "Gust factor on the wind speed",
  single_flight_reserve_pct: "Reserve at landing, single flight (%)", esc_headroom_single_flight: "ESC current headroom, single flight",
  max_tip_mach: "Propeller tip Mach, at most", cg_envelope_fraction: "Centre-of-gravity envelope (share of the wheelbase)",
  motor_out_twr: "Thrust-to-weight with one motor out",
  tether_power_fraction: "Share of the tether's power the hover may draw", tether_reserve_min: "Reserve on the pack of a tethered aircraft (min)",
};

/** A margin or policy key by its label ('esc_headroom' -> 'ESC current headroom'). */
export function marginLabel(key: string | null | undefined): string {
  if (!key) return "";
  return MARGINS[key] ?? humanize(key);
}

const PROOF_STATES: Record<string, string> = { ok: "OK", fail: "Fail", warn: "Warning", unverified: "Unverified" };

/** A compatibility proof's state as the page writes it ('unverified' -> 'Unverified'; 'ok' stays 'OK'). */
export function proofStateLabel(state: string | null | undefined): string {
  if (!state) return "";
  return PROOF_STATES[state] ?? humanize(state);
}

const CONTROL_SYSTEMS: Record<string, string> = {
  radio_fpv: "Radio FPV", gps_autopilot: "GPS autopilot, radio link", fibre_human: "Fibre-optic, human pilot", fibre_ai_ground: "Fibre-optic, AI ground station",
  autonomous_onboard: "Autonomous, onboard computer",
};

/** A control system by its label ('fibre_human' -> 'Fibre-optic, human pilot'). */
export function controlSystemLabel(cs: string | null | undefined): string {
  if (!cs) return "";
  return CONTROL_SYSTEMS[cs] ?? humanize(cs);
}

// acronyms and product words an engine phrase writes in lower case ('battery to esc', '8S lihv', 'Ardupilot')
const ACRONYMS: Array<[RegExp, string]> = [
  [/\bescs\b/gi, "ESCs"], [/\besc\b/gi, "ESC"], [/\blihv\b/gi, "LiHV"], [/\blipo\b/gi, "LiPo"], [/\bli-?ion\b/gi, "Li-ion"], [/\bgps\b/g, "GPS"],
  [/\bvtx\b/g, "VTX"], [/\bbec\b/g, "BEC"], [/\buarts\b/g, "UARTs"], [/\buart\b/g, "UART"], [/\belrs\b/g, "ELRS"], [/\bcvbs\b/gi, "CVBS"],
  [/\bardupilot\b/gi, "ArduPilot"], [/\bbetaflight\b/gi, "Betaflight"], [/\binav\b/gi, "INAV"], [/\bpx4\b/gi, "PX4"],
];

// catalogue fields an engine phrase names by their identifier ('radio power_mw_max (Jumper T14)'), in words; any other identifier is
// written with spaces for its underscores
const FIELDS: Record<string, string> = {
  power_mw_max: "transmit power", antenna_gain_dbi: "antenna gain", sensitivity_dbm: "sensitivity", band_mhz: "band", mass_g: "mass",
  mass_g_each: "mass of one propeller", cont_current_a: "continuous current", burst_current_a: "burst current", max_current_a: "maximum current",
  cells_min: "lowest cell count", cells_max: "highest cell count", mount_mm: "mounting pattern", mount_patterns: "mounting pattern",
  max_prop_in: "largest propeller", diameter_in: "diameter", pitch_in: "pitch", capacity_mah: "capacity", c_rating_cont: "continuous C rating",
  c_rating_burst: "burst C rating", internal_resistance_mohm: "internal resistance", spool_mass_g: "spool mass", length_m: "length",
  video_in: "video input", control_out: "control output", input_v_min: "lowest input voltage", input_v_max: "highest input voltage",
  motor_outputs: "motor outputs", rated_load_kg: "rated load", wheelbase_mm: "wheelbase", power_w: "power", power_w_typ: "typical power",
  fibre_g_per_m: "fibre mass per metre", fibre_diameter_mm: "fibre diameter", fibre_density_g_cm3: "fibre density",
  equipment_kg: "mission equipment mass", equipment_w: "mission equipment power",
  tether_m: "tether length", tether_g_per_m: "tether mass per metre", tether_power_w: "tether power",
  thrust_to_weight: "thrust-to-weight",
};
// an identifier inside a phrase: lower-case words joined by underscores, not part of a path, a URL or a file name
const IDENTIFIER = /(?<![\w/.:-])[a-z][a-z0-9]*(?:_[a-z0-9]+)+(?![\w/.-])/g;

/** An engine phrase's identifiers in words: a known field by its name ('power_mw_max' -> 'transmit power'), any other with spaces. */
export function fieldWords(text: string): string {
  return text.replace(IDENTIFIER, (id) => FIELDS[id] ?? id.replace(/_/g, " "));
}

// catalogue fields whose words `humanize` would not find, with their units
const FIELD_LABELS: Record<string, string> = {
  rm_ohm: "Winding resistance (ohm)", io_a: "No-load current (A)", io_at_v: "No-load test voltage (V)", max_current_a: "Maximum current (A)",
  cells_min: "Lowest cell count", cells_max: "Highest cell count", shaft_mm: "Shaft diameter (mm)", mount_patterns: "Mounting patterns",
  mount_mm: "Mounting pattern (mm)", prop_mount: "Propeller mount", prop_min_in: "Smallest propeller (in)", prop_max_in: "Largest propeller (in)",
  max_prop_in: "Largest propeller (in)", cont_current_a: "Continuous current (A)", burst_current_a: "Burst current (A)",
  power_mw_max: "Transmit power (mW)", antenna_gain_dbi: "Antenna gain (dBi)", sensitivity_dbm: "Sensitivity (dBm)", band_mhz: "Band (MHz)",
  mass_g_each: "Mass of one propeller (g)", c_rating_cont: "Continuous C rating", c_rating_burst: "Burst C rating", kv: "KV",
  internal_resistance_mohm: "Internal resistance (milliohm)", gtin: "GTIN", ct0: "Thrust coefficient", cp0: "Power coefficient",
  units_per_pack: "Units per pack", control_system: "Control system", mission_class: "Mission class",
  fibre_g_per_m: "Fibre mass per metre (g/m)", fibre_diameter_mm: "Fibre diameter (mm)", fibre_density_g_cm3: "Fibre density (g/cm3)",
  equipment_kg: "Mission equipment (kg)", equipment_w: "Mission equipment power (W)",
  tether_m: "Tether length (m)", tether_g_per_m: "Tether mass per metre (g/m)", tether_power_w: "Tether power (W)",
  thrust_to_weight: "Thrust-to-weight",
};

/** A requirement or catalogue field by its label ('range_km' -> 'Range (km)', 'rm_ohm' -> 'Winding resistance (ohm)'). */
export function fieldLabel(name: string | null | undefined): string {
  if (!name) return "";
  return FIELD_LABELS[name] ?? humanize(name);
}

/** An engine phrase as the page writes it: acronyms in capitals, the first letter upper-cased, a bare 'ok' as 'OK'. */
export function engineText(text: string | null | undefined): string {
  let s = fieldWords((text ?? "").trim());
  for (const [re, rep] of ACRONYMS) s = s.replace(re, rep);
  if (/^ok$/i.test(s)) return "OK";
  return sentence(s);
}

/** An engine note as a sentence: acronyms in capitals, its first letter upper-cased, a trailing full stop added when it ends
 *  without one. */
export function noteSentence(note: string | null | undefined): string {
  const s = engineText(note);
  return !s || /[.!?)]$/.test(s) ? s : `${s}.`;
}

const FIRMWARE: Record<string, string> = { ardupilot: "ArduPilot", px4: "PX4", betaflight: "Betaflight", inav: "INAV" };

/** A firmware by its name as its project writes it ('ardupilot' -> 'ArduPilot'). */
export function firmwareLabel(fw: string | null | undefined): string {
  if (!fw) return "";
  return FIRMWARE[fw.toLowerCase()] ?? sentence(fw);
}

const INPUTS: Record<string, string> = {
  thrust: "Thrust", power: "Power", capacity: "Pack capacity", hardware_mass: "Hardware mass", cd_a: "Drag area (CdA)", avionics_w: "Avionics power",
  internal_resistance: "Pack resistance", mass: "Mass", efficiency: "Efficiency",
};

/** A requirement field's value as the page writes it: an enumerated value in words ('fibre_human' -> 'Fibre-optic, human pilot'). */
export function valueLabel(field: string, value: string): string {
  if (field === "control_system") return controlSystemLabel(value);
  return /_/.test(value) ? humanize(value) : sentence(value);
}

/** A Monte Carlo input by its label ('cd_a' -> 'Drag area (CdA)'). */
export function inputLabel(key: string | null | undefined): string {
  if (!key) return "";
  return INPUTS[key] ?? humanize(key);
}

const STORES: Record<string, string> = {
  kde_store: "KDE Direct", apc_store: "APC", cnhl_store: "CNHL", lumenier_store: "Lumenier", tmotor_store: "T-Motor", iflight_store: "iFlight",
  racedayquads: "RaceDayQuads",
  newbeedrone: "NewBeeDrone", rotorriot: "Rotor Riot", pyrodrone: "Pyrodrone", getfpv: "GetFPV", readymaderc: "ReadyMadeRC",
  amazon: "Amazon", aliexpress: "AliExpress",
};

/** A store by its name ('lumenier_store' -> 'Lumenier'); a name already written as words is kept as it is. */
export function storeLabel(store: string | null | undefined): string {
  if (!store) return "";
  if (STORES[store]) return STORES[store];
  return /^[a-z0-9_]+$/.test(store) ? humanize(store.replace(/_store$/, "")) : store;
}

// The words a page names a refusal's constraint by, never its identifier (the refusal banner, the picker's verification line).
const CONSTRAINTS: Record<string, string> = {
  catalogue: "no complete combination in the catalogue", payload: "payload", range: "range", payload_and_range: "payload and range",
  endurance: "endurance", thrust_to_weight: "thrust-to-weight", link_range: "link range", budget: "budget", sub_250g: "the 250 g limit",
  max_dimension: "the size limit", cruise_authority: "cruise authority", climb: "climb", motor_thermal: "motor temperature",
  pack_power: "pack power", pack_fraction: "the pack's share of the mass", confidence: "confidence", motor_out: "motor-out tolerance",
  throttle_headroom: "throttle headroom at hover", tether_power: "tether power", tether_reserve: "the reserve on the pack of a tethered aircraft",
  inputs: "the request", fibre: "fibre length",
};

export function constraintLabel(c: string | null | undefined): string {
  if (!c) return "";
  if (c.startsWith("compatibility: ")) return `compatibility, ${c.slice("compatibility: ".length)}`;
  return CONSTRAINTS[c] ?? c.replace(/_/g, " ");
}

/** An ISO date as a page writes it: 5 December 2026. */
export function longDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(`${iso.slice(0, 10)}T00:00:00`);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
}
