#!/usr/bin/env bash
# run_aaos_demo.sh - the whole Android Automotive data path, on your laptop.
#
#   Java app --(Car API)--> mini VHAL (C++) --(CAN)--> C++ cruise ECU --> C car model
#        ^                                                                    |
#        +------------- speed, gear, cruise state as VHAL properties <--------+
#
# The Java "app" asks for cruise control at 80 km/h through a vendor property,
# the VHAL turns that into a CAN frame, the ECU drives the car, and the app
# watches the speed climb through PERF_VEHICLE_SPEED.
#
#   scripts/run_aaos_demo.sh [app_seconds]      default 8 (= 80 simulated seconds)
#
# Settings: as in run_vecu_cpp.sh (VECU_DIR, VECU_BUILD, BUILD, VCAN_IF,
# VCAN_BACKEND=udp, SIM_SPEEDUP), plus JAVA_OUT (default build/java), VHAL_PORT.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
VECU_DIR=${VECU_DIR:-$here/../virtual-ecu}
VECU_BUILD=${VECU_BUILD:-$VECU_DIR/build}
BUILD=${BUILD:-$here/build/debug}
JAVA_OUT=${JAVA_OUT:-$here/build/java}
IF=${VCAN_IF:-vcan0}
PORT=${VHAL_PORT:-47110}
SECS=${1:-8}
export SIM_SPEEDUP=${SIM_SPEEDUP:-10}
OUT=${OUT:-$here/results}
mkdir -p "$OUT"

if [ ! -x "$VECU_BUILD/plant" ]; then
  cmake -S "$VECU_DIR" -B "$VECU_BUILD" >/dev/null && cmake --build "$VECU_BUILD" -j >/dev/null
fi
if [ ! -x "$BUILD/lab7_minivhal/vhal_server" ]; then
  echo "build this lab first: cmake --preset debug && cmake --build --preset debug" >&2
  exit 2
fi
if ! log=$(bash "$here/lab8_carapi_java/build.sh" "$JAVA_OUT" 2>&1); then
  grep -v '^Picked up' <<< "$log" >&2; exit 2
fi

rm -f /tmp/vecu_driver_state
pids=()
ecu=
# On any exit, stop everything we started: the ECU first, so the car never runs without it.
# (The first version forgot the ECU here, so an error made the script wait for it forever.)
cleanup() { for p in $ecu "${pids[@]}"; do kill -INT "$p" 2>/dev/null || true; done; wait 2>/dev/null || true; }
trap cleanup EXIT

"$VECU_BUILD/plant" "$IF" --log "$OUT/plant_aaos_demo.csv" > "$OUT/plant_aaos_demo.log" 2>&1 & pids+=($!)
"$VECU_BUILD/restbus" "$IF" > "$OUT/restbus_aaos_demo.log" 2>&1 & pids+=($!)
"$BUILD/lab4_vecu_port/ecu_cpp" "$IF" > "$OUT/ecu_aaos_demo.log" 2>&1 & ecu=$!
"$BUILD/lab7_minivhal/vhal_server" "$IF" --port "$PORT" > "$OUT/vhal_aaos_demo.log" 2>&1 & pids+=($!)
sleep 1

java -cp "$JAVA_OUT" lab.app.SpeedometerApp --port "$PORT" --cruise 80 --seconds "$SECS" 2>&1 \
  | grep -v '^Picked up' | tee "$OUT/app_aaos_demo.log"

kill -INT "$ecu"; wait "$ecu" || true   # stop the ECU first, so the plant never sees silence
ecu=
cleanup
trap - EXIT

echo "--- mini VHAL log ---"; cat "$OUT/vhal_aaos_demo.log"
summary=$(grep '^SUMMARY' "$OUT/app_aaos_demo.log" || true)
speed=$(sed -n 's/.*speed_kph=\([0-9.]*\).*/\1/p' <<< "$summary")
if awk -v v="${speed:-0}" 'BEGIN { exit !(v > 79.0 && v < 81.0) }' && grep -q 'gear=D cruise=ACTIVE' <<< "$summary"; then
  echo "PASS: the Java app set cruise through the VHAL and watched the car reach ${speed} km/h"
else
  echo "FAIL: $summary"; exit 1
fi
