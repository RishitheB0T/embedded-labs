"""
ai_export.py - Copy the fleet's stored telemetry out of the database into a
file for training (like exporting from Timestream to S3 for SageMaker).

    docker compose run --rm ai python -m cloudtwin.ai_export
writes dataset/fleet.csv.gz and dataset/cars.json (each car's model and mass,
taken from the "birth" status messages the cars sent).
"""
import csv
import gzip
import json
import os

import psycopg

DSN = os.environ.get("DB_DSN", "postgresql://twin:twin@localhost:5432/fleet")
OUT = os.environ.get("DATASET_DIR", "/dataset")
COLS = ["speed_kph", "speed_min_kph", "speed_max_kph", "accel_mps2", "throttle_pct", "brake_pct",
        "grade_pct", "set_speed_kph", "cruise_state", "fault_flags", "drive", "route", "bench_fault"]


def main():
    os.makedirs(OUT, exist_ok=True)
    with psycopg.connect(DSN) as conn, conn.cursor() as cur:
        cur.execute("SELECT DISTINCT ON (car_id) car_id, value FROM events WHERE kind = 'status' "
                    "AND (value->>'online')::boolean ORDER BY car_id, time DESC")
        cars = {car: {"model": v.get("model"), "mass_kg": v.get("mass_kg")} for car, v in cur.fetchall()}
        cur.execute(f"SELECT car_id, (extract(epoch FROM time) * 1000)::bigint, {', '.join(COLS)} "
                    "FROM telemetry WHERE drive > 0 ORDER BY car_id, time")
        n = 0
        with gzip.open(os.path.join(OUT, "fleet.csv.gz"), "wt", newline="") as f:
            w = csv.writer(f)
            w.writerow(["car_id", "ts_ms"] + COLS)
            for row in cur:
                w.writerow([row[0], row[1]] + [round(x, 3) if isinstance(x, float) else x for x in row[2:]])
                n += 1
    with open(os.path.join(OUT, "cars.json"), "w") as f:
        json.dump(cars, f, indent=1)
    print(f"[export] {n} samples from {len(cars)} cars -> {OUT}/fleet.csv.gz, cars.json")


if __name__ == "__main__":
    main()
