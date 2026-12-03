"""High-lift C_A,max analyzer for take-off and landing wing-flap configurations [Roskam - Airplane Design Part VI | pp. 239-241] / [Strohmayer - Flugzeugentwurf 2 | pp. 22-23, 38]."""

from __future__ import annotations

from typing import TYPE_CHECKING

from data import SiValue
from formulas.geometry import (
    calc_flapped_wing_area,
    calc_wing_segments_geometry,
)
from formulas.high_lift import (
    calc_flap_delta_cl_max_2d,
    calc_flap_sweep_factor,
    calc_wing_flap_delta_cl_max,
)

if TYPE_CHECKING:
    from components.wing import WingDesign
    from data import DesignParameters
    from data.design_parameters import DesignFlapSettingParameters


class HighLiftAnalyzer:
    """Calculates take-off and landing C_A,max from clean wing and trailing-edge flaps."""

    def __init__(self, design: DesignParameters, wing: WingDesign) -> None:
        self.design = design
        self.wing = wing

    @property
    def segments(self) -> list[tuple[float, float, float]]:
        """Half-wing planform segments (area, sweep_25_deg, sweep_50_deg)."""
        model = self.wing.openvsp_model
        return calc_wing_segments_geometry(
            model.stations,
            model.section_sweeps_deg,
            model.section_sweep_locations,
        )

    @property
    def delta_k(self) -> float:
        """Trailing-edge flap sweep correction factor Delta K [-]."""
        return calc_flap_sweep_factor(self.segments)

    @property
    def flapped_area(self) -> SiValue:
        """Flapped wing planform area S_W_k from fuselage side to flapSpanEnd [m^2]."""
        y_start = SiValue(self.wing.fuselage_width / 2.0, "m")
        y_end = SiValue(self.design.highLift.flapSpanEnd * (self.wing.span / 2.0), "m")
        return calc_flapped_wing_area(
            self.wing.openvsp_model.stations, y_start, y_end
        )

    @property
    def flapped_area_ratio(self) -> float:
        """Ratio of flapped wing area to total reference wing area S_W_k / S_W [-]."""
        return self.flapped_area / self.wing.area

    def _calc_flap_delta(self, flap_params: DesignFlapSettingParameters) -> float:
        """Computes finite-wing flap increment Delta c_A,max,W for a flap setting."""
        delta_ca_2d = calc_flap_delta_cl_max_2d(
            flap_params.k1,
            flap_params.k2,
            flap_params.k3,
            self.design.highLift.deltaCaMaxBasis,
        )
        return calc_wing_flap_delta_cl_max(
            delta_ca_2d, self.flapped_area_ratio, self.delta_k
        )

    @property
    def delta_c_l_flaps_takeoff(self) -> float:
        """Take-off trailing-edge flap lift increment Delta C_L,max,flaps,TO [-]."""
        return self._calc_flap_delta(self.design.highLift.takeOff)

    @property
    def delta_c_l_flaps_landing(self) -> float:
        """Landing trailing-edge flap lift increment Delta C_L,max,flaps,L [-]."""
        return self._calc_flap_delta(self.design.highLift.landing)

    @property
    def c_l_max_takeoff(self) -> float:
        """Take-off wing maximum lift coefficient C_L,max,TO [-]."""
        return self.design.highLift.cleanWingClMax + self.delta_c_l_flaps_takeoff

    @property
    def c_l_max_landing(self) -> float:
        """Landing wing maximum lift coefficient C_L,max,L [-]."""
        return self.design.highLift.cleanWingClMax + self.delta_c_l_flaps_landing
