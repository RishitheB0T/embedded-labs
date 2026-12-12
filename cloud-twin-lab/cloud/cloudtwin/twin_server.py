"""
twin_server.py - The digital twin service: one live copy of every car.

Plain idea: for each car in the fleet this service keeps a small object (a
"twin") that is updated by every message the car sends. The twin:

  1. MIRRORS the car: its latest signals ("reported" state) and what the cloud
     last asked it to do ("desired" state). AWS calls this pair a device shadow.
  2. JUDGES the car: it runs its own physics copy and three detectors on every
     sample (see features.py and detectors.py) and raises alerts.
  3. REPLAYS old drives: a replay twin reads a recorded drive from the
     database and goes through exactly the same update() code, so a new
     detector can be tried on yesterday's data ("re-simulation").

It also serves the fleet dashboard (http://localhost:8088) and a small JSON
API, and sends commands down to the cars (vehicles/<car>/cmd).

Java analogy: a Map<String, CarTwin> updated by message listeners (the
Observer pattern), behind a tiny REST controller. Replay is event sourcing:
rebuild an object's state by feeding it its recorded events again.
"""
import json
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import paho.mqtt.client as mqtt
import psycopg

from .detectors import FaultNamer, StatsDetector, WindowDetector, load_bundle
from .features import HOP, WIN, SampleStream, is_gap, window_features

MQTT_HOST = os.environ.get("MQTT_HOST", "localhost")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))
DSN = os.environ.get("DB_DSN", "postgresql://twin:twin@localhost:5432/fleet")
PORT = int(os.environ.get("TWIN_PORT", "8088"))
USE_CAR_MASS = os.environ.get("TWIN_USE_CAR_MASS", "1") != "0"   # 0 = every car is a 1500 kg sedan
STATIC = os.path.join(os.path.dirname(__file__), "static")
COLS = ["speed_kph", "speed_min_kph", "speed_max_kph", "accel_mps2", "throttle_pct", "brake_pct",
        "grade_pct", "set_speed_kph", "cruise_state", "fault_flags", "odometer_m", "ignition",
        "gear", "drive", "route", "bench_fault"]
FAULT_NAMES = ["none", "stuck", "noisy", "spikes", "drift", "brake_drag"]
ROUTE_NAMES = {0: "idle", 1: "commute", 2: "highway", 3: "test loop", 4: "city hills"}
DETECTORS = ("stats", "iforest", "autoencoder")


def utc(ms):
    return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).isoformat()


class CarTwin:
    """Everything the cloud knows about one car, kept up to date by update()."""

    def __init__(self, car_id, bundle, meta=None, replay_of=None):
        self.id, self.bundle, self.replay_of = car_id, bundle, replay_of
        self.meta = dict(meta or {})
        self.online, self.last_seen = False, 0.0
        self.reported, self.desired = {}, {}
        self.history = deque(maxlen=1200)            # 2 minutes of samples
        self.events, self.alerts = deque(maxlen=40), deque(maxlen=40)
        self.samples = 0
        self.likely = None
        mass = self.mass()
        self.stream = SampleStream(mass)
        b = bundle or {}
        self.stats = StatsDetector(b.get("stats_normal"), threshold=b.get("stats_threshold", 4.0))
        self.windows = {n: WindowDetector(n, b[n]) for n in ("iforest", "autoencoder") if n in b}
        self.namer = FaultNamer(b["namer"]) if "namer" in b else None
        self.derived = deque(maxlen=WIN)
        self.since_window, self.prev_ts = 0, None

    def mass(self):
        return float(self.meta.get("mass_kg", 1500.0)) if USE_CAR_MASS else 1500.0

    def set_meta(self, meta):
        self.meta.update({k: v for k, v in meta.items() if k != "online"})
        self.stream.model.mass = self.mass()          # the twin now knows how heavy this car is

    def update(self, s):
        """One sample in (dict with COLS + 'ts' in ms). Returns the alerts it caused."""
        if is_gap(self.prev_ts, s["ts"]):
            self.stream = SampleStream(self.mass())   # a hole in the data: start the slopes afresh
            self.derived.clear()
        self.prev_ts = s["ts"]
        d = self.stream.push(s)
        alerts = []
        if self.stats.update(d, s["ts"] / 1000.0) == "onset":
            alerts.append(self._alert("stats", self.stats.score, self.stats.kind, s["ts"]))
        self.derived.append(d)
        self.since_window += 1
        if len(self.derived) == WIN and self.since_window >= HOP:
            self.since_window = 0
            x = window_features(list(self.derived))
            onsets = [n for n, det in self.windows.items() if det.update(x) == "onset"]
            alarmed = self.stats.alarm or any(det.alarm for det in self.windows.values())
            self.likely = self.namer.name(x) if (self.namer and alarmed) else None
            for n in onsets:
                alerts.append(self._alert(n, self.windows[n].score, "", s["ts"]))
        self.reported = s
        self.samples += 1
        self.history.append((s["ts"], s["speed_kph"], s["set_speed_kph"], s["throttle_pct"], s["brake_pct"],
                             self.ratio("stats"), self.ratio("iforest"), self.ratio("autoencoder"),
                             int(s["bench_fault"])))
        for a in alerts:
            a["likely"] = self.likely
            self.alerts.appendleft(a)
        return alerts

    def ratio(self, name):
        """Score divided by its alarm line: 1.0 = exactly on the line. Lets one chart hold all three."""
        if name == "stats":
            return round(self.stats.score / self.stats.threshold, 3) if self.stats.normal else None
        det = self.windows.get(name)
        return round(det.score / det.threshold, 3) if det else None

    def _alert(self, detector, score, kind, ts):
        return {"car": self.replay_of or self.id, "ts": ts, "time": utc(ts), "detector": detector,
                "kind": kind, "score": round(float(score), 3), "replay": bool(self.replay_of)}

    def alarms(self):
        out = {"stats": self.stats.alarm}
        out.update({n: det.alarm for n, det in self.windows.items()})
        return out

    def summary(self):
        r = self.reported
        stale = (time.time() - self.last_seen) > 5 if not self.replay_of else False
        return {
            "id": self.id, "replay_of": self.replay_of, "meta": self.meta,
            "online": self.online and not stale, "stale": stale, "samples": self.samples,
            "speed_kph": r.get("speed_kph"), "set_speed_kph": r.get("set_speed_kph"),
            "throttle_pct": r.get("throttle_pct"), "brake_pct": r.get("brake_pct"),
            "grade_pct": r.get("grade_pct"), "cruise_state": r.get("cruise_state"),
            "fault_flags": r.get("fault_flags"), "drive": r.get("drive"),
            "route": ROUTE_NAMES.get(r.get("route"), "?"),
            "bench_fault": FAULT_NAMES[int(r.get("bench_fault") or 0)] if r else "none",
            "time": utc(r["ts"]) if r else None,
            "scores": {n: self.ratio(n) for n in DETECTORS},
            "alarms": self.alarms(), "kind": self.stats.kind,
            "learning": self.stats.normal is None,
            "likely": self.likely,
            "shadow": self.shadow(),
        }

    def shadow(self):
        """Desired (what the cloud asked) next to reported (what the car says), like an AWS device shadow."""
        r, d = self.reported, self.desired
        if not d:
            return {"desired": None, "in_sync": True}
        age = time.time() - d["at"]
        checks = []
        if d.get("type") == "cruise":
            checks.append(abs((r.get("set_speed_kph") or 0) - d.get("set_speed", 0)) < 0.5)
        if d.get("type") == "fault":
            checks.append(FAULT_NAMES[int(r.get("bench_fault") or 0)] == d.get("fault"))
        return {"desired": d, "age_s": round(age, 1), "in_sync": all(checks),
                "expired": age > 60}                   # after 60 s the test bench drives again

    def history_json(self, seconds):
        if not self.history:
            return {}
        cut = self.history[-1][0] - seconds * 1000
        rows = [h for h in self.history if h[0] >= cut]
        keys = ["ts", "speed", "set", "throttle", "brake", "stats", "iforest", "autoencoder", "bench_fault"]
        return {k: [row[i] for row in rows] for i, k in enumerate(keys)}


class Fleet:
    def __init__(self):
        self.lock = threading.RLock()
        self.bundle = load_bundle()
        self.cars = {}
        self.replay = None
        self.connected = False
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="twin-service",
                                  protocol=mqtt.MQTTv311)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = lambda *a: setattr(self, "connected", False)
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(1, 8)
        self.client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=10)
        self.client.loop_start()

    def models(self):
        b = self.bundle
        if not b:
            return {"loaded": False}
        return {"loaded": True, "trained_at": b.get("trained_at"), "detectors": [n for n in DETECTORS if n == "stats" or n in b],
                "namer": "namer" in b, "summary": b.get("summary", {})}

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        self.connected = not reason_code.is_failure
        for t in ("telemetry", "status", "events"):
            client.subscribe(f"vehicles/+/{t}", qos=1)
        print(f"[twin] connected to the broker {MQTT_HOST}:{MQTT_PORT}", flush=True)

    def twin(self, car):
        if car not in self.cars:
            self.cars[car] = CarTwin(car, self.bundle)
        return self.cars[car]

    def _on_message(self, client, userdata, msg):
        try:
            _, car, kind = msg.topic.split("/")
            data = json.loads(msg.payload)
        except ValueError:
            return
        alerts = []
        with self.lock:
            tw = self.twin(car)
            if kind == "status":
                tw.online = bool(data.get("online"))
                if data.get("online"):
                    tw.set_meta(data)
            elif kind == "events":
                tw.events.appendleft(data)
            elif kind == "telemetry":
                tw.online, tw.last_seen = True, time.time()
                sig = data["signals"]
                for i in range(data["n"]):
                    s = {c: sig[c][i] for c in COLS}
                    s["ts"] = data["t0"] + i * data["dt_ms"]
                    alerts += tw.update(s)
        for a in alerts:
            client.publish(f"vehicles/{car}/alerts", json.dumps(a), qos=1)
            print(f"[twin] ALERT {car} {a['detector']} {a['kind']} score={a['score']} likely={a['likely']}", flush=True)

    def command(self, car, cmd):
        kind = cmd.get("type")
        if kind == "cruise":
            kph = float(cmd.get("set_speed", 80))
            if not 30 <= kph <= 150:
                raise ValueError("set_speed must be 30..150 km/h (the ECU's limits)")
            cmd = {"type": "cruise", "on": bool(cmd.get("on", True)), "set_speed": kph}
        elif kind == "fault":
            if cmd.get("fault") not in FAULT_NAMES:
                raise ValueError(f"fault must be one of {FAULT_NAMES}")
            cmd = {"type": "fault", "fault": cmd["fault"]}
        elif kind == "brake":
            cmd = {"type": "brake"}
        else:
            raise ValueError("type must be cruise, fault or brake")
        with self.lock:
            if car not in self.cars:
                raise KeyError(car)
            self.cars[car].desired = dict(cmd, at=time.time())
        self.client.publish(f"vehicles/{car}/cmd", json.dumps(cmd), qos=1)
        return cmd

    # ---- replay ------------------------------------------------------------
    def start_replay(self, car, drive, speed):
        rows = db_query(f"SELECT (extract(epoch FROM time) * 1000)::bigint AS ts, {', '.join(COLS)} "
                        "FROM telemetry WHERE car_id = %s AND drive = %s ORDER BY time", (car, int(drive)))
        if not rows:
            raise KeyError(f"no samples for {car} drive {drive}")
        self.stop_replay()
        with self.lock:
            meta = self.cars[car].meta if car in self.cars else {}
            self.replay = Replay(self, car, int(drive), rows, float(speed), meta)
        return self.replay.status()

    def stop_replay(self):
        if self.replay:
            self.replay.running = False


class Replay:
    """Feed a recorded drive into a fresh twin, through the very same update() as live data."""

    def __init__(self, fleet, car, drive, rows, speed, meta):
        self.fleet, self.car, self.drive, self.rows, self.speed = fleet, car, drive, rows, speed
        self.twin = CarTwin(f"{car}~replay", fleet.bundle, meta=meta, replay_of=car)
        self.twin.online = True
        self.i, self.running, self.done, self.alerts = 0, True, False, []
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        start, t0 = time.monotonic(), self.rows[0][0]
        for i, row in enumerate(self.rows):
            if not self.running:
                break
            if self.speed > 0:                         # speed 0 = as fast as possible
                wait = (row[0] - t0) / 1000.0 / self.speed - (time.monotonic() - start)
                if wait > 0.02:
                    time.sleep(wait)
            s = dict(zip(["ts"] + COLS, row))
            with self.fleet.lock:
                self.alerts += self.twin.update(s)
            self.i = i + 1
        self.done, self.running = True, False

    def status(self):
        first, last = self.rows[0][0], self.rows[-1][0]
        return {"car": self.car, "drive": self.drive, "speed": self.speed, "samples": len(self.rows),
                "done_samples": self.i, "progress": round(self.i / len(self.rows), 3),
                "running": self.running, "done": self.done, "start": utc(first), "end": utc(last),
                "minutes": round((last - first) / 60000.0, 2), "alerts": self.alerts[-20:]}


def db_query(sql, args=()):
    with psycopg.connect(DSN, connect_timeout=3) as conn, conn.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall()


def drives(car):
    rows = db_query(
        "SELECT drive, min(route), min(time), max(time), count(*), "
        "       array_remove(array_agg(DISTINCT bench_fault), 0::smallint) "
        "FROM telemetry WHERE car_id = %s AND drive > 0 "
        "GROUP BY drive ORDER BY min(time) DESC LIMIT 40", (car,))
    return [{"drive": r[0], "route": ROUTE_NAMES.get(r[1], "?"), "start": r[2].isoformat(), "end": r[3].isoformat(),
             "minutes": round((r[3] - r[2]).total_seconds() / 60.0, 2), "samples": r[4],
             "faults": [FAULT_NAMES[f] for f in r[5]]} for r in rows]


def recent_alerts(limit=30):
    rows = db_query("SELECT time, car_id, detector, kind, score, detail FROM alerts ORDER BY time DESC LIMIT %s", (limit,))
    return [{"time": r[0].isoformat(), "car": r[1], "detector": r[2], "kind": r[3], "score": r[4],
             "likely": (r[5] or {}).get("likely")} for r in rows]


def make_handler(fleet):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _json(self, code, obj):
            body = json.dumps(obj, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            parts = url.path.strip("/").split("/")
            try:
                if url.path in ("/", "/index.html"):
                    with open(os.path.join(STATIC, "index.html"), "rb") as f:
                        body = f.read()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif url.path == "/api/health":
                    self._json(200 if fleet.connected else 503, {"mqtt": fleet.connected, "cars": len(fleet.cars)})
                elif url.path == "/api/fleet":
                    with fleet.lock:
                        cars = [c.summary() for c in sorted(fleet.cars.values(), key=lambda c: c.id)]
                        rp = fleet.replay.status() if fleet.replay else None
                        if fleet.replay:
                            cars.append(fleet.replay.twin.summary())
                    self._json(200, {"cars": cars, "replay": rp, "models": fleet.models(),
                                     "use_car_mass": USE_CAR_MASS, "server_time": utc(time.time() * 1000)})
                elif parts[:2] == ["api", "car"] and len(parts) == 3:
                    with fleet.lock:
                        tw = fleet.replay.twin if (fleet.replay and parts[2] == fleet.replay.twin.id) else fleet.cars.get(parts[2])
                        if tw is None:
                            return self._json(404, {"error": "no such car"})
                        out = {"summary": tw.summary(), "history": tw.history_json(float(q.get("seconds", 60))),
                               "events": list(tw.events)[:15], "alerts": list(tw.alerts)[:15]}
                    self._json(200, out)
                elif url.path == "/api/drives":
                    self._json(200, {"car": q.get("car"), "drives": drives(q.get("car", ""))})
                elif url.path == "/api/alerts":
                    self._json(200, {"alerts": recent_alerts(int(q.get("limit", 30)))})
                elif url.path == "/api/replay":
                    self._json(200, {"replay": fleet.replay.status() if fleet.replay else None})
                else:
                    self._json(404, {"error": "not found"})
            except psycopg.Error as e:
                self._json(503, {"error": f"database: {e.__class__.__name__}"})

        def do_POST(self):
            url = urlparse(self.path)
            parts = url.path.strip("/").split("/")
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if parts[:2] == ["api", "car"] and len(parts) == 4 and parts[3] == "cmd":
                    self._json(200, {"ok": True, "sent": fleet.command(parts[2], body)})
                elif url.path == "/api/replay":
                    self._json(200, {"ok": True, "replay": fleet.start_replay(body["car"], body["drive"], body.get("speed", 10))})
                elif url.path == "/api/replay/stop":
                    fleet.stop_replay()
                    self._json(200, {"ok": True})
                else:
                    self._json(404, {"error": "not found"})
            except KeyError as e:
                self._json(404, {"error": f"not found: {e}"})
            except (ValueError, TypeError) as e:
                self._json(400, {"error": str(e)})
            except psycopg.Error as e:
                self._json(503, {"error": f"database: {e.__class__.__name__}"})
    return Handler


def main():
    fleet = Fleet()
    m = fleet.models()
    print(f"[twin] models: {'loaded, trained ' + str(m['trained_at']) if m['loaded'] else 'none yet (statistics only; run the training job)'}", flush=True)
    print(f"[twin] per-car mass: {'on' if USE_CAR_MASS else 'OFF (every car treated as a 1500 kg sedan)'}", flush=True)
    print(f"[twin] dashboard on http://localhost:{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), make_handler(fleet)).serve_forever()


if __name__ == "__main__":
    main()
