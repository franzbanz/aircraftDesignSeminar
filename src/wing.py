"""Wing and aerodynamic polar design calculations for the battery-electric aircraft."""

from __future__ import annotations

import math
from pathlib import Path
from typing import TYPE_CHECKING

from data import SiValue
from formulas.aerodynamics import (
    calc_cruise_lift_coefficient,
    calc_wing_zero_lift_drag_coefficient,
)
from formulas.geometry import (
    calc_effective_half_chord_sweep,
    calc_multi_trapezoid_root_le_x,
    calc_wingspan,
)
from formulas.mass import calc_wing_mass
from openvsp_model import OPENVSP_DIR, OpenVSPWingModel

if TYPE_CHECKING:
    from data import Constraints, DesignParameters
    from reference_aircraft import ReferenceAircraft


class WingDesign:
    """Encapsulates wing geometry, calibrated wing mass, and cruise polar evaluation."""

    def __init__(
        self,
        constraints: Constraints,
        design: DesignParameters,
        ref: ReferenceAircraft,
        mtom: SiValue,
        wing_loading_design: float,
        fuselage_width: SiValue = SiValue(0.0, "m"),
        battery_mass: SiValue = SiValue(0.0, "kg"),
    ) -> None:
        self.constraints = constraints
        self.design = design
        self.ref = ref
        self.mtom = mtom
        self.wing_loading_design = wing_loading_design
        self.fuselage_width = fuselage_width
        self.battery_mass = battery_mass

    @property
    def area(self) -> SiValue:
        """Wing reference area S_W [m^2]."""
        constraint_mtom = self.constraints.performance.takeOffMassMax.si
        mtom = self.mtom if self.mtom < constraint_mtom else constraint_mtom
        return SiValue(mtom / self.wing_loading_design, "m^2")

    @property
    def span(self) -> SiValue:
        """Wingspan b_W [m], constrained to maximum allowable span."""
        b_s = calc_wingspan(self.area, self.design.wing.aspectRatio)
        return min(b_s, self.constraints.performance.wingSpanMax.si)

    @property
    def openvsp_model(self) -> OpenVSPWingModel:
        """OpenVSP 3D wing model scaled from ``vspTemplate`` to current area and span."""
        return OpenVSPWingModel(
            template_path=Path(self.design.wing.vspTemplate),
            target_area=self.area,
            target_span=self.span,
        )

    @property
    def effective_sweep_half_chord(self) -> float:
        """Area-weighted effective half-chord sweep angle across segments [deg]."""
        model = self.openvsp_model
        return calc_effective_half_chord_sweep(
            model.stations,
            model.section_sweeps_deg,
            model.section_sweep_locations,
        )

    @property
    def aspect_ratio(self) -> float:
        """Effective wing aspect ratio b_W^2 / S_W computed by OpenVSP [-]."""
        return self.openvsp_model.aspect_ratio

    @property
    def root_chord(self) -> SiValue:
        """Wing root chord c_root computed by OpenVSP [m]."""
        return self.openvsp_model.root_chord

    @property
    def mean_aerodynamic_chord(self) -> SiValue:
        """Mean aerodynamic chord c_mu computed by OpenVSP [m]."""
        return self.openvsp_model.mac

    @property
    def root_le_x(self) -> SiValue:
        """Longitudinal leading-edge position at the wing root [m]."""
        model = self.openvsp_model
        return calc_multi_trapezoid_root_le_x(
            model.stations,
            self.x_lemac,
            model.section_sweeps_deg,
            model.section_sweep_locations,
        )

    def export_openvsp(
        self,
        output_path: Path | None = None,
        export_plot3d: Path | None = None,
        vsp_dir: Path = OPENVSP_DIR,
    ) -> OpenVSPWingModel:
        """Exports the OpenVSP 3D wing model to ``.vsp3`` and Plot3D."""
        model = (
            self.openvsp_model
            if vsp_dir == OPENVSP_DIR
            else OpenVSPWingModel(
                template_path=Path(self.design.wing.vspTemplate),
                target_area=self.area,
                target_span=self.span,
                vsp_dir=vsp_dir,
            )
        )
        model.export(
            output_path=output_path,
            export_plot3d=export_plot3d,
            root_le_x=self.root_le_x,
        )
        return model

    @property
    def structural_wingspan(self) -> SiValue:
        """Structural wingspan b_s = b_W / cos(Lambda_50) adjusted for sweep [m]."""
        sweep_rad = math.radians(self.effective_sweep_half_chord)
        return SiValue(self.span / math.cos(sweep_rad), "m")

    @property
    def x_lemac(self) -> SiValue:
        """Leading edge of the Mean Aerodynamic Chord (LEMAC) station [m]."""
        return self.design.wing.leadingEdgeMeanAerodynamicChordPosition.si

    @property
    def x_ac(self) -> SiValue:
        """Wing aerodynamic center at 25% MAC [m]."""
        return SiValue(self.x_lemac + 0.25 * self.mean_aerodynamic_chord, "m")

    @property
    def cog(self) -> SiValue:
        """Wing structural center of gravity at 42% MAC [m] [Strohmayer - Flugzeugentwurf 2 | p. 131]."""
        return SiValue(self.x_lemac + 0.42 * self.mean_aerodynamic_chord, "m")

    @property
    def root_thickness(self) -> SiValue:
        """Wing thickness at root t_root = c_root * rel_thickness [m]."""
        return SiValue(self.root_chord * self.openvsp_model.root_rel_thickness, "m")

    @property
    def effective_mzfm(self) -> SiValue:
        """Effective zero-fuel mass accounting for wing-mounted battery bending relief [kg]."""
        m_bat_wing = self.design.wing.batteryWingMassFraction * self.battery_mass
        if m_bat_wing <= 0:
            return self.mtom
        y_root = self.fuselage_width / 2.0
        half_span = self.span / 2.0
        # Centroid of a quarter-ellipse: aerodynamic center of lift for elliptical distribution
        y_aero = (4.0 / (3.0 * math.pi)) * half_span
        # Lever arms relative to the wing-fuselage root attachment y_root
        r_aero = max(0.0, y_aero - y_root)
        r_bat = max(0.0, self.design.wing.batterySpanwisePosition.si - y_root)
        # Ratio of battery relief moment to lift bending moment at wing root
        kappa_bat = r_bat / r_aero if r_aero > 0 else 0.0
        return SiValue(max(0.0, self.mtom - kappa_bat * m_bat_wing), "kg")

    def _calc_calibrated_mass(self, mzfm: SiValue) -> SiValue:
        raw = calc_wing_mass(
            mzfm=mzfm,
            b_s=self.structural_wingspan,
            n_ult=self.design.assumptions.limitLoad * 1.5,
            d_root=self.root_thickness,
            s_w=self.area,
            delta_m_F=self.design.wing.wingMassPenaltyFactor.value,
        )
        return SiValue(
            raw * self.ref.wing_calibration_factor * self.design.wing.technologyFactor,
            "kg",
        )

    @property
    def unrelieved_mass(self) -> SiValue:
        """Calibrated wing structural mass without battery bending relief [kg]."""
        return self._calc_calibrated_mass(self.mtom)

    @property
    def mass(self) -> SiValue:
        """Calibrated wing structural mass [kg]."""
        return self._calc_calibrated_mass(self.effective_mzfm)

    @property
    def bending_relief_factor(self) -> float:
        """Effective wing bending relief factor resulting from wing battery mass and spanwise lever arm [-]."""
        if self.effective_mzfm >= self.mtom:
            return 0.0
        return 1.0 - self.mass / self.unrelieved_mass

    @property
    def wing_zero_lift_drag_coefficient(self) -> float:
        """Zero-lift drag coefficient of the new wing c_W0,wing [-]."""
        return calc_wing_zero_lift_drag_coefficient(
            velocity=self.design.mission.cruiseSpeedTAS.si,
            altitude=self.design.mission.cruiseAltitude.si,
            mean_aerodynamic_chord=self.mean_aerodynamic_chord,
            rel_thickness=self.openvsp_model.mean_rel_thickness,
            sweep_deg=self.effective_sweep_half_chord,
        )

    @property
    def zero_lift_drag_coefficient(self) -> float:
        """Total aircraft zero-lift drag coefficient c_W0 referenced to new wing area S_W [-]."""
        # TODO: Account for increased zero-lift drag of enlarged empennage surfaces (S_HTP, S_VTP)
        c_w0_rest_ref = (
            self.ref.zero_lift_drag_coefficient
            - self.ref.wing_zero_lift_drag_coefficient
        )
        s_w_ref = self.ref.data.dimensions.wingArea.si
        return self.wing_zero_lift_drag_coefficient + c_w0_rest_ref * (
            s_w_ref / self.area
        )

    @property
    def cruise_lift_coefficient(self) -> float:
        """Cruise lift coefficient C_L = (m_0 / S) * g / q [-]."""
        return calc_cruise_lift_coefficient(
            self.wing_loading_design,
            self.design.mission.cruiseSpeedTAS.si,
            self.design.mission.cruiseAltitude.si,
        )

    @property
    def induced_drag_coefficient(self) -> float:
        """Cruise induced drag coefficient c_Wi = C_L^2 / (pi * AR * e) [-]."""
        return (self.cruise_lift_coefficient**2) / (
            math.pi * self.aspect_ratio * self.design.aerodynamics.oswaldFactor
        )

    @property
    def cruise_drag_coefficient(self) -> float:
        """Total cruise drag coefficient C_D = c_W0 + c_Wi [-]."""
        return self.zero_lift_drag_coefficient + self.induced_drag_coefficient

    @property
    def lift_to_drag_cruise(self) -> float:
        """Cruise lift-to-drag ratio L/D = C_L / C_D [-]."""
        override = self.design.aerodynamics.liftToDragRatioCruise
        if override == "reference":
            return self.ref.data.aerodynamics.liftToDragRatioCruise
        if isinstance(override, str):
            msg = (
                f"Unknown liftToDragRatioCruise: '{override}'. "
                "Expected null, 'reference', or a [value, ''] pair."
            )
            raise ValueError(msg)
        if override is not None:
            return override
        return self.cruise_lift_coefficient / self.cruise_drag_coefficient
