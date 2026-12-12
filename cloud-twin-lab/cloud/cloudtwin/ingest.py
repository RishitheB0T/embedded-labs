"""
ingest.py - Broker -> time-series database. Every message the fleet sends ends
up as rows in TimescaleDB.

Plain idea: the twin service only keeps the last few minutes in memory. To
look back (replays, training data, "what happened yesterday at 14:02?") the
data has to be stored. This small program subscribes to every car's topics
and writes them into tables.

  vehicles/+/telemetry -> table telemetry (one row per sample, 10 rows a second per car)
  vehicles/+/events    -> table events    (state changes, commands)
  vehicles/+/status    -> table events    (online / offline, with the car's "birth" data)
  vehicles/+/alerts    -> table alerts    (alarms raised by the twin)

The "+" is an MQTT wildcard: one level, any car.

QoS 1 means "at least once": after a reconnect the broker may deliver a
message twice. The table has a unique key (car_id, time) and we insert with
ON CONFLICT DO NOTHING, so a repeat is simply ignored ("idempotent" writes).

In AWS the same job is done without code by an IoT Rule:
  SELECT * FROM 'vehicles/+/telemetry'  -> action: write to Timestream.

Java analogy: a JMS/Kafka consumer that batches inserts through JDBC.
"""
import json
import os
import queue
import threading
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt
import psycopg

MQTT_HOST = os.environ.get("MQTT_HOST", "localhost")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))
DSN = os.environ.get("DB_DSN", "postgresql://twin:twin@localhost:5432/fleet")

COLS = ["speed_kph", "speed_min_kph", "speed_max_kph", "accel_mps2", "throttle_pct", "brake_pct",
        "grade_pct", "set_speed_kph", "cruise_state", "fault_flags", "odometer_m", "ignition",
        "gear", "drive", "route", "bench_fault"]
INSERT_TELEMETRY = (f"INSERT INTO telemetry (time, car_id, {', '.join(COLS)}) "
                    f"VALUES (%s, %s, {', '.join(['%s'] * len(COLS))}) ON CONFLICT DO NOTHING")
INSERT_EVENT = "INSERT INTO events (time, car_id, kind, value) VALUES (%s, %s, %s, %s)"
INSERT_ALERT = ("INSERT INTO alerts (time, car_id, detector, kind, score, detail) "
                "VALUES (%s, %s, %s, %s, %s, %s)")

inbox = queue.Queue(maxsize=100000)
stats = {"messages": 0, "rows": 0, "errors": 0}


def ts(ms):
    return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc)


def to_rows(topic, payload):
    """Turn one MQTT message into (sql, rows)."""
    car = topic.split("/")[1]
    msg = json.loads(payload)
    kind = topic.rsplit("/", 1)[1]
    if kind == "telemetry":
        sig, t0, dt = msg["signals"], msg["t0"], msg["dt_ms"]
        rows = [(ts(t0 + i * dt), car, *[sig[c][i] for c in COLS]) for i in range(msg["n"])]
        return INSERT_TELEMETRY, rows
    if kind == "events":
        return INSERT_EVENT, [(ts(msg["ts"]), car, msg["kind"], json.dumps(msg["value"]))]
    if kind == "status":
        return INSERT_EVENT, [(datetime.now(timezone.utc), car, "status", json.dumps(msg))]
    if kind == "alerts":
        return INSERT_ALERT, [(ts(msg["ts"]), car, msg["detector"], msg.get("kind", ""),
                               msg.get("score", 0.0), json.dumps(msg))]
    return None, []


def writer():
    """One thread owns the database connection: take whatever arrived, write it in one go."""
    conn = None
    while True:
        try:
            if conn is None or conn.closed:
                conn = psycopg.connect(DSN, autocommit=False)
                print("[ingest] connected to the database", flush=True)
            batch = [inbox.get()]
            deadline = time.monotonic() + 0.5
            while time.monotonic() < deadline:
                try:
                    batch.append(inbox.get(timeout=max(0.0, deadline - time.monotonic())))
                except queue.Empty:
                    break
            grouped = {}
            for topic, payload in batch:
                try:
                    sql, rows = to_rows(topic, payload)
                except (ValueError, KeyError, IndexError, TypeError) as e:
                    stats["errors"] += 1
                    print(f"[ingest] bad message on {topic}: {e}", flush=True)
                    continue
                if sql:
                    grouped.setdefault(sql, []).extend(rows)
            with conn.cursor() as cur:
                for sql, rows in grouped.items():
                    cur.executemany(sql, rows)
                    stats["rows"] += len(rows)
            conn.commit()
            stats["messages"] += len(batch)
        except psycopg.Error as e:
            stats["errors"] += 1
            print(f"[ingest] database problem ({e.__class__.__name__}): retrying in 2 s", flush=True)
            conn = None
            time.sleep(2)


def reporter():
    while True:
        time.sleep(30)
        print(f"[ingest] so far: {stats['messages']} messages, {stats['rows']} rows, "
              f"{stats['errors']} errors, {inbox.qsize()} waiting", flush=True)


def main():
    threading.Thread(target=writer, daemon=True).start()
    threading.Thread(target=reporter, daemon=True).start()

    def on_connect(client, userdata, flags, reason_code, properties):
        for t in ("telemetry", "events", "status", "alerts"):
            client.subscribe(f"vehicles/+/{t}", qos=1)
        print(f"[ingest] subscribed to vehicles/+/... on {MQTT_HOST}:{MQTT_PORT}", flush=True)

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="ingest",
                         clean_session=False, protocol=mqtt.MQTTv311)
    # clean_session=False: the broker keeps our subscriptions and queues QoS 1
    # messages while we are away (for example while the database restarts).
    client.on_connect = on_connect
    client.on_message = lambda c, u, m: inbox.put((m.topic, m.payload))
    client.reconnect_delay_set(1, 8)
    client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=10)
    client.loop_forever(retry_first_connection=True)


if __name__ == "__main__":
    main()
