"""Interactive side-by-side comparison of two aircraft design configurations.

Run from project root:
    uv run python scripts/studies/compare_designs.py
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, fields, is_dataclass
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.transforms import Bbox

_ROOT = Path(__file__).resolve().parent.parent.parent
_SRC_DIR = _ROOT / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from analysis.aircraft import BatteryAircraft  # noqa: E402
from analysis.reference_aircraft import ReferenceAircraft, load_reference_aircraft  # noqa: E402
from analysis.vspaero_stability import run_vspaero_stability_loop  # noqa: E402
from data import DesignParameters, UnitValue, load_constraints, load_design_parameters  # noqa: E402


@dataclass(frozen=True)
class ComparisonMetric:
    """Single comparable metric across two aircraft configurations."""

    name: str
    unit: str
    base_value: float
    target_value: float

    @property
    def delta(self) -> float:
        """Absolute difference (target - base)."""
        return self.target_value - self.base_value

    @property
    def delta_pct(self) -> float:
        """Relative difference [%]."""
        return 0.0 if abs(self.base_value) < 1e-12 else (self.delta / self.base_value) * 100.0


def build_comparison_metrics(
    base_ac: BatteryAircraft,
    target_ac: BatteryAircraft,
    stability: bool = False,
) -> list[ComparisonMetric]:
    """Collects key mass, geometry, aerodynamic, and performance metrics."""
    rows: list[tuple[str, str, Any, Any]] = [
        ("MTOM", "kg", base_ac.mtom, target_ac.mtom),
        ("Battery Pack Mass", "kg", base_ac.mass.battery, target_ac.mass.battery),
        ("Operating Empty Mass (OEM)", "kg", base_ac.mass.operating_empty, target_ac.mass.operating_empty),
        ("Total Structure Mass", "kg", base_ac.mass.structure, target_ac.mass.structure),
        ("  Wing Mass", "kg", base_ac.wing.mass, target_ac.wing.mass),
        ("  Fuselage Mass", "kg", base_ac.fuselage.mass, target_ac.fuselage.mass),
        ("  Empennage Mass", "kg", base_ac.empennage.mass, target_ac.empennage.mass),
        ("  Landing Gear Mass", "kg", base_ac.mass.landing_gear, target_ac.mass.landing_gear),
        ("  Pylons Mass", "kg", base_ac.mass.pylons, target_ac.mass.pylons),
        ("Systems Mass", "kg", base_ac.mass.systems, target_ac.mass.systems),
        ("Engine Mass", "kg", base_ac.mass.engine, target_ac.mass.engine),
        ("Wing Area S_W", "m^2", base_ac.wing.area, target_ac.wing.area),
        ("Wingspan b_W", "m", base_ac.wing.span, target_ac.wing.span),
        ("Wing Aspect Ratio", "-", base_ac.wing.aspect_ratio, target_ac.wing.aspect_ratio),
        ("Wing Bending Relief", "-", base_ac.wing.bending_relief_factor, target_ac.wing.bending_relief_factor),
        ("HTP Area S_H", "m^2", base_ac.empennage.horizontal_tail_area, target_ac.empennage.horizontal_tail_area),
        ("VTP Area S_V", "m^2", base_ac.empennage.vertical_tail_area, target_ac.empennage.vertical_tail_area),
        ("Fuselage Length", "m", base_ac.fuselage.length, target_ac.fuselage.length),
        ("Fuselage Width", "m", base_ac.fuselage.width, target_ac.fuselage.width),
        ("Zero-Lift Drag C_D0", "-", base_ac.aerodynamics.zero_lift_drag_coefficient, target_ac.aerodynamics.zero_lift_drag_coefficient),
        ("Cruise L/D", "-", base_ac.aerodynamics.lift_to_drag_cruise, target_ac.aerodynamics.lift_to_drag_cruise),
        ("Take-Off CL_max", "-", base_ac.aerodynamics.c_l_max_takeoff, target_ac.aerodynamics.c_l_max_takeoff),
        ("Landing CL_max", "-", base_ac.aerodynamics.c_l_max_landing, target_ac.aerodynamics.c_l_max_landing),
        ("CoG Travel (% MAC)", "%", float(base_ac.cog.cg_travel_mac) * 100.0, float(target_ac.cog.cg_travel_mac) * 100.0),
        ("Design Wing Loading", "kg/m^2", base_ac.wing_loading_design, target_ac.wing_loading_design),
        ("Required Take-Off Power", "kW", base_ac.required_takeoff_power.to("kW"), target_ac.required_takeoff_power.to("kW")),
        ("Mission Energy (Detailed)", "kWh", base_ac.mission_energy.total_mission_energy().to("kWh"), target_ac.mission_energy.total_mission_energy().to("kWh")),
        ("Equiv. Cruise Range", "nm", base_ac.range.to("nm"), target_ac.range.to("nm")),
    ]
    if stability:
        rows.extend([
            ("HTP Volume Coeff c_HT", "-", base_ac.empennage.horizontal_volume_coefficient, target_ac.empennage.horizontal_volume_coefficient),
            ("VTP Volume Coeff c_VT", "-", base_ac.empennage.vertical_volume_coefficient, target_ac.empennage.vertical_volume_coefficient),
            ("Static Margin Aft", "%", float(base_ac.stability.sm_aft) * 100.0, float(target_ac.stability.sm_aft) * 100.0),
            ("Static Margin Fwd", "%", float(base_ac.stability.sm_fwd) * 100.0, float(target_ac.stability.sm_fwd) * 100.0),
            ("Directional Stability C_n_beta", "1/rad", base_ac.stability.c_n_beta, target_ac.stability.c_n_beta),
        ])
    return [ComparisonMetric(n, u, float(b), float(t)) for n, u, b, t in rows]


def diff_design_parameters(
    base: DesignParameters,
    target: DesignParameters,
) -> list[tuple[str, str, str]]:
    """Returns (path, base_value, target_value) differences between two designs."""
    diffs: list[tuple[str, str, str]] = []

    def _fmt(val: Any) -> str:
        if val is None:
            return "null"
        if isinstance(val, UnitValue):
            return f"{val.value:g} {val.unit}".strip()
        return f"{val:g}" if isinstance(val, float) else str(val)

    def _walk(b_obj: Any, t_obj: Any, prefix: str) -> None:
        if is_dataclass(b_obj) and is_dataclass(t_obj) and not isinstance(b_obj, UnitValue):
            for f in fields(b_obj):
                _walk(getattr(b_obj, f.name), getattr(t_obj, f.name), f"{prefix}.{f.name}" if prefix else f.name)
            return
        if isinstance(b_obj, UnitValue) and isinstance(t_obj, UnitValue):
            changed = abs(b_obj.value - t_obj.value) > 1e-12 or b_obj.unit != t_obj.unit
        elif isinstance(b_obj, float) and isinstance(t_obj, float):
            changed = abs(b_obj - t_obj) > 1e-12
        else:
            changed = b_obj != t_obj
        if changed:
            diffs.append((prefix, _fmt(b_obj), _fmt(t_obj)))

    _walk(base, target, "")
    return diffs


def print_parameter_diffs(diffs: list[tuple[str, str, str]], base_label: str, target_label: str) -> None:
    """Prints differing input parameters between base and target designs."""
    print(f"\nINPUT PARAMETER DIFFERENCES: {base_label} vs. {target_label}")
    print("-" * 86)
    if not diffs:
        print("  (no differing input parameters)")
    else:
        print(f"{'Parameter':<46} | {base_label[:16]:>16} | {target_label[:16]:>16}")
        print("-" * 86)
        for path, b_val, t_val in diffs:
            print(f"{path:<46} | {b_val:>16} | {t_val:>16}")
    print("-" * 86)


def print_comparison(metrics: list[ComparisonMetric], base_label: str, target_label: str) -> None:
    """Prints a formatted side-by-side comparison table."""
    print(f"\nDESIGN COMPARISON: {base_label} vs. {target_label}")
    print("-" * 86)
    print(f"{'Metric':<30} | {'Unit':<6} | {base_label[:12]:>12} | {target_label[:12]:>12} | {'Delta':>10} | {'Delta %':>8}")
    print("-" * 86)
    for m in metrics:
        print(f"{m.name:<30} | {m.unit:<6} | {m.base_value:12.2f} | {m.target_value:12.2f} | {m.delta:+10.2f} | {m.delta_pct:+7.1f}%")
    print("-" * 86 + "\n")


def _styled_table_page(
    title: str,
    col_labels: list[str],
    rows: list[list[str]],
    col_widths: list[float] | None = None,
    fontsize: float = 8.5,
) -> plt.Figure:
    """Builds a landscape A4 table figure with consistent header and zebra styling."""
    fig, ax = plt.subplots(figsize=(11.69, 8.27))
    ax.axis("off")
    fig.text(0.06, 0.94, title, fontsize=15, fontweight="bold", color="#1f2d3d")
    tbl = ax.table(
        cellText=rows,
        colLabels=col_labels,
        colWidths=col_widths,
        loc="center",
        bbox=Bbox.from_bounds(0.0, 0.04, 1.0, 0.86),
    )
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(fontsize)
    for (row, _col), cell in tbl.get_celld().items():
        if row == 0:
            cell.set_facecolor("#2c3e50")
            cell.set_text_props(color="white", fontweight="bold")
        elif row % 2 == 0:
            cell.set_facecolor("#f4f6f8")
    return fig


def export_comparison_pdf(
    metrics: list[ComparisonMetric],
    base_ac: BatteryAircraft,
    target_ac: BatteryAircraft,
    ref_ac: ReferenceAircraft,
    base_label: str,
    target_label: str,
    param_diffs: list[tuple[str, str, str]],
    output_path: Path,
    show: bool = False,
) -> Path:
    """Exports a 4-page landscape PDF comparing metrics, masses, deltas, and input diffs."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figs: list[plt.Figure] = []

    figs.append(
        _styled_table_page(
            f"Design Configuration Comparison: {base_label} vs. {target_label}",
            ["Metric", "Unit", base_label, target_label, "Delta", "Delta %"],
            [[m.name, m.unit, f"{m.base_value:.2f}", f"{m.target_value:.2f}", f"{m.delta:+.2f}", f"{m.delta_pct:+.1f}%"] for m in metrics],
        )
    )

    # Page 2: Mass breakdown
    fig2, (ax_stack, ax_struct) = plt.subplots(1, 2, figsize=(11.69, 8.27))
    fig2.suptitle(f"Mass Breakdown Comparison — {base_label} vs. {target_label}", fontsize=14, fontweight="bold")
    cats = ["Structure", "Propulsion", "Systems & Furn.", "Operator Items", "Payload", "Battery / Fuel"]
    colors = ["#4a7bb0", "#e67e22", "#27ae60", "#95a5a6", "#9b59b6", "#e74c3c"]
    ref_vals = [
        float(ref_ac.data.mass.wing.si + ref_ac.data.mass.fuselage.si + ref_ac.data.mass.landingGear.si + ref_ac.data.mass.empennage.si + ref_ac.data.mass.pylons.si),
        float(ref_ac.data.mass.engine.si),
        float(ref_ac.data.mass.systems.si + ref_ac.data.mass.furnishings.si),
        float(ref_ac.data.mass.operatorItems.si),
        float(ref_ac.data.mass.payload.si),
        float(ref_ac.data.fuel.total.si),
    ]
    base_vals = [float(base_ac.mass.structure), float(base_ac.mass.engine), float(base_ac.mass.systems + base_ac.mass.furnishings), float(base_ac.mass.operator_items), float(base_ac.mass.payload), float(base_ac.mass.battery)]
    target_vals = [float(target_ac.mass.structure), float(target_ac.mass.engine), float(target_ac.mass.systems + target_ac.mass.furnishings), float(target_ac.mass.operator_items), float(target_ac.mass.payload), float(target_ac.mass.battery)]

    xs = np.arange(3)
    bottoms = np.zeros(3)
    for cat, col, rv, bv, tv in zip(cats, colors, ref_vals, base_vals, target_vals):
        vals = np.array([rv, bv, tv])
        ax_stack.bar(xs, vals, 0.5, bottom=bottoms, color=col, edgecolor="white", label=cat)
        for j, v in enumerate(vals):
            if v > 350:
                ax_stack.text(j, bottoms[j] + v / 2, f"{v:.0f}", ha="center", va="center", color="white", fontsize=8.5, fontweight="bold")
        bottoms += vals
    for j, tot in enumerate(bottoms):
        ax_stack.text(j, tot + 150, f"{tot:.0f} kg", ha="center", va="bottom", fontsize=9.5, fontweight="bold")
    ax_stack.set_xticks(xs)
    ax_stack.set_xticklabels(["Do 228 (Ref)", base_label, target_label], fontsize=10, fontweight="bold")
    ax_stack.set_ylabel("Mass [kg]")
    ax_stack.set_ylim(0, max(bottoms) * 1.12)
    ax_stack.grid(axis="y", linestyle=":", alpha=0.6)
    ax_stack.legend(loc="upper right", fontsize=8.5)

    parts = ["Wing", "Fuselage", "Empennage", "Landing Gear", "Pylons"]
    b_parts = [float(base_ac.wing.mass), float(base_ac.fuselage.mass), float(base_ac.empennage.mass), float(base_ac.mass.landing_gear), float(base_ac.mass.pylons)]
    t_parts = [float(target_ac.wing.mass), float(target_ac.fuselage.mass), float(target_ac.empennage.mass), float(target_ac.mass.landing_gear), float(target_ac.mass.pylons)]
    yp = np.arange(len(parts))
    ax_struct.barh(yp + 0.18, b_parts, 0.35, label=base_label, color="#7fb3d5", edgecolor="black", lw=0.5)
    ax_struct.barh(yp - 0.18, t_parts, 0.35, label=target_label, color="#27ae60", edgecolor="black", lw=0.5)
    for i, (bv, tv) in enumerate(zip(b_parts, t_parts)):
        ax_struct.text(bv + 15, i + 0.18, f"{bv:.0f}", va="center", fontsize=8.5)
        ax_struct.text(tv + 15, i - 0.18, f"{tv:.0f}", va="center", fontsize=8.5, fontweight="bold")
    ax_struct.set_yticks(yp)
    ax_struct.set_yticklabels(parts, fontsize=10)
    ax_struct.invert_yaxis()
    ax_struct.set_xlim(0, max(max(b_parts), max(t_parts)) * 1.2)
    ax_struct.set_xlabel("Mass [kg]")
    ax_struct.set_title("Structural Component Comparison", fontsize=11.5, fontweight="bold")
    ax_struct.grid(axis="x", linestyle=":", alpha=0.6)
    ax_struct.legend(loc="lower right", fontsize=9)
    fig2.tight_layout()
    figs.append(fig2)

    # Page 3: Relative deltas
    fig3, ax3 = plt.subplots(figsize=(11.69, 8.27))
    key_metrics = [m for m in metrics if not m.name.startswith("  ") and m.name != "Equiv. Cruise Range"]
    k_pct = [m.delta_pct for m in key_metrics]
    yk = np.arange(len(key_metrics))
    ax3.barh(yk, k_pct, height=0.6, color=["#27ae60" if p <= 0 else "#e74c3c" for p in k_pct], edgecolor="black", lw=0.6)
    ax3.axvline(0.0, color="black", lw=1.0)
    for i, m in enumerate(key_metrics):
        off, ha = (-1.0, "right") if m.delta_pct < 0 else (1.0, "left")
        ax3.text(m.delta_pct + off, i, f"{m.delta_pct:+.1f}% ({m.delta:+.1f} {m.unit})", va="center", ha=ha, fontsize=8.5, fontweight="bold")
    ax3.set_yticks(yk)
    ax3.set_yticklabels([f"{m.name} [{m.unit}]" for m in key_metrics], fontsize=9.5)
    ax3.invert_yaxis()
    ax3.set_xlim(min(-10.0, min(k_pct) * 1.35), max(10.0, max(k_pct) * 1.35))
    ax3.set_xlabel(f"Relative Change ({target_label} vs. {base_label}) [%]", fontsize=11)
    ax3.set_title(f"Relative Design Differences: {target_label} vs. {base_label}", fontsize=14, fontweight="bold", pad=12)
    ax3.grid(axis="x", linestyle=":", alpha=0.6)
    fig3.tight_layout(pad=1.5)
    figs.append(fig3)

    # Page 4: Input parameter differences
    diff_rows = [list(r) for r in param_diffs] or [["(no differing input parameters)", "-", "-"]]
    figs.append(
        _styled_table_page(
            f"Changed Input Parameters: {base_label} vs. {target_label}",
            ["Parameter", base_label, target_label],
            diff_rows,
            col_widths=[0.54, 0.23, 0.23],
            fontsize=9.0 if len(diff_rows) <= 24 else 7.5,
        )
    )

    with PdfPages(output_path) as pdf:
        for fig in figs:
            pdf.savefig(fig)
    if show:
        plt.show()
    else:
        for fig in figs:
            plt.close(fig)
    return output_path


def _default_label(path: Path) -> str:
    """Derives a clean display label from a design parameters JSON filename."""
    return path.stem.replace("design_parameters_", "").replace("design_parameters", "modern").replace("_", " ").title()


def _prompt_choice(
    configs: list[Path], prompt: str, default_idx: int, *, allow_live_edit: bool = False
) -> Path | None:
    """Prompts the user to choose a configuration file by number (None = live-edit)."""
    min_idx = 0 if allow_live_edit else 1
    while True:
        raw = input(f"{prompt} [{default_idx}]: ").strip()
        if not raw:
            return None if default_idx == 0 and allow_live_edit else configs[default_idx - 1]
        if raw.isdigit() and min_idx <= int(raw) <= len(configs):
            return None if int(raw) == 0 else configs[int(raw) - 1]
        print(f"Please enter a number between {min_idx} and {len(configs)}.")


def _prompt_yes_no(prompt: str, default: bool = False) -> bool:
    """Prompts for a yes/no answer with a default."""
    suffix = "Y/n" if default else "y/N"
    raw = input(f"{prompt} ({suffix}) [{'Y' if default else 'N'}]: ").strip().lower()
    return default if not raw else raw in ("y", "yes", "j", "ja")


def _converge(constraints: Any, design: DesignParameters, ref: ReferenceAircraft, stability: bool) -> BatteryAircraft:
    """Converges MTOM and optionally sizes the empennage via VSPAERO stability loop."""
    if stability:
        return run_vspaero_stability_loop(constraints, design, ref)
    ac = BatteryAircraft(constraints, design, ref)
    ac.converge_mtom()
    return ac


def _report_comparison(
    base_design: DesignParameters,
    base_ac: BatteryAircraft,
    base_label: str,
    target_design: DesignParameters,
    target_ac: BatteryAircraft,
    target_ref: ReferenceAircraft,
    target_label: str,
    stability: bool,
    show_plots: bool,
    output_path: Path,
) -> None:
    """Prints parameter diffs + metrics and writes the comparison PDF."""
    diffs = diff_design_parameters(base_design, target_design)
    metrics = build_comparison_metrics(base_ac, target_ac, stability=stability)
    print_parameter_diffs(diffs, base_label, target_label)
    print_comparison(metrics, base_label, target_label)
    export_comparison_pdf(
        metrics, base_ac, target_ac, target_ref, base_label, target_label, diffs, output_path, show=show_plots
    )
    print(f"PDF report saved to: {output_path}\n")


def main() -> None:
    """Runs the interactive CLI configuration comparison."""
    configs = sorted((_ROOT / "config").glob("design_parameters*.json"))
    if not configs:
        raise FileNotFoundError(f"No design_parameters*.json files found in {_ROOT / 'config'}")

    print("\nAvailable configurations in config/:")
    print("  [0] Live-Edit (target only: edit base file in place)")
    for idx, cfg in enumerate(configs, start=1):
        print(f"  [{idx}] {cfg.name} ({_default_label(cfg)})")

    default_base = next((i for i, p in enumerate(configs, 1) if "baseline" in p.name), 1)
    default_target = next((i for i, p in enumerate(configs, 1) if p.name == "design_parameters.json"), 1)

    base_path = _prompt_choice(configs, "\nBase configuration", default_base)
    assert base_path is not None
    base_label = input(f"Base name [{_default_label(base_path)}]: ").strip() or _default_label(base_path)
    target_path = _prompt_choice(configs, "Target configuration (0 = live-edit)", default_target, allow_live_edit=True)
    target_label = (
        "" if target_path is None
        else (input(f"Target name [{_default_label(target_path)}]: ").strip() or _default_label(target_path))
    )
    stability = _prompt_yes_no("Run VSPAERO stability loop", default=False)
    show_plots = _prompt_yes_no("Show plots interactively", default=False)

    constraints = load_constraints()
    base_design = load_design_parameters(base_path)
    base_ref = load_reference_aircraft(design=base_design)
    base_ac = _converge(constraints, base_design, base_ref, stability)
    output_path = _ROOT / "output" / "design_comparison.pdf"

    if target_path is not None:
        target_design = load_design_parameters(target_path)
        target_ref = load_reference_aircraft(design=target_design)
        target_ac = _converge(constraints, target_design, target_ref, stability)
        _report_comparison(
            base_design, base_ac, base_label, target_design, target_ac, target_ref, target_label,
            stability, show_plots, output_path,
        )
        return

    print(f"\nSnapshot '{base_label}' captured from {base_path.name}: MTOM = {base_ac.mtom:.1f}, Battery = {base_ac.mass.battery:.1f}")
    while True:
        try:
            cmd = input(f"Edit {base_path.name}, save, and press [Enter] to compare ('u' = update snapshot, 'q' = quit): ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nExited.")
            break
        if cmd in ("q", "quit", "exit"):
            break
        target_design = load_design_parameters(base_path)
        target_ref = load_reference_aircraft(design=target_design)
        target_ac = _converge(constraints, target_design, target_ref, stability)
        if cmd == "u":
            base_design, base_ac = target_design, target_ac
            base_label = input(f"New snapshot name [{base_label}]: ").strip() or base_label
            print(f"Snapshot '{base_label}' updated: MTOM = {base_ac.mtom:.1f}, Battery = {base_ac.mass.battery:.1f}\n")
            continue
        edited_label = input("Target name [Edited]: ").strip() or "Edited"
        _report_comparison(
            base_design, base_ac, base_label, target_design, target_ac, target_ref, edited_label,
            stability, show_plots, output_path,
        )


if __name__ == "__main__":
    main()
