"""Sizing diagram (Matching Chart) for wing loading and thrust or specific shaft power determination."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

import numpy as np

from constants import RHO_0, isa_density
from data import (
    Constraints,
    DesignParameters,
    SiValue,
    load_constraints,
    load_design_parameters,
)
from formulas.aerodynamics import calc_dynamic_pressure
from formulas.sizing import (
    calc_cruise_thrust_loading,
    calc_landing_wing_loading,
    calc_oei_climb_drag_to_lift,
    calc_oei_climb_thrust_loading,
    calc_power_loading_from_thrust_loading,
    calc_stall_wing_loading,
    calc_takeoff_safety_speed,
    calc_takeoff_thrust_loading,
    calc_thrust_loading_from_power_loading,
)

if TYPE_CHECKING:
    from analysis.aerodynamics import AerodynamicDesign

SizingMode = Literal["thrust", "power"]
_YELLOW = "\033[93m"
_RESET = "\033[0m"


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
        if self.aero is not None:
            self.c_l_max_to = self.aero.c_l_max_takeoff
            self.c_l_max_l = self.aero.c_l_max_landing
        else:
            self.c_l_max_to = (
                self.design.wing.maxTakeOffLiftCoefficient
                if self.design.wing.maxTakeOffLiftCoefficient is not None
                else self.design.initialSizing.maxTakeOffLiftCoefficient
            )
            self.c_l_max_l = (
                self.design.wing.maxLandingLiftCoefficient
                if self.design.wing.maxLandingLiftCoefficient is not None
                else self.design.initialSizing.maxLandingLiftCoefficient
            )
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
