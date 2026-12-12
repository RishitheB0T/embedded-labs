#!/usr/bin/env python3
"""
Lab 1 - Transfer functions, block diagrams, step response and stability.

Plain idea: a transfer function is a short formula that says how a part of
the car turns an input signal into an output signal over time. Write each
part as one, join them like Lego (series, feedback), and you can predict how
the whole loop behaves before you simulate a single second.

    s      means "rate of change" (d/dt)      1/s  means "add up over time"
    1/(0.3s + 1)  = the engine lag: follows its input, 63 % of the way after 0.3 s

Parts:
  A  the engine lag as a transfer function: step response, time constant, pole
  B  a cruise loop built from blocks: closed-loop formula, gain vs overshoot,
     and the same loop in a mini Simulink (common/minisim.py)
  C  a second-order system: a quarter-car suspension, damping ratio and overshoot
  D  stability: add a sensor filter, raise the gain, watch the loop go unstable

Run:  python3 lab1_transfer_functions/lab1_tf.py      (plots go to out/)
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np                     # noqa: E402
from scipy import signal               # noqa: E402

from common import minisim as ms       # noqa: E402
from common.check import Checker, heading, out_dir   # noqa: E402
from common.plotstyle import AQUA, BLUE, MUTED, ORANGE, TARGET, plt, save   # noqa: E402

chk = Checker("lab1")
OUT = out_dir()


# ---------------------------------------------------------------------------
# Small helpers. MATLAB has these built in (series, feedback, pole, stepinfo);
# writing them yourself shows there is no magic inside.
# A transfer function here is a pair of polynomial coefficient lists:
#   num = [b0, b1, ...], den = [a0, a1, ...], highest power of s first.
#   Example: 1/(0.3s + 1)  ->  num=[1], den=[0.3, 1]
# ---------------------------------------------------------------------------
def series(*parts):
    """Blocks in a row: multiply the transfer functions (numerators together, denominators together)."""
    num, den = np.array([1.0]), np.array([1.0])
    for n, d in parts:
        num, den = np.polymul(num, n), np.polymul(den, d)
    return num, den


def feedback(forward, back=([1.0], [1.0])):
    """Negative feedback loop: T = G / (1 + G*H).

    Why: the output is y = G*e and the error is e = r - H*y.
    Put one into the other: y = G*(r - H*y)  ->  y*(1 + G*H) = G*r  ->  y/r = G/(1 + G*H).
    With polynomials G = nG/dG and H = nH/dH this becomes
    T = nG*dH / (dG*dH + nG*nH).
    """
    ng, dg = forward
    nh, dh = back
    return np.polymul(ng, dh), np.polyadd(np.polymul(dg, dh), np.polymul(ng, nh))


def poles(tf_pair):
    """Poles = the values of s that make the denominator zero."""
    return np.roots(tf_pair[1])


def step_info(t, y, final=None):
    """Rise time (10 % to 90 %), overshoot (%), 2 % settling time and peak time."""
    yf = y[-1] if final is None else final
    t10 = t[np.argmax(y >= 0.1 * yf)]
    t90 = t[np.argmax(y >= 0.9 * yf)]
    peak = np.max(y)
    overshoot = max(0.0, (peak - yf) / yf * 100.0)
    outside = np.where(np.abs(y - yf) > 0.02 * abs(yf))[0]
    settle = t[outside[-1] + 1] if len(outside) and outside[-1] + 1 < len(t) else t[0]
    return {"rise": t90 - t10, "overshoot": overshoot, "settling": settle, "peak_time": t[np.argmax(y)]}


def step_response(tf_pair, t_end, n=4001):
    t = np.linspace(0.0, t_end, n)
    t, y = signal.step(signal.TransferFunction(*tf_pair), T=t)
    return t, y


# ---------------------------------------------------------------------------
heading("Part A - the engine lag is a first-order transfer function: 1/(0.3s + 1)")
TAU = 0.30
engine = ([1.0], [TAU, 1.0])
t, y = step_response(engine, 2.0, 2001)
y_tau = np.interp(TAU, t, y)
y_3tau = np.interp(3 * TAU, t, y)
p_engine = poles(engine)[0]
print(f"  command jumps from 0 to 1. After tau = {TAU} s the force is at {y_tau:.3f} (63 % of the way),")
print(f"  after 3*tau = {3*TAU:.1f} s at {y_3tau:.3f}. The pole is at s = {p_engine:.3f}:")
print(f"  the leftover gap shrinks like e^({p_engine:.2f} t).")
chk.near("first-order step at t = tau is 1 - 1/e", y_tau, 1 - np.exp(-1), 0.002)
chk.near("first-order step at t = 3 tau is 95 %", y_3tau, 0.950, 0.002)
chk.near("pole of 1/(0.3s+1) is -1/tau", p_engine, -1 / TAU, 1e-9, " 1/s")

fig, ax = plt.subplots(figsize=(7.5, 3.6))
ax.plot(t, y, color=BLUE, label="engine force / command")
ax.axhline(1.0, color=TARGET, lw=1, ls="--", label="command")
ax.plot([TAU, TAU, 0], [0, y_tau, y_tau], color=MUTED, lw=1, ls=":")
ax.annotate(f"63 % after tau = {TAU} s", xy=(TAU, y_tau), xytext=(0.55, 0.45),
            arrowprops={"arrowstyle": "->", "color": MUTED}, color=MUTED)
ax.set(xlabel="time (s)", ylabel="fraction of the command", ylim=(0, 1.08),
       title="The engine lag reaches 63 % of a step after one time constant")
ax.legend(loc="lower right")
save(fig, OUT, "lab1_first_order.png")


# ---------------------------------------------------------------------------
heading("Part B - a cruise loop from blocks: P gain -> engine lag -> car -> feedback")
# The car, ignoring air drag: 1 % throttle = 50 N = 0.0333 m/s^2 = 0.12 km/h per second.
# Adding up acceleration over time gives speed, so the car is an integrator: 0.12/s.
CAR_GAIN = 50.0 / 1500.0 * 3.6          # km/h per second, per % throttle
car = ([CAR_GAIN], [1.0, 0.0])
print(f"  car (no drag) = {CAR_GAIN:.2f}/s : 1 % throttle adds {CAR_GAIN:.2f} km/h every second")

results = {}
for kp in (5.0, 20.0, 100.0):
    loop = feedback(series(([kp], [1.0]), engine, car))
    pl = poles(loop)
    # Closed loop denominator: 0.3 s^2 + s + 0.12 Kp  ->  s^2 + 2*zeta*wn*s + wn^2
    wn = np.sqrt(CAR_GAIN * kp / TAU)
    zeta = (1.0 / TAU) / (2 * wn)
    t, y = step_response(loop, 12.0)
    info = step_info(t, y, 1.0)
    results[kp] = (t, y, pl, zeta, wn, info)
    shape = "no overshoot" if zeta >= 1 else f"overshoot {info['overshoot']:.1f} %"
    print(f"  Kp = {kp:5.0f}: poles {np.round(pl, 2)}, zeta = {zeta:.2f}, wn = {wn:.2f} rad/s, "
          f"rise {info['rise']:.2f} s, {shape}")
    if zeta < 1:
        predicted = 100 * np.exp(-zeta * np.pi / np.sqrt(1 - zeta ** 2))
        chk.near(f"Kp={kp:.0f}: simulated overshoot matches exp(-zeta*pi/sqrt(1-zeta^2))",
                 info["overshoot"], predicted, 0.5, " %")
chk.true("more gain -> faster rise (Kp 100 rises faster than Kp 5)",
         results[100.0][5]["rise"] < results[5.0][5]["rise"])
chk.near("zero steady-state error: the car itself integrates", results[20.0][1][-1], 1.0, 0.002)

# The same loop drawn as blocks and run by the mini Simulink (Kp = 20, 10 km/h step).
ref = ms.Step("set speed change", height=10.0, at=0.0)
err = ms.Sum("error", "+-")
ctrl = ms.Gain("P controller", 20.0)
eng = ms.FirstOrderLag("engine lag", tau=TAU)
acc = ms.Gain("car: km/h per s per %", CAR_GAIN)
spd = ms.Integrator("car: speed")
scope = ms.Scope("scope")
err.connect(ref, spd)          # feedback arrow: speed goes back into the sum
ctrl.connect(err)
eng.connect(ctrl)
acc.connect(eng)
spd.connect(acc)
scope.connect(spd)
diagram = ms.Diagram([scope, spd, acc, eng, ctrl, err, ref])   # any order: the tool sorts them
print("  mini Simulink run order:", " -> ".join(b.name for b in diagram.blocks))
diagram.run(t_end=12.0, dt=0.001)
t_ms, y_ms = np.array(scope.t), np.array(scope.data)
t20, y20 = results[20.0][0], results[20.0][1] * 10.0
max_diff = np.max(np.abs(np.interp(t20, t_ms, y_ms) - y20))
print(f"  block diagram vs transfer function, largest difference: {max_diff:.4f} km/h")
chk.less("mini Simulink matches the closed-loop transfer function", max_diff, 0.05, " km/h")

try:
    a = ms.Sum("sum", "+-")
    g = ms.Gain("gain", 2.0)
    a.connect(ref, g)
    g.connect(a)
    ms.Diagram([a, g, ref])
    chk.true("a loop with no memory block is refused", False)
except ms.AlgebraicLoopError as e:
    print(f"  as expected: {e}")
    chk.true("a loop with no memory block is refused (algebraic loop)", True)

fig, (a1, a2) = plt.subplots(1, 2, figsize=(10.5, 3.9), gridspec_kw={"width_ratios": [1.7, 1]})
for kp, col in zip((5.0, 20.0, 100.0), (AQUA, BLUE, ORANGE)):
    t, y, pl, zeta, wn, info = results[kp]
    a1.plot(t, 10 * y, color=col, label=f"Kp = {kp:.0f}")
    a2.plot(pl.real, pl.imag, "x", color=col, ms=10, mew=2.2, label=f"Kp = {kp:.0f}")
a1.axhline(10, color=TARGET, ls="--", lw=1)
a1.set(xlabel="time (s)", ylabel="speed change (km/h)", xlim=(0, 6),
       title="More gain: faster, but it overshoots")
a1.legend(loc="lower right")
a2.axvline(0, color=TARGET, lw=1)
a2.axhline(0, color=MUTED, lw=0.8)
a2.set(xlabel="real part (decay rate)", ylabel="imaginary part (wobble)", xlim=(-4, 0.5),
       title="Where the poles sit")
a2.legend(loc="lower left", fontsize=9)
fig.tight_layout()
save(fig, OUT, "lab1_gain_and_poles.png")


# ---------------------------------------------------------------------------
heading("Part C - a second-order system: one corner of the car on its spring and damper")
M_Q = 1500.0 / 4          # a quarter of the car's mass, kg
K_SPRING = 20000.0        # N/m
F_STEP = 100 * 9.81       # a 100 kg passenger sits down at this corner: 981 N
wn = np.sqrt(K_SPRING / M_Q)
print(f"  natural frequency wn = sqrt(k/m) = {wn:.2f} rad/s = {wn/2/np.pi:.2f} Hz (car bodies bounce at 1 to 1.5 Hz)")
susp = {}
for zeta in (0.1, 0.3, 0.7):
    c = 2 * zeta * np.sqrt(K_SPRING * M_Q)
    body = ([1.0], [M_Q, c, K_SPRING])           # x/F = 1/(m s^2 + c s + k)
    t, y = step_response(body, 3.0, 6001)
    y_mm = y * F_STEP * 1000                     # body sinks, in mm
    info = step_info(t, y_mm, F_STEP / K_SPRING * 1000)
    predicted = 100 * np.exp(-zeta * np.pi / np.sqrt(1 - zeta ** 2))
    wd = wn * np.sqrt(1 - zeta ** 2)
    susp[zeta] = (t, y_mm)
    print(f"  zeta = {zeta}: damper c = {c:6.0f} N.s/m, overshoot {info['overshoot']:5.1f} % "
          f"(formula {predicted:5.1f} %), peak after {info['peak_time']:.3f} s (formula pi/wd = {np.pi/wd:.3f} s)")
    if zeta == 0.3:
        chk.near("suspension overshoot at zeta 0.3 matches the formula", info["overshoot"], predicted, 0.5, " %")
        chk.near("suspension peak time is pi / damped frequency", info["peak_time"], np.pi / wd, 0.005, " s")
        chk.near("static sag = F/k", y_mm[-1], F_STEP / K_SPRING * 1000, 0.5, " mm")
chk.near("natural frequency sqrt(k/m)", wn, 7.303, 0.01, " rad/s")

fig, ax = plt.subplots(figsize=(7.5, 3.6))
for zeta, col, lab in ((0.1, ORANGE, "0.1 worn-out damper"), (0.3, BLUE, "0.3 comfort car"),
                       (0.7, AQUA, "0.7 firm sports car")):
    ax.plot(susp[zeta][0], susp[zeta][1], color=col, label=f"zeta = {lab}")
ax.axhline(F_STEP / K_SPRING * 1000, color=TARGET, ls="--", lw=1)
ax.set(xlabel="time (s)", ylabel="body sinks (mm)",
       title="Less damping: the body keeps bouncing after the passenger sits down")
ax.legend(loc="upper right")
save(fig, OUT, "lab1_suspension.png")


# ---------------------------------------------------------------------------
heading("Part D - stability: a speed-sensor filter 1/(0.1s + 1) and too much gain")
sensor = ([1.0], [0.1, 1.0])


def closed_with_sensor(kp):
    return feedback(series(([kp], [1.0]), engine, car), sensor)


def max_real_pole(kp):
    return np.max(poles(closed_with_sensor(kp)).real)


# Search for the gain where the poles cross into the right half (bisection).
lo, hi = 1.0, 1000.0
for _ in range(60):
    mid = 0.5 * (lo + hi)
    lo, hi = (mid, hi) if max_real_pole(mid) < 0 else (lo, mid)
k_crit = 0.5 * (lo + hi)
# Routh-Hurwitz on 0.03 s^3 + 0.4 s^2 + s + 0.12 Kp: stable while 0.4 * 1 > 0.03 * 0.12 Kp
k_routh = 0.4 / (0.03 * CAR_GAIN)
w_cross = np.sqrt(1 / 0.03)
pc = poles(closed_with_sensor(k_crit))
print(f"  poles cross the imaginary axis at Kp = {k_crit:.1f} (Routh-Hurwitz formula: {k_routh:.1f})")
print(f"  there the loop rings forever at {np.max(pc.imag):.2f} rad/s (formula sqrt(1/0.03) = {w_cross:.2f})")
chk.near("critical gain from poles equals the Routh-Hurwitz limit", k_crit, k_routh, 0.2)
chk.near("oscillation frequency at the limit", np.max(pc.imag), w_cross, 0.01, " rad/s")

curves = {}
for kp in (90.0, 130.0):
    t, y = step_response(closed_with_sensor(kp), 8.0, 8001)
    curves[kp] = (t, y)
    early = np.max(np.abs(y[(t > 0.5) & (t < 2.5)] - 1))
    late = np.max(np.abs(y[(t > 6.0)] - 1))
    print(f"  Kp = {kp:.0f}: max real pole {max_real_pole(kp):+.3f}; wobble early {early:.2f}, late {late:.2f}")
    if kp < k_crit:
        chk.true("Kp = 90 is stable: the wobble dies out", late < early and max_real_pole(kp) < 0)
    else:
        chk.true("Kp = 130 is unstable: the wobble grows", late > early and max_real_pole(kp) > 0)

fig, ax = plt.subplots(figsize=(7.5, 3.6))
ax.plot(curves[90.0][0], 10 * curves[90.0][1], color=BLUE, label="Kp = 90: stable, rings and settles")
ax.plot(curves[130.0][0], 10 * curves[130.0][1], color=ORANGE, label="Kp = 130: unstable, grows")
ax.axhline(10, color=TARGET, ls="--", lw=1)
ax.set(xlabel="time (s)", ylabel="speed change (km/h)", ylim=(-15, 35),
       title=f"Past Kp = {k_crit:.0f} the loop with a sensor filter goes unstable")
ax.legend(loc="upper left")
save(fig, OUT, "lab1_stability.png")

sys.exit(chk.finish())
