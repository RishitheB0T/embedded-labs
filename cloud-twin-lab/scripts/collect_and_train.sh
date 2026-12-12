#!/usr/bin/env bash
# collect_and_train.sh - make your own training data, then train the detectors.
#
# Runs the fleet 10x faster than real time for MINUTES wall-clock minutes
# (default 10, so about 100 minutes of driving per car), with a fault in half
# of the drives, exports the data, trains, and restarts the live fleet.
#   bash scripts/collect_and_train.sh        (deletes the stored data first)
set -eu
cd "$(dirname "$0")/.."
MINUTES=${MINUTES:-10}
docker compose down -v
SIM_SPEEDUP=10 FAULT_RATE=0.5 FAULT_RATE_TEST_CAR=0.5 \
  docker compose up -d --build mosquitto db ingest car-01 car-02 car-03 car-04
echo "collecting for $MINUTES minutes..."
sleep $((MINUTES * 60))
docker compose stop car-01 car-02 car-03 car-04
sleep 5
docker compose run --rm ai python -m cloudtwin.ai_export
docker compose run --rm ai
docker compose down -v
docker compose up -d
echo "done: models/detectors.joblib, ai-output/report.txt; dashboard on http://localhost:8088"
