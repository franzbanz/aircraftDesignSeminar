"""VSPAERO stability analysis and outer tail-sizing loop."""

from __future__ import annotations

import math
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from components.openvsp_model import (
    DEFAULT_STABILITY_VSP3,
    OPENVSP_DIR,
    export_full_stability_vsp3,
    load_openvsp,
)
from constants import GRAVITY, isa_density
from data import Constraints, DesignParameters, SiValue, UnitValue
from formulas.aerodynamics import (
    calc_dynamic_pressure,
    calc_mach_number,
    calc_reynolds_number,
)

if TYPE_CHECKING:
    from analysis.aircraft import BatteryAircraft
    from analysis.reference_aircraft import ReferenceAircraft


class StabilityAnalysis:
    """VSPAERO longitudinal, directional, and OEI stability analyzer bound to an aircraft."""

    def __init__(self, aircraft: BatteryAircraft) -> None:
        self.aircraft = aircraft
        self._vspaero_cache: dict[str, float] | None = None

    @property
    def has_results(self) -> bool:
        """Whether VSPAERO stability results have already been computed."""
        return self._vspaero_cache is not None

    @property
    def s_v_oei(self) -> SiValue:
        """Minimum VTP area required for OEI yaw control at V_MC [m^2]."""
        return _calc_oei_vtp_area(self.aircraft)

    @property
    def s_h_trim(self) -> SiValue:
        """Minimum HTP area required for forward-CG landing trim [m^2]."""
        return _calc_landing_trim_htp_area(self.aircraft)

    def run(
        self,
        vsp3_path: Path = DEFAULT_STABILITY_VSP3,
        omp_threads: int = 16,
        include_damping: bool = True,
    ) -> None:
        """Runs VSPAERO sweeps (and optionally -stab for damping) and caches results."""
        self._vspaero_cache = _run_vspaero_analysis(
            self.aircraft,
            vsp3_path=vsp3_path,
            omp_threads=omp_threads,
            include_damping=include_damping,
        )

    def _ensure_vspaero(self) -> dict[str, float]:
        if self._vspaero_cache is None:
            self.run()
        assert self._vspaero_cache is not None
        return self._vspaero_cache

    @property
    def x_np(self) -> SiValue:
        """VSPAERO neutral point station X_np [m]."""
        return SiValue(self._ensure_vspaero()["x_np"], "m")

    @property
    def sm_mtom(self) -> float:
        """Static margin at MTOM CoG [-]."""
        return (self.x_np - self.aircraft.cog.mtom_state.x_cg) / self.aircraft.wing.mean_aerodynamic_chord

    @property
    def sm_aft(self) -> float:
        """Static margin at aftmost CoG [-]."""
        return (self.x_np - self.aircraft.cog.extreme_state("aft").x_cg) / self.aircraft.wing.mean_aerodynamic_chord

    @property
    def sm_fwd(self) -> float:
        """Static margin at forwardmost CoG [-]."""
        return (self.x_np - self.aircraft.cog.extreme_state("forward").x_cg) / self.aircraft.wing.mean_aerodynamic_chord

    @property
    def c_l_alpha(self) -> float:
        """Lift-curve slope C_L_alpha [1/rad]."""
        return self._ensure_vspaero()["c_l_alpha"]

    @property
    def c_m_alpha(self) -> float:
        """Pitching-moment slope C_m_alpha [1/rad]."""
        return self._ensure_vspaero()["c_m_alpha"]

    @property
    def c_n_beta(self) -> float:
        """Directional stability derivative C_n_beta [1/rad]."""
        return self._ensure_vspaero()["c_n_beta"]

    @property
    def c_l_beta(self) -> float:
        """Dihedral effect derivative C_l_beta [1/rad]."""
        return self._ensure_vspaero()["c_l_beta"]

    @property
    def c_y_beta(self) -> float:
        """Side-force derivative C_Y_beta [1/rad]."""
        return self._ensure_vspaero()["c_y_beta"]

    @property
    def c_m_q(self) -> float:
        """Pitch damping derivative C_m_q [1/rad]."""
        return self._ensure_vspaero()["c_m_q"]

    @property
    def c_n_r(self) -> float:
        """Yaw damping derivative C_n_r [1/rad]."""
        return self._ensure_vspaero()["c_n_r"]

    @property
    def c_l_p(self) -> float:
        """Roll damping derivative C_l_p [1/rad]."""
        return self._ensure_vspaero()["c_l_p"]


def _parse_polar_file(polar_path: Path) -> list[dict[str, float]]:
    """Parses rows from a VSPAERO ``.polar`` file keyed by column header."""
    headers: list[str] | None = None
    rows: list[dict[str, float]] = []
    for raw in polar_path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = raw.split()
        if not parts:
            continue
        if headers is None:
            if parts[0] == "Beta" and "CLtot" in parts:
                headers = parts
            continue
        if len(parts) == len(headers):
            rows.append({k: float(v) for k, v in zip(headers, parts, strict=True)})
    if len(rows) < 2:
        raise RuntimeError(f"Expected >= 2 rows in '{polar_path}', got {len(rows)}.")
    return rows


def _run_vspaero_sweep(
    vspaero_exe: Path,
    case_stem: Path,
    base_cfg_lines: list[str],
    aoa_spec: str,
    beta_spec: str,
    omp_threads: int,
) -> list[dict[str, float]]:
    """Writes a ``.vspaero`` config for an AoA/Beta sweep and parses ``.polar``."""
    cfg_lines = [
        *base_cfg_lines,
        f"AoA = {aoa_spec}",
        f"Beta = {beta_spec}",
    ]
    case_stem.with_suffix(".vspaero").write_text(
        "\n".join(cfg_lines) + "\n", encoding="utf-8"
    )
    proc = subprocess.run(
        [str(vspaero_exe), "-omp", str(omp_threads), case_stem.name],
        cwd=case_stem.parent,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"vspaero.exe failed (exit {proc.returncode}):\n{proc.stderr}\n{proc.stdout}"
        )
    return _parse_polar_file(case_stem.with_suffix(".polar"))


def _parse_stab_file(stab_path: Path) -> dict[str, float]:
    """Extracts key stability derivatives, neutral point, and static margin from ``.stab``."""
    results: dict[str, float] = {}
    for raw in stab_path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = raw.split()
        if not parts:
            continue
        if parts[0] in ("SM", "X_np") and len(parts) >= 2:
            results[parts[0]] = float(parts[1])
        elif parts[0] in ("CL", "CD", "CS", "CMl", "CMm", "CMn") and len(parts) >= 7:
            results[f"{parts[0]}_total"] = float(parts[1])
            results[f"{parts[0]}_alpha"] = float(parts[2])
            results[f"{parts[0]}_beta"] = float(parts[3])
            results[f"{parts[0]}_p"] = float(parts[4])
            results[f"{parts[0]}_q"] = float(parts[5])
            results[f"{parts[0]}_r"] = float(parts[6])
    return results


def _calc_oei_vtp_area(ac: BatteryAircraft) -> SiValue:
    """Calculates minimum VTP area required for OEI yaw control at V_MC [m^2] [Torenbeek - Synthesis of Subsonic Airplane Design | Eqs. (9-52), (9-57), (9-59), pp. 332-333]."""
    emp = ac.design.empennage
    alt_to = ac.constraints.performance.takeOffAltitude.si
    rho_to = isa_density(alt_to)
    # Stall speed V_S1 from lift = weight (L = W = m * g) at C_L,max,TO
    v_s1 = math.sqrt(
        (2.0 * ac.mtom * GRAVITY)
        / (rho_to * ac.wing.area * ac.aerodynamics.c_l_max_takeoff)
    )
    v_mc = SiValue(emp.vmcFactor * v_s1, "m/s")
    q_mc = calc_dynamic_pressure(v_mc, alt_to)
    single_thrust = ac.total_takeoff_thrust / ac.design.propulsion.numberOfEngines
    y_eng = ac.design.propulsion.engineSpanwisePosition.si
    r_v = ac.empennage.vertical_tail_lever_arm
    oei_yaw_moment = emp.oeiDragFactor * single_thrust * y_eng
    return SiValue(
        oei_yaw_moment
        / (q_mc * emp.verticalTailEfficiency * emp.verticalTailMaxSideForceCoefficient * r_v),
        "m^2",
    )


def _calc_landing_trim_htp_area(ac: BatteryAircraft) -> SiValue:
    """Calculates minimum HTP area for forward-CG landing trim [m^2] [Torenbeek - Synthesis of Subsonic Airplane Design | Eq. (9-40), p. 324]."""
    emp = ac.design.empennage
    mac = ac.wing.mean_aerodynamic_chord
    x_lemac = ac.wing.x_lemac
    x_cg_fwd_mac = (ac.cog.extreme_state("forward").x_cg - x_lemac) / mac
    x_ac_wf_mac = (ac.wing.x_ac - x_lemac) / mac
    cl_max_ldg = ac.aerodynamics.c_l_max_landing
    cm_ac_ldg = emp.landingPitchingMomentCoefficient
    cl_h_min = emp.horizontalTailMinLiftCoefficient
    eta_h = emp.horizontalTailDynamicPressureRatio
    r_h = ac.empennage.horizontal_tail_lever_arm
    # Torenbeek Eq. (9-40) with actual wing-fuselage x_ac/mac instead of 0.25
    c_ht_trim = (cl_max_ldg / (eta_h * cl_h_min)) * (
        cm_ac_ldg / cl_max_ldg + x_cg_fwd_mac - x_ac_wf_mac
    )
    s_h_trim = max(0.0, (c_ht_trim * ac.wing.area * mac) / r_h)
    return SiValue(s_h_trim, "m^2")


def _build_base_cfg_lines(ac: BatteryAircraft) -> list[str]:
    """Builds the shared VSPAERO ``.vspaero`` header lines for cruise conditions.

    Propeller actuator disks are intentionally omitted: cruise propeller normal-force
    destabilization is negligible (~-0.001..-0.003/rad), and VSPAERO actuator disks
    do not model blade-element normal forces and over-predict C_n_beta via slipstream wake.
    """
    alt = ac.design.mission.cruiseAltitude.si
    v_cruise = ac.design.mission.cruiseSpeedTAS.si
    return [
        f"Sref = {ac.wing.area.value}",
        f"Cref = {ac.wing.mean_aerodynamic_chord.value}",
        f"Bref = {ac.wing.span.value}",
        f"X_cg = {ac.cog.mtom_state.x_cg.value}",
        "Y_cg = 0",
        "Z_cg = 0",
        f"Mach = {calc_mach_number(v_cruise, alt)}",
        f"ReCref = {calc_reynolds_number(v_cruise, ac.wing.mean_aerodynamic_chord, alt)}",
        f"Vinf = {v_cruise.value}",
        f"Rho = {isa_density(alt).value}",
        "Symmetry = 0",
        "WakeIters = 5",
    ]


def _run_vspaero_analysis(
    ac: BatteryAircraft,
    vsp3_path: Path = DEFAULT_STABILITY_VSP3,
    omp_threads: int = 16,
    include_damping: bool = True,
) -> dict[str, float]:
    """Builds the full ``.vsp3``, runs VSPAERO sweeps (with Fuselage), and returns raw metrics."""
    exported = export_full_stability_vsp3(ac, vsp3_path)
    vsp = load_openvsp()
    vsp.ClearVSPModel()
    vsp.ReadVSPFile(str(exported))

    comp_geom = "VSPAEROComputeGeometry"
    vsp.SetAnalysisInputDefaults(comp_geom)
    vsp.SetIntAnalysisInput(comp_geom, "GeomSet", [vsp.SET_NONE])
    vsp.SetIntAnalysisInput(comp_geom, "ThinGeomSet", [vsp.SET_ALL])
    vsp.ExecAnalysis(comp_geom)

    case_stem = exported.with_suffix("")
    base_cfg_lines = _build_base_cfg_lines(ac)
    x_cg_mtom = ac.cog.mtom_state.x_cg
    vspaero_exe = OPENVSP_DIR / "vspaero.exe"
    if not vspaero_exe.is_file():
        raise FileNotFoundError(f"vspaero.exe not found at '{vspaero_exe}'.")

    # Central +/-2 deg sweeps avoid 0.01 deg wake-relaxation noise in -stab
    d_rad = math.radians(4.0)
    aoa_rows = _run_vspaero_sweep(
        vspaero_exe, case_stem, base_cfg_lines, "-2, 2", "0", omp_threads
    )
    beta_rows = _run_vspaero_sweep(
        vspaero_exe, case_stem, base_cfg_lines, "0", "-2, 2", omp_threads
    )

    c_l_alpha = (aoa_rows[-1]["CLtot"] - aoa_rows[0]["CLtot"]) / d_rad
    c_m_alpha = (aoa_rows[-1]["CMytot"] - aoa_rows[0]["CMytot"]) / d_rad
    metrics: dict[str, float] = {
        "x_np": x_cg_mtom + (-c_m_alpha / c_l_alpha) * ac.wing.mean_aerodynamic_chord,
        "c_l_alpha": c_l_alpha,
        "c_m_alpha": c_m_alpha,
        "c_y_beta": (beta_rows[-1]["CStot"] - beta_rows[0]["CStot"]) / d_rad,
        "c_n_beta": -(beta_rows[-1]["CMztot"] - beta_rows[0]["CMztot"]) / d_rad,
        "c_l_beta": -(beta_rows[-1]["CMxtot"] - beta_rows[0]["CMxtot"]) / d_rad,
        "c_m_q": 0.0,
        "c_n_r": 0.0,
        "c_l_p": 0.0,
    }
    if include_damping:
        stab_cfg = [
            *base_cfg_lines,
            "AoA = 0",
            "Beta = 0",
            "VSP_StabilityType = 1",
        ]
        case_stem.with_suffix(".vspaero").write_text(
            "\n".join(stab_cfg) + "\n", encoding="utf-8"
        )
        proc = subprocess.run(
            [str(vspaero_exe), "-omp", str(omp_threads), "-stab", case_stem.name],
            cwd=exported.parent,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"vspaero.exe -stab failed (exit {proc.returncode}):\n{proc.stderr}\n{proc.stdout}"
            )
        raw = _parse_stab_file(case_stem.with_suffix(".stab"))
        metrics.update({"c_m_q": raw["CMm_q"], "c_n_r": raw["CMn_r"], "c_l_p": raw["CMl_p"]})

    return metrics


_TARGET_DEADBAND = 1e-4    # Tight acceptance band above minimum SM_aft / C_n_beta targets
_AIM_OFFSET = 5e-5         # Small margin above minimum target to avoid boundary ping-pong
_MAX_REL_STEP = 0.25       # Max +/-25% relative volume-coefficient step per iteration
_CONV_REL_TOL = 5e-4       # Relative step convergence tolerance (0.05% of c_HT / c_VT)
_SM_PER_CHT = 0.75         # Approximate d(SM)/d(c_HT) sensitivity for damped updates
_C_VT_GAIN = 0.60          # Damping factor on relative C_n_beta deficit updates
_C_HT_MIN = 0.45           # Physical lower bound for horizontal tail volume coefficient
_C_VT_MIN = 0.03           # Physical lower bound for vertical tail volume coefficient


def _clamp_symmetric(value: float, max_abs: float) -> float:
    return max(-max_abs, min(max_abs, value))


def _step_volume_coeff(
    c_vol: float,
    metric: float,
    target: float | UnitValue,
    raw_delta: float,
    min_vol: float,
    floor_vol: float,
) -> tuple[float, bool]:
    """Computes the next damped tail volume coefficient and whether it has converged."""
    tol = _CONV_REL_TOL * c_vol
    if target <= metric <= target + _TARGET_DEADBAND:
        c_stab = c_vol
    else:
        delta = _clamp_symmetric(raw_delta, _MAX_REL_STEP * c_vol)
        step = max(tol, delta) if metric < target else delta
        c_stab = max(min_vol, c_vol + step)
    c_next = max(c_stab, floor_vol)
    return c_next, (metric >= target and abs(c_next - c_vol) < tol)


def _rebuild_with_tail_volumes(
    constraints: Constraints,
    design: DesignParameters,
    ref: ReferenceAircraft,
    c_ht: float,
    c_vt: float,
) -> tuple[DesignParameters, BatteryAircraft]:
    """Updates tail volume coefficients in ``design`` and re-converges MTOM."""
    from analysis.aircraft import BatteryAircraft
    from analysis.reference_aircraft import ReferenceAircraft

    updated_design = replace(
        design,
        empennage=replace(
            design.empennage,
            horizontalVolumeCoefficient=UnitValue(c_ht, ""),
            verticalVolumeCoefficient=UnitValue(c_vt, ""),
        ),
    )
    updated_ref = ReferenceAircraft(ref.data, updated_design)
    ac = BatteryAircraft(constraints, updated_design, updated_ref)
    ac.converge_mtom()
    return updated_design, ac


def _log_stability_iter(it: int, ac: BatteryAircraft) -> None:
    """Prints a single-line summary of the current stability-loop iteration."""
    stab = ac.stability
    print(
        f"Iter {it}: MTOM={ac.mtom:.1f} | x_LEMAC={ac.wing.x_lemac:.2f} | "
        f"c_HT={ac.empennage.horizontal_volume_coefficient:.3f} "
        f"(S_H={ac.empennage.horizontal_tail_area:.2f}, "
        f"SM={stab.sm_aft * 100:.1f}..{stab.sm_fwd * 100:.1f}%, Trim={stab.s_h_trim:.2f}) | "
        f"c_VT={ac.empennage.vertical_volume_coefficient:.3f} "
        f"(S_V={ac.empennage.vertical_tail_area:.2f}, "
        f"C_n_beta={stab.c_n_beta:.4f}, OEI={stab.s_v_oei:.2f})"
    )


def run_vspaero_stability_loop(
    constraints: Constraints,
    design: DesignParameters,
    ref: ReferenceAircraft,
    max_iters: int = 20,
    omp_threads: int = 16,
    include_damping: bool = True,
) -> BatteryAircraft:
    """Outer stability sizing loop adjusting ``c_HT`` (SM at aft CG) and ``c_VT`` (C_n_beta / OEI).

    Args:
        constraints: Aircraft design and stability constraints (min/max static margin).
        design: Initial aircraft design parameters.
        ref: Reference aircraft used for empirical mass/drag calibration.
        max_iters: Maximum outer-loop iterations before stopping. Defaults to 20.
        omp_threads: Number of OpenMP threads passed to ``vspaero.exe``. Defaults to 16.
        include_damping: Whether to run ``vspaero.exe -stab`` once after convergence for
            dynamic damping derivatives (``C_m_q``, ``C_n_r``, ``C_l_p``). Defaults to True.

    Returns:
        Converged ``BatteryAircraft`` with populated VSPAERO stability metrics.
    """
    from analysis.aircraft import BatteryAircraft

    target_cn_beta = design.empennage.targetDirectionalStability
    target_sm_aft = constraints.stability.minStaticMargin
    target_sm_fwd = constraints.stability.maxStaticMargin
    current_design = design
    ac = BatteryAircraft(constraints, current_design, ref)
    ac.converge_mtom()

    print("=" * 92)
    print(
        f"VSPAERO OUTER STABILITY LOOP (C_n_beta >= {target_cn_beta:.3f}/rad, "
        f"SM in [{target_sm_aft * 100:.1f}%, {target_sm_fwd * 100:.1f}%] MAC)"
    )
    print("-" * 92)

    for it in range(1, max_iters + 1):
        ac.stability.run(omp_threads=omp_threads, include_damping=False)
        _log_stability_iter(it, ac)
        stab = ac.stability
        c_ht = ac.empennage.horizontal_volume_coefficient
        c_vt = ac.empennage.vertical_volume_coefficient

        c_ht_trim = (stab.s_h_trim * ac.empennage.horizontal_tail_lever_arm) / (
            ac.wing.area * ac.wing.mean_aerodynamic_chord
        )
        c_ht_next, ht_ok = _step_volume_coeff(
            c_ht,
            stab.sm_aft,
            target_sm_aft,
            (target_sm_aft + _AIM_OFFSET - stab.sm_aft) / _SM_PER_CHT,
            _C_HT_MIN,
            c_ht_trim,
        )

        c_vt_oei = (stab.s_v_oei * ac.empennage.vertical_tail_lever_arm) / (
            ac.wing.area * ac.wing.span
        )
        raw_vt = c_vt * _C_VT_GAIN * (target_cn_beta + _AIM_OFFSET - stab.c_n_beta) / max(stab.c_n_beta, _C_VT_MIN)
        c_vt_next, vt_ok = _step_volume_coeff(
            c_vt, stab.c_n_beta, target_cn_beta, raw_vt, _C_VT_MIN, c_vt_oei
        )

        if ht_ok and vt_ok:
            msg = (
                f"Outer stability loop converged (warning: SM_fwd={stab.sm_fwd * 100:.1f}% > max {target_sm_fwd * 100:.1f}%)."
                if stab.sm_fwd > target_sm_fwd
                else "Outer stability loop converged (targets satisfied)."
            )
            print(msg)
            break

        current_design, ac = _rebuild_with_tail_volumes(constraints, current_design, ref, c_ht_next, c_vt_next)

    print("=" * 92)
    if include_damping:
        # Populate pitch/yaw/roll damping derivatives once on the converged aircraft
        ac.stability.run(omp_threads=omp_threads, include_damping=True)
    return ac
