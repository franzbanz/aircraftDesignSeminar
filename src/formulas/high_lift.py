"""High-lift C_A,max buildup formulas for trailing-edge flaps."""

from __future__ import annotations

import math


def calc_flap_delta_cl_max_2d(
    k1: float,
    k2: float,
    k3: float,
    delta_ca_max_basis: float,
) -> float:
    """Calculates 2D airfoil maximum lift increment from trailing-edge flaps [-].

    [Roskam - Airplane Design Part VI | p. 239] / [Strohmayer - Flugzeugentwurf 2 | pp. 22-23]
    """
    return k1 * k2 * k3 * delta_ca_max_basis


def calc_flap_sweep_factor(segments: list[tuple[float, float, float]]) -> float:
    """Calculates area-weighted trailing-edge flap sweep correction factor Delta K [-].

    [Strohmayer - Flugzeugentwurf 2 | p. 38]

    Args:
        segments: Sequence of (segment_area, sweep_25_deg, sweep_50_deg).
    """
    total_area = sum(seg_area for seg_area, _, _ in segments)
    weighted = 0.0
    for seg_area, sweep_25_deg, _ in segments:
        cos_phi25 = math.cos(math.radians(sweep_25_deg))
        delta_k_seg = (1.0 - 0.08 * (cos_phi25**2)) * (cos_phi25**0.75)
        weighted += seg_area * delta_k_seg
    return weighted / total_area


def calc_wing_flap_delta_cl_max(
    delta_ca_max_2d: float,
    flapped_area_ratio: float,
    delta_k: float,
) -> float:
    """Calculates finite-wing maximum lift increment due to trailing-edge flaps [-].

    [Raymer (2018) | Eq. (12.21), p. 415] / [Torenbeek (1982) | Eq. (G-25), p. 539] / [Strohmayer - Flugzeugentwurf 2 | p. 38]
    """
    return delta_ca_max_2d * flapped_area_ratio * delta_k
