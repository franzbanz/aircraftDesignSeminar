"""Print summaries and plots for battery aircraft mass breakdown and geometry."""

from __future__ import annotations

from typing import TYPE_CHECKING

import matplotlib.pyplot as plt
import numpy as np

from data import SiValue
from formulas.geometry import calc_multi_trapezoid_le_positions

if TYPE_CHECKING:
    from analysis.aircraft import BatteryAircraft
    from analysis.reference_aircraft import ReferenceAircraft


def print_aircraft_summary(
    aircraft: BatteryAircraft, ref_aircraft: ReferenceAircraft
) -> None:
    """Prints mass breakdown, achievable range, and geometric dimensions of the electric aircraft."""
    m_structure_ref = SiValue(
        ref_aircraft.data.mass.wing.si
        + ref_aircraft.data.mass.fuselage.si
        + ref_aircraft.data.mass.landingGear.si
        + ref_aircraft.data.mass.empennage.si
        + ref_aircraft.data.mass.pylons.si,
        "kg",
    )

    wing = aircraft.wing
    wing_relief_info = ""
    if wing.bending_relief_factor > 0:
        delta_wing = wing.mass - wing.unrelieved_mass
        wing_relief_info = (
            f" | Relief: -{wing.bending_relief_factor * 100:.1f}% "
            f"({delta_wing:+.1f} kg, MZFM_eff: {wing.effective_mzfm:.1f})"
        )

    bat_frac = aircraft.design.wing.batteryWingMassFraction
    bat_wing_info = ""
    if bat_frac > 0:
        m_bat_wing = SiValue(bat_frac * aircraft.mass.battery, "kg")
        y_bat = aircraft.design.wing.batterySpanwisePosition.si
        bat_wing_info = (
            f" (Wing: {bat_frac * 100:.0f}% [{m_bat_wing:.1f}] @ y = {y_bat:.2f})"
        )

    print("----- MASS BREAKDOWN -----")
    print(
        f"Payload mass (Mission / Max Structural): {aircraft.mass.payload:.1f} / {aircraft.mass.max_structural_payload:.1f}"
    )
    print(
        f"Operator items mass: {aircraft.mass.operator_items:.1f} (Ref: {ref_aircraft.data.mass.operatorItems:.1f})"
    )
    print(f"Structure mass: {aircraft.mass.structure:.1f} (Ref: {m_structure_ref:.1f})")
    print(
        f"  - Wing: {wing.mass:.1f} (Ref: {ref_aircraft.data.mass.wing:.1f}{wing_relief_info})"
    )
    print(
        f"  - Fuselage: {aircraft.fuselage.mass:.1f} (Ref: {ref_aircraft.data.mass.fuselage:.1f})"
    )
    print(
        f"  - Landing gear: {aircraft.mass.landing_gear:.1f} (Ref: {ref_aircraft.data.mass.landingGear:.1f})"
    )
    print(
        f"  - Empennage: {aircraft.empennage.mass:.1f} (Ref: {ref_aircraft.data.mass.empennage:.1f})"
    )
    print(
        f"  - Pylons: {aircraft.mass.pylons:.1f} (Ref: {ref_aircraft.data.mass.pylons:.1f})"
    )
    print(
        f"Engine mass: {aircraft.mass.engine:.1f} (Ref: {ref_aircraft.data.mass.engine:.1f})"
    )
    print(
        f"Systems mass: {aircraft.mass.systems:.1f} (Ref: {ref_aircraft.data.mass.systems:.1f})"
    )
    print(
        f"Furnishings mass: {aircraft.mass.furnishings:.1f} (Ref: {ref_aircraft.data.mass.furnishings:.1f})"
    )
    print(f"Battery mass: {aircraft.mass.battery:.1f}{bat_wing_info}")
    print(f"Mission Takeoff Mass (90 kg/PAX): {aircraft.mass.mission_takeoff:.1f}")
    print(
        f"Total Takeoff Mass (MTOM): {aircraft.mtom:.1f} (Ref: {ref_aircraft.data.mass.takeOffMassMax:.1f})\n"
    )

    print(f"Range: {aircraft.range.to('km'):.1f}")
    print(f"Range: {aircraft.range.to('NM'):.1f}")
    print(
        f"Cruise L/D (at {aircraft.design.mission.cruiseSpeedTAS}): "
        f"{aircraft.aerodynamics.lift_to_drag_cruise:.2f} "
        f"(C_L = {aircraft.aerodynamics.cruise_lift_coefficient:.3f}, "
        f"C_D = {aircraft.aerodynamics.cruise_drag_coefficient:.4f}, "
        f"c_W0 = {aircraft.aerodynamics.zero_lift_drag_coefficient:.4f}, "
        f"c_Wi = {aircraft.aerodynamics.induced_drag_coefficient:.4f})"
    )

    print("\n----- AIRCRAFT DIMENSIONS & GEOMETRY -----")
    print(
        f"Wing Area (S_W):             {aircraft.wing.area:.2f} (Ref: {ref_aircraft.data.dimensions.wingArea:.2f})"
    )
    print(
        f"Wingspan (b_W):              {aircraft.wing.span:.2f} (Ref: {ref_aircraft.data.dimensions.wingspan:.2f}, Max: {aircraft.constraints.performance.wingSpanMax:.2f})"
    )
    print(
        f"Aspect Ratio (AR):           {aircraft.wing.aspect_ratio:.2f} (Ref: {ref_aircraft.aspect_ratio:.2f})"
    )
    print(
        f"Mean Aerodynamic Chord:      {aircraft.wing.mean_aerodynamic_chord:.2f} (Ref: {ref_aircraft.mean_aerodynamic_chord:.2f})"
    )
    wing_stations = aircraft.wing.openvsp_model.stations
    print(
        f"Wing Root Chord (c_root):    {aircraft.wing.root_chord:.2f} (Ref: {ref_aircraft.data.dimensions.wingRootChord:.2f} | Kink: {wing_stations[-2][1]:.2f}, Tip: {wing_stations[-1][1]:.2f})"
    )
    print(
        f"Wing Root Thickness:         {aircraft.wing.root_thickness:.2f} ({aircraft.wing.openvsp_model.root_rel_thickness * 100:.1f}%) (Ref: {ref_aircraft.wing_root_thickness:.2f}, {ref_aircraft.data.assumptions.relWingThickness * 100:.1f}%)"
    )
    print(
        f"Fuselage (L x W x H):        {aircraft.fuselage.length:.2f} x {aircraft.fuselage.width:.2f} x {aircraft.fuselage.height:.2f}"
    )
    print(
        f"Horizontal Tail Area (S_HT): {aircraft.empennage.horizontal_tail_area:.2f} (Ref: {ref_aircraft.data.dimensions.horizontalTailArea:.2f})"
    )
    print(
        f"Vertical Tail Area (S_VT):   {aircraft.empennage.vertical_tail_area:.2f} (Ref: {ref_aircraft.data.dimensions.verticalTailArea:.2f})"
    )
    print(f"Design Wing Loading:         {aircraft.wing_loading_design:.2f} kg/m^2")
    print(f"Design Thrust Loading:       {aircraft.thrust_loading_design:.4f}")
    print(f"Total Take-off Thrust:       {aircraft.total_takeoff_thrust.to('kN'):.2f}")
    print(f"Design Specific Power:       {aircraft.power_loading_design:.2f}")
    print(
        f"Required Take-off Power:     {aircraft.required_takeoff_power.to('kW'):.1f}"
    )
    print(f"Total Installed Power:       {aircraft.total_takeoff_power.to('kW'):.1f}")
    cog = aircraft.cog
    mtom_cog = cog.mtom_state
    print(
        f"CoG at MTOM:                 {mtom_cog.x_cg:.2f} ({mtom_cog.mac_fraction * 100:.1f}% MAC)"
    )
    print(
        f"CoG Range (Fwd / Aft):       "
        f"{cog.extreme_state('forward').mac_fraction * 100:.1f}% / "
        f"{cog.extreme_state('aft').mac_fraction * 100:.1f}% MAC "
        f"(Travel: {cog.cg_travel_mac * 100:.1f}% MAC)"
    )


def plot_mass_breakdown(
    aircraft: BatteryAircraft,
    ref_aircraft: ReferenceAircraft,
) -> None:
    """Plots stacked mass comparison between Dornier 228 reference and the electric aircraft."""
    _fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(13, 6.5), gridspec_kw={"width_ratios": [1.2, 1]}
    )

    ref_struct = SiValue(
        ref_aircraft.data.mass.wing.si
        + ref_aircraft.data.mass.fuselage.si
        + ref_aircraft.data.mass.landingGear.si
        + ref_aircraft.data.mass.empennage.si
        + ref_aircraft.data.mass.pylons.si,
        "kg",
    )
    el_struct = aircraft.mass.structure

    ref_prop = ref_aircraft.data.mass.engine.si
    el_prop = aircraft.mass.engine

    ref_sys = SiValue(
        ref_aircraft.data.mass.systems.si + ref_aircraft.data.mass.furnishings.si,
        "kg",
    )
    el_sys = SiValue(aircraft.mass.systems + aircraft.mass.furnishings, "kg")

    ref_ops = ref_aircraft.data.mass.operatorItems.si
    el_ops = aircraft.mass.operator_items

    ref_pay = ref_aircraft.data.mass.payload
    el_pay = aircraft.mass.max_structural_payload

    ref_energy = ref_aircraft.data.fuel.total.si
    el_energy = aircraft.mass.battery

    ref_total = SiValue(
        ref_struct + ref_prop + ref_sys + ref_ops + ref_pay + ref_energy,
        "kg",
    )
    el_total = aircraft.mtom

    categories = [
        "Structure",
        "Propulsion",
        "Systems & Furnishings",
        "Operator Items",
        "Payload (19 PAX)",
        "Energy Storage (Fuel / Battery)",
    ]

    colors = ["#4a7bb0", "#e67e22", "#27ae60", "#95a5a6", "#9b59b6", "#e74c3c"]
    ref_values = [ref_struct, ref_prop, ref_sys, ref_ops, ref_pay, ref_energy]
    el_values = [el_struct, el_prop, el_sys, el_ops, el_pay, el_energy]

    x = np.array([0, 1])
    width = 0.55

    bottom_ref = 0.0
    bottom_el = 0.0
    for cat, c_color, v_ref, v_el in zip(categories, colors, ref_values, el_values):
        ax1.bar(
            x[0],
            v_ref,
            width,
            bottom=bottom_ref,
            color=c_color,
            label=cat,
            edgecolor="white",
            lw=1,
        )
        if v_ref > 200:
            pct_ref = v_ref / ref_total * 100
            ax1.text(
                x[0],
                bottom_ref + v_ref / 2,
                f"{v_ref:.0f}\n({pct_ref:.1f}%)",
                ha="center",
                va="center",
                color="white",
                fontsize=8.5,
                fontweight="bold",
            )
        bottom_ref += v_ref

        ax1.bar(
            x[1], v_el, width, bottom=bottom_el, color=c_color, edgecolor="white", lw=1
        )
        if v_el > 200:
            pct_el = v_el / el_total * 100
            ax1.text(
                x[1],
                bottom_el + v_el / 2,
                f"{v_el:.0f}\n({pct_el:.1f}%)",
                ha="center",
                va="center",
                color="white",
                fontsize=8.5,
                fontweight="bold",
            )
        bottom_el += v_el

    ax1.set_xticks(x)
    ax1.set_xticklabels(
        [
            f"Dornier 228 (Ref)\nMTOM: {ref_total:.0f}",
            f"Electric Aircraft\nMTOM: {el_total:.0f}",
        ],
        fontsize=11,
        fontweight="bold",
    )
    ax1.set_ylabel("Mass [kg]", fontsize=11)
    ax1.set_title("Mass Breakdown Comparison", fontsize=12, fontweight="bold")
    ax1.set_ylim(0, max(ref_total, el_total) * 1.08)
    ax1.grid(axis="y", linestyle=":", alpha=0.6)
    ax1.legend(loc="upper left", fontsize=8.5, framealpha=0.95)

    struct_parts = ["Wing", "Fuselage", "Landing Gear", "Empennage", "Pylons"]
    ref_parts = [
        ref_aircraft.data.mass.wing.si,
        ref_aircraft.data.mass.fuselage.si,
        ref_aircraft.data.mass.landingGear.si,
        ref_aircraft.data.mass.empennage.si,
        ref_aircraft.data.mass.pylons.si,
    ]
    el_parts = [
        aircraft.wing.mass,
        aircraft.fuselage.mass,
        aircraft.mass.landing_gear,
        aircraft.empennage.mass,
        aircraft.mass.pylons,
    ]

    y_pos = np.arange(len(struct_parts))
    bar_h = 0.35

    ax2.barh(
        y_pos + bar_h / 2,
        ref_parts,
        bar_h,
        label="Do 228 (Ref)",
        color="#7fb3d5",
        edgecolor="black",
        lw=0.5,
    )
    ax2.barh(
        y_pos - bar_h / 2,
        el_parts,
        bar_h,
        label="Electric Aircraft",
        color="#2980b9",
        edgecolor="black",
        lw=0.5,
    )

    for i, (vr, ve) in enumerate(zip(ref_parts, el_parts)):
        ax2.text(vr + 15, i + bar_h / 2, f"{vr:.0f}", va="center", fontsize=8)
        ax2.text(
            ve + 15,
            i - bar_h / 2,
            f"{ve:.0f}",
            va="center",
            fontsize=8,
            fontweight="bold",
        )

    ax2.set_yticks(y_pos)
    ax2.set_yticklabels(struct_parts, fontsize=10)
    ax2.invert_yaxis()
    ax2.set_xlabel("Mass [kg]", fontsize=11)
    ax2.set_title(
        "Structural Mass Details (Class II Breakdown)", fontsize=12, fontweight="bold"
    )
    ax2.set_xlim(0, max(max(ref_parts), max(el_parts)) * 1.25)
    ax2.grid(axis="x", linestyle=":", alpha=0.6)
    ax2.legend(loc="lower right", fontsize=9)

    plt.tight_layout()
    plt.show()


def plot_aircraft_geometry(
    aircraft: BatteryAircraft,
    ref_aircraft: ReferenceAircraft,
) -> None:
    """Plots 2D top-down geometric comparison between Dornier 228 and the electric aircraft."""
    _fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(14, 6.5), gridspec_kw={"width_ratios": [1.4, 1]}
    )

    l_f = aircraft.fuselage.length
    w_f = aircraft.fuselage.width
    l_nose = aircraft.design.fuselage.noseLength.si
    x_tail_start = l_f - aircraft.fuselage.tail_length

    fuselage_x = [
        0,
        l_nose * 0.35,
        l_nose,
        x_tail_start,
        l_f,
        l_f,
        x_tail_start,
        l_nose,
        l_nose * 0.35,
        0,
    ]
    fuselage_y = [
        0,
        w_f * 0.36,
        w_f / 2,
        w_f / 2,
        0.06,
        -0.06,
        -w_f / 2,
        -w_f / 2,
        -w_f * 0.36,
        0,
    ]
    ax1.plot(
        fuselage_y,
        fuselage_x,
        color="dimgray",
        lw=2,
        label=f"Electric Fuselage ({l_f:.2f} x {w_f:.2f})",
    )
    ax1.fill(fuselage_y, fuselage_x, color="lightgray", alpha=0.4)

    l_f_ref = ref_aircraft.data.dimensions.fuselageLength.si
    w_f_ref = ref_aircraft.data.dimensions.fuselageWidth.si
    ref_fuse_x = [
        0,
        0.85,
        2.4,
        l_f_ref - 5.0,
        l_f_ref,
        l_f_ref,
        l_f_ref - 5.0,
        2.4,
        0.85,
        0,
    ]
    ref_fuse_y = [
        0,
        w_f_ref * 0.36,
        w_f_ref / 2,
        w_f_ref / 2,
        0.06,
        -0.06,
        -w_f_ref / 2,
        -w_f_ref / 2,
        -w_f_ref * 0.36,
        0,
    ]
    ax1.plot(
        ref_fuse_y,
        ref_fuse_x,
        color="#2980b9",
        lw=1.2,
        ls="--",
        alpha=0.7,
        label=f"Do 228 Fuselage ({l_f_ref:.2f} x {w_f_ref:.2f})",
    )

    b_ref = ref_aircraft.data.dimensions.wingspan.si
    c_ref = ref_aircraft.mean_aerodynamic_chord.si
    x_w_ref_le = ref_aircraft.data.dimensions.leadingEdgeMeanAerodynamicChordPosition.si
    x_qc_ref = x_w_ref_le + 0.25 * c_ref
    x_w_ref_te = x_w_ref_le + c_ref
    ax1.fill(
        [-b_ref / 2, b_ref / 2, b_ref / 2, -b_ref / 2],
        [x_w_ref_le, x_w_ref_le, x_w_ref_te, x_w_ref_te],
        color="#3498db",
        alpha=0.35,
        edgecolor="#2980b9",
        lw=2,
        ls="--",
        label=f"Do 228 Wing (b = {b_ref:.1f}, S = {ref_aircraft.data.dimensions.wingArea:.1f})",
    )

    b_el = aircraft.wing.span
    wing_model = aircraft.wing.openvsp_model
    stations = wing_model.stations
    root_le_x = aircraft.wing.root_le_x
    le_offsets = calc_multi_trapezoid_le_positions(
        stations,
        wing_model.section_sweeps_deg,
        wing_model.section_sweep_locations,
    )
    station_le = [
        (y, root_le_x + dx_le, c) for (y, c), dx_le in zip(stations, le_offsets)
    ]

    le_points = [(-y, x_le) for y, x_le, _ in reversed(station_le)] + [
        (y, x_le) for y, x_le, _ in station_le[1:]
    ]
    te_points = [(y, x_le + c) for y, x_le, c in reversed(station_le)] + [
        (-y, x_le + c) for y, x_le, c in station_le[1:]
    ]
    poly_points = le_points + te_points
    ax1.fill(
        [pt[0] for pt in poly_points],
        [pt[1] for pt in poly_points],
        color="#27ae60",
        alpha=0.35,
        edgecolor="#1e8449",
        lw=2.5,
        label=f"Electric Wing (b = {b_el:.1f}, S = {aircraft.wing.area:.1f})",
    )

    b_max = aircraft.constraints.performance.wingSpanMax.si
    ax1.axvline(
        -b_max / 2,
        color="red",
        ls=":",
        lw=1.5,
        label=f"ICAO Code B Max Span ({b_max:.0f})",
    )
    ax1.axvline(b_max / 2, color="red", ls=":", lw=1.5)

    ar_ht_ref = ref_aircraft.data.assumptions.horizontalTailAspectRatio
    x_qc_ht_ref = x_qc_ref + ref_aircraft.horizontal_tail_lever_arm.si
    s_ht_ref = ref_aircraft.data.dimensions.horizontalTailArea.si
    b_ht_ref = (s_ht_ref * ar_ht_ref) ** 0.5
    c_ht_ref = s_ht_ref / b_ht_ref
    ax1.fill(
        [-b_ht_ref / 2, b_ht_ref / 2, b_ht_ref / 2, -b_ht_ref / 2],
        [
            x_qc_ht_ref - 0.25 * c_ht_ref,
            x_qc_ht_ref - 0.25 * c_ht_ref,
            x_qc_ht_ref + 0.75 * c_ht_ref,
            x_qc_ht_ref + 0.75 * c_ht_ref,
        ],
        color="#3498db",
        alpha=0.35,
        edgecolor="#2980b9",
        lw=1.5,
        ls="--",
    )

    x_qc_ht_el = aircraft.empennage.x_htp_ac
    s_ht_el = aircraft.empennage.horizontal_tail_area
    c_ht_el = aircraft.empennage.horizontal_tail_mac
    b_ht_el = s_ht_el / c_ht_el
    ax1.fill(
        [-b_ht_el / 2, b_ht_el / 2, b_ht_el / 2, -b_ht_el / 2],
        [
            x_qc_ht_el - 0.25 * c_ht_el,
            x_qc_ht_el - 0.25 * c_ht_el,
            x_qc_ht_el + 0.75 * c_ht_el,
            x_qc_ht_el + 0.75 * c_ht_el,
        ],
        color="#27ae60",
        alpha=0.35,
        edgecolor="#1e8449",
        lw=2,
        label=f"Horizontal Tail (Do: {s_ht_ref:.1f} vs. El: {s_ht_el:.1f})",
    )

    mtom_cog = aircraft.cog.mtom_state
    ax1.scatter(
        [0.0],
        [mtom_cog.x_cg],
        color="#c0392b",
        s=70,
        zorder=6,
        label=f"MTOM CoG ({mtom_cog.x_cg:.2f}, {mtom_cog.mac_fraction * 100:.1f}% MAC)",
    )

    ax1.set_aspect("equal", "datalim")
    ax1.invert_yaxis()
    ax1.set_xlabel("Lateral Span Position [m]", fontsize=11)
    ax1.set_ylabel("Fuselage Station (Nose to Tail) [m]", fontsize=11)
    ax1.set_title(
        "Top-Down 2D Planform Schematic Comparison", fontsize=12, fontweight="bold"
    )
    ax1.grid(True, linestyle=":", alpha=0.6)
    ax1.legend(loc="upper left", ncol=2, fontsize=8, framealpha=0.95)

    labels = [
        "Wing Area [m²]",
        "Wingspan [m]",
        "Aspect Ratio [-]",
        "Mean Chord (MAC) [m]",
        "HTP Area [m²]",
        "VTP Area [m²]",
        "Fuselage Length [m]",
        "Fuselage Width [m]",
    ]
    ref_vals = [
        ref_aircraft.data.dimensions.wingArea.si,
        ref_aircraft.data.dimensions.wingspan.si,
        ref_aircraft.aspect_ratio,
        ref_aircraft.mean_aerodynamic_chord.si,
        ref_aircraft.data.dimensions.horizontalTailArea.si,
        ref_aircraft.data.dimensions.verticalTailArea.si,
        ref_aircraft.data.dimensions.fuselageLength.si,
        ref_aircraft.data.dimensions.fuselageWidth.si,
    ]
    el_vals = [
        aircraft.wing.area,
        aircraft.wing.span,
        aircraft.wing.aspect_ratio,
        aircraft.wing.mean_aerodynamic_chord,
        aircraft.empennage.horizontal_tail_area,
        aircraft.empennage.vertical_tail_area,
        aircraft.fuselage.length,
        aircraft.fuselage.width,
    ]

    y = np.arange(len(labels))
    bar_h = 0.35

    ax2.barh(
        y + bar_h / 2,
        ref_vals,
        bar_h,
        label="Do 228 (Ref)",
        color="#7fb3d5",
        edgecolor="black",
        lw=0.5,
    )
    ax2.barh(
        y - bar_h / 2,
        el_vals,
        bar_h,
        label="Electric Aircraft",
        color="#27ae60",
        edgecolor="black",
        lw=0.5,
    )

    for i, (vr, ve) in enumerate(zip(ref_vals, el_vals)):
        pct_delta = ((ve - vr) / vr) * 100
        ax2.text(
            vr + max(el_vals) * 0.02,
            i + bar_h / 2,
            f"{vr:.2f}",
            va="center",
            fontsize=8.5,
        )
        ax2.text(
            ve + max(el_vals) * 0.02,
            i - bar_h / 2,
            f"{ve:.2f} ({'+' if pct_delta >= 0 else ''}{pct_delta:.0f}%)",
            va="center",
            fontsize=8.5,
            fontweight="bold",
        )

    ax2.set_yticks(y)
    ax2.set_yticklabels(labels, fontsize=10)
    ax2.invert_yaxis()
    ax2.set_xlabel("Dimension Value", fontsize=11)
    ax2.set_title("Geometric Dimensions Comparison", fontsize=12, fontweight="bold")
    ax2.set_xlim(0, max(el_vals) * 1.35)
    ax2.grid(axis="x", linestyle=":", alpha=0.6)
    ax2.legend(loc="lower right", fontsize=9.5)

    plt.tight_layout()
    plt.show()
