"""
vehicle.py - the car's straight-line physics, shared by labs 2, 3, 6 and 7.

Plain idea: give the car a throttle, a brake and a road slope, and it tells
you how its speed changes. The numbers and the equations are the same as
virtual-ecu/plant/vehicle_model.c, so every Python result in these labs can be
checked against the C code and against its FMU.

    drive force -->  [ CAR ]  <-- air drag            0.5 * rho * CdA * v^2
                              <-- rolling resistance  Crr * m * g * cos(slope)
                              <-- hill                m * g * sin(slope)
                              <-- brakes
    acceleration = (sum of forces) / mass         (Newton: F = m * a)

Java bridge: CarParams is like a Java record (fixed settings), Car is a
class with state fields and one step() method that a loop calls every dt.
"""
import math
from dataclasses import dataclass

GRAVITY = 9.81      # m/s^2
KPH_PER_MPS = 3.6   # 1 m/s = 3.6 km/h


@dataclass(frozen=True)
class CarParams:
    mass_kg: float = 1500.0             # car + driver
    max_drive_force_n: float = 5000.0   # force at the wheels at 100 % throttle
    max_brake_force_n: float = 12000.0  # force at 100 % brake
    drag_area_m2: float = 0.30 * 2.2    # Cd (0.30) times frontal area (2.2 m^2)
    air_density: float = 1.2            # kg/m^3
    rolling_coeff: float = 0.012        # Crr, tyre rolling resistance
    engine_tau_s: float = 0.30          # engine lag: force follows the command with this time constant
    max_power_w: float = math.inf       # virtual-ecu has no power limit; Lab 2 adds one


def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def slope_angle(grade_pct):
    """A 6 % grade climbs 6 m per 100 m forward: angle = atan(0.06)."""
    return math.atan(grade_pct / 100.0)


def drag_force(v, p):
    return 0.5 * p.air_density * p.drag_area_m2 * v * v


def rolling_force(v, grade_pct, p):
    return p.rolling_coeff * p.mass_kg * GRAVITY * math.cos(slope_angle(grade_pct)) if v > 0.01 else 0.0


def grade_force(grade_pct, p):
    return p.mass_kg * GRAVITY * math.sin(slope_angle(grade_pct))


def available_force(v, p):
    """Most force the engine can give at speed v: capped by force, and by power = force * speed."""
    if v > 0.1 and math.isfinite(p.max_power_w):
        return min(p.max_drive_force_n, p.max_power_w / v)
    return p.max_drive_force_n


def road_load(v, grade_pct, p):
    """Force needed just to hold speed v: drag + rolling + hill."""
    return drag_force(v, p) + p.rolling_coeff * p.mass_kg * GRAVITY * math.cos(slope_angle(grade_pct)) \
        + grade_force(grade_pct, p)


def trim_throttle_pct(v, grade_pct, p):
    """Throttle that holds speed v steady (engineers call this the 'trim' point)."""
    return 100.0 * road_load(v, grade_pct, p) / available_force(v, p)


class Car:
    """The plant. step() does exactly what vehicle_step() in vehicle_model.c does."""

    def __init__(self, params=None, speed_mps=0.0):
        self.p = params or CarParams()
        self.v = speed_mps      # speed, m/s
        self.x = 0.0            # distance, m
        self.a = 0.0            # acceleration, m/s^2
        # Start with the engine already giving the force that holds this speed
        # on a flat road, so a car that starts at 80 km/h does not first slow down.
        self.force = road_load(speed_mps, 0.0, self.p) if speed_mps > 0 else 0.0

    @property
    def kph(self):
        return self.v * KPH_PER_MPS

    def step(self, throttle_pct, brake_pct, grade_pct, dt):
        p = self.p
        throttle = clamp(throttle_pct, 0.0, 100.0) / 100.0
        brake = clamp(brake_pct, 0.0, 100.0) / 100.0

        # 1. Engine lag: the real force moves part of the way toward the command.
        force_cmd = throttle * available_force(self.v, p)
        alpha = dt / (p.engine_tau_s + dt)
        self.force += alpha * (force_cmd - self.force)

        # 2. Resisting forces (same order of operations as the C code).
        v = self.v
        theta = math.atan(grade_pct / 100.0)
        f_drag = 0.5 * p.air_density * p.drag_area_m2 * v * v
        f_roll = p.rolling_coeff * p.mass_kg * GRAVITY * math.cos(theta) if v > 0.01 else 0.0
        f_grade = p.mass_kg * GRAVITY * math.sin(theta)
        f_brake = brake * p.max_brake_force_n if v > 0.01 else 0.0

        # 3. Newton: a = F / m.  4. Euler step: new speed = old speed + a * dt.
        a = (self.force - f_drag - f_roll - f_grade - f_brake) / p.mass_kg
        v_new = v + a * dt
        if v_new < 0.0:          # this model does not roll backwards
            v_new = 0.0
            a = (v_new - v) / dt
        self.x += 0.5 * (v + v_new) * dt
        self.v = v_new
        self.a = a
        return v_new


def car_ode(t, y, throttle_fn, grade_fn, p):
    """The same car written as a differential equation, for scipy's solve_ivp.

    y = [speed v, engine force F]
    dv/dt = (F - drag - rolling - hill) / m
    dF/dt = (F_command - F) / tau          (the engine lag)
    """
    v, force = y
    grade = grade_fn(t)
    force_cmd = clamp(throttle_fn(t), 0.0, 100.0) / 100.0 * available_force(v, p)
    dforce = (force_cmd - force) / p.engine_tau_s
    a = (force - drag_force(v, p) - rolling_force(v, grade, p) - grade_force(grade, p)) / p.mass_kg
    if v <= 0.0 and a < 0.0:
        a = 0.0
    return [a, dforce]
