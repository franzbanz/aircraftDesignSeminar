"""Preliminary mass estimation and range calculation for the battery-electric aircraft."""

import argparse
from pathlib import Path

from analysis.aircraft import BatteryAircraft
from analysis.reference_aircraft import load_reference_aircraft
from analysis.vspaero_stability import run_vspaero_stability_loop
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
    parser.add_argument(
        "--stability-loop",
        action="store_true",
        help="Run the outer VSPAERO stability & OEI tail-sizing loop.",
    )
    parser.add_argument(
        "--no-plots",
        action="store_true",
        help="Skip the interactive plot menu after computation.",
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

    if args.stability_loop:
        aircraft = run_vspaero_stability_loop(
            constraints,
            design_params,
            ref_aircraft,
        )
        stability = aircraft.stability
        print(
            f"\nVSPAERO stability result: "
            f"x_LEMAC={aircraft.wing.x_lemac:.2f}, "
            f"X_np={stability.x_np:.3f}, "
            f"SM={stability.sm_aft:.1%}..{stability.sm_fwd:.1%}, "
            f"C_n_beta={stability.c_n_beta:.4f}/rad, "
            f"S_V_OEI={stability.s_v_oei:.2f}"
        )
    else:
        aircraft = BatteryAircraft(constraints, design_params, ref_aircraft)
        aircraft.converge_mtom()
        aircraft.wing.export_openvsp()

    print_aircraft_summary(aircraft, ref_aircraft)
    if not args.no_plots:
        interactive_plot_menu(aircraft, ref_aircraft)
