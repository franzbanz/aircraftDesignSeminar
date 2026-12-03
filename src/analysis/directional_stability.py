"""Directional static stability and One-Engine-Inoperative (OEI) VTP sizing analysis."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from constants import GRAVITY, isa_density
from data import SiValue, UnitValue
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
    from analysis.reference_aircraft import ReferenceAircraft
    from data.design_parameters import DesignDirectionalStabilityParameters


@dataclass(frozen=True)
class DirectionalStabilityInputs:
    """Normalized aircraft parameters required for directional stability and OEI sizing."""

    label: str
    sizing_label: str
    cruise_speed: SiValue
    cruise_altitude: SiValue
    takeoff_altitude: SiValue
    mtom: SiValue
    wing_area: SiValue
    wingspan: SiValue
    max_takeoff_cl: float
    fuselage_width: SiValue
    fuselage_height: SiValue
    fuselage_length: SiValue
    vtp_area: SiValue
    vtp_aspect_ratio: float
    vtp_sweep_half_chord_deg: float
    vtp_lever_arm: SiValue
    single_engine_thrust: SiValue
    engine_spanwise_position: SiValue
    stability_params: DesignDirectionalStabilityParameters
    min_c_n_beta: float | None
    ref_c_vt: float
    ref_vtp_area: SiValue


def _parse_min_c_n_beta(setting: UnitValue | str) -> float | None:
    """Parses minDirectionalStability ('reference' -> None, or explicit [value, ''])."""
    if setting == "reference":
        return None
    if isinstance(setting, str):
        msg = (
            f"Unknown minDirectionalStability: '{setting}'. "
            "Expected 'reference' or a [value, ''] pair."
        )
        raise ValueError(msg)
    return setting


class DirectionalStabilityAnalyzer:
    """Analyzes directional static stability C_n_beta and OEI yaw-control VTP sizing."""

    def __init__(self, inputs: DirectionalStabilityInputs) -> None:
        self.inputs = inputs

    @classmethod
    def from_aircraft(cls, aircraft: BatteryAircraft) -> DirectionalStabilityAnalyzer:
        """Builds an analyzer from a designed ``BatteryAircraft`` instance."""
        vtp_area = (
            aircraft.empennage.vertical_tail_area
            if hasattr(aircraft, "empennage")
            else SiValue(0.0, "m^2")
        )
        sizing_label = (
            "Stability-Sized"
            if aircraft.design.empennage.verticalVolumeCoefficient == "stability"
            else "Volume-Scaled"
        )
        single_engine_thrust = SiValue(
            aircraft.total_takeoff_thrust / aircraft.design.propulsion.numberOfEngines,
            "N",
        )
        parsed_min = _parse_min_c_n_beta(
            aircraft.design.stability.directional.minDirectionalStability
        )
        min_c_n_beta = (
            aircraft.ref.directional_stability.c_n_beta_total
            if parsed_min is None
            else parsed_min
        )
        max_takeoff_cl = (
            aircraft.aerodynamics.c_l_max_takeoff
            if hasattr(aircraft, "aerodynamics")
            else (
                aircraft.design.wing.maxTakeOffLiftCoefficient
                if aircraft.design.wing.maxTakeOffLiftCoefficient is not None
                else aircraft.design.initialSizing.maxTakeOffLiftCoefficient
            )
        )
        return cls(
            DirectionalStabilityInputs(
                label="Battery-Electric Aircraft",
                sizing_label=sizing_label,
                cruise_speed=aircraft.design.mission.cruiseSpeedTAS.si,
                cruise_altitude=aircraft.design.mission.cruiseAltitude.si,
                takeoff_altitude=aircraft.constraints.performance.takeOffAltitude.si,
                mtom=aircraft.mtom,
                wing_area=aircraft.wing.area,
                wingspan=aircraft.wing.span,
                max_takeoff_cl=max_takeoff_cl,
                fuselage_width=aircraft.fuselage.width,
                fuselage_height=aircraft.fuselage.height,
                fuselage_length=aircraft.fuselage.length,
                vtp_area=vtp_area,
                vtp_aspect_ratio=aircraft.design.empennage.verticalTailAspectRatio,
                vtp_sweep_half_chord_deg=aircraft.design.empennage.verticalTailSweepHalfChord,
                vtp_lever_arm=aircraft.design.empennage.verticalTailLeverArm.si,
                single_engine_thrust=single_engine_thrust,
                engine_spanwise_position=aircraft.design.propulsion.engineSpanwisePosition.si,
                stability_params=aircraft.design.stability.directional,
                min_c_n_beta=min_c_n_beta,
                ref_c_vt=aircraft.ref.vertical_tail_volume_coefficient,
                ref_vtp_area=aircraft.ref.data.dimensions.verticalTailArea.si,
            )
        )

    @classmethod
    def from_reference(
        cls,
        ref: ReferenceAircraft,
        takeoff_altitude: SiValue = SiValue(0.0, "m"),
    ) -> DirectionalStabilityAnalyzer:
        """Builds an analyzer for the Dornier 228 reference aircraft."""
        dims = ref.data.dimensions
        assump = ref.data.assumptions
        rho_to = isa_density(takeoff_altitude)
        v_s1 = SiValue(
            math.sqrt(
                (2.0 * ref.data.mass.takeOffMassMax.si * GRAVITY)
                / (rho_to * dims.wingArea.si * assump.maxTakeOffLiftCoefficient)
            ),
            "m/s",
        )
        v_to = SiValue(1.1 * v_s1, "m/s")
        single_engine_thrust = SiValue(
            (ref.data.propulsion.engineTakeOffPower.si * ref.design.propulsion.etaPropTakeOff)
            / v_to,
            "N",
        )
        return cls(
            DirectionalStabilityInputs(
                label="Dornier 228 (Reference)",
                sizing_label="Reference",
                cruise_speed=ref.data.mission.cruiseSpeedTAS.si,
                cruise_altitude=ref.data.mission.cruiseAltitude.si,
                takeoff_altitude=takeoff_altitude,
                mtom=ref.data.mass.takeOffMassMax.si,
                wing_area=dims.wingArea.si,
                wingspan=dims.wingspan.si,
                max_takeoff_cl=assump.maxTakeOffLiftCoefficient,
                fuselage_width=dims.fuselageWidth.si,
                fuselage_height=dims.fuselageHeight.si,
                fuselage_length=dims.fuselageLength.si,
                vtp_area=dims.verticalTailArea.si,
                vtp_aspect_ratio=assump.verticalTailAspectRatio,
                vtp_sweep_half_chord_deg=assump.verticalTailSweepHalfChord,
                vtp_lever_arm=ref.vertical_tail_lever_arm,
                single_engine_thrust=single_engine_thrust,
                engine_spanwise_position=assump.engineSpanwisePosition.si,
                stability_params=ref.design.stability.directional,
                min_c_n_beta=_parse_min_c_n_beta(
                    ref.design.stability.directional.minDirectionalStability
                ),
                ref_c_vt=ref.vertical_tail_volume_coefficient,
                ref_vtp_area=dims.verticalTailArea.si,
            )
        )

    @property
    def c_l_alpha_vtp(self) -> float:
        """Vertical tailplane lift-curve slope C_L_alpha,V [1/rad]."""
        inp = self.inputs
        mach_cruise = calc_mach_number(inp.cruise_speed, inp.cruise_altitude)
        # Effective VTP aspect ratio includes ~55% fuselage/HTP endplate factor [Raymer (2018) | p. 619]
        ar_v_eff = 1.55 * inp.vtp_aspect_ratio
        return calc_lift_curve_slope(
            ar_v_eff,
            mach_cruise,
            sweep_half_chord_deg=inp.vtp_sweep_half_chord_deg,
        )

    @property
    def c_n_beta_wf(self) -> float:
        """Wing-fuselage-propeller destabilizing yaw derivative C_n_beta,wf [1/rad]."""
        inp = self.inputs
        return (
            calc_fuselage_directional_stability(
                fuselage_width=inp.fuselage_width,
                fuselage_height=inp.fuselage_height,
                fuselage_length=inp.fuselage_length,
                wing_area=inp.wing_area,
                wingspan=inp.wingspan,
            )
            + inp.stability_params.propellerDirectionalShift
        )

    @property
    def v_s1(self) -> SiValue:
        """Take-off configuration stall speed V_S1 at MTOM [m/s]."""
        inp = self.inputs
        rho_to = isa_density(inp.takeoff_altitude)
        return SiValue(
            math.sqrt(
                (2.0 * inp.mtom * GRAVITY)
                / (rho_to * inp.wing_area * inp.max_takeoff_cl)
            ),
            "m/s",
        )

    @property
    def v_mc(self) -> SiValue:
        """Minimum control speed with one engine inoperative V_MC [m/s]."""
        return SiValue(
            self.inputs.stability_params.vmcStallSpeedFactor * self.v_s1,
            "m/s",
        )

    @property
    def single_engine_thrust(self) -> SiValue:
        """Maximum take-off thrust per engine T_eng [N]."""
        return self.inputs.single_engine_thrust

    @property
    def oei_yaw_moment(self) -> float:
        """Asymmetric OEI yaw moment at take-off thrust including drag margin [N*m]."""
        inp = self.inputs
        return (
            inp.stability_params.oeiDragFactor
            * self.single_engine_thrust
            * inp.engine_spanwise_position
        )

    @property
    def min_c_n_beta(self) -> float:
        """Resolved minimum required directional stability C_n_beta [1/rad]."""
        if self.inputs.min_c_n_beta is None:
            return self.c_n_beta_total
        return self.inputs.min_c_n_beta

    def vtp_area_for_lever_arm(self, r_v: SiValue) -> tuple[SiValue, SiValue]:
        """Returns required (S_V_stability, S_V_oei) [m^2] for a given vertical tail arm r_V."""
        inp = self.inputs
        stab = inp.stability_params
        s_v_stab = calc_required_vtp_area_stability(
            min_c_n_beta=self.min_c_n_beta,
            c_n_beta_wf=self.c_n_beta_wf,
            c_l_alpha_vtp=self.c_l_alpha_vtp,
            eta_v=stab.verticalTailEfficiency,
            vertical_tail_arm=r_v,
            wing_area=inp.wing_area,
            wingspan=inp.wingspan,
        )
        s_v_oei = calc_required_vtp_area_oei(
            single_engine_thrust=self.single_engine_thrust,
            engine_spanwise_position=inp.engine_spanwise_position,
            oei_drag_factor=stab.oeiDragFactor,
            v_mc=self.v_mc,
            altitude=inp.takeoff_altitude,
            c_y_v_max=stab.verticalTailMaxSideForceCoefficient,
            vertical_tail_arm=r_v,
            eta_v=stab.verticalTailEfficiency,
        )
        return s_v_stab, s_v_oei

    @property
    def required_vtp_area_stability(self) -> SiValue:
        """Required vertical tailplane area from static directional stability [m^2]."""
        s_v_stab, _ = self.vtp_area_for_lever_arm(self.inputs.vtp_lever_arm)
        return s_v_stab

    @property
    def required_vtp_area_oei(self) -> SiValue:
        """Required vertical tailplane area from OEI yaw control at V_MC [m^2]."""
        _, s_v_oei = self.vtp_area_for_lever_arm(self.inputs.vtp_lever_arm)
        return s_v_oei

    @property
    def required_vtp_area(self) -> SiValue:
        """Governing required vertical tailplane area max(S_V_stab, S_V_oei) [m^2]."""
        s_v_stab, s_v_oei = self.vtp_area_for_lever_arm(self.inputs.vtp_lever_arm)
        return max(s_v_stab, s_v_oei)

    @property
    def current_vtp_area(self) -> SiValue:
        """Active vertical tailplane area S_V [m^2]."""
        return self.inputs.vtp_area

    @property
    def c_n_beta_vtp(self) -> float:
        """Vertical tailplane contribution to directional stability C_n_beta,V [1/rad]."""
        inp = self.inputs
        return calc_vtp_directional_stability(
            c_l_alpha_vtp=self.c_l_alpha_vtp,
            eta_v=inp.stability_params.verticalTailEfficiency,
            vtp_area=self.current_vtp_area,
            vertical_tail_arm=inp.vtp_lever_arm,
            wing_area=inp.wing_area,
            wingspan=inp.wingspan,
        )

    @property
    def c_n_beta_total(self) -> float:
        """Total static directional stability derivative C_n_beta [1/rad]."""
        return self.c_n_beta_wf + self.c_n_beta_vtp

    @property
    def current_c_vt(self) -> float:
        """Current vertical tailplane volume coefficient c_VT [-]."""
        inp = self.inputs
        return calc_vertical_tail_volume_coefficient(
            self.current_vtp_area,
            inp.vtp_lever_arm,
            inp.wing_area,
            inp.wingspan,
        )
