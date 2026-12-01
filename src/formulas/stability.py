"""Directional static stability and vertical tailplane control formulas."""

from __future__ import annotations

import math

from data import SiValue
from formulas.aerodynamics import calc_dynamic_pressure


def calc_lift_curve_slope(
    aspect_ratio: float,
    mach: float,
    sweep_half_chord_deg: float = 0.0,
    airfoil_efficiency: float = 0.95,
) -> float:
    """Calculates finite lifting-surface lift-curve slope C_L_alpha [1/rad].

    Uses the semi-empirical DATCOM / Polhamus formula [Torenbeek - Synthesis of Subsonic
    Airplane Design | p. 484, App. E / USAF DATCOM Section 4.1.3.2].

    Args:
        aspect_ratio: Effective lifting surface aspect ratio AR [-].
        mach: Subsonic flight Mach number Ma (< 1.0) [-].
        sweep_half_chord_deg: Sweep angle of the half-chord line [deg]. Defaults to 0.0.
        airfoil_efficiency: Ratio of 2D section lift slope to 2*pi [-]. Defaults to 0.95.

    Returns:
        3D lift-curve slope C_L_alpha [1/rad].
    """
    beta_sq = max(1e-6, 1.0 - mach**2)
    tan_sweep = math.tan(math.radians(sweep_half_chord_deg))
    denom_sqrt = math.sqrt(
        4.0
        + ((aspect_ratio**2) * beta_sq / (airfoil_efficiency**2))
        * (1.0 + (tan_sweep**2) / beta_sq)
    )
    return (2.0 * math.pi * aspect_ratio) / (2.0 + denom_sqrt)


def calc_fuselage_directional_stability(
    fuselage_width: SiValue,
    fuselage_height: SiValue,
    fuselage_length: SiValue,
    wing_area: SiValue,
    wingspan: SiValue,
    volume_factor: float = 0.72,
) -> float:
    """Calculates fuselage destabilizing yaw derivative C_n_beta,fus [1/rad].

    Uses the volume-based fuselage approximation [Raymer (2018) - Aircraft Design: A Conceptual Approach | Eq. (16.50), p. 619].

    Args:
        fuselage_width: Maximum fuselage width b_f [m].
        fuselage_height: Maximum fuselage height h_f [m].
        fuselage_length: Total fuselage length l_f [m].
        wing_area: Wing reference area S_W [m^2].
        wingspan: Wing span b_W [m].
        volume_factor: Effective fuselage volume factor V_f / (b_f * h_f * l_f) [-]. Defaults to 0.72.

    Returns:
        Fuselage directional stability derivative C_n_beta,fus (< 0) [1/rad].
    """
    fuselage_volume = volume_factor * fuselage_width * fuselage_height * fuselage_length
    return (
        -1.3
        * (fuselage_volume / (wing_area * wingspan))
        * (fuselage_height / fuselage_width)
    )


def calc_vtp_directional_stability(
    c_l_alpha_vtp: float,
    eta_v: float,
    vtp_area: SiValue,
    vertical_tail_arm: SiValue,
    wing_area: SiValue,
    wingspan: SiValue,
) -> float:
    """Calculates vertical tailplane contribution to directional stability C_n_beta,V [1/rad].

    Args:
        c_l_alpha_vtp: Vertical tailplane lift-curve slope [1/rad].
        eta_v: Combined dynamic pressure and sidewash efficiency factor [-].
        vtp_area: Vertical tailplane area S_V [m^2].
        vertical_tail_arm: Vertical tail lever arm r_V [m].
        wing_area: Wing reference area S_W [m^2].
        wingspan: Wing span b_W [m].

    Returns:
        Vertical tail directional stability derivative C_n_beta,V [1/rad].
    """
    return (
        c_l_alpha_vtp * eta_v * (vtp_area * vertical_tail_arm) / (wing_area * wingspan)
    )


def calc_required_vtp_area_stability(
    min_c_n_beta: float,
    c_n_beta_wf: float,
    c_l_alpha_vtp: float,
    eta_v: float,
    vertical_tail_arm: SiValue,
    wing_area: SiValue,
    wingspan: SiValue,
) -> SiValue:
    """Calculates minimum VTP area S_V required for static directional stability [m^2].

    Args:
        min_c_n_beta: Required minimum total directional stability C_n_beta [1/rad].
        c_n_beta_wf: Wing-fuselage destabilizing yaw derivative (< 0) [1/rad].
        c_l_alpha_vtp: Vertical tailplane lift-curve slope [1/rad].
        eta_v: Combined VTP efficiency factor [-].
        vertical_tail_arm: Vertical tail lever arm r_V [m].
        wing_area: Wing reference area S_W [m^2].
        wingspan: Wing span b_W [m].

    Returns:
        Required vertical tailplane area S_V,stab [m^2].
    """
    required_c_n_beta_v = max(0.0, min_c_n_beta - c_n_beta_wf)
    return SiValue(
        (required_c_n_beta_v * wing_area * wingspan)
        / (c_l_alpha_vtp * eta_v * vertical_tail_arm),
        "m^2",
    )


def calc_required_vtp_area_oei(
    single_engine_thrust: SiValue,
    engine_spanwise_position: SiValue,
    oei_drag_factor: float,
    v_mc: SiValue,
    altitude: SiValue,
    c_y_v_max: float,
    vertical_tail_arm: SiValue,
    eta_v: float,
) -> SiValue:
    """Calculates minimum VTP area S_V required for One-Engine-Inoperative (OEI) yaw control [m^2].

    Balances asymmetric thrust and windmilling/failed-propeller yaw moment at minimum
    control speed V_MC against maximum vertical tail side force
    [Torenbeek | Section 9.6.1, pp. 332-335] / [Raymer (2018) | p. 615] / [CS-23.149(b)].

    Args:
        single_engine_thrust: Maximum take-off thrust of one engine T_eng [N].
        engine_spanwise_position: Lateral engine moment arm from centerline y_eng [m].
        oei_drag_factor: Multiplier accounting for failed-engine drag and bank margin [-].
        v_mc: Minimum control speed V_MC [m/s].
        altitude: Take-off reference altitude [m].
        c_y_v_max: Maximum VTP side-force coefficient at full rudder deflection [-].
        vertical_tail_arm: Vertical tail lever arm r_V [m].
        eta_v: Combined VTP efficiency factor [-].

    Returns:
        Required vertical tailplane area S_V,OEI [m^2].
    """
    q_mc = calc_dynamic_pressure(v_mc, altitude)
    yaw_moment = oei_drag_factor * single_engine_thrust * engine_spanwise_position
    return SiValue(yaw_moment / (q_mc * c_y_v_max * eta_v * vertical_tail_arm), "m^2")
