"""
mil.py - the "model" of the cruise controller and the car, in plain Python.

Plain idea: in Model-in-the-Loop (MIL) testing, engineers test the DESIGN
before any C code exists. In industry that design is usually a Simulink model;
here it is this Python file: an executable specification written from the
same design notes as the C code. Later, a back-to-back test (Lab 1) feeds the
model and the real C code the same inputs and checks that they agree.

Java bridge: think of an interface's reference implementation that the real
implementation is compared against (like testing a fast cache against a
simple HashMap with the same calls).

Nothing here imports the C code. If somebody changes the C code without
changing the model (or the other way round), the back-to-back test notices.
"""
import math

OFF, ACTIVE, FAULT = 0, 1, 2
GEAR_D = 3
FLAG_IMPLAUS = 0x04

# Design values (the same numbers the C header documents)
MIN_SET, MAX_SET = 30.0, 150.0          # km/h
RAMP = 6.0                              # km/h per second
BRAKE_GAIN = 0.4                        # PID -100..0 -> brake 0..40 %
MAX_JUMP = 3.0                          # km/h per 10 ms (plausibility)
FF_PCT_PER_MPS2 = 30.0                  # feedforward
KP, KI, KD = 8.0, 1.6, 0.6
D_FILTER_TAU = 0.1                      # s


def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


class PidModel:
    def __init__(self, kp=KP, ki=KI, kd=KD, lo=-100.0, hi=100.0):
        self.kp, self.ki, self.kd, self.lo, self.hi = kp, ki, kd, lo, hi
        self.reset(0.0)

    def reset(self, initial_output):
        self.integral = clamp(initial_output, self.lo, self.hi)
        self.prev = 0.0
        self.d_filtered = 0.0
        self.has_prev = False

    def update(self, setpoint, measurement, dt):
        if dt <= 0.0:
            dt = 1e-3
        error = setpoint - measurement
        p = self.kp * error
        d = 0.0
        if self.has_prev:                               # derivative on measurement, filtered
            raw = -(measurement - self.prev) / dt
            a = dt / (D_FILTER_TAU + dt)
            self.d_filtered += a * (raw - self.d_filtered)
            d = self.kd * self.d_filtered
        self.prev, self.has_prev = measurement, True
        candidate = self.integral + self.ki * error * dt  # anti-windup: integrate only if useful
        unsat = p + candidate + d
        if not ((unsat > self.hi and error > 0.0) or (unsat < self.lo and error < 0.0)):
            self.integral = candidate
        self.integral = clamp(self.integral, self.lo, self.hi)
        return clamp(p + self.integral + d, self.lo, self.hi)


class CruiseModel:
    """State machine OFF / ACTIVE / FAULT + ramped target + PID + feedforward."""

    def __init__(self):
        self.pid = PidModel()
        self.state = OFF
        self.cancel_latch = False
        self.target = 0.0
        self.prev_speed = None
        self.faults = 0

    def step(self, speed, switch, brake, set_speed, gear=GEAR_D, ignition=True,
             body_valid=True, speed_valid=True, speed_fault_flags=0, dt=0.01):
        faults = 0
        if not speed_valid:
            faults |= speed_fault_flags
        else:
            if self.prev_speed is not None and abs(speed - self.prev_speed) > MAX_JUMP:
                faults |= FLAG_IMPLAUS
            self.prev_speed = speed
        if not switch:
            self.cancel_latch = False
        can_engage = (switch and not self.cancel_latch and not brake and body_valid
                      and ignition and gear == GEAR_D and speed_valid)
        set_kph = clamp(set_speed, MIN_SET, MAX_SET)

        if self.state == OFF:
            if faults:
                self.state, self.faults = FAULT, faults
            elif can_engage:
                self.state, self.target = ACTIVE, speed
                self.pid.reset(0.0)
        elif self.state == ACTIVE:
            if faults:
                self.state, self.faults = FAULT, faults
            elif brake:
                self.state, self.cancel_latch = OFF, True
            elif not can_engage:
                self.state = OFF
        else:
            self.faults |= faults
            if not switch and not faults and speed_valid:
                self.state, self.faults = OFF, 0

        throttle = brake_out = 0.0
        if self.state == ACTIVE:
            step = RAMP * dt
            prev_target = self.target
            self.target = min(self.target + step, set_kph) if self.target < set_kph \
                else max(self.target - step, set_kph)
            ff = FF_PCT_PER_MPS2 * (self.target - prev_target) / 3.6 / dt
            effort = clamp(self.pid.update(self.target, speed, dt) + ff, -100.0, 100.0)
            if effort >= 0.0:
                throttle = effort
            else:
                brake_out = -effort * BRAKE_GAIN
        return dict(throttle=throttle, brake=brake_out, state=self.state, set=set_kph,
                    target=self.target, faults=self.faults if self.state == FAULT else 0)


class CarModel:
    """Longitudinal car: engine lag, drag, rolling resistance, slope, brakes."""
    MASS, F_DRIVE, F_BRAKE = 1500.0, 5000.0, 12000.0
    CDA, RHO, CRR, TAU, G = 0.30 * 2.2, 1.2, 0.012, 0.30, 9.81

    def __init__(self, speed_kph=0.0):
        self.v = speed_kph / 3.6
        self.force = 0.0

    def step(self, throttle, brake, grade, dt=0.01):
        thr, brk = clamp(throttle, 0, 100) / 100.0, clamp(brake, 0, 100) / 100.0
        self.force += dt / (self.TAU + dt) * (thr * self.F_DRIVE - self.force)
        v = self.v
        theta = math.atan(grade / 100.0)
        drag = 0.5 * self.RHO * self.CDA * v * v
        roll = self.CRR * self.MASS * self.G * math.cos(theta) if v > 0.01 else 0.0
        slope = self.MASS * self.G * math.sin(theta)
        f_brake = brk * self.F_BRAKE if v > 0.01 else 0.0
        a = (self.force - drag - roll - slope - f_brake) / self.MASS
        self.v = max(0.0, v + a * dt)

    @property
    def speed_kph(self):
        return self.v * 3.6


def closed_loop(stimulus, seconds, start_kph=0.0, dt=0.01):
    """Same contract as sil.closed_loop, so the two can be compared row by row."""
    cc, car = CruiseModel(), CarModel(start_kph)
    drive = dict(switch=False, set=80.0, brake=False, grade=0.0, gear=GEAR_D, ignition=True)
    rows = []
    for k in range(int(round(seconds / dt))):
        t = k * dt
        drive.update(stimulus(t))
        out = cc.step(car.speed_kph, drive["switch"], drive["brake"], drive["set"],
                      gear=drive["gear"], ignition=drive["ignition"], dt=dt)
        car.step(out["throttle"], out["brake"], drive["grade"], dt)
        rows.append(dict(t=t, speed=car.speed_kph, target=out["target"], throttle=out["throttle"],
                         brake=out["brake"], state=out["state"]))
    return rows
