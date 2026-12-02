"""Print breakdown and plots for mission energy and payload-range performance."""

from __future__ import annotations

from typing import TYPE_CHECKING

import matplotlib.pyplot as plt
import numpy as np

from data import SiValue

if TYPE_CHECKING:
    from analysis.aircraft import BatteryAircraft
    from analysis.mission_energy import MissionEnergyCalculator


def print_mission_energy_breakdown(calc: MissionEnergyCalculator) -> None:
    """Prints a breakdown table of electric mission energy and battery sizing."""

    def _row(
        name: str,
        fuel: SiValue | None,
        energy: SiValue,
    ) -> None:
        fuel_str = f"{fuel.to('kg'):9.1f}" if fuel is not None else f"{'-':>9}"
        r_bat = calc.equivalent_range(energy)
        print(
            f"{name:<32} | {fuel_str} | {energy.to('kWh'):10.1f} | "
            f"{calc.battery_cell_mass(energy):10.1f} | {calc.battery_pack_mass(energy):10.1f} | {r_bat.to('nm'):9.1f}"
        )

    rf = calc.ref.fuel
    print("----- MISSION ENERGY & BATTERY MASS BREAKDOWN -----")
    print(
        f"Electric Aircraft: MTOM = {calc.mtom:.1f}, "
        f"eta_total = {calc.eta_cruise * 100:.2f} % "
        f"(eta_el = {calc.design.propulsion.etaElectric * 100:.1f} % * eta_prop = {calc.design.propulsion.etaPropCruise * 100:.1f} %), "
        f"Range = {calc.range.to('nm'):.0f}, L/D = {calc.lift_to_drag_cruise:.2f}"
    )
    print(
        f"Proportional Fuel Scaling: {calc.energy_per_kg_fuel.to('kWh/kg'):.3f} "
        f"({calc.reference_range_fuel:.0f} ref fuel over {rf.referenceRange.si.to('nm'):.0f})\n"
    )
    print(
        f"{'Segment':<32} | {'Ref Fuel':>9} | {'E_el':>10} | {'m_Cell':>10} | {'m_Pack':>10} | {'R (Bat)':>9}"
    )
    print("-" * 93)

    _row(
        "1. Taxi-out & Take-off",
        rf.taxiOutAndTakeOff.si,
        calc.taxi_and_takeoff_energy(),
    )
    _row("2. Climb", rf.climb.si, calc.climb_energy())
    _row(
        f"3. Cruise ({rf.referenceRange.si.to('nm'):.0f})",
        rf.cruise.si,
        calc.cruise_phase_energy(),
    )
    _row("4. Descent", rf.descent.si, calc.descent_energy())
    _row(
        "5. Approach, Landing & Taxi-in",
        rf.approachLandingAndTaxiIn.si,
        calc.approach_and_landing_energy(),
    )
    print("-" * 93)
    _row("TRIP TOTAL (Phases 1-5)", rf.tripMass.si, calc.trip_energy())
    print("-" * 93)
    _row("6. Mission Reserves", rf.reserve.si, calc.reserve_energy())
    delta_e = calc.delta_range_energy()
    if delta_e != 0:
        _row("7. Extra Range (+ Route Reserve)", None, delta_e)
    print("=" * 93)
    _row("MISSION TOTAL", rf.total.si, calc.total_mission_energy())


def plot_mission_energy(aircraft: BatteryAircraft) -> None:
    """Plots energy consumption across mission phases and reserves."""
    me = aircraft.mission_energy
    rf = aircraft.ref.data.fuel

    phases = [
        (
            f"Taxi-out & Take-off ({rf.taxiOutAndTakeOff:.0f} fuel)",
            me.taxi_and_takeoff_energy().to("kWh"),
            "#3498db",
            "Trip",
        ),
        (
            f"Climb ({rf.climb:.0f} fuel)",
            me.climb_energy().to("kWh"),
            "#2980b9",
            "Trip",
        ),
        (
            f"Cruise ({rf.cruise:.0f} fuel, {rf.referenceRange.si.to('nm'):.0f})",
            me.cruise_phase_energy().to("kWh"),
            "#1abc9c",
            "Trip",
        ),
        (
            f"Descent ({rf.descent:.0f} fuel)",
            me.descent_energy().to("kWh"),
            "#16a085",
            "Trip",
        ),
        (
            f"Approach & Landing ({rf.approachLandingAndTaxiIn:.0f} fuel)",
            me.approach_and_landing_energy().to("kWh"),
            "#27ae60",
            "Trip",
        ),
        (
            f"Mission Reserves ({rf.reserve:.0f} fuel)",
            me.reserve_energy().to("kWh"),
            "#e67e22",
            "Reserve",
        ),
    ]

    delta_e = me.delta_range_energy()
    if delta_e != 0:
        delta_nm = SiValue(aircraft.design.mission.range.si - rf.referenceRange.si, "m")
        phases.append(
            (
                f"Extra Range ({delta_nm.to('nm'):+.0f} + reserve)",
                delta_e.to("kWh"),
                "#9b59b6",
                "Trip",
            )
        )

    labels = [p[0] for p in phases]
    values_kwh = [p[1] for p in phases]
    colors = [p[2] for p in phases]
    total_energy_kwh = sum(values_kwh)

    trip_kwh = sum(v for p, v in zip(phases, values_kwh) if p[3] == "Trip")
    reserve_kwh = sum(v for p, v in zip(phases, values_kwh) if p[3] == "Reserve")

    _fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(13, 6), gridspec_kw={"width_ratios": [1.3, 1]}
    )

    y_pos = np.arange(len(labels))
    bars = ax1.barh(y_pos, values_kwh, color=colors, edgecolor="black", lw=0.6)

    for bar, val in zip(bars, values_kwh):
        pct = val / total_energy_kwh * 100
        ax1.text(
            bar.get_width() + 4,
            bar.get_y() + bar.get_height() / 2,
            f"{val:.1f} kWh ({pct:.1f} %)",
            va="center",
            fontsize=8.5,
            fontweight="bold",
        )

    ax1.set_yticks(y_pos)
    ax1.set_yticklabels(labels, fontsize=10)
    ax1.invert_yaxis()
    ax1.set_xlabel("Electric Energy [kWh]", fontsize=11)
    ax1.set_title("Energy Distribution by Flight Phase", fontsize=11, fontweight="bold")
    ax1.set_xlim(0, max(values_kwh) * 1.32)
    ax1.grid(axis="x", linestyle=":", alpha=0.6)

    ax2.pie(
        [trip_kwh, reserve_kwh],
        labels=[
            f"Nominal Flight\n({trip_kwh:.1f} kWh)",
            f"Mission Reserves\n({reserve_kwh:.1f} kWh)",
        ],
        autopct="%1.1f %%",
        startangle=140,
        colors=["#2980b9", "#e67e22"],
        wedgeprops=dict(width=0.4, edgecolor="white", lw=2),
        textprops=dict(fontsize=10, fontweight="bold"),
    )
    ax2.set_title(
        f"Total Mission Energy: {total_energy_kwh:.1f} kWh\n(Battery Mass: {aircraft.mass.battery:.0f})",
        fontsize=11,
        fontweight="bold",
    )

    plt.tight_layout()
    plt.show()


def plot_payload_range(aircraft: BatteryAircraft) -> None:
    """Plots Payload-Range diagram for the electric aircraft."""
    pax_max = 19
    pax_weight = 90.0  # kg
    nominal_payload = aircraft.mass.payload
    mission_tom = aircraft.mass.mission_takeoff
    nominal_range_nm = aircraft.range.to("NM")

    pax_range = np.arange(0, 20)
    payload_vals = pax_range * pax_weight
    masses = mission_tom - (nominal_payload - payload_vals)

    ranges_fixed_nm = nominal_range_nm * (mission_tom / masses)

    _fig, ax1 = plt.subplots(figsize=(10, 6))

    ax1.plot(
        ranges_fixed_nm,
        payload_vals,
        color="#2980b9",
        lw=2.5,
        marker="o",
        label="Fixed Battery (Reduced weight with fewer passengers)",
    )
    ax1.plot(
        nominal_range_nm,
        nominal_payload,
        marker="*",
        markersize=15,
        color="#d35400",
        label=f"Design Point ({nominal_range_nm:.1f}, {pax_max} PAX)",
    )

    ax1.annotate(
        f"Design Point:\n{pax_max} PAX ({nominal_payload:.0f})\n{nominal_range_nm:.1f} (incl. reserves)",
        xy=(nominal_range_nm, nominal_payload),
        xytext=(nominal_range_nm - 40, nominal_payload - 450),
        arrowprops=dict(facecolor="#d35400", shrink=0.08, width=1.5, headwidth=7),
        fontsize=9,
        fontweight="bold",
        bbox=dict(boxstyle="round,pad=0.3", fc="#fadbd8", alpha=0.8),
    )

    ferry_range = ranges_fixed_nm[0]
    ax1.annotate(
        f"Ferry Range (0 PAX):\n{ferry_range:.1f} NM",
        xy=(ferry_range, 0),
        xytext=(ferry_range - 45, 250),
        arrowprops=dict(facecolor="#2980b9", shrink=0.08, width=1.5, headwidth=7),
        fontsize=9,
        fontweight="bold",
        bbox=dict(boxstyle="round,pad=0.3", fc="#d4e6f1", alpha=0.8),
    )

    ax1.set_xlabel("Range [NM]", fontsize=11)
    ax1.set_ylabel("Payload [kg]", fontsize=11)
    ax1.set_title("Payload-Range Diagram", fontsize=13, fontweight="bold")
    ax1.set_ylim(-50, nominal_payload * 1.15)
    ax1.set_xlim(min(ranges_fixed_nm) * 0.9, max(ranges_fixed_nm) * 1.08)
    ax1.grid(True, linestyle=":", alpha=0.6)

    ax2 = ax1.twinx()
    ax2.set_ylabel("Number of Passengers [PAX]", fontsize=11)
    ax2.set_ylim(-50 / pax_weight, (nominal_payload * 1.15) / pax_weight)
    ax2.set_yticks(np.arange(0, 21, 2))

    ax1.legend(loc="upper right", fontsize=9.5, framealpha=0.95)
    plt.tight_layout()
    plt.show()
