#!/usr/bin/env bash
# test_diag.sh - Lab 4 system test: start the UDS ECU and a speed sender,
# then check the ECU's answers like a test bench would.
#
#   ./lab4_diag/test_diag.sh            uses vcan0 if it exists, else the UDP fallback
#   VCAN_BACKEND=udp ./lab4_diag/test_diag.sh
set -u
cd "$(dirname "$0")/.."
IF=${VCAN_IF:-vcan0}
B=build
pass=0; fail=0
pids=()
cleanup() { kill "${pids[@]}" 2>/dev/null; wait 2>/dev/null; }
trap cleanup EXIT

check() {   # check "name" "expected text" command...
  local name=$1 want=$2; shift 2
  local out; out=$("$@" 2>&1)
  if grep -qF -- "$want" <<<"$out"; then echo "PASS  $name"; pass=$((pass+1))
  else echo "FAIL  $name (wanted: $want)"; echo "$out" | sed 's/^/      /'; fail=$((fail+1)); fi
}

"$B/uds_ecu" "$IF" > /tmp/uds_ecu.log 2>&1 & pids+=($!)
sleep 1.5      # no speed sender yet: after 1 s the ECU must report lost communication
check "lost speed message sets U0121-87"  "DTC U0121-87 status 0F" "$B/uds_tester" -i "$IF" 19 02 0F
check "speed unknown while missing"      "vehicle speed unknown"  "$B/uds_tester" -i "$IF" 22 01 00

"$B/speed_source" "$IF" --speed 87.65 > /dev/null 2>&1 & pids+=($!)
sleep 0.5
check "live speed via DID 0100"          "87.65 km/h"             "$B/uds_tester" -i "$IF" 22 01 00
check "fault healed but still stored"    "DTC U0121-87 status 0E" "$B/uds_tester" -i "$IF" 19 02 0F
check "clear fault memory"               "fault memory cleared"   "$B/uds_tester" -i "$IF" 14 FF FF FF
check "no faults after clear"            "no DTCs match"          "$B/uds_tester" -i "$IF" 19 02 0F
check "VIN in 3 frames (multi-frame)"    "consecutive frame #2"   "$B/uds_tester" -i "$IF" -f 22 F1 90
check "write refused in default session" "NRC 0x7F"               "$B/uds_tester" -i "$IF" 2E 02 00 64
check "seed and key unlock"              "key accepted: unlocked" "$B/uds_tester" -i "$IF" unlock
check "write allowed after unlock"       "written"                "$B/uds_tester" -i "$IF" 2E 02 00 64
check "value out of range"               "NRC 0x31"               "$B/uds_tester" -i "$IF" 2E 02 00 05
check "slow routine: pending then done"  "finished: passed"       "$B/uds_tester" -i "$IF" 31 01 FF 00
check "wrong length"                     "NRC 0x13"               "$B/uds_tester" -i "$IF" 22 F1
check "unknown service"                  "NRC 0x11"               "$B/uds_tester" -i "$IF" 23 00
check "unknown DID"                      "NRC 0x31"               "$B/uds_tester" -i "$IF" 22 12 34
check "key without seed"                 "NRC 0x24"               "$B/uds_tester" -i "$IF" 27 02 00 00
kill "${pids[1]}"; wait "${pids[1]}" 2>/dev/null

"$B/speed_source" "$IF" --speed 50 --bad-checksum > /dev/null 2>&1 & pids+=($!)
sleep 0.5
check "bad checksum sets U0415-81"       "DTC U0415-81"           "$B/uds_tester" -i "$IF" 19 02 0F

echo
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
