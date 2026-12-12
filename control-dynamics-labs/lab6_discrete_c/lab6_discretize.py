#!/usr/bin/env python3
"""
Lab 6 - From the model to ECU code: discretise the PI, generate C, test it on the PC and on a Cortex-M3.

Plain idea: an ECU cannot do smooth calculus. It wakes up every 10 ms, reads
the speed, does a few multiplications and additions, and sleeps again. So
the controller from Lab 3 has to become a recipe for "every 10 ms":
a difference equation. Then we write it as C, the way code generators such
as Simulink Embedded Coder do, and prove the C does exactly what the model
does, first on the PC (SIL) and then on the target processor (PIL).

    MIL  model in the loop      the Python controller (float64)
    SIL  software in the loop   the generated C, compiled for the PC, called from Python (ctypes)
    PIL  processor in the loop  the same C, compiled for a Cortex-M3, run in QEMU

Parts:
  A  from s to z: three ways to discretise C(s) = Kp + Ki/s at 10 ms
  B  how slow can the ECU task be? sample time against stability
  C  generate the C code (float, and fixed point for chips without a floating-point unit)
  D  SIL: back-to-back tests of the C against the Python model, open loop and closed loop
  E  fixed point: bit-exact against its Python twin, and how close to float it drives
  F  PIL: the same code on a Cortex-M3 in QEMU, bit for bit, with instruction counts

Run:  python3 lab6_discrete_c/lab6_discretize.py
Needs gcc (parts D, E). Part F needs arm-none-eabi-gcc, qemu-system-arm and the
mcu-qemu-labs folder next to this one (set MCU_DIR otherwise); it is skipped if missing.
"""
import ctypes
import math
import os
import pathlib
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np                                  # noqa: E402
from scipy import signal                            # noqa: E402

from common.check import Checker, heading, out_dir  # noqa: E402
from common.plotstyle import AQUA, BLUE, ORANGE, TARGET, plt, save   # noqa: E402
from common.vehicle import KPH_PER_MPS, Car, CarParams, trim_throttle_pct   # noqa: E402

chk = Checker("lab6")
OUT = pathlib.Path(out_dir())
HERE = pathlib.Path(__file__).resolve().parent
GEN = HERE / "gen"
MCU_DIR = pathlib.Path(os.environ.get("MCU_DIR", HERE.parents[1] / "mcu-qemu-labs"))
P = CarParams()

# The design from Lab 3 (pole placement on Lab 2's linear model), see common/design.py
from common.design import KI, KP, K, T, V0   # noqa: E402
TS = 0.01
PLANT = ([K], np.polymul([T, 1.0], [P.engine_tau_s, 1.0]))


# ---------------------------------------------------------------------------
heading("Part A - from s to z: the PI as a difference equation")
print(f"  design from Lab 3: C(s) = Kp + Ki/s = ({KP:.4f} s + {KI:.4f}) / s, sampled every Ts = {TS} s")
print("  z means 'one sample later'. A method replaces s with an expression in z:")
methods = {"forward Euler": "euler", "backward Euler": "backward_diff", "Tustin (trapezoid)": "bilinear"}
coef = {}
for name, how in methods.items():
    num, den, _ = signal.cont2discrete(([KP, KI], [1.0, 0.0]), TS, method=how)
    num = np.ravel(num)
    num = num / den[0]
    den = den / den[0]
    b0, b1 = (num[-2], num[-1]) if len(num) >= 2 else (num[0], 0.0)
    coef[name] = (b0, b1)
    print(f"  {name:19s} u[k] = u[k-1] + {b0:8.5f} e[k] {b1:+9.5f} e[k-1]      (den {np.round(den, 6)})")
b0_t, b1_t = coef["Tustin (trapezoid)"]
chk.near("Tustin b0 = Kp + Ki Ts/2", b0_t, KP + KI * TS / 2, 1e-9)
chk.near("Tustin b1 = Ki Ts/2 - Kp", b1_t, KI * TS / 2 - KP, 1e-9)
chk.near("backward Euler b0 = Kp + Ki Ts", coef["backward Euler"][0], KP + KI * TS, 1e-9)
print("  At 10 ms the three differ only in the 4th digit: this controller is slow next to 100 Hz.")
print("  The generated code uses the 'positional' form: P part + a separate integral, so the")
print("  anti-windup can stop the integral alone. Same numbers, easier to protect.")


# ---------------------------------------------------------------------------
heading("Part B - how slow can the ECU task be?")


def discrete_loop(ts):
    gn, gd, _ = signal.cont2discrete(PLANT, ts, method="zoh")
    cn, cd, _ = signal.cont2discrete(([KP, KI], [1.0, 0.0]), ts, method="bilinear")
    gn, cn = np.trim_zeros(np.ravel(gn), "f"), np.ravel(cn)
    num = np.polymul(cn, gn)
    den = np.polyadd(np.polymul(cd, gd), num)
    return num, den


def max_pole(ts):
    return float(np.max(np.abs(np.roots(discrete_loop(ts)[1]))))


lo, hi = 0.01, 10.0
for _ in range(60):
    mid = 0.5 * (lo + hi)
    lo, hi = (mid, hi) if max_pole(mid) < 1.0 else (lo, mid)
ts_crit = 0.5 * (lo + hi)
print(f"  discrete closed loop (plant held between samples + Tustin PI) goes unstable at Ts = {ts_crit:.2f} s")
cont = signal.TransferFunction(np.polymul([KP, KI], PLANT[0]),
                               np.polyadd(np.polymul([1.0, 0.0], PLANT[1]), np.polymul([KP, KI], PLANT[0])))
t_c, y_c = signal.step(cont, T=np.linspace(0, 25, 2501))
steps = {}
print("  (a discrete loop is stable when every pole lies inside the circle of radius 1)")
for ts in (0.01, 0.5, 1.0, 2.0, 3.0):
    num, den = discrete_loop(ts)
    n = int(round(25 / ts)) + 1
    _, yd = signal.dlsim((num, den, ts), np.ones(n))
    steps[ts] = (np.arange(n) * ts, np.ravel(yd))
    state = "stable" if max_pole(ts) < 1 else "UNSTABLE"
    print(f"  Ts = {ts:5.2f} s: largest pole radius {max_pole(ts):.3f} ({state}), "
          f"overshoot {(np.max(yd) - 1) * 100:7.1f} %")
over_10ms = (np.max(steps[0.01][1]) - 1) * 100
print(f"  continuous design: overshoot {(np.max(y_c) - 1) * 100:.1f} %. At 10 ms the ECU matches it to "
      f"{abs(over_10ms - (np.max(y_c) - 1) * 100):.2f} percentage points.")
print(f"  Rule of thumb: sample at least 10x faster than the loop's bandwidth (~1 rad/s, 0.16 Hz here).")
print(f"  10 ms is far more than cruise control needs; a motor current loop needs 10 to 100 us.")
chk.near("10 ms discrete loop matches the continuous overshoot", over_10ms, (np.max(y_c) - 1) * 100, 0.5, " pp")
chk.more("instability needs a sample time far above 10 ms", ts_crit, 0.5, " s")
chk.true("a 3 s task makes the loop unstable", max_pole(3.0) > 1.0)

fig, ax = plt.subplots(figsize=(7.5, 3.8))
ax.plot(t_c, y_c, color=TARGET, lw=1, ls="--", label="continuous design")
for ts, col in ((0.01, BLUE), (0.5, AQUA), (1.0, ORANGE), (2.0, "#6a4ce2")):
    tt, yy = steps[ts]
    ax.step(tt, yy, where="post", color=col, lw=1.6, label=f"Ts = {ts:g} s")
ax.set(xlabel="time (s)", ylabel="speed / set speed change", ylim=(0, 2.6),
       title=f"10 ms matches the design; slower tasks overshoot, and past {ts_crit:.1f} s it is unstable")
ax.legend(loc="upper right")
save(fig, OUT, "lab6_sample_time.png")


# ---------------------------------------------------------------------------
heading("Part C - generate the C code")


def q16(x):
    """Fixed point Q16.16: store x as the integer nearest to x * 65536."""
    return int(round(x * 65536))


GEN.mkdir(exist_ok=True)
stamp = f"Kp = {KP:.6f} % per km/h, Ki = {KI:.6f} % per km/h per s, Tustin, Ts = {TS} s"
header_f = f"""/*
 * speed_pi.h - GENERATED by lab6_discrete_c/lab6_discretize.py. Do not edit by hand:
 * change the design and generate again (Simulink Embedded Coder works the same way).
 * {stamp}
 *
 * The same four ingredients appear in real generated code:
 *   P  parameters (calibration values a tool can change without recompiling)
 *   DW "discrete work": the memory the controller keeps between steps
 *   U  inputs,  Y outputs
 */
#ifndef SPEED_PI_H
#define SPEED_PI_H

typedef float real32_T;     /* Embedded Coder names its types like this: real32_T, int32_T, boolean_T */

#define SPEED_PI_TS_S 0.01f /* call SpeedPi_step every 10 ms */

typedef struct {{ real32_T kp; real32_T ki_ts_half; real32_T out_min; real32_T out_max; }} SpeedPi_P;
typedef struct {{ real32_T integ; real32_T e_prev; }} SpeedPi_DW;
typedef struct {{ real32_T set_kph; real32_T speed_kph; }} SpeedPi_U;
typedef struct {{ real32_T effort_pct; }} SpeedPi_Y;   /* > 0 throttle, < 0 brake request */

extern const SpeedPi_P SpeedPi_P_default;

void SpeedPi_init(SpeedPi_DW *dw, real32_T initial_output);
void SpeedPi_step(const SpeedPi_P *p, SpeedPi_DW *dw, const SpeedPi_U *u, SpeedPi_Y *y);

#endif /* SPEED_PI_H */
"""
source_f = f"""/*
 * speed_pi.c - GENERATED by lab6_discrete_c/lab6_discretize.py. Do not edit by hand.
 * {stamp}
 * Without saturation it computes u[k] = u[k-1] + {b0_t:.5f} e[k] {b1_t:+.5f} e[k-1].
 */
#include "speed_pi.h"

const SpeedPi_P SpeedPi_P_default = {{
    {KP:.9g}f,   /* kp: % per km/h                   */
    {KI * TS / 2:.9g}f, /* ki_ts_half = Ki * Ts / 2         */
    -100.0f,      /* out_min: strongest brake request */
    100.0f        /* out_max: full throttle           */
}};

static real32_T clamp(real32_T x, real32_T lo, real32_T hi)
{{
    return (x < lo) ? lo : ((x > hi) ? hi : x);
}}

void SpeedPi_init(SpeedPi_DW *dw, real32_T initial_output)
{{
    dw->integ = initial_output;   /* bumpless start: begin from the current throttle */
    dw->e_prev = 0.0f;
}}

void SpeedPi_step(const SpeedPi_P *p, SpeedPi_DW *dw, const SpeedPi_U *u, SpeedPi_Y *y)
{{
    real32_T e = u->set_kph - u->speed_kph;
    real32_T p_term = p->kp * e;
    /* Tustin integrator: add the area of the trapezoid between the last two errors */
    real32_T integ_new = dw->integ + p->ki_ts_half * (e + dw->e_prev);
    real32_T unsat = p_term + integ_new;

    /* anti-windup: refuse the new integral only if it pushes a saturated output further */
    if (!((unsat > p->out_max && e > 0.0f) || (unsat < p->out_min && e < 0.0f))) {{
        dw->integ = integ_new;
    }}
    dw->integ = clamp(dw->integ, p->out_min, p->out_max);
    dw->e_prev = e;
    y->effort_pct = clamp(p_term + dw->integ, p->out_min, p->out_max);
}}
"""
header_q = f"""/*
 * speed_pi_q16.h - GENERATED by lab6_discrete_c/lab6_discretize.py. Do not edit by hand.
 * The same PI in fixed point, for a microcontroller without a floating-point unit
 * (such as the Cortex-M3 in the MCU labs).
 *
 * Q16.16: a number is stored as an int32 counting 1/65536ths: 1.0 -> 65536, -2.5 -> -163840.
 * Range +/-32768, step 0.0000153. Java bridge: like keeping money as a long number of cents.
 */
#ifndef SPEED_PI_Q16_H
#define SPEED_PI_Q16_H

#include <stdint.h>

typedef int32_t q16_T;

typedef struct {{ q16_T kp; q16_T ki_ts_half; q16_T out_min; q16_T out_max; }} SpeedPiQ_P;
typedef struct {{ q16_T integ; q16_T e_prev; }} SpeedPiQ_DW;

extern const SpeedPiQ_P SpeedPiQ_P_default;

void  SpeedPiQ_init(SpeedPiQ_DW *dw, q16_T initial_output);
q16_T SpeedPiQ_step(const SpeedPiQ_P *p, SpeedPiQ_DW *dw, q16_T set_kph, q16_T speed_kph);

#endif /* SPEED_PI_Q16_H */
"""
source_q = f"""/*
 * speed_pi_q16.c - GENERATED by lab6_discrete_c/lab6_discretize.py. Do not edit by hand.
 * {stamp}
 */
#include "speed_pi_q16.h"

const SpeedPiQ_P SpeedPiQ_P_default = {{
    {q16(KP)},     /* kp         = {KP:.6f} */
    {q16(KI * TS / 2)},        /* ki_ts_half = {KI * TS / 2:.6f} (rounding makes it {q16(KI * TS / 2) / 65536:.6f}) */
    {q16(-100.0)},  /* out_min    = -100.0 */
    {q16(100.0)}    /* out_max    = 100.0 */
}};

/* a * b: the 64-bit product has 32 fraction bits; add half and shift 16 to round back to Q16.16.
 * (>> on a negative number is an arithmetic shift with GCC and Arm compilers.) */
static q16_T q16_mul(q16_T a, q16_T b)
{{
    int64_t prod = (int64_t)a * (int64_t)b;
    return (q16_T)((prod + 32768) >> 16);
}}

static q16_T q16_sat(int64_t x, int64_t lo, int64_t hi)
{{
    return (q16_T)((x < lo) ? lo : ((x > hi) ? hi : x));
}}

void SpeedPiQ_init(SpeedPiQ_DW *dw, q16_T initial_output)
{{
    dw->integ = initial_output;
    dw->e_prev = 0;
}}

q16_T SpeedPiQ_step(const SpeedPiQ_P *p, SpeedPiQ_DW *dw, q16_T set_kph, q16_T speed_kph)
{{
    q16_T e = set_kph - speed_kph;
    q16_T p_term = q16_mul(p->kp, e);
    int64_t integ_new = (int64_t)dw->integ + q16_mul(p->ki_ts_half, e + dw->e_prev);
    int64_t unsat = (int64_t)p_term + integ_new;

    if (!((unsat > p->out_max && e > 0) || (unsat < p->out_min && e < 0))) {{
        dw->integ = q16_sat(integ_new, INT32_MIN, INT32_MAX);
    }}
    dw->integ = q16_sat(dw->integ, p->out_min, p->out_max);
    dw->e_prev = e;
    return q16_sat((int64_t)p_term + dw->integ, p->out_min, p->out_max);
}}
"""
for name, text in (("speed_pi.h", header_f), ("speed_pi.c", source_f),
                   ("speed_pi_q16.h", header_q), ("speed_pi_q16.c", source_q)):
    (GEN / name).write_text(text)
    print(f"  wrote {GEN.relative_to(HERE.parent) / name}")


# ---------------------------------------------------------------------------
class SpeedPiModel:
    """MIL: the discrete controller in Python, double precision."""

    def __init__(self, initial=0.0, kp=KP, ki=KI):
        self.kp, self.k2, self.integ, self.e_prev = kp, ki * TS / 2, initial, 0.0

    def step(self, set_kph, speed_kph):
        e = set_kph - speed_kph
        p_term = self.kp * e
        integ_new = self.integ + self.k2 * (e + self.e_prev)
        unsat = p_term + integ_new
        if not ((unsat > 100.0 and e > 0) or (unsat < -100.0 and e < 0)):
            self.integ = integ_new
        self.integ = min(100.0, max(-100.0, self.integ))
        self.e_prev = e
        return min(100.0, max(-100.0, p_term + self.integ))


class SpeedPiQModel:
    """The fixed-point controller in Python integers: must match the C bit for bit."""
    KP_Q, K2_Q, LO, HI = q16(KP), q16(KI * TS / 2), q16(-100.0), q16(100.0)

    def __init__(self, initial_q=0):
        self.integ, self.e_prev = initial_q, 0

    def step(self, set_q, speed_q):
        e = set_q - speed_q
        p_term = (self.KP_Q * e + 32768) >> 16
        integ_new = self.integ + ((self.K2_Q * (e + self.e_prev) + 32768) >> 16)
        unsat = p_term + integ_new
        if not ((unsat > self.HI and e > 0) or (unsat < self.LO and e < 0)):
            self.integ = max(-2 ** 31, min(2 ** 31 - 1, integ_new))
        self.integ = max(self.LO, min(self.HI, self.integ))
        self.e_prev = e
        return max(self.LO, min(self.HI, p_term + self.integ))


heading("Part D - SIL: the generated C, compiled for the PC, called from Python")
gcc = shutil.which("gcc") or shutil.which("cc")
if not gcc:
    print("  SKIP: no C compiler found")
    sys.exit(chk.finish())
lib_path = OUT / "libspeed_pi.so"
cmd = [gcc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", f"-I{GEN}",
       str(GEN / "speed_pi.c"), str(GEN / "speed_pi_q16.c"), "-o", str(lib_path)]
def _short(arg):
    """Print paths relative to the current folder, so the log reads the same on every machine."""
    for flag in ("-I", ""):
        if arg.startswith(flag + "/"):
            return flag + os.path.relpath(arg[len(flag):])
    return arg


print("  " + " ".join([pathlib.Path(cmd[0]).name] + [_short(c) for c in cmd[1:]]))
subprocess.run(cmd, check=True)


class P_(ctypes.Structure):
    _fields_ = [("kp", ctypes.c_float), ("ki_ts_half", ctypes.c_float),
                ("out_min", ctypes.c_float), ("out_max", ctypes.c_float)]


class DW_(ctypes.Structure):
    _fields_ = [("integ", ctypes.c_float), ("e_prev", ctypes.c_float)]


class U_(ctypes.Structure):
    _fields_ = [("set_kph", ctypes.c_float), ("speed_kph", ctypes.c_float)]


class Y_(ctypes.Structure):
    _fields_ = [("effort_pct", ctypes.c_float)]


class DWQ_(ctypes.Structure):
    _fields_ = [("integ", ctypes.c_int32), ("e_prev", ctypes.c_int32)]


lib = ctypes.CDLL(str(lib_path))           # Java bridge: like loading a native library for JNI
lib.SpeedPi_init.argtypes = [ctypes.POINTER(DW_), ctypes.c_float]
lib.SpeedPi_step.argtypes = [ctypes.POINTER(P_), ctypes.POINTER(DW_), ctypes.POINTER(U_), ctypes.POINTER(Y_)]
lib.SpeedPiQ_init.argtypes = [ctypes.POINTER(DWQ_), ctypes.c_int32]
lib.SpeedPiQ_step.argtypes = [ctypes.c_void_p, ctypes.POINTER(DWQ_), ctypes.c_int32, ctypes.c_int32]
lib.SpeedPiQ_step.restype = ctypes.c_int32
params_c = P_.in_dll(lib, "SpeedPi_P_default")
params_q = ctypes.addressof(ctypes.c_int32.in_dll(lib, "SpeedPiQ_P_default"))


class SpeedPiC:
    """SIL: the same controller, but every step runs the compiled C."""

    def __init__(self, initial=0.0):
        self.dw, self.u, self.y = DW_(), U_(), Y_()
        lib.SpeedPi_init(ctypes.byref(self.dw), initial)

    def step(self, set_kph, speed_kph):
        self.u.set_kph, self.u.speed_kph = set_kph, speed_kph
        lib.SpeedPi_step(ctypes.byref(params_c), ctypes.byref(self.dw), ctypes.byref(self.u), ctypes.byref(self.y))
        return self.y.effort_pct


class SpeedPiQC:
    def __init__(self, initial_q=0):
        self.dw = DWQ_()
        lib.SpeedPiQ_init(ctypes.byref(self.dw), initial_q)

    def step(self, set_q, speed_q):
        return lib.SpeedPiQ_step(params_q, ctypes.byref(self.dw), set_q, speed_q)


# D1: open-loop test vectors: a recorded drive plus random jumps that hit the limits
rng = np.random.default_rng(42)


def make_vectors():
    sets, speeds = [], []
    car, ctl = Car(P, speed_mps=V0), SpeedPiModel()
    for k in range(1500):                     # 15 s of a real closed-loop drive with a hill
        set_kph = 80.0 if k < 300 else 90.0
        grade = 6.0 if 700 <= k < 1100 else 0.0
        sets.append(set_kph)
        speeds.append(car.kph)
        eff = ctl.step(set_kph, car.kph)
        car.step(max(eff, 0.0), max(-eff, 0.0) * 0.4, grade, TS)
    for _ in range(500):                      # random jumps: saturation and anti-windup
        sets.append(float(rng.uniform(30, 130)))
        speeds.append(float(rng.uniform(0, 160)))
    f32 = lambda a: np.array(a, dtype=np.float32)   # noqa: E731
    return f32(sets), f32(speeds)


vec_set, vec_speed = make_vectors()
n_vec = len(vec_set)
mil, sil = SpeedPiModel(), SpeedPiC()
out_mil = np.array([mil.step(float(s), float(v)) for s, v in zip(vec_set, vec_speed)])
out_sil = np.array([sil.step(float(s), float(v)) for s, v in zip(vec_set, vec_speed)], dtype=np.float32)
d1 = float(np.max(np.abs(out_mil - out_sil)))
print(f"  open loop: {n_vec} input pairs (15 s of driving + 500 random jumps). Largest MIL-SIL difference "
      f"{d1:.2e} % (float32 rounding)")
chk.less("SIL matches MIL on every test vector", d1, 1e-3, " %")


def closed_loop(make_ctrl, quantise=False, t_end=60.0):
    """The Lab 3 hill scenario: 80 km/h, 6 % hill from 20 s to 40 s, set speed 90 km/h at 45 s."""
    car = Car(P, speed_mps=V0)
    u0 = trim_throttle_pct(V0, 0.0, P)
    ctl = make_ctrl(q16(u0) if quantise else u0)
    speeds = []
    for k in range(int(round(t_end / TS))):
        t = k * TS
        set_kph = 80.0 if t < 45 else 90.0
        grade = 6.0 if 20 <= t < 40 else 0.0
        if quantise:
            eff = ctl.step(q16(set_kph), q16(car.kph)) / 65536.0
        else:
            eff = ctl.step(set_kph, car.kph)
        car.step(max(eff, 0.0), max(-eff, 0.0) * 0.4, grade, TS)
        speeds.append(car.kph)
    return np.arange(1, len(speeds) + 1) * TS, np.array(speeds)


t0 = time.perf_counter()
tt, v_mil = closed_loop(SpeedPiModel)
_, v_sil = closed_loop(SpeedPiC)
d2 = float(np.max(np.abs(v_mil - v_sil)))
print(f"  closed loop with the car (60 s, hill, set-speed change): largest speed difference {d2:.2e} km/h")
chk.less("closed loop: SIL drives the car like MIL", d2, 0.01, " km/h")


# ---------------------------------------------------------------------------
heading("Part E - fixed point (Q16.16): bit-exact twin, and how close to float it drives")
vq_set = [q16(float(x)) for x in vec_set]
vq_speed = [q16(float(x)) for x in vec_speed]
qm, qc = SpeedPiQModel(), SpeedPiQC()
out_qm = [qm.step(a, b) for a, b in zip(vq_set, vq_speed)]
out_qc = [qc.step(a, b) for a, b in zip(vq_set, vq_speed)]
mismatch = sum(a != b for a, b in zip(out_qm, out_qc))
print(f"  Python integer model vs C on {n_vec} vectors: {mismatch} differences")
chk.true("fixed-point C is bit-exact with its Python model", mismatch == 0, f"{mismatch} mismatches")
dq = float(np.max(np.abs(np.array(out_qm) / 65536.0 - out_mil)))
print(f"  fixed point vs float64 model on the same vectors: largest difference {dq:.4f} %")
_, v_q = closed_loop(SpeedPiQC, quantise=True)
d3 = float(np.max(np.abs(v_q - v_mil)))
print(f"  closed loop: fixed point drives the car within {d3:.4f} km/h of the float model")
chk.less("fixed-point output within 0.05 % of float", dq, 0.05, " %")
chk.less("fixed-point closed loop within 0.05 km/h of float", d3, 0.05, " km/h")

fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.5, 5.2), sharex=True, gridspec_kw={"height_ratios": [1.5, 1]})
a1.plot(tt, v_mil, color=TARGET, lw=3.0, alpha=0.35, label="MIL: Python model")
a1.plot(tt, v_sil, color=BLUE, lw=1.2, label="SIL: generated C (float)")
a1.plot(tt, v_q, color=ORANGE, lw=1.0, ls="--", label="SIL: generated C (Q16.16)")
a1.set(ylabel="speed (km/h)", title="Model and generated code drive the car the same way")
a1.legend(loc="upper left", fontsize=9)
a2.plot(tt, (v_sil - v_mil) * 1000, color=BLUE, label="float C - model")
a2.plot(tt, (v_q - v_mil) * 1000, color=ORANGE, label="Q16.16 C - model")
a2.set(xlabel="time (s)", ylabel="difference (m km/h)")
a2.legend(loc="upper left", fontsize=9)
fig.tight_layout()
save(fig, OUT, "lab6_mil_sil.png")


# ---------------------------------------------------------------------------
heading("Part F - PIL: the same code on a Cortex-M3 (QEMU lm3s6965evb)")
arm_gcc, qemu = shutil.which("arm-none-eabi-gcc"), shutil.which("qemu-system-arm")
mcu_common = MCU_DIR / "common"
if not (arm_gcc and qemu and (mcu_common / "linker.ld").exists()):
    print(f"  SKIP: needs arm-none-eabi-gcc, qemu-system-arm and {mcu_common}")
    sys.exit(chk.finish())

pil_dir = OUT / "pil"
pil_dir.mkdir(exist_ok=True)
with open(pil_dir / "vectors.h", "w") as f:
    f.write("/* vectors.h - GENERATED test vectors for the PIL run. */\n#include <stdint.h>\n")
    f.write(f"#define N_VECTORS {n_vec}u\n")
    f.write("static const real32_T vec_set_kph[N_VECTORS] = {\n" +
            ",\n".join(f"{float(x):.9e}f" for x in vec_set) + "};\n")
    f.write("static const real32_T vec_speed_kph[N_VECTORS] = {\n" +
            ",\n".join(f"{float(x):.9e}f" for x in vec_speed) + "};\n")
    f.write("static const q16_T vecq_set_kph[N_VECTORS] = {\n" + ",\n".join(map(str, vq_set)) + "};\n")
    f.write("static const q16_T vecq_speed_kph[N_VECTORS] = {\n" + ",\n".join(map(str, vq_speed)) + "};\n")

cpu = ["-mcpu=cortex-m3", "-mthumb"]
cflags = cpu + ["-O2", "-g", "-std=c11", "-Wall", "-Wextra", "-ffreestanding", "-fno-common",
                "-ffunction-sections", "-fdata-sections", "-fno-tree-loop-distribute-patterns",
                f"-I{GEN}", f"-I{pil_dir}", f"-I{mcu_common}"]
elf = pil_dir / "pil.elf"
cmd = [arm_gcc] + cflags + [str(HERE / "pil" / "pil_main.c"), str(GEN / "speed_pi.c"),
                            str(GEN / "speed_pi_q16.c"), str(mcu_common / "startup.c"),
                            str(mcu_common / "uart.c"), "-nostdlib", f"-T{mcu_common / 'linker.ld'}",
                            "-Wl,--gc-sections", f"-Wl,-Map={pil_dir / 'pil.map'}", "-lgcc", "-o", str(elf)]
subprocess.run(cmd, check=True)
sizes = {}
for src in ("speed_pi.c", "speed_pi_q16.c"):
    obj = pil_dir / src.replace(".c", ".o")
    subprocess.run([arm_gcc] + cflags + ["-c", str(GEN / src), "-o", str(obj)], check=True)
    txt = subprocess.run(["arm-none-eabi-size", str(obj)], capture_output=True, text=True, check=True).stdout
    sizes[src] = int(txt.splitlines()[1].split()[0])
print(f"  built {elf.relative_to(OUT.parent)}; controller code in flash: float {sizes['speed_pi.c']} bytes "
      f"(+ the soft-float library), fixed point {sizes['speed_pi_q16.c']} bytes")

proc = subprocess.Popen([qemu, "-M", "lm3s6965evb", "-display", "none", "-monitor", "none",
                         "-serial", "stdio", "-icount", "shift=0", "-kernel", str(elf)],
                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace")
lines, deadline = [], time.time() + 60
try:
    for line in proc.stdout:
        line = line.strip()
        lines.append(line)
        if line == "PIL done" or time.time() > deadline:
            break
finally:
    proc.kill()
    proc.wait()
data = [ln.split() for ln in lines if len(ln.split()) == 2 and len(ln.split()[0]) == 8]
ticks = next((ln.split() for ln in lines if ln.startswith("ticks")), None)
pil_f = np.array([int(a, 16) for a, _ in data], dtype=np.uint32).view(np.float32)
pil_q = np.array([int(b, 16) for _, b in data], dtype=np.uint32).view(np.int32)
print(f"  QEMU printed {len(data)} results (expected {n_vec})")
chk.true("PIL ran every vector", len(data) == n_vec and lines and lines[-1] == "PIL done")
if len(data) == n_vec:
    same_f = int(np.sum(pil_f.view(np.uint32) == out_sil.view(np.uint32)))
    same_q = int(np.sum(pil_q == np.array(out_qc, dtype=np.int32)))
    print(f"  float: {same_f} of {n_vec} outputs identical to the PC's, bit for bit")
    print(f"  fixed: {same_q} of {n_vec} outputs identical to the PC's, bit for bit")
    chk.true("PIL float results are bit-exact with SIL", same_f == n_vec)
    chk.true("PIL fixed-point results are bit-exact with SIL", same_q == n_vec)
if ticks:
    tf, tq = int(ticks[2]), int(ticks[4])
    # QEMU clocks this board's CPU at 12.5 MHz; with -icount shift=0 one instruction = 1 ns.
    instr_f, instr_q = tf * 80 / n_vec, tq * 80 / n_vec
    print(f"  about {instr_f:.0f} instructions per float step (software floating point on a chip with no FPU)")
    print(f"  about {instr_q:.0f} instructions per fixed-point step: {instr_f / max(instr_q, 1):.1f}x fewer")
    print("  (QEMU counts instructions, not real cycles; a real PIL bench measures time on the chip.)")
    chk.more("fixed point needs far fewer instructions than soft float", instr_f / max(instr_q, 1), 2.0, "x")

sys.exit(chk.finish())
