"""Terminal reporting and stability plots for VSPAERO longitudinal, directional, and OEI sizing."""

from __future__ import annotations

from typing import TYPE_CHECKING

import matplotlib.pyplot as plt
import numpy as np

if TYPE_CHECKING:
    from matplotlib.axes import Axes

    from analysis.aircraft import BatteryAircraft
    from analysis.vspaero_stability import StabilityAnalysis


def print_stability_summary(aircraft: BatteryAircraft) -> None:
    """Prints VSPAERO stability derivatives, static margins, and OEI tail sizing."""
    stability = aircraft.stability
    print("=" * 78)
    print("                     VSPAERO STABILITY REPORT")
    print("=" * 78)
    print(
        f"Neutral Point (X_np):    {stability.x_np:.3f} | "
        f"CoG (MTOM / Aft): {aircraft.cog.mtom_state.x_cg:.3f} / "
        f"{aircraft.cog.extreme_state('aft').x_cg:.3f}"
    )
    print(
        f"Static Margin (Aft / MTOM / Fwd): {stability.sm_aft * 100:.1f}% / "
        f"{stability.sm_mtom * 100:.1f}% / {stability.sm_fwd * 100:.1f}% MAC"
    )
    print(
        f"Tail Areas (S_HT / S_VT): {aircraft.empennage.horizontal_tail_area:.2f} "
        f"(Trim min: {stability.s_h_trim:.2f}) / "
        f"{aircraft.empennage.vertical_tail_area:.2f} (OEI min: {stability.s_v_oei:.2f})"
    )
    print("-" * 78)
    print(
        f"C_L_alpha = {stability.c_l_alpha:+.4f} /rad | "
        f"C_m_alpha = {stability.c_m_alpha:+.4f} /rad | "
        f"C_m_q = {stability.c_m_q:+.4f} /rad"
    )
    print(
        f"C_n_beta  = {stability.c_n_beta:+.4f} /rad | "
        f"C_l_beta  = {stability.c_l_beta:+.4f} /rad | "
        f"C_Y_beta = {stability.c_y_beta:+.4f} /rad"
    )
    print(
        f"C_n_r     = {stability.c_n_r:+.4f} /rad | "
        f"C_l_p     = {stability.c_l_p:+.4f} /rad"
    )
    print("=" * 78 + "\n")


def _plot_derivatives_bar(ax: Axes, stability: StabilityAnalysis) -> None:
    """Plots a horizontal bar chart of VSPAERO non-dimensional stability derivatives."""
    entries = [
        ("C_L_alpha [1/rad]", stability.c_l_alpha, stability.c_l_alpha > 0),
        ("C_m_alpha [1/rad]", stability.c_m_alpha, stability.c_m_alpha < 0),
        ("C_n_beta [1/rad]", stability.c_n_beta, stability.c_n_beta > 0),
        ("C_l_beta [1/rad]", stability.c_l_beta, stability.c_l_beta < 0),
        ("C_Y_beta [1/rad]", stability.c_y_beta, stability.c_y_beta < 0),
        ("C_m_q [1/rad]", stability.c_m_q, stability.c_m_q < 0),
        ("C_n_r [1/rad]", stability.c_n_r, stability.c_n_r < 0),
        ("C_l_p [1/rad]", stability.c_l_p, stability.c_l_p < 0),
    ]
    labels = [e[0] for e in entries][::-1]
    values = [e[1] for e in entries][::-1]
    colors = ["#2ca02c" if e[2] else "#d62728" for e in entries][::-1]

    bars = ax.barh(labels, values, color=colors, alpha=0.85, edgecolor="black", linewidth=0.6)
    ax.axvline(0.0, color="black", linewidth=1.0)
    ax.grid(True, axis="x", linestyle="--", alpha=0.4)
    ax.set_title("VSPAERO Stability Derivatives (green = stabilizing sign)", fontsize=10.5)
    ax.set_xlabel("Derivative Value [1/rad]")

    x_min, x_max = ax.get_xlim()
    pad = 0.03 * max(abs(x_min), abs(x_max), 1.0)
    ax.set_xlim(x_min - 2.5 * pad, x_max + 3.5 * pad)
    for bar, val in zip(bars, values, strict=True):
        offset = pad if val >= 0 else -pad
        ha = "left" if val >= 0 else "right"
        ax.text(
            val + offset,
            bar.get_y() + bar.get_height() / 2.0,
            f"{val:+.3f}",
            va="center",
            ha=ha,
            fontsize=8.5,
        )


def _plot_cog_vs_neutral_point(
    ax: Axes,
    aircraft: BatteryAircraft,
    stability: StabilityAnalysis,
) -> None:
    """Plots the CoG travel envelope relative to the VSPAERO neutral point in % MAC."""
    fwd_mac = aircraft.cog.extreme_state("forward").mac_fraction * 100.0
    mtom_mac = aircraft.cog.mtom_state.mac_fraction * 100.0
    aft_mac = aircraft.cog.extreme_state("aft").mac_fraction * 100.0
    np_mac = ((stability.x_np - aircraft.wing.x_lemac) / aircraft.wing.mean_aerodynamic_chord) * 100.0
    sm_min = aircraft.constraints.stability.minStaticMargin.value * 100.0
    sm_max = aircraft.constraints.stability.maxStaticMargin.value * 100.0

    ax.axvspan(
        np_mac - sm_max,
        np_mac - sm_min,
        color="#2ca02c",
        alpha=0.14,
        label=f"Allowed CoG for SM {sm_min:.0f}–{sm_max:.0f}% MAC",
    )
    ax.axvspan(fwd_mac, aft_mac, color="#1f77b4", alpha=0.20, label="CoG Envelope (Fwd–Aft)")
    ax.axvline(fwd_mac, color="#1f77b4", linestyle="--", linewidth=1.5, label=f"Fwd CoG ({fwd_mac:.1f}% MAC)")
    ax.axvline(mtom_mac, color="#1f77b4", linestyle="-", linewidth=2.0, label=f"MTOM CoG ({mtom_mac:.1f}% MAC)")
    ax.axvline(aft_mac, color="#ff7f0e", linestyle="--", linewidth=1.8, label=f"Aft CoG ({aft_mac:.1f}% MAC)")
    ax.axvline(np_mac, color="#d62728", linestyle="-", linewidth=2.2, label=f"Neutral Point X_np ({np_mac:.1f}% MAC)")

    ax.annotate(
        "",
        xy=(np_mac, 0.58),
        xytext=(aft_mac, 0.58),
        arrowprops={"arrowstyle": "<->", "color": "#2ca02c", "lw": 2.0},
    )
    ax.text(
        0.5 * (aft_mac + np_mac),
        0.63,
        f"SM_aft = {stability.sm_aft * 100:.1f}%",
        ha="center",
        va="bottom",
        fontsize=9.0,
        fontweight="bold",
        color="#2ca02c",
    )
    ax.annotate(
        "",
        xy=(np_mac, 0.30),
        xytext=(fwd_mac, 0.30),
        arrowprops={"arrowstyle": "<->", "color": "#1f77b4", "lw": 1.6},
    )
    ax.text(
        0.5 * (fwd_mac + np_mac),
        0.35,
        f"SM_fwd = {stability.sm_fwd * 100:.1f}%",
        ha="center",
        va="bottom",
        fontsize=9.0,
        color="#1f77b4",
    )

    ax.set_ylim(0.0, 1.0)
    ax.set_yticks([])
    ax.set_xlim(min(0.0, fwd_mac - 10.0), np_mac + 12.0)
    ax.set_xlabel("Longitudinal Position [% MAC]")
    ax.set_title(
        f"CoG Envelope vs. Neutral Point (X_np = {stability.x_np:.2f}, x_LEMAC = {aircraft.wing.x_lemac:.2f})",
        fontsize=10.5,
    )
    ax.grid(True, axis="x", linestyle="--", alpha=0.4)
    ax.legend(loc="upper left", fontsize=7.8)


def _plot_vtp_oei_vs_stability(
    ax: Axes,
    aircraft: BatteryAircraft,
    stability: StabilityAnalysis,
) -> None:
    """Plots required VTP area vs. lever arm for directional stability and OEI control."""
    r_v_cur = aircraft.empennage.vertical_tail_lever_arm.value
    s_v_cur = aircraft.empennage.vertical_tail_area.value
    s_v_oei_cur = stability.s_v_oei.value
    target_cn_beta = aircraft.design.empennage.targetDirectionalStability.value

    r_v_grid = np.linspace(max(4.5, r_v_cur - 2.5), r_v_cur + 2.5, 80)
    sv_stab = s_v_cur * (target_cn_beta / max(stability.c_n_beta, 0.01)) * (r_v_cur / r_v_grid)
    sv_oei = s_v_oei_cur * (r_v_cur / r_v_grid)
    sv_req = np.maximum(sv_stab, sv_oei)
    y_top = max(float(np.max(sv_req)) * 1.15, s_v_cur * 1.25)

    ax.fill_between(
        r_v_grid,
        sv_req,
        y_top,
        color="#2ca02c",
        alpha=0.14,
        label="Feasible Region (Stable & OEI Controllable)",
    )
    ax.plot(
        r_v_grid,
        sv_stab,
        color="#1f77b4",
        linewidth=2.0,
        label=f"Directional Stability (C_n_beta >= {target_cn_beta:.3f}/rad)",
    )
    ax.plot(
        r_v_grid,
        sv_oei,
        color="#ff7f0e",
        linewidth=2.0,
        label="OEI Yaw Control at V_MC",
    )
    ax.scatter(
        [r_v_cur],
        [s_v_cur],
        color="#d62728",
        s=75,
        zorder=5,
        label=f"Current VTP (r_V={r_v_cur:.2f} m, S_VT={s_v_cur:.2f} m²)",
    )
    ax.set_xlabel("Vertical Tail Lever Arm r_V [m]")
    ax.set_ylabel("Vertical Tail Area S_VT [m²]")
    ax.set_ylim(0.0, y_top)
    ax.set_title(
        f"VTP Sizing: Directional Stability vs. OEI (C_n_beta = {stability.c_n_beta:.4f}/rad)",
        fontsize=10.5,
    )
    ax.grid(True, linestyle="--", alpha=0.4)
    ax.legend(loc="upper right", fontsize=8.0)


def _plot_tail_area_comparison(
    ax: Axes,
    aircraft: BatteryAircraft,
    stability: StabilityAnalysis,
) -> None:
    """Compares VSPAERO-sized tail areas against landing trim, OEI, and Do 228 reference."""
    labels = [
        "S_HT\n(VSPAERO)",
        "S_HT Min\n(Ldg Trim)",
        "S_HT\n(Do 228)",
        "S_VT\n(VSPAERO)",
        "S_VT Min\n(OEI)",
        "S_VT\n(Do 228)",
    ]
    values = [
        aircraft.empennage.horizontal_tail_area.value,
        stability.s_h_trim.value,
        aircraft.ref.data.dimensions.horizontalTailArea.si.value,
        aircraft.empennage.vertical_tail_area.value,
        stability.s_v_oei.value,
        aircraft.ref.data.dimensions.verticalTailArea.si.value,
    ]
    colors = ["#1f77b4", "#8c564b", "#aec7e8", "#ff7f0e", "#d62728", "#ffbb78"]

    bars = ax.bar(labels, values, color=colors, alpha=0.88, edgecolor="black", linewidth=0.6)
    ax.set_ylabel("Area [m²]")
    ax.set_title("Empennage Areas: VSPAERO vs. Trim / OEI / Do 228 Ref", fontsize=10.5)
    ax.grid(True, axis="y", linestyle="--", alpha=0.4)
    ax.tick_params(axis="x", labelsize=8.5)
    ax.set_ylim(0.0, max(values) * 1.18)

    for bar, val in zip(bars, values, strict=True):
        ax.text(
            bar.get_x() + bar.get_width() / 2.0,
            val + max(values) * 0.02,
            f"{val:.2f}",
            ha="center",
            va="bottom",
            fontsize=8.0,
            fontweight="bold",
        )


def plot_stability(aircraft: BatteryAircraft) -> None:
    """Plots the final-state VSPAERO longitudinal, directional/OEI, and derivative summary."""
    stability = aircraft.stability
    fig, axes = plt.subplots(2, 2, figsize=(15.5, 9.8), layout="constrained")
    fig.suptitle(
        "VSPAERO Stability & OEI Tail Sizing Overview",
        fontsize=13.5,
        fontweight="bold",
    )

    _plot_cog_vs_neutral_point(axes[0, 0], aircraft, stability)
    _plot_vtp_oei_vs_stability(axes[0, 1], aircraft, stability)
    _plot_tail_area_comparison(axes[1, 0], aircraft, stability)
    _plot_derivatives_bar(axes[1, 1], stability)

    plt.show()
