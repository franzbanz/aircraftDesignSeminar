"""Directional static stability and One-Engine-Inoperative (OEI) VTP sizing analysis."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from constants import GRAVITY, isa_density
from data import SiValue
from formulas.aerodynamics import calc_mach_number
from formulas.geometry import calc_vertical_tail_volume_coefficient
from formulas.stability import (
    calc_fuselage_directional_stability,
    calc_lift_curve_slope,
    calc_required_vtp_area_oei,
    calc_required_vtp_area_stability,
    calc_vtp_directional_stability,
)

if TYPE_CHECKING:
    from analysis.aircraft import BatteryAircraft


class DirectionalStabilityAnalyzer:
    """Analyzes directional static stability C_n_beta and OEI yaw-control VTP sizing."""

    def __init__(self, aircraft: BatteryAircraft) -> None:
        self.aircraft = aircraft

    @property
    def c_l_alpha_vtp(self) -> float:
        """Vertical tailplane lift-curve slope C_L_alpha,V [1/rad]."""
        ac = self.aircraft
        mach_cruise = calc_mach_number(
            ac.design.mission.cruiseSpeedTAS.si, ac.design.mission.cruiseAltitude.si
        )
        # Effective VTP aspect ratio includes ~55% fuselage/HTP endplate factor [Raymer (2018) | p. 619]
        ar_v_eff = 1.55 * ac.design.empennage.verticalTailAspectRatio
        return calc_lift_curve_slope(
            ar_v_eff,
            mach_cruise,
            sweep_half_chord_deg=ac.design.empennage.verticalTailSweepHalfChord,
        )

    @property
    def c_n_beta_wf(self) -> float:
        """Wing-fuselage-propeller destabilizing yaw derivative C_n_beta,wf [1/rad]."""
        ac = self.aircraft
        return (
            calc_fuselage_directional_stability(
                fuselage_width=ac.fuselage.width,
                fuselage_height=ac.fuselage.height,
                fuselage_length=ac.fuselage.length,
                wing_area=ac.wing.area,
                wingspan=ac.wing.span,
            )
            + ac.design.stability.directional.propellerDirectionalShift
        )

    @property
    def v_s1(self) -> SiValue:
        """Take-off configuration stall speed V_S1 at MTOM [m/s]."""
        ac = self.aircraft
        rho_to = isa_density(ac.constraints.performance.takeOffAltitude.si)
        return SiValue(
            math.sqrt(
                (2.0 * ac.mtom * GRAVITY)
                / (rho_to * ac.wing.area * ac.design.wing.maxTakeOffLiftCoefficient)
            ),
            "m/s",
        )

    @property
    def v_mc(self) -> SiValue:
        """Minimum control speed with one engine inoperative V_MC [m/s]."""
        return SiValue(
            self.aircraft.design.stability.directional.vmcStallSpeedFactor * self.v_s1,
            "m/s",
        )

    @property
    def single_engine_thrust(self) -> SiValue:
        """Maximum take-off thrust per engine T_eng [N]."""
        ac = self.aircraft
        return SiValue(
            ac.total_takeoff_thrust / ac.design.propulsion.numberOfEngines, "N"
        )

    @property
    def oei_yaw_moment(self) -> float:
        """Asymmetric OEI yaw moment at take-off thrust including drag margin [N*m]."""
        ac = self.aircraft
        return (
            ac.design.stability.directional.oeiDragFactor
            * self.single_engine_thrust
            * ac.design.propulsion.engineSpanwisePosition.si
        )

    def vtp_area_for_lever_arm(self, r_v: SiValue) -> tuple[SiValue, SiValue]:
        """Returns required (S_V_stability, S_V_oei) [m^2] for a given vertical tail arm r_V."""
        ac = self.aircraft
        stab = ac.design.stability.directional
        s_v_stab = calc_required_vtp_area_stability(
            min_c_n_beta=stab.minDirectionalStability,
            c_n_beta_wf=self.c_n_beta_wf,
            c_l_alpha_vtp=self.c_l_alpha_vtp,
            eta_v=stab.verticalTailEfficiency,
            vertical_tail_arm=r_v,
            wing_area=ac.wing.area,
            wingspan=ac.wing.span,
        )
        s_v_oei = calc_required_vtp_area_oei(
            single_engine_thrust=self.single_engine_thrust,
            engine_spanwise_position=ac.design.propulsion.engineSpanwisePosition.si,
            oei_drag_factor=stab.oeiDragFactor,
            v_mc=self.v_mc,
            altitude=ac.constraints.performance.takeOffAltitude.si,
            c_y_v_max=stab.verticalTailMaxSideForceCoefficient,
            vertical_tail_arm=r_v,
            eta_v=stab.verticalTailEfficiency,
        )
        return s_v_stab, s_v_oei

    @property
    def required_vtp_area_stability(self) -> SiValue:
        """Required vertical tailplane area from static directional stability [m^2]."""
        s_v_stab, _ = self.vtp_area_for_lever_arm(
            self.aircraft.design.empennage.verticalTailLeverArm.si
        )
        return s_v_stab

    @property
    def required_vtp_area_oei(self) -> SiValue:
        """Required vertical tailplane area from OEI yaw control at V_MC [m^2]."""
        _, s_v_oei = self.vtp_area_for_lever_arm(
            self.aircraft.design.empennage.verticalTailLeverArm.si
        )
        return s_v_oei

    @property
    def required_vtp_area(self) -> SiValue:
        """Governing required vertical tailplane area max(S_V_stab, S_V_oei) [m^2]."""
        s_v_stab, s_v_oei = self.vtp_area_for_lever_arm(
            self.aircraft.design.empennage.verticalTailLeverArm.si
        )
        return max(s_v_stab, s_v_oei)

    @property
    def current_vtp_area(self) -> SiValue:
        """Active vertical tailplane area S_V [m^2]."""
        return self.aircraft.empennage.vertical_tail_area

    @property
    def c_n_beta_vtp(self) -> float:
        """Vertical tailplane contribution to directional stability C_n_beta,V [1/rad]."""
        ac = self.aircraft
        return calc_vtp_directional_stability(
            c_l_alpha_vtp=self.c_l_alpha_vtp,
            eta_v=ac.design.stability.directional.verticalTailEfficiency,
            vtp_area=self.current_vtp_area,
            vertical_tail_arm=ac.design.empennage.verticalTailLeverArm.si,
            wing_area=ac.wing.area,
            wingspan=ac.wing.span,
        )

    @property
    def c_n_beta_total(self) -> float:
        """Total static directional stability derivative C_n_beta [1/rad]."""
        return self.c_n_beta_wf + self.c_n_beta_vtp

    @property
    def current_c_vt(self) -> float:
        """Current vertical tailplane volume coefficient c_VT [-]."""
        ac = self.aircraft
        return calc_vertical_tail_volume_coefficient(
            self.current_vtp_area,
            ac.design.empennage.verticalTailLeverArm.si,
            ac.wing.area,
            ac.wing.span,
        )
