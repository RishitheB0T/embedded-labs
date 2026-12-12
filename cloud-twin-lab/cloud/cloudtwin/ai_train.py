"""
ai_train.py - Train the fault detectors on fleet data, then test them honestly.

    docker compose run --rm ai          (reads dataset/, writes models/ and ai-output/)

Plain idea, in four steps:
  1. Turn every car's samples into residuals and 2-second windows, with the SAME
     code the live twin uses (features.py).
  2. Split by DRIVE and by time: the first 50 % of each car's drives teach, the
     next 15 % pick the alarm lines, the last 35 % are the exam. Never shuffle
     neighbouring windows into both sides: they are nearly copies, and the
     exam would leak the answers.
  3. Train: statistics (the normal mean and spread of each residual), an
     isolation forest (trained on everything, it needs no labels), an
     autoencoder (trained on healthy windows only) and a fault namer (a
     random forest trained on the simulated faults, which DO have labels).
  4. Test on the exam drives: which faults each detector catches, how fast,
     and how many false alarms per hour it raises on healthy driving.
     Then three experiments about false alarms.

The test bench's bench_fault column is the ground truth. It is used for
labels and scoring only, never as a detector input (that would be "label
leakage": a detector that reads the answer key).
"""
import csv
import gzip
import json
import os
import time
from collections import defaultdict

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.neural_network import MLPRegressor
from sklearn.preprocessing import StandardScaler

from .detectors import StatsDetector, WindowDetector
from .features import FEATURES, HOP, WIN, SampleStream, is_gap, window_features

DATA = os.environ.get("DATASET_DIR", "/dataset")
MODELS = os.environ.get("MODEL_DIR", "/models")
OUT = os.environ.get("OUTPUT_DIR", "/output")
FAULTS = ["none", "stuck", "noisy", "spikes", "drift", "brake_drag"]
SETTLE_S = 20.0          # after a fault ends the car is still recovering: alarms there count neither way
PCT, PERSIST = 99.5, 2   # alarm line = 99.5th percentile of healthy scores; 2 windows in a row
EXAM = ("val", "test")
INT_COLS = {"cruise_state", "fault_flags", "drive", "route", "bench_fault", "ts_ms"}


def load():
    with open(os.path.join(DATA, "cars.json")) as f:
        cars = json.load(f)
    rows = defaultdict(list)
    with gzip.open(os.path.join(DATA, "fleet.csv.gz"), "rt") as f:
        for r in csv.DictReader(f):
            car = r.pop("car_id")
            r = {k: (int(v) if k in INT_COLS else float(v)) for k, v in r.items()}
            r["ts"] = r.pop("ts_ms")
            rows[car].append(r)
    return cars, rows


def episodes(rows):
    """Contiguous stretches where the bench injected a fault: (start_ms, end_ms, fault, drive)."""
    out, cur = [], None
    for r in rows:
        f = r["bench_fault"]
        if cur and (f != cur[2] or r["drive"] != cur[3]):
            out.append(tuple(cur))
            cur = None
        if f and cur is None:
            cur = [r["ts"], r["ts"], f, r["drive"]]
        elif f:
            cur[1] = r["ts"]
    if cur:
        out.append(tuple(cur))
    return out


def process(rows, mass):
    """Shared feature code over one car's samples -> per-sample and per-window records."""
    eps = episodes(rows)
    settle = [(s, e + SETTLE_S * 1000) for s, e, _, _ in eps]
    samples, windows = [], []
    stream, prev, buf, since, j = SampleStream(mass), None, [], 0, 0
    for r in rows:
        if is_gap(prev, r["ts"]):
            stream, buf, since = SampleStream(mass), [], 0
        prev = r["ts"]
        while j < len(settle) and settle[j][1] < r["ts"]:
            j += 1
        healthy = not (j < len(settle) and settle[j][0] <= r["ts"] <= settle[j][1])
        d = stream.push(r)
        samples.append((r["ts"], r["drive"], r["bench_fault"], r["fault_flags"], healthy, d))
        buf.append((d, r["bench_fault"], healthy))
        if len(buf) > WIN:
            buf.pop(0)
        since += 1
        if len(buf) == WIN and since >= HOP:
            since = 0
            faults = [b[1] for b in buf if b[1]]
            label = max(set(faults), key=faults.count) if len(faults) * 2 >= WIN else 0
            windows.append((r["ts"], r["drive"], label, window_features([b[0] for b in buf]), all(b[2] for b in buf)))
    return samples, windows, eps


def split_drives(rows):
    order = list(dict.fromkeys(r["drive"] for r in rows))
    n = len(order)
    return {d: ("train" if i < 0.5 * n else "val" if i < 0.65 * n else "test") for i, d in enumerate(order)}


def score_events(eps, onsets, healthy_hours, fa_from=None):
    """Per fault type: share of episodes caught and median delay. Plus false alarms per healthy hour
    (counted only from fa_from on: the drives whose healthy part was not used to pick alarm lines)."""
    per = defaultdict(list)
    used = set()
    for s, e, f, _ in eps:
        hits = [t for t in onsets if s <= t <= e + 5000]
        used.update(hits)
        per[FAULTS[f]].append((t := min(hits)) and (t - s) / 1000.0 if hits else None)
    false = [t for t in onsets if t not in used and not any(s <= t <= e + SETTLE_S * 1000 for s, e, _, _ in eps)
             and (fa_from is None or t >= fa_from)]
    out = {}
    for name, delays in per.items():
        caught = [x for x in delays if x is not None]
        out[name] = {"episodes": len(delays), "caught": len(caught),
                     "median_delay_s": round(float(np.median(caught)), 1) if caught else None}
    return out, {"false_alarms": len(false), "healthy_hours": round(healthy_hours, 2),
                 "per_hour": round(len(false) / healthy_hours, 2) if healthy_hours else None}


def stats_onsets(samples, normal):
    det, out = StatsDetector(normal), []
    for ts, _, _, _, _, d in samples:
        if det.update(d, ts / 1000.0) == "onset":
            out.append(ts)
    return out


def window_onsets(times, scores, part, persistence=PERSIST):
    det, out = WindowDetector("x", part, persistence=persistence), []
    for t, sc in zip(times, scores):
        if det.step(float(sc)) == "onset":
            out.append(t)
    return out


def main():
    t_start = time.time()
    cars, rows = load()
    per_car = {}
    for car, rs in sorted(rows.items()):
        split = split_drives(rs)
        samples, windows, eps = process(rs, cars.get(car, {}).get("mass_kg") or 1500.0)
        per_car[car] = {"split": split, "samples": samples, "windows": windows, "eps": eps}
        print(f"[train] {car}: {len(samples)} samples, {len(windows)} windows, {len(eps)} injected faults, {len(split)} drives")

    def pick(part, what):
        return [(car, x) for car, p in per_car.items() for x in p[what] if p["split"].get(x[1]) == part]

    # ---- 1. Statistics: what "normal" residuals look like on healthy training drives.
    tr = [x[5] for _, x in pick("train", "samples") if x[4] and x[2] == 0]
    normal = {k: [float(np.mean([d[k] for d in tr])), float(np.std([d[k] for d in tr]))] for k in ("r_imu", "r_phys")}
    print(f"[train] normal residuals: r_imu {normal['r_imu'][0]:+.3f} +/- {normal['r_imu'][1]:.3f} m/s2, "
          f"r_phys {normal['r_phys'][0]:+.3f} +/- {normal['r_phys'][1]:.3f} m/s2")

    Xtr_all = np.array([w[3] for _, w in pick("train", "windows")])
    Xtr_ok = np.array([w[3] for _, w in pick("train", "windows") if w[4] and w[2] == 0])
    Xval_ok = np.array([w[3] for _, w in pick("val", "windows") if w[4] and w[2] == 0])

    # ---- 2. Isolation forest: trained on ALL training windows, faults included, no labels.
    sc_if = StandardScaler().fit(Xtr_all)
    iforest = IsolationForest(n_estimators=200, random_state=0).fit(sc_if.transform(Xtr_all))
    part_if = {"scaler": sc_if, "model": iforest, "threshold": 0.0, "persistence": PERSIST}
    part_if["threshold"] = float(np.percentile(WindowDetector("iforest", part_if).raw_score(Xval_ok), PCT))

    # ---- 3. Autoencoder: 11 numbers -> 8 -> 4 -> 8 -> 11, trained on healthy windows only.
    sc_ae = StandardScaler().fit(Xtr_ok)
    ae = MLPRegressor(hidden_layer_sizes=(8, 4, 8), activation="tanh", max_iter=500, early_stopping=True,
                      random_state=0).fit(sc_ae.transform(Xtr_ok), sc_ae.transform(Xtr_ok))
    part_ae = {"scaler": sc_ae, "model": ae, "threshold": 0.0, "persistence": PERSIST}
    val_ae = WindowDetector("autoencoder", part_ae).raw_score(Xval_ok)
    part_ae["threshold"] = float(np.percentile(val_ae, PCT))

    # ---- 4. Fault namer: supervised, because simulated faults come with labels.
    lab = [(w[3], w[2]) for _, w in pick("train", "windows") if w[4] or w[2]]
    namer = RandomForestClassifier(n_estimators=150, max_depth=14, class_weight="balanced", random_state=0)
    namer.fit(np.array([x for x, _ in lab]), np.array([y for _, y in lab]))

    # ---- Exam: the test drives.
    report = {"normal": normal, "detectors": {}, "per_car_false_alarms_per_hour": {}}
    test_eps, onsets, healthy_h = [], defaultdict(list), 0.0
    car_onsets = defaultdict(lambda: defaultdict(list))
    for car, p in per_car.items():
        # Faults: every injected fault in the validation and test drives (none was used for training).
        # False alarms: only the test drives (the validation drives' healthy part picked the alarm lines).
        S = [x for x in p["samples"] if p["split"].get(x[1]) in EXAM]
        W = [w for w in p["windows"] if p["split"].get(w[1]) in EXAM]
        eps = [e for e in p["eps"] if p["split"].get(e[3]) in EXAM]
        p["test_start"] = min((x[0] for x in S if p["split"][x[1]] == "test"), default=None)
        hh = sum(1 for x in S if x[4] and p["split"][x[1]] == "test") * 0.1 / 3600.0
        healthy_h += hh
        p["test_hours"] = hh
        test_eps += [(s, e, f, (car, d)) for s, e, f, d in eps]
        times, X = [w[0] for w in W], np.array([w[3] for w in W])
        o = {"ECU self-check": [x[0] for prev, x in zip([None] + S, S) if x[3] and not (prev and prev[3])],
             "stats": stats_onsets(S, normal),
             "iforest": window_onsets(times, WindowDetector("iforest", part_if).raw_score(X), part_if),
             "autoencoder": window_onsets(times, WindowDetector("autoencoder", part_ae).raw_score(X), part_ae)}
        for name, ts_list in o.items():
            onsets[name] += [(car, t) for t in ts_list]
            car_onsets[name][car] = ts_list
        if car == "car-04":
            p["test_X"], p["test_times"], p["test_S"] = X, times, S

    def evaluate(name, onset_list):
        # score per car so an onset in one car never matches another car's fault
        per_type, false_total = defaultdict(lambda: {"episodes": 0, "caught": 0, "delays": []}), 0
        for car, p in per_car.items():
            eps = [(s, e, f, d) for s, e, f, (c, d) in test_eps if c == car]
            res, fa = score_events(eps, [t for c, t in onset_list if c == car], p["test_hours"], p["test_start"])
            false_total += fa["false_alarms"]
            report["per_car_false_alarms_per_hour"].setdefault(name, {})[car] = fa["per_hour"]
            for fname, r in res.items():
                per_type[fname]["episodes"] += r["episodes"]
                per_type[fname]["caught"] += r["caught"]
                if r["median_delay_s"] is not None:
                    per_type[fname]["delays"] += [r["median_delay_s"]] * r["caught"]
        out = {f: {"caught": f"{v['caught']}/{v['episodes']}",
                   "median_delay_s": round(float(np.median(v["delays"])), 1) if v["delays"] else None}
               for f, v in sorted(per_type.items())}
        return {"faults": out, "false_alarms_per_hour": round(false_total / healthy_h, 2), "false_alarms": false_total}

    for name in ("ECU self-check", "stats", "iforest", "autoencoder"):
        report["detectors"][name] = evaluate(name, onsets[name])
    report["test_healthy_hours"] = round(healthy_h, 2)
    report["test_fault_episodes"] = len(test_eps)

    # Namer accuracy on faulty test windows.
    tw = [w for p in per_car.values() for w in p["windows"] if p["split"].get(w[1]) in EXAM and w[2]]
    pred = namer.predict(np.array([w[3] for w in tw])) if tw else []
    report["namer_accuracy_on_faulty_windows"] = round(float(np.mean(pred == np.array([w[2] for w in tw]))), 3) if tw else None

    # ---- Experiment A: the van with the WRONG mass in the twin (1500 kg instead of 2100 kg).
    van = per_car.get("car-04")
    if van:
        rs = [r for r in rows["car-04"]]
        s_wrong, _, _ = process(rs, 1500.0)
        S_wrong = [x for x in s_wrong if van["split"].get(x[1]) in EXAM]
        eps_van = [(s, e, f, d) for s, e, f, (c, d) in test_eps if c == "car-04"]
        _, fa_right = score_events(eps_van, stats_onsets(van["test_S"], normal), van["test_hours"], van["test_start"])
        _, fa_wrong = score_events(eps_van, stats_onsets(S_wrong, normal), van["test_hours"], van["test_start"])
        report["experiment_wrong_mass_van_stats"] = {"right_mass_2100kg": fa_right, "wrong_mass_1500kg": fa_wrong}

    # ---- Experiment B: where to draw the alarm line (autoencoder), and C: how many windows in a row.
    sweep = []
    for pct in (99.0, 99.5, 99.9, 99.99):
        part = dict(part_ae, threshold=float(np.percentile(val_ae, pct)))
        for k in (1, 2, 3):
            ons = []
            for car, p in per_car.items():
                W = [w for w in p["windows"] if p["split"].get(w[1]) in EXAM]
                ons += [(car, t) for t in window_onsets([w[0] for w in W],
                        WindowDetector("autoencoder", part).raw_score(np.array([w[3] for w in W])), part, persistence=k)]
            r = evaluate(f"ae_p{pct}_k{k}", ons)
            caught = sum(int(v["caught"].split("/")[0]) for v in r["faults"].values())
            total = sum(int(v["caught"].split("/")[1]) for v in r["faults"].values())
            sweep.append({"percentile": pct, "windows_in_a_row": k, "caught": f"{caught}/{total}",
                          "false_alarms_per_hour": r["false_alarms_per_hour"]})
    report["experiment_threshold_and_persistence_autoencoder"] = sweep
    for key in list(report["per_car_false_alarms_per_hour"]):
        if key.startswith("ae_p"):
            del report["per_car_false_alarms_per_hour"][key]

    summary = {n: report["detectors"][n]["false_alarms_per_hour"] for n in report["detectors"]}
    bundle = {"version": 1, "features": FEATURES, "stats_normal": normal, "stats_threshold": 4.0,
              "iforest": part_if, "autoencoder": part_ae, "namer": {"model": namer, "labels": FAULTS},
              "trained_at": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
              "summary": {"false_alarms_per_hour": summary}}
    os.makedirs(MODELS, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    joblib.dump(bundle, os.path.join(MODELS, "detectors.joblib"))
    with open(os.path.join(OUT, "metrics.json"), "w") as f:
        json.dump(report, f, indent=1)

    # ---- A readable report.
    names = ["ECU self-check", "stats", "iforest", "autoencoder"]
    lines = [f"Exam: {report['test_fault_episodes']} injected faults in drives never used for training, "
             f"and {healthy_h:.2f} h of healthy driving in the last 35 % of each car's drives.", "",
             f"{'fault':12s}" + "".join(f"{n:>22s}" for n in names)]
    for f in FAULTS[1:]:
        cells = []
        for n in names:
            v = report["detectors"][n]["faults"].get(f)
            cells.append(f"{v['caught']} ({v['median_delay_s']} s)" if v and v["median_delay_s"] is not None
                         else (v["caught"] if v else "-"))
        lines.append(f"{f:12s}" + "".join(f"{c:>22s}" for c in cells))
    lines.append(f"{'false alarms':12s}" + "".join(f"{str(report['detectors'][n]['false_alarms_per_hour']) + ' /h':>22s}" for n in names))
    lines += ["", "caught = faults with an alarm between their start and 5 s after their end; (median delay)",
              f"Fault namer: {report['namer_accuracy_on_faulty_windows']} of faulty test windows named correctly."]
    if "experiment_wrong_mass_van_stats" in report:
        e = report["experiment_wrong_mass_van_stats"]
        lines.append(f"Van, statistics detector: {e['right_mass_2100kg']['per_hour']} false alarms/h with its real mass, "
                     f"{e['wrong_mass_1500kg']['per_hour']} /h when the twin assumes 1500 kg.")
    lines.append("Autoencoder alarm line vs windows-in-a-row:")
    lines += [f"  {s['percentile']:>6}th percentile, {s['windows_in_a_row']} in a row: caught {s['caught']:>7s}, "
              f"{s['false_alarms_per_hour']} false alarms/h" for s in sweep]
    text = "\n".join(lines)
    with open(os.path.join(OUT, "report.txt"), "w") as f:
        f.write(text + "\n")
    print(text)
    print(f"[train] done in {time.time() - t_start:.0f} s -> {MODELS}/detectors.joblib, {OUT}/metrics.json, {OUT}/report.txt")


if __name__ == "__main__":
    main()
