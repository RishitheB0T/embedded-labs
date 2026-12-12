#!/usr/bin/env python3
"""
Lab 3 - PID cruise control: what P, I and D do, how to tune them, how far you can trust them.

Plain idea: the controller looks at the gap between the set speed and the
real speed every 10 ms and decides the throttle. Tuning means choosing the
three numbers Kp, Ki and Kd so the car gets there quickly, does not
overshoot much, holds speed up a hill and keeps working when the real car
is a bit different from the model.

Parts:
  A  P alone always leaves a gap; adding I closes it (a 6 % hill)
  B  tuning by pole placement on Lab 2's transfer function, and what virtual-ecu's gains mean
  C  stability margins: the Bode plot, phase margin, and how much delay the loop can take
  D  integrator windup on a big set-speed jump, and three ways to handle it
  E  the D term and a noisy speed sensor
  F  the Ziegler-Nichols recipe, for comparison

Run:  python3 lab3_pid/lab3_pid.py
"""
import collections
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np                                  # noqa: E402
from scipy import signal                            # noqa: E402

from common.check import Checker, heading, out_dir  # noqa: E402
from common.pid import PID                          # noqa: E402
from common.plotstyle import AQUA, BLUE, GRID, MUTED, ORANGE, TARGET, plt, save   # noqa: E402
from common.vehicle import KPH_PER_MPS, Car, CarParams, trim_throttle_pct           # noqa: E402

chk = Checker("lab3")
OUT = out_dir()
P = CarParams()
DT = 0.01                    # the ECU's 10 ms task
BRAKE_GAIN = 0.4             # like virtual-ecu: effort -100..0 % becomes brake 0..40 %

# Lab 2's result: near 80 km/h, speed/throttle = K / ((T s + 1)(0.3 s + 1))
V0 = 80 / KPH_PER_MPS
B_DRAG = P.air_density * P.drag_area_m2 * V0
K = KPH_PER_MPS * (P.max_drive_force_n / 100.0) / B_DRAG     # 10.23 km/h per %
T = P.mass_kg / B_DRAG                                       # 85.2 s
TAU = P.engine_tau_s
U_TRIM = trim_throttle_pct(V0, 0.0, P)


def drive(pid, scenario, t_end, v0_kph=80.0, noise_kph=0.0, seed=1, preload=True,
          ramp_kph_s=None, ff_pct_per_mps2=0.0):
    """Closed loop on the full (nonlinear) car: every 10 ms read speed, run the PID, apply throttle/brake.

    ramp_kph_s: move the PID's target toward the set speed at this rate (a rate limiter)
    ff_pct_per_mps2: feedforward, extra throttle for the acceleration the ramp plans
    (virtual-ecu uses 6 km/h per s and 30 % per m/s^2)."""
    car = Car(P, speed_mps=v0_kph / KPH_PER_MPS)
    pid.reset(trim_throttle_pct(car.v, 0.0, P) if preload else 0.0)   # cruise was already holding speed
    rng = np.random.default_rng(seed)
    n = int(round(t_end / DT))
    log = np.zeros((n, 5))
    target = v0_kph
    for k in range(n):
        t = k * DT
        set_kph, grade = scenario(t)
        prev = target
        if ramp_kph_s is None:
            target = set_kph
        else:
            step = ramp_kph_s * DT
            target = min(target + step, set_kph) if target < set_kph else max(target - step, set_kph)
        ff = ff_pct_per_mps2 * (target - prev) / KPH_PER_MPS / DT if ramp_kph_s else 0.0
        measured = car.kph + (rng.normal(0.0, noise_kph) if noise_kph else 0.0)
        effort = min(100.0, max(-100.0, pid.update(target, measured, DT) + ff))
        throttle, brake = (effort, 0.0) if effort >= 0 else (0.0, -effort * BRAKE_GAIN)
        car.step(throttle, brake, grade, DT)
        log[k] = (t + DT, car.kph, set_kph, throttle, brake)
    return log


def plant_tf(delay_pade=None):
    num, den = [K], np.polymul([T, 1.0], [TAU, 1.0])
    return np.array(num, float), np.array(den, float)


def loop_response(kp, ki, w, delay_s=0.0):
    """L(jw) = C(jw) * G(jw) * e^(-jw*delay): evaluate the loop at each frequency w."""
    s = 1j * w
    c = kp + ki / s
    g = K / ((T * s + 1) * (TAU * s + 1))
    return c * g * np.exp(-s * delay_s)


def margins(kp, ki, delay_s=0.0):
    """Crossover frequency, phase margin (deg), gain margin (x) and phase-crossover frequency."""
    w = np.logspace(-3, 2, 200000)
    L = loop_response(kp, ki, w, delay_s)
    mag, ph = np.abs(L), np.unwrap(np.angle(L))
    ic = np.argmax(mag < 1.0)
    wc = w[ic]
    pm = 180.0 + np.degrees(ph[ic])
    below = np.where(ph < -np.pi)[0]
    if len(below):
        i180 = below[0]
        return wc, pm, 1.0 / mag[i180], w[i180]
    return wc, pm, math.inf, math.nan


def linear_loop(kp, ki, delay_s, t_end=40.0, ref=1.0):
    """The linear plant at 10 ms (exact ZOH discretisation) with a delay buffer on the throttle."""
    ss = signal.cont2discrete(signal.tf2ss(*plant_tf()), DT, method="zoh")
    ad, bd, cd = ss[0], ss[1].ravel(), ss[2].ravel()
    x = np.zeros(len(ad))
    integ = 0.0
    buf = collections.deque([0.0] * max(int(round(delay_s / DT)), 0))
    n = int(round(t_end / DT))
    y = np.zeros(n)
    for k in range(n):
        y[k] = cd @ x
        e = ref - y[k]
        integ += ki * e * DT
        buf.append(kp * e + integ)
        u = buf.popleft()
        x = ad @ x + bd * u
    return np.arange(n) * DT, y


# ---------------------------------------------------------------------------
heading("Part A - P alone leaves a gap; I closes it")
hill = lambda t: (80.0, 6.0 if 20.0 <= t < 45.0 else 0.0)        # noqa: E731
KP_DESIGN, KI_DESIGN = 8.23, 2.08                                  # from part B, rounded
log_p = drive(PID(KP_DESIGN, 0.0), hill, 70.0, preload=False)
log_pi = drive(PID(KP_DESIGN, KI_DESIGN), hill, 70.0)


def at(log, t):
    return log[np.argmin(np.abs(log[:, 0] - t)), 1]


gap_flat, gap_hill = 80 - at(log_p, 19.9), 80 - at(log_p, 44.9)
print(f"  P only (Kp = {KP_DESIGN}): settles {gap_flat:.2f} km/h low on the flat and {gap_hill:.2f} km/h low on the hill.")
print(f"  Why: P only pushes when there is an error. Holding 80 km/h needs {U_TRIM:.1f} % throttle,")
print(f"  so it needs an error of {U_TRIM:.1f} / {KP_DESIGN} = {U_TRIM / KP_DESIGN:.2f} km/h to make it.")
dip = 80 - np.min(log_pi[(log_pi[:, 0] > 20) & (log_pi[:, 0] < 45), 1])
print(f"  PI (Ki = {KI_DESIGN}): dips {dip:.2f} km/h when the hill starts, then back to "
      f"{at(log_pi, 44.9):.2f} km/h before the hill ends.")
chk.near("P-only gap on the flat = trim throttle / Kp", gap_flat, U_TRIM / KP_DESIGN, 0.05, " km/h")
chk.near("P-only gap on the 6 % hill = hill throttle / Kp", gap_hill,
         trim_throttle_pct(V0, 6.0, P) / KP_DESIGN, 0.15, " km/h")
chk.less("PI is back on 80 km/h before the hill ends", abs(80 - at(log_pi, 44.9)), 0.05, " km/h")
chk.less("PI dip on the 6 % hill", dip, 3.0, " km/h")

fig, ax = plt.subplots(figsize=(7.5, 3.8))
ax.axvspan(20, 45, color=GRID, alpha=0.6, lw=0)
ax.text(21, 80.35, "6 % hill", color=MUTED)
ax.plot(log_p[:, 0], log_p[:, 1], color=ORANGE, label=f"P only, Kp = {KP_DESIGN}")
ax.plot(log_pi[:, 0], log_pi[:, 1], color=BLUE, label=f"PI, Kp = {KP_DESIGN}, Ki = {KI_DESIGN}")
ax.axhline(80, color=TARGET, ls="--", lw=1)
ax.set(xlabel="time (s)", ylabel="speed (km/h)", ylim=(75.5, 80.8),
       title=f"P alone sags {gap_hill:.1f} km/h on the hill; PI climbs back to 80")
ax.legend(loc="lower right")
save(fig, OUT, "lab3_p_vs_pi.png")


# ---------------------------------------------------------------------------
heading("Part B - tuning by pole placement")
# Ignore the fast engine lag: plant = K/(T s + 1). With a PI controller the
# closed loop's denominator is  T s^2 + (1 + K Kp) s + K Ki.
# Choose where its roots ("poles") should be: s^2 + 2 zeta wn s + wn^2.
ZETA, WN = 1.0, 0.5
kp = (2 * ZETA * WN * T - 1) / K
ki = WN ** 2 * T / K
print(f"  target poles: zeta = {ZETA}, wn = {WN} rad/s (both at s = -{WN}, settles in about 4/(zeta*wn) = {4/(ZETA*WN):.0f} s)")
print(f"  Kp = (2 zeta wn T - 1)/K = {kp:.2f} % per km/h     Ki = wn^2 T / K = {ki:.2f} % per km/h per s")
cl_den = np.polyadd(np.polymul([T, 1.0], [1.0, 0.0]), [K * kp, K * ki])
pl = np.roots(cl_den)
print(f"  check: closed-loop poles without the engine lag = {np.round(pl.real, 4)}")
chk.near("pole placement puts the poles at -wn", float(np.max(pl.real)), -WN, 1e-3, " rad/s")
chk.near("designed Kp", kp, KP_DESIGN, 0.01)
chk.near("designed Ki", ki, KI_DESIGN, 0.01)
cl_full = np.roots(np.polyadd(np.polymul(np.polymul([T, 1.0], [TAU, 1.0]), [1.0, 0.0]), [K * kp, K * ki]))
print(f"  with the 0.3 s engine lag the poles move a little: {np.round(cl_full, 3)}")

t_lin, y_lin = linear_loop(kp, ki, 0.0, t_end=30.0, ref=10.0)
log_step = drive(PID(kp, ki), lambda t: (90.0, 0.0), 30.0)
os_lin = (np.max(y_lin) - 10.0) / 10.0 * 100
os_nl = (np.max(log_step[:, 1]) - 90.0) / 10.0 * 100
print(f"  +10 km/h step: overshoot {os_lin:.1f} % on the linear model, {os_nl:.1f} % on the full car.")
print(f"  The poles have no overshoot (zeta = 1), but the PI adds a zero at s = -Ki/Kp = {-ki/kp:.2f}:")
print("  a kick on the way up.")
chk.near("linear model predicts the full car's step overshoot", os_nl, os_lin, 2.0, " %")
print("  The fix virtual-ecu uses: ramp the target instead of jumping it, and add feedforward,")
print("  the throttle the planned acceleration needs (30 % per m/s^2), so the PI only corrects.")
os_ramp = {}
for rate in (6.0, 2.0):
    log_r = drive(PID(kp, ki), lambda t: (90.0, 0.0), 30.0, ramp_kph_s=rate, ff_pct_per_mps2=30.0)
    os_ramp[rate] = (np.max(log_r[:, 1]) - 90.0) / 10.0 * 100
    print(f"  ramp {rate:.0f} km/h per s + feedforward: overshoot {os_ramp[rate]:.1f} %")
chk.less("a 2 km/h/s ramp with feedforward cuts the overshoot below 5 %", os_ramp[2.0], 5.0, " %")

wn_v = math.sqrt(K * 1.6 / T)
zeta_v = (1 + K * 8.0) / (2 * wn_v * T)
print(f"  virtual-ecu's hand-tuned Kp = 8, Ki = 1.6 put the poles at wn = {wn_v:.2f} rad/s, zeta = {zeta_v:.2f}:")
print("  almost the same design, found by trial in the SIL test.")
chk.near("virtual-ecu gains correspond to wn", wn_v, 0.44, 0.01, " rad/s")


# ---------------------------------------------------------------------------
heading("Part C - stability margins and delay")
# Real loops have delay: the 10 ms task, the CAN message, the engine's torque build-up.
DELAY = 0.10
wc, pm, gm, w180 = margins(kp, ki, DELAY)
delay_margin = math.radians(pm) / wc
print(f"  loop with {DELAY:.2f} s of delay: crosses 0 dB at wc = {wc:.2f} rad/s, phase margin {pm:.1f} deg,")
print(f"  gain margin {gm:.1f}x ({20*math.log10(gm):.1f} dB) at {w180:.2f} rad/s")
print(f"  extra delay it can take = phase margin / wc = {math.radians(pm):.3f} rad / {wc:.2f} rad/s = {delay_margin:.2f} s")
chk.more("phase margin above the usual 45 deg target", pm, 45.0, " deg")
chk.more("gain margin above the usual 6 dB target", 20 * math.log10(gm), 6.0, " dB")
growth = {}
for factor in (0.8, 1.2):
    tt, yy = linear_loop(kp, ki, DELAY + factor * delay_margin, t_end=60.0)
    early = np.max(np.abs(yy[(tt > 5) & (tt < 20)] - 1))
    late = np.max(np.abs(yy[tt > 45] - 1))
    growth[factor] = (tt, yy)
    print(f"  extra delay {factor * delay_margin:.2f} s ({factor:.1f} x margin): wobble {early:.2f} early, {late:.2f} late")
    if factor < 1:
        chk.true("80 % of the delay margin: still stable", late < early)
    else:
        chk.true("120 % of the delay margin: unstable", late > early)

w = np.logspace(-2, 1.5, 600)
L = loop_response(kp, ki, w, DELAY)
fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.5, 5.4), sharex=True)
a1.semilogx(w, 20 * np.log10(np.abs(L)), color=BLUE)
a1.axhline(0, color=TARGET, lw=1, ls="--")
a1.axvline(wc, color=MUTED, lw=1, ls=":")
a1.annotate(f"gain margin {20*math.log10(gm):.0f} dB", xy=(w180, -20 * math.log10(gm)),
            xytext=(w180 * 0.08, -45), arrowprops={"arrowstyle": "->", "color": MUTED}, color=MUTED)
a1.set(ylabel="gain (dB)", title=f"Phase margin {pm:.0f} deg: the loop can take {delay_margin:.1f} s more delay")
a2.semilogx(w, np.degrees(np.unwrap(np.angle(L))), color=ORANGE)
a2.axhline(-180, color=TARGET, lw=1, ls="--")
a2.axvline(wc, color=MUTED, lw=1, ls=":")
a2.annotate(f"phase margin {pm:.0f} deg", xy=(wc, -180 + pm), xytext=(wc * 2.2, -100),
            arrowprops={"arrowstyle": "->", "color": MUTED}, color=MUTED)
a2.set(xlabel="frequency (rad/s)", ylabel="phase (deg)", ylim=(-300, -60))
fig.tight_layout()
save(fig, OUT, "lab3_bode.png")

fig, ax = plt.subplots(figsize=(7.5, 3.6))
ax.plot(*growth[0.8], color=BLUE, label=f"{0.8 * delay_margin:.2f} s extra delay: settles")
ax.plot(*growth[1.2], color=ORANGE, label=f"{1.2 * delay_margin:.2f} s extra delay: grows")
ax.axhline(1, color=TARGET, ls="--", lw=1)
ax.set(xlabel="time (s)", ylabel="speed / set speed change", ylim=(-1, 3),
       title="Past the delay margin the same PI loop oscillates and grows")
ax.legend(loc="upper left")
save(fig, OUT, "lab3_delay.png")


# ---------------------------------------------------------------------------
heading("Part D - integrator windup: set speed jumps from 30 to 100 km/h")
jump = lambda t: (100.0, 0.0)        # noqa: E731
runs = {}
for mode in ("none", "clamp", "conditional"):
    log = drive(PID(kp, ki, anti_windup=mode), jump, 60.0, v0_kph=30.0)
    over = np.max(log[:, 1]) - 100
    runs[mode] = (log, over)
    print(f"  anti-windup = {mode:11s}: peak {np.max(log[:, 1]):6.1f} km/h, overshoot {over:5.1f} km/h")
chk.true("windup: no protection overshoots most",
         runs["none"][1] > runs["clamp"][1] > runs["conditional"][1])
chk.less("conditional integration (virtual-ecu) keeps the overshoot small", runs["conditional"][1], 2.0, " km/h")

fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.5, 5.4), sharex=True, gridspec_kw={"height_ratios": [1.6, 1]})
for mode, col, lab in (("none", ORANGE, "no protection"), ("clamp", AQUA, "I bucket capped at 100 %"),
                       ("conditional", BLUE, "stop adding while saturated")):
    log, over = runs[mode]
    a1.plot(log[:, 0], log[:, 1], color=col, label=f"{lab}: +{over:.1f} km/h")
    a2.plot(log[:, 0], log[:, 3] - log[:, 4], color=col)
a1.axhline(100, color=TARGET, ls="--", lw=1)
a1.set(ylabel="speed (km/h)", title="Windup: a full I bucket overshoots by "
       f"{runs['none'][1]:.0f} km/h")
a1.legend(loc="lower right")
a2.set(xlabel="time (s)", ylabel="throttle - brake (%)")
fig.tight_layout()
save(fig, OUT, "lab3_windup.png")


# ---------------------------------------------------------------------------
heading("Part E - the D term and a noisy speed sensor (0.3 km/h of jitter)")
flat = lambda t: (80.0, 0.0)          # noqa: E731
jitter = {}
for label, kd, dtau in (("Kd = 0", 0.0, 0.1), ("Kd = 2, filtered", 2.0, 0.1), ("Kd = 2, raw", 2.0, 0.0)):
    log = drive(PID(kp, ki, kd, d_filter_tau_s=dtau), flat, 30.0, noise_kph=0.3, seed=3)
    effort = log[:, 3] - log[:, 4]
    jitter[label] = (log, np.std(effort[500:]), np.std(log[500:, 1]))
    print(f"  {label:16s}: throttle jitter {jitter[label][1]:5.2f} %, speed wobble {jitter[label][2]:.3f} km/h")
chk.more("raw D turns sensor noise into throttle noise (x5 or more)",
         jitter["Kd = 2, raw"][1] / jitter["Kd = 0"][1], 5.0)
chk.less("the D filter removes most of it", jitter["Kd = 2, filtered"][1], jitter["Kd = 2, raw"][1] / 2)

fig, axs = plt.subplots(3, 1, figsize=(7.5, 5.2), sharex=True, sharey=True)
for ax, (label, col) in zip(axs, (("Kd = 0", BLUE), ("Kd = 2, filtered", AQUA), ("Kd = 2, raw", ORANGE))):
    log, sd, _ = jitter[label]
    ax.plot(log[:, 0], log[:, 3] - log[:, 4], color=col, lw=0.9)
    ax.set_title(f"{label}: throttle jitter {sd:.1f} %", fontsize=10.5, fontweight="normal")
    ax.set(ylim=(-45, 60))
axs[1].set_ylabel("throttle - brake (%)")
axs[2].set_xlabel("time (s)")
fig.suptitle("D amplifies sensor noise into the throttle", x=0.01, ha="left", fontweight="bold")
fig.tight_layout()
save(fig, OUT, "lab3_noise.png")


# ---------------------------------------------------------------------------
heading("Part F - the Ziegler-Nichols recipe (1942), for comparison")
# P only: raise Kp until the loop rings forever. That gain is Ku, the ring's period Tu.
_, _, gm_p, w180_p = margins(1.0, 1e-12, DELAY)
ku, tu = gm_p, 2 * math.pi / w180_p
kp_zn, ki_zn = 0.45 * ku, 0.45 * ku / (tu / 1.2)
print(f"  with {DELAY} s delay: ultimate gain Ku = {ku:.1f}, period Tu = {tu:.2f} s")
print(f"  ZN PI rules: Kp = 0.45 Ku = {kp_zn:.1f}, Ti = Tu/1.2 -> Ki = {ki_zn:.1f}")
t_zn, y_zn = linear_loop(kp_zn, ki_zn, DELAY, t_end=20.0)
t_pp, y_pp = linear_loop(kp, ki, DELAY, t_end=20.0)
os_zn = (np.max(y_zn) - 1) * 100
os_pp = (np.max(y_pp) - 1) * 100
print(f"  step overshoot: Ziegler-Nichols {os_zn:.0f} %, pole placement {os_pp:.0f} %")
print(f"  ZN asks for {kp_zn:.0f} % throttle per km/h of error: far too nervous for a car. It is a")
print("  starting point for factory loops, not a final tuning.")
chk.more("Ziegler-Nichols is much more aggressive than the pole-placement design", os_zn, 2 * os_pp, " %")

sys.exit(chk.finish())
