"""Aerodynamic and geometric formulas for preliminary aircraft design."""

import math

from data import SiValue


def calc_multi_trapezoid_le_positions(
    stations: list[tuple[SiValue, SiValue]],
    section_sweeps_deg: tuple[float, ...],
    section_sweep_locations: tuple[float, ...],
) -> list[SiValue]:
    """Calculates root-relative leading-edge longitudinal offsets at each wing station [m].

    Args:
        stations: Ordered list of (spanwise_y, chord) stations from centerline to tip [m].
        section_sweeps_deg: Sweep angle per wing segment [deg].
        section_sweep_locations: Chord fraction per segment along which ``section_sweeps_deg`` is measured [-].

    Returns:
        Leading-edge longitudinal offsets relative to the wing root [m].
    """
    le_offsets = [SiValue(0.0, "m")]
    for idx, ((y0, c0), (y1, c1)) in enumerate(zip(stations, stations[1:])):
        dy = y1 - y0
        if dy <= 0.0:
            le_offsets.append(le_offsets[-1])
            continue
        tan_sweep = math.tan(math.radians(section_sweeps_deg[idx]))
        dx_le = dy * tan_sweep - section_sweep_locations[idx] * (c1 - c0)
        le_offsets.append(SiValue(le_offsets[-1] + dx_le, "m"))
    return le_offsets


def calc_multi_trapezoid_root_le_x(
    stations: list[tuple[SiValue, SiValue]],
    x_lemac: SiValue,
    section_sweeps_deg: tuple[float, ...],
    section_sweep_locations: tuple[float, ...],
) -> SiValue:
    """Calculates root leading-edge longitudinal position from LEMAC and segment sweeps [m].

    Args:
        stations: Ordered list of (spanwise_y, chord) stations from centerline to tip [m].
        x_lemac: Leading edge of the Mean Aerodynamic Chord (LEMAC) [m].
        section_sweeps_deg: Sweep angle per wing segment [deg].
        section_sweep_locations: Chord fraction per segment along which ``section_sweeps_deg`` is measured [-].

    Returns:
        Longitudinal station of the wing root leading edge [m].
    """
    le_offsets = calc_multi_trapezoid_le_positions(
        stations, section_sweeps_deg, section_sweep_locations
    )
    half_area = 0.0
    le_moment = 0.0
    for idx, ((y0, c0), (y1, c1)) in enumerate(zip(stations, stations[1:])):
        dy = y1 - y0
        if dy <= 0.0:
            continue
        x0 = le_offsets[idx]
        x1 = le_offsets[idx + 1]
        half_area += 0.5 * (c0 + c1) * dy
        le_moment += (dy / 6.0) * (x0 * (2.0 * c0 + c1) + x1 * (c0 + 2.0 * c1))
    dx_le_mac = le_moment / half_area
    return SiValue(x_lemac - dx_le_mac, "m")


def calc_segment_sweep_deg(
    dy: float,
    c0: float,
    c1: float,
    sweep_deg: float,
    from_chord_fraction: float,
    to_chord_fraction: float,
) -> float:
    """Converts a wing segment sweep angle between two chord fractions [deg]."""
    tan_target = math.tan(math.radians(sweep_deg)) + (
        to_chord_fraction - from_chord_fraction
    ) * (c1 - c0) / dy
    return math.degrees(math.atan(tan_target))


def calc_wing_segments_geometry(
    stations: list[tuple[SiValue, SiValue]],
    section_sweeps_deg: tuple[float, ...],
    section_sweep_locations: tuple[float, ...],
) -> list[tuple[float, float, float]]:
    """Returns (half_wing_area, sweep_25_deg, sweep_50_deg) for each active wing segment."""
    segments: list[tuple[float, float, float]] = []
    for idx, ((y0, c0), (y1, c1)) in enumerate(zip(stations, stations[1:])):
        dy = y1 - y0
        if dy <= 0.0:
            continue
        seg_area = 0.5 * (c0 + c1) * dy
        sweep_25 = calc_segment_sweep_deg(
            dy, c0, c1, section_sweeps_deg[idx], section_sweep_locations[idx], 0.25
        )
        sweep_50 = calc_segment_sweep_deg(
            dy, c0, c1, section_sweeps_deg[idx], section_sweep_locations[idx], 0.50
        )
        segments.append((seg_area, sweep_25, sweep_50))
    return segments


def calc_effective_taper_ratio(stations: list[tuple[SiValue, SiValue]]) -> float:
    """Calculates overall taper ratio c_tip / c_root from spanwise stations [-]."""
    return stations[-1][1] / stations[0][1]


def calc_effective_half_chord_sweep(
    stations: list[tuple[SiValue, SiValue]],
    section_sweeps_deg: tuple[float, ...],
    section_sweep_locations: tuple[float, ...],
) -> float:
    """Calculates area-weighted effective half-chord sweep angle across segments [deg].

    Args:
        stations: Ordered list of (spanwise_y, chord) stations from centerline to tip [m].
        section_sweeps_deg: Sweep angle per wing segment [deg].
        section_sweep_locations: Chord fraction per segment along which ``section_sweeps_deg`` is measured [-].

    Returns:
        Effective half-chord sweep angle [deg].
    """
    segments = calc_wing_segments_geometry(
        stations, section_sweeps_deg, section_sweep_locations
    )
    half_area = sum(seg_area for seg_area, _, _ in segments)
    weighted_tan_50 = sum(
        seg_area * math.tan(math.radians(sweep_50))
        for seg_area, _, sweep_50 in segments
    )
    return math.degrees(math.atan(weighted_tan_50 / half_area))


def calc_horizontal_tail_volume_coefficient(
    s_htp: SiValue,
    r_h: SiValue,
    wing_area: SiValue,
    c_mu: SiValue,
) -> float:
    """Calculates horizontal tail volume coefficient c_HT = (S_HTP * r_H) / (S_W * c_mu) [-].

    Args:
        s_htp: Horizontal tailplane area S_HTP [m^2].
        r_h: Horizontal tail lever arm r_H [m].
        wing_area: Wing reference area S_W [m^2].
        c_mu: Mean aerodynamic chord c_mu [m].

    Returns:
        Horizontal tail volume coefficient c_HT [-].
    """
    return (s_htp * r_h) / (wing_area * c_mu)


def calc_vertical_tail_volume_coefficient(
    s_vtp: SiValue,
    r_v: SiValue,
    wing_area: SiValue,
    wingspan: SiValue,
) -> float:
    """Calculates vertical tail volume coefficient c_VT = (S_VTP * r_V) / (S_W * b_W) [-].

    Args:
        s_vtp: Vertical tailplane area S_VTP [m^2].
        r_v: Vertical tail lever arm r_V [m].
        wing_area: Wing reference area S_W [m^2].
        wingspan: Wingspan b_W [m].

    Returns:
        Vertical tail volume coefficient c_VT [-].
    """
    return (s_vtp * r_v) / (wing_area * wingspan)


def calc_horizontal_tail_area(
    c_ht: float,
    r_h: SiValue,
    wing_area: SiValue,
    c_mu: SiValue,
) -> SiValue:
    """Calculates horizontal tailplane area S_HTP = c_HT * S_W * c_mu / r_H [m^2].

    Args:
        c_ht: Horizontal tail volume coefficient c_HT [-].
        r_h: Horizontal tail lever arm r_H [m].
        wing_area: Wing reference area S_W [m^2].
        c_mu: Mean aerodynamic chord c_mu [m].

    Returns:
        Horizontal tailplane area S_HTP [m^2].
    """
    return SiValue(c_ht * wing_area * c_mu / r_h, "m^2")


def calc_vertical_tail_area(
    c_vt: float,
    r_v: SiValue,
    wing_area: SiValue,
    wingspan: SiValue,
) -> SiValue:
    """Calculates vertical tailplane area S_VTP = c_VT * S_W * b_W / r_V [m^2].

    Args:
        c_vt: Vertical tail volume coefficient c_VT [-].
        r_v: Vertical tail lever arm r_V [m].
        wing_area: Wing reference area S_W [m^2].
        wingspan: Wingspan b_W [m].

    Returns:
        Vertical tailplane area S_VTP [m^2].
    """
    return SiValue(c_vt * wing_area * wingspan / r_v, "m^2")


def calc_exposed_wing_area(
    wing_area: SiValue,
    fuselage_width: SiValue,
    root_chord: SiValue,
) -> SiValue:
    """Calculates exposed wing planform area outside the fuselage S_exp = S_W - b_f * c_root [m^2].

    Assumes a constant-chord center section across the fuselage width
    [Strohmayer - Flugzeugentwurf 2 | p. 77] / [Raymer (2018) | Section 7.2, p. 180].

    Args:
        wing_area: Total wing reference area S_W [m^2].
        fuselage_width: Fuselage width b_f [m].
        root_chord: Wing root chord c_root [m].

    Returns:
        Exposed wing planform area S_exp [m^2].
    """
    return SiValue(max(0.0, wing_area - fuselage_width * root_chord), "m^2")


def calc_flapped_wing_area(
    stations: list[tuple[SiValue, SiValue]],
    y_start: SiValue,
    y_end: SiValue,
) -> SiValue:
    """Calculates total flapped wing planform area S_W_k between span stations [m^2].

    Integrates piecewise-linear chord c(y) across both half-wings between ``y_start``
    and ``y_end`` [Raymer (2018) | Fig. 12.21, p. 416] / [Strohmayer - Flugzeugentwurf 2 | p. 38].
    """
    if y_start < 0.0:
        raise ValueError(f"y_start must be non-negative (got {y_start})")
    if y_end <= y_start:
        raise ValueError(f"y_end ({y_end}) must exceed y_start ({y_start})")

    half_area = 0.0
    for (y0, c0), (y1, c1) in zip(stations, stations[1:]):
        dy = y1 - y0
        if dy <= 0.0:
            continue
        seg_a = max(y0, y_start)
        seg_b = min(y1, y_end)
        if seg_b <= seg_a:
            continue
        chord_a = c0 + (c1 - c0) * ((seg_a - y0) / dy)
        chord_b = c0 + (c1 - c0) * ((seg_b - y0) / dy)
        half_area += 0.5 * (chord_a + chord_b) * (seg_b - seg_a)
    return SiValue(2.0 * half_area, "m^2")


def calc_aspect_ratio(wingspan: SiValue, wing_area: SiValue) -> float:
    """Calculates aspect ratio A = b_W^2 / S_W [-].

    Args:
        wingspan: Wingspan b_W [m].
        wing_area: Wing reference area S_W [m^2].

    Returns:
        Aspect ratio A [-].
    """
    return wingspan**2 / wing_area


def calc_wingspan(s_ref: SiValue, ar: float) -> SiValue:
    """Calculates wingspan b = sqrt(S_ref * AR) [m].

    Args:
        s_ref: Wing reference area [m^2].
        ar: Aspect ratio [-].

    Returns:
        Wingspan b_W [m].
    """
    return SiValue((s_ref * ar) ** 0.5, "m")


def calc_trapezoid_mac(
    area: SiValue,
    aspect_ratio: float,
    taper_ratio: float = 1.0,
) -> SiValue:
    """Calculates mean aerodynamic chord (MAC) of a single trapezoidal lifting surface [m].

    For a single trapezoid with root chord c_r, tip chord c_t = lambda * c_r, and
    mean geometric chord S / b = sqrt(S / AR) = c_r * (1 + lambda) / 2:
    c_MAC = (2 / 3) * c_r * (1 + lambda + lambda^2) / (1 + lambda)
          = (4 / 3) * sqrt(S / AR) * (1 + lambda + lambda^2) / (1 + lambda)^2

    Args:
        area: Planform area S [m^2].
        aspect_ratio: Aspect ratio AR [-].
        taper_ratio: Taper ratio lambda = c_tip / c_root [-]. Defaults to 1.0.

    Returns:
        Mean aerodynamic chord c_MAC [m].
    """
    if not 0.0 <= taper_ratio <= 1.0:
        msg = f"taper_ratio must be in [0, 1], got {taper_ratio}"
        raise ValueError(msg)
    mean_geom_chord = math.sqrt(area / aspect_ratio)
    mac = (
        (4.0 / 3.0)
        * mean_geom_chord
        * (1.0 + taper_ratio + taper_ratio**2)
        / (1.0 + taper_ratio) ** 2
    )
    return SiValue(mac, "m")


def calc_fuselage_wetted_area(
    perimeter: SiValue,
    length: SiValue,
    slenderness_ratio: float,
) -> SiValue:
    """Calculates fuselage wetted surface area [Torenbeek - Synthesis of Subsonic Airplane Design | p. 447, Eq. (B-6)] [m^2].

    Uses Torenbeek's quick method for bodies with cylindrical mid-sections
    (valid for slenderness_ratio >= 4.5), substituting the cross-sectional
    perimeter for pi * D_f.

    Args:
        perimeter: Cross-sectional perimeter (e.g. rounded rectangle or pi * D_equiv) [m].
        length: Total fuselage length l_f [m].
        slenderness_ratio: Fuselage fineness / slenderness ratio l_f / d_equiv [-].

    Returns:
        Fuselage wetted surface area S_wet [m^2].
    """
    return SiValue(
        perimeter
        * length
        * ((1.0 - 2.0 / slenderness_ratio) ** (2.0 / 3.0))
        * (1.0 + 1.0 / (slenderness_ratio**2)),
        "m^2",
    )
