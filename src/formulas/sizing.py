"""Sizing diagram constraint formulas for wing loading and thrust/power loading."""

import warnings

import numpy as np

from constants import GRAVITY, RHO_0
from data import SiValue


def calc_stall_wing_loading(
    c_l_max_l: float,
    rho: SiValue,
    v_s_max: SiValue,
) -> SiValue:
    """Calculates maximum allowable wing loading from stall speed [Torenbeek - Synthesis of Subsonic Airplane Design | p. 166, Eq. (5-71)] / [Strohmayer - Flugzeugentwurf 2 | p. 105] [kg/m^2].

    Args:
        c_l_max_l: Maximum landing lift coefficient c_L,max,L [-].
        rho: Air density rho [kg/m^3].
        v_s_max: Maximum allowable stall speed v_S,max [m/s].

    Returns:
        Maximum allowable wing loading for stall speed [kg/m^2].
    """
    return SiValue(c_l_max_l * rho / (2.0 * GRAVITY) * v_s_max**2, "kg/m^2")


def calc_takeoff_thrust_loading(
    n_engines: int,
    c_l_max_to: float,
    rho_takeoff: SiValue,
    s_tofl: SiValue,
    wing_loading: np.ndarray,
) -> np.ndarray:
    """Calculates required take-off thrust loading T/G as a function of wing loading [Strohmayer - Flugzeugentwurf 2 | p. 82] [-].

    Args:
        n_engines: Number of engines [-].
        c_l_max_to: Maximum take-off lift coefficient c_L,max,TO [-].
        rho_takeoff: Air density at take-off conditions [kg/m^3].
        s_tofl: Required take-off field length s_TOFL [m].
        wing_loading: Wing loading array m_0 / S [kg/m^2].

    Returns:
        Required take-off thrust loading array T/G [-].
    """
    k_to_map = {2: 2.45, 3: 2.26, 4: 2.06}
    if n_engines not in k_to_map:
        warnings.warn(f"k_to only defined for 2, 3, 4 engines (got {n_engines}).")
    k_to = k_to_map.get(n_engines, 2.45 if n_engines < 2 else 2.06)

    return k_to / (c_l_max_to * (rho_takeoff / RHO_0) * s_tofl) * wing_loading


def calc_oei_climb_drag_to_lift(
    c_d0_clean: float,
    c_l_max_to: float,
    aspect_ratio: float,
    oswald_factor: float,
    delta_c_d0_climb: float,
    delta_e_climb: float = 0.0,
) -> float:
    """Calculates inverse glide ratio eps = C_D / C_L in 2nd-segment OEI climb at V_2 = 1.2 * V_S,TO [-].

    Uses parabolic polar with take-off flap and OEI drag increments
    [Torenbeek - Synthesis of Subsonic Airplane Design | p. 162] / [Strohmayer - Flugzeugentwurf 2 | p. 86].

    Args:
        c_d0_clean: Clean zero-lift drag coefficient C_D0,clean [-].
        c_l_max_to: Maximum take-off lift coefficient C_L,max,TO [-].
        aspect_ratio: Wing aspect ratio AR [-].
        oswald_factor: Clean Oswald efficiency factor e [-].
        delta_c_d0_climb: Zero-lift drag increment for take-off flaps and OEI trim/propeller [-].
        delta_e_climb: Oswald factor change in take-off flap configuration [-]. Defaults to 0.0.

    Returns:
        Inverse glide ratio eps = C_D / C_L in 2nd-segment OEI climb [-].
    """
    c_l_climb = c_l_max_to / (1.2**2)
    e_climb = oswald_factor + delta_e_climb
    if e_climb <= 0.0:
        msg = f"Effective climb Oswald factor must be positive, got {e_climb}"
        raise ValueError(msg)
    c_d_climb = (
        c_d0_clean + delta_c_d0_climb + c_l_climb**2 / (np.pi * aspect_ratio * e_climb)
    )
    return c_d_climb / c_l_climb


def calc_oei_climb_thrust_loading(
    n_engines: int,
    gamma_min_oei: float,
    eps_climb: float,
    wing_loading: np.ndarray,
    m_climb_ratio: float = 1.0,
) -> np.ndarray:
    """Calculates required OEI 2nd segment climb thrust loading T/G [Torenbeek - Synthesis of Subsonic Airplane Design | p. 161, Eq. (5-51) & p. 164] / [Strohmayer - Flugzeugentwurf 2 | p. 86] [-].

    Args:
        n_engines: Number of engines n [-].
        gamma_min_oei: Minimum climb gradient with one engine inoperative [-].
        eps_climb: Inverse glide ratio in OEI climb eps_climb = c_D / c_L [-].
        wing_loading: Wing loading array m_0 / S [kg/m^2].
        m_climb_ratio: Ratio of climb mass to take-off mass m_climb / m_0 [-] (defaults to 1.0 for electric aircraft).

    Returns:
        Required OEI climb thrust loading array T/G [-].
    """
    return (
        m_climb_ratio
        * n_engines
        / (n_engines - 1)
        * (gamma_min_oei + eps_climb)
        * np.ones_like(wing_loading)
    )


def calc_cruise_thrust_loading(
    thrust_ratio: float | np.ndarray,
    c_d0: float,
    q_cruise: SiValue,
    aspect_ratio: float,
    oswald_factor: float,
    wing_loading: np.ndarray,
    m_cruise_ratio: float = 1.0,
) -> np.ndarray:
    """Calculates required cruise thrust loading T/G as a function of wing loading [Torenbeek - Synthesis of Subsonic Airplane Design | p. 156, Eq. (5-32)] / [Strohmayer - Flugzeugentwurf 2 | p. 92] [-].

    Args:
        thrust_ratio: Ratio of maximum take-off thrust to cruise thrust F_max / F_cr [-] (scalar or array).
        c_d0: Zero-lift drag coefficient c_D0 [-].
        q_cruise: Dynamic pressure in cruise [Pa].
        aspect_ratio: Wing aspect ratio Lambda [-].
        oswald_factor: Oswald efficiency factor e [-].
        wing_loading: Wing loading array m_0 / S [kg/m^2].
        m_cruise_ratio: Ratio of cruise mass to take-off mass m_cr / m_0 [-] (defaults to 1.0 for electric aircraft).

    Returns:
        Required cruise thrust loading array T/G [-].
    """
    return thrust_ratio * (
        c_d0 * q_cruise / (wing_loading * GRAVITY)
        + wing_loading
        * GRAVITY
        / (q_cruise * np.pi * aspect_ratio * oswald_factor)
        * m_cruise_ratio**2
    )


def calc_takeoff_safety_speed(
    wing_loading: np.ndarray,
    rho_takeoff: SiValue,
    c_l_max_to: float,
) -> np.ndarray:
    """Calculates take-off safety speed v_2 = 1.2 * v_S,TO as a function of wing loading [m/s].

    Args:
        wing_loading: Wing loading array m_0 / S [kg/m^2].
        rho_takeoff: Air density at take-off conditions [kg/m^3].
        c_l_max_to: Maximum take-off lift coefficient c_L,max,TO [-].

    Returns:
        Take-off safety speed array v_2 [m/s].
    """
    v_stall_to = np.sqrt(2.0 * wing_loading * GRAVITY / (rho_takeoff * c_l_max_to))
    return 1.2 * v_stall_to


def calc_power_loading_from_thrust_loading(
    thrust_loading: np.ndarray,
    speed: np.ndarray | SiValue,
    eta_prop: float,
) -> np.ndarray:
    """Converts thrust loading T/G [-] to specific shaft power P / m_0 [W/kg].

    Args:
        thrust_loading: Thrust-to-weight ratio T/G [-].
        speed: True airspeed [m/s] (array or scalar).
        eta_prop: Propeller efficiency at the given flight condition [-].

    Returns:
        Specific shaft power array P / m_0 [W/kg].
    """
    return thrust_loading * GRAVITY * speed / eta_prop


def calc_thrust_loading_from_power_loading(
    power_loading: np.ndarray | SiValue | float,
    speed: np.ndarray | SiValue,
    eta_prop: float,
) -> np.ndarray:
    """Converts specific shaft power P / m_0 [W/kg] to thrust loading T/G [-].

    Args:
        power_loading: Specific shaft power P / m_0 [W/kg].
        speed: True airspeed [m/s] (array or scalar).
        eta_prop: Propeller efficiency at the given flight condition [-].

    Returns:
        Thrust-to-weight ratio T/G [-].
    """
    return np.asarray(power_loading * eta_prop / (GRAVITY * speed))


def calc_landing_wing_loading(
    l_ldg: SiValue,
    rho_takeoff: SiValue,
    c_l_max_l: float,
    mlw_ratio: float = 1.0,
) -> SiValue:
    """Calculates maximum allowable wing loading from landing field length [Strohmayer - Flugzeugentwurf 2 | p. 106] [kg/m^2].

    Args:
        l_ldg: Available landing field length [m].
        rho_takeoff: Air density at take-off conditions [kg/m^3].
        c_l_max_l: Maximum landing lift coefficient c_L,max,L [-].
        mlw_ratio: Ratio of take-off mass to maximum landing mass m_0 / m_MLW [-] (defaults to 1.0 for electric aircraft).

    Returns:
        Maximum allowable wing loading for landing [kg/m^2].
    """
    l_A = SiValue(
        183.0, "m"
    )  # CS-23 standard air distance over 50 ft obstacle (600 ft)
    A = 1.0  # CS-23 standard braking factor (wheel brakes only)
    return SiValue(
        mlw_ratio
        * (l_ldg - l_A)
        * (rho_takeoff / RHO_0)
        * c_l_max_l
        / (0.51 * A * GRAVITY),
        "kg/m^2",
    )
