"""
features.py - Turn the stream of samples into numbers a detector can judge.

ONE piece of code, used by both the live twin and the training job. If
training and live scoring computed their numbers differently, the model would
be judged on inputs it never learned from ("training/serving skew"), a classic
way for an AI model to work in the notebook and fail in production.

Per sample (10 a second), two RESIDUALS ("what is left over"):

  r_imu  = slope of the speed signal - what the accelerometer says
           Two sensors that must agree. Disagreement points at a SENSOR.
  r_phys = slope of the speed signal - what the twin's physics predicts
           The car against its twin. Disagreement = sensor OR mechanical fault.

The slope uses half a second of speed (5 samples), to calm the sensor noise.

Per window (2 s = 20 samples, a new window every 1 s), eleven summary
numbers ("features") for the isolation forest, the autoencoder and the
fault classifier.
"""
import math
from collections import deque

import numpy as np

from .physics import ShadowCar

SAMPLE_S = 0.1          # the gateway samples at 10 Hz
SLOPE_N = 5             # 0.5 s of speed for one slope
WIN, HOP = 20, 10       # 2 s windows, one every 1 s
FEATURES = ["r_imu_mean", "r_imu_std", "r_phys_mean", "r_phys_std", "speed_jitter",
            "max_jump_kph", "flat_frac", "speed_mean", "throttle_mean", "brake_mean", "grade_mean"]


class SampleStream:
    """Feed one car's samples in time order; get residuals back. One object per car."""

    def __init__(self, mass_kg=1500.0):
        self.model = ShadowCar(mass_kg)
        self.v = deque(maxlen=SLOPE_N + 1)
        self.a_imu = deque(maxlen=SLOPE_N)
        self.a_pred = deque(maxlen=SLOPE_N)
        self.prev_v = None

    def push(self, s):
        """s: one sample (dict) with the gateway's column names. Returns a dict of derived values."""
        v = s["speed_kph"] / 3.6
        v_prev = self.prev_v if self.prev_v is not None else v
        a_pred = self.model.predict_period(v_prev, v, s["throttle_pct"], s["brake_pct"], s["grade_pct"])
        self.v.append(v)
        self.a_imu.append(s["accel_mps2"])
        self.a_pred.append(a_pred)
        self.prev_v = v
        if len(self.v) <= SLOPE_N:
            r_imu = r_phys = 0.0        # not enough history yet
        else:
            slope = (self.v[-1] - self.v[0]) / (SLOPE_N * SAMPLE_S)
            r_imu = slope - sum(self.a_imu) / SLOPE_N
            r_phys = slope - sum(self.a_pred) / SLOPE_N
        return {"r_imu": r_imu, "r_phys": r_phys, "a_pred": a_pred,
                "jump_kph": s["speed_max_kph"] - s["speed_min_kph"],
                "speed_kph": s["speed_kph"], "throttle_pct": s["throttle_pct"],
                "brake_pct": s["brake_pct"], "grade_pct": s["grade_pct"]}


def window_features(d):
    """d: list of WIN derived samples (dicts from SampleStream.push). Returns the 11 features."""
    r_imu = np.array([x["r_imu"] for x in d])
    r_phys = np.array([x["r_phys"] for x in d])
    speed = np.array([x["speed_kph"] for x in d])
    dv = np.diff(speed)
    return [
        float(r_imu.mean()), float(r_imu.std()), float(r_phys.mean()), float(r_phys.std()),
        float(np.diff(dv).std()),                          # jitter: how shaky the speed is
        float(max(x["jump_kph"] for x in d)),              # biggest jump inside 100 ms
        float(np.mean(np.abs(dv) < 0.005)),                # share of samples with NO change at all
        float(speed.mean()),
        float(np.mean([x["throttle_pct"] for x in d])),
        float(np.mean([x["brake_pct"] for x in d])),
        float(np.mean([x["grade_pct"] for x in d])),
    ]


def is_gap(prev_ts_ms, ts_ms):
    """A hole in the data (lost messages): restart the residual history."""
    return prev_ts_ms is not None and (ts_ms - prev_ts_ms) > 150


def finite(x):
    return x if (x is not None and math.isfinite(x)) else 0.0
