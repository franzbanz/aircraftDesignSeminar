"""Dataclass definitions representing design_parameters.json."""

from dataclasses import dataclass

from data.unit_value import UnitValue


@dataclass(frozen=True)
class DesignInitialSizingParameters:
    """Initial sizing parameters (e.g. maximum take-off mass)."""

    maximumTakeOffMass: UnitValue
    zeroLiftDragCoefficient: UnitValue
    liftToDragRatioCruise: UnitValue
    maxTakeOffLiftCoefficient: UnitValue
    maxLandingLiftCoefficient: UnitValue


@dataclass(frozen=True)
class DesignAerodynamicParameters:
    """Whole-aircraft aerodynamic performance parameters."""

    liftToDragRatioCruise: UnitValue | str | None
    oswaldFactor: UnitValue
    takeOffClimbDragIncrement: UnitValue
    takeOffClimbOswaldDelta: UnitValue


@dataclass(frozen=True)
class DesignWingParameters:
    """Wing geometry, high-lift, and mass assumptions."""

    maxTakeOffLiftCoefficient: UnitValue | None
    maxLandingLiftCoefficient: UnitValue | None
    aspectRatio: UnitValue
    wingMassPenaltyFactor: UnitValue
    batteryWingMassFraction: UnitValue
    batterySpanwisePosition: UnitValue
    technologyFactor: UnitValue
    leadingEdgeMeanAerodynamicChordPosition: UnitValue
    batteryLeadingEdgeOffset: UnitValue
    vspTemplate: str


@dataclass(frozen=True)
class DesignEmpennageParameters:
    """Empennage sizing parameters."""

    massMethod: str
    horizontalVolumeCoefficient: UnitValue | str
    verticalVolumeCoefficient: UnitValue | str
    technologyFactor: UnitValue
    horizontalTailAspectRatio: UnitValue
    verticalTailAspectRatio: UnitValue
    horizontalTailSweepHalfChord: UnitValue
    verticalTailSweepHalfChord: UnitValue
    horizontalTailRelThickness: UnitValue
    verticalTailRelThickness: UnitValue
    horizontalTailTaperRatio: UnitValue
    verticalTailTaperRatio: UnitValue
    horizontalTailLeverArm: UnitValue
    verticalTailLeverArm: UnitValue


@dataclass(frozen=True)
class DesignPropulsionParameters:
    """Propulsion and engine parameters."""

    engineTakeOffPower: UnitValue
    engineMaxContinousPower: UnitValue
    engineMass: UnitValue
    numberOfEngines: UnitValue
    etaPropTakeOff: UnitValue
    etaPropClimb: UnitValue
    etaPropCruise: UnitValue
    etaElectric: UnitValue
    engineLeadingEdgeOffset: UnitValue
    pylonLeadingEdgeOffset: UnitValue
    pylonsTechnologyFactor: UnitValue
    engineSpanwisePosition: UnitValue


@dataclass(frozen=True)
class DesignFuselageParameters:
    """Fuselage geometric dimension and cabin layout parameters."""

    cabinLayout: str
    seatPitch: UnitValue
    seatWidth: UnitValue
    aisleWidth: UnitValue
    wallClearance: UnitValue
    wallThickness: UnitValue
    aisleHeadroom: UnitValue
    floorStructuralDepth: UnitValue
    noseLength: UnitValue
    frontClearance: UnitValue
    minBaggageLength: UnitValue
    usableBaggageFactor: UnitValue
    underfloorBaggageHeight: UnitValue
    forwardBaggageVolume: UnitValue
    forwardBaggagePosition: UnitValue
    crewPosition: UnitValue
    wettedArea: UnitValue | None
    fuselageMassPenaltyFactor: UnitValue
    technologyFactor: UnitValue


@dataclass(frozen=True)
class DesignMissionParameters:
    """Mission distance and cruise profile parameters."""

    range: UnitValue
    cruiseSpeedTAS: UnitValue
    cruiseAltitude: UnitValue
    numberOfPassengers: UnitValue
    passengerMass: UnitValue
    structuralPassengerMass: UnitValue


@dataclass(frozen=True)
class DesignAssumptionsParameters:
    """Structural design assumptions."""

    limitLoad: UnitValue


@dataclass(frozen=True)
class DesignLandingGearParameters:
    """Landing gear longitudinal CG station parameters."""

    noseGearPosition: UnitValue
    mainGearPosition: UnitValue
    technologyFactor: UnitValue


@dataclass(frozen=True)
class DesignFlapSettingParameters:
    """High-lift flap correction factors (k1, k2, k3) for a flap configuration."""

    k1: UnitValue
    k2: UnitValue
    k3: UnitValue


@dataclass(frozen=True)
class DesignHighLiftParameters:
    """High-lift C_A,max buildup parameters [Strohmayer - Flugzeugentwurf 2]."""

    cleanWingClMax: UnitValue
    flapSpanEnd: UnitValue
    deltaCaMaxBasis: UnitValue
    takeOff: DesignFlapSettingParameters
    landing: DesignFlapSettingParameters


@dataclass(frozen=True)
class DesignDirectionalStabilityParameters:
    """Directional static stability and OEI yaw-control VTP sizing parameters."""

    minDirectionalStability: UnitValue | str
    propellerDirectionalShift: UnitValue
    verticalTailEfficiency: UnitValue
    verticalTailMaxSideForceCoefficient: UnitValue
    oeiDragFactor: UnitValue
    vmcStallSpeedFactor: UnitValue


@dataclass(frozen=True)
class DesignStabilityParameters:
    """Stability and control parameter groups."""

    directional: DesignDirectionalStabilityParameters


@dataclass(frozen=True)
class DesignParameters:
    """Top-level container for all battery-powered aircraft design parameters."""

    initialSizing: DesignInitialSizingParameters
    aerodynamics: DesignAerodynamicParameters
    wing: DesignWingParameters
    empennage: DesignEmpennageParameters
    propulsion: DesignPropulsionParameters
    fuselage: DesignFuselageParameters
    landingGear: DesignLandingGearParameters
    mission: DesignMissionParameters
    assumptions: DesignAssumptionsParameters
    highLift: DesignHighLiftParameters
    stability: DesignStabilityParameters
