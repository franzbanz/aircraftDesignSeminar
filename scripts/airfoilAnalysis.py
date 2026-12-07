import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# paths
XFOIL = r"C:\Users\franz\Documents\Xfoil\xfoil.exe"
DIR = Path(__file__).resolve().parent  # the scripts/ folder
RESULTS = DIR / "xfoil_results"
AIRFOILS = {"Airfoil root": DIR / "airfoils" / "1-150-31-00-root.dat",
            "Airfoil outer": DIR / "airfoils" / "1-180-30-00-outer.dat"}

# analysis settings
FLAPS = {"takeOff": 15, "approach": 30, "cruise": 0}  # flap deflection in deg, 0 = clean
HINGE_X = 0.70                                        # flap hinge position in x/c
ALPHA = (-5.0, 20.0, 0.1)                             # min, max, step in deg
COLUMNS = ["alpha", "CL", "CD", "CDp", "CM", "Top_Xtr", "Bot_Xtr"]

# lift curve slope is fitted on the pre-stall points between these fractions of CL_max
SLOPE_RANGE = (0.2, 0.7)

# result columns that stay nan if they cannot be evaluated
NAN_RESULTS = ["CD", "L/D", "alpha", "CL_alpha", "CL_alpha_rad", "alpha_0L",
               "LD_max", "alpha_LDmax", "CL_LDmax", "CD_LDmax"]

# physical constants (SI)
KTS_TO_MS = 0.514444
FT_TO_M = 0.3048
G = 9.81
GAMMA = 1.4
R_AIR = 287
T0 = 288.15                # ISA sea level temperature, K
RHO0 = 1.225               # ISA sea level density, kg/m^3
LAPSE_RATE = 0.0065        # ISA troposphere, K/m
SUTHERLAND_MU0 = 1.458e-6  # sutherland's law coefficient, kg/(m*s*sqrt(K))
SUTHERLAND_S = 110.4       # sutherland's constant, K

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", None)


# flight conditions
@dataclass
class FlightCondition:
    name: str
    speed: float     # TAS, m/s
    altitude: float  # m
    T: float         # K
    rho: float       # kg/m^3
    mu: float        # dynamic viscosity, kg/(m*s)
    re: float        # Reynolds number based on the mean aerodynamic chord
    mach: float
    cl: float        # lift coefficient required for level flight at max takeoff mass


def hook(d):
    """JSON object hook: objects become namespaces, two-element lists collapse to their first element."""
    return SimpleNamespace(**{k: v[0] if isinstance(v, list) and len(v) == 2 else v
                              for k, v in d.items()})


def printConditions(cond):
    for c in cond.values():
        rows = [("Speed:", f"{c.speed:.2f} m/s"),
                ("Altitude:", f"{c.altitude:.0f} m"),
                ("Temperature:", f"{c.T:.2f} K"),
                ("Air density:", f"{c.rho:.4f} kg/m^3"),
                ("Dynamic viscosity:", f"{c.mu:.4e} kg/(m*s)"),
                ("Reynolds number:", f"{c.re:.0f}"),
                ("Mach number:", f"{c.mach:.4f}"),
                ("Required lift coeff.:", f"{c.cl:.4f}")]
        print(f"\n{c.name.upper()}")
        for label, value in rows:
            print(f"{label:<26}{value}")
    print("")


def getFlightConditions():
    with open(DIR / "config" / "battery_aircraft.json") as f:
        bat = json.load(f, object_hook=hook)

    mass = bat.mass.takeOffMassMax
    area = bat.dimensions.wingArea
    chord = bat.dimensions.meanAerodynamicChord  # assumed to be in m
    speed = {"takeOff": bat.performance.takeOffSpeed * KTS_TO_MS,
             "approach": bat.performance.approachSpeed * KTS_TO_MS,
             "cruise": bat.performance.cruiseSpeedTAS * KTS_TO_MS}
    altitude = {"takeOff": 0,
                "approach": 0,
                "cruise": bat.performance.cruiseAltitude * FT_TO_M}

    cond = {}
    for name, v in speed.items():
        T = T0 - LAPSE_RATE * altitude[name]  # ISA troposphere
        rho = RHO0 * (T / T0) ** (G / (LAPSE_RATE * R_AIR) - 1)
        mu = SUTHERLAND_MU0 * T ** 1.5 / (T + SUTHERLAND_S)
        cond[name] = FlightCondition(name=name, speed=v, altitude=altitude[name], T=T, rho=rho, mu=mu,
                                     re=rho * v * chord / mu,
                                     mach=v / np.sqrt(GAMMA * R_AIR * T),
                                     cl=mass * G / (0.5 * rho * v ** 2 * area))

    printConditions(cond)
    return cond


# xfoil
def flapAngle(name, useFlap=True):
    """Flap deflection in deg actually used for a condition (0 if flaps are switched off)."""
    return FLAPS[name] if useFlap else 0


def runXfoil(airfoil, file, c, useFlap=True):
    runDir = RESULTS / f"{airfoil.replace(' ', '_')}_{c.name}"
    runDir.mkdir(parents=True, exist_ok=True)
    shutil.copy(file, runDir / "airfoil.dat")
    (runDir / "polar.txt").unlink(missing_ok=True)

    flap = flapAngle(c.name, useFlap)

    commands = ["LOAD airfoil.dat"]
    if flap:
        commands += ["GDES", "FLAP", HINGE_X, 0, flap, ""]

    commands += [
        "PANE", "OPER",
        f"VISC {c.re:.0f}",
        f"MACH {c.mach:.4f}",
        "ITER 200",
        "PACC", "polar.txt", "",
        "ASEQ " + " ".join(map(str, ALPHA)),
        "PACC", "",
        "QUIT"
    ]

    log = subprocess.run(
        [XFOIL],
        input="\n".join(map(str, commands)) + "\n",
        text=True,
        cwd=runDir,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=120
    ).stdout

    (runDir / "xfoil.log").write_text(log)

    try:
        polar = pd.read_csv(runDir / "polar.txt", sep=r"\s+", skiprows=12, names=COLUMNS)
    except (FileNotFoundError, pd.errors.EmptyDataError):
        raise RuntimeError(f"XFOIL failed for {airfoil}, {c.name}. Check {runDir / 'xfoil.log'}")

    polar["L/D"] = polar.CL / polar.CD
    return polar


# evaluation
def liftCurveSlope(prestall, clMax):
    """Linear fit of CL(alpha) on the linear part of the pre-stall branch."""
    lin = prestall[(prestall.CL >= SLOPE_RANGE[0] * clMax) & (prestall.CL <= SLOPE_RANGE[1] * clMax)]
    if len(lin) < 3:
        return {}
    slope, intercept = np.polyfit(lin.alpha, lin.CL, 1)
    return {"CL_alpha": slope,                    # 1/deg
            "CL_alpha_rad": slope * 180 / np.pi,  # 1/rad (thin airfoil theory: 2*pi = 6.28)
            "alpha_0L": -intercept / slope}       # zero-lift angle, deg


def bestLiftToDrag(prestall):
    """Best L/D (positive CL, pre-stall) with its angle of attack, CL and CD."""
    valid = prestall[prestall.CL > 0].dropna(subset=["L/D"])
    if valid.empty:
        return {}
    i = valid["L/D"].idxmax()
    return {"LD_max": valid["L/D"][i], "alpha_LDmax": valid.alpha[i],
            "CL_LDmax": valid.CL[i], "CD_LDmax": valid.CD[i]}


def evaluatePolar(polar, clReq):
    iMax = polar.CL.idxmax()
    clMax = polar.CL[iMax]
    prestall = polar.loc[:iMax]  # everything up to CL_max
    pre = prestall.drop_duplicates("CL").sort_values("CL")

    res = {"CL_required": clReq, "CL_max": clMax, "alpha_stall": polar.alpha[iMax],
           "CL_margin": clMax / clReq, **dict.fromkeys(NAN_RESULTS, np.nan)}

    # interpolate at required CL, only possible if it is reached before stall
    if pre.CL.min() <= clReq <= pre.CL.max():
        res["CD"] = np.interp(clReq, pre.CL, pre.CD)
        res["alpha"] = np.interp(clReq, pre.CL, pre.alpha)
        res["L/D"] = clReq / res["CD"]

    res.update(liftCurveSlope(prestall, clMax))
    res.update(bestLiftToDrag(prestall))
    return res


def warnIfNoStall(polar, airfoil, name):
    """CL_max at the last polar point means the stall peak was not reached (sweep too short or XFOIL stopped converging)."""
    if polar.CL.idxmax() == polar.index[-1]:
        print(f"  WARNING: CL_max at the end of the polar (alpha = {polar.alpha.iloc[-1]:.1f} deg) "
              f"for {airfoil}, {name}: stall not captured, CL_max may be underestimated")


def compareAirfoils(cond, flaps=True):
    results, polars = [], {}
    for airfoil, file in AIRFOILS.items():
        for name, c in cond.items():
            flap = flapAngle(name, flaps)
            print(f"Analyzing {airfoil}, {name}, flap {flap} deg")
            polar = runXfoil(airfoil, file, c, flaps)
            warnIfNoStall(polar, airfoil, name)
            polars[airfoil, name] = polar
            results.append({"Airfoil": airfoil, "Condition": name, "Flap": flap,
                            **evaluatePolar(polar, c.cl)})

    df = pd.DataFrame(results)
    print("\nAERODYNAMIC COMPARISON SUMMARY")
    print(df.to_string(index=False))
    df.to_csv(RESULTS / "airfoil_comparison.csv", index=False)
    return df, polars


# plots
def conditionFigure():
    """One figure with a subplot per flight condition."""
    return plt.subplots(1, 3, figsize=(17, 5))


def finishFigure(fig, title):
    fig.suptitle(title)
    fig.tight_layout()


def plotPerCondition(df, polars, x, y, title):
    res = df.set_index(["Airfoil", "Condition"])
    flapDeg = df.groupby("Condition").Flap.first()
    fig, axes = conditionFigure()
    for ax, name in zip(axes, FLAPS):
        for airfoil in AIRFOILS:
            line, = ax.plot(polars[airfoil, name][x], polars[airfoil, name][y], label=airfoil)
            if y == "CL":  # mark operating point
                ax.scatter(res.loc[airfoil, name][x], res.loc[airfoil, name].CL_required, color=line.get_color())
        ax.set(title=f"{name} (flap {flapDeg[name]}°)", xlabel=x, ylabel=y)
        ax.grid(True)
        ax.legend()
    finishFigure(fig, title)


def markClMax(ax, r, col):
    ax.scatter(r.alpha_stall, r.CL_max, marker="*", s=150, color=col, zorder=3)
    ax.annotate(f"CLmax={r.CL_max:.2f}\n@ {r.alpha_stall:.1f}°", (r.alpha_stall, r.CL_max),
                textcoords="offset points", xytext=(-10, 8), ha="right", fontsize=8, color=col)


def plotLiftSlope(ax, r, col):
    """Linear fit, drawn from alpha_0L up to the stall angle."""
    if np.isnan(r.CL_alpha):
        return
    a = np.array([r.alpha_0L, r.alpha_stall])
    ax.plot(a, r.CL_alpha * (a - r.alpha_0L), "--", color=col, alpha=0.5, linewidth=1)


def markBestLiftToDrag(axA, axP, r, col, k):
    """Best L/D in both plots, with a guide at its CL (shared axis) and the tangent from the origin in the polar."""
    if np.isnan(r.LD_max):
        return
    label = f"L/D={r.LD_max:.1f}\nα={r.alpha_LDmax:.1f}°"
    offset = (10, -28 - 30 * k)  # stagger the labels of the airfoils

    for ax, x in ((axA, r.alpha_LDmax), (axP, r.CD_LDmax)):
        ax.scatter(x, r.CL_LDmax, marker="^", s=60, color=col, zorder=3)
        ax.annotate(label, (x, r.CL_LDmax), textcoords="offset points", xytext=offset, fontsize=8, color=col)
        ax.axhline(r.CL_LDmax, color=col, linestyle=":", alpha=0.4, linewidth=1)

    axP.plot([0, r.CD_LDmax], [0, r.CL_LDmax], "--", color=col, alpha=0.5, linewidth=1)


def plotClAlpha(df, polars, title="CL over angle of attack and drag polar"):
    """Per flight condition: CL(alpha) on the left, drag polar CL(CD) on the right (shared CL axis).
    Best L/D is marked in both plots, so its angle of attack can be read from the left one."""
    res = df.set_index(["Airfoil", "Condition"])
    flapDeg = df.groupby("Condition").Flap.first()
    fig, axes = plt.subplots(len(FLAPS), 2, figsize=(13, 4.5 * len(FLAPS)), sharey="row", squeeze=False)

    for (axP, axA), name in zip(axes, FLAPS):
        for k, airfoil in enumerate(AIRFOILS):
            p, r = polars[airfoil, name], res.loc[airfoil, name]
            line, = axA.plot(p.alpha, p.CL, label=airfoil)
            col = line.get_color()
            axP.plot(p.CD, p.CL, color=col, label=airfoil)

            markClMax(axA, r, col)
            plotLiftSlope(axA, r, col)
            markBestLiftToDrag(axA, axP, r, col, k)

        axA.set(title=f"{name} (flap {flapDeg[name]}°)", xlabel="alpha [deg]")
        axP.set(title=f"{name}: drag polar", xlabel="CD", ylabel="CL", xlim=(0, None))
        for ax in (axA, axP):
            ax.grid(True)
        axA.legend(title="* CLmax   ^ best L/D   -- linear fit", fontsize=8)
        axP.legend(title="^ best L/D   -- tangent from origin", fontsize=8)

    finishFigure(fig, title)
    fig.savefig(RESULTS / "cl_alpha_polar.pdf", bbox_inches="tight")
    plt.show()

def plotResults(df, polars):
    plotPerCondition(df, polars, "CD", "CL", "Drag polars")
    plotPerCondition(df, polars, "alpha", "CL", "Lift coefficient vs angle of attack")
    plotPerCondition(df, polars, "alpha", "CD", "Drag coefficient vs angle of attack")
    plotPerCondition(df, polars, "alpha", "L/D", "Lift-to-drag ratio vs angle of attack")

    # required vs maximum CL
    fig, axes = conditionFigure()
    for ax, name in zip(axes, FLAPS):
        df[df.Condition == name].set_index("Airfoil")[["CL_required", "CL_max"]].plot.bar(
            ax=ax, title=name, rot=0, grid=True)
    finishFigure(fig, "Required vs maximum lift coefficient")

    # cruise efficiency
    df[df.Condition == "cruise"].set_index("Airfoil")["L/D"].plot.bar(
        title="Cruise efficiency", ylabel="Lift-to-drag ratio", rot=0, grid=True, figsize=(9, 5))
    plt.tight_layout()
    plt.show()


if __name__ == "__main__":
    cond = getFlightConditions()
    df, polars = compareAirfoils(cond, flaps=False)
    plotClAlpha(df, polars)
    # plotResults(df, polars)
