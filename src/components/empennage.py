"""Empennage sizing and calibrated mass estimation for the battery-electric aircraft."""

from __future__ import annotations

from typing import TYPE_CHECKING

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
    from components.wing import WingDesign
    from data import DesignParameters, UnitValue


class EmpennageDesign:
    """Encapsulates horizontal and vertical tailplane sizing and calibrated mass."""

    def __init__(
        self,
        design: DesignParameters,
        ref: ReferenceAircraft,
        wing: WingDesign,
        vertical_tail_area_stability: SiValue | None = None,
    ) -> None:
        self.design = design
        self.ref = ref
        self.wing = wing
        self._vertical_tail_area_stability = (
            vertical_tail_area_stability
            if self.design.empennage.verticalVolumeCoefficient == "stability"
            else None
        )

    @staticmethod
    def _resolve_volume_coefficient(
        setting: UnitValue | str,
        reference_value: float,
        field_name: str,
    ) -> float:
        """Resolves a tailplane volume coefficient from 'reference' or an explicit value."""
        if setting == "reference":
            return reference_value
        if isinstance(setting, str):
            msg = (
                f"Unknown {field_name}: '{setting}'. "
                "Expected 'reference' or a [value, ''] pair."
            )
            raise ValueError(msg)
        return setting

    @property
    def horizontal_tail_area(self) -> SiValue:
        """Horizontal tailplane area S_HTP scaled via volume coefficient [m^2]."""
        c_ht = self._resolve_volume_coefficient(
            self.design.empennage.horizontalVolumeCoefficient,
            self.ref.horizontal_tail_volume_coefficient,
            "horizontalVolumeCoefficient",
        )
        r_h = self.design.empennage.horizontalTailLeverArm.si
        return calc_horizontal_tail_area(
            c_ht, r_h, self.wing.area, self.wing.mean_aerodynamic_chord
        )

    @property
    def vertical_tail_area(self) -> SiValue:
        """Vertical tailplane area S_VTP from directional stability or volume coefficient [m^2]."""
        if self.design.empennage.verticalVolumeCoefficient == "stability":
            if self._vertical_tail_area_stability is None:
                msg = (
                    "verticalVolumeCoefficient='stability' requires "
                    "vertical_tail_area_stability to be provided."
                )
                raise ValueError(msg)
            return self._vertical_tail_area_stability
        c_vt = self._resolve_volume_coefficient(
            self.design.empennage.verticalVolumeCoefficient,
            self.ref.vertical_tail_volume_coefficient,
            "verticalVolumeCoefficient",
        )
        r_v = self.design.empennage.verticalTailLeverArm.si
        return calc_vertical_tail_area(c_vt, r_v, self.wing.area, self.wing.span)

    @property
    def horizontal_tail_mac(self) -> SiValue:
        """Horizontal tailplane mean aerodynamic chord c_mu,HTP [m]."""
        return calc_trapezoid_mac(
            area=self.horizontal_tail_area,
            aspect_ratio=self.design.empennage.horizontalTailAspectRatio,
            taper_ratio=self.design.empennage.horizontalTailTaperRatio,
        )

    @property
    def vertical_tail_mac(self) -> SiValue:
        """Vertical tailplane mean aerodynamic chord c_mu,VTP [m]."""
        return calc_trapezoid_mac(
            area=self.vertical_tail_area,
            aspect_ratio=self.design.empennage.verticalTailAspectRatio,
            taper_ratio=self.design.empennage.verticalTailTaperRatio,
        )

    @property
    def x_htp_ac(self) -> SiValue:
        """Aerodynamic center of the horizontal tailplane at 25% HTP MAC [m]."""
        return SiValue(
            self.wing.x_ac + self.design.empennage.horizontalTailLeverArm.si, "m"
        )

    @property
    def htp_cog(self) -> SiValue:
        """Horizontal tailplane center of gravity at 42% HTP MAC [m] [Torenbeek - Synthesis of Subsonic Airplane Design | p. 294, Table 8-15] / [Strohmayer - Flugzeugentwurf 2 | p. 131]."""
        return SiValue(self.x_htp_ac + 0.17 * self.horizontal_tail_mac, "m")

    @property
    def vtp_cog(self) -> SiValue:
        """Vertical tailplane center of gravity at 42% VTP MAC [m] [Torenbeek - Synthesis of Subsonic Airplane Design | p. 294, Table 8-15] / [Strohmayer - Flugzeugentwurf 2 | p. 131]."""
        return SiValue(
            self.wing.x_ac
            + self.design.empennage.verticalTailLeverArm.si
            + 0.17 * self.vertical_tail_mac,
            "m",
        )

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
                    phi_50_deg=self.design.empennage.horizontalTailSweepHalfChord,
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
                    phi_50_deg=self.design.empennage.verticalTailSweepHalfChord,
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
            aspect_ratio=self.design.empennage.horizontalTailAspectRatio,
            taper_ratio=self.design.empennage.horizontalTailTaperRatio,
            rel_thickness=self.design.empennage.horizontalTailRelThickness,
            sweep_deg=self.design.empennage.horizontalTailSweepHalfChord,
        )

    @property
    def vertical_tail_drag_area(self) -> SiValue:
        """Vertical tailplane parasite drag area f_VTP [m^2]."""
        return calc_tailplane_drag_area(
            velocity=self.design.mission.cruiseSpeedTAS.si,
            altitude=self.design.mission.cruiseAltitude.si,
            area=self.vertical_tail_area,
            aspect_ratio=self.design.empennage.verticalTailAspectRatio,
            taper_ratio=self.design.empennage.verticalTailTaperRatio,
            rel_thickness=self.design.empennage.verticalTailRelThickness,
            sweep_deg=self.design.empennage.verticalTailSweepHalfChord,
        )

    @property
    def drag_area(self) -> SiValue:
        """Total empennage (HTP + VTP) parasite drag area f_empennage [m^2]."""
        return SiValue(
            self.horizontal_tail_drag_area + self.vertical_tail_drag_area, "m^2"
        )
