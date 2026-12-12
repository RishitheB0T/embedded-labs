"""
physics.py - The twin's own copy of the car's physics.

A Python port of virtual-ecu's plant/vehicle_model.c (same forces, same
numbers). The twin feeds it the SAME inputs the real car got (throttle,
brake, road grade) and asks: "what acceleration should the car have now?"
If the car's sensors keep saying something else, something is wrong.

mass_kg is per car: the loaded van is heavier than the sedans. Give the twin
the wrong mass and it "sees" faults that are not there. That is one of the
classic sources of false alarms, and the AI part of the lab measures it.
"""
import math

G = 9.81


class ShadowCar:
    MAX_DRIVE_N, MAX_BRAKE_N = 5000.0, 12000.0
    CDA, RHO, CRR, ENGINE_TAU_S = 0.30 * 2.2, 1.2, 0.012, 0.30

    def __init__(self, mass_kg=1500.0):
        self.mass = float(mass_kg)
        self.drive_force = 0.0          # the engine lags behind the throttle, like in the C model

    def accel(self, v_mps, throttle_pct, brake_pct, grade_pct, dt):
        """Advance the engine lag by dt seconds; return the predicted acceleration in m/s^2."""
        cmd = min(100.0, max(0.0, throttle_pct)) / 100.0 * self.MAX_DRIVE_N
        self.drive_force += dt / (self.ENGINE_TAU_S + dt) * (cmd - self.drive_force)
        theta = math.atan(grade_pct / 100.0)
        moving = v_mps > 0.01
        force = (self.drive_force
                 - 0.5 * self.RHO * self.CDA * v_mps * v_mps
                 - (self.CRR * self.mass * G * math.cos(theta) if moving else 0.0)
                 - self.mass * G * math.sin(theta)
                 - (min(100.0, max(0.0, brake_pct)) / 100.0 * self.MAX_BRAKE_N if moving else 0.0))
        a = force / self.mass
        return 0.0 if (not moving and a < 0.0) else a

    def predict_period(self, v_start, v_end, throttle_pct, brake_pct, grade_pct, period=0.1, substeps=10):
        """Average predicted acceleration over one sample period (100 ms), in 10 ms steps like the plant."""
        dt = period / substeps
        total = 0.0
        for i in range(substeps):
            v = v_start + (v_end - v_start) * (i + 0.5) / substeps
            total += self.accel(v, throttle_pct, brake_pct, grade_pct, dt)
        return total / substeps
