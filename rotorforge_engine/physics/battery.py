"""Battery pack: open-circuit voltage vs state of charge, sag under load, usable energy."""
from __future__ import annotations

from dataclasses import dataclass

V_NOM_PER_CELL = {"lipo": 3.70, "lihv": 3.80, "liion": 3.60, "semisolid": 3.70, "life": 3.20}


@dataclass
class PackModel:
    chemistry: str
    cells: int
    capacity_mah: float
    ocv_curve: list[list[float]]  # [[soc, v_cell], ...] ascending soc
    ir_mohm_per_cell: float
    c_rating_cont: float | None = None
    v_nom_per_cell: float | None = None
    v_min_per_cell: float | None = None

    @property
    def capacity_ah(self) -> float:
        return self.capacity_mah / 1000.0

    @property
    def v_nom(self) -> float:
        return self.cells * (self.v_nom_per_cell or V_NOM_PER_CELL[self.chemistry])

    @property
    def energy_wh(self) -> float:
        return self.capacity_ah * self.v_nom

    @property
    def r_pack_ohm(self) -> float:
        return self.cells * self.ir_mohm_per_cell / 1000.0

    @property
    def max_cont_current_a(self) -> float | None:
        return None if self.c_rating_cont is None else self.c_rating_cont * self.capacity_ah

    def ocv_cell(self, soc: float) -> float:
        soc = min(1.0, max(0.0, soc))
        pts = self.ocv_curve
        if soc <= pts[0][0]:
            return pts[0][1]
        for (s0, v0), (s1, v1) in zip(pts, pts[1:]):
            if s0 <= soc <= s1:
                return v0 + (v1 - v0) * (soc - s0) / (s1 - s0)
        return pts[-1][1]

    def ocv(self, soc: float) -> float:
        return self.cells * self.ocv_cell(soc)

    def terminal_voltage(self, soc: float, current_a: float) -> float:
        return self.ocv(soc) - current_a * self.r_pack_ohm

    def current_for_power(self, soc: float, power_w: float) -> float:
        """Solve V(I) * I = P for the loaded current: I = (OCV - sqrt(OCV^2 - 4 R P)) / (2 R)."""
        ocv = self.ocv(soc)
        r = self.r_pack_ohm
        if r <= 0:
            return power_w / ocv
        disc = ocv * ocv - 4.0 * r * power_w
        if disc < 0:
            return float("inf")  # pack cannot deliver this power at this SoC
        return (ocv - disc**0.5) / (2.0 * r)

    def current_at_nominal(self, power_w: float) -> float:
        """The current the pack gives for `power_w` at its nominal voltage behind its resistance, the resistance the discharge
        uses (PHY-017): I = (V - sqrt(V^2 - 4 R P)) / (2 R) with V the nominal voltage; P / V for a stiff pack (no resistance);
        inf when the pack cannot give the power at all."""
        v, r = self.v_nom, self.r_pack_ohm
        if r <= 0:
            return power_w / v
        disc = v * v - 4.0 * r * power_w
        if disc < 0:
            return float("inf")
        return (v - disc**0.5) / (2.0 * r)

    def cell_voltage_under_load(self, soc: float, current_a: float) -> float:
        return self.terminal_voltage(soc, current_a) / self.cells


def default_ir_mohm(chemistry: str, capacity_mah: float, policy_default_mohm: float) -> float:
    """Scale the policy's per-cell resistance (quoted at 1000 mAh) by capacity."""
    return policy_default_mohm * 1000.0 / max(capacity_mah, 100.0)
