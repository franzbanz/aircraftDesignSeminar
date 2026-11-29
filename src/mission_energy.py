"""Mission energy and battery mass calculator based on proportional fuel scaling."""

from data import (
    Constraints,
    DesignParameters,
    ReferenceAircraftData,
    SiValue,
    load_constraints,
    load_design_parameters,
    load_reference_aircraft_data,
)
from formulas.breguet import (
    calc_electric_cruise_energy,
    calc_electric_range,
)


class MissionEnergyCalculator:
    """Calculates mission segment energy demands, reserves, and battery sizing."""

    def __init__(
        self,
        constraints: Constraints,
        design: DesignParameters,
        ref: ReferenceAircraftData,
        mtom: SiValue | None = None,
        lift_to_drag_cruise: float | None = None,
    ) -> None:
        self.constraints = constraints
        self.design = design
        self.ref = ref
        self.mtom: SiValue = (
            mtom if mtom is not None else design.initialSizing.maximumTakeOffMass.si
        )
        self.lift_to_drag_cruise: float = (
            lift_to_drag_cruise
            if lift_to_drag_cruise is not None
            else ref.aerodynamics.liftToDragRatioCruise
        )

    @property
    def range(self) -> SiValue:
        """Nominal mission cruise range [m]."""
        return self.design.mission.range.si

    @property
    def eta_cruise(self) -> float:
        """Total propulsive efficiency in cruise (eta_electric * eta_prop_cruise) [-]."""
        return self.design.propulsion.etaElectric * self.design.propulsion.etaPropCruise

    @property
    def reference_range_fuel(self) -> SiValue:
        """Reference aircraft fuel burned over climb, cruise, and descent [kg]."""
        rf = self.ref.fuel
        return SiValue(rf.climb.si + rf.cruise.si + rf.descent.si, "kg")

    @property
    def energy_per_kg_fuel(self) -> SiValue:
        """Electric energy scaling factor per kg of reference mission fuel [J/kg]."""
        ref_range_energy = self.cruise_energy(self.ref.fuel.referenceRange.si)
        return SiValue(ref_range_energy / self.reference_range_fuel, "J/kg")

    def cruise_energy(self, distance: SiValue | None = None) -> SiValue:
        """Electric energy required for horizontal cruise flight via Breguet [J]."""
        dist = distance if distance is not None else self.design.mission.range.si
        return calc_electric_cruise_energy(
            dist,
            self.mtom,
            self.lift_to_drag_cruise,
            self.eta_cruise,
        )

    def scaled_phase_energy(self, fuel_mass_ref: SiValue) -> SiValue:
        """Scales a reference mission fuel mass proportionally to electric energy [J]."""
        return SiValue(fuel_mass_ref * self.energy_per_kg_fuel, "J")

    def taxi_and_takeoff_energy(self) -> SiValue:
        """Electric energy required for taxi-out and take-off [J]."""
        return self.scaled_phase_energy(self.ref.fuel.taxiOutAndTakeOff.si)

    def climb_energy(self) -> SiValue:
        """Electric energy required for climb [J]."""
        return self.scaled_phase_energy(self.ref.fuel.climb.si)

    def cruise_phase_energy(self) -> SiValue:
        """Electric energy required for the reference cruise segment [J]."""
        return self.scaled_phase_energy(self.ref.fuel.cruise.si)

    def descent_energy(self) -> SiValue:
        """Electric energy required for descent [J]."""
        return self.scaled_phase_energy(self.ref.fuel.descent.si)

    def approach_and_landing_energy(self) -> SiValue:
        """Electric energy required for approach, landing, and taxi-in [J]."""
        return self.scaled_phase_energy(self.ref.fuel.approachLandingAndTaxiIn.si)

    def trip_energy(self) -> SiValue:
        """Total electric trip energy (Phases 1 to 5) [J]."""
        return self.scaled_phase_energy(self.ref.fuel.tripMass.si)

    def reserve_energy(self) -> SiValue:
        """Total electric reserve energy [J]."""
        return self.scaled_phase_energy(self.ref.fuel.reserve.si)

    def delta_range_energy(self) -> SiValue:
        """Additional electric cruise energy (+ route reserve) beyond reference range [J]."""
        delta_range = SiValue(
            self.design.mission.range.si - self.ref.fuel.referenceRange.si, "m"
        )
        return SiValue(
            (1.0 + self.constraints.mission.routeReserve)
            * self.cruise_energy(delta_range),
            "J",
        )

    def total_mission_energy(self) -> SiValue:
        """Total electric mission energy (reference mission + delta range) [J]."""
        return SiValue(
            self.scaled_phase_energy(self.ref.fuel.total.si)
            + self.delta_range_energy(),
            "J",
        )

    def battery_cell_mass(self, electric_energy: SiValue | None = None) -> SiValue:
        """Required battery cell mass for a given electric energy [kg]."""
        e = (
            electric_energy
            if electric_energy is not None
            else self.total_mission_energy()
        )
        return SiValue(e / self.constraints.battery.cellEnergyDensityMax.si, "kg")

    def battery_pack_mass(self, electric_energy: SiValue | None = None) -> SiValue:
        """Required battery pack mass (including cell-to-pack factor) [kg]."""
        return SiValue(
            self.battery_cell_mass(electric_energy)
            * self.constraints.battery.cellToPackFactorMin,
            "kg",
        )

    def equivalent_range(
        self, electric_energy: SiValue, lift_to_drag: float | None = None
    ) -> SiValue:
        """Calculates achievable Breguet cruise range for electric battery energy [m]."""
        ld = lift_to_drag if lift_to_drag is not None else self.lift_to_drag_cruise
        e_pack = SiValue(
            self.constraints.battery.cellEnergyDensityMax.si
            / self.constraints.battery.cellToPackFactorMin,
            "J/kg",
        )
        return calc_electric_range(
            e_pack,
            self.eta_cruise,
            ld,
            self.battery_pack_mass(electric_energy),
            self.mtom,
        )


if __name__ == "__main__":
    from visualizations.mission_energy import print_mission_energy_breakdown

    calculator = MissionEnergyCalculator(
        load_constraints(),
        load_design_parameters(),
        load_reference_aircraft_data(),
    )
    print_mission_energy_breakdown(calculator)
