"""Directional stability and OEI vertical tailplane sizing visualization and summary."""

from __future__ import annotations

from typing import TYPE_CHECKING

import matplotlib.pyplot as plt
import numpy as np

from data import SiValue

if TYPE_CHECKING:
    from analysis.directional_stability import DirectionalStabilityAnalyzer


def print_directional_stability_summary(
    stability: DirectionalStabilityAnalyzer,
) -> None:
    """Prints directional static stability C_n_beta and OEI VTP sizing results."""
    ac = stability.aircraft
    stab = ac.design.stability.directional

    dir_ok = (stability.c_n_beta_total >= stab.minDirectionalStability - 1e-4) and (
        stability.current_vtp_area >= stability.required_vtp_area - 1e-3
    )
    dir_status = "OK" if dir_ok else "OUT OF BOUNDS"
    sizing_label = (
        "Stability-Sized"
        if ac.design.empennage.verticalVolumeCoefficient == "stability"
        else "Volume-Scaled"
    )

    print("\n" + "=" * 86)
    print("                 DIRECTIONAL STABILITY & OEI CONTROL (SLW / VTP)")
    print("=" * 86)
    print(f"VTP Lift-Curve Slope (C_L_a,V):      {stability.c_l_alpha_vtp:.3f} /rad")
    print(
        f"C_n_beta (WF / VTP / Total):         "
        f"{stability.c_n_beta_wf:+.4f} / {stability.c_n_beta_vtp:+.4f} / "
        f"{stability.c_n_beta_total:+.4f} /rad (Min: {stab.minDirectionalStability:.4f})"
    )
    print(
        f"OEI Speeds (V_S0 / V_MC):            "
        f"{stability.v_s0.to('kts'):.1f} / {stability.v_mc.to('kts'):.1f} "
        f"(OEI Yaw Moment: {stability.oei_yaw_moment / 1000.0:.1f} kN*m)"
    )
    print(
        f"Required S_VT (Stability / OEI):     "
        f"{stability.required_vtp_area_stability:.2f} / {stability.required_vtp_area_oei:.2f} "
        f"-> {stability.required_vtp_area:.2f}"
    )
    print(
        f"Current S_VT ({sizing_label}):       "
        f"{stability.current_vtp_area:.2f} (c_VT={stability.current_c_vt:.4f} vs "
        f"Ref {ac.ref.vertical_tail_volume_coefficient:.4f}) -> [{dir_status}]"
    )
    print("=" * 86 + "\n")


def plot_directional_stability(stability: DirectionalStabilityAnalyzer) -> None:
    """Plots required vertical tail area S_V versus lever arm r_V."""
    ac = stability.aircraft
    stab = ac.design.stability.directional

    fig, ax = plt.subplots(figsize=(8.5, 6.0))

    r_v_cur = ac.design.empennage.verticalTailLeverArm.si
    r_v_grid = np.linspace(max(4.5, r_v_cur - 3.0), r_v_cur + 2.5, 80)
    sv_stab_list = []
    sv_oei_list = []
    for rv in r_v_grid:
        s_stab, s_oei = stability.vtp_area_for_lever_arm(SiValue(float(rv), "m"))
        sv_stab_list.append(s_stab)
        sv_oei_list.append(s_oei)
    sv_stab_arr = np.array(sv_stab_list)
    sv_oei_arr = np.array(sv_oei_list)
    sv_req_arr = np.maximum(sv_stab_arr, sv_oei_arr)

    y_top_v = max(stability.current_vtp_area * 1.15, float(np.max(sv_req_arr)) * 1.25)

    ax.fill_between(
        r_v_grid,
        sv_req_arr,
        y_top_v,
        color="#27ae60",
        alpha=0.14,
        label="Feasible VTP Region",
    )
    ax.plot(
        r_v_grid,
        sv_stab_arr,
        color="#2980b9",
        lw=2.2,
        label=f"Directional Stability ($C_{{n\\beta}}$ >= {stab.minDirectionalStability:.2f} /rad)",
    )
    ax.plot(
        r_v_grid,
        sv_oei_arr,
        color="#e74c3c",
        lw=2.2,
        label=f"OEI Yaw Control ($V_{{MC}}$ = {stability.v_mc.to('kts'):.0f})",
    )
    ax.plot(
        r_v_grid,
        sv_req_arr,
        color="#1e8449",
        lw=1.8,
        ls="--",
        label="Governing Minimum $S_V$",
    )
    sizing_label = (
        "Stability-Sized"
        if ac.design.empennage.verticalVolumeCoefficient == "stability"
        else "Volume-Scaled"
    )
    ax.scatter(
        [r_v_cur],
        [stability.current_vtp_area],
        color="#2c3e50",
        s=75,
        zorder=5,
        label=f"Current {sizing_label} $S_{{VT}}$ ({stability.current_vtp_area:.2f} @ {r_v_cur:.2f})",
    )
    ax.scatter(
        [r_v_cur],
        [stability.required_vtp_area],
        color="#e74c3c",
        marker="D",
        s=65,
        zorder=5,
        label=f"Required Minimum $S_{{VT}}$ ({stability.required_vtp_area:.2f})",
    )
    ax.axhline(
        ac.ref.data.dimensions.verticalTailArea.si,
        color="#7f8c8d",
        ls=":",
        lw=1.5,
        label=f"Do 228 Reference $S_{{VT}}$ ({ac.ref.data.dimensions.verticalTailArea.si:.1f})",
    )

    ax.set_title(
        "SLW Sizing (Directional Stability & OEI Yaw Control)", fontweight="bold"
    )
    ax.set_xlabel("Vertical Tail Lever Arm $r_V$ [m]")
    ax.set_ylabel("Vertical Tail Area $S_V$ [$m^2$]")
    ax.set_xlim(float(r_v_grid[0]), float(r_v_grid[-1]))
    ax.set_ylim(0.0, y_top_v)
    ax.grid(True, linestyle=":", alpha=0.6)
    ax.legend(loc="upper right", fontsize=8.5)

    plt.tight_layout()
    plt.show()
