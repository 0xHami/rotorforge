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


def air_density(altitude_m: float = 0.0, temperature_c: float = 15.0) -> float:
    """kg/m^3 at the given altitude (ISA pressure) and actual air temperature."""
    p = pressure_pa(altitude_m)
    t_k = temperature_c + 273.15
    return p / (R_AIR * t_k)


def density_ratio(altitude_m: float, temperature_c: float, rho0: float = 1.225) -> float:
    return air_density(altitude_m, temperature_c) / rho0


def altitude_for_density(target_rho: float, temperature_c: float = 15.0) -> float:
    """Altitude (m) at which density equals target_rho, holding the given temperature. Bisection."""
    lo, hi = -500.0, 12000.0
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


__all__ = ["air_density", "density_ratio", "altitude_for_density", "pressure_pa", "G"]
