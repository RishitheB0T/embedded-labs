#!/usr/bin/env python3
"""
Lab 4 - The bicycle model: how a car turns.

Plain idea: to study turning, squash the car's four wheels into two, one
front and one rear, on the centre line, like a bicycle. A tyre only grips
sideways when it slides a little: the angle between where the wheel points
and where it actually travels is the slip angle, and the sideways force is
roughly that angle times a stiffness (C, the cornering stiffness).
Two things move: the sideways sliding speed vy, and the turning speed r
(the yaw rate, how fast the car rotates around its vertical axis).

                lf          lr
    front ●==========+==========● rear        + = centre of gravity
    steer d        (mass m, yaw inertia Iz)

    m (dvy/dt + vx r) = Ff + Fr                 sideways forces
    Iz dr/dt          = lf Ff - lr Fr           turning moments
    Ff = Cf * (d - (vy + lf r)/vx)              front tyre: stiffness x slip angle
    Fr = Cr * (   - (vy - lr r)/vx)             rear tyre

Parts:
  A  the car's numbers and its understeer gradient and characteristic speed
  B  a step steer at 80 km/h: yaw rate and sideways acceleration
  C  speed sweep: understeer, neutral and oversteer cars; the oversteer car's critical speed
  D  kinematic vs dynamic bicycle: when tyre slip matters
  E  a lane change with a look-ahead steering controller (the start of every lane-keeping system)

Run:  python3 lab4_bicycle/lab4_bicycle.py
"""
import math
import pathlib
import sys
from dataclasses import dataclass, replace

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np                                  # noqa: E402

from common.check import Checker, heading, out_dir  # noqa: E402
from common.plotstyle import AQUA, BLUE, MUTED, ORANGE, TARGET, plt, save   # noqa: E402

chk = Checker("lab4")
OUT = out_dir()
G = 9.81


@dataclass(frozen=True)
class BikeParams:
    mass_kg: float = 1500.0        # same sedan as virtual-ecu
    yaw_inertia: float = 2900.0    # kg m^2, about m * lf * lr
    lf: float = 1.2                # centre of gravity to front axle, m
    lr: float = 1.6                # centre of gravity to rear axle, m
    cf: float = 80000.0            # front axle cornering stiffness, N per rad of slip (both tyres)
    cr: float = 100000.0           # rear axle cornering stiffness

    @property
    def wheelbase(self):
        return self.lf + self.lr


def matrices(v, p):
    """State-space form dx/dt = A x + B d, with x = [vy, r] at forward speed v."""
    m, iz, lf, lr, cf, cr = p.mass_kg, p.yaw_inertia, p.lf, p.lr, p.cf, p.cr
    a = np.array([[-(cf + cr) / (m * v), (cr * lr - cf * lf) / (m * v) - v],
                  [(cr * lr - cf * lf) / (iz * v), -(cf * lf ** 2 + cr * lr ** 2) / (iz * v)]])
    b = np.array([cf / m, cf * lf / iz])
    return a, b


def understeer_gradient(p):
    """K_us > 0: understeer (needs more steering as speed rises). < 0: oversteer. In rad per m/s^2."""
    return p.mass_kg / p.wheelbase * (p.lr / p.cf - p.lf / p.cr)


def yaw_gain(v, p):
    """Steady-state yaw rate per radian of steer: r/d = v / (L + K_us v^2)."""
    return v / (p.wheelbase + understeer_gradient(p) * v * v)


def simulate(p, v, steer, t_end, dt=0.01, ctrl_dt=0.01):
    """RK4 on x = [vy, r, heading psi, X, Y]. steer(t, x) gives the road-wheel angle, held for ctrl_dt."""
    a_m, b_m = matrices(v, p)

    def f(x, d):
        vy, r, psi = x[0], x[1], x[2]
        dvy, dr = a_m @ x[:2] + b_m * d
        return np.array([dvy, dr, r, v * math.cos(psi) - vy * math.sin(psi),
                         v * math.sin(psi) + vy * math.cos(psi)])

    n = int(round(t_end / dt))
    x = np.zeros(5)
    out = np.zeros((n + 1, 8))          # t, vy, r, psi, X, Y, steer, ay
    d = steer(0.0, x)
    every = max(1, int(round(ctrl_dt / dt)))
    for k in range(n + 1):
        t = k * dt
        if k % every == 0:
            d = steer(t, x)
        dx = f(x, d)
        out[k] = (t, *x, d, dx[0] + v * x[1])      # sideways acceleration = dvy/dt + v r
        if k == n:
            break
        k1 = dx
        k2 = f(x + 0.5 * dt * k1, d)
        k3 = f(x + 0.5 * dt * k2, d)
        k4 = f(x + dt * k3, d)
        x = x + dt / 6 * (k1 + 2 * k2 + 2 * k3 + k4)
    return out


CAR = BikeParams()

# ---------------------------------------------------------------------------
heading("Part A - the car's numbers")
k_us = understeer_gradient(CAR)
v_ch = math.sqrt(CAR.wheelbase / k_us)
print(f"  wheelbase {CAR.wheelbase} m, {CAR.lr / CAR.wheelbase * 100:.0f} % of the weight on the front axle")
print(f"  understeer gradient K_us = {k_us:.5f} rad per m/s^2 = {math.degrees(k_us) * G:.2f} deg per g "
      "(road cars: about 1 to 4)")
print(f"  characteristic speed sqrt(L/K_us) = {v_ch * 3.6:.0f} km/h: where the car turns most eagerly")
chk.near("understeer gradient", math.degrees(k_us) * G, 2.41, 0.01, " deg/g")
chk.near("characteristic speed", v_ch * 3.6, 92.0, 0.5, " km/h")


# ---------------------------------------------------------------------------
heading("Part B - step steer at 80 km/h: 2 deg at the road wheels (about 30 deg at the steering wheel)")
V = 80 / 3.6
D_STEP = math.radians(2.0)
run = simulate(CAR, V, lambda t, x: D_STEP if t >= 0.5 else 0.0, 4.0, dt=0.001)
r_ss_formula = yaw_gain(V, CAR) * D_STEP
r_end, ay_end = run[-1, 2], run[-1, 7]
r_peak = np.max(run[:, 2])
t63 = run[np.argmax(run[:, 2] >= 0.632 * r_end), 0] - 0.5
print(f"  yaw rate settles at {math.degrees(r_end):.2f} deg/s (formula v d/(L + K_us v^2) = "
      f"{math.degrees(r_ss_formula):.2f}), 63 % reached {t63 * 1000:.0f} ms after the steer")
print(f"  peak {math.degrees(r_peak):.2f} deg/s ({(r_peak / r_end - 1) * 100:.1f} % overshoot); "
      f"sideways acceleration {ay_end:.2f} m/s^2 = {ay_end / G:.2f} g")
chk.near("steady yaw rate matches the formula", r_end, r_ss_formula, 0.005 * r_ss_formula, " rad/s")
chk.near("sideways acceleration = speed x yaw rate", ay_end, V * r_end, 1e-3, " m/s^2")
chk.less("stays in the tyres' linear range (below 0.4 g)", ay_end / G, 0.4, " g")

fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.5, 5.0), sharex=True)
a1.plot(run[:, 0], np.degrees(run[:, 2]), color=BLUE)
a1.axhline(math.degrees(r_ss_formula), color=TARGET, ls="--", lw=1)
a1.set(ylabel="yaw rate (deg/s)", title=f"2 deg of steer at 80 km/h: {math.degrees(r_end):.1f} deg/s and "
       f"{ay_end / G:.2f} g after half a second")
a2.plot(run[:, 0], run[:, 7], color=ORANGE)
a2.set(xlabel="time (s)", ylabel="sideways accel. (m/s^2)")
fig.tight_layout()
save(fig, OUT, "lab4_step_steer.png")


# ---------------------------------------------------------------------------
heading("Part C - three cars: understeer, neutral, oversteer (the rear tyres grip less and less)")
cars = {"understeer": CAR, "neutral": replace(CAR, cr=60000.0), "oversteer": replace(CAR, cr=50000.0)}
for name, p in cars.items():
    k = understeer_gradient(p)
    extra = ""
    if k > 1e-9:
        extra = f", characteristic speed {math.sqrt(p.wheelbase / k) * 3.6:.0f} km/h"
    elif k < -1e-9:
        extra = f", CRITICAL speed {math.sqrt(p.wheelbase / -k) * 3.6:.0f} km/h"
    print(f"  {name:10s}: rear stiffness {p.cr / 1000:5.0f} kN/rad, K_us = {math.degrees(k) * G:+.2f} deg/g{extra}")

over = cars["oversteer"]
v_crit = math.sqrt(over.wheelbase / -understeer_gradient(over))
lo, hi = 5.0, 80.0
for _ in range(60):                     # find where an eigenvalue crosses zero
    mid = 0.5 * (lo + hi)
    lo, hi = (mid, hi) if np.max(np.linalg.eigvals(matrices(mid, over)[0]).real) < 0 else (lo, mid)
print(f"  oversteer car: an eigenvalue of A crosses zero at {lo * 3.6:.1f} km/h "
      f"(formula sqrt(L/-K_us) = {v_crit * 3.6:.1f} km/h). Faster than that it spins without any steering input.")
chk.near("oversteer car's eigenvalue crosses zero at the critical speed", lo * 3.6, v_crit * 3.6, 0.2, " km/h")
for kph in (40, 80, 120, 160):
    ev = np.linalg.eigvals(matrices(kph / 3.6, CAR)[0])
    wn = math.sqrt(abs(np.prod(ev)))
    zeta = -np.sum(ev.real) / (2 * wn)
    print(f"  understeer car at {kph:3d} km/h: eigenvalues {np.round(ev, 2)}, yaw damping zeta = {zeta:.2f}")
    if kph == 160:
        chk.less("yaw damping falls as speed rises", zeta, 0.9)

speeds = np.linspace(1, 200, 400) / 3.6
fig, ax = plt.subplots(figsize=(7.5, 3.9))
for (name, p), col in zip(cars.items(), (BLUE, AQUA, ORANGE)):
    gain = np.array([yaw_gain(s, p) for s in speeds])
    gain[gain < 0] = np.nan
    ax.plot(speeds * 3.6, gain, color=col, label=name)
ax.axvline(v_ch * 3.6, color=BLUE, lw=1, ls=":")
ax.axvline(v_crit * 3.6, color=ORANGE, lw=1, ls=":")
ax.text(v_ch * 3.6 + 2, 8, "characteristic\nspeed", color=MUTED, fontsize=9)
ax.text(v_crit * 3.6 + 2, 52, "critical speed", color=MUTED, fontsize=9)
ax.set(xlabel="speed (km/h)", ylabel="yaw rate per rad of steer (1/s)", ylim=(0, 60), xlim=(0, 200),
       title=f"Weak rear grip: the oversteer car's response runs away at {v_crit * 3.6:.0f} km/h")
ax.legend(loc="upper left")
save(fig, OUT, "lab4_yaw_gain.png")


# ---------------------------------------------------------------------------
heading("Part D - kinematic vs dynamic bicycle, 1 deg of steer held")
D1 = math.radians(1.0)
r_kin = CAR.wheelbase / math.tan(D1)
paths = {}
for kph in (10, 100):
    v = kph / 3.6
    t_end = 20.0 if kph == 100 else 60.0
    o = simulate(CAR, v, lambda t, x: D1, t_end)
    radius = v / o[-1, 2]
    paths[kph] = o
    print(f"  {kph:3d} km/h: dynamic model turns on a {radius:5.0f} m circle; the kinematic model "
          f"(no tyre slip, R = L/tan d) says {r_kin:.0f} m")
    if kph == 10:
        chk.less("at 10 km/h both models agree within 2 %", abs(radius / r_kin - 1) * 100, 2.0, " %")
    else:
        chk.more("at 100 km/h the understeering car runs much wider", radius / r_kin, 1.5)
        chk.near("dynamic radius = (L + K_us v^2)/d", radius,
                 (CAR.wheelbase + k_us * v * v) / D1, 0.01 * radius, " m")


# ---------------------------------------------------------------------------
heading("Part E - a lane change at 80 km/h with a look-ahead steering controller")
LANE = 3.5
LOOK_S = 1.0                         # look 1 second ahead, like a driver
look = V * LOOK_S
eff_wheelbase = CAR.wheelbase + k_us * V * V


def lane_ref(x_pos):
    """Target lateral position: a smooth S from the right lane to the left lane around X = 80 m."""
    return LANE / (1.0 + math.exp(-(x_pos - 80.0) / 12.0))


def look_ahead_steer(t, x):
    """Aim at the lane centre 1 s ahead: steer in proportion to where the car would be off there.
    Gain 2 L_eff / d^2 comes from pure pursuit: the circle that reaches a point d ahead, e to the side."""
    vy, r, psi, xg, yg = x
    y_pred = yg + look * math.sin(psi)
    err = lane_ref(xg + look) - y_pred
    return max(-0.1, min(0.1, 2.0 * eff_wheelbase / look ** 2 * err))


lc = simulate(CAR, V, look_ahead_steer, 10.0)
y_final, y_max = lc[-1, 5], np.max(lc[:, 5])
ay_max = np.max(np.abs(lc[:, 7]))
print(f"  ends {y_final:.3f} m to the side (target {LANE} m), at most {y_max - LANE:+.3f} m past the lane centre")
print(f"  largest sideways acceleration {ay_max:.2f} m/s^2, largest road-wheel angle "
      f"{math.degrees(np.max(np.abs(lc[:, 6]))):.2f} deg")
chk.less("lane change ends on the new lane centre", abs(y_final - LANE), 0.05, " m")
chk.less("no wobble past the lane centre", y_max - LANE, 0.2, " m")
chk.less("comfortable: sideways acceleration below 4 m/s^2", ay_max, 4.0, " m/s^2")

fig, (a1, a2) = plt.subplots(1, 2, figsize=(10.5, 3.9))
for kph, col in ((10, AQUA), (100, ORANGE)):
    o = paths[kph]
    keep = o[:, 4] <= 300
    a1.plot(o[keep, 4], o[keep, 5], color=col, label=f"dynamic, {kph} km/h")
th = np.linspace(0, 300 / r_kin, 200)
a1.plot(r_kin * np.sin(th), r_kin * (1 - np.cos(th)), color=TARGET, ls="--", lw=1, label="kinematic, any speed")
a1.set(xlabel="X (m)", ylabel="Y (m)", title="1 deg of steer: 100 km/h runs wide", aspect="equal",
       xlim=(0, 300), ylim=(0, 300))
a1.legend(loc="upper left", fontsize=9)
xs = np.linspace(0, lc[-1, 4], 300)
a2.plot(xs, [lane_ref(x) for x in xs], color=TARGET, ls="--", lw=1, label="target lane centre")
a2.plot(lc[:, 4], lc[:, 5], color=BLUE, label="car (dynamic model)")
a2.set(xlabel="X (m)", ylabel="Y (m)", title=f"Lane change at 80 km/h: peak {ay_max:.1f} m/s^2")
a2.legend(loc="lower right", fontsize=9)
fig.tight_layout()
save(fig, OUT, "lab4_paths.png")

sys.exit(chk.finish())
