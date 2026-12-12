#!/usr/bin/env bash
# check_all.sh - build and test everything, the way a CI job would, then print a summary.
#
#   bash scripts/check_all.sh
#
# Settings: PRESETS (default "debug asan release"; add tsan if you like),
#           VECU_DIR, VECU_BUILD, VCAN_BACKEND=udp (no vcan0: WSL, containers).
# On Ubuntu 24.04-era kernels, sanitizers may stop with "unexpected memory
# mapping"; see README (fix: sudo sysctl vm.mmap_rnd_bits=28).
set -uo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
cd "$here"
PRESETS=${PRESETS:-debug asan release}
logs=$here/results/check_all
mkdir -p "$logs"
summary=()
failed=0

step() {  # step "<name>" command...  (output goes to a log file)
  local name=$1; shift
  local log="$logs/$(tr ' /:+>()' '_______' <<< "$name").log"
  printf '%-58s' "$name"
  if "$@" > "$log" 2>&1; then
    echo "PASS"; summary+=("PASS  $name")
  else
    echo "FAIL  (log: $log)"; summary+=("FAIL  $name"); failed=1
  fi
}

for p in $PRESETS; do
  step "build $p" bash -c "cmake --preset $p && cmake --build --preset $p"
  step "tests $p" ctest --preset $p
done
step "lab 4: C++ ECU drives the C car to 80 km/h" bash scripts/run_vecu_cpp.sh 60
step "labs 7+8: Java app -> VHAL -> ECU -> car" bash scripts/run_aaos_demo.sh 8

echo
printf '%s\n' "${summary[@]}"
counts=$(ctest --test-dir build/debug -N 2>/dev/null | tail -1)
echo "debug preset: $counts"
exit $failed
