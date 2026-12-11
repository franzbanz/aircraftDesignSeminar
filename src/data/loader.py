"""JSON loaders for target aircraft design constraints, parameters, and reference aircraft data.

Provides ``load_constraints``, ``load_design_parameters``, and ``load_reference_aircraft`` to read
``constraints.json``, ``design_parameters.json``, and ``reference_aircraft.json`` into typed dataclasses.
"""

import dataclasses
import inspect
import json
import re
import warnings
from pathlib import Path
from typing import Any, TypeVar, cast

from data.constraints import (
    BatteryConstraints,
    Constraints,
    Cs23Constraints,
    MissionConstraints,
    PayloadConstraints,
    PerformanceConstraints,
    StabilityConstraints,
)
from data.design_parameters import (
    DesignAerodynamicParameters,
    DesignAssumptionsParameters,
    DesignEmpennageParameters,
    DesignFlapSettingParameters,
    DesignFuselageParameters,
    DesignHighLiftParameters,
    DesignInitialSizingParameters,
    DesignLandingGearParameters,
    DesignMissionParameters,
    DesignParameters,
    DesignPropulsionParameters,
    DesignWingParameters,
)
from data.reference_aircraft import (
    ReferenceAerodynamicParameters,
    ReferenceAircraftData,
    ReferenceAssumptionsParameters,
    ReferenceDimensionsParameters,
    ReferenceFuelParameters,
    ReferenceMassParameters,
    ReferenceMissionParameters,
    ReferencePropulsionParameters,
)
from data.unit_value import UnitValue

T = TypeVar("T")

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def _parameter_group(raw_group: dict[str, Any]) -> dict[str, Any]:
    """Converts a JSON dictionary of ``[value, unit]`` pairs into ``UnitValue`` objects."""
    return {
        key: UnitValue(val[0], val[1])
        if isinstance(val, list) and len(val) == 2
        else val
        for key, val in raw_group.items()
    }


def _sync_dataclass_fields_in_source(cls: type, json_keys: list[str]) -> bool:
    """Updates the field declarations of ``cls`` in its Python source file.

    Preserves class docstrings, existing field type annotations, and any methods.

    Args:
        cls: Dataclass type whose source definition should be updated.
        json_keys: Ordered list of field names from the JSON section.

    Returns:
        ``True`` if the source file was modified, ``False`` otherwise.
    """
    source_file = inspect.getsourcefile(cls)
    if not source_file or not json_keys:
        return False

    path = Path(source_file)
    content = path.read_text(encoding="utf-8")
    newline = "\r\n" if "\r\n" in content else "\n"
    lines = content.splitlines(keepends=True)

    class_header = f"class {cls.__name__}:"
    start_idx = next((i for i, ln in enumerate(lines) if ln.startswith(class_header)), None)
    if start_idx is None:
        return False

    idx = start_idx + 1
    while idx < len(lines) and not lines[idx].strip():
        idx += 1
    if idx < len(lines) and lines[idx].lstrip().startswith('"""'):
        if lines[idx].count('"""') >= 2 and len(lines[idx].strip()) > 3:
            idx += 1
        else:
            idx += 1
            while idx < len(lines) and '"""' not in lines[idx]:
                idx += 1
            if idx < len(lines):
                idx += 1
    while idx < len(lines) and not lines[idx].strip():
        idx += 1

    fields_start = idx
    existing_lines: dict[str, str] = {}
    field_re = re.compile(r"^    (\w+):\s*.+$")
    while idx < len(lines):
        stripped = lines[idx].rstrip("\r\n")
        if not stripped:
            idx += 1
            continue
        if stripped.startswith("    @") or stripped.startswith("    def ") or not stripped.startswith("    "):
            break
        match = field_re.match(stripped)
        if not match:
            break
        existing_lines[match.group(1)] = lines[idx]
        idx += 1
    fields_end = idx
    while fields_end > fields_start and not lines[fields_end - 1].strip():
        fields_end -= 1

    if not existing_lines:
        return False

    new_fields = [
        existing_lines.get(key, f"    {key}: UnitValue{newline}") for key in json_keys
    ]
    if new_fields == lines[fields_start:fields_end]:
        return False

    updated = "".join([*lines[:fields_start], *new_fields, *lines[fields_end:]])
    path.write_text(updated, encoding="utf-8")
    return True


def instantiate_dataclass_with_extra_warning(
    cls: type[T], data: dict[str, UnitValue]
) -> T:
    """Instantiates a frozen dataclass and auto-syncs its source definition if JSON keys changed.

    If the JSON keys differ from the fields declared on ``cls`` (fields added, removed,
    or reordered), the dataclass definition in the Python source file is automatically
    updated for IDE autocompletion, a ``UserWarning`` is emitted, and all JSON attributes
    are attached dynamically so the current run succeeds without a restart.

    Args:
        cls: Target dataclass type.
        data: Dictionary of parsed ``UnitValue`` instances.

    Returns:
        Instantiated dataclass of type ``cls``.
    """
    declared_fields = [f.name for f in dataclasses.fields(cast(Any, cls))]
    json_keys = list(data.keys())

    if declared_fields != json_keys:
        added = [k for k in json_keys if k not in declared_fields]
        removed = [k for k in declared_fields if k not in json_keys]
        synced = _sync_dataclass_fields_in_source(cls, json_keys)
        sync_note = (
            "Python dataclass source file updated automatically."
            if synced
            else "Attached dynamically."
        )
        warnings.warn(
            f"{cls.__name__}: JSON keys changed (added={added}, removed={removed}). {sync_note}",
            UserWarning,
            stacklevel=2,
        )

        instance = object.__new__(cls)
        for key, val in data.items():
            object.__setattr__(instance, key, val)
        return instance

    return cls(**data)


def _find_constraints_file() -> Path:
    """Resolves the path to ``config/constraints.json`` in the project root."""
    return _PROJECT_ROOT / "config" / "constraints.json"


def _find_design_parameters_file() -> Path:
    """Resolves the path to ``config/design_parameters.json`` in the project root."""
    return _PROJECT_ROOT / "config" / "design_parameters.json"


def _find_reference_file() -> Path:
    """Resolves the path to ``config/reference_aircraft.json`` in the project root."""
    return _PROJECT_ROOT / "config" / "reference_aircraft.json"


def _load_json_with_comments(file_path: Path) -> dict:
    """Loads a JSON file, stripping single-line (//) and block (/* ... */) comments."""
    content = file_path.read_text(encoding="utf-8")
    pattern = re.compile(r'("(?:\\.|[^"\\])*")|(/\*[\s\S]*?\*/)|(//[^\r\n]*)')
    cleaned = pattern.sub(lambda m: m.group(1) if m.group(1) else "", content)
    cleaned = re.sub(r",\s*([\]}])", r"\1", cleaned)
    return json.loads(cleaned)


def load_constraints(path: Path | str | None = None) -> Constraints:
    """Loads target aircraft design constraints from ``constraints.json``.

    Args:
        path: Optional explicit path to ``constraints.json``.

    Returns:
        Populated ``Constraints`` dataclass instance.
    """
    file_path = Path(path) if path else _find_constraints_file()
    data = _load_json_with_comments(file_path)

    return Constraints(
        payload=instantiate_dataclass_with_extra_warning(
            PayloadConstraints, _parameter_group(data["payload"])
        ),
        mission=instantiate_dataclass_with_extra_warning(
            MissionConstraints, _parameter_group(data["mission"])
        ),
        performance=instantiate_dataclass_with_extra_warning(
            PerformanceConstraints, _parameter_group(data["performance"])
        ),
        battery=instantiate_dataclass_with_extra_warning(
            BatteryConstraints, _parameter_group(data["battery"])
        ),
        cs23=instantiate_dataclass_with_extra_warning(
            Cs23Constraints, _parameter_group(data["cs23"])
        ),
        stability=instantiate_dataclass_with_extra_warning(
            StabilityConstraints, _parameter_group(data["stability"])
        ),
    )


def load_design_parameters(path: Path | str | None = None) -> DesignParameters:
    """Loads target aircraft design parameters from ``design_parameters.json``.

    Args:
        path: Optional explicit path to ``design_parameters.json``.

    Returns:
        Populated ``DesignParameters`` dataclass instance.
    """
    file_path = Path(path) if path else _find_design_parameters_file()
    data = _load_json_with_comments(file_path)

    high_lift_raw = _parameter_group(data["highLift"])
    high_lift_raw["takeOff"] = instantiate_dataclass_with_extra_warning(
        DesignFlapSettingParameters, _parameter_group(high_lift_raw["takeOff"])
    )
    high_lift_raw["landing"] = instantiate_dataclass_with_extra_warning(
        DesignFlapSettingParameters, _parameter_group(high_lift_raw["landing"])
    )

    return DesignParameters(
        initialSizing=instantiate_dataclass_with_extra_warning(
            DesignInitialSizingParameters, _parameter_group(data["initialSizing"])
        ),
        aerodynamics=instantiate_dataclass_with_extra_warning(
            DesignAerodynamicParameters, _parameter_group(data["aerodynamics"])
        ),
        wing=instantiate_dataclass_with_extra_warning(
            DesignWingParameters, _parameter_group(data["wing"])
        ),
        empennage=instantiate_dataclass_with_extra_warning(
            DesignEmpennageParameters, _parameter_group(data["empennage"])
        ),
        propulsion=instantiate_dataclass_with_extra_warning(
            DesignPropulsionParameters, _parameter_group(data["propulsion"])
        ),
        fuselage=instantiate_dataclass_with_extra_warning(
            DesignFuselageParameters, _parameter_group(data["fuselage"])
        ),
        landingGear=instantiate_dataclass_with_extra_warning(
            DesignLandingGearParameters, _parameter_group(data["landingGear"])
        ),
        mission=instantiate_dataclass_with_extra_warning(
            DesignMissionParameters, _parameter_group(data["mission"])
        ),
        assumptions=instantiate_dataclass_with_extra_warning(
            DesignAssumptionsParameters, _parameter_group(data["assumptions"])
        ),
        highLift=instantiate_dataclass_with_extra_warning(
            DesignHighLiftParameters, high_lift_raw
        ),
    )


def load_reference_aircraft_data(
    path: Path | str | None = None,
) -> ReferenceAircraftData:
    """Loads reference aircraft parameters from JSON into a typed ``ReferenceAircraftData`` dataclass.

    Args:
        path: Optional explicit path to the reference aircraft JSON file.

    Returns:
        Populated ``ReferenceAircraftData`` instance.
    """
    file_path = Path(path) if path else _find_reference_file()
    data = _load_json_with_comments(file_path)

    mass = instantiate_dataclass_with_extra_warning(
        ReferenceMassParameters, _parameter_group(data["mass"])
    )
    dimensions = instantiate_dataclass_with_extra_warning(
        ReferenceDimensionsParameters, _parameter_group(data["dimensions"])
    )
    mission = instantiate_dataclass_with_extra_warning(
        ReferenceMissionParameters, _parameter_group(data["mission"])
    )
    assumptions = instantiate_dataclass_with_extra_warning(
        ReferenceAssumptionsParameters, _parameter_group(data["assumptions"])
    )
    aerodynamics = instantiate_dataclass_with_extra_warning(
        ReferenceAerodynamicParameters, _parameter_group(data["aerodynamics"])
    )
    propulsion = instantiate_dataclass_with_extra_warning(
        ReferencePropulsionParameters, _parameter_group(data["propulsion"])
    )
    fuel = instantiate_dataclass_with_extra_warning(
        ReferenceFuelParameters, _parameter_group(data["fuel"])
    )

    return ReferenceAircraftData(
        mass=mass,
        dimensions=dimensions,
        mission=mission,
        assumptions=assumptions,
        aerodynamics=aerodynamics,
        propulsion=propulsion,
        fuel=fuel,
    )
