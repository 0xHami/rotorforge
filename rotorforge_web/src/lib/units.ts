// Units for display (docs/SERVICE.md "Units", WEB-014). The engine and the API speak metric (g, km, km/h, mm, m/s);
// the pages show metric with imperial beside it, or imperial first when the global toggle says so.
// The choice is kept in localStorage and shared by every island on the page through one reactive ref.
import { ref } from "vue";

export type UnitSystem = "metric" | "imperial";

const STORAGE_KEY = "rotorforge.units";

function load(): UnitSystem {
  try {
    const v = localStorage.getItem(STORAGE_KEY);
    return v === "imperial" ? "imperial" : "metric";
  } catch {
    return "metric";
  }
}

export const units = ref<UnitSystem>(load());

export function setUnits(u: UnitSystem): void {
  units.value = u;
  try {
    localStorage.setItem(STORAGE_KEY, u);
  } catch {
    /* storage unavailable: the choice lives for this page only */
  }
}

// --- exact conversion factors ---------------------------------------------------------------
export const G_PER_OZ = 28.349523125;
export const G_PER_LB = 453.59237;
export const KM_PER_MI = 1.609344;
export const MM_PER_IN = 25.4;
export const M_PER_FT = 0.3048;

export const gToOz = (g: number): number => g / G_PER_OZ;
export const gToLb = (g: number): number => g / G_PER_LB;
export const ozToG = (oz: number): number => oz * G_PER_OZ;
export const lbToG = (lb: number): number => lb * G_PER_LB;
export const kmToMi = (km: number): number => km / KM_PER_MI;
export const miToKm = (mi: number): number => mi * KM_PER_MI;
export const kmhToMph = (kmh: number): number => kmh / KM_PER_MI;
export const mphToKmh = (mph: number): number => mph * KM_PER_MI;
export const mmToIn = (mm: number): number => mm / MM_PER_IN;
export const inToMm = (inch: number): number => inch * MM_PER_IN;
export const mToFt = (m: number): number => m / M_PER_FT;
export const msToMph = (ms: number): number => (ms * 3.6) / KM_PER_MI;
export const cToF = (c: number): number => c * 1.8 + 32;

// --- number formatting -----------------------------------------------------------------------
export function num(x: number | null | undefined, digits = 1): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "n/a";
  return x.toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: digits });
}

/** A ratio such as thrust-to-weight or cruise authority, always with fixed decimals: 2.20, not 2.2. */
export function ratio(x: number | null | undefined, digits = 2): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "n/a";
  return x.toFixed(digits);
}

function sig(x: number): number {
  // digits that keep three significant figures for small values and none for large ones
  const a = Math.abs(x);
  if (a >= 1000) return 0;
  if (a >= 100) return 1;
  if (a >= 10) return 1;
  return 2;
}

/** Mass from grams: "18.43 kg" / "34 g" or "40.6 lb" / "1.2 oz" depending on the toggle. */
export function massPrimary(g: number | null | undefined, system: UnitSystem = units.value): string {
  if (g === null || g === undefined || Number.isNaN(g)) return "n/a";
  if (system === "imperial") {
    const oz = gToOz(g);
    return oz >= 16 ? `${num(gToLb(g), 2)} lb` : `${num(oz, sig(oz))} oz`;
  }
  return Math.abs(g) >= 1000 ? `${num(g / 1000, 2)} kg` : `${num(g, sig(g))} g`;
}

/** Mass with the other system in parentheses: "18.43 kg (40.6 lb)". */
export function mass(g: number | null | undefined, system: UnitSystem = units.value): string {
  if (g === null || g === undefined || Number.isNaN(g)) return "n/a";
  const other: UnitSystem = system === "metric" ? "imperial" : "metric";
  return `${massPrimary(g, system)} (${massPrimary(g, other)})`;
}

export function distancePrimary(km: number | null | undefined, system: UnitSystem = units.value): string {
  if (km === null || km === undefined || Number.isNaN(km)) return "n/a";
  return system === "imperial" ? `${num(kmToMi(km), 1)} mi` : `${num(km, 1)} km`;
}

export function distance(km: number | null | undefined, system: UnitSystem = units.value): string {
  if (km === null || km === undefined || Number.isNaN(km)) return "n/a";
  const other: UnitSystem = system === "metric" ? "imperial" : "metric";
  return `${distancePrimary(km, system)} (${distancePrimary(km, other)})`;
}

export function speedPrimary(kmh: number | null | undefined, system: UnitSystem = units.value): string {
  if (kmh === null || kmh === undefined || Number.isNaN(kmh)) return "n/a";
  return system === "imperial" ? `${num(kmhToMph(kmh), 0)} mph` : `${num(kmh, 0)} km/h`;
}

export function speed(kmh: number | null | undefined, system: UnitSystem = units.value): string {
  if (kmh === null || kmh === undefined || Number.isNaN(kmh)) return "n/a";
  const other: UnitSystem = system === "metric" ? "imperial" : "metric";
  return `${speedPrimary(kmh, system)} (${speedPrimary(kmh, other)})`;
}

/** Lengths published in mm: "1285 mm (50.6 in)" or imperial first. */
export function lengthMm(mm: number | null | undefined, system: UnitSystem = units.value): string {
  if (mm === null || mm === undefined || Number.isNaN(mm)) return "n/a";
  const metric = `${num(mm, 0)} mm`;
  const imperial = `${num(mmToIn(mm), 1)} in`;
  return system === "imperial" ? `${imperial} (${metric})` : `${metric} (${imperial})`;
}

export function altitude(m: number | null | undefined, system: UnitSystem = units.value): string {
  if (m === null || m === undefined || Number.isNaN(m)) return "n/a";
  const metric = `${num(m, 0)} m`;
  const imperial = `${num(mToFt(m), 0)} ft`;
  return system === "imperial" ? `${imperial} (${metric})` : `${metric} (${imperial})`;
}

export function windSpeed(ms: number | null | undefined, system: UnitSystem = units.value): string {
  if (ms === null || ms === undefined || Number.isNaN(ms)) return "n/a";
  const metric = `${num(ms, 1)} m/s`;
  const imperial = `${num(msToMph(ms), 0)} mph`;
  return system === "imperial" ? `${imperial} (${metric})` : `${metric} (${imperial})`;
}

export function usd(x: number | null | undefined): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "Unpriced";
  return x.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: x >= 100 ? 0 : 2 });
}

/** A cost total as the page shows it: 'Unpriced' when no line under it has a price (a sum of no prices is no $0), else the sum of the
 *  priced lines (`usd`); the caller names the lines left out. */
export function costTotal(total: number | null | undefined, priced: number): string {
  return priced === 0 ? "Unpriced" : usd(total);
}

export function pct(x: number | null | undefined, digits = 0): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "n/a";
  return `${num(x * 100, digits)} %`;
}

export function minutes(x: number | null | undefined): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "n/a";
  return `${num(x, 1)} min`;
}

/** The imperial equivalent of a metric form value, for the hint beside an input ("= 6.6 lb"). */
export function imperialHint(value: number, unit: string): string | null {
  switch (unit) {
    case "kg":
      return `= ${num(gToLb(value * 1000), 2)} lb`;
    case "g":
      return `= ${num(gToOz(value), 2)} oz`;
    case "km":
      return `= ${num(kmToMi(value), 2)} mi`;
    case "km/h":
      return `= ${num(kmhToMph(value), 1)} mph`;
    case "mm":
      return `= ${num(mmToIn(value), 2)} in`;
    case "in":
      return `= ${num(inToMm(value), 0)} mm`;
    case "m":
      return `= ${num(mToFt(value), 0)} ft`;
    case "m/s":
      return `= ${num(msToMph(value), 1)} mph`;
    case "°C":
      return `= ${num(cToF(value), 0)} °F`;
    default:
      return null;
  }
}
