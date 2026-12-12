#!/usr/bin/env python3
"""
Lab 7 - FMI and FMUs: package the controller as a virtual ECU and co-simulate it with the plant.

Plain idea: in a big project, the car model comes from one team (or one
tool) and the ECU software from another. FMI (Functional Mock-up Interface)
is the agreed plug: each model is packed as an FMU, a zip holding a
description of its inputs and outputs plus compiled code with a fixed set of
C functions. A co-simulation master loads the FMUs and, every communication
step, passes outputs to inputs and tells each one "advance by h seconds".
That is how virtual ECU testing runs: an ECU FMU next to a plant FMU,
orchestrated by Simulink or a co-simulation platform.

    +-----------------+   speed_kph    +-----------------+
    |  VehiclePlant   | -------------> |  SpeedPI (vECU) |
    |  (virtual-ecu C)  | <------------- |  (Lab 6 C code) |
    +-----------------+  throttle,     +-----------------+
             ^           brake                 ^
             +----- master: every h seconds ---+

Parts:
  A  build two FMUs from C: the virtual-ecu plant and the Lab 6 controller (compile, add the XML, zip)
  B  look inside: the zip, the variables, and FMPy's validation
  C  test one FMU alone with simulate_fmu (a unit test for a plant FMU)
  D  co-simulate plant + controller and compare with the Python model (MIL)
  E  communication step and ordering: Gauss-Seidel vs Jacobi, 10 ms to 1 s
  F  calibrate without recompiling: change the FMU's Kp parameter

Run:  python3 lab7_fmu/lab7_cosim.py      (needs gcc, FMPy, and the virtual-ecu folder next to this one)
"""
import math
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np                                  # noqa: E402

from common.check import Checker, heading, out_dir  # noqa: E402
from common.design import KI, KP                    # noqa: E402
from common.plotstyle import AQUA, BLUE, MAGENTA, ORANGE, TARGET, plt, save   # noqa: E402
from common.vehicle import KPH_PER_MPS, Car, CarParams   # noqa: E402

chk = Checker("lab7")
OUT = pathlib.Path(out_dir())
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
VECU_DIR = pathlib.Path(os.environ.get("VECU_DIR", ROOT.parent / "virtual-ecu"))
GEN = ROOT / "lab6_discrete_c" / "gen"

try:
    from fmpy import extract, read_model_description, simulate_fmu
    from fmpy.fmi2 import FMU2Slave
    from fmpy.validation import validate_fmu
except ImportError:
    print("  SKIP: this lab needs FMPy:  pip install fmpy")
    sys.exit(2)          # 2 = skipped (make check counts it as SKIP, not FAIL)

gcc = shutil.which("gcc") or shutil.which("cc")
missing = [str(p) for p in (VECU_DIR / "fmu" / "include", GEN / "speed_pi.c") if not p.exists()]
if not gcc or missing:
    print(f"  SKIP: needs gcc, {VECU_DIR} and Lab 6's generated code (run Lab 6 first). Missing: {missing}")
    sys.exit(2)


# ---------------------------------------------------------------------------
heading("Part A - build the FMUs: compile, add the label, zip")


def build_fmu(model_id, sources, includes, xml):
    """An FMU is a zip: modelDescription.xml + binaries/<platform>/<modelIdentifier>.so"""
    stage = pathlib.Path(tempfile.mkdtemp(prefix=f"{model_id}_"))
    lib = stage / "binaries" / "linux64" / f"{model_id}.so"
    lib.parent.mkdir(parents=True)
    cmd = [gcc, "-std=c11", "-O2", "-shared", "-fPIC", "-fvisibility=default", "-Wno-unused-parameter"]
    cmd += [f"-I{i}" for i in includes] + [str(s) for s in sources] + ["-lm", "-o", str(lib)]
    subprocess.run(cmd, check=True)
    fmu = OUT / f"{model_id}.fmu"
    with zipfile.ZipFile(fmu, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(xml, "modelDescription.xml")
        z.write(lib, f"binaries/linux64/{model_id}.so")
    shutil.rmtree(stage)
    print(f"  {os.path.relpath(fmu)}: {fmu.stat().st_size / 1024:.1f} KB")
    return str(fmu)


fmi_inc = [VECU_DIR / "fmu" / "include", VECU_DIR / "fmu"]
plant_fmu = build_fmu("VehiclePlant",
                      [VECU_DIR / "fmu" / "vehicle" / "vehicle_fmu.c", VECU_DIR / "plant" / "vehicle_model.c"],
                      fmi_inc + [VECU_DIR / "plant"], VECU_DIR / "fmu" / "vehicle" / "modelDescription.xml")
ctrl_fmu = build_fmu("SpeedPI", [HERE / "speed_pi_fmu" / "speed_pi_fmu.c", GEN / "speed_pi.c"],
                     fmi_inc + [GEN], HERE / "speed_pi_fmu" / "modelDescription.xml")


# ---------------------------------------------------------------------------
heading("Part B - look inside")
with zipfile.ZipFile(ctrl_fmu) as z:
    for info in z.infolist():
        print(f"  {info.filename:34s} {info.file_size:7d} bytes")
for path in (plant_fmu, ctrl_fmu):
    md = read_model_description(path)
    print(f"  {md.modelName} (FMI {md.fmiVersion}, {'co-simulation' if md.coSimulation else 'model exchange'}):")
    for v in md.modelVariables:
        unit = f" [{v.unit}]" if v.unit else ""
        print(f"    vr {v.valueReference}: {v.name:20s} {v.causality:9s} {v.variability:10s}"
              f" start={v.start}{unit}")
    problems = validate_fmu(path)
    chk.true(f"FMPy validates {md.modelName}.fmu", not problems, "; ".join(problems) if problems else "no problems")


class Fmu:
    """Open an FMU with FMPy and read or write its variables by name."""

    def __init__(self, path, name, params=None):
        self.md = read_model_description(path)
        self.dir = extract(path)
        self.vr = {v.name: v.valueReference for v in self.md.modelVariables}
        self.slave = FMU2Slave(guid=self.md.guid, unzipDirectory=self.dir,
                               modelIdentifier=self.md.coSimulation.modelIdentifier, instanceName=name)
        self.slave.instantiate()
        self.slave.setupExperiment(startTime=0.0)
        self.slave.enterInitializationMode()
        if params:
            self.set(**params)                  # parameters are set during initialisation
        self.slave.exitInitializationMode()

    def set(self, **values):
        self.slave.setReal([self.vr[k] for k in values], [float(v) for v in values.values()])

    def get(self, *names):
        out = self.slave.getReal([self.vr[n] for n in names])
        return out if len(out) > 1 else out[0]

    def step(self, t, h):
        self.slave.doStep(currentCommunicationPoint=t, communicationStepSize=h)

    def close(self):
        self.slave.terminate()
        self.slave.freeInstance()
        shutil.rmtree(self.dir, ignore_errors=True)


probe = Fmu(ctrl_fmu, "probe")
kp_inside = probe.get("kp")
kp_label = next(v.start for v in read_model_description(ctrl_fmu).modelVariables if v.name == "kp")
probe.close()
chk.near("the label's Kp start value matches the generated code inside", kp_inside, float(kp_label), 1e-5)


# ---------------------------------------------------------------------------
heading("Part C - one FMU alone: simulate_fmu with a throttle input table")
inputs = np.array([(0.0, 0.0, 0.0, 0.0), (1.0, 0.0, 0.0, 0.0), (1.0, 60.0, 0.0, 0.0), (20.0, 60.0, 0.0, 0.0)],
                  dtype=[("time", np.float64), ("throttle_pct", np.float64), ("brake_pct", np.float64),
                         ("grade_pct", np.float64)])
res = simulate_fmu(plant_fmu, start_time=0.0, stop_time=20.0, output_interval=0.01, input=inputs,
                   output=["speed_kph"])
car = Car(CarParams())
v_py = []
for k in range(len(res["time"]) - 1):
    t = res["time"][k]
    thr = 0.0 if t < 1.0 - 1e-9 else 60.0
    for _ in range(10):                         # the FMU integrates in 1 ms sub-steps
        car.step(thr, 0.0, 0.0, 0.001)
    v_py.append(car.kph)
d_unit = float(np.max(np.abs(np.array(v_py) - res["speed_kph"][1:])))
print(f"  60 % throttle from t = 1 s: {res['speed_kph'][-1]:.2f} km/h after 20 s; "
      f"largest difference from the Python car {d_unit:.2e} km/h")
chk.less("plant FMU behaves exactly like the Python model", d_unit, 1e-6, " km/h")


# ---------------------------------------------------------------------------
heading("Part D - co-simulation: SpeedPI.fmu drives VehiclePlant.fmu")


def scenario(t):
    """Set speed 80 km/h from a standstill, a 6 % hill from 30 s to 45 s, set speed 100 km/h at 60 s."""
    return (80.0 if t < 60.0 else 100.0), (6.0 if 30.0 <= t < 45.0 else 0.0)


def cosim(h=0.01, order="gauss-seidel", t_end=90.0, params=None):
    plant, ctrl = Fmu(plant_fmu, "car"), Fmu(ctrl_fmu, "vecu", params)
    n = int(round(t_end / h))
    log = np.zeros((n, 4))
    for k in range(n):
        t = k * h
        set_kph, grade = scenario(t)
        speed = plant.get("speed_kph")
        if order == "jacobi":                   # everyone uses last step's values, then all step together
            thr, brk = ctrl.get("throttle_pct", "brake_pct")
            ctrl.set(set_speed_kph=set_kph, speed_kph=speed)
            plant.set(throttle_pct=thr, brake_pct=brk, grade_pct=grade)
            ctrl.step(t, h)
            plant.step(t, h)
        else:                                   # Gauss-Seidel: controller first, plant gets fresh outputs
            ctrl.set(set_speed_kph=set_kph, speed_kph=speed)
            ctrl.step(t, h)
            thr, brk = ctrl.get("throttle_pct", "brake_pct")
            plant.set(throttle_pct=thr, brake_pct=brk, grade_pct=grade)
            plant.step(t, h)
        log[k] = (t + h, plant.get("speed_kph"), thr, brk)
    plant.close()
    ctrl.close()
    return log


def mil(t_end=90.0):
    """The same loop in plain Python: Lab 6's discrete PI (float64) + the Python car in 1 ms steps."""
    p = CarParams()
    car = Car(p)
    car.force = 0.0
    kp_, ki_ = KP, KI
    integ, e_prev = 0.0, 0.0
    out = []
    for k in range(int(round(t_end / 0.01))):
        t = k * 0.01
        set_kph, grade = scenario(t)
        e = set_kph - car.kph
        p_term = kp_ * e
        integ_new = integ + ki_ * 0.01 / 2 * (e + e_prev)
        unsat = p_term + integ_new
        if not ((unsat > 100 and e > 0) or (unsat < -100 and e < 0)):
            integ = integ_new
        integ = min(100.0, max(-100.0, integ))
        e_prev = e
        eff = min(100.0, max(-100.0, p_term + integ))
        for _ in range(10):
            car.step(max(eff, 0.0), max(-eff, 0.0) * 0.4, grade, 0.001)
        out.append(car.kph)
    return np.array(out)


v_mil = mil()
gs = cosim()
d_cs = float(np.max(np.abs(gs[:, 1] - v_mil)))


def at(log, t):
    return log[np.argmin(np.abs(log[:, 0] - t)), 1]


dip = 80 - np.min(gs[(gs[:, 0] > 30) & (gs[:, 0] < 45), 1])
print(f"  10 ms Gauss-Seidel co-simulation, 90 s: {at(gs, 29.9):.2f} km/h before the hill, dips {dip:.2f} km/h "
      f"on it, {at(gs, 89.9):.2f} km/h at the end")
print(f"  largest difference from the Python model (MIL): {d_cs:.2e} km/h")
chk.less("co-simulation matches MIL", d_cs, 0.01, " km/h")
chk.less("holds 80 km/h before the hill", abs(at(gs, 29.9) - 80), 0.1, " km/h")
chk.less("dip on the 6 % hill", dip, 3.0, " km/h")
chk.less("reaches the new set speed of 100 km/h", abs(at(gs, 89.9) - 100), 0.2, " km/h")


# ---------------------------------------------------------------------------
heading("Part E - communication step size and ordering")
print("  Between exchanges each FMU only sees the last value it was given, so a long step")
print("  acts like a delay in the loop. Jacobi adds one more step of delay than Gauss-Seidel.")
runs = {}
for order in ("gauss-seidel", "jacobi"):
    for h in (0.01, 0.1, 0.5, 1.0):
        log = cosim(h, order)
        ref = np.interp(log[:, 0], np.arange(1, len(v_mil) + 1) * 0.01, v_mil)
        err = float(np.max(np.abs(log[:, 1] - ref)))
        swing = float(np.ptp(log[log[:, 0] >= 75, 1]))
        runs[(order, h)] = (log, err, swing)
        print(f"  {order:12s} h = {h:4.2f} s: largest error {err:6.2f} km/h, swing in the last 15 s {swing:5.2f} km/h")
chk.less("Gauss-Seidel at 0.1 s stays within 0.5 km/h of MIL", runs[("gauss-seidel", 0.1)][1], 0.5, " km/h")
chk.more("Jacobi needs a smaller step than Gauss-Seidel (error at 0.5 s)",
         runs[("jacobi", 0.5)][1], runs[("gauss-seidel", 0.5)][1])
chk.more("Jacobi at 1 s never settles: a co-simulation-made oscillation", runs[("jacobi", 1.0)][2], 5.0, " km/h")

fig, (a1, a2) = plt.subplots(2, 1, figsize=(8, 5.6), sharex=True)
a1.plot(np.arange(1, len(v_mil) + 1) * 0.01, v_mil, color=TARGET, lw=3, alpha=0.35, label="Python model (MIL)")
a1.plot(gs[:, 0], gs[:, 1], color=BLUE, lw=1.2, label="co-simulation, 10 ms")
a1.set(ylabel="speed (km/h)", title="Two FMUs, 10 ms exchanges: the same drive as the Python model")
a1.legend(loc="lower right", fontsize=9)
for (order, h), col in ((("gauss-seidel", 0.5), AQUA), (("jacobi", 0.5), ORANGE), (("jacobi", 1.0), MAGENTA)):
    log = runs[(order, h)][0]
    a2.plot(log[:, 0], log[:, 1], color=col, lw=1.3, label=f"{order}, h = {h:g} s")
a2.set(xlabel="time (s)", ylabel="speed (km/h)", ylim=(40, 125),
       title="Longer exchange steps add delay: Jacobi at 1 s oscillates")
a2.legend(loc="lower right", fontsize=9)
fig.tight_layout()
save(fig, OUT, "lab7_cosim.png")


# ---------------------------------------------------------------------------
heading("Part F - calibrate without recompiling: set the FMU's Kp parameter")
for kp_new in (4.0, 16.0):
    log = cosim(params={"kp": kp_new})
    over = np.max(log[log[:, 0] > 60, 1]) - 100
    dip_k = 80 - np.min(log[(log[:, 0] > 30) & (log[:, 0] < 45), 1])
    print(f"  kp = {kp_new:4.1f}: dips {dip_k:.2f} km/h on the hill, overshoots 100 km/h by {over:.2f} km/h")
    if kp_new == 16.0:
        chk.less("a stiffer Kp cuts the hill dip (same .fmu file, new parameter)", dip_k, dip)

sys.exit(chk.finish())
