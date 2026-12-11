"""Conceptual balanced S_AS and V1, with gamma_2 estimated without a drag curve.

Run with the project Python environment from any directory:
    python <project>/scripts/takeoff_sas_v1_torenbeek.py
    python <project>/scripts/takeoff_sas_v1_torenbeek.py --json
    python <project>/scripts/takeoff_sas_v1_torenbeek.py --mass 8000 --area 54

The default (--mass-source model) requires BatteryAircraft's converged MTOM and
wing geometry. If the invoking Python cannot load the model dependencies, try
the project .venv. Use --mass-source auto to allow an explicit fallback report
if project dependencies are unavailable. Use --mass-source aircraft-file to
run with the declared MTOM and area in scripts/config/battery_aircraft.json.
Physical iteration failures are never replaced with file values automatically.
CLI overrides are independent performance cases; they do not resize the aircraft.
Only stdout/stderr are written. No other project file is modified.

Sources (printed pages; Torenbeek PDF page = printed page + 21):
T: Torenbeek, Synthesis of Subsonic Airplane Design, 1982.
   pp.154-155, Eq.(5-29): V2 climb-out locus c0 + CL2^2/(pi*AR*E),
   c0=.005, E=.61 without deployed slats; .018, .70 with deployed slats.
   At low thrust/weight, wing-mounted engine failure: reduce this E by 4% (p.155).
   p.165: sea-level effective climb efficiency .73 for wing-mounted,
   tractor, constant-speed propellers, rms error .058.
   pp.167-169, Eqs.(5-76), (5-82), (5-88), (5-90), (5-91):
   U=.01*CLmax+.02, mean thrust, V1, equivalent gradient and BFL.
   p.169: .37g mean braking (15 jet transports); 4.5 s equivalent
   inertia time paired with 655 ft inertia distance.
R: Raymer, Aircraft Design: A Conceptual Approach, 6th ed., 2018,
   p.675, Eqs.(17.113), (17.115): published BFL and propeller mean thrust.
D: EASA TCDS A.359, Issue 08, p.45, F.III.6.1, Do228-212 MT propeller:
   2.5 m reference diameter. This is a reference assumption, not project data.
   https://www.easa.europa.eu/en/downloads/7178/en

The V2 locus is NOT an aircraft polar valid at arbitrary CL. Do not add a
second flap/OEI drag allowance or an additional 10% Oswald reduction to it.
The .73 effective efficiency includes historical installation-related losses;
its use for this electric aircraft is an explicit reference assumption.
Equal independent propulsion units, one failed, no remaining-unit power boost.
The historical .024/.027/.030 BFL gradient references are kept separate from
the project's CS-23 gradient requirement. S_TOEF,bal = S_AS,bal by definition,
not an independent trajectory validation. V1/VR and ground-control limits
require information outside this conceptual correlation.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import io
import json
import math
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True


@dataclass(frozen=True)
class Inputs:
    mass_kg: float
    area_m2: float
    aspect_ratio: float
    clmax_takeoff: float
    total_shaft_power_w: float
    engines: int
    propeller_diameter_m: float
    density_kg_m3: float
    sea_level_density_kg_m3: float
    gravity_m_s2: float


@dataclass(frozen=True)
class Assumptions:
    # T pp.154-155: the V2 locus, not a general clean polar.
    slats_extended: bool = False
    oei_e_ratio: float = 0.96
    # T p.165: wing-mounted tractor constant-speed propellers, sea level.
    effective_climb_efficiency: float = 0.73
    v2_stall_ratio: float = 1.2
    screen_height_m: float = 35 * 0.3048
    braking_g: float = 0.37
    inertia_time_s: float = 4.5
    recognition_time_s: float = 1.0
    inertia_distance_m: float = 655 * 0.3048
    equivalent_gradient_offset: float = 0.06

    @property
    def c0(self) -> float:
        return 0.018 if self.slats_extended else 0.005

    @property
    def e_locus(self) -> float:
        return 0.70 if self.slats_extended else 0.61


class ProjectDependencyUnavailable(RuntimeError):
    """The live mass/geometry model cannot run on this installation."""


def read_json(path: Path) -> dict:
    """Read the project's JSON-with-comments format without invoking auto-sync."""
    content = path.read_text(encoding="utf-8-sig")
    pattern = r'("(?:\\.|[^"\\])*")|(/\*[\s\S]*?\*/)|(//[^\r\n]*)'
    cleaned = re.sub(pattern, lambda m: m.group(1) or "", content)
    return json.loads(re.sub(r",\s*([\]}])", r"\1", cleaned))


def quantity(group: dict, key: str, unit: str) -> float:
    """Convert the [value, unit] fields used by the selected project files."""
    number, actual_unit = group[key]
    factors = {
        "kg": {"kg": 1.0},
        "m": {"m": 1.0},
        "m^2": {"m^2": 1.0, "m²": 1.0},
        "W": {"W": 1.0, "kW": 1000.0, "MW": 1_000_000.0},
        "": {"": 1.0},
    }
    try:
        return float(number) * factors[unit][actual_unit]
    except KeyError as exc:
        raise ValueError(f"Unsupported unit for {key}: {actual_unit!r}") from exc


def read_standard_constants() -> tuple[float, float]:
    """Read GRAVITY and RHO_0 literals in src/constants.py without importing it."""
    values = {}
    tree = ast.parse((ROOT / "src" / "constants.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id in ("GRAVITY", "RHO_0"):
                # The current project stores each constant as SiValue(number, unit).
                expression = node.value
                if isinstance(expression, ast.Call) and expression.args:
                    expression = expression.args[0]
                values[target.id] = float(ast.literal_eval(expression))
    if set(values) != {"GRAVITY", "RHO_0"}:
        raise ValueError("Could not read GRAVITY and RHO_0 from src/constants.py")
    return values["GRAVITY"], values["RHO_0"]


def read_live_aircraft(design_path: Path, constraints_path: Path,
                       reference_path: Path) -> tuple[dict, dict]:
    """Run the existing mass calculation; suppress loader source-file auto-sync."""
    scripts_path = str(ROOT / "scripts")
    if scripts_path not in sys.path:
        sys.path.insert(0, scripts_path)
    try:
        # Reuse the project's scoped Python annotation compatibility helper.
        from cl_max import project_imports

        with project_imports():
            from analysis.aircraft import BatteryAircraft
            from analysis.reference_aircraft import load_reference_aircraft
            from data import loader

        captured = io.StringIO()
        with patch.object(loader, "_sync_dataclass_fields_in_source",
                          lambda cls, keys: False), contextlib.redirect_stdout(captured):
            design = loader.load_design_parameters(design_path)
            constraints = loader.load_constraints(constraints_path)
            reference = load_reference_aircraft(path=reference_path, design=design)
            aircraft = BatteryAircraft(constraints, design, reference)
            history = aircraft.converge_mtom()
            if (len(history) < 2
                    or not all(math.isfinite(v) and v > 0 for v in history)
                    or abs(history[-1] - history[-2]) >= 0.1):
                raise ValueError("Shared MTOM iteration did not converge within 0.1 kg")
            wing = aircraft.wing
            values = {
                "mass_kg": float(aircraft.mtom),
                "area_m2": float(wing.area),
                "aspect_ratio": float(wing.aspect_ratio),
                "clmax_takeoff": float(aircraft.aerodynamics.c_l_max_takeoff),
            }
        sources = {
            "mass_kg": "src/analysis/aircraft.py: BatteryAircraft.converge_mtom() -> mtom",
            "area_m2": "src/components/wing.py: WingDesign.area",
            "aspect_ratio": "src/components/wing.py: WingDesign.aspect_ratio",
            "clmax_takeoff": "src/analysis/aerodynamics.py: AerodynamicDesign.c_l_max_takeoff",
            "mass_model_iterations": len(history) - 1,
        }
        return values, sources
    except ImportError as exc:
        raise ProjectDependencyUnavailable(str(exc)) from exc
    except FileNotFoundError as exc:
        if "OpenVSP" in str(exc):
            raise ProjectDependencyUnavailable(str(exc)) from exc
        raise
    except RuntimeError as exc:
        if "OpenVSP" in str(exc):
            raise ProjectDependencyUnavailable(str(exc)) from exc
        raise


def load_inputs(args: argparse.Namespace) -> tuple[Inputs, dict, list[str], dict]:
    design = read_json(args.design)
    constraints = read_json(args.constraints)
    gravity, rho0 = read_standard_constants()
    notes = []
    sources = {}
    values = None
    if args.mass_source != "aircraft-file":
        try:
            values, sources = read_live_aircraft(
                args.design, args.constraints, args.reference
            )
        except ProjectDependencyUnavailable as exc:
            if args.mass_source == "model":
                raise
            notes.append(f"Live model unavailable: {exc}")
    if values is None:
        aircraft = read_json(args.aircraft_file)
        clmax_key = "maxTakeOffLiftCoefficient"
        clmax_group = "initialSizing" if design["wing"].get(clmax_key) is None else "wing"
        values = {
            "mass_kg": quantity(aircraft["mass"], "takeOffMassMax", "kg"),
            "area_m2": quantity(aircraft["dimensions"], "wingArea", "m^2"),
            "aspect_ratio": quantity(design["wing"], "aspectRatio", ""),
            "clmax_takeoff": (
                args.clmax if args.clmax is not None
                else quantity(design[clmax_group], clmax_key, "")
            ),
        }
        sources = {
            "mass_kg": f"{args.aircraft_file}: mass.takeOffMassMax (declared file value)",
            "area_m2": f"{args.aircraft_file}: dimensions.wingArea",
            "aspect_ratio": f"{args.design}: wing.aspectRatio",
            "clmax_takeoff": f"{args.design}: {clmax_group}.{clmax_key}",
        }
        notes.append("Base MTOM and area are declared aircraft-file values, NOT live convergence results; any CLI overrides are identified in input_sources.")

    n = quantity(design["propulsion"], "numberOfEngines", "")
    if args.engines is not None:
        n = args.engines
    if n not in (2, 3, 4):
        raise ValueError("The published BFL correlation defines 2, 3 or 4 engines")
    power_per_engine = quantity(design["propulsion"], "engineTakeOffPower", "W")
    altitude = quantity(constraints["performance"], "takeOffAltitude", "m")
    if not math.isfinite(altitude) or not -1000 <= altitude <= 11000:
        raise ValueError("Airport altitude is outside the selected ISA troposphere model")
    # Same ISA density relation as src/constants.py: isa_density().
    rho = rho0 * (1 - 2.25577e-5 * altitude) ** 4.2559
    inputs = Inputs(
        **values,
        total_shaft_power_w=int(n) * power_per_engine,
        engines=int(n),
        propeller_diameter_m=args.propeller_diameter,
        density_kg_m3=rho,
        sea_level_density_kg_m3=rho0,
        gravity_m_s2=gravity,
    )
    sources.update({
        "total_shaft_power_w": f"{args.design}: propulsion.engineTakeOffPower * numberOfEngines",
        "engines": f"{args.design}: propulsion.numberOfEngines",
        "propeller_diameter_m": "Reference assumption: EASA A.359 Issue 08, p.45, F.III.6.1, 2.5 m",
        "density_kg_m3": f"{args.constraints}: performance.takeOffAltitude; src/constants.py ISA",
        "gravity_m_s2": "src/constants.py: GRAVITY",
        "sea_level_density_kg_m3": "src/constants.py: RHO_0",
    })
    overrides = {
        "mass_kg": args.mass,
        "area_m2": args.area,
        "aspect_ratio": args.aspect_ratio,
        "clmax_takeoff": args.clmax,
        "total_shaft_power_w": (
            args.total_power_kw * 1000 if args.total_power_kw is not None else None
        ),
    }
    for name, value in overrides.items():
        if value is not None:
            inputs = replace(inputs, **{name: value})
            sources[name] = "Explicit command-line performance-case override"
    if args.engines is not None:
        sources["engines"] = "Explicit command-line override"
        if args.total_power_kw is None:
            sources["total_shaft_power_w"] = "Configured per-engine shaft power * overridden engine count"
    if args.propeller_diameter != 2.5:
        sources["propeller_diameter_m"] = "Explicit command-line override"
    if abs(altitude) > 1e-6:
        notes.append("The .73 efficiency is calibrated at sea level; this airport case extrapolates it.")
    limits = {
        "project_mass_limit_kg": quantity(constraints["performance"], "takeOffMassMax", "kg"),
        "project_oei_gradient_min": quantity(constraints["cs23"], "minClimbGradient", ""),
    }
    return inputs, sources, notes, limits


def calculate(p: Inputs, a: Assumptions | None = None) -> dict:
    """Evaluate the published BFL and V1 approximations with an estimated gamma_2."""
    a = a or Assumptions()
    for name, value in asdict(p).items():
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"{name} must be finite and positive")
    if p.engines not in (2, 3, 4):
        raise ValueError("Engine count must be 2, 3 or 4")
    # Fixed published BFL coefficients contain these braking/delay assumptions.
    if (a.braking_g, a.inertia_time_s, a.recognition_time_s) != (0.37, 4.5, 1.0):
        raise ValueError("Changing braking/delay requires a new matched BFL correlation")
    if not (0 < a.effective_climb_efficiency <= 1 and 0 < a.oei_e_ratio <= 1):
        raise ValueError("Efficiency and OEI locus reduction must be in (0, 1]")

    m, s, cl = p.mass_kg, p.area_m2, p.clmax_takeoff
    power, n = p.total_shaft_power_w, p.engines
    g, rho, rho0 = p.gravity_m_s2, p.density_kg_m3, p.sea_level_density_kg_m3
    weight = m * g
    vs = math.sqrt(2 * weight / (rho * s * cl))
    v2 = a.v2_stall_ratio * vs
    cl2 = cl / a.v2_stall_ratio**2
    e_oei = a.oei_e_ratio * a.e_locus
    cd2 = a.c0 + cl2**2 / (math.pi * p.aspect_ratio * e_oei)
    power_oei = power * (n - 1) / n
    thrust_oei = a.effective_climb_efficiency * power_oei / v2
    gamma2 = thrust_oei / weight - cd2 / cl2
    gamma_ref = {2: 0.024, 3: 0.027, 4: 0.030}[n]
    surplus = gamma2 - gamma_ref
    equivalent_gamma = a.equivalent_gradient_offset + surplus

    # R Eq.(17.115), evaluated in its original engineering units then converted.
    power_hp = power / 745.6998715822702
    diameter_ft = p.propeller_diameter_m / 0.3048
    mean_thrust = (
        5.75 * power_hp
        * ((rho / rho0) * n * diameter_ft**2 / power_hp) ** (1 / 3)
        * 4.4482216152605
    )
    u = 0.01 * cl + 0.02
    net_thrust_loading = mean_thrust / weight - u
    if net_thrust_loading <= 0:
        raise ValueError("Nonpositive representative all-engine ground acceleration")
    if gamma2 <= 0 or equivalent_gamma <= 0:
        raise ValueError("No positive OEI climb capability in the selected correlation")

    bfl = (
        0.863 / (1 + 2.3 * surplus)
        * (weight / (rho * g * s * cl2) + a.screen_height_m)
        * (1 / net_thrust_loading + 2.7)
        + a.inertia_distance_m / math.sqrt(rho / rho0)
    )
    v1 = (
        math.sqrt((v2**2 + 2 * g * a.screen_height_m)
                  / (1 + equivalent_gamma / a.braking_g))
        - g * equivalent_gamma * (a.inertia_time_s - a.recognition_time_s)
    )
    if not (math.isfinite(bfl) and bfl > 0 and math.isfinite(v1) and 0 < v1 < v2):
        raise ValueError("No usable decision-speed result in this approximate model")
    return {
        "S_AS_bal_m": bfl,
        "S_TOEF_bal_m": bfl,
        "V1_m_s": v1,
        "V1_kt": v1 * 3600 / 1852,
        "gamma2": gamma2,
        "gamma2_percent": 100 * gamma2,
        "gamma_reference_bfl": gamma_ref,
        "historical_climb_reference_satisfied": gamma2 >= gamma_ref,
        "V2_m_s": v2,
        "CL2": cl2,
        "CD2_locus": cd2,
        "E_OEI_locus": e_oei,
        "OEI_shaft_power_w": power_oei,
        "OEI_thrust_at_V2_N": thrust_oei,
        "mean_all_engine_thrust_N": mean_thrust,
        "U": u,
        "equivalent_gamma": equivalent_gamma,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--design", type=Path, default=ROOT / "config/design_parameters.json")
    parser.add_argument("--constraints", type=Path, default=ROOT / "config/constraints.json")
    parser.add_argument("--reference", type=Path, default=ROOT / "config/reference_aircraft.json")
    parser.add_argument("--aircraft-file", type=Path, default=ROOT / "scripts/config/battery_aircraft.json")
    parser.add_argument(
        "--mass-source",
        choices=("model", "auto", "aircraft-file"),
        default="model",
        help="require the live project model (default), allow fallback, or use declared file values",
    )
    parser.add_argument("--mass", type=float, help="MTOM performance-case override, kg")
    parser.add_argument("--area", type=float, help="wing reference area override, m^2")
    parser.add_argument("--aspect-ratio", type=float)
    parser.add_argument("--clmax", type=float, help="take-off maximum lift coefficient")
    parser.add_argument("--total-power-kw", type=float, help="TOTAL shaft power, kW")
    parser.add_argument("--engines", type=int, choices=(2, 3, 4))
    parser.add_argument("--propeller-diameter", type=float, default=2.5, help="each propeller, m; reference default 2.5")
    parser.add_argument("--slats", action="store_true", help="use the deployed-slat V2 locus")
    parser.add_argument("--json", action="store_true", help="machine-readable output on stdout")
    args = parser.parse_args()
    try:
        inputs, sources, notes, limits = load_inputs(args)
        assumptions = Assumptions(slats_extended=args.slats)
        results = calculate(inputs, assumptions)
        results["project_oei_gradient_satisfied"] = (
            results["gamma2"] >= limits["project_oei_gradient_min"]
        )
        results["project_mass_limit_satisfied"] = inputs.mass_kg <= limits["project_mass_limit_kg"]
    except ProjectDependencyUnavailable as exc:
        project_env = ROOT / ".venv"
        project_python = project_env / (
            "Scripts/python.exe" if sys.platform == "win32" else "bin/python"
        )
        if Path(sys.prefix).resolve() != project_env.resolve() and project_python.is_file():
            print(f"Using project Python at {project_python}", file=sys.stderr)
            try:
                completed = subprocess.run(
                    [str(project_python), "-X", "utf8", str(Path(__file__).resolve()), *sys.argv[1:]],
                    check=False,
                )
            except OSError as launch_error:
                parser.error(f"{exc}\nCould not start project Python: {launch_error}")
            raise SystemExit(completed.returncode)
        parser.error(
            f"{exc}\nActive Python: {sys.executable}\n"
            "Run with the project .venv interpreter that matches the OpenVSP Python bindings."
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError) as exc:
        parser.error(str(exc))
    report = {
        "model": "Raymer 17.113 / Torenbeek 5-88, with Torenbeek 5-29 V2 locus",
        "inputs": asdict(inputs),
        "input_sources": sources,
        "assumptions": {**asdict(assumptions), "c0": assumptions.c0, "E": assumptions.e_locus},
        "results": results,
        "project_limits": limits,
        "data_notes": notes,
        "balance_note": "S_TOEF_bal equals S_AS_bal by the balanced-field definition, not an independent check.",
    }
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
        return
    for note in notes:
        print(f"DATA NOTE: {note}")
    print("\nInputs and sources:")
    for name, value in asdict(inputs).items():
        print(f"  {name}: {value:.8g} | {sources[name]}")
    print("\nTorenbeek reference assumptions: wing-mounted tractor constant-speed props;")
    print(f"  slats extended={assumptions.slats_extended}, eta_eff2=.73, "
          f"c0={assumptions.c0}, E_OEI={results['E_OEI_locus']:.4f}")
    print("\nResults:")
    print(f"  gamma_2       = {results['gamma2']:.6f} ({results['gamma2_percent']:.3f}%)")
    print(f"  S_AS,bal      = {results['S_AS_bal_m']:.3f} m")
    print(f"  V1            = {results['V1_m_s']:.3f} m/s ({results['V1_kt']:.3f} kt)")
    print(f"  S_TOEF,bal    = {results['S_TOEF_bal_m']:.3f} m (balanced-field definition)")
    print(f"  Project OEI gradient satisfied: {results['project_oei_gradient_satisfied']}")
    print(f"  Historical BFL climb reference satisfied: {results['historical_climb_reference_satisfied']}")
    print(
        f"  Project MTOM limit = {limits['project_mass_limit_kg']:.2f} kg "
        f"(satisfied: {results['project_mass_limit_satisfied']})"
    )


if __name__ == "__main__":
    main()
