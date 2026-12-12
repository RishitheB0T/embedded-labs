"""
bench.py - the SIL test bench: start the virtual vehicle and talk to it over CAN.

Plain idea: a test engineer's bench has the ECU, a simulator for the rest of
the car, and a laptop that presses buttons and watches the bus. Here every
one of those is a program on your PC:

    plant    the car physics (digital twin), sends VEHICLE_SPEED
    ecu      the cruise-control ECU under test, sends ACTUATOR_CMD
    restbus  pretends to be the body ECU, sends BODY_STATUS (gear, ignition)
    this     python-can listens to everything and sends driver commands

Java bridge: SilBench is like a JUnit 5 extension that starts a Spring Boot
app before each test (@BeforeEach) and shuts it down after (@AfterEach).
The SignalCache is an event listener (like a Kafka consumer) that keeps the
latest value of every signal so a test can simply ask bench.value(...).

Time: the C programs can run faster than real time (SIM_SPEEDUP=5 means one
real second = five simulated seconds). Every time in this file is SIMULATED
seconds, so tests read like the requirement ("within 0.3 s") at any speed.
"""
import os
import signal
import subprocess
import threading
import time
from collections import defaultdict

import can

from . import config, dbc


class BenchError(RuntimeError):
    """The bench itself is broken (program missing, ECU not talking)."""


class Node:
    """One program on the bus (an ECU or a simulator) = one OS process."""

    def __init__(self, name, args, env, log_path):
        self.name, self.args, self.env, self.log_path = name, list(args), env, log_path
        self.proc = None
        self._log = None

    def start(self, *extra):
        exe = config.VECU_BUILD / self.name
        if not exe.exists():
            raise BenchError(f"{exe} not found: build virtual-ecu first (make build)")
        self._log = open(self.log_path, "a", encoding="utf-8")
        self.proc = subprocess.Popen([str(exe), *self.args, *extra], env=self.env,
                                     stdout=self._log, stderr=subprocess.STDOUT)

    def stop(self, timeout=5.0):
        """SIGTERM: the program finishes its loop and exits normally. A normal
        exit matters for Lab 4: gcov writes coverage data only at exit."""
        if self.proc and self.proc.poll() is None:
            self.resume()
            self.proc.terminate()
            try:
                self.proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        if self._log:
            self._log.close()
            self._log = None

    def freeze(self):
        """SIGSTOP: the program halts in the middle of whatever it was doing.
        Its frames stop, exactly like a cut wire seen from the ECU's side."""
        if self.running:
            os.kill(self.proc.pid, signal.SIGSTOP)

    def resume(self):
        if self.proc and self.proc.poll() is None:
            os.kill(self.proc.pid, signal.SIGCONT)

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None


class SignalCache(can.Listener):
    """Keeps the latest value and the history of every message on the bus."""

    def __init__(self, t0, speedup):
        self.t0, self.speedup = t0, speedup
        self.lock = threading.Lock()
        self.latest = {}                     # name -> (t_sim, values)
        self.history = defaultdict(list)     # name -> [(t_sim, values)]
        self.unknown = 0

    def sim_time(self, wall):
        return (wall - self.t0) * self.speedup

    def on_message_received(self, msg):
        name, values = dbc.decode(msg)
        if name is None or values is None:
            self.unknown += 1
            return
        t = self.sim_time(msg.timestamp)
        with self.lock:
            self.latest[name] = (t, values)
            self.history[name].append((t, values))


class SimTimeAsc(can.Listener):
    """Writes the bus traffic to a .asc trace (the text format of Vector
    CANoe/CANalyzer), with timestamps in SIMULATED time so a 10 ms message
    shows 10 ms gaps even when the test ran 5 times faster."""

    def __init__(self, path, t0, speedup):
        self.t0, self.speedup = t0, speedup
        self.writer = can.ASCWriter(str(path))
        self.closed = False

    def on_message_received(self, msg):
        stamped = can.Message(timestamp=self.t0 + (msg.timestamp - self.t0) * self.speedup,
                              arbitration_id=msg.arbitration_id, is_extended_id=False,
                              dlc=msg.dlc, data=msg.data, channel=0, is_rx=True)
        self.writer.on_message_received(stamped)

    def stop(self):
        if not self.closed:        # the Notifier also calls stop(): only close once
            self.closed = True
            self.writer.stop()


def open_bus():
    """vcan0 through python-can's SocketCAN driver if it exists, else our UDP driver."""
    if config.bus_kind() == "socketcan":
        return can.Bus(interface="socketcan", channel=config.VCAN_IF)
    return can.Bus(interface="vecu_udp", channel="vecu")


class SilBench:
    """Start plant + ECU (+ rest-bus), record the bus, offer test helpers."""

    def __init__(self, name="bench", restbus=True, restbus_args=(), speedup=None, trace=True):
        self.name = name
        self.speedup = speedup or config.speedup()
        self.kind = config.bus_kind()
        self.log_dir = config.RESULTS_DIR / "logs" / name
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.trace_path = config.RESULTS_DIR / "traces" / f"{name}.asc" if trace else None

        env = dict(os.environ, SIM_SPEEDUP=f"{self.speedup:g}")
        if self.kind == "udp":
            env["VCAN_BACKEND"] = "udp"
        ifname = config.VCAN_IF
        self.nodes = {n: Node(n, [ifname], env, self.log_dir / f"{n}.log")
                      for n in ("plant", "ecu", "restbus")}
        self.restbus_args = list(restbus_args)

        self.bus = open_bus()
        self.t0 = time.time()
        self.cache = SignalCache(self.t0, self.speedup)
        listeners = [self.cache]
        self._asc = None
        if self.trace_path:
            self.trace_path.parent.mkdir(parents=True, exist_ok=True)
            self._asc = SimTimeAsc(self.trace_path, self.t0, self.speedup)
            listeners.append(self._asc)
        self.notifier = can.Notifier(self.bus, listeners, timeout=0.02)
        try:
            self.nodes["plant"].start()
            self.nodes["ecu"].start()
            if restbus:
                self.nodes["restbus"].start(*self.restbus_args)
            need = ["VEHICLE_SPEED", "ACTUATOR_CMD"] + (["BODY_STATUS"] if restbus else [])
            if self.wait_until(lambda: all(n in self.cache.latest for n in need), within=5.0) is None:
                raise BenchError(f"bench not ready, missing {[n for n in need if n not in self.cache.latest]}; "
                                 f"see {self.log_dir}")
        except Exception:
            self.close()
            raise

    # ---- time ----------------------------------------------------------
    def now(self):
        """Simulated seconds since the bench started."""
        return (time.time() - self.t0) * self.speedup

    def wait(self, sim_seconds):
        time.sleep(max(0.0, sim_seconds) / self.speedup)

    def wait_until(self, condition, within):
        """Poll condition() until it is true. Returns the simulated seconds it
        took, or None if it was still false after `within` seconds."""
        start = self.now()
        while True:
            if condition():
                return self.now() - start
            if self.now() - start > within:
                return None
            time.sleep(0.001)

    # ---- reading the bus ------------------------------------------------
    def value(self, path, default=None):
        """Latest value of 'MESSAGE.Signal', e.g. bench.value('CRUISE_STATUS.CruiseState')."""
        msg, sig = path.split(".", 1)
        with self.cache.lock:
            entry = self.cache.latest.get(msg)
        return entry[1].get(sig, default) if entry else default

    def age(self, msg):
        """Simulated seconds since message `msg` was last seen (inf if never)."""
        with self.cache.lock:
            entry = self.cache.latest.get(msg)
        return self.now() - entry[0] if entry else float("inf")

    def samples(self, path, t_from=0.0, t_to=float("inf")):
        """[(t, value)] of one signal between two simulated times."""
        msg, sig = path.split(".", 1)
        with self.cache.lock:
            hist = list(self.cache.history.get(msg, ()))
        return [(t, v[sig]) for t, v in hist if t_from <= t <= t_to and sig in v]

    def history(self, msg):
        with self.cache.lock:
            return list(self.cache.history.get(msg, ()))

    # ---- driving the bus ------------------------------------------------
    def send(self, name, counter=None, **signals):
        self.bus.send(dbc.encode(name, signals, counter=counter))

    def driver(self, cruise_on, set_speed, brake=False):
        self.send("DRIVER_CMD", CruiseSwitch=int(cruise_on), BrakePedal=int(brake),
                  DriverSetSpeed=float(set_speed))

    FAULTS = {"NONE": 0, "STUCK": 1, "NOISY": 2, "SPIKES": 3}

    def road(self, grade=0.0, sensor_fault="NONE"):
        self.send("ENV_CMD", EnvGrade=float(grade), SensorFault=self.FAULTS[sensor_fault.upper()])

    def inject_speed_frames(self, mode, duration):
        """Fault injection: flood the bus with broken VEHICLE_SPEED frames for
        `duration` simulated seconds, between the plant's good ones.
            bad_checksum   right content, wrong checksum (as if a bit flipped)
            frozen_counter right checksum, alive counter stuck at one value
        The speed value is the current real one, so only the protection is wrong."""
        import random
        end = self.now() + duration
        sent = 0
        while self.now() < end:
            speed = self.value("VEHICLE_SPEED.VehicleSpeed", 0.0)
            counter = 7 if mode == "frozen_counter" else random.randrange(16)
            frame = dbc.encode("VEHICLE_SPEED", {"VehicleSpeed": speed}, counter=counter)
            if mode == "bad_checksum":
                frame.data[7] ^= 0xFF
            elif mode != "frozen_counter":
                raise ValueError(f"unknown injection mode {mode}")
            self.bus.send(frame)
            sent += 1
            time.sleep(0.0002)
        return sent

    # ---- the programs on the bus ---------------------------------------
    def stop_node(self, name):
        self.nodes[name].stop()

    def start_node(self, name, *args):
        self.nodes[name].stop()
        self.nodes[name].start(*args)

    def freeze(self, name):
        self.nodes[name].freeze()

    def resume(self, name):
        self.nodes[name].resume()

    def close(self):
        for node in self.nodes.values():
            node.stop()
        self.notifier.stop()       # also stops the listeners (closes the .asc file)
        self.bus.shutdown()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
