#!/usr/bin/env python3
"""
gateway.py - The car's link to the cloud: a CAN-to-cloud gateway.

Plain idea: the car's CAN bus carries about 230 tiny frames every second.
The cloud does not want raw bytes at that rate. So the gateway:

  1. DECODES every frame into named signals, using the DBC file (fleet.dbc).
  2. SAMPLES the signals 10 times a second. Throttle, brake and acceleration
     are averaged over each 100 ms; for speed it keeps the last value plus the
     smallest and largest value, so a 10 ms spike is not lost.
  3. BATCHES 10 samples into one JSON message per second.
  4. PUBLISHES it over MQTT to the broker, topic vehicles/<car>/telemetry.
  5. BUFFERS messages while the broker cannot be reached and sends them later,
     oldest first ("store and forward": a car driving through a tunnel).
  6. LISTENS on vehicles/<car>/cmd and turns cloud commands into CAN frames.

In a real car this job belongs to the TCU (telematics control unit) or a
central gateway ECU. AWS calls the same idea an "edge agent".

Java analogy: an Adapter (design pattern). CAN bytes go in one side, JSON
objects come out the other, like a Jackson ObjectMapper fed by a socket.

Settings (environment variables): CAR_ID, CAR_MODEL, CAR_MASS_KG, MQTT_HOST,
MQTT_PORT, VCAN_IF, DBC_FILE, SAMPLE_HZ (10), BATCH (10).
"""
import collections
import json
import os
import struct
import sys
import threading
import time

import cantools
import paho.mqtt.client as mqtt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pytools.messages import checksum  # noqa: E402  (virtual-ecu's E2E checksum)
from pytools.vbus import Bus  # noqa: E402

CAR = os.environ.get("CAR_ID", "car-01")
HOST = os.environ.get("MQTT_HOST", "localhost")
PORT = int(os.environ.get("MQTT_PORT", "1883"))
IFNAME = os.environ.get("VCAN_IF", "vcan0")
DBC = os.environ.get("DBC_FILE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "fleet.dbc"))
TICKS_PER_SAMPLE = 100 // int(os.environ.get("SAMPLE_HZ", "10"))   # plant ticks are 10 ms
BATCH = int(os.environ.get("BATCH", "10"))
BACKLOG_MAX = 3600            # one hour of messages: older ones are dropped first
TOPIC = f"vehicles/{CAR}"
FAULT_CODES = {"none": 0, "stuck": 1, "noisy": 2, "spikes": 3, "drift": 4, "brake_drag": 5}

# Which signals go to the cloud, under which name, and how each 100 ms is summarised.
# (A real fleet calls this list a "data collection campaign".)
COLUMNS = ["speed_kph", "speed_min_kph", "speed_max_kph", "accel_mps2", "throttle_pct", "brake_pct",
           "grade_pct", "set_speed_kph", "cruise_state", "fault_flags", "odometer_m", "ignition",
           "gear", "drive", "route", "bench_fault"]


class Gateway:
    def __init__(self):
        self.db = cantools.database.load_file(DBC)
        self.bus = Bus(IFNAME)
        self.lock = threading.Lock()
        self.backlog = collections.deque(maxlen=BACKLOG_MAX)
        self.dropped = 0
        self.seq = 0
        self.tick = None            # plant ticks (10 ms each) since we started listening
        self.last_counter = None
        self.next_sample_tick = None
        self.start_ms = int(time.time() * 1000)
        self.state = {c: 0 for c in COLUMNS}
        self.acc = {"accel": [], "throttle": [], "brake": [], "speed": []}
        self.rows = []
        self.t0_ms = None
        self.quality = {"lost_frames": 0, "bad_frames": 0}
        self.last_events = {}
        self.client = self._make_client()

    # ---------------------------------------------------------------- MQTT
    def _make_client(self):
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"gw-{CAR}", protocol=mqtt.MQTTv311)
        # Last Will: if we vanish without saying goodbye, the BROKER publishes
        # this for us. Retained = new subscribers get it straight away.
        c.will_set(f"{TOPIC}/status", json.dumps({"car": CAR, "online": False}), qos=1, retain=True)
        c.on_connect = self._on_connect
        c.on_disconnect = lambda *a: print(f"[gw {CAR}] broker connection lost: buffering", flush=True)
        c.on_message = self._on_command
        c.reconnect_delay_set(min_delay=1, max_delay=8)
        c.connect_async(HOST, PORT, keepalive=5)
        c.loop_start()              # paho's own thread: network I/O + automatic reconnects
        return c

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            return
        birth = {"car": CAR, "online": True, "model": os.environ.get("CAR_MODEL", "Sedan"),
                 "mass_kg": float(os.environ.get("CAR_MASS_KG", "1500")),
                 "route": os.environ.get("CAR_ROUTE", "?"), "sample_hz": 100 // TICKS_PER_SAMPLE,
                 "batch": BATCH, "dbc": os.path.basename(DBC), "gateway": "1.0"}
        client.publish(f"{TOPIC}/status", json.dumps(birth), qos=1, retain=True)
        client.subscribe(f"{TOPIC}/cmd", qos=1)
        print(f"[gw {CAR}] connected to {HOST}:{PORT}; {len(self.backlog)} messages waiting", flush=True)

    def _on_command(self, client, userdata, msg):
        """Cloud -> car. Runs in paho's thread; turns JSON into CAN frames."""
        try:
            cmd = json.loads(msg.payload)
            kind = cmd.get("type")
            if kind == "cruise":
                on, kph = bool(cmd.get("on", True)), float(cmd.get("set_speed", 80))
                self.bus.send(0x300, struct.pack("<BH", 1 if on else 0, int(round(kph * 100))))
            elif kind == "brake":
                kph = float(self.state["set_speed_kph"] or 80)
                self.bus.send(0x300, struct.pack("<BH", 2, int(round(kph * 100))))
                time.sleep(0.2)
                self.bus.send(0x300, struct.pack("<BH", 0, int(round(kph * 100))))
            elif kind == "fault":
                code = FAULT_CODES[cmd.get("fault", "none")]
                grade = float(self.state["grade_pct"])           # keep the road as it is
                self.bus.send(0x310, struct.pack("<hB", int(round(grade * 10)), code))
            else:
                raise ValueError(f"unknown command type {kind!r}")
            self._event("command", cmd)
            print(f"[gw {CAR}] command from cloud: {cmd}", flush=True)
        except (ValueError, KeyError, TypeError) as e:
            self._event("command_rejected", {"error": str(e)})

    def _queue(self, topic, payload):
        with self.lock:
            if len(self.backlog) == self.backlog.maxlen:
                self.dropped += 1
            self.backlog.append((topic, payload))

    def flush(self):
        """Send buffered messages, oldest first, while the broker is reachable."""
        with self.lock:
            while self.backlog and self.client.is_connected():
                topic, payload = self.backlog[0]
                info = self.client.publish(topic, payload, qos=1)
                if info.rc != mqtt.MQTT_ERR_SUCCESS:
                    break
                self.backlog.popleft()

    def _event(self, kind, value):
        ts = self.start_ms + int((self.tick or 0) * 10)
        self._queue(f"{TOPIC}/events", json.dumps({"car": CAR, "ts": ts, "kind": kind, "value": value}))

    # ---------------------------------------------------------------- CAN
    def on_frame(self, can_id, data):
        if can_id in (0x100, 0x200) and (len(data) != 8 or checksum(data) != data[7]):
            self.quality["bad_frames"] += 1          # E2E check failed: never trust it
            return
        try:
            sig = self.db.decode_message(can_id, bytes(data), decode_choices=False)
        except (KeyError, ValueError):
            return                                    # not in our DBC
        s = self.state
        if can_id == 0x100:                           # VEHICLE_SPEED: also our clock
            c = int(sig["SpeedCounter"])
            if self.last_counter is None:
                self.tick, self.next_sample_tick = 0, TICKS_PER_SAMPLE
            else:
                step = (c - self.last_counter) % 16
                if step == 0:
                    return                            # repeated frame
                self.quality["lost_frames"] += step - 1
                self.tick += step
            self.last_counter = c
            s["speed_kph"] = sig["VehicleSpeed"]
            s["grade_pct"] = sig["RoadGrade"]
            self.acc["speed"].append(sig["VehicleSpeed"])
            self.acc["accel"].append(sig["VehicleAccel"])
            if self.tick >= self.next_sample_tick:
                self.take_sample()
        elif can_id == 0x200:
            self.acc["throttle"].append(sig["ThrottleCmd"])
            self.acc["brake"].append(sig["BrakeCmd"])
        elif can_id == 0x210:
            s["cruise_state"], s["set_speed_kph"], s["fault_flags"] = (
                int(sig["CruiseState"]), sig["CruiseSetSpeed"], int(sig["CruiseFaultFlags"]))
        elif can_id == 0x101:
            s["odometer_m"] = sig["Distance"]
        elif can_id == 0x320:
            s["ignition"], s["gear"] = int(sig["Ignition"]), int(sig["Gear"])
        elif can_id == 0x310:
            s["bench_fault"] = int(sig["SensorFault"])
        elif can_id == 0x311:
            s["drive"], s["route"] = int(sig["BenchDrive"]), int(sig["BenchRoute"])

    def take_sample(self):
        k = self.tick // TICKS_PER_SAMPLE                 # sample number since start
        self.next_sample_tick = (k + 1) * TICKS_PER_SAMPLE
        a, s = self.acc, self.state
        mean = lambda xs, last: sum(xs) / len(xs) if xs else last   # noqa: E731
        row = dict(s)
        row["speed_min_kph"] = min(a["speed"]) if a["speed"] else s["speed_kph"]
        row["speed_max_kph"] = max(a["speed"]) if a["speed"] else s["speed_kph"]
        row["accel_mps2"] = mean(a["accel"], s.get("accel_mps2", 0))
        row["throttle_pct"] = mean(a["throttle"], s.get("throttle_pct", 0))
        row["brake_pct"] = mean(a["brake"], s.get("brake_pct", 0))
        s["accel_mps2"], s["throttle_pct"], s["brake_pct"] = row["accel_mps2"], row["throttle_pct"], row["brake_pct"]
        for xs in a.values():
            xs.clear()
        if self.t0_ms is None:
            self.t0_ms = self.start_ms + k * 100
        self.rows.append(row)
        for key in ("cruise_state", "fault_flags", "bench_fault", "drive"):   # changes worth an event
            if self.last_events.get(key) != row[key]:
                if key in self.last_events:
                    self._event(key, {"from": self.last_events[key], "to": row[key]})
                self.last_events[key] = row[key]
        if len(self.rows) >= BATCH:
            self.publish_batch()

    def publish_batch(self):
        """Columns, not rows: each signal name is written once, not ten times."""
        msg = {"car": CAR, "seq": self.seq, "t0": self.t0_ms, "dt_ms": 10 * TICKS_PER_SAMPLE,
               "n": len(self.rows), "quality": dict(self.quality),
               "signals": {c: [round(r[c], 3) if isinstance(r[c], float) else r[c] for r in self.rows] for c in COLUMNS}}
        self._queue(f"{TOPIC}/telemetry", json.dumps(msg, separators=(",", ":")))
        self.seq += 1
        self.rows, self.t0_ms = [], None

    def run(self):
        print(f"[gw {CAR}] reading CAN on {IFNAME} ({self.bus.backend}), DBC {os.path.basename(DBC)}, "
              f"{100 // TICKS_PER_SAMPLE} Hz x {BATCH} per message -> mqtt://{HOST}:{PORT}/{TOPIC}/...", flush=True)
        last_flush = 0.0
        while True:
            frame = self.bus.recv(timeout=0.2)
            if frame:
                self.on_frame(*frame)
            now = time.monotonic()
            if now - last_flush > 0.05:
                self.flush()
                last_flush = now


if __name__ == "__main__":
    Gateway().run()
