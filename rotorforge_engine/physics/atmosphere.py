"""Air density from altitude and temperature (ISA pressure lapse, user temperature)."""
from __future__ import annotations

import math

P0 = 101325.0  # Pa
T0 = 288.15  # K
L = 0.0065  # K/m
R_AIR = 287.05  # J/(kg K)
G = 9.80665


def pressure_pa(altitude_m: float) -> float:
    """ISA troposphere pressure."""
    return P0 * (1.0 - L * altitude_m / T0) ** (G / (R_AIR * L))


def density_at(pressure_pa: float, temperature_c: float) -> float:
    """kg/m^3 of dry air at a static pressure and an air temperature (ideal gas with R_AIR); humidity is not modelled."""
    return pressure_pa / (R_AIR * (temperature_c + 273.15))


def air_density(altitude_m: float = 0.0, temperature_c: float = 15.0) -> float:
    """kg/m^3 at the given altitude (ISA pressure) and actual air temperature."""
    return density_at(pressure_pa(altitude_m), temperature_c)


# ISA sea level (0 m, 15 C) as this model computes it, 1.2250123 kg/m3 (P0 over R_AIR T0): the one sea-level density of the engine, the
# bench's density a published thrust table is taken at (rotor.TABLE_RHO) and Policy.air_density_sea_level, so standard air is the bench's
RHO_SEA_LEVEL = air_density(0.0, 15.0)


def density_ratio(altitude_m: float, temperature_c: float, rho0: float = RHO_SEA_LEVEL) -> float:
    return air_density(altitude_m, temperature_c) / rho0


GAMMA_AIR = 1.4
ALTITUDE_SOLVER_CAP_M = 12000.0  # the bisection's upper bound; displayed as "> cap" by ENG-029


def speed_of_sound_ms(temperature_c: float = 15.0) -> float:
    """a = sqrt(gamma R T) for dry air at the actual temperature (propeller tip Mach, ENG-034)."""
    return math.sqrt(GAMMA_AIR * R_AIR * (temperature_c + 273.15))


def altitude_for_density(target_rho: float, temperature_c: float = 15.0) -> float:
    """Altitude (m) at which density equals target_rho, holding the given temperature. Bisection."""
    lo, hi = -500.0, ALTITUDE_SOLVER_CAP_M
    if air_density(lo, temperature_c) < target_rho:
        return lo
    if air_density(hi, temperature_c) > target_rho:
        return hi
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if air_density(mid, temperature_c) > target_rho:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


__all__ = ["ALTITUDE_SOLVER_CAP_M", "RHO_SEA_LEVEL", "G", "air_density", "altitude_for_density", "density_at", "density_ratio", "pressure_pa",
           "speed_of_sound_ms"]
