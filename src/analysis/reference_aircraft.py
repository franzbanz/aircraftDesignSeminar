"""Reference aircraft model (Dornier 228) with datasheet parameters and derived calculations.

Combines catalog specifications from ``reference_aircraft.json`` with derived geometry,
tail volume coefficients, cruise aerodynamics, and component mass calibration factors.
The reference airframe is certified as "all-metal construction" (EASA TCDS No. A.359, Section B.III, Item 2, p. 13).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import TYPE_CHECKING

from data import SiValue
from data.loader import load_reference_aircraft_data
from data.reference_aircraft import ReferenceAircraftData

if TYPE_CHECKING:
    from data.design_parameters import DesignParameters
from formulas.aerodynamics import (
    calc_cruise_lift_coefficient,
    calc_fuselage_drag_area,
    calc_pylon_drag_area,
    calc_tailplane_drag_area,
    calc_wing_drag_area,
)
from formulas.geometry import (
    calc_aspect_ratio,
    calc_exposed_wing_area,
    calc_fuselage_wetted_area,
    calc_horizontal_tail_volume_coefficient,
    calc_vertical_tail_volume_coefficient,
)
from formulas.mass import (
    calc_empennage_mass,
    calc_empennage_mass_transport,
    calc_fuselage_mass,
    calc_landing_gear_mass,
    calc_pylons_mass,
    calc_systems_mass,
    calc_wing_mass,
)


class ReferenceAircraft:
    """Reference aircraft (Dornier 228) with catalog parameters and derived properties."""

    def __init__(
        self,
        data: ReferenceAircraftData,
        design: DesignParameters,
    ) -> None:
        self.data = data
        self.design = design

    @property
    def aspect_ratio(self) -> float:
        """Wing aspect ratio AR = b_W^2 / S_W [-]."""
        return calc_aspect_ratio(
            self.data.dimensions.wingspan.si, self.data.dimensions.wingArea.si
        )

    @property
    def mean_aerodynamic_chord(self) -> SiValue:
        """Mean aerodynamic chord c_mu [m]."""
        return self.data.dimensions.meanAerodynamicChord.si

    @property
    def wing_root_thickness(self) -> SiValue:
        """Wing thickness at root t_root = c_root * rel_thickness [m]."""
        return SiValue(
            self.data.dimensions.wingRootChord.si
            * self.data.assumptions.relWingThickness,
            "m",
        )

    @property
    def structural_wingspan(self) -> SiValue:
        """Structural wingspan b_s adjusted for sweep [m]."""
        sweep_rad = math.radians(self.data.assumptions.wingSweepHalfChord)
        return SiValue(self.data.dimensions.wingspan.si / math.cos(sweep_rad), "m")

    @property
    def fuselage_wetted_area(self) -> SiValue:
        """Fuselage wetted surface area S_O for rounded rectangular box [m^2]."""
        b_r = self.data.dimensions.fuselageWidth.si
        h_r = self.data.dimensions.fuselageHeight.si
        l_r = self.data.dimensions.fuselageLength.si
        corner_radius = min(0.20, 0.15 * min(b_r, h_r))
        frontal_area = b_r * h_r - (4.0 - math.pi) * (corner_radius**2)
        d_equiv = math.sqrt(4.0 * frontal_area / math.pi)
        perimeter = SiValue(
            2.0 * (b_r + h_r) - (8.0 - 2.0 * math.pi) * corner_radius,
            "m",
        )
        return calc_fuselage_wetted_area(perimeter, l_r, l_r / d_equiv)

    @property
    def horizontal_tail_lever_arm(self) -> SiValue:
        """Horizontal tail lever arm r_H [m]."""
        return self.data.assumptions.horizontalTailLeverArm.si

    @property
    def vertical_tail_lever_arm(self) -> SiValue:
        """Vertical tail lever arm r_V [m]."""
        return self.data.assumptions.verticalTailLeverArm.si

    @property
    def horizontal_tail_volume_coefficient(self) -> float:
        """Horizontal tail volume coefficient c_HT [-]."""
        return calc_horizontal_tail_volume_coefficient(
            self.data.dimensions.horizontalTailArea.si,
            self.horizontal_tail_lever_arm,
            self.data.dimensions.wingArea.si,
            self.mean_aerodynamic_chord,
        )

    @property
    def vertical_tail_volume_coefficient(self) -> float:
        """Vertical tail volume coefficient c_VT [-]."""
        return calc_vertical_tail_volume_coefficient(
            self.data.dimensions.verticalTailArea.si,
            self.vertical_tail_lever_arm,
            self.data.dimensions.wingArea.si,
            self.data.dimensions.wingspan.si,
        )

    @property
    def ultimate_load_factor(self) -> float:
        """Ultimate load factor n_ult = 1.5 * n_max [-]."""
        return 1.5 * self.data.assumptions.limitLoad.si

    @property
    def design_diving_speed(self) -> SiValue:
        """Design diving speed v_D = 1.25 * v_cruise [m/s]."""
        return SiValue(1.25 * self.data.mission.cruiseSpeedTAS.si, "m/s")

    @property
    def cruise_lift_coefficient(self) -> float:
        """Cruise lift coefficient c_A,cruise [-] (stationary horizontal flight: L = W = m_ref * g)."""
        wing_loading = (
            self.data.fuel.referenceMass.si / self.data.dimensions.wingArea.si
        )
        return calc_cruise_lift_coefficient(
            wing_loading,
            self.data.mission.cruiseSpeedTAS.si,
            self.data.mission.cruiseAltitude.si,
        )

    @property
    def induced_drag_coefficient(self) -> float:
        """Induced drag coefficient c_Wi [-] (c_Wi = c_A^2 / (pi * AR * e))."""
        return (self.cruise_lift_coefficient**2) / (
            math.pi * self.aspect_ratio * self.data.assumptions.oswaldFactor
        )

    @property
    def zero_lift_drag_coefficient(self) -> float:
        """Total zero-lift drag coefficient c_W0 [-] from reference polar at C_L = 0."""
        return self.data.aerodynamics.zeroLiftDragCoefficient

    def drag_coefficient_from_polar(self, c_l: float) -> float:
        """Calculates drag coefficient C_D(C_L) = C_D0 + C_L^2 / (pi * AR * e) [-]."""
        return self.zero_lift_drag_coefficient + (c_l**2) / (
            math.pi * self.aspect_ratio * self.data.assumptions.oswaldFactor
        )

    def lift_to_drag_from_polar(self, c_l: float) -> float:
        """Calculates lift-to-drag ratio L/D = C_L / C_D(C_L) for a given lift coefficient C_L [-]."""
        if c_l <= 0.0:
            return 0.0
        return c_l / self.drag_coefficient_from_polar(c_l)

    @property
    def exposed_wing_area(self) -> SiValue:
        """Exposed wing planform area outside the fuselage S_exp [m^2]."""
        return calc_exposed_wing_area(
            self.data.dimensions.wingArea.si,
            self.data.dimensions.fuselageWidth.si,
            self.data.dimensions.wingRootChord.si,
        )

    @property
    def wing_drag_area(self) -> SiValue:
        """Wing parasite drag area f_wing [m^2]."""
        return calc_wing_drag_area(
            velocity=self.data.mission.cruiseSpeedTAS.si,
            altitude=self.data.mission.cruiseAltitude.si,
            mean_aerodynamic_chord=self.mean_aerodynamic_chord,
            exposed_area=self.exposed_wing_area,
            rel_thickness=self.data.assumptions.relWingThickness,
            sweep_deg=self.data.assumptions.wingSweepHalfChord,
        )

    @property
    def wing_zero_lift_drag_coefficient(self) -> float:
        """Wing zero-lift drag coefficient referenced to wing area c_W0,wing = f_wing / S_ref [-]."""
        return self.wing_drag_area / self.data.dimensions.wingArea.si

    @property
    def fuselage_drag_area(self) -> SiValue:
        """Fuselage parasite drag area f_fuselage [m^2]."""
        b_r = self.data.dimensions.fuselageWidth.si
        h_r = self.data.dimensions.fuselageHeight.si
        d_equiv = math.sqrt(4.0 * (b_r * h_r) / math.pi)
        slenderness = self.data.dimensions.fuselageLength.si / d_equiv
        return calc_fuselage_drag_area(
            velocity=self.data.mission.cruiseSpeedTAS.si,
            altitude=self.data.mission.cruiseAltitude.si,
            length=self.data.dimensions.fuselageLength.si,
            slenderness_ratio=slenderness,
            wetted_area=self.fuselage_wetted_area,
        )

    @property
    def empennage_drag_area(self) -> SiValue:
        """Total empennage (HTP + VTP) parasite drag area f_empennage [m^2]."""
        f_htp = calc_tailplane_drag_area(
            velocity=self.data.mission.cruiseSpeedTAS.si,
            altitude=self.data.mission.cruiseAltitude.si,
            area=self.data.dimensions.horizontalTailArea.si,
            aspect_ratio=self.data.assumptions.horizontalTailAspectRatio,
            taper_ratio=self.data.assumptions.horizontalTailTaperRatio,
            rel_thickness=self.data.assumptions.horizontalTailRelThickness,
            sweep_deg=self.data.assumptions.horizontalTailSweepHalfChord,
            x_d_over_l=self.data.assumptions.horizontalTailMaxThicknessLocation,
        )
        f_vtp = calc_tailplane_drag_area(
            velocity=self.data.mission.cruiseSpeedTAS.si,
            altitude=self.data.mission.cruiseAltitude.si,
            area=self.data.dimensions.verticalTailArea.si,
            aspect_ratio=self.data.assumptions.verticalTailAspectRatio,
            taper_ratio=self.data.assumptions.verticalTailTaperRatio,
            rel_thickness=self.data.assumptions.verticalTailRelThickness,
            sweep_deg=self.data.assumptions.verticalTailSweepHalfChord,
            x_d_over_l=self.data.assumptions.verticalTailMaxThicknessLocation,
        )
        return SiValue(f_htp + f_vtp, "m^2")

    @property
    def nacelles_drag_area(self) -> SiValue:
        """Total engine nacelles parasite drag area f_nacelles [m^2]."""
        a = self.data.assumptions
        per_nacelle = calc_pylon_drag_area(
            velocity=self.data.mission.cruiseSpeedTAS.si,
            altitude=self.data.mission.cruiseAltitude.si,
            length=a.nacelleLength.si,
            max_cross_section_area=a.nacelleMaxCrossSectionArea.si,
            wetted_area=a.nacelleWettedArea.si,
            interference_factor=a.nacelleInterferenceFactor,
        )
        return SiValue(per_nacelle * self.data.propulsion.numberOfEngines, "m^2")

    @property
    def misc_drag_area(self) -> SiValue:
        """Remaining reference drag area (gear sponsons, interference, excrescence) [m^2]."""
        total_ref = self.zero_lift_drag_coefficient * self.data.dimensions.wingArea.si
        return SiValue(
            total_ref
            - self.wing_drag_area
            - self.fuselage_drag_area
            - self.empennage_drag_area
            - self.nacelles_drag_area,
            "m^2",
        )

    @property
    def wing_estimated_mass(self) -> SiValue:
        """Uncalibrated formula estimation of wing mass [kg]."""
        return calc_wing_mass(
            self.data.mass.zeroFuelMassMax.si,
            self.structural_wingspan,
            self.ultimate_load_factor,
            self.wing_root_thickness,
            self.data.dimensions.wingArea.si,
            self.data.assumptions.wingMassPenaltyFactor,
        )

    @property
    def wing_calibration_factor(self) -> float:
        """Calibration factor for wing mass estimation [-]."""
        return self.data.mass.wing / self.wing_estimated_mass

    @property
    def fuselage_estimated_mass(self) -> SiValue:
        """Uncalibrated formula estimation of fuselage mass [kg]."""
        return calc_fuselage_mass(
            self.design_diving_speed,
            self.horizontal_tail_lever_arm,
            self.data.dimensions.fuselageWidth.si,
            self.data.dimensions.fuselageHeight.si,
            self.fuselage_wetted_area,
            self.data.assumptions.fuselageMassPenaltyFactor,
        )

    @property
    def fuselage_calibration_factor(self) -> float:
        """Calibration factor for fuselage mass estimation [-]."""
        return self.data.mass.fuselage / self.fuselage_estimated_mass

    @property
    def landing_gear_estimated_mass(self) -> SiValue:
        """Uncalibrated formula estimation of landing gear mass [kg]."""
        return calc_landing_gear_mass(self.data.mass.takeOffMassMax.si)

    @property
    def landing_gear_calibration_factor(self) -> float:
        """Calibration factor for landing gear mass estimation [-]."""
        return self.data.mass.landingGear / self.landing_gear_estimated_mass

    @property
    def empennage_estimated_mass(self) -> SiValue:
        """Uncalibrated formula estimation of empennage mass [kg]."""
        if self.design.empennage.massMethod == "transport":
            return calc_empennage_mass_transport(
                self.design_diving_speed,
                self.data.dimensions.horizontalTailArea.si,
                self.data.dimensions.verticalTailArea.si,
                phi_50_h_deg=self.data.assumptions.horizontalTailSweepHalfChord,
                phi_50_v_deg=self.data.assumptions.verticalTailSweepHalfChord,
            )
        return calc_empennage_mass(
            self.ultimate_load_factor,
            self.data.dimensions.horizontalTailArea.si,
            self.data.dimensions.verticalTailArea.si,
        )

    @property
    def empennage_calibration_factor(self) -> float:
        """Calibration factor for empennage mass estimation [-]."""
        return self.data.mass.empennage / self.empennage_estimated_mass

    @property
    def pylons_estimated_mass(self) -> SiValue:
        """Uncalibrated formula estimation of engine pylons mass [kg]."""
        return calc_pylons_mass(self.data.propulsion.totalTakeOffPower.si)

    @property
    def pylons_calibration_factor(self) -> float:
        """Calibration factor for engine pylons mass estimation [-]."""
        return self.data.mass.pylons / self.pylons_estimated_mass

    @property
    def systems_estimated_mass(self) -> SiValue:
        """Uncalibrated formula estimation of systems mass [kg]."""
        return calc_systems_mass(self.data.mass.takeOffMassMax.si)

    @property
    def systems_calibration_factor(self) -> float:
        """Calibration factor for systems mass estimation [-]."""
        return self.data.mass.systems / self.systems_estimated_mass


def load_reference_aircraft(
    path: Path | str | None = None,
    design: DesignParameters | None = None,
) -> ReferenceAircraft:
    """Loads reference aircraft JSON data and returns an initialized ``ReferenceAircraft``."""
    if design is None:
        from data.loader import load_design_parameters

        design = load_design_parameters()
    return ReferenceAircraft(load_reference_aircraft_data(path), design=design)


if __name__ == "__main__":
    from visualizations.reference_aircraft import print_reference_aircraft

    print_reference_aircraft(load_reference_aircraft())
