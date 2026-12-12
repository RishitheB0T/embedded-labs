#!/usr/bin/env python3
"""
driver.py - The test bench for one car: it plays the driver and the road.

Plain idea: every car in the fleet keeps doing "drives". A drive is a route
made of segments: how long, how steep the road is, and what cruise speed the
driver sets. Sometimes the bench also injects a fault in the middle of a
drive, so the cloud has something to find. Everything happens as CAN frames
on the car's own bus, exactly like a hardware test bench would do it:

    DRIVER_CMD  0x300  cruise switch + set speed           (the driver's hand)
    ENV_CMD     0x310  road grade + injected fault          (the test bench)
    BENCH_INFO  0x311  which drive and route is running     (the bench's marker)
    BODY_STATUS 0x320  ignition + gear: virtual-ecu's C restbus sends this

Time: this program follows SIMULATED time, counted from the plant's 10 ms
VEHICLE_SPEED frames, so it stays in step when SIM_SPEEDUP makes the whole
car run faster than real time.

Hand-over: if somebody else (the cloud, through the gateway) sends a driver
or test-bench command, the bench steps back for 60 s, like a test engineer
taking the wheel. Then it carries on with its own script.

Java analogy: a JUnit test that walks a system under test through a script
of steps. Each Segment is a small record class.

Settings (environment variables):
    CAR_ROUTE    commute | highway | test_loop | city_hills
    FAULT_RATE   chance (0..1) that a drive contains one injected fault
    FAULT_TYPES  comma list from: stuck,noisy,spikes,drift,brake_drag
    CAR_SEED     seed for the random route variations
"""
import os
import random
import struct
import subprocess
import sys
import time
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pytools import messages as M  # noqa: E402  (virtual-ecu's encoders)
from pytools.vbus import Bus  # noqa: E402       (virtual-ecu's bus access)

BENCH_INFO = 0x311
FAULT_CODES = {"none": 0, "stuck": 1, "noisy": 2, "spikes": 3, "drift": 4, "brake_drag": 5}
FAULT_LENGTH_S = {"stuck": 40, "noisy": 40, "spikes": 20, "drift": 60, "brake_drag": 60}
HANDOVER_S = 60.0


@dataclass
class Segment:
    seconds: float
    grade_pct: float
    set_kph: float


# Base routes: (seconds, grade %, cruise set speed km/h). Every drive varies them a little.
ROUTES = {
    "commute": (1, [(45, 0, 70), (40, 3, 70), (35, 5, 60), (40, -2, 80), (45, 0, 90), (35, -4, 80), (40, 2, 70), (40, 0, 60)]),
    "highway": (2, [(60, 0, 110), (60, 1.5, 120), (60, -1, 130), (60, 0, 100), (60, 2, 110)]),
    "test_loop": (3, [(45, 0, 80), (45, 2, 80), (40, 4, 70), (45, 0, 90), (40, -3, 90), (45, 1, 70), (40, 0, 80)]),
    "city_hills": (4, [(30, 0, 50), (30, 6, 40), (30, 8, 40), (30, -5, 50), (30, 0, 60), (30, 4, 50), (30, -8, 40), (30, 0, 70)]),
}


def plan_drive(route, rng, fault_rate, fault_types):
    """Return (segments, fault) for one drive. fault = (name, start_s, end_s) or None."""
    _, base = ROUTES[route]
    segs = []
    for sec, grade, kph in base:
        g = grade * rng.uniform(0.8, 1.2) + rng.gauss(0, 0.4) if grade else rng.gauss(0, 0.3)
        v = min(150, max(30, 5 * round((kph + rng.uniform(-10, 10)) / 5)))
        segs.append(Segment(round(sec * rng.uniform(0.8, 1.2), 1), round(g, 1), v))
    total = sum(s.seconds for s in segs)
    fault = None
    if fault_types and rng.random() < fault_rate:
        name = rng.choice(fault_types)
        length = FAULT_LENGTH_S[name] * rng.uniform(0.75, 1.25)
        start = rng.uniform(60, max(61, total - length - 30))
        fault = (name, round(start, 1), round(start + length, 1))
    return segs, fault


class Bench:
    def __init__(self, ifname):
        self.bus = Bus(ifname)
        self.sim_t = 0.0
        self.last_counter = None
        self.cruise_state = 0
        self.fault_since = None
        self.handover_until = -1.0
        self.last_driver = (True, 80.0)   # last DRIVER_CMD seen from anyone: (cruise_on, set_kph)
        self.current_grade = 0.0

    # ---- sending -----------------------------------------------------------
    def send_driver(self, on, kph):
        self.bus.send(*M.driver_cmd(on, kph))
        self.last_driver = (on, kph)

    def send_env(self, grade, fault_name):
        self.bus.send(M.ENV_CMD, struct.pack("<hB", int(round(grade * 10)), FAULT_CODES[fault_name]))
        self.current_grade = grade

    def send_info(self, drive_id, route_id):
        self.bus.send(BENCH_INFO, struct.pack("<IB", drive_id & 0xFFFFFFFF, route_id))

    # ---- listening ---------------------------------------------------------
    def poll(self, timeout):
        """Read the bus for up to `timeout` wall seconds; keep sim time and car state."""
        frame = self.bus.recv(timeout=timeout)
        if frame is None:
            return
        can_id, data = frame
        if can_id == M.VEHICLE_SPEED and len(data) == 8:
            c = data[6] & 0x0F
            if self.last_counter is None:
                self.sim_t += 0.01
            else:
                step = (c - self.last_counter) % 16
                self.sim_t += 0.01 * step          # a skipped counter = a lost frame
            self.last_counter = c
        elif can_id == M.CRUISE_STATUS and len(data) == 4:
            self.cruise_state = data[0]
        elif can_id in (M.DRIVER_CMD, M.ENV_CMD):
            # Our own frames never come back (the bus filters echoes), so this
            # one came from someone else: the cloud is driving. Step back.
            self.handover_until = self.sim_t + HANDOVER_S
            d = M.decode(can_id, data)
            if can_id == M.DRIVER_CMD and d:
                self.last_driver = (d["cruise_on"], d["set_speed_kph"])
            elif can_id == M.ENV_CMD and len(data) == 3:
                self.current_grade = struct.unpack_from("<h", data)[0] / 10.0
            print(f"[bench] t={self.sim_t:7.1f}s someone else sent 0x{can_id:X}: pausing the script for {HANDOVER_S:.0f} s", flush=True)

    def wait_until(self, t_target, drive_id, route_id):
        """Run the bus until sim time reaches t_target. Also: BENCH_INFO, cruise fault recovery."""
        next_info = self.sim_t
        while self.sim_t < t_target:
            self.poll(0.02)
            if self.sim_t >= next_info:
                self.send_info(drive_id, route_id)
                next_info = self.sim_t + 0.5
            # The cruise ECU went to FAULT (it saw an impossible speed jump).
            # A human would switch cruise off, wait, and switch it on again.
            if self.cruise_state == 2:
                if self.fault_since is None:
                    self.fault_since = self.sim_t
                elif self.sim_t - self.fault_since > 2.0:
                    on, kph = self.last_driver
                    self.bus.send(*M.driver_cmd(False, kph))
                    self.poll(0.05)
                    self.bus.send(*M.driver_cmd(True, kph))
                    self.fault_since = self.sim_t + 3.0   # give it 5 s before trying again
            else:
                self.fault_since = None

    def handed_over(self):
        return self.sim_t < self.handover_until


def main():
    ifname = os.environ.get("VCAN_IF", "vcan0")
    route = os.environ.get("CAR_ROUTE", "commute")
    fault_rate = float(os.environ.get("FAULT_RATE", "0"))
    fault_types = [f for f in os.environ.get("FAULT_TYPES", "stuck,noisy,spikes,drift,brake_drag").split(",") if f in FAULT_CODES and f != "none"]
    rng = random.Random(os.environ.get("CAR_SEED", "1") + route)
    route_id, _ = ROUTES[route]

    # The body ECU (ignition on, gear D) is virtual-ecu's C restbus, running beside us.
    restbus = subprocess.Popen([os.environ.get("RESTBUS", "/app/build/restbus"), ifname])
    bench = Bench(ifname)
    print(f"[bench] route={route} fault_rate={fault_rate} faults={fault_types}", flush=True)

    # Wait until the plant is alive (its frames give us the clock).
    while bench.last_counter is None:
        bench.poll(0.5)

    drive_no = 0
    try:
        while True:
            drive_no += 1
            drive_id = int(time.time())          # unique enough: drives start seconds apart
            segs, fault = plan_drive(route, rng, fault_rate, fault_types)
            t0 = bench.sim_t
            desc = f"{fault[0]} at {fault[1]:.0f}-{fault[2]:.0f} s" if fault else "no fault"
            print(f"[bench] drive {drive_no} (id {drive_id}) starts at t={t0:.1f}s: {len(segs)} segments, {desc}", flush=True)

            # Build the drive's timeline: moments where something changes.
            events, t = [], 0.0
            for s in segs:
                events.append((t, "segment", s))
                t += s.seconds
            if fault:
                events.append((fault[1], "fault_on", fault[0]))
                events.append((fault[2], "fault_off", fault[0]))
            events.sort(key=lambda e: e[0])

            grade, fault_now, set_kph = 0.0, "none", 80.0
            for t_rel, kind, arg in events:
                bench.wait_until(t0 + t_rel, drive_id, route_id)
                if kind == "segment":
                    grade, set_kph = arg.grade_pct, arg.set_kph
                elif kind == "fault_on":
                    fault_now = arg
                else:
                    fault_now = "none"
                if bench.handed_over():
                    continue                     # the cloud has the wheel right now
                bench.send_env(grade, fault_now)
                if kind == "segment":
                    bench.send_driver(True, set_kph)
                if kind != "segment":
                    print(f"[bench] t={bench.sim_t:7.1f}s fault -> {fault_now}", flush=True)
            bench.wait_until(t0 + t, drive_id, route_id)
            if not bench.handed_over():
                bench.send_env(grade, "none")       # never carry a fault into the next drive
    finally:
        restbus.terminate()


if __name__ == "__main__":
    main()
