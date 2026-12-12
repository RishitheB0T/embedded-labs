"""
Lab 1 - one controller, three rungs of the X-in-the-loop ladder.

    MIL   the Python model of the controller and the car (vecutest/mil.py)
    SIL   the real C code of the controller and the car, in-process (ctypes)
    vECU  the real ECU and plant PROGRAMS talking over the virtual CAN bus

Two ideas to take away:

1. Back-to-back test (ISO 26262-6 Table 7 calls it "back-to-back comparison
   test between model and code"): give the model and the code the same
   inputs and compare their outputs sample by sample, with a tolerance per
   signal. It catches code that drifted away from the model even when every
   requirement test still passes (see test_b2b_catches_an_unsynced_change).

2. The same requirement check runs on every rung. Each rung up adds real
   effects (bus delays, 0.01 km/h signal steps, task timing) and costs more
   time, which is why the fast rungs run on every commit.

Results land in results/lab1/ (CSV traces and a JSON summary for the page).
"""
import csv
import json
import subprocess
import sys
import time

import pytest

from vecutest import config, mil, sil

STEP = 0.01
SECONDS = 130.0


def events(*timeline):
    table = {round(t / STEP): change for t, change in timeline}
    return lambda t: table.get(round(t / STEP), {})


# The drive both sides get: set 80, a 6 % hill, lower to 60, brake, re-engage at 100.
STIMULUS = events((0, dict(switch=True, set=80.0)), (40, dict(grade=6.0)), (70, dict(grade=0.0, set=60.0)),
                  (100, dict(brake=True)), (101, dict(brake=False, switch=False)),
                  (102, dict(switch=True, set=100.0)))

# How far apart model and code may be. Both use 64-bit maths, so the limit is
# tight; it is not zero because a*b/c and a*(b/c) can differ in the last digit.
TOLERANCE = {"speed": 1e-6, "target": 1e-6, "throttle": 1e-6, "brake": 1e-6, "state": 0}


def compare(model_rows, code_rows):
    """Per signal: biggest difference, when it happened, first time over tolerance."""
    report = {}
    for sig, tol in TOLERANCE.items():
        worst, t_worst, first = 0.0, 0.0, None
        for m, c in zip(model_rows, code_rows):
            d = abs(m[sig] - c[sig])
            if d > worst:
                worst, t_worst = d, m["t"]
            if first is None and d > tol:
                first = m["t"]
        report[sig] = {"max_dev": worst, "at_s": round(t_worst, 2), "first_over_tol_s": first, "tol": tol}
    return report


def save(name, data):
    out = config.RESULTS_DIR / "lab1"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.json").write_text(json.dumps(data, indent=2))
    return out


def save_csv(name, model_rows, code_rows):
    out = config.RESULTS_DIR / "lab1" / f"{name}.csv"
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "mil_speed", "sil_speed", "mil_throttle", "sil_throttle", "mil_brake", "sil_brake"])
        for m, c in list(zip(model_rows, code_rows))[::10]:
            w.writerow([f"{m['t']:.2f}", f"{m['speed']:.4f}", f"{c['speed']:.4f}", f"{m['throttle']:.3f}",
                        f"{c['throttle']:.3f}", f"{m['brake']:.3f}", f"{c['brake']:.3f}"])


@pytest.mark.level("mil-sil")
@pytest.mark.req("REQ-CC-004", "REQ-CC-005", "REQ-CC-013")
def test_model_and_code_agree(lib):
    model = mil.closed_loop(STIMULUS, SECONDS, start_kph=30.0)
    code = sil.closed_loop(lib, STIMULUS, SECONDS, start_kph=30.0)
    report = compare(model, code)
    save("b2b_report", report)
    save_csv("b2b_trace", model, code)
    for sig, r in report.items():
        print(f"  {sig:9s} max deviation {r['max_dev']:.3g} at t={r['at_s']} s (tolerance {r['tol']})")
    assert all(r["first_over_tol_s"] is None for r in report.values()), report


@pytest.mark.level("mil-sil")
def test_b2b_catches_an_unsynced_change():
    """Build a copy of the C code where someone changed the ramp from 6 to
    7 km/h per second but forgot the model. Every Lab 2 requirement test
    still passes with that copy (try it: make mutants). Back-to-back does not."""
    root = config.LAB_ROOT
    folder = subprocess.run([sys.executable, str(root / "scripts" / "make_mutant.py"), str(config.VECU_DIR),
                             str(root / "build"), "ramp"], check=True, capture_output=True, text=True).stdout.strip()
    out = root / "build" / "mutants" / "ramp" / "sil"
    subprocess.run(["bash", str(root / "scripts" / "build_sil_lib.sh"), str(config.VECU_DIR), str(out)],
                   check=True, capture_output=True, env={**__import__("os").environ, "APP_DIR": folder})
    drifted = sil.SilLibrary(out / "libcruise_sil.so")
    report = compare(mil.closed_loop(STIMULUS, SECONDS, start_kph=30.0),
                     sil.closed_loop(drifted, STIMULUS, SECONDS, start_kph=30.0))
    save("b2b_drift_report", report)
    first = min(r["first_over_tol_s"] for r in report.values() if r["first_over_tol_s"] is not None)
    print(f"  first difference at t={first:.2f} s; speed differs by up to {report['speed']['max_dev']:.2f} km/h")
    assert report["target"]["first_over_tol_s"] is not None      # the drift is caught ...
    assert first <= 0.05                                          # ... in the first cycles


def settle_check(times, speeds, set_kph=80.0, settle_by=25.0, tol=1.0, max_overshoot=1.5):
    """REQ-CC-004 as a function, shared by all three rungs."""
    peak = max(speeds)
    late = [v for t, v in zip(times, speeds) if t >= settle_by]
    ok = bool(late) and peak <= set_kph + max_overshoot and all(abs(v - set_kph) <= tol for v in late)
    return {"peak_kph": round(peak, 2), "settled_min": round(min(late), 2) if late else None,
            "settled_max": round(max(late), 2) if late else None, "pass": ok}


@pytest.mark.level("sil")
@pytest.mark.req("REQ-CC-004")
def test_same_requirement_on_three_rungs(lib, bench):
    stim = events((0, dict(switch=True, set=80.0)))
    rungs = []

    t0 = time.perf_counter()
    rows = mil.closed_loop(stim, 40.0)
    rungs.append({"rung": "MIL (Python model)", "wall_s": time.perf_counter() - t0,
                  **settle_check([r["t"] for r in rows], [r["speed"] for r in rows])})
    mil_rows = rows

    t0 = time.perf_counter()
    rows = sil.closed_loop(lib, stim, 40.0)
    rungs.append({"rung": "SIL (C code, in-process)", "wall_s": time.perf_counter() - t0,
                  **settle_check([r["t"] for r in rows], [r["speed"] for r in rows])})

    t0 = time.perf_counter()
    start = bench.now()
    bench.driver(True, 80.0)
    bench.wait(40.0)
    bus = [(t - start, v) for t, v in bench.samples("VEHICLE_SPEED.VehicleSpeed", start, start + 40.0)]
    rungs.append({"rung": f"vECU (programs on the {bench.kind} bus, x{bench.speedup:g})",
                  "wall_s": time.perf_counter() - t0,
                  **settle_check([t for t, _ in bus], [v for _, v in bus])})

    # How far does the bus version drift from the model? (Real effects creep in.)
    model_at = {round(r["t"], 2): r["speed"] for r in mil_rows}
    gaps = [abs(v - model_at[round(round(t / STEP) * STEP, 2)]) for t, v in bus
            if round(round(t / STEP) * STEP, 2) in model_at]
    summary = {"rungs": rungs, "vecu_vs_mil_max_kph": round(max(gaps), 3), "frames_compared": len(gaps)}
    save("ladder", summary)
    for r in rungs:
        print(f"  {r['rung']:45s} pass={r['pass']}  peak {r['peak_kph']:.2f} km/h  wall {r['wall_s']:.3f} s")
    print(f"  vECU speed vs MIL speed: up to {summary['vecu_vs_mil_max_kph']} km/h apart")
    assert all(r["pass"] for r in rungs), rungs
