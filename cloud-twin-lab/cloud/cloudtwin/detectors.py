"""
detectors.py - Three ways to judge a car, from simple to clever.

  StatsDetector   statistics: how many "spreads" (standard deviations) is each
                  residual away from normal? That is a z-score. Plus one hard
                  rule: no real car changes speed by 3 km/h within 100 ms.
  WindowDetector  a trained model scores each 2-second window:
                    "iforest"      isolation forest: how few random yes/no
                                   questions does it take to isolate this window?
                    "autoencoder"  a small neural network squeezes the window
                                   to 4 numbers and rebuilds it. How badly
                                   does the rebuild fail?
  FaultNamer      a classifier trained on the SIMULATED faults names the most
                  likely fault. Simulation gives you labelled faults for free.

Every detector raises an ALARM only when its score stays high for a while
(a hold time, or several windows in a row). That one rule removes most of
the false alarms that a single noisy moment would cause.
"""
import math
import os

import numpy as np

SPIKE_KPH = 3.0            # the cruise ECU's own plausibility limit, in 100 ms here


class StatsDetector:
    def __init__(self, normal=None, threshold=4.0, hold_s=0.5, smooth_s=0.3, warmup_s=60.0, dt=0.1):
        # normal = {"r_imu": [mean, std], "r_phys": [mean, std]}, learnt from fleet data by the
        # training job. Without it, each car learns its own normal during a warm-up.
        self.normal = {k: list(v) for k, v in normal.items()} if normal else None
        self.threshold, self.hold_s, self.dt = threshold, hold_s, dt
        self.alpha = dt / (smooth_s + dt)                 # exponential smoothing, ~0.3 s
        self.warmup_left = 0.0 if normal else warmup_s
        self.acc = {"r_imu": [0, 0.0, 0.0], "r_phys": [0, 0.0, 0.0]}   # Welford: n, mean, M2
        self.z = {"r_imu": 0.0, "r_phys": 0.0}
        self.last_spike_t = -1e9
        self.score, self.alarm, self.kind = 0.0, False, ""
        self.above_s = self.below_s = 0.0

    def _learn(self, d):
        for k in ("r_imu", "r_phys"):
            n, mean, m2 = self.acc[k]
            n += 1
            delta = d[k] - mean
            mean += delta / n
            m2 += delta * (d[k] - mean)
            self.acc[k] = [n, mean, m2]
        self.warmup_left -= self.dt
        if self.warmup_left <= 0:
            self.normal = {k: [a[1], math.sqrt(a[2] / max(1, a[0] - 1))] for k, a in self.acc.items()}

    def update(self, d, t):
        """Feed one derived sample (from SampleStream). Returns 'onset' when an alarm starts."""
        if self.normal is None:
            self._learn(d)
            return None
        for k in ("r_imu", "r_phys"):
            mean, std = self.normal[k]
            z = abs(d[k] - mean) / max(std, 0.01)
            self.z[k] += self.alpha * (z - self.z[k])
        if d["jump_kph"] > SPIKE_KPH:
            self.last_spike_t = t
        spike = 10.0 if t - self.last_spike_t < 1.5 else 0.0
        self.score = max(self.z["r_imu"], self.z["r_phys"], spike)
        event = None
        if self.score > self.threshold:
            self.above_s += self.dt
            self.below_s = 0.0
            if not self.alarm and self.above_s >= self.hold_s - 1e-9:
                self.alarm = True
                # Which residual is unhappy tells us WHERE the problem is.
                sensor = spike > 0 or self.z["r_imu"] > self.threshold
                self.kind = "speed sensor" if sensor else "drivetrain or brakes"
                event = "onset"
        else:
            self.above_s = 0.0
            self.below_s += self.dt
            if self.alarm and self.score < self.threshold / 2 and self.below_s >= 1.0:
                self.alarm, self.kind = False, ""
                event = "clear"
        return event


class WindowDetector:
    def __init__(self, name, part, persistence=None):
        self.name = name
        self.scaler, self.model = part["scaler"], part["model"]
        self.threshold = part["threshold"]
        self.persistence = persistence or part.get("persistence", 2)
        self.score, self.alarm, self.run_hi, self.run_lo = 0.0, False, 0, 0

    def raw_score(self, X):
        """Scores for many windows at once (rows of features). Higher = stranger."""
        Xs = self.scaler.transform(np.asarray(X, dtype=float))
        if self.name == "iforest":
            return -self.model.score_samples(Xs)
        rebuilt = self.model.predict(Xs)
        return np.mean((rebuilt - Xs) ** 2, axis=1)

    def update(self, x):
        return self.step(float(self.raw_score([x])[0]))

    def step(self, score):
        """Alarm logic for one window's score (the training job calls this too, so both agree)."""
        self.score = score
        event = None
        if self.score > self.threshold:
            self.run_hi, self.run_lo = self.run_hi + 1, 0
            if not self.alarm and self.run_hi >= self.persistence:
                self.alarm, event = True, "onset"
        else:
            self.run_lo, self.run_hi = self.run_lo + 1, 0
            if self.alarm and self.run_lo >= self.persistence:
                self.alarm, event = False, "clear"
        return event


class FaultNamer:
    def __init__(self, part):
        self.model, self.labels = part["model"], part["labels"]

    def name(self, x):
        p = self.model.predict_proba(np.asarray([x], dtype=float))[0]
        i = int(np.argmax(p))
        return self.labels[int(self.model.classes_[i])], float(p[i])


def load_bundle(path=os.environ.get("MODEL_FILE", "/models/detectors.joblib")):
    """The training job's output. None if nobody has trained yet."""
    if not os.path.exists(path):
        return None
    import joblib
    return joblib.load(path)
