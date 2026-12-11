"""OpenVSP parametric 3D wing geometry backend loaded from a ``.vsp3`` template."""

from __future__ import annotations

import importlib
import math
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from data import SiValue, resolve_tool_path

if TYPE_CHECKING:
    from analysis.aircraft import BatteryAircraft
    from components.wing import WingDesign

OPENVSP_DIR: Path = resolve_tool_path("OPENVSP_DIR", "vsp", return_parent=True)
_OPENVSP_SUBDIRS = ("openvsp", "openvsp_config", "degen_geom", "utilities")
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_VSP3_PATH = _PROJECT_ROOT / "output" / "wing.vsp3"
DEFAULT_STABILITY_VSP3 = _PROJECT_ROOT / "output" / "stability_aircraft.vsp3"
DEFAULT_PLOT3D_PATH = _PROJECT_ROOT / "output" / "wing.p3d"


def load_openvsp(vsp_dir: Path = OPENVSP_DIR) -> Any:
    """Imports and returns the ``openvsp`` Python module from ``vsp_dir``."""
    vsp_python = vsp_dir.expanduser().resolve() / "python"
    if not (vsp_python / "openvsp" / "openvsp" / "__init__.py").is_file():
        raise FileNotFoundError(
            f"OpenVSP Python bindings not found in '{vsp_python}'. "
            "Set OPENVSP_DIR in your environment or .env (see .env.example)."
        )

    for subdir in reversed(_OPENVSP_SUBDIRS):
        pkg_path = str(vsp_python / subdir)
        if pkg_path not in sys.path:
            sys.path.insert(0, pkg_path)

    try:
        return importlib.import_module("openvsp")
    except ImportError as exc:
        raise RuntimeError(
            f"Failed to import OpenVSP bindings under Python "
            f"{sys.version_info.major}.{sys.version_info.minor}. Ensure the active "
            f".venv Python version matches your OpenVSP build (uv sync --python <version>)."
        ) from exc


_ACTIVE_STATE: tuple[OpenVSPWingModel, float, str, int] | None = None


@dataclass(frozen=True)
class OpenVSPWingModel:
    """3D wing model loaded from an OpenVSP ``.vsp3`` template and scaled to target dimensions."""

    template_path: Path
    target_area: SiValue
    target_span: SiValue
    vsp_dir: Path = OPENVSP_DIR

    def _resolve_template_path(self) -> Path:
        path = self.template_path.expanduser()
        if not path.is_absolute():
            path = _PROJECT_ROOT / path
        resolved = path.resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"OpenVSP wing template not found: '{resolved}'.")
        return resolved

    def _scale_loaded_wing(
        self, vsp: Any, wid: str, root_le_x: SiValue = SiValue(0.0, "m")
    ) -> int:
        """Scales span and chord of an already-loaded wing geometry to match targets."""
        xsec_surf = vsp.GetXSecSurf(wid, 0)
        num_segments = vsp.GetNumXSec(xsec_surf) - 1
        if num_segments < 1:
            raise ValueError("Template wing must contain at least one section.")

        orig_span = vsp.GetParmVal(wid, "TotalSpan", "WingGeom")
        orig_area = vsp.GetParmVal(wid, "TotalArea", "WingGeom")
        if orig_span <= 0.0 or orig_area <= 0.0:
            raise ValueError("Template wing must have positive span and area.")
        if self.target_span <= 0.0 or self.target_area <= 0.0:
            raise ValueError("Target wing span and area must be positive.")

        orig_sections = [
            (
                vsp.GetParmVal(wid, "Span", f"XSec_{idx}"),
                vsp.GetParmVal(wid, "Root_Chord", f"XSec_{idx}"),
                vsp.GetParmVal(wid, "Tip_Chord", f"XSec_{idx}"),
            )
            for idx in range(1, num_segments + 1)
        ]

        orig_half_span = 0.5 * orig_span
        target_half_span = 0.5 * self.target_span
        inner_span = orig_sections[0][0]
        if num_segments > 1 and orig_half_span > inner_span and target_half_span > inner_span:
            outer_scale = (target_half_span - inner_span) / (orig_half_span - inner_span)
            new_spans = [inner_span] + [s * outer_scale for s, _, _ in orig_sections[1:]]
        else:
            span_scale = self.target_span / orig_span
            new_spans = [s * span_scale for s, _, _ in orig_sections]

        unscaled_area = sum(
            new_span * (root_chord + tip_chord)
            for new_span, (_, root_chord, tip_chord) in zip(new_spans, orig_sections, strict=True)
        )
        chord_scale = self.target_area / unscaled_area

        for sect_idx, (new_span, (_, root_chord, tip_chord)) in enumerate(
            zip(new_spans, orig_sections, strict=True), start=1
        ):
            vsp.SetDriverGroup(
                wid,
                sect_idx,
                vsp.SPAN_WSECT_DRIVER,
                vsp.ROOTC_WSECT_DRIVER,
                vsp.TIPC_WSECT_DRIVER,
            )
            # Update immediately per section so OpenVSP activates drivers and updates section areas.
            vsp.Update()
            group = f"XSec_{sect_idx}"
            vsp.SetParmVal(wid, "Span", group, new_span)
            vsp.SetParmVal(wid, "Root_Chord", group, root_chord * chord_scale)
            vsp.SetParmVal(wid, "Tip_Chord", group, tip_chord * chord_scale)
            vsp.Update()

        vsp.SetParmVal(wid, "X_Rel_Location", "XForm", root_le_x)
        vsp.Update()

        final_area = vsp.GetParmVal(wid, "TotalArea", "WingGeom")
        final_span = vsp.GetParmVal(wid, "TotalSpan", "WingGeom")
        if not math.isclose(final_area, self.target_area, rel_tol=1e-5):
            raise ValueError(
                f"OpenVSP wing area {final_area:.6f} m^2 differs from target {self.target_area:.6f} m^2."
            )
        if not math.isclose(final_span, self.target_span, rel_tol=1e-5):
            raise ValueError(
                f"OpenVSP wingspan {final_span:.6f} m differs from target {self.target_span:.6f} m."
            )
        return num_segments

    def _build(
        self, vsp: Any, root_le_x: SiValue = SiValue(0.0, "m")
    ) -> tuple[str, int]:
        """Loads the template wing and scales span and chord independently to match targets."""
        vsp.ClearVSPModel()
        vsp.ReadVSPFile(str(self._resolve_template_path()))
        wid = _find_geom_by_name(vsp, "WingGeom")
        num_segments = self._scale_loaded_wing(vsp, wid, root_le_x=root_le_x)
        return wid, num_segments

    def _ensure_built(self, root_le_x: SiValue | None = None) -> tuple[Any, str, int]:
        """Ensures this wing model is active in OpenVSP, rebuilding only when changed."""
        global _ACTIVE_STATE
        vsp = load_openvsp(self.vsp_dir)
        if _ACTIVE_STATE is not None and _ACTIVE_STATE[0] == self:
            _, active_x, wid, num_segments = _ACTIVE_STATE
            if root_le_x is not None and root_le_x != active_x:
                vsp.SetParmVal(wid, "X_Rel_Location", "XForm", root_le_x)
                vsp.Update()
                _ACTIVE_STATE = (self, root_le_x, wid, num_segments)
            return vsp, wid, num_segments

        x_pos = root_le_x if root_le_x is not None else SiValue(0.0, "m")
        wid, num_segments = self._build(vsp, root_le_x=x_pos)
        _ACTIVE_STATE = (self, x_pos, wid, num_segments)
        return vsp, wid, num_segments

    def get_parm(self, name: str, group: str) -> float:
        """Reads an OpenVSP parameter value from the active main wing geometry."""
        vsp, wid, _ = self._ensure_built()
        return vsp.GetParmVal(wid, name, group)

    @property
    def mac(self) -> SiValue:
        """Mean aerodynamic chord computed by OpenVSP [m]."""
        return SiValue(self.get_parm("MAC", "WingGeom"), "m")

    @property
    def aspect_ratio(self) -> float:
        """Effective wing aspect ratio computed by OpenVSP [-]."""
        return self.get_parm("TotalAR", "WingGeom")

    @property
    def root_chord(self) -> SiValue:
        """Wing root chord [m]."""
        return SiValue(self.get_parm("Root_Chord", "XSec_1"), "m")

    @property
    def stations(self) -> list[tuple[SiValue, SiValue]]:
        """Spanwise half-wing planform stations (y, chord) from centerline to tip [m]."""
        vsp, wid, num_segments = self._ensure_built()
        y = 0.0
        result = [
            (
                SiValue(y, "m"),
                SiValue(vsp.GetParmVal(wid, "Root_Chord", "XSec_1"), "m"),
            )
        ]
        for sect_idx in range(1, num_segments + 1):
            group = f"XSec_{sect_idx}"
            y += vsp.GetParmVal(wid, "Span", group)
            chord = vsp.GetParmVal(wid, "Tip_Chord", group)
            result.append((SiValue(y, "m"), SiValue(chord, "m")))
        return result

    @property
    def section_sweeps_deg(self) -> tuple[float, ...]:
        """Sweep angle per wing segment [deg]."""
        vsp, wid, num_segments = self._ensure_built()
        return tuple(
            vsp.GetParmVal(wid, "Sweep", f"XSec_{sect_idx}")
            for sect_idx in range(1, num_segments + 1)
        )

    @property
    def section_sweep_locations(self) -> tuple[float, ...]:
        """Chord fraction along which each segment's sweep is measured [-]."""
        vsp, wid, num_segments = self._ensure_built()
        return tuple(
            vsp.GetParmVal(wid, "Sweep_Location", f"XSec_{sect_idx}")
            for sect_idx in range(1, num_segments + 1)
        )

    @property
    def root_rel_thickness(self) -> float:
        """Relative airfoil thickness (t/c) at the wing root [-]."""
        vsp, wid, _ = self._ensure_built()
        xsec_surf = vsp.GetXSecSurf(wid, 0)
        return vsp.GetParmVal(vsp.GetXSecParm(vsp.GetXSec(xsec_surf, 0), "ThickChord"))

    @property
    def mean_rel_thickness(self) -> float:
        """Area-weighted mean relative airfoil thickness (t/c) across segments [-]."""
        vsp, wid, num_segments = self._ensure_built()
        xsec_surf = vsp.GetXSecSurf(wid, 0)
        thicknesses = [
            vsp.GetParmVal(vsp.GetXSecParm(vsp.GetXSec(xsec_surf, idx), "ThickChord"))
            for idx in range(num_segments + 1)
        ]
        total_area = 0.0
        weighted_thickness = 0.0
        for sect_idx in range(1, num_segments + 1):
            sec_area = vsp.GetParmVal(wid, "Area", f"XSec_{sect_idx}")
            seg_thickness = 0.5 * (thicknesses[sect_idx - 1] + thicknesses[sect_idx])
            total_area += sec_area
            weighted_thickness += sec_area * seg_thickness
        return weighted_thickness / total_area

    def export(
        self,
        output_path: Path | None = None,
        export_plot3d: Path | None = None,
        root_le_x: SiValue = SiValue(0.0, "m"),
    ) -> None:
        """Writes the OpenVSP ``.vsp3`` model and Plot3D surface mesh for the wing."""
        vsp, wid, _ = self._ensure_built(root_le_x=root_le_x)
        set_wing = vsp.SET_FIRST_USER
        for gid in vsp.FindGeoms():
            vsp.SetSetFlag(gid, set_wing, gid == wid)

        resolved_output = (output_path or DEFAULT_VSP3_PATH).expanduser().resolve()
        resolved_output.parent.mkdir(parents=True, exist_ok=True)
        vsp.WriteVSPFile(str(resolved_output), set_wing)

        p3d_path = (export_plot3d or DEFAULT_PLOT3D_PATH).expanduser().resolve()
        p3d_path.parent.mkdir(parents=True, exist_ok=True)
        vsp.ExportFile(str(p3d_path), set_wing, vsp.EXPORT_PLOT3D)


def print_openvsp_summary(
    wing: WingDesign,
    output_path: Path = DEFAULT_VSP3_PATH,
    plot3d_path: Path | None = DEFAULT_PLOT3D_PATH,
) -> None:
    """Prints OpenVSP wing geometry comparison, mesh metrics, and output file paths."""
    model = wing.openvsp_model
    stations = model.stations
    vsp_area = SiValue(model.get_parm("TotalArea", "WingGeom"), "m^2")
    vsp_span = SiValue(model.get_parm("TotalSpan", "WingGeom"), "m")
    print("----- OPENVSP WING SUMMARY -----")
    print(f"Template:         {model.template_path}")
    print(f"Saved VSP3 model: {output_path.resolve()}")
    if plot3d_path is not None:
        print(f"Saved Plot3D:     {plot3d_path.resolve()}")
    print(f"Wing Area:        Target = {wing.area:.3f} | OpenVSP = {vsp_area:.3f}")
    print(f"Wingspan:         Target = {wing.span:.3f} | OpenVSP = {vsp_span:.3f}")
    print(f"Wing MAC:         {model.mac:.3f}")
    print(f"Wing AR:          {model.aspect_ratio:.3f}")
    print(
        f"Wing Chords:      Root = {stations[0][1]:.3f} | Kink = {stations[-2][1]:.3f} | Tip = {stations[-1][1]:.3f}"
    )
    print(f"Wing Root LE X:   {wing.root_le_x:.3f}")
    print(
        f"Surface Mesh:     Tess_W = {model.get_parm('Tess_W', 'Shape'):.0f} "
        f"| LECluster = {model.get_parm('LECluster', 'WingGeom'):.2f} "
        f"| TECluster = {model.get_parm('TECluster', 'WingGeom'):.2f} "
        f"| SmallPanelW = {model.get_parm('SmallPanelW', 'WingGeom'):.5f} "
        f"| MaxGrowth = {model.get_parm('MaxGrowth', 'WingGeom'):.3f}"
    )


def _find_geom_by_name(vsp: Any, name: str) -> str:
    """Finds a geometry ID by exact name in the active OpenVSP model."""
    for gid in vsp.FindGeoms():
        if vsp.GetGeomName(gid) == name:
            return gid
    raise ValueError(f"OpenVSP template does not contain geometry '{name}'.")


def _scale_tail_geom(
    vsp: Any,
    wid: str,
    area: float,
    aspect_ratio: float,
    taper_ratio: float,
    sweep_half_chord_deg: float,
    mac: float,
    x_ac: float,
    z_pos: float,
    half_span_only: bool = False,
) -> None:
    """Scales an existing template tail surface and positions its 25% MAC at ``x_ac``."""
    span = math.sqrt(aspect_ratio * area)
    half_span = span if half_span_only else 0.5 * span
    c_root = (2.0 * area) / ((1.0 + taper_ratio) * span)
    c_tip = taper_ratio * c_root
    y_mac = (half_span / 3.0) * (1.0 + 2.0 * taper_ratio) / (1.0 + taper_ratio)
    tan_le = math.tan(math.radians(sweep_half_chord_deg)) + (c_root - c_tip) / (2.0 * half_span)
    x_le = x_ac - 0.25 * mac - y_mac * tan_le

    vsp.SetDriverGroup(
        wid,
        1,
        vsp.SPAN_WSECT_DRIVER,
        vsp.ROOTC_WSECT_DRIVER,
        vsp.TIPC_WSECT_DRIVER,
    )
    vsp.Update()
    vsp.SetParmVal(wid, "Span", "XSec_1", half_span)
    vsp.SetParmVal(wid, "Root_Chord", "XSec_1", c_root)
    vsp.SetParmVal(wid, "Tip_Chord", "XSec_1", c_tip)
    vsp.SetParmVal(wid, "Sweep_Location", "XSec_1", 0.0)
    vsp.SetParmVal(wid, "Sweep", "XSec_1", math.degrees(math.atan(tan_le)))
    vsp.SetParmVal(wid, "X_Rel_Location", "XForm", x_le)
    vsp.SetParmVal(wid, "Z_Rel_Location", "XForm", z_pos)
    vsp.Update()


def _scale_fuselage_geom(
    vsp: Any,
    fid: str,
    length: float,
    nose_length: float,
    tail_length: float,
) -> None:
    """Scales overall fuselage length and cabin section positions on the template fuselage."""
    vsp.SetParmVal(fid, "Length", "Design", length)
    num_xsec = vsp.GetNumXSec(vsp.GetXSecSurf(fid, 0))
    if num_xsec >= 4:
        vsp.SetParmVal(fid, "XLocPercent", "XSec_1", nose_length / length)
        vsp.SetParmVal(
            fid,
            "XLocPercent",
            f"XSec_{num_xsec - 2}",
            max(nose_length / length + 0.05, 1.0 - tail_length / length),
        )
    vsp.Update()


@dataclass(frozen=True)
class TailTemplateSpec:
    """Planform and fuselage-relative placement read from an OpenVSP tail surface."""

    aspect_ratio: float
    taper_ratio: float
    sweep_half_chord_deg: float
    rel_thickness: float
    x_d_over_l: float
    z_pos: float
    te_offset: float


@dataclass(frozen=True)
class EmpennageTemplateSpec:
    """Template fuselage length and HTP/VTP specifications from ``.vsp3``."""

    fuselage_length: float
    htp: TailTemplateSpec
    vtp: TailTemplateSpec


def _read_tail_spec(vsp: Any, geom_name: str, fuse_len: float) -> TailTemplateSpec:
    """Extracts trapezoid planform, thickness, z-position, and root-TE offset from a tail geom."""
    gid = _find_geom_by_name(vsp, geom_name)
    ar = vsp.GetParmVal(gid, "TotalAR", "WingGeom")
    half_span = vsp.GetParmVal(gid, "Span", "XSec_1")
    c_root = vsp.GetParmVal(gid, "Root_Chord", "XSec_1")
    c_tip = vsp.GetParmVal(gid, "Tip_Chord", "XSec_1")
    taper = c_tip / c_root
    sweep_deg = vsp.GetParmVal(gid, "Sweep", "XSec_1")
    sweep_loc = vsp.GetParmVal(gid, "Sweep_Location", "XSec_1")
    x_le = vsp.GetParmVal(gid, "X_Rel_Location", "XForm")
    z_pos = vsp.GetParmVal(gid, "Z_Rel_Location", "XForm")

    surf = vsp.GetXSecSurf(gid, 0)
    xs_root = vsp.GetXSec(surf, 0)
    tc_pid = vsp.GetXSecParm(xs_root, "ThickChord")
    rel_thickness = vsp.GetParmVal(tc_pid) if tc_pid else 0.12
    pts = vsp.GetAirfoilCoordinates(gid, 0.5)
    x_d_over_l = max(pts, key=lambda p: abs(p.y())).x() if pts else 0.30

    tan_le = math.tan(math.radians(sweep_deg)) - sweep_loc * (c_root - c_tip) / half_span
    tan_50 = tan_le - (c_root - c_tip) / (2.0 * half_span)
    sweep_50_deg = math.degrees(math.atan(tan_50))
    return TailTemplateSpec(
        aspect_ratio=ar,
        taper_ratio=taper,
        sweep_half_chord_deg=sweep_50_deg,
        rel_thickness=rel_thickness,
        x_d_over_l=x_d_over_l,
        z_pos=z_pos,
        te_offset=fuse_len - (x_le + c_root),
    )


@lru_cache(maxsize=8)
def _read_empennage_template_cached(
    resolved_tpl_str: str,
    vsp_dir_str: str,
) -> EmpennageTemplateSpec:
    global _ACTIVE_STATE
    vsp = load_openvsp(Path(vsp_dir_str) if vsp_dir_str else OPENVSP_DIR)
    _ACTIVE_STATE = None
    vsp.ClearVSPModel()
    vsp.ReadVSPFile(resolved_tpl_str)
    fid = _find_geom_by_name(vsp, "Fuselage")
    fuse_len = vsp.GetParmVal(fid, "Length", "Design")
    return EmpennageTemplateSpec(
        fuselage_length=fuse_len,
        htp=_read_tail_spec(vsp, "HTP", fuse_len),
        vtp=_read_tail_spec(vsp, "VTP", fuse_len),
    )


def read_empennage_template_spec(
    template_path: Path,
    vsp_dir: Path | None = None,
) -> EmpennageTemplateSpec:
    """Reads and caches HTP/VTP planform and fuselage-rear placement from a ``.vsp3`` template."""
    resolved = template_path.expanduser().resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"OpenVSP aircraft template not found: '{resolved}'.")
    return _read_empennage_template_cached(str(resolved), str(vsp_dir) if vsp_dir else "")


def export_full_stability_vsp3(
    ac: BatteryAircraft,
    output_path: Path = DEFAULT_STABILITY_VSP3,
    template_path: Path | None = None,
) -> Path:
    """Loads ``wing.vspTemplate`` and scales Wing, Fuselage, HTP, and VTP to ``ac``."""
    global _ACTIVE_STATE
    resolved_tpl = (
        template_path.expanduser().resolve()
        if template_path is not None
        else ac.wing.openvsp_model._resolve_template_path()
    )
    if not resolved_tpl.is_file():
        raise FileNotFoundError(f"OpenVSP aircraft template not found: '{resolved_tpl}'.")

    # Evaluate wing/fuselage properties before resetting _ACTIVE_STATE, because
    # ac.wing.root_le_x triggers ac.wing.openvsp_model._ensure_built().
    root_le_x = ac.wing.root_le_x
    # TODO: Read wing vertical position (z_wing) from the OpenVSP template instead of hardcoding 0.45 * height.
    z_wing = 0.45 * ac.fuselage.height
    fuse_len = ac.fuselage.length.value
    nose_len = ac.design.fuselage.noseLength.si.value
    tail_len = ac.fuselage.tail_length.value
    emp = ac.empennage
    htp_area = emp.horizontal_tail_area.value
    htp_mac = emp.horizontal_tail_mac.value
    x_htp_ac = emp.x_htp_ac.value
    htp_spec = emp.htp_spec
    vtp_area = emp.vertical_tail_area.value
    vtp_mac = emp.vertical_tail_mac.value
    x_vtp_ac = emp.x_vtp_ac.value
    vtp_spec = emp.vtp_spec

    vsp = load_openvsp(ac.wing.openvsp_model.vsp_dir)
    _ACTIVE_STATE = None
    vsp.ClearVSPModel()
    vsp.ReadVSPFile(str(resolved_tpl))

    wid = _find_geom_by_name(vsp, "WingGeom")
    ac.wing.openvsp_model._scale_loaded_wing(vsp, wid, root_le_x=root_le_x)
    vsp.SetParmVal(wid, "Z_Rel_Location", "XForm", z_wing)
    vsp.Update()

    fid = _find_geom_by_name(vsp, "Fuselage")
    _scale_fuselage_geom(vsp, fid, length=fuse_len, nose_length=nose_len, tail_length=tail_len)

    _scale_tail_geom(
        vsp,
        _find_geom_by_name(vsp, "HTP"),
        area=htp_area,
        aspect_ratio=htp_spec.aspect_ratio,
        taper_ratio=htp_spec.taper_ratio,
        sweep_half_chord_deg=htp_spec.sweep_half_chord_deg,
        mac=htp_mac,
        x_ac=x_htp_ac,
        z_pos=htp_spec.z_pos,
        half_span_only=False,
    )
    _scale_tail_geom(
        vsp,
        _find_geom_by_name(vsp, "VTP"),
        area=vtp_area,
        aspect_ratio=vtp_spec.aspect_ratio,
        taper_ratio=vtp_spec.taper_ratio,
        sweep_half_chord_deg=vtp_spec.sweep_half_chord_deg,
        mac=vtp_mac,
        x_ac=x_vtp_ac,
        z_pos=vtp_spec.z_pos,
        half_span_only=True,
    )

    resolved = output_path.expanduser().resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    vsp.WriteVSPFile(str(resolved), vsp.SET_ALL)
    return resolved


if __name__ == "__main__":
    import subprocess

    from analysis.aircraft import BatteryAircraft
    from analysis.reference_aircraft import load_reference_aircraft
    from data import load_constraints, load_design_parameters

    constraints = load_constraints()
    design_params = load_design_parameters()
    ref_aircraft = load_reference_aircraft(design=design_params)

    aircraft = BatteryAircraft(constraints, design_params, ref_aircraft)

    aircraft.wing.export_openvsp()
    print_openvsp_summary(aircraft.wing)

    if "--gui" in sys.argv[1:]:
        vsp_exe = OPENVSP_DIR / "vsp.exe"
        if not vsp_exe.is_file():
            raise FileNotFoundError(
                f"Could not locate vsp.exe at '{vsp_exe}'. Check OPENVSP_DIR."
            )
        subprocess.Popen([str(vsp_exe), str(DEFAULT_VSP3_PATH.resolve())])
