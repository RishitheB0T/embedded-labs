#!/usr/bin/env bash
# run_vecu_cpp.sh - put the C++ ECU into the virtual-ecu car.
#
# Starts the C plant, the C restbus and the C++ cruise ECU (lab 4) on one
# bus, switches cruise on at 80 km/h, and checks the car really gets there.
#
#   scripts/run_vecu_cpp.sh [simulated_seconds]      default 60
#
# Settings (environment variables):
#   VECU_DIR    virtual-ecu folder            (default: ../virtual-ecu)
#   VECU_BUILD  its build folder            (default: $VECU_DIR/build, built if missing)
#   BUILD       this lab's build folder     (default: build/debug)
#   VCAN_IF     bus name                    (default: vcan0)
#   VCAN_BACKEND=udp  use the UDP stand-in when there is no vcan0 (WSL, containers)
#   SIM_SPEEDUP how much faster than real time (default: 10)
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
VECU_DIR=${VECU_DIR:-$here/../virtual-ecu}
VECU_BUILD=${VECU_BUILD:-$VECU_DIR/build}
BUILD=${BUILD:-$here/build/debug}
IF=${VCAN_IF:-vcan0}
SECS=${1:-60}
export SIM_SPEEDUP=${SIM_SPEEDUP:-10}
OUT=${OUT:-$here/results}
mkdir -p "$OUT"

if [ ! -x "$VECU_BUILD/plant" ]; then
  cmake -S "$VECU_DIR" -B "$VECU_BUILD" >/dev/null && cmake --build "$VECU_BUILD" -j >/dev/null
fi
if [ ! -x "$BUILD/lab4_vecu_port/ecu_cpp" ]; then
  echo "build this lab first: cmake --preset debug && cmake --build --preset debug" >&2
  exit 2
fi

rm -f /tmp/vecu_driver_state
pids=()
ecu=
# On any exit, stop everything we started: the ECU first, so the car never runs without it.
# (The first version forgot the ECU here, so an error made the script wait for it forever.)
cleanup() { for p in $ecu "${pids[@]}"; do kill -INT "$p" 2>/dev/null || true; done; wait 2>/dev/null || true; }
trap cleanup EXIT

"$VECU_BUILD/plant" "$IF" --log "$OUT/plant_with_cpp_ecu.csv" > "$OUT/plant.log" 2>&1 & pids+=($!)
"$VECU_BUILD/restbus" "$IF" > "$OUT/restbus.log" 2>&1 & pids+=($!)
"$BUILD/lab4_vecu_port/ecu_cpp" "$IF" > "$OUT/ecu_cpp.log" 2>&1 & ecu=$!
sleep 1
VCAN_IF=$IF "$VECU_BUILD/drive" cruise 80
sleep "$(awk -v s="$SECS" -v k="$SIM_SPEEDUP" 'BEGIN { printf "%.2f", s / k }')"

kill -INT "$ecu"; wait "$ecu" || true   # stop the ECU first, so the plant never sees silence
ecu=
cleanup
trap - EXIT

echo "--- C++ ECU log (first and last lines) ---"
head -3 "$OUT/ecu_cpp.log"; echo "..."; tail -6 "$OUT/ecu_cpp.log"
final=$(tail -1 "$OUT/plant_with_cpp_ecu.csv" | cut -d, -f5)
echo "--- plant: final speed ${final} km/h after ${SECS} simulated seconds ---"
awk -v v="$final" 'BEGIN { exit !(v > 79.5 && v < 80.5) }' && echo "PASS: the C++ ECU holds the C car at 80 km/h" || { echo "FAIL"; exit 1; }
