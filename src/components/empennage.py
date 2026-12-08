"""Empennage sizing and calibrated mass estimation for the battery-electric aircraft."""

from __future__ import annotations

from typing import TYPE_CHECKING

from components.openvsp_model import (
    EmpennageTemplateSpec,
    TailTemplateSpec,
    read_empennage_template_spec,
)
from data import SiValue
from formulas.aerodynamics import calc_tailplane_drag_area
from formulas.geometry import (
    calc_horizontal_tail_area,
    calc_trapezoid_mac,
    calc_vertical_tail_area,
)
from formulas.mass import (
    calc_empennage_mass,
    calc_tailplane_mass,
)

if TYPE_CHECKING:
    from analysis.reference_aircraft import ReferenceAircraft
    from components.fuselage import FuselageDesign
    from components.wing import WingDesign
    from data import DesignParameters, UnitValue


class EmpennageDesign:
    """Encapsulates horizontal and vertical tailplane sizing and calibrated mass."""

    def __init__(
        self,
        design: DesignParameters,
        ref: ReferenceAircraft,
        wing: WingDesign,
        fuselage: FuselageDesign,
    ) -> None:
        self.design = design
        self.ref = ref
        self.wing = wing
        self.fuselage = fuselage

    @property
    def _template_spec(self) -> EmpennageTemplateSpec:
        return read_empennage_template_spec(
            self.wing.openvsp_model._resolve_template_path(),
            self.wing.openvsp_model.vsp_dir,
        )

    @property
    def htp_spec(self) -> TailTemplateSpec:
        """HTP planform and placement spec read from the OpenVSP template."""
        return self._template_spec.htp

    @property
    def vtp_spec(self) -> TailTemplateSpec:
        """VTP planform and placement spec read from the OpenVSP template."""
        return self._template_spec.vtp

    @staticmethod
    def _resolve_volume_coefficient(
        setting: UnitValue | str | None,
        reference_value: float,
        initial_value: UnitValue,
        field_name: str,
    ) -> float:
        """Resolves a tailplane volume coefficient from None (initialSizing), 'reference', or a fixed value."""
        if setting is None:
            return initial_value.value
        if setting == "reference":
            return reference_value
        if isinstance(setting, str):
            msg = (
                f"Unknown {field_name}: '{setting}'. "
                "Expected null, 'reference', or a [value, ''] pair."
            )
            raise ValueError(msg)
        return setting.value

    @property
    def horizontal_volume_coefficient(self) -> float:
        """Resolved horizontal tailplane volume coefficient c_HT [-]."""
        return self._resolve_volume_coefficient(
            self.design.empennage.horizontalVolumeCoefficient,
            self.ref.horizontal_tail_volume_coefficient,
            self.design.initialSizing.horizontalVolumeCoefficient,
            "horizontalVolumeCoefficient",
        )

    @property
    def vertical_volume_coefficient(self) -> float:
        """Resolved vertical tailplane volume coefficient c_VT [-]."""
        return self._resolve_volume_coefficient(
            self.design.empennage.verticalVolumeCoefficient,
            self.ref.vertical_tail_volume_coefficient,
            self.design.initialSizing.verticalVolumeCoefficient,
            "verticalVolumeCoefficient",
        )

    @property
    def x_htp_ac(self) -> SiValue:
        """Aerodynamic center of the horizontal tailplane anchored to fuselage rear [m]."""
        return SiValue(self.fuselage.length - self.htp_spec.tail_cone_offset, "m")

    @property
    def x_vtp_ac(self) -> SiValue:
        """Aerodynamic center of the vertical tailplane anchored to fuselage rear [m]."""
        return SiValue(self.fuselage.length - self.vtp_spec.tail_cone_offset, "m")

    @property
    def horizontal_tail_lever_arm(self) -> SiValue:
        """Dynamic horizontal tail lever arm r_H = x_htp_ac - wing.x_ac [m]."""
        return SiValue(self.x_htp_ac - self.wing.x_ac, "m")

    @property
    def vertical_tail_lever_arm(self) -> SiValue:
        """Dynamic vertical tail lever arm r_V = x_vtp_ac - wing.x_ac [m]."""
        return SiValue(self.x_vtp_ac - self.wing.x_ac, "m")

    @property
    def horizontal_tail_area(self) -> SiValue:
        """Horizontal tailplane area S_HTP scaled via volume coefficient [m^2]."""
        return calc_horizontal_tail_area(
            self.horizontal_volume_coefficient,
            self.horizontal_tail_lever_arm,
            self.wing.area,
            self.wing.mean_aerodynamic_chord,
        )

    @property
    def vertical_tail_area(self) -> SiValue:
        """Vertical tailplane area S_VTP scaled via volume coefficient [m^2]."""
        return calc_vertical_tail_area(
            self.vertical_volume_coefficient,
            self.vertical_tail_lever_arm,
            self.wing.area,
            self.wing.span,
        )

    @property
    def horizontal_tail_mac(self) -> SiValue:
        """Horizontal tailplane mean aerodynamic chord c_mu,HTP [m]."""
        return calc_trapezoid_mac(
            area=self.horizontal_tail_area,
            aspect_ratio=self.htp_spec.aspect_ratio,
            taper_ratio=self.htp_spec.taper_ratio,
        )

    @property
    def vertical_tail_mac(self) -> SiValue:
        """Vertical tailplane mean aerodynamic chord c_mu,VTP [m]."""
        return calc_trapezoid_mac(
            area=self.vertical_tail_area,
            aspect_ratio=self.vtp_spec.aspect_ratio,
            taper_ratio=self.vtp_spec.taper_ratio,
        )

    @property
    def htp_cog(self) -> SiValue:
        """Horizontal tailplane center of gravity at 42% HTP MAC [m] [Torenbeek - Synthesis of Subsonic Airplane Design | p. 294, Table 8-15] / [Strohmayer - Flugzeugentwurf 2 | p. 131]."""
        return SiValue(self.x_htp_ac + 0.17 * self.horizontal_tail_mac, "m")

    @property
    def vtp_cog(self) -> SiValue:
        """Vertical tailplane center of gravity at 42% VTP MAC [m] [Torenbeek - Synthesis of Subsonic Airplane Design | p. 294, Table 8-15] / [Strohmayer - Flugzeugentwurf 2 | p. 131]."""
        return SiValue(self.x_vtp_ac + 0.17 * self.vertical_tail_mac, "m")

    def _calibrate_mass(self, raw: SiValue) -> SiValue:
        """Applies reference calibration and composite technology factor [kg]."""
        return SiValue(
            raw
            * self.ref.empennage_calibration_factor
            * self.design.empennage.technologyFactor,
            "kg",
        )

    @property
    def horizontal_tail_mass(self) -> SiValue:
        """Calibrated horizontal tailplane mass [kg]."""
        if self.design.empennage.massMethod == "transport":
            v_d = SiValue(1.25 * self.design.mission.cruiseSpeedTAS.si, "m/s")
            return self._calibrate_mass(
                calc_tailplane_mass(
                    v_d,
                    self.horizontal_tail_area,
                    phi_50_deg=self.htp_spec.sweep_half_chord_deg,
                )
            )
        s_htp = self.horizontal_tail_area
        s_vtp = self.vertical_tail_area
        return SiValue(self.mass * (s_htp / (s_htp + s_vtp)), "kg")

    @property
    def vertical_tail_mass(self) -> SiValue:
        """Calibrated vertical tailplane mass [kg]."""
        if self.design.empennage.massMethod == "transport":
            v_d = SiValue(1.25 * self.design.mission.cruiseSpeedTAS.si, "m/s")
            return self._calibrate_mass(
                calc_tailplane_mass(
                    v_d,
                    self.vertical_tail_area,
                    phi_50_deg=self.vtp_spec.sweep_half_chord_deg,
                )
            )
        s_htp = self.horizontal_tail_area
        s_vtp = self.vertical_tail_area
        return SiValue(self.mass * (s_vtp / (s_htp + s_vtp)), "kg")

    @property
    def mass(self) -> SiValue:
        """Calibrated total empennage mass [kg]."""
        method = self.design.empennage.massMethod
        if method == "transport":
            return SiValue(self.horizontal_tail_mass + self.vertical_tail_mass, "kg")
        if method == "small":
            n_ult = self.design.assumptions.limitLoad * 1.5
            return self._calibrate_mass(
                calc_empennage_mass(
                    n_ult, self.horizontal_tail_area, self.vertical_tail_area
                )
            )
        msg = f"Unknown empennage massMethod: '{method}'. Expected 'transport' or 'small'."
        raise ValueError(msg)

    @property
    def horizontal_tail_drag_area(self) -> SiValue:
        """Horizontal tailplane parasite drag area f_HTP [m^2]."""
        return calc_tailplane_drag_area(
            velocity=self.design.mission.cruiseSpeedTAS.si,
            altitude=self.design.mission.cruiseAltitude.si,
            area=self.horizontal_tail_area,
            aspect_ratio=self.htp_spec.aspect_ratio,
            taper_ratio=self.htp_spec.taper_ratio,
            rel_thickness=self.htp_spec.rel_thickness,
            sweep_deg=self.htp_spec.sweep_half_chord_deg,
        )

    @property
    def vertical_tail_drag_area(self) -> SiValue:
        """Vertical tailplane parasite drag area f_VTP [m^2]."""
        return calc_tailplane_drag_area(
            velocity=self.design.mission.cruiseSpeedTAS.si,
            altitude=self.design.mission.cruiseAltitude.si,
            area=self.vertical_tail_area,
            aspect_ratio=self.vtp_spec.aspect_ratio,
            taper_ratio=self.vtp_spec.taper_ratio,
            rel_thickness=self.vtp_spec.rel_thickness,
            sweep_deg=self.vtp_spec.sweep_half_chord_deg,
        )

    @property
    def drag_area(self) -> SiValue:
        """Total empennage (HTP + VTP) parasite drag area f_empennage [m^2]."""
        return SiValue(
            self.horizontal_tail_drag_area + self.vertical_tail_drag_area, "m^2"
        )
