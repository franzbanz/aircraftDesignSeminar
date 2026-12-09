"""Generic JSON-driven parameter sensitivity study and structural snowball analysis.

NOTE: Unverified AI-generated code — review and validate before using.

Evaluates realistic single-parameter design steps, configurable multi-point sweeps
(e.g. ``[-2.0, 2.0, 0.5]``), and the structural mass growth factor (kg MTOM saved
per kg of direct structural saving).

Run from project root:
    uv run python scripts/studies/parameter_study.py --design design_parameters.json
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.transforms import Bbox

if TYPE_CHECKING:
    from matplotlib.figure import Figure

_SRC_DIR = Path(__file__).resolve().parent.parent.parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from analysis.aircraft import BatteryAircraft  # noqa: E402
from analysis.reference_aircraft import load_reference_aircraft  # noqa: E402
from analysis.vspaero_stability import run_vspaero_stability_loop  # noqa: E402
from data import (  # noqa: E402
    Constraints,
    DesignParameters,
    SiValue,
    UnitValue,
    load_constraints,
    load_design_parameters,
)


@dataclass(frozen=True)
class ParameterSpec:
    """Declarative specification of a study parameter via dotted attribute path."""

    label: str
    path: str
    step: float = 0.01
    mode: str = "abs"
    sweep: tuple[float, float, float] | None = None
    stability: bool = False


@dataclass(frozen=True)
class SensitivityPoint:
    """Result of a single parameter variation relative to the baseline."""

    parameter_name: str
    label: str
    delta_raw: float
    param_value: float
    base_value: float
    unit: str
    mtom: SiValue
    m_battery: SiValue
    m_structure: SiValue
    delta_mtom: SiValue
    delta_mtom_pct: float
    delta_battery: SiValue
    energy_per_pax_km: float
    delta_energy_pct: float
    cruise_ld: float
    mode: str = "abs"


@dataclass(frozen=True)
class StructuralSnowballResult:
    """Mass growth / snowball factor for a structural mass reduction."""

    component: str
    direct_saving: SiValue
    total_mtom_saving: SiValue
    battery_saving: SiValue
    secondary_saving: SiValue
    mass_growth_factor: float


def load_study_config(
    config_path: Path,
) -> tuple[tuple[ParameterSpec, ...], tuple[tuple[str, tuple[str, ...]], ...]]:
    """Loads parameter study and snowball specs from a JSON configuration file."""
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    params = tuple(
        ParameterSpec(
            label=item["label"],
            path=item["path"],
            step=float(item.get("step", 0.01)),
            mode=item.get("mode", "abs"),
            sweep=(
                (float(item["sweep"][0]), float(item["sweep"][1]), float(item["sweep"][2]))
                if item.get("sweep")
                else None
            ),
            stability=bool(item.get("stability", False)),
        )
        for item in raw["parameters"]
    )
    snowball = tuple(
        (item["label"], tuple(item["paths"])) for item in raw.get("snowball", [])
    )
    return params, snowball


def _expand_sweep_range(sweep: tuple[float, float, float]) -> list[float]:
    """Expands [start, stop, step] into an inclusive list of values."""
    start, stop, step = sweep
    if step <= 0:
        raise ValueError(f"Sweep step must be positive, got {step}.")
    values: list[float] = []
    cur = start
    while cur <= stop + 1e-9:
        values.append(round(cur, 8))
        cur += step
    if start <= 0.0 <= stop and not any(abs(v) < 1e-9 for v in values):
        values.append(0.0)
        values.sort()
    return values


def _get_nested(root: Any, parts: list[str]) -> Any:
    obj = root
    for part in parts:
        obj = getattr(obj, part)
    return obj


def _replace_nested(root: Any, parts: list[str], value: Any) -> Any:
    if len(parts) == 1:
        return replace(root, **{parts[0]: value})
    child = getattr(root, parts[0])
    return replace(root, **{parts[0]: _replace_nested(child, parts[1:], value)})


def _resolve_base_value(
    constraints: Constraints,
    design: DesignParameters,
    base_ac: BatteryAircraft,
    path: str,
) -> tuple[float, str]:
    """Resolves current numeric value and unit string for a dotted parameter path."""
    root_name, *parts = path.split(".")
    root = constraints if root_name == "constraints" else design
    raw = _get_nested(root, parts)
    if path == "design.aerodynamics.liftToDragRatioCruise" and not isinstance(raw, UnitValue):
        return float(base_ac.aerodynamics.lift_to_drag_cruise), ""
    if path == "design.wing.maxLandingLiftCoefficient" and raw is None:
        return float(base_ac.aerodynamics.c_l_max_landing), ""
    if path == "design.wing.maxTakeOffLiftCoefficient" and raw is None:
        return float(base_ac.aerodynamics.c_l_max_takeoff), ""
    return float(raw), raw.unit if isinstance(raw, UnitValue) else ""


def _apply_paths(
    constraints: Constraints,
    design: DesignParameters,
    base_ac: BatteryAircraft,
    updates: list[tuple[str, float, str]],
) -> tuple[Constraints, DesignParameters]:
    """Applies one or more (path, delta, mode) updates to frozen parameter dataclasses."""
    c_mod, d_mod = constraints, design
    for path, delta, mode in updates:
        base_val, unit = _resolve_base_value(c_mod, d_mod, base_ac, path)
        new_val = base_val + delta if mode == "abs" else base_val * (1.0 + delta)
        if path == "design.propulsion.etaElectric":
            new_val = min(0.99, new_val)
        wrapped = UnitValue(new_val, unit)
        root_name, *parts = path.split(".")
        if root_name == "constraints":
            c_mod = _replace_nested(c_mod, parts, wrapped)
        else:
            d_mod = _replace_nested(d_mod, parts, wrapped)
    return c_mod, d_mod


def _converge(
    constraints: Constraints,
    design: DesignParameters,
    mtom_override: SiValue | None = None,
    with_stability: bool = False,
    omp_threads: int = 16,
    quiet: bool = False,
) -> BatteryAircraft:
    """Instantiates and optionally converges a BatteryAircraft for a scenario."""
    ref = load_reference_aircraft(design=design)
    if mtom_override is None and with_stability:
        if quiet:
            with contextlib.redirect_stdout(io.StringIO()):
                return run_vspaero_stability_loop(
                    constraints,
                    design,
                    ref,
                    omp_threads=omp_threads,
                    include_damping=False,
                )
        return run_vspaero_stability_loop(
            constraints,
            design,
            ref,
            omp_threads=omp_threads,
            include_damping=False,
        )
    ac = BatteryAircraft(constraints, design, ref, mtom=mtom_override)
    if mtom_override is None:
        ac.converge_mtom()
    return ac


def _trip_kwh_per_pax_km(ac: BatteryAircraft) -> float:
    """Calculates specific trip energy consumption [kWh / (PAX * km)]."""
    trip_kwh = ac.mission_energy.trip_energy().to("kWh").value
    dist_km = ac.design.mission.range.si.to("km").value
    pax = ac.design.mission.numberOfPassengers.value
    return trip_kwh / (pax * dist_km)


def _make_point(
    spec: ParameterSpec,
    delta_raw: float,
    param_value: float,
    base_value: float,
    unit: str,
    ac: BatteryAircraft,
    base_ac: BatteryAircraft,
) -> SensitivityPoint:
    """Builds a SensitivityPoint comparing a converged aircraft to the baseline."""
    delta_mtom = SiValue(ac.mtom - base_ac.mtom, "kg")
    delta_battery = SiValue(ac.mass.battery - base_ac.mass.battery, "kg")
    e_pax_km = _trip_kwh_per_pax_km(ac)
    base_e_pax_km = _trip_kwh_per_pax_km(base_ac)
    return SensitivityPoint(
        parameter_name=spec.path,
        label=spec.label,
        delta_raw=delta_raw,
        param_value=param_value,
        base_value=base_value,
        unit=unit,
        mtom=ac.mtom,
        m_battery=ac.mass.battery,
        m_structure=ac.mass.structure,
        delta_mtom=delta_mtom,
        delta_mtom_pct=(delta_mtom / base_ac.mtom) * 100.0,
        delta_battery=delta_battery,
        energy_per_pax_km=e_pax_km,
        delta_energy_pct=((e_pax_km - base_e_pax_km) / base_e_pax_km) * 100.0,
        cruise_ld=ac.aerodynamics.lift_to_drag_cruise,
        mode=spec.mode,
    )


def _print_progress(phase: str, current: int, total: int, detail: str = "") -> None:
    """Prints an in-place terminal progress bar."""
    width = 24
    filled = int(width * current / total) if total else width
    bar = "#" * filled + "-" * (width - filled)
    pct = 100.0 * current / total if total else 100.0
    suffix = f" | {detail}" if detail else ""
    sys.stdout.write(f"\r{phase:<14} [{bar}] {pct:5.1f}% ({current}/{total}){suffix:<36}")
    sys.stdout.flush()
    if current >= total:
        sys.stdout.write("\n")
        sys.stdout.flush()


def _warm_start_tail(
    design: DesignParameters,
    base_ac: BatteryAircraft,
) -> DesignParameters:
    """Seeds tail volume coefficients from the converged baseline for faster stability loops."""
    return replace(
        design,
        empennage=replace(
            design.empennage,
            horizontalVolumeCoefficient=UnitValue(
                base_ac.empennage.horizontal_volume_coefficient, ""
            ),
            verticalVolumeCoefficient=UnitValue(
                base_ac.empennage.vertical_volume_coefficient, ""
            ),
        ),
    )


def _run_tasks(
    tasks: list[tuple[int, Constraints, DesignParameters, bool]],
    phase: str,
    labels: list[str],
    base_ac: BatteryAircraft | None = None,
    omp_threads: int = 16,
) -> dict[int, BatteryAircraft]:
    """Runs aircraft convergences sequentially with a progress bar."""
    total = len(tasks)
    results_by_idx: dict[int, BatteryAircraft] = {}
    _print_progress(phase, 0, total, "starting")
    for done, (idx, c_mod, d_mod, use_stability) in enumerate(tasks, start=1):
        d_run = (
            _warm_start_tail(d_mod, base_ac)
            if (use_stability and base_ac is not None)
            else d_mod
        )
        results_by_idx[idx] = _converge(
            c_mod,
            d_run,
            with_stability=use_stability,
            omp_threads=omp_threads,
            quiet=True,
        )
        _print_progress(phase, done, total, labels[idx])
    return results_by_idx


def calc_step_sensitivities(
    constraints: Constraints,
    base_design: DesignParameters,
    base_ac: BatteryAircraft,
    specs: tuple[ParameterSpec, ...],
    with_stability: bool = False,
    omp_threads: int = 16,
) -> list[SensitivityPoint]:
    """Evaluates the configured realistic perturbation step for each design parameter."""
    prepared: list[tuple[ParameterSpec, float, float, float, str, Constraints, DesignParameters]] = []
    for spec in specs:
        base_val, unit = _resolve_base_value(constraints, base_design, base_ac, spec.path)
        clamped_step = spec.step
        if spec.sweep is not None:
            clamped_step = max(spec.sweep[0], min(spec.sweep[1], clamped_step))
        delta = clamped_step / 100.0 if spec.mode == "rel" else clamped_step
        c_mod, d_mod = _apply_paths(
            constraints, base_design, base_ac, [(spec.path, delta, spec.mode)]
        )
        new_val, _ = _resolve_base_value(c_mod, d_mod, base_ac, spec.path)
        prepared.append((spec, clamped_step, new_val, base_val, unit, c_mod, d_mod))

    ac_map = _run_tasks(
        [
            (i, item[5], item[6], with_stability or item[0].stability)
            for i, item in enumerate(prepared)
        ],
        "Steps",
        [item[0].label for item in prepared],
        base_ac=base_ac,
        omp_threads=omp_threads,
    )
    results = [
        _make_point(spec, clamped_step, new_val, base_val, unit, ac_map[i], base_ac)
        for i, (spec, clamped_step, new_val, base_val, unit, _, _) in enumerate(prepared)
    ]
    results.sort(key=lambda r: abs(r.delta_mtom), reverse=True)
    return results


def calc_parameter_sweeps(
    constraints: Constraints,
    base_design: DesignParameters,
    base_ac: BatteryAircraft,
    specs: tuple[ParameterSpec, ...],
    with_stability: bool = False,
    omp_threads: int = 16,
) -> dict[str, list[SensitivityPoint]]:
    """Runs configured [start, stop, step] sweeps for all parameters with a sweep range."""
    sweep_specs = [
        (spec, _expand_sweep_range(spec.sweep))
        for spec in specs
        if spec.sweep is not None
    ]
    prepared: list[tuple[ParameterSpec, float, float, float, str, Constraints, DesignParameters]] = []
    for spec, steps in sweep_specs:
        base_val, unit = _resolve_base_value(constraints, base_design, base_ac, spec.path)
        for raw_step in steps:
            delta = raw_step / 100.0 if spec.mode == "rel" else raw_step
            c_mod, d_mod = _apply_paths(
                constraints, base_design, base_ac, [(spec.path, delta, spec.mode)]
            )
            new_val, _ = _resolve_base_value(c_mod, d_mod, base_ac, spec.path)
            prepared.append((spec, raw_step, new_val, base_val, unit, c_mod, d_mod))

    non_zero_tasks = [
        (i, item[5], item[6], with_stability or item[0].stability)
        for i, item in enumerate(prepared)
        if abs(item[1]) > 1e-12
    ]
    ac_map = _run_tasks(
        non_zero_tasks,
        "Sweeps",
        [f"{item[0].label} ({item[1]:+.3g})" for item in prepared],
        base_ac=base_ac,
        omp_threads=omp_threads,
    )
    for i, item in enumerate(prepared):
        if abs(item[1]) <= 1e-12:
            ac_map[i] = base_ac

    sweeps: dict[str, list[SensitivityPoint]] = {}
    cursor = 0
    for spec, steps in sweep_specs:
        sweeps[spec.label] = [
            _make_point(
                prepared[cursor + k][0],
                prepared[cursor + k][1],
                prepared[cursor + k][2],
                prepared[cursor + k][3],
                prepared[cursor + k][4],
                ac_map[cursor + k],
                base_ac,
            )
            for k in range(len(steps))
        ]
        cursor += len(steps)
    return sweeps


def calc_structural_snowball_factors(
    constraints: Constraints,
    base_design: DesignParameters,
    base_ac: BatteryAircraft,
    snowball_specs: tuple[tuple[str, tuple[str, ...]], ...],
    with_stability: bool = False,
    omp_threads: int = 16,
) -> list[StructuralSnowballResult]:
    """Calculates the kg MTOM / kg direct structural mass saving (snowball factor)."""
    prepared: list[tuple[str, Constraints, DesignParameters, SiValue]] = []
    for name, paths in snowball_specs:
        updates = [(p, -0.01, "rel") for p in paths]
        c_mod, d_mod = _apply_paths(constraints, base_design, base_ac, updates)

        ac_fixed = _converge(c_mod, d_mod, mtom_override=base_ac.mtom)
        ac_fixed.m_battery_required = base_ac.m_battery_required
        ac_fixed._update_components()
        direct_saving = SiValue(base_ac.mass.structure - ac_fixed.mass.structure, "kg")
        prepared.append((name, c_mod, d_mod, direct_saving))

    ac_map = _run_tasks(
        [(i, item[1], item[2], with_stability) for i, item in enumerate(prepared)],
        "Snowball",
        [item[0] for item in prepared],
        base_ac=base_ac,
        omp_threads=omp_threads,
    )

    results: list[StructuralSnowballResult] = []
    for i, (name, _, _, direct_saving) in enumerate(prepared):
        ac_conv = ac_map[i]
        total_mtom_saving = SiValue(base_ac.mtom - ac_conv.mtom, "kg")
        battery_saving = SiValue(base_ac.mass.battery - ac_conv.mass.battery, "kg")
        secondary_saving = SiValue(
            total_mtom_saving - direct_saving - battery_saving, "kg"
        )
        results.append(
            StructuralSnowballResult(
                component=name,
                direct_saving=direct_saving,
                total_mtom_saving=total_mtom_saving,
                battery_saving=battery_saving,
                secondary_saving=secondary_saving,
                mass_growth_factor=float(total_mtom_saving / direct_saving),
            )
        )
    return results


def print_parameter_study(
    step_results: list[SensitivityPoint],
    snowball_results: list[StructuralSnowballResult],
    base_ac: BatteryAircraft,
) -> None:
    """Prints realistic step sensitivity ranking and structural snowball factor summary."""
    print("=" * 88)
    print("               DESIGN PARAMETER STUDY & SENSITIVITY ANALYSIS")
    print("=" * 88)
    print(
        f"Reference Converged State: MTOM = {base_ac.mtom:.1f} | "
        f"Battery = {base_ac.mass.battery:.1f} | Structure = {base_ac.mass.structure:.1f} | "
        f"Trip = {_trip_kwh_per_pax_km(base_ac):.4f} kWh/(PAX*km) | L/D = {base_ac.aerodynamics.lift_to_drag_cruise:.2f}"
    )
    print("-" * 104)
    print("CONFIGURED REALISTIC PARAMETER STEPS (SORTED BY |dMTOM|):")
    print(
        f"{'Parameter Step':<30} | {'Base -> New':<15} | {'dMTOM [kg]':>10} | "
        f"{'dMTOM [%]':>9} | {'dBat [kg]':>9} | {'kWh/PAX*km':>10} | {'L/D':>5}"
    )
    print("-" * 104)
    for pt in step_results:
        pair = f"{pt.base_value:.3g} -> {pt.param_value:.3g}"
        print(
            f"{pt.label:<30} | {pair:<15} | {float(pt.delta_mtom):+10.1f} | "
            f"{pt.delta_mtom_pct:+8.2f}% | {float(pt.delta_battery):+9.1f} | "
            f"{pt.energy_per_pax_km:10.4f} | {pt.cruise_ld:5.2f}"
        )
    if snowball_results:
        print("-" * 88)
        print("STRUCTURAL MASS SNOWBALL FACTOR (1 kg DIRECT SAVING -> X kg TOTAL MTOM SAVING):")
        print(
            f"{'Structural Component (-1% Tech)':<32} | {'Direct':>8} | "
            f"{'dMTOM':>8} | {'dBat':>8} | {'dSec':>8} | {'kg/kg':>7}"
        )
        print("-" * 88)
        for res in snowball_results:
            print(
                f"{res.component:<32} | {float(res.direct_saving):7.2f}kg | "
                f"{float(res.total_mtom_saving):7.2f}kg | {float(res.battery_saving):7.2f}kg | "
                f"{float(res.secondary_saving):7.2f}kg | {res.mass_growth_factor:6.3f}"
            )
    print("=" * 88 + "\n")


def _build_summary_figure(
    step_results: list[SensitivityPoint],
    base_ac: BatteryAircraft,
) -> Figure:
    """Page 1: Clean sensitivity table across all configured design steps."""
    fig, ax = plt.subplots(figsize=(11.69, 8.27))
    ax.axis("off")

    fig.text(
        0.06,
        0.94,
        "Design Parameter Sensitivity Study — Summary Table",
        fontsize=17,
        fontweight="bold",
        color="#1f2d3d",
    )
    fig.text(
        0.06,
        0.905,
        f"Reference:  MTOM = {float(base_ac.mtom):.1f} kg   |   "
        f"Battery = {float(base_ac.mass.battery):.1f} kg   |   "
        f"Trip = {_trip_kwh_per_pax_km(base_ac):.4f} kWh/(PAX·km)   |   "
        f"L/D = {base_ac.aerodynamics.lift_to_drag_cruise:.2f}",
        fontsize=10.5,
        color="#34495e",
    )

    sens_rows = [
        [
            pt.label,
            f"{pt.base_value:.4g} {pt.unit}".strip(),
            f"{pt.param_value:.4g} {pt.unit}".strip(),
            f"{float(pt.delta_mtom):+.1f} kg",
            f"{pt.delta_mtom_pct:+.2f}%",
            f"{float(pt.delta_battery):+.1f} kg",
            f"{pt.energy_per_pax_km:.4f} ({pt.delta_energy_pct:+.1f}%)",
            f"{pt.cruise_ld:.2f}",
        ]
        for pt in step_results
    ]
    t1 = ax.table(
        cellText=sens_rows,
        colLabels=[
            "Parameter Step",
            "Base",
            "New",
            "dMTOM [kg]",
            "dMTOM [%]",
            "dBattery [kg]",
            "kWh/(PAX·km)",
            "L/D",
        ],
        loc="center",
        bbox=Bbox.from_bounds(0.0, 0.04, 1.0, 0.83),
    )
    t1.auto_set_font_size(False)
    t1.set_fontsize(9.0)
    for (row, _col), cell in t1.get_celld().items():
        if row == 0:
            cell.set_facecolor("#2c3e50")
            cell.set_text_props(color="white", fontweight="bold")
        elif row % 2 == 0:
            cell.set_facecolor("#f4f6f8")

    return fig


def _build_tornado_figure(step_results: list[SensitivityPoint]) -> Figure:
    """Page 2: Tornado chart of realistic parameter steps."""
    fig, ax = plt.subplots(figsize=(11.69, 8.27))
    labels = [pt.label for pt in step_results]
    d_mtom = [float(pt.delta_mtom) for pt in step_results]
    colors = ["#27ae60" if v < 0 else "#e74c3c" for v in d_mtom]
    y_pos = np.arange(len(labels))

    ax.barh(y_pos, d_mtom, height=0.62, color=colors, edgecolor="black", lw=0.6)
    ax.axvline(0.0, color="black", lw=1.0)
    for idx, pt in enumerate(step_results):
        val = float(pt.delta_mtom)
        offset = -6.0 if val < 0 else 6.0
        ha = "right" if val < 0 else "left"
        ax.text(
            val + offset,
            idx,
            f"{val:+.1f} kg ({pt.delta_mtom_pct:+.2f}%)",
            va="center",
            ha=ha,
            fontsize=8.5,
            fontweight="bold",
        )
    ax.set_yticks(y_pos)
    ax.set_yticklabels(labels, fontsize=9.5)
    ax.invert_yaxis()
    min_x = min(0.0, min(d_mtom)) * 1.45 - 20.0
    max_x = max(0.0, max(d_mtom)) * 1.45 + 20.0
    ax.set_xlim(min_x, max_x)
    ax.set_xlabel("Change in Converged MTOM [kg]", fontsize=11)
    ax.set_title("Realistic Design Parameter Steps — MTOM Impact", fontsize=14, fontweight="bold", pad=12)
    ax.grid(axis="x", linestyle=":", alpha=0.6)
    fig.tight_layout()
    return fig


def _build_snowball_figure(snowball_results: list[StructuralSnowballResult]) -> Figure:
    """Page 3: Structural mass snowball factor table and stacked bar breakdown."""
    fig, (ax_tbl, ax_bar) = plt.subplots(
        2, 1, figsize=(11.69, 8.27), gridspec_kw={"height_ratios": [1, 2.2]}
    )
    ax_tbl.axis("off")
    fig.suptitle(
        "Structural Mass Snowball Factor (Mass Growth Factor [kg/kg])",
        fontsize=14,
        fontweight="bold",
    )

    snow_rows = [
        [
            r.component,
            f"{float(r.direct_saving):.2f} kg",
            f"{float(r.total_mtom_saving):.2f} kg",
            f"{float(r.battery_saving):.2f} kg",
            f"{float(r.secondary_saving):.2f} kg",
            f"{r.mass_growth_factor:.3f} kg/kg",
        ]
        for r in snowball_results
    ]
    tbl = ax_tbl.table(
        cellText=snow_rows,
        colLabels=["Structural Component (-1% Tech)", "Direct", "Total dMTOM", "Battery", "Secondary", "Factor"],
        loc="center",
        bbox=Bbox.from_bounds(0.0, 0.05, 1.0, 0.85),
    )
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(9.5)
    for (row, _col), cell in tbl.get_celld().items():
        if row == 0:
            cell.set_facecolor("#1e8449")
            cell.set_text_props(color="white", fontweight="bold")
        elif row % 2 == 0:
            cell.set_facecolor("#f4f6f8")

    comp_names = [r.component.replace(" (-1% Tech Factor)", "") for r in snowball_results]
    x_s = np.arange(len(comp_names))
    direct_per_kg = [1.0 for _ in snowball_results]
    bat_per_kg = [float(r.battery_saving / r.direct_saving) for r in snowball_results]
    sec_per_kg = [float(r.secondary_saving / r.direct_saving) for r in snowball_results]

    ax_bar.bar(x_s, direct_per_kg, 0.45, label="Direct Structural Saving (1.00 kg)", color="#34495e")
    ax_bar.bar(x_s, bat_per_kg, 0.45, bottom=direct_per_kg, label="Battery Snowball Saving", color="#e74c3c")
    bottom_sec = [d + b for d, b in zip(direct_per_kg, bat_per_kg)]
    ax_bar.bar(x_s, sec_per_kg, 0.45, bottom=bottom_sec, label="Secondary Structure & Systems", color="#3498db")

    for idx, res in enumerate(snowball_results):
        ax_bar.text(
            idx,
            res.mass_growth_factor + 0.06,
            f"{res.mass_growth_factor:.2f} kg/kg",
            ha="center",
            va="bottom",
            fontsize=10.5,
            fontweight="bold",
        )
    ax_bar.set_xticks(x_s)
    ax_bar.set_xticklabels(comp_names, fontsize=10.5)
    ax_bar.set_ylim(0, max(r.mass_growth_factor for r in snowball_results) * 1.22)
    ax_bar.set_ylabel("Total MTOM Saved per kg Structure [kg/kg]", fontsize=10.5)
    ax_bar.grid(axis="y", linestyle=":", alpha=0.6)
    ax_bar.legend(loc="lower right", fontsize=9.5, framealpha=0.95)
    fig.tight_layout()
    return fig


def _build_sweep_figures(sweeps: dict[str, list[SensitivityPoint]]) -> list[Figure]:
    """Builds 2x3 subplot grids of parameter sweeps vs. MTOM [kg] and kWh/(PAX·km)."""
    items = [(name, pts) for name, pts in sweeps.items() if pts]
    figs: list[Figure] = []
    chunk_size = 6

    for i in range(0, len(items), chunk_size):
        chunk = items[i : i + chunk_size]
        page_num = i // chunk_size + 1
        fig, axes = plt.subplots(2, 3, figsize=(12.8, 8.27))
        fig.suptitle(
            f"Parameter Sweeps: MTOM & Specific Energy (Page {page_num})",
            fontsize=14,
            fontweight="bold",
        )
        flat_axes = list(axes.flat)

        for ax, (name, pts) in zip(flat_axes, chunk):
            xs = [p.param_value for p in pts]
            ys_mtom = [float(p.mtom) for p in pts]
            ys_eff = [p.energy_per_pax_km for p in pts]
            base_x = pts[0].base_value
            unit = f" [{pts[0].unit}]" if pts[0].unit else " [-]"
            title = name.split(" (")[0]

            l1 = ax.plot(xs, ys_mtom, "-o", markersize=4.2, lw=2.0, color="#2980b9", label="MTOM [kg]")
            l_ref = ax.axvline(base_x, color="#7f8c8d", ls=":", lw=1.2, label=f"Ref: {base_x:.3g}")
            ax.set_title(title, fontsize=10.5, fontweight="bold")
            ax.set_xlabel(f"{title}{unit}", fontsize=9)
            ax.set_ylabel("MTOM [kg]", fontsize=8.5, color="#2980b9")
            ax.tick_params(axis="y", labelcolor="#2980b9", labelsize=8)
            ax.grid(True, linestyle=":", alpha=0.6)

            ax2 = ax.twinx()
            l2 = ax2.plot(
                xs,
                ys_eff,
                "--s",
                markersize=3.8,
                lw=1.7,
                color="#e67e22",
                label="kWh/(PAX·km)",
            )
            ax2.set_ylabel("kWh/(PAX·km)", fontsize=8.5, color="#e67e22")
            ax2.tick_params(axis="y", labelcolor="#e67e22", labelsize=8)

            lines = [*l1, *l2, l_ref]
            ax.legend(lines, [str(ln.get_label()) for ln in lines], loc="best", fontsize=7.2)

        for ax in flat_axes[len(chunk) :]:
            ax.axis("off")

        fig.tight_layout(w_pad=2.2)
        figs.append(fig)

    return figs


def export_parameter_study_pdf(
    step_results: list[SensitivityPoint],
    sweeps: dict[str, list[SensitivityPoint]],
    snowball_results: list[StructuralSnowballResult],
    base_ac: BatteryAircraft,
    output_path: Path,
    show: bool = False,
) -> Path:
    """Exports a clean multi-page landscape PDF report of the parameter study."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figs: list[Figure] = [
        _build_summary_figure(step_results, base_ac),
        _build_tornado_figure(step_results),
    ]
    if snowball_results:
        figs.append(_build_snowball_figure(snowball_results))
    figs.extend(_build_sweep_figures(sweeps))
    with PdfPages(output_path) as pdf:
        for fig in figs:
            pdf.savefig(fig)
    if show:
        plt.show()
    else:
        for fig in figs:
            plt.close(fig)
    return output_path


def _parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parent.parent.parent
    parser = argparse.ArgumentParser(description="Parameter sensitivity study.")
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
        "--config",
        type=Path,
        default=Path(__file__).resolve().parent / "parameter_study_config.json",
        help="Path to parameter study JSON config.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output PDF path (defaults to output/parameter_study[_baseline][_stability].pdf).",
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="Also display interactive matplotlib windows after saving the PDF.",
    )
    parser.add_argument(
        "--stability",
        action="store_true",
        help="Re-size HTP/VTP via VSPAERO stability loop for every study point.",
    )
    parser.add_argument(
        "--omp-threads",
        type=int,
        default=16,
        help="OpenMP threads passed to VSPAERO when --stability is enabled (default: 16).",
    )
    args = parser.parse_args()
    if args.baseline:
        args.design = root / "config" / "design_parameters_baseline.json"
    if args.output is None:
        stem = "parameter_study_baseline" if args.baseline else "parameter_study"
        if args.stability:
            stem = f"{stem}_stability"
        args.output = root / "output" / f"{stem}.pdf"
    return args


if __name__ == "__main__":
    args = _parse_args()
    specs, snowball_specs = load_study_config(args.config)
    constraints = load_constraints()
    base_design = load_design_parameters(args.design)
    use_base_stability = args.stability or any(spec.stability for spec in specs)
    base_ac = _converge(
        constraints,
        base_design,
        with_stability=use_base_stability,
        omp_threads=args.omp_threads,
    )

    step_results = calc_step_sensitivities(
        constraints,
        base_design,
        base_ac,
        specs,
        with_stability=args.stability,
        omp_threads=args.omp_threads,
    )
    sweeps = calc_parameter_sweeps(
        constraints,
        base_design,
        base_ac,
        specs,
        with_stability=args.stability,
        omp_threads=args.omp_threads,
    )
    snowball = calc_structural_snowball_factors(
        constraints,
        base_design,
        base_ac,
        snowball_specs,
        with_stability=args.stability,
        omp_threads=args.omp_threads,
    )

    print_parameter_study(step_results, snowball, base_ac)
    pdf_path = export_parameter_study_pdf(
        step_results, sweeps, snowball, base_ac, args.output, show=args.show
    )
    print(f"PDF report saved to: {pdf_path}")
