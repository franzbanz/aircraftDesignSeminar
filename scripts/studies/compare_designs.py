"""Side-by-side comparison of two aircraft design configurations.

NOTE: Unverified AI-generated code — review and validate before using.

Compares mass breakdown, geometry, aerodynamics, performance, and mission energy
between two design parameter JSON files (defaults to ``design_parameters_baseline.json``
vs. ``design_parameters.json``) and exports a multi-page PDF report.

Run from project root:
    uv run python scripts/studies/compare_designs.py
    uv run python scripts/studies/compare_designs.py --base design_parameters_baseline.json --target design_parameters.json
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.transforms import Bbox

_SRC_DIR = Path(__file__).resolve().parent.parent.parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from analysis.aircraft import BatteryAircraft  # noqa: E402
from analysis.reference_aircraft import ReferenceAircraft, load_reference_aircraft  # noqa: E402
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
        if abs(self.base_value) < 1e-12:
            return 0.0
        return (self.delta / self.base_value) * 100.0


def build_comparison_metrics(
    base_ac: BatteryAircraft,
    target_ac: BatteryAircraft,
) -> list[ComparisonMetric]:
    """Collects key mass, geometry, aerodynamic, and performance metrics."""
    return [
        ComparisonMetric("MTOM", "kg", float(base_ac.mtom), float(target_ac.mtom)),
        ComparisonMetric("Battery Pack Mass", "kg", float(base_ac.mass.battery), float(target_ac.mass.battery)),
        ComparisonMetric("Operating Empty Mass (OEM)", "kg", float(base_ac.mass.operating_empty), float(target_ac.mass.operating_empty)),
        ComparisonMetric("Total Structure Mass", "kg", float(base_ac.mass.structure), float(target_ac.mass.structure)),
        ComparisonMetric("  Wing Mass", "kg", float(base_ac.wing.mass), float(target_ac.wing.mass)),
        ComparisonMetric("  Fuselage Mass", "kg", float(base_ac.fuselage.mass), float(target_ac.fuselage.mass)),
        ComparisonMetric("  Empennage Mass", "kg", float(base_ac.empennage.mass), float(target_ac.empennage.mass)),
        ComparisonMetric("  Landing Gear Mass", "kg", float(base_ac.mass.landing_gear), float(target_ac.mass.landing_gear)),
        ComparisonMetric("  Pylons Mass", "kg", float(base_ac.mass.pylons), float(target_ac.mass.pylons)),
        ComparisonMetric("Systems Mass", "kg", float(base_ac.mass.systems), float(target_ac.mass.systems)),
        ComparisonMetric("Engine Mass", "kg", float(base_ac.mass.engine), float(target_ac.mass.engine)),
        ComparisonMetric("Wing Area S_W", "m^2", float(base_ac.wing.area), float(target_ac.wing.area)),
        ComparisonMetric("Wingspan b_W", "m", float(base_ac.wing.span), float(target_ac.wing.span)),
        ComparisonMetric("Wing Aspect Ratio", "-", float(base_ac.wing.aspect_ratio), float(target_ac.wing.aspect_ratio)),
        ComparisonMetric("Wing Bending Relief", "-", float(base_ac.wing.bending_relief_factor), float(target_ac.wing.bending_relief_factor)),
        ComparisonMetric("HTP Area S_H", "m^2", float(base_ac.empennage.horizontal_tail_area), float(target_ac.empennage.horizontal_tail_area)),
        ComparisonMetric("VTP Area S_V", "m^2", float(base_ac.empennage.vertical_tail_area), float(target_ac.empennage.vertical_tail_area)),
        ComparisonMetric("Fuselage Length", "m", float(base_ac.fuselage.length), float(target_ac.fuselage.length)),
        ComparisonMetric("Fuselage Width", "m", float(base_ac.fuselage.width), float(target_ac.fuselage.width)),
        ComparisonMetric("Zero-Lift Drag C_D0", "-", float(base_ac.aerodynamics.zero_lift_drag_coefficient), float(target_ac.aerodynamics.zero_lift_drag_coefficient)),
        ComparisonMetric("Cruise L/D", "-", float(base_ac.aerodynamics.lift_to_drag_cruise), float(target_ac.aerodynamics.lift_to_drag_cruise)),
        ComparisonMetric("Take-Off CL_max", "-", float(base_ac.aerodynamics.c_l_max_takeoff), float(target_ac.aerodynamics.c_l_max_takeoff)),
        ComparisonMetric("Landing CL_max", "-", float(base_ac.aerodynamics.c_l_max_landing), float(target_ac.aerodynamics.c_l_max_landing)),
        ComparisonMetric("CoG Travel (% MAC)", "%", float(base_ac.cog.cg_travel_mac) * 100.0, float(target_ac.cog.cg_travel_mac) * 100.0),
        ComparisonMetric("Design Wing Loading", "kg/m^2", float(base_ac.wing_loading_design), float(target_ac.wing_loading_design)),
        ComparisonMetric("Required Take-Off Power", "kW", float(base_ac.required_takeoff_power.to("kW")), float(target_ac.required_takeoff_power.to("kW"))),
        ComparisonMetric("Mission Energy (Detailed)", "kWh", float(base_ac.mission_energy.total_mission_energy().to("kWh")), float(target_ac.mission_energy.total_mission_energy().to("kWh"))),
        ComparisonMetric("Equiv. Cruise Range", "nm", float(base_ac.range.to("nm")), float(target_ac.range.to("nm"))),
    ]


def print_comparison(
    metrics: list[ComparisonMetric],
    base_label: str,
    target_label: str,
) -> None:
    """Prints a formatted side-by-side comparison table."""
    print("=" * 86)
    print(f"  DESIGN COMPARISON: {base_label}  vs.  {target_label}")
    print("=" * 86)
    print(f"{'Metric':<30} | {'Unit':<6} | {base_label[:12]:>12} | {target_label[:12]:>12} | {'Delta':>10} | {'Delta %':>8}")
    print("-" * 86)
    for m in metrics:
        print(
            f"{m.name:<30} | {m.unit:<6} | {m.base_value:12.2f} | "
            f"{m.target_value:12.2f} | {m.delta:+10.2f} | {m.delta_pct:+7.1f}%"
        )
    print("=" * 86 + "\n")


def export_comparison_pdf(
    metrics: list[ComparisonMetric],
    base_ac: BatteryAircraft,
    target_ac: BatteryAircraft,
    ref_ac: ReferenceAircraft,
    base_label: str,
    target_label: str,
    output_path: Path,
    show: bool = False,
) -> Path:
    """Exports a 3-page landscape PDF comparing two aircraft configurations."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figs = []

    # Page 1: Comparison table
    fig1, ax1 = plt.subplots(figsize=(11.69, 8.27))
    ax1.axis("off")
    fig1.text(0.06, 0.94, f"Design Configuration Comparison: {base_label} vs. {target_label}", fontsize=16, fontweight="bold", color="#1f2d3d")
    rows = [
        [m.name, m.unit, f"{m.base_value:.2f}", f"{m.target_value:.2f}", f"{m.delta:+.2f}", f"{m.delta_pct:+.1f}%"]
        for m in metrics
    ]
    tbl = ax1.table(
        cellText=rows,
        colLabels=["Metric", "Unit", base_label, target_label, "Delta", "Delta %"],
        loc="center",
        bbox=Bbox.from_bounds(0.0, 0.03, 1.0, 0.87),
    )
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(8.5)
    for (row, _col), cell in tbl.get_celld().items():
        if row == 0:
            cell.set_facecolor("#2c3e50")
            cell.set_text_props(color="white", fontweight="bold")
        elif row % 2 == 0:
            cell.set_facecolor("#f4f6f8")
    figs.append(fig1)

    # Page 2: Mass Breakdown (Stacked + Structural Details)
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
    base_vals = [
        float(base_ac.mass.structure),
        float(base_ac.mass.engine),
        float(base_ac.mass.systems + base_ac.mass.furnishings),
        float(base_ac.mass.operator_items),
        float(base_ac.mass.payload),
        float(base_ac.mass.battery),
    ]
    target_vals = [
        float(target_ac.mass.structure),
        float(target_ac.mass.engine),
        float(target_ac.mass.systems + target_ac.mass.furnishings),
        float(target_ac.mass.operator_items),
        float(target_ac.mass.payload),
        float(target_ac.mass.battery),
    ]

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

    # Page 3: Relative delta bar chart for key metrics
    fig3, ax3 = plt.subplots(figsize=(11.69, 8.27))
    key_metrics = [m for m in metrics if not m.name.startswith("  ") and m.name != "Equiv. Cruise Range"]
    k_names = [f"{m.name} [{m.unit}]" for m in key_metrics]
    k_pct = [m.delta_pct for m in key_metrics]
    k_cols = ["#27ae60" if p <= 0 else "#e74c3c" for p in k_pct]
    yk = np.arange(len(k_names))
    ax3.barh(yk, k_pct, height=0.6, color=k_cols, edgecolor="black", lw=0.6)
    ax3.axvline(0.0, color="black", lw=1.0)
    for i, m in enumerate(key_metrics):
        off = -1.0 if m.delta_pct < 0 else 1.0
        ha = "right" if m.delta_pct < 0 else "left"
        ax3.text(m.delta_pct + off, i, f"{m.delta_pct:+.1f}% ({m.delta:+.1f} {m.unit})", va="center", ha=ha, fontsize=8.5, fontweight="bold")
    ax3.set_yticks(yk)
    ax3.set_yticklabels(k_names, fontsize=9.5)
    ax3.invert_yaxis()
    ax3.set_xlim(min(-10.0, min(k_pct) * 1.35), max(10.0, max(k_pct) * 1.35))
    ax3.set_xlabel(f"Relative Change ({target_label} vs. {base_label}) [%]", fontsize=11)
    ax3.set_title(f"Relative Design Differences: {target_label} vs. {base_label}", fontsize=14, fontweight="bold", pad=12)
    ax3.grid(axis="x", linestyle=":", alpha=0.6)
    fig3.tight_layout(pad=1.5)
    figs.append(fig3)

    with PdfPages(output_path) as pdf:
        for fig in figs:
            pdf.savefig(fig)
    if show:
        plt.show()
    else:
        for fig in figs:
            plt.close(fig)
    return output_path


def _load_design_from_git_ref(json_path: Path, git_ref: str, root: Path) -> DesignParameters:
    """Loads a design JSON file directly from a Git branch or commit."""
    rel_path = json_path.resolve().relative_to(root.resolve()).as_posix()
    raw = subprocess.check_output(["git", "show", f"{git_ref}:{rel_path}"], cwd=root, text=True)
    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as tmp:
        tmp.write(raw)
        tmp_path = Path(tmp.name)
    try:
        return load_design_parameters(tmp_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def _apply_override(design: DesignParameters, spec: str) -> DesignParameters:
    """Applies a 'section.field=value' override to a DesignParameters instance."""
    if "=" not in spec:
        raise ValueError(f"Expected 'section.field=value', got '{spec}'.")
    path, raw_val = spec.split("=", 1)
    parts = [p for p in path.removeprefix("design.").split(".") if p]

    def _replace(obj: Any, keys: list[str]) -> Any:
        if len(keys) == 1:
            current = getattr(obj, keys[0])
            if isinstance(current, UnitValue):
                new_val: Any = UnitValue(float(raw_val), current.unit)
            elif raw_val.lower() == "null":
                new_val = None
            elif raw_val == "reference":
                new_val = "reference"
            else:
                try:
                    new_val = UnitValue(float(raw_val), "")
                except ValueError:
                    new_val = raw_val
            return replace(obj, **{keys[0]: new_val})
        return replace(obj, **{keys[0]: _replace(getattr(obj, keys[0]), keys[1:])})

    return _replace(design, parts)


def _parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parent.parent.parent
    parser = argparse.ArgumentParser(description="Compare two aircraft design configurations.")
    parser.add_argument(
        "--base",
        type=Path,
        default=root / "config" / "design_parameters_baseline.json",
        help="Base design JSON (defaults to config/design_parameters_baseline.json).",
    )
    parser.add_argument(
        "--base-ref",
        type=str,
        default=None,
        help="Optional Git branch/commit to load --base from (e.g. 'aircraft-design-tool' or 'HEAD').",
    )
    parser.add_argument(
        "--target",
        type=Path,
        default=None,
        help="Target design JSON (defaults to design_parameters.json unless --set is used).",
    )
    parser.add_argument(
        "--set",
        dest="overrides",
        action="append",
        default=[],
        help="Override on base/target (e.g. --set wing.aspectRatio=11.5), avoiding a second JSON.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=root / "output" / "design_comparison.pdf",
        help="Output PDF path (defaults to output/design_comparison.pdf).",
    )
    parser.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help="Snapshot one JSON, pause while you edit it in place, then press Enter to compare.",
    )
    parser.add_argument("--show", action="store_true", help="Display plots interactively.")
    return parser.parse_args()


def _run_interactive_compare(
    json_path: Path, output_path: Path, show: bool = False
) -> None:
    """Snapshots json_path, pauses for user edits, and compares before/after on Enter."""
    constraints = load_constraints()
    base_design = load_design_parameters(json_path)
    base_ref = load_reference_aircraft(design=base_design)
    base_ac = BatteryAircraft(constraints, base_design, base_ref)
    base_ac.converge_mtom()
    base_label = "Before (Snapshot)"

    print(
        f"\nSnapshot captured from {json_path.name}: "
        f"MTOM = {base_ac.mtom:.1f}, Battery = {base_ac.mass.battery:.1f}"
    )

    while True:
        try:
            cmd = input(
                f"Edit {json_path.name}, save, and press [Enter] to compare "
                "('u' = set current as new snapshot, 'q' = quit): "
            ).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nExited.")
            break

        if cmd in ("q", "quit", "exit"):
            break

        target_design = load_design_parameters(json_path)
        target_ref = load_reference_aircraft(design=target_design)
        target_ac = BatteryAircraft(constraints, target_design, target_ref)
        target_ac.converge_mtom()

        if cmd == "u":
            base_ac = target_ac
            print(
                f"Snapshot updated: MTOM = {base_ac.mtom:.1f}, "
                f"Battery = {base_ac.mass.battery:.1f}\n"
            )
            continue

        metrics = build_comparison_metrics(base_ac, target_ac)
        print_comparison(metrics, base_label, "After (Edited)")
        pdf_path = export_comparison_pdf(
            metrics,
            base_ac,
            target_ac,
            target_ref,
            base_label,
            "After (Edited)",
            output_path,
            show=show,
        )
        print(f"PDF report saved to: {pdf_path}\n")


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent.parent
    args = _parse_args()

    if args.interactive:
        design_path = args.target or (
            args.base
            if args.base != root / "config" / "design_parameters_baseline.json"
            else root / "config" / "design_parameters.json"
        )
        _run_interactive_compare(design_path, args.output, show=args.show)
        sys.exit(0)

    constraints = load_constraints()

    if args.base_ref:
        base_path = args.target or (root / "config" / "design_parameters.json")
        base_design = _load_design_from_git_ref(base_path, args.base_ref, root)
        base_label = f"{base_path.stem} ({args.base_ref})"
    else:
        base_design = load_design_parameters(args.base)
        base_label = args.base.stem.replace("design_parameters_", "").replace("design_parameters", "modern").title()

    base_ref = load_reference_aircraft(design=base_design)
    base_ac = BatteryAircraft(constraints, base_design, base_ref)
    base_ac.converge_mtom()

    if args.overrides and args.target is None and not args.base_ref:
        target_design = base_design
        for ov in args.overrides:
            target_design = _apply_override(target_design, ov)
        target_label = f"{base_label} ({', '.join(args.overrides)})"
    else:
        target_path = args.target or (root / "config" / "design_parameters.json")
        target_design = load_design_parameters(target_path)
        for ov in args.overrides:
            target_design = _apply_override(target_design, ov)
        target_label = target_path.stem.replace("design_parameters_", "").replace("design_parameters", "modern").title()

    target_ref = load_reference_aircraft(design=target_design)
    target_ac = BatteryAircraft(constraints, target_design, target_ref)
    target_ac.converge_mtom()

    metrics = build_comparison_metrics(base_ac, target_ac)
    print_comparison(metrics, base_label, target_label)
    pdf_path = export_comparison_pdf(
        metrics, base_ac, target_ac, target_ref, base_label, target_label, args.output, show=args.show
    )
    print(f"PDF report saved to: {pdf_path}")
