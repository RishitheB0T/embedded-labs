#!/usr/bin/env python3
"""
Lab 2 - The longitudinal vehicle model: forces, simulation, calibration, linearisation.

Plain idea: a car going straight is pushed forward by the engine and held
back by air drag, the tyres and hills. Newton says acceleration = total
force / mass. Add a little acceleration to the speed every 10 ms and you
have a simulated car: the plant model inside every cruise-control or
digital-twin test.

Parts:
  A  the forces at 80 km/h, and the speed where air drag overtakes the tyres
  B  a full-throttle launch, three ways: Python, the virtual-ecu C code, and scipy's solve_ivp
  C  what the model is missing: a power limit, and why 397 km/h was nonsense
  D  calibrate the twin from a coast-down test (fit drag and rolling resistance to noisy data)
  E  linearise around 80 km/h: the transfer function that Lab 3 tunes the PID on

Run:  python3 lab2_longitudinal/lab2_longitudinal.py
Needs gcc and the virtual-ecu folder next to this one for part B's C comparison
(otherwise that check is skipped). Set VECU_DIR to point somewhere else.
"""
import math
import os
import pathlib
import shutil
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np                                  # noqa: E402
from scipy import signal                            # noqa: E402
from scipy.integrate import solve_ivp               # noqa: E402
from scipy.optimize import curve_fit                # noqa: E402

from common.check import Checker, heading, out_dir  # noqa: E402
from common.plotstyle import AQUA, BLUE, MUTED, ORANGE, TARGET, plt, save   # noqa: E402
from common.vehicle import (GRAVITY, KPH_PER_MPS, Car, CarParams, car_ode, drag_force,  # noqa: E402
                            grade_force, road_load, trim_throttle_pct)

chk = Checker("lab2")
OUT = out_dir()
HERE = pathlib.Path(__file__).resolve().parent
VECU_DIR = pathlib.Path(os.environ.get("VECU_DIR", HERE.parents[1] / "virtual-ecu"))
P = CarParams()        # the virtual-ecu sedan


# ---------------------------------------------------------------------------
heading("Part A - the forces on the car")
roll = P.rolling_coeff * P.mass_kg * GRAVITY
for kph, grade in ((80, 0.0), (80, 6.0), (120, 0.0)):
    v = kph / KPH_PER_MPS
    fd, fg = drag_force(v, P), grade_force(grade, P)
    total = road_load(v, grade, P)
    print(f"  {kph:3d} km/h, {grade:3.0f} % grade: drag {fd:6.1f} N + tyres {roll:5.1f} N + hill {fg:6.1f} N"
          f" = {total:6.1f} N -> {total * v / 1000:5.1f} kW, throttle {trim_throttle_pct(v, grade, P):4.1f} %")
v_cross = math.sqrt(roll / (0.5 * P.air_density * P.drag_area_m2))
print(f"  air drag grows with speed squared and overtakes the tyres at {v_cross * KPH_PER_MPS:.0f} km/h")
chk.near("air drag at 80 km/h = 0.5*rho*CdA*v^2", drag_force(80 / 3.6, P), 195.6, 0.1, " N")
chk.near("hill force on 6 % = m*g*sin(atan(0.06))", grade_force(6.0, P), 881.3, 0.1, " N")
chk.near("drag equals rolling resistance at", v_cross * KPH_PER_MPS, 76.0, 0.2, " km/h")

speeds = np.linspace(0, 160, 161)
fig, ax = plt.subplots(figsize=(7.5, 3.8))
d = [drag_force(s / 3.6, P) for s in speeds]
ax.plot(speeds, d, color=BLUE, label="air drag")
ax.plot(speeds, [roll] * len(speeds), color=AQUA, label="tyre rolling resistance")
ax.plot(speeds, [roll + x for x in d], color=ORANGE, label="total on a flat road")
ax.axhline(grade_force(6.0, P), color=TARGET, ls="--", lw=1)
ax.text(2, grade_force(6.0, P) + 25, "a 6 % hill alone", color=MUTED)
ax.axvline(v_cross * 3.6, color=MUTED, lw=1, ls=":")
ax.set(xlabel="speed (km/h)", ylabel="force (N)", xlim=(0, 160),
       title=f"Air drag overtakes rolling resistance at {v_cross * 3.6:.0f} km/h")
ax.legend(loc="upper left")
save(fig, OUT, "lab2_forces.png")


# ---------------------------------------------------------------------------
heading("Part B - a full-throttle launch: Python vs C vs solve_ivp")
DT, T_END = 0.01, 20.0


def launch(params, throttle=100.0, t_end=T_END, dt=DT):
    car = Car(params)
    t = np.arange(1, int(round(t_end / dt)) + 1) * dt
    v = np.array([car.step(throttle, 0.0, 0.0, dt) for _ in t]) * KPH_PER_MPS
    return t, v


def time_to(t, v, kph):
    i = np.argmax(v >= kph)
    return float(np.interp(kph, v[i - 1:i + 1], t[i - 1:i + 1])) if v[i] >= kph else float("nan")


t_py, v_py = launch(P)
t100_py = time_to(t_py, v_py, 100.0)
print(f"  Python model (Euler, dt = 10 ms): 0-100 km/h in {t100_py:.2f} s")

sol = solve_ivp(car_ode, (0, T_END), [0.0, 0.0], args=(lambda t: 100.0, lambda t: 0.0, P),
                method="RK45", rtol=1e-9, atol=1e-9, dense_output=True, max_step=0.05)
v_rk = sol.sol(t_py)[0] * KPH_PER_MPS
t100_rk = time_to(t_py, v_rk, 100.0)
print(f"  solve_ivp (RK45, variable step):  0-100 km/h in {t100_rk:.2f} s")
chk.near("Euler at 10 ms agrees with RK45 on the 0-100 time", t100_py, t100_rk, 0.05, " s")

v_c = None
gcc = shutil.which("gcc") or shutil.which("cc")
c_src = VECU_DIR / "plant" / "vehicle_model.c"
if gcc and c_src.exists():
    exe = pathlib.Path(OUT) / "plant_to_csv"
    subprocess.run([gcc, "-O2", "-std=c11", f"-I{VECU_DIR / 'plant'}", str(HERE / "plant_to_csv.c"),
                    str(c_src), "-lm", "-o", str(exe)], check=True)
    csv_text = subprocess.run([str(exe), "100", str(T_END), str(DT), "0"], check=True,
                              capture_output=True, text=True).stdout
    rows = np.array([[float(x) for x in line.split(",")] for line in csv_text.strip().splitlines()[1:]])
    v_c = rows[:, 1]
    diff = np.max(np.abs(v_c - v_py))
    print(f"  virtual-ecu C model:                0-100 km/h in {time_to(rows[:, 0], v_c, 100.0):.2f} s; "
          f"largest difference from Python {diff:.2e} km/h")
    chk.less("Python model and virtual-ecu C model agree step by step", diff, 1e-9, " km/h")
else:
    print(f"  SKIP: needs gcc and {c_src}")


# ---------------------------------------------------------------------------
heading("Part C - what the model is missing: a power limit")


def top_speed(params):
    """Speed where the most available force equals the road load (bisection)."""
    lo, hi = 1.0, 200.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        fmax = min(params.max_drive_force_n, params.max_power_w / mid)
        lo, hi = (mid, hi) if fmax > road_load(mid, 0.0, params) else (lo, mid)
    return 0.5 * (lo + hi) * KPH_PER_MPS


P_PWR = CarParams(max_power_w=100e3)     # a 100 kW (134 hp) sedan
vmax_vecu, vmax_pwr = top_speed(P), top_speed(P_PWR)
print(f"  virtual-ecu model: 5000 N at any speed -> top speed {vmax_vecu:.0f} km/h and "
      f"{5000 * vmax_vecu / 3.6 / 1000:.0f} kW at the top. No sedan does that.")
print(f"  add 'force x speed <= 100 kW': top speed {vmax_pwr:.0f} km/h")
t_pw, v_pw = launch(P_PWR, t_end=240.0)
t100_pw = time_to(t_pw, v_pw, 100.0)
print(f"  0-100 km/h with the power limit: {t100_pw:.2f} s (was {t100_py:.2f} s); "
      f"speed after 240 s: {v_pw[-1]:.1f} km/h")
chk.near("top speed without a power limit (5000 N = road load)", vmax_vecu, 397.4, 1.0, " km/h")
chk.near("top speed with 100 kW", vmax_pwr, 219.3, 1.0, " km/h")
chk.less("the long run creeps up to the power-limited top speed", abs(v_pw[-1] - vmax_pwr), 3.0, " km/h")

fig, ax = plt.subplots(figsize=(7.5, 3.8))
ax.plot(t_py, v_py, color=BLUE, label="Python model (virtual-ecu equations)")
if v_c is not None:
    ax.plot(t_py[::50], v_c[::50], "o", color=BLUE, ms=4, mfc="white", label="virtual-ecu C code, same run")
ax.plot(t_pw[t_pw <= T_END], v_pw[t_pw <= T_END], color=ORANGE, label="with a 100 kW power limit")
ax.axhline(100, color=TARGET, ls="--", lw=1)
ax.set(xlabel="time (s)", ylabel="speed (km/h)", xlim=(0, T_END),
       title=f"0-100 km/h: {t100_py:.1f} s without a power limit, {t100_pw:.1f} s with one")
ax.legend(loc="upper left")
save(fig, OUT, "lab2_launch.png")


# ---------------------------------------------------------------------------
heading("Part D - calibrate the twin: a coast-down test")
# On a test track, drive at 120 km/h, shift to neutral and log the speed once a
# second while the car rolls to a stop. Only drag and the tyres slow it down,
# so the data holds the two numbers a twin needs. Here the "measured" data is
# the model plus sensor noise, made up for the exercise.
car = Car(P, speed_mps=120 / KPH_PER_MPS)
car.force = 0.0                         # neutral: no engine force
t_log, v_log, t = [], [], 0.0
while car.kph > 15.0:
    if abs(t - round(t)) < 1e-9:        # once a second
        t_log.append(round(t))
        v_log.append(car.v)
    car.step(0.0, 0.0, 0.0, 0.01)
    t += 0.01
t_log, v_true = np.array(t_log, float), np.array(v_log)
rng = np.random.default_rng(7)
v_meas = v_true + rng.normal(0.0, 0.05, len(v_true))      # +/- 0.18 km/h of noise


def coast(t, f0, f2, v0):
    """Speed while coasting: m dv/dt = -(F0 + F2 v^2) has this exact solution."""
    k = math.sqrt(f0 * f2)
    return math.sqrt(f0 / f2) * np.tan(np.arctan(v0 * math.sqrt(f2 / f0)) - t * k / P.mass_kg)


(f0, f2, v0), _ = curve_fit(coast, t_log, v_meas, p0=(150.0, 0.3, v_meas[0]))
crr_fit, cda_fit = f0 / (P.mass_kg * GRAVITY), 2 * f2 / P.air_density
print(f"  {len(t_log)} samples over {t_log[-1]:.0f} s from 120 to 15 km/h")
print(f"  fitted road load: F0 = {f0:.1f} N, F2 = {f2:.4f} N/(m/s)^2")
print(f"  -> Crr = {crr_fit:.4f} (true {P.rolling_coeff}), CdA = {cda_fit:.3f} m^2 (true {P.drag_area_m2:.3f})")
chk.near("coast-down fit recovers rolling resistance Crr", crr_fit, P.rolling_coeff, 0.03 * P.rolling_coeff)
chk.near("coast-down fit recovers drag area CdA", cda_fit, P.drag_area_m2, 0.03 * P.drag_area_m2, " m^2")

fig, ax = plt.subplots(figsize=(7.5, 3.8))
ax.plot(t_log, v_meas * 3.6, "o", color=MUTED, ms=3.5, label="logged speed (model + noise)")
tt = np.linspace(0, t_log[-1], 400)
ax.plot(tt, coast(tt, f0, f2, v0) * 3.6, color=BLUE, label="fitted F0 + F2 v^2 model")
ax.set(xlabel="time since neutral (s)", ylabel="speed (km/h)",
       title=f"Coast-down fit: CdA {cda_fit:.3f} m^2 and Crr {crr_fit:.4f} from 1 Hz data")
ax.legend(loc="upper right")
save(fig, OUT, "lab2_coastdown.png")


# ---------------------------------------------------------------------------
heading("Part E - linearise around 80 km/h: the transfer function for Lab 3")
V0 = 80 / KPH_PER_MPS
u0 = trim_throttle_pct(V0, 0.0, P)
b = P.air_density * P.drag_area_m2 * V0      # slope of the drag curve at 80 km/h: d(0.5 rho CdA v^2)/dv
N_PER_PCT = P.max_drive_force_n / 100.0       # 50 N per % throttle
K = KPH_PER_MPS * N_PER_PCT / b               # km/h per % throttle, once it settles
T = P.mass_kg / b                              # s
print(f"  trim: {u0:.2f} % throttle holds 80 km/h. Drag slope b = rho*CdA*v0 = {b:.2f} N per m/s")
print(f"  small changes:  speed(s)/throttle(s) = {K:.2f} / (({T:.1f}s + 1)(0.3s + 1))  [km/h per %]")
print(f"  = gain {K:.2f} km/h per %, car time constant {T:.1f} s, engine lag 0.3 s")
lin = signal.TransferFunction([K], np.polymul([T, 1.0], [P.engine_tau_s, 1.0]))
chk.near("trim throttle at 80 km/h", u0, 7.44, 0.01, " %")
chk.near("car time constant m/b", T, 85.2, 0.1, " s")


def compare(step_pct, t_end=60.0, dt=0.01):
    car = Car(P, speed_mps=V0)
    n = int(round(t_end / dt))
    t = np.arange(1, n + 1) * dt
    v_nl = np.array([car.step(u0 + step_pct, 0.0, 0.0, dt) for _ in t]) * KPH_PER_MPS - 80.0
    _, v_lin, _ = signal.lsim(lin, np.full(n, step_pct), t)
    return t, v_nl, v_lin


lin_runs = {}
for step_pct in (1.0, 20.0):
    t, v_nl, v_lin = compare(step_pct)
    err = abs(v_lin[-1] - v_nl[-1]) / abs(v_nl[-1]) * 100
    lin_runs[step_pct] = (t, v_nl, v_lin)
    print(f"  +{step_pct:4.1f} % throttle for 60 s: real model +{v_nl[-1]:5.2f} km/h, "
          f"linear model +{v_lin[-1]:5.2f} km/h ({err:.1f} % off)")
    if step_pct == 1.0:
        chk.less("linear model is good for small changes", err, 2.0, " %")
    else:
        chk.more("linear model drifts for big changes", err, 10.0, " %")

fig, axs = plt.subplots(1, 2, figsize=(10.5, 3.7))
for ax, step_pct in zip(axs, (1.0, 20.0)):
    t, v_nl, v_lin = lin_runs[step_pct]
    ax.plot(t, v_nl, color=BLUE, label="full model")
    ax.plot(t, v_lin, color=ORANGE, ls="--", label="linear model")
    ax.set(xlabel="time (s)", ylabel="speed above 80 km/h", title=f"+{step_pct:.0f} % throttle")
    ax.legend(loc="upper left")
fig.suptitle("The straight-line model is only right near 80 km/h", x=0.01, ha="left", fontweight="bold")
fig.tight_layout()
save(fig, OUT, "lab2_linear.png")

sys.exit(chk.finish())
