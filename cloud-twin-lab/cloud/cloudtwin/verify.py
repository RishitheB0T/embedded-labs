"""
verify.py - End-to-end checks of the running stack. Each check prints PASS or FAIL.
scripts/verify.sh runs all of them in order (it also stops and starts containers).

    docker compose run --rm verify live | command | fault <car> <fault> [kind] | gap <unix_s> |
                                    offline <car> <0|1> | replay | models
"""
import json
import os
import sys
import time
import urllib.request

import paho.mqtt.client as mqtt
import psycopg

TWIN = os.environ.get("TWIN_URL", "http://twin:8088")
DSN = os.environ.get("DB_DSN", "postgresql://twin:twin@db:5432/fleet")
MQTT_HOST = os.environ.get("MQTT_HOST", "mosquitto")
failures = 0


def check(name, ok, detail=""):
    global failures
    failures += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""), flush=True)


def api(path, body=None):
    req = urllib.request.Request(TWIN + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def db(sql, args=()):
    with psycopg.connect(DSN) as conn, conn.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall()


def wait_for(fn, timeout, every=1.0):
    end = time.time() + timeout
    while True:
        v = fn()
        if v or time.time() > end:
            return v
        time.sleep(every)


def car(cid):
    return api(f"/api/car/{cid}")["summary"]


def live():
    got = {}
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    c.on_message = lambda cl, u, m: got.setdefault(m.topic.split("/")[1], []).append(m.payload)
    c.connect(MQTT_HOST, 1883)
    c.subscribe("vehicles/+/telemetry", qos=1)
    c.loop_start()
    time.sleep(4)
    c.loop_stop()
    check("MQTT: telemetry arrives from all 4 cars", len(got) == 4, ", ".join(sorted(got)))
    sizes = [len(p) for ps in got.values() for p in ps]
    m = json.loads(next(iter(got.values()))[0]) if got else {}
    check("MQTT: one message = 10 samples, 100 ms apart, under AWS's 5 KB billing block",
          m.get("n") == 10 and m.get("dt_ms") == 100 and sizes and max(sizes) < 5120,
          f"largest {max(sizes) if sizes else '?'} bytes")
    rows = db("SELECT car_id, count(*), extract(epoch FROM now() - max(time)) FROM telemetry GROUP BY car_id")
    check("Database: rows stored for all 4 cars", len(rows) == 4, ", ".join(f"{r[0]}: {r[1]}" for r in rows))
    lag = max(r[2] for r in rows) if rows else 99
    check("Database: newest row is under 3 s old (ingest keeps up)", lag < 3, f"{lag:.2f} s")
    agg = db("SELECT count(*), round(avg(avg_speed_kph)::numeric, 1) FROM telemetry_1m")
    check("Database: the per-minute continuous aggregate answers", agg[0][0] > 0, f"{agg[0][0]} car-minutes")
    f = api("/api/fleet")
    cars = {x["id"]: x for x in f["cars"]}
    check("Twin: 4 cars online", sum(1 for x in cars.values() if x["online"] and not x["replay_of"]) == 4)
    check("Twin: learnt the van's mass from its birth message", cars.get("car-04", {}).get("meta", {}).get("mass_kg") == 2100)


def command():
    api("/api/car/car-02/cmd", {"type": "cruise", "on": True, "set_speed": 125})
    t0 = time.time()
    ok = wait_for(lambda: car("car-02")["shadow"]["in_sync"], 10)
    check("Command: cloud sets car-02's cruise to 125 km/h and the car reports it back (shadow in sync)",
          ok, f"{time.time() - t0:.1f} s")


def fault(cid, name, kind=""):
    api(f"/api/car/{cid}/cmd", {"type": "fault", "fault": name})
    t0 = time.time()
    s = wait_for(lambda: (x := car(cid))["alarms"]["stats"] and x, 40)
    check(f"Fault '{name}' on {cid}: the twin raises an alarm", bool(s),
          f"after {time.time() - t0:.0f} s, kind '{s['kind'] if s else ''}', likely {s['likely'] if s else None}")
    if kind:
        check(f"Fault '{name}': blamed on the {kind}", bool(s) and s["kind"] == kind)
    api(f"/api/car/{cid}/cmd", {"type": "fault", "fault": "none"})
    t0 = time.time()
    ok = wait_for(lambda: not car(cid)["alarms"]["stats"], 40)
    check(f"Fault removed from {cid}: the alarm clears", ok, f"after {time.time() - t0:.0f} s")


def gap(since):
    rows = db("SELECT extract(epoch FROM time) FROM telemetry WHERE car_id = 'car-01' "
              "AND time > to_timestamp(%s) AND time < now() - interval '3 seconds' ORDER BY time", (float(since),))
    t = [float(r[0]) for r in rows]
    biggest = max((b - a for a, b in zip(t, t[1:])), default=99)
    check("Broker outage: no hole in car-01's stored data (the gateway buffered and sent it later)",
          len(t) > 100 and biggest <= 0.15, f"{len(t)} rows, largest step {biggest:.2f} s")


def offline(cid, want):
    want = want == "1"
    t0 = time.time()
    ok = wait_for(lambda: any(x["id"] == cid and x["online"] == want for x in api("/api/fleet")["cars"]), 25)
    check(f"Twin sees {cid} {'back online' if want else 'go offline'}", bool(ok), f"{time.time() - t0:.0f} s")


def replay():
    drives = api("/api/drives?car=car-03")["drives"]
    done = [d for d in drives if d["faults"]][1:2] or [d for d in drives if d["faults"]][:1]
    if not done:
        return check("Replay: car-03 has a recorded drive with a fault", False)
    d = done[0]
    api("/api/replay", {"car": "car-03", "drive": d["drive"], "speed": 0})
    st = wait_for(lambda: (r := api("/api/replay")["replay"]) and r["done"] and r, 120)
    check("Replay: a recorded drive of car-03 ran through the twin again",
          bool(st) and st["done_samples"] == st["samples"], f"drive {d['drive']}, {d['minutes']} min, faults {d['faults']}")
    check("Replay: the recorded fault raises an alarm again", bool(st) and len(st["alerts"]) > 0,
          ", ".join(sorted({a["detector"] for a in st["alerts"]})) if st else "")


def models():
    f = api("/api/fleet")
    check("Twin: trained models loaded", f["models"]["loaded"], f["models"].get("trained_at", ""))
    c = next((x for x in f["cars"] if x["id"] == "car-01"), {})
    check("Twin: isolation forest and autoencoder score live data",
          c.get("scores", {}).get("iforest") is not None and c.get("scores", {}).get("autoencoder") is not None,
          str(c.get("scores")))


if __name__ == "__main__":
    step, args = sys.argv[1], sys.argv[2:]
    {"live": live, "command": command, "fault": fault, "gap": gap, "offline": offline,
     "replay": replay, "models": models}[step](*args)
    sys.exit(1 if failures else 0)
