"""Sizing diagram (Matching Chart) for wing loading and thrust or specific shaft power determination."""

from __future__ import annotations

import warnings
from typing import TYPE_CHECKING, Literal

import numpy as np

from constants import GRAVITY, RHO_0, isa_density
from data import (
    Constraints,
    DesignParameters,
    SiValue,
    load_constraints,
    load_design_parameters,
)
from formulas.aerodynamics import calc_dynamic_pressure

if TYPE_CHECKING:
    from aerodynamics import AerodynamicDesign

SizingMode = Literal["thrust", "power"]
_YELLOW = "\033[93m"
_RESET = "\033[0m"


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


class SizingDiagram:
    """Calculates performance constraint curves, limits, and the optimum design point."""

    def __init__(
        self,
        constraints: Constraints | None = None,
        design: DesignParameters | None = None,
        mode: SizingMode = "thrust",
        mtom: SiValue | None = None,
        aero: AerodynamicDesign | None = None,
    ) -> None:
        if mode not in ("thrust", "power"):
            raise ValueError(f"Unsupported sizing mode: {mode!r}")

        # TODO remove inline loader
        self.constraints = constraints or load_constraints()
        self.design = design or load_design_parameters()
        self.mode: SizingMode = mode
        self.mtom: SiValue = (
            mtom
            if mtom is not None
            else self.design.initialSizing.maximumTakeOffMass.si
        )
        self.aero = aero
        self.c_d0: float = (
            aero.zero_lift_drag_coefficient
            if aero is not None
            else self.design.initialSizing.zeroLiftDragCoefficient
        )

        self._load_parameters()
        self._calc_wing_loading_limits()
        self._calc_constraint_curves()
        self._solve_design_point()

    def _load_parameters(self) -> None:
        """Extracts shared parameters and atmospheric states used across sizing steps."""
        propulsion = self.design.propulsion
        mission = self.design.mission

        self.gamma_min_oei = self.constraints.cs23.minClimbGradient
        self.n_engines = int(propulsion.numberOfEngines)
        self.h_cruise = mission.cruiseAltitude.si
        self.v_cruise = mission.cruiseSpeedTAS.si
        self.c_l_max_to = self.design.wing.maxTakeOffLiftCoefficient
        self.c_l_max_l = self.design.wing.maxLandingLiftCoefficient
        self.aspect_ratio = (
            self.aero.wing.aspect_ratio
            if self.aero is not None
            else self.design.wing.aspectRatio
        )
        self.power_ratio = (
            propulsion.engineTakeOffPower.si / propulsion.engineMaxContinousPower.si
        )
        self.p_max_loading = SiValue(
            self.n_engines * propulsion.engineTakeOffPower.si / self.mtom, "W/kg"
        )
        self.eta_prop_to = propulsion.etaPropTakeOff
        self.eta_prop_climb = propulsion.etaPropClimb
        self.eta_prop_cruise = propulsion.etaPropCruise

        self.rho_takeoff = isa_density(self.constraints.performance.takeOffAltitude.si)
        self.rho_cruise = isa_density(self.h_cruise)
        self.q_cruise = calc_dynamic_pressure(self.v_cruise, self.h_cruise)

    def _calc_wing_loading_limits(self) -> None:
        """Evaluates vertical wing-loading limits and initial climb glide ratio."""
        self.wing_loadings = np.linspace(5, 600, 8000)
        self.x_stall = calc_stall_wing_loading(
            self.c_l_max_l, RHO_0, self.constraints.cs23.maxStallSpeed.si
        )
        self.x_landing = calc_landing_wing_loading(
            self.constraints.performance.landingFieldLengthMax.si,
            self.rho_takeoff,
            self.c_l_max_l,
        )
        self.limiting_wing_loading = (
            "stall" if self.x_stall < self.x_landing else "landing"
        )

        # Evaluate cruise L/D from active aero state or initialSizing estimate
        self.l_d_cruise = (
            self.aero.lift_to_drag_cruise
            if self.aero is not None
            else self.design.initialSizing.liftToDragRatioCruise
        )
        self.eps_climb = calc_oei_climb_drag_to_lift(
            c_d0_clean=self.c_d0,
            c_l_max_to=self.c_l_max_to,
            aspect_ratio=self.aspect_ratio,
            oswald_factor=self.design.aerodynamics.oswaldFactor,
            delta_c_d0_climb=self.design.aerodynamics.takeOffClimbDragIncrement,
            delta_e_climb=self.design.aerodynamics.takeOffClimbOswaldDelta,
        )
        self.l_d_climb = 1.0 / self.eps_climb

    def _calc_constraint_curves(self) -> None:
        """Computes take-off, OEI climb, and cruise constraint curves for the active mode."""
        y_to_thrust = calc_takeoff_thrust_loading(
            self.n_engines,
            self.c_l_max_to,
            self.rho_takeoff,
            self.constraints.performance.takeOffFieldLengthMax.si,
            self.wing_loadings,
        )
        y_climb_thrust = calc_oei_climb_thrust_loading(
            self.n_engines, self.gamma_min_oei, self.eps_climb, self.wing_loadings
        )
        y_cruise_thrust_req = calc_cruise_thrust_loading(
            1.0,
            self.c_d0,
            self.q_cruise,
            self.aspect_ratio,
            self.design.aerodynamics.oswaldFactor,
            self.wing_loadings,
        )

        v_2 = calc_takeoff_safety_speed(
            self.wing_loadings, self.rho_takeoff, self.c_l_max_to
        )
        self.thrust_ratio = (
            self.power_ratio
            * (self.v_cruise / v_2)
            * (self.eta_prop_to / self.eta_prop_cruise)
        )

        y_to_power = calc_power_loading_from_thrust_loading(
            y_to_thrust, v_2, self.eta_prop_to
        )
        y_climb_power = calc_power_loading_from_thrust_loading(
            y_climb_thrust, v_2, self.eta_prop_climb
        )
        self._y_cruise_power_req = calc_power_loading_from_thrust_loading(
            y_cruise_thrust_req, self.v_cruise, self.eta_prop_cruise
        )
        y_cruise_power = self.power_ratio * self._y_cruise_power_req
        self._y_power_req = np.maximum(
            np.maximum(y_to_power, y_climb_power), y_cruise_power
        )

        if self.mode == "thrust":
            self.y_takeoff = y_to_thrust
            self.y_climb = y_climb_thrust
            self.y_cruise = self.thrust_ratio * y_cruise_thrust_req
            self.y_max_power = calc_thrust_loading_from_power_loading(
                self.p_max_loading, v_2, self.eta_prop_to
            )
        else:
            self.y_takeoff = y_to_power
            self.y_climb = y_climb_power
            self.y_cruise = y_cruise_power
            self.y_max_power = np.full_like(self.wing_loadings, self.p_max_loading)

    def _solve_design_point(self) -> None:
        """Finds the rightmost feasible point, or minimum required power with warning if none exists."""
        self.y_req = np.maximum(np.maximum(self.y_takeoff, self.y_climb), self.y_cruise)
        feasible_wl = self.wing_loadings <= min(self.x_stall, self.x_landing)
        self.feasible = feasible_wl & (self.y_req <= self.y_max_power)

        self.within_max_power = bool(np.any(self.feasible))
        if self.within_max_power:
            idx = int(np.flatnonzero(self.feasible)[-1])
        else:
            idx = int(
                np.flatnonzero(
                    feasible_wl
                    & (self.y_req <= self.y_req[feasible_wl].min() * (1 + 1e-6))
                )[-1]
            )
            p_to_spec = SiValue(float(self._y_power_req[idx]), "W/kg")
            p_cruise_spec = SiValue(float(self._y_cruise_power_req[idx]), "W/kg")
            p_to_req = SiValue(p_to_spec * self.mtom, "W").to("kW")
            p_cruise_req = SiValue(p_cruise_spec * self.mtom, "W").to("kW")
            print(
                f"{_YELLOW}WARNING: Installed max specific power ({self.p_max_loading:.1f} at MTOM={self.mtom:.1f}) "
                f"is below performance constraints (using minimum required power):\n"
                f"  - Required take-off power: {p_to_spec:.1f} ({p_to_req:.1f} total | {p_to_req / self.n_engines:.1f} kW/engine)\n"
                f"  - Required cruise power:   {p_cruise_spec:.1f} ({p_cruise_req:.1f} total | {p_cruise_req / self.n_engines:.1f} kW/engine){_RESET}"
            )
        self.design_point = (self.wing_loadings[idx], self.y_req[idx])
        self.design_thrust_ratio = float(self.thrust_ratio[idx])

        constraints_names = ["take-off", "OEI climb", "cruise"]
        self.active_constraint = constraints_names[
            int(np.argmax([self.y_takeoff[idx], self.y_climb[idx], self.y_cruise[idx]]))
        ]

    @property
    def design_wing_loading(self) -> float:
        """Optimum wing loading m_0 / S [kg/m^2]."""
        return self.design_point[0]

    @property
    def design_thrust_loading(self) -> float:
        """Optimum thrust loading T / (m_0 * g) [-]."""
        if self.mode != "thrust":
            raise ValueError("design_thrust_loading is only defined for mode='thrust'.")
        return self.design_point[1]

    @property
    def design_power_loading(self) -> SiValue:
        """Optimum specific take-off shaft power P_0 / m_0 [W/kg]."""
        if self.mode != "power":
            raise ValueError("design_power_loading is only defined for mode='power'.")
        return SiValue(float(self.design_point[1]), "W/kg")


if __name__ == "__main__":
    from visualizations.sizing_diagram import plot_sizing_diagram, print_sizing_diagram

    for sizing_mode in ("thrust", "power"):
        diag = SizingDiagram(mode=sizing_mode)
        print_sizing_diagram(diag)
        plot_sizing_diagram(diag)
