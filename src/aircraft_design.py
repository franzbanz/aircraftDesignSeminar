"""Preliminary mass estimation and range calculation for the battery-electric aircraft."""

import argparse
from pathlib import Path

from analysis.aircraft import BatteryAircraft
from analysis.reference_aircraft import load_reference_aircraft
from data import load_constraints, load_design_parameters
from visualizations import interactive_plot_menu
from visualizations.aircraft import print_aircraft_summary


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Preliminary mass estimation and range calculation."
    )
    parser.add_argument(
        "--design",
        type=Path,
        default=None,
        help="Path to design parameters JSON (defaults to design_parameters.json).",
    )
    parser.add_argument(
        "--baseline",
        action="store_true",
        help="Use design_parameters_baseline.json instead of design_parameters.json.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    design_path = (
        Path(__file__).resolve().parent.parent
        / "config"
        / "design_parameters_baseline.json"
        if args.baseline
        else args.design
    )

    constraints = load_constraints()
    design_params = load_design_parameters(design_path)
    ref_aircraft = load_reference_aircraft(design=design_params)

    # Initialize unified aircraft model at design MTOM
    aircraft = BatteryAircraft(constraints, design_params, ref_aircraft)
    aircraft.converge_mtom()
    aircraft.wing.export_openvsp()

    print_aircraft_summary(aircraft, ref_aircraft)
    interactive_plot_menu(aircraft, ref_aircraft)
