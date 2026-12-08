import math


def getSkinFrictionCoefficient(reynoldsNumber, machNumber):
    """Raymer turbulent flat-plate skin-friction correlation."""
    if reynoldsNumber <= 0:
        raise ValueError("Reynolds number must be positive.")

    cf = 0.455 / (math.log10(reynoldsNumber) ** 2.58)

    # Compressibility correction used in the original calculation.
    if machNumber > 0.3:
        cf /= (1.0 + 0.144 * machNumber ** 2) ** 0.65

    return cf


def getFuselageFormFactor(finenessRatio):
    """Raymer Eq. (12.31): fuselage / smooth canopy form factor."""
    if finenessRatio <= 0:
        raise ValueError("Fuselage fineness ratio must be positive.")
    return 0.9 + 5.0 / finenessRatio ** 1.5 + finenessRatio / 400.0


def getNacelleFormFactor(length, maxCrossSectionArea):
    """Raymer Eqs. (12.32)-(12.33): nacelle form factor."""
    if length <= 0 or maxCrossSectionArea <= 0:
        raise ValueError("Nacelle length and cross-section area must be positive.")

    equivalentDiameter = math.sqrt(4.0 * maxCrossSectionArea / math.pi)
    finenessRatio = length / equivalentDiameter
    formFactor = 1.0 + 0.35 / finenessRatio

    return formFactor, equivalentDiameter, finenessRatio


def getWingTailPylonFormFactor(
    machNumber,
    thicknessRatio,
    maxThicknessPosition,
    maxThicknessLineSweepDeg,
):
    """Raymer Eq. (12.30): wing, tail, strut and pylon form factor."""
    values = [
        thicknessRatio,
        maxThicknessPosition,
        maxThicknessLineSweepDeg,
    ]
    if any(value is None for value in values):
        return None

    if thicknessRatio <= 0 or maxThicknessPosition <= 0:
        raise ValueError("Thickness ratio and max-thickness position must be positive.")
    if machNumber <= 0:
        raise ValueError("Mach number must be positive for Raymer Eq. (12.30).")

    sweep = math.radians(maxThicknessLineSweepDeg)
    cosineSweep = math.cos(sweep)
    if cosineSweep <= 0:
        raise ValueError("Maximum-thickness-line sweep must be between -90 and +90 degrees.")

    tc = thicknessRatio
    xOverC = maxThicknessPosition

    formFactor = (
        1.0
        + (0.6 / xOverC) * tc
        + 100.0 * tc ** 4
    ) * (
        1.34 * machNumber ** 0.18 * cosineSweep ** 0.28
    )

    return formFactor


def calculateComponentDrag(
    name,
    characteristicLength,
    wettedArea,
    formFactor,
    interferenceFactor,
    rho,
    flightSpeed,
    mu,
    machNumber,
    referenceArea,
    dynamicPressure,
):
    """Calculate one component's Raymer component-build-up drag."""
    missing = []

    if characteristicLength is None:
        missing.append("characteristic length")
    if wettedArea is None:
        missing.append("wetted area")
    if formFactor is None:
        missing.append("form factor")
    if interferenceFactor is None:
        missing.append("interference factor Q")

    if missing:
        return {
            "name": name,
            "calculated": False,
            "missing": missing,
            "reynoldsNumber": None,
            "skinFrictionCoefficient": None,
            "formFactor": formFactor,
            "interferenceFactor": interferenceFactor,
            "baseCoefficient": None,
            "interferenceIncrement": None,
            "totalCoefficient": None,
            "drag": None,
        }

    if characteristicLength <= 0 or wettedArea < 0 or referenceArea <= 0:
        raise ValueError(f"Invalid geometry for component: {name}")
    if interferenceFactor <= 0:
        raise ValueError(f"Interference factor Q for {name} must be positive.")

    reynoldsNumber = rho * flightSpeed * characteristicLength / mu
    cf = getSkinFrictionCoefficient(reynoldsNumber, machNumber)

    # Component drag without interference multiplier (Q = 1).
    baseCoefficient = cf * formFactor * wettedArea / referenceArea

    # The additional interference contribution is shown for information.
    # Do NOT add this separately to totalCoefficient: Q is already included.
    interferenceIncrement = baseCoefficient * (interferenceFactor - 1.0)

    # Raymer Eq. (12.24): full component contribution, including Q.
    totalCoefficient = baseCoefficient * interferenceFactor
    drag = totalCoefficient * dynamicPressure * referenceArea

    return {
        "name": name,
        "calculated": True,
        "missing": [],
        "reynoldsNumber": reynoldsNumber,
        "skinFrictionCoefficient": cf,
        "formFactor": formFactor,
        "interferenceFactor": interferenceFactor,
        "baseCoefficient": baseCoefficient,
        "interferenceIncrement": interferenceIncrement,
        "totalCoefficient": totalCoefficient,
        "drag": drag,
    }


def getTotalDrag():

    # ============================================================
    # 1. AIRCRAFT GEOMETRY AND DESIGN INPUTS
    # ============================================================

    # Wing reference area from the design sizing comment.
    wingArea = 54.15  # m^2
    referenceArea = wingArea

    # Wing aspect ratio from design_parameters.json.
    wingAspectRatio = 10.5
    wingSpan = math.sqrt(wingAspectRatio * wingArea)

    # First-order estimates until CAD values are available:
    # MAC is approximated by S/b; wetted area is approximated by 2*S.
    wingCharacteristicLength = wingArea / wingSpan
    wingWettedArea = 2.0 * wingArea

    # Fuselage geometry from reference_aircraft.json.
    # These are reference-aircraft geometry values, not a CAD extraction
    # of the new design.
    fuselageLength = 16.6  # m
    fuselageWidth = 1.7    # m
    fuselageHeight = 2.0   # m

    # CAD wetted-area override from design_parameters.json.
    fuselageWettedAreaCAD = 94.08  # m^2

    # Keep the original geometric approximation as a cross-check.
    fuselageAreaFactor = 4.0
    fuselageTopProjectedArea = fuselageLength * fuselageWidth
    fuselageSideProjectedArea = fuselageLength * fuselageHeight
    fuselageWettedAreaGeometric = (
        fuselageAreaFactor
        * (fuselageTopProjectedArea + fuselageSideProjectedArea)
        / 2.0
    )

    # Use the CAD wetted-area value for the calculation.
    useCadFuselageWettedArea = True
    if useCadFuselageWettedArea:
        fuselageWettedArea = fuselageWettedAreaCAD
    else:
        fuselageWettedArea = fuselageWettedAreaGeometric

    # Equivalent skin-friction parameter from design_parameters.json.
    equivalentDragParameter = 0.0045

    # Fuselage interference factor from design_parameters.json.
    fuselageInterferenceFactor = 1.0

    # ============================================================
    # 2. CRUISE CONDITIONS
    # ============================================================

    flightSpeed = 170.0 * 0.5144       # 170 kt -> m/s
    cruiseAltitude = 10000.0 * 0.3048  # 10,000 ft -> m

    # ============================================================
    # 3. ISA ATMOSPHERE
    # ============================================================

    seaLevelTemperature = 288.15       # K
    seaLevelPressure = 101325.0        # Pa
    gravity = 9.80665                  # m/s^2
    gasConstantAir = 287.05            # J/(kg K)
    temperatureLapseRate = 0.0065      # K/m
    gamma = 1.4

    muReference = 1.716e-5             # Pa s
    temperatureReference = 273.15      # K
    sutherlandConstant = 110.4         # K

    temperature = seaLevelTemperature - temperatureLapseRate * cruiseAltitude
    pressure = seaLevelPressure * (
        temperature / seaLevelTemperature
    ) ** (gravity / (gasConstantAir * temperatureLapseRate))
    rho = pressure / (gasConstantAir * temperature)

    mu = muReference * (temperature / temperatureReference) ** 1.5 * (
        (temperatureReference + sutherlandConstant)
        / (temperature + sutherlandConstant)
    )

    speedOfSound = math.sqrt(gamma * gasConstantAir * temperature)
    machNumber = flightSpeed / speedOfSound
    dynamicPressure = 0.5 * rho * flightSpeed ** 2

    # ============================================================
    # 4. FUSELAGE COMPONENT DRAG
    # ============================================================

    equivalentFuselageDiameter = math.sqrt(
        fuselageWidth * fuselageHeight
    )
    fuselageFinenessRatio = (
        fuselageLength / equivalentFuselageDiameter
    )

    # Raymer Eq. (12.31), replacing the earlier Strohmayer form factor.
    fuselageFormFactor = getFuselageFormFactor(
        fuselageFinenessRatio
    )

    fuselageResult = calculateComponentDrag(
        name="Fuselage",
        characteristicLength=fuselageLength,
        wettedArea=fuselageWettedArea,
        formFactor=fuselageFormFactor,
        interferenceFactor=fuselageInterferenceFactor,
        rho=rho,
        flightSpeed=flightSpeed,
        mu=mu,
        machNumber=machNumber,
        referenceArea=referenceArea,
        dynamicPressure=dynamicPressure,
    )

    # Raymer equivalent skin-friction method, retained as a cross-check.
    fuselageEquivalentCoefficient = (
        equivalentDragParameter * fuselageWettedArea / referenceArea
    )

    # ============================================================
    # 5. WING FORM FACTOR AND INTERFERENCE FACTOR
    # ============================================================

    # Reference-aircraft assumptions; replace with the new wing's airfoil
    # and planform data when available.
    wingThicknessRatio = 0.162
    wingMaxThicknessPosition = 0.30
    wingMaxThicknessLineSweepDeg = 0.0

    wingFormFactor = getWingTailPylonFormFactor(
        machNumber,
        wingThicknessRatio,
        wingMaxThicknessPosition,
        wingMaxThicknessLineSweepDeg,
    )

    # Q = 1.0 is appropriate for a high-wing, mid-wing or well-filleted
    # low-wing installation. Increase to roughly 1.1-1.4 for an unfilleted
    # low-wing arrangement, following Raymer Sec. 12.5.5.
    wingInterferenceFactor = 1.0

    # ============================================================
    # 6. HORIZONTAL AND VERTICAL TAIL INPUTS
    # ============================================================

    # Airfoil and sweep data from design_parameters.json.
    horizontalTailThicknessRatio = 0.12
    horizontalTailMaxThicknessPosition = 0.30
    horizontalTailMaxThicknessLineSweepDeg = 0.0

    verticalTailThicknessRatio = 0.12
    verticalTailMaxThicknessPosition = 0.30
    verticalTailMaxThicknessLineSweepDeg = 15.0

    # Raymer notes that hinged elevator/rudder surfaces can require about
    # a 10% form-factor increment. Set to 1.0 for an all-moving surface
    # or if the hinge-gap effect is already modelled elsewhere.
    tailControlSurfaceFormFactorMultiplier = 1.0

    horizontalTailFormFactor = getWingTailPylonFormFactor(
        machNumber,
        horizontalTailThicknessRatio,
        horizontalTailMaxThicknessPosition,
        horizontalTailMaxThicknessLineSweepDeg,
    ) * tailControlSurfaceFormFactorMultiplier

    verticalTailFormFactor = getWingTailPylonFormFactor(
        machNumber,
        verticalTailThicknessRatio,
        verticalTailMaxThicknessPosition,
        verticalTailMaxThicknessLineSweepDeg,
    ) * tailControlSurfaceFormFactorMultiplier

    # Raymer recommends approximately 4-5% for a conventional tail.
    horizontalTailInterferenceFactor = 1.05
    verticalTailInterferenceFactor = 1.05

    # Tail characteristic lengths and wetted areas are not provided for
    # the new design. Enter them from CAD when available.
    horizontalTailCharacteristicLength = 1.788  # mean aerodynamic chord [m]
    horizontalTailWettedArea = 27.26              # total wetted area [m^2]

    verticalTailCharacteristicLength = 2.229     # mean aerodynamic chord [m]
    verticalTailWettedArea = 6.848                # total wetted area [m^2]

    # ============================================================
    # 7. ENGINE NACELLE INPUTS AND FORM FACTOR
    # ============================================================

    # The nacelles are attached directly to the wing (no pylons).
    numberOfEngines = 2
    nacelleLength = 4.0                         # m, per nacelle
    nacelleMaxCrossSectionArea = 0.50           # m^2, per nacelle
    nacelleWettedAreaPerNacelle = 8.2           # m^2, per nacelle
    nacelleInterferenceFactor = 1.5

    nacelleWettedArea = (
        numberOfEngines * nacelleWettedAreaPerNacelle
    )

    nacelleFormFactor, nacelleEquivalentDiameter, nacelleFinenessRatio = (
        getNacelleFormFactor(
            nacelleLength,
            nacelleMaxCrossSectionArea,
        )
    )

    # ============================================================
    # 8. ALL FOUR INTERFERENCE COMPONENTS
    # ============================================================

    # Every remaining component is retained. The component's full drag
    # contribution is Cf * FF * Q * Swet / Sref.
    interferenceComponents = [
        {
            "name": "Wing",
            "length": wingCharacteristicLength,
            "wettedArea": wingWettedArea,
            "FF": wingFormFactor,
            "Q": wingInterferenceFactor,
        },
        {
            "name": "Horizontal tail",
            "length": horizontalTailCharacteristicLength,
            "wettedArea": horizontalTailWettedArea,
            "FF": horizontalTailFormFactor,
            "Q": horizontalTailInterferenceFactor,
        },
        {
            "name": "Vertical tail",
            "length": verticalTailCharacteristicLength,
            "wettedArea": verticalTailWettedArea,
            "FF": verticalTailFormFactor,
            "Q": verticalTailInterferenceFactor,
        },
        {
            "name": "Engine nacelles",
            "length": nacelleLength,
            "wettedArea": nacelleWettedArea,
            "FF": nacelleFormFactor,
            "Q": nacelleInterferenceFactor,
        },
    ]

    componentResults = []
    for component in interferenceComponents:
        result = calculateComponentDrag(
            name=component["name"],
            characteristicLength=component["length"],
            wettedArea=component["wettedArea"],
            formFactor=component["FF"],
            interferenceFactor=component["Q"],
            rho=rho,
            flightSpeed=flightSpeed,
            mu=mu,
            machNumber=machNumber,
            referenceArea=referenceArea,
            dynamicPressure=dynamicPressure,
        )
        componentResults.append(result)

    # ============================================================
    # 9. SUM COMPONENT BUILD-UP
    # ============================================================

    calculatedComponentResults = [
        result for result in componentResults if result["calculated"]
    ]

    missingComponents = [
        result for result in componentResults if not result["calculated"]
    ]

    # Fuselage plus all available wing/tail/nacelle contributions.
    componentBuildUpCoefficient = (
        fuselageResult["totalCoefficient"]
        + sum(
            result["totalCoefficient"]
            for result in calculatedComponentResults
        )
    )

    # This is the interference increment embedded in Q. It is reported
    # separately for insight, but must NOT be added again to the build-up.
    totalInterferenceIncrement = sum(
        result["interferenceIncrement"]
        for result in calculatedComponentResults
    )

    componentBuildUpDrag = (
        componentBuildUpCoefficient * dynamicPressure * referenceArea
    )

    # ============================================================
    # 10. MISCELLANEOUS, LEAKAGE / PROTUBERANCE AND TRIM DRAG
    # ============================================================

    # Raymer Sec. 12.5.6: miscellaneous items are given as D/q ("drag
    # area", m^2). D/q * dynamicPressure is the drag force, and
    # D/q / referenceArea is the parasite drag coefficient of the item.
    # Items with missing inputs are excluded and listed in
    # miscellaneousMissingInputs.
    miscellaneousItems = []

    def getRectangleArea(width, height):
        if width is None or height is None:
            return None
        return width * height

    # ------------------------------------------------------------
    # 10.1 landing gear: small fixed gear, 1 nose leg + 2 main legs
    # ------------------------------------------------------------

    # Raymer Table 12.6: D/q = CD_pi * frontal area of the component.
    # CD_pi values:
    #   regular wheel and tire 0.25
    #   streamlined wheel and tire 0.18
    #   wheel and tire with fairing 0.13
    #   streamlined strut (1/6 < t/c < 1/3) 0.05
    #   round strut or wire (Re > 3e5) 0.30
    #   flat spring gear leg 1.40
    #   fork, bogey, irregular fitting 1.0-1.4
    noseWheelCdPi = 0.25
    mainWheelCdPi = 0.25

    # frontal areas = width * height as seen from the front. enter from
    # CAD / tire data sheets (all in m).
    noseWheelWidth = 0.5
    noseWheelDiameter = 0.45
    mainWheelWidth = 0.25
    mainWheelDiameter = 0.7

    numberOfNoseWheels = 1
    numberOfMainWheels = 2   # one wheel per main leg; raise for dual wheels

    landingGearComponents = [
        {
            "name": "Nose wheel and tire",
            "count": numberOfNoseWheels,
            "cdPi": noseWheelCdPi,
            "frontalArea": getRectangleArea(noseWheelWidth, noseWheelDiameter),
        },
        {
            "name": "Main wheels and tires",
            "count": numberOfMainWheels,
            "cdPi": mainWheelCdPi,
            "frontalArea": getRectangleArea(mainWheelWidth, mainWheelDiameter),
        },

    ]

    # Raymer Sec. 12.5.6: the sum of the gear component drags is multiplied
    # by 1.2 for mutual interference. A further +7% applies only to
    # retractable gear whose doors stay open with the gear down.
    landingGearInterferenceFactor = 1.2
    landingGearRetractable = False
    landingGearDoorFactor = 1.07 if landingGearRetractable else 1.0

    landingGearRawDragArea = 0.0
    landingGearMissing = []
    for component in landingGearComponents:
        if component["frontalArea"] is None:
            landingGearMissing.append(f"{component['name']} frontal area")
            continue
        landingGearRawDragArea += (
            component["count"] * component["cdPi"] * component["frontalArea"]
        )

    landingGearDragArea = (
        landingGearRawDragArea
        * landingGearInterferenceFactor
        * landingGearDoorFactor
    )

    miscellaneousItems.append(
        {
            "name": "Landing gear (fixed)",
            "dragArea": landingGearDragArea,
            "missing": landingGearMissing,
        }
    )

    # ------------------------------------------------------------
    # 10.5 leakage and protuberance drag
    # ------------------------------------------------------------

    # Raymer Sec. 12.5.7, Table 12.8: percentage of the parasite drag.
    #   propeller aircraft 5-10 % | jet transports or bombers 2-5 %
    #   non-stealth fighters 10-15 % | stealth fighters 3-5 %
    # propeller aircraft: midpoint of 5-10 %. lower towards 5 % with
    # careful manufacturing, towards 10 % for ordinary production quality.
    leakageProtuberanceFraction = 0.075

    parasiteCoefficientBeforeLeakage = (
        componentBuildUpCoefficient
    )
    leakageProtuberanceCoefficient = (
        leakageProtuberanceFraction * parasiteCoefficientBeforeLeakage
    )

    # ------------------------------------------------------------
    # 10.6 trim drag and totals
    # ------------------------------------------------------------

    # Trim drag retained from the original code. Replace zero when trim
    # analysis provides a coefficient for this cruise condition.
    trimDragCoefficient = 0.0

    totalParasiteCoefficient = (
        parasiteCoefficientBeforeLeakage
        + leakageProtuberanceCoefficient
    )

    totalRemainingDragCoefficient = (
        totalParasiteCoefficient + trimDragCoefficient
    )

    totalRemainingDragForce = (
        totalRemainingDragCoefficient
        * dynamicPressure
        * referenceArea
    )

    # ============================================================
    # 11. OUTPUT
    # ============================================================

    print("\n==============================================")
    print("              CRUISE CONDITIONS")
    print("==============================================")
    print(f"Flight speed:                    {flightSpeed:.2f} m/s")
    print(f"Cruise altitude:                 {cruiseAltitude:.2f} m")
    print(f"Temperature:                     {temperature:.2f} K")
    print(f"Pressure:                        {pressure:.2f} Pa")
    print(f"Air density:                     {rho:.4f} kg/m^3")
    print(f"Dynamic viscosity:               {mu:.6e} Pa s")
    print(f"Mach number:                     {machNumber:.4f}")
    print(f"Dynamic pressure:                {dynamicPressure:.2f} Pa")

    print("\n==============================================")
    print("                  FUSELAGE")
    print("==============================================")
    print(f"Fuselage length:                 {fuselageLength:.2f} m")
    print(f"Equivalent diameter:             {equivalentFuselageDiameter:.2f} m")
    print(f"Fineness ratio:                  {fuselageFinenessRatio:.3f}")
    print(f"Wetted area used:                {fuselageWettedArea:.2f} m^2")
    print(f"Geometric wetted-area estimate:  {fuselageWettedAreaGeometric:.2f} m^2")
    print(f"Raymer form factor:               {fuselageFormFactor:.4f}")
    print(f"Fuselage interference factor Q:  {fuselageInterferenceFactor:.2f}")
    print(f"Equivalent-method coefficient:   {fuselageEquivalentCoefficient:.6f}")
    print(f"Component-build-up coefficient:  {fuselageResult['totalCoefficient']:.6f}")
    print(f"Fuselage drag:                   {fuselageResult['drag']:.2f} N")

    print("\n==============================================")
    print("         RAYMER COMPONENT BUILD-UP")
    print("==============================================")
    print("Component                 Re           Cf       FF       Q      CD0,i       Drag")
    print("--------------------------------------------------------------------------------")

    print(
        f"{'Fuselage':<24} "
        f"{fuselageResult['reynoldsNumber']:>9.3e} "
        f"{fuselageResult['skinFrictionCoefficient']:>8.5f} "
        f"{fuselageFormFactor:>7.3f} "
        f"{fuselageInterferenceFactor:>6.2f} "
        f"{fuselageResult['totalCoefficient']:>9.6f} "
        f"{fuselageResult['drag']:>9.2f} N"
    )

    for result in componentResults:
        if result["calculated"]:
            print(
                f"{result['name']:<24} "
                f"{result['reynoldsNumber']:>9.3e} "
                f"{result['skinFrictionCoefficient']:>8.5f} "
                f"{result['formFactor']:>7.3f} "
                f"{result['interferenceFactor']:>6.2f} "
                f"{result['totalCoefficient']:>9.6f} "
                f"{result['drag']:>9.2f} N"
            )
        else:
            print(f"{result['name']:<24} NOT CALCULATED")
            print(f"    Missing: {', '.join(result['missing'])}")
            if result["formFactor"] is not None:
                print(f"    Available form factor estimate: {result['formFactor']:.4f}")

    print("\n----------------------------------------------")
    print(f"Available component build-up coefficient: {componentBuildUpCoefficient:.6f}")
    print(f"Available component build-up drag:        {componentBuildUpDrag:.2f} N")
    print(
        "Interference increment already included in Q: "
        f"{totalInterferenceIncrement:.6f}"
    )

    print("\n==============================================")
    print("           ADDITIONAL DRAG TERMS")
    print("==============================================")
    print(f"Leakage/protuberance fraction:             {leakageProtuberanceFraction:.4f}")
    print(f"Leakage/protuberance coefficient:          {leakageProtuberanceCoefficient:.6f}")
    print(f"Trim drag coefficient:                     {trimDragCoefficient:.6f}")

    print("\n==============================================")
    print("             TOTAL REMAINING DRAG")
    print("==============================================")
    print(f"Total parasite drag coefficient:           {totalParasiteCoefficient:.6f}")
    print(f"TOTAL REMAINING DRAG COEFFICIENT:           {totalRemainingDragCoefficient:.6f}")
    print(f"TOTAL REMAINING DRAG FORCE:                 {totalRemainingDragForce:.2f} N")

    if missingComponents:
        print("\nWARNING: THIS IS A PARTIAL COMPONENT BUILD-UP.")
        print("Complete the missing geometry/Q inputs for:")
        for result in missingComponents:
            print(f"  - {result['name']}: {', '.join(result['missing'])}")

    print("==============================================\n")

    return {
        "fuselageDragCoefficient": fuselageResult["totalCoefficient"],
        "fuselageEquivalentCoefficient": fuselageEquivalentCoefficient,
        "componentBuildUpCoefficient": componentBuildUpCoefficient,
        "componentResults": componentResults,
        "interferenceIncrementIncludedInQ": totalInterferenceIncrement,
        "leakageProtuberanceCoefficient": leakageProtuberanceCoefficient,
        "trimDragCoefficient": trimDragCoefficient,
        "totalParasiteDragCoefficient": totalParasiteCoefficient,
        "totalRemainingDragCoefficient": totalRemainingDragCoefficient,
        "totalRemainingDragForce": totalRemainingDragForce,
        "missingComponents": missingComponents,
    }


if __name__ == "__main__":
    getTotalDrag()