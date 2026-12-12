"""
sil.py - call the REAL ECU C code from Python (Software-in-the-Loop, vECU level 1).

Plain idea: virtual-ecu's cruise_control.c, pid.c and vehicle_model.c are
compiled, unchanged, into a shared library (build/sil/libcruise_sil.so).
Python loads it and calls cruise_step() directly, 100 times per simulated
second. No bus, no processes, no waiting: 60 simulated seconds take a few
hundredths of a second. That speed is why unit and SIL tests run on every
commit.

Java bridge: ctypes is JNA. You describe each C struct as a Python class with
the same fields in the same order, then call native functions like methods.

    lib = SilLibrary()                   # loads the .so and checks struct layouts
    cc = lib.cruise()                    # one controller (its own memory)
    out = cc.step(inputs(speed=50))      # one 10 ms cycle of the real C code
"""
import ctypes as C
import os

from . import config

OFF, ACTIVE, FAULT = 0, 1, 2
STATES = {OFF: "OFF", ACTIVE: "ACTIVE", FAULT: "FAULT"}
GEAR_P, GEAR_R, GEAR_N, GEAR_D = 0, 1, 2, 3
FLAG_TIMEOUT, FLAG_E2E, FLAG_IMPLAUS = 0x01, 0x02, 0x04


class CruiseInputs(C.Structure):      # mirror of cruise_inputs_t (ecu/rte/rte_types.h)
    _fields_ = [("speed_kph", C.c_double), ("speed_valid", C.c_bool),
                ("speed_fault_flags", C.c_uint8), ("cruise_switch_on", C.c_bool),
                ("brake_pedal", C.c_bool), ("driver_set_speed_kph", C.c_double),
                ("ignition_on", C.c_bool), ("gear", C.c_uint8), ("body_valid", C.c_bool)]


class CruiseOutputs(C.Structure):     # mirror of cruise_outputs_t
    _fields_ = [("throttle_pct", C.c_double), ("brake_pct", C.c_double), ("state", C.c_uint8),
                ("set_speed_kph", C.c_double), ("target_kph", C.c_double), ("fault_flags", C.c_uint8)]

    @property
    def state_name(self):
        return STATES.get(self.state, "?")


class VehicleParams(C.Structure):
    _fields_ = [(n, C.c_double) for n in ("mass_kg", "max_drive_force_n", "max_brake_force_n",
                                           "drag_coeff_area", "air_density", "rolling_coeff",
                                           "engine_tau_s")]


class VehicleState(C.Structure):
    _fields_ = [(n, C.c_double) for n in ("speed_mps", "distance_m", "accel_mps2", "drive_force_n")]


class VehicleModel(C.Structure):
    _fields_ = [("p", VehicleParams), ("s", VehicleState)]


class VehicleInputs(C.Structure):
    _fields_ = [(n, C.c_double) for n in ("throttle_pct", "brake_pct", "grade_pct")]


def inputs(speed=50.0, set_speed=80.0, **kw):
    """Healthy inputs (cruise may engage) with any field overridden by keyword."""
    values = dict(speed_kph=speed, speed_valid=True, speed_fault_flags=0, cruise_switch_on=True,
                  brake_pedal=False, driver_set_speed_kph=set_speed, ignition_on=True,
                  gear=GEAR_D, body_valid=True)
    values.update(kw)
    return CruiseInputs(**values)


class Cruise:
    """One instance of the cruise SWC: its memory (cruise_ctrl_t) lives in a
    byte buffer owned by Python; the C code only gets a pointer to it."""

    def __init__(self, lib):
        self._lib = lib
        self._mem = C.create_string_buffer(lib.layout(2))
        lib.so.cruise_init(self._mem)

    def step(self, inp, dt=0.01):
        out = CruiseOutputs()
        self._lib.so.cruise_step(self._mem, C.byref(inp), C.byref(out), C.c_double(dt))
        return out


class Pid:
    """The PID controller (pid.c) on its own, for design-level unit tests."""

    def __init__(self, lib, kp, ki, kd, lo=-100.0, hi=100.0):
        self._lib = lib
        self._mem = C.create_string_buffer(lib.layout(8))
        lib.so.pid_init(self._mem, kp, ki, kd, lo, hi)

    def update(self, setpoint, measurement, dt=0.01):
        return self._lib.so.pid_update(self._mem, setpoint, measurement, dt)

    @property
    def integral(self):
        # integral is the 7th double in pid_ctrl_t (after kp, ki, kd, out_min, out_max, d_filter_tau_s)
        return C.c_double.from_buffer(self._mem, 6 * C.sizeof(C.c_double)).value


class Car:
    """The plant model (vehicle_model.c) running in-process."""

    def __init__(self, lib, speed_kph=0.0):
        self._lib = lib
        self.vm = VehicleModel()
        lib.so.sil_vehicle_init(C.byref(self.vm))
        self.vm.s.speed_mps = speed_kph / 3.6

    def step(self, throttle, brake, grade, dt=0.01):
        vin = VehicleInputs(throttle, brake, grade)
        self._lib.so.vehicle_step(C.byref(self.vm), C.byref(vin), C.c_double(dt))

    @property
    def speed_kph(self):
        return self.vm.s.speed_mps * 3.6


class LayoutMismatch(RuntimeError):
    pass


class SilLibrary:
    def __init__(self, path=None):
        self.path = str(path or os.environ.get("SIL_LIB", config.SIL_LIB))
        self.so = C.CDLL(self.path)
        self.so.sil_layout.restype = C.c_size_t
        self.so.sil_layout.argtypes = [C.c_int]
        self.so.cruise_step.argtypes = [C.c_void_p, C.POINTER(CruiseInputs), C.POINTER(CruiseOutputs), C.c_double]
        self.so.cruise_init.argtypes = [C.c_void_p]
        self.so.vehicle_step.argtypes = [C.POINTER(VehicleModel), C.POINTER(VehicleInputs), C.c_double]
        self.so.sil_vehicle_init.argtypes = [C.POINTER(VehicleModel)]
        self.so.pid_init.argtypes = [C.c_void_p] + [C.c_double] * 5
        self.so.pid_update.argtypes = [C.c_void_p, C.c_double, C.c_double, C.c_double]
        self.so.pid_update.restype = C.c_double
        self._check_layout()

    def layout(self, what):
        return self.so.sil_layout(what)

    def _check_layout(self):
        expected = {0: C.sizeof(CruiseInputs), 1: C.sizeof(CruiseOutputs), 3: C.sizeof(VehicleModel),
                    4: CruiseInputs.driver_set_speed_kph.offset, 5: CruiseInputs.gear.offset,
                    6: CruiseOutputs.state.offset, 7: CruiseOutputs.fault_flags.offset}
        bad = {k: (v, self.layout(k)) for k, v in expected.items() if self.layout(k) != v}
        if bad:
            raise LayoutMismatch(f"Python struct copies do not match the C structs: {bad}")

    def cruise(self):
        return Cruise(self)

    def car(self, speed_kph=0.0):
        return Car(self, speed_kph)

    def pid(self, kp, ki, kd, lo=-100.0, hi=100.0):
        return Pid(self, kp, ki, kd, lo, hi)


def closed_loop(lib, stimulus, seconds, start_kph=0.0, dt=0.01):
    """Run the real controller against the real car model for `seconds`.

    stimulus(t) -> dict that may set: switch, set, brake, grade, gear, ignition.
    Returns one dict per 10 ms sample (t, speed, target, throttle, brake, state)."""
    cc, car = lib.cruise(), lib.car(start_kph)
    drive = dict(switch=False, set=80.0, brake=False, grade=0.0, gear=GEAR_D, ignition=True)
    rows = []
    for k in range(int(round(seconds / dt))):
        t = k * dt
        drive.update(stimulus(t))
        inp = inputs(speed=car.speed_kph, set_speed=drive["set"], cruise_switch_on=drive["switch"],
                     brake_pedal=drive["brake"], gear=drive["gear"], ignition_on=drive["ignition"])
        out = cc.step(inp, dt)
        car.step(out.throttle_pct, out.brake_pct, drive["grade"], dt)
        rows.append(dict(t=t, speed=car.speed_kph, target=out.target_kph, throttle=out.throttle_pct,
                         brake=out.brake_pct, state=out.state))
    return rows
