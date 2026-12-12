#!/usr/bin/env bash
# test_vcan.sh - run every lab on a real virtual CAN bus and check what comes out.
#
#   sudo ./scripts/setup_vcan.sh                      once after each boot
#   source .venv/bin/activate                         for the Python checks (install_tools.sh made it)
#   ./scripts/test_vcan.sh                            labs 1 to 5 on vcan0
#   VIRTUAL_ECU=~/virtual-ecu ./scripts/test_vcan.sh      also joins the virtual-ecu car (build that first)
#
# Each check prints PASS, FAIL or SKIP. SKIP means a tool is not installed, not a bug.
# Everything the programs printed is kept in $OUT (default /tmp/can-lab-test), so you
# can read it afterwards.
# Java analogy: a JUnit suite where every test starts real programs that talk over the bus.
set -u
cd "$(dirname "$0")/.."
IF=${VCAN_IF:-vcan0}
B=build
OUT=${OUT:-/tmp/can-lab-test}
mkdir -p "$OUT"
pass=0; fail=0; skip=0
pids=()

stop_bg() { if [ ${#pids[@]} -gt 0 ]; then kill "${pids[@]}" 2>/dev/null; wait "${pids[@]}" 2>/dev/null; fi; pids=(); }
trap stop_bg EXIT

result() {   # result "check name" file "text that must appear" (case-insensitive)
  if grep -qiF -- "$3" "$2" 2>/dev/null; then echo "PASS  $1"; pass=$((pass+1))
  else echo "FAIL  $1 (wanted: $3)"; sed 's/^/      /' "$2" 2>/dev/null | head -15; fail=$((fail+1)); fi
}
absent() {   # absent "check name" file "text that must NOT appear"
  if grep -qiF -- "$3" "$2" 2>/dev/null; then echo "FAIL  $1 (did not want: $3)"; sed 's/^/      /' "$2" | head -15; fail=$((fail+1))
  else echo "PASS  $1"; pass=$((pass+1)); fi
}
skipped() { echo "SKIP  $1 ($2)"; skip=$((skip+1)); }
have()  { command -v "$1" >/dev/null 2>&1; }
pyhas() { python3 -c "import $1" >/dev/null 2>&1; }

ip link show "$IF" >/dev/null 2>&1 || { echo "$IF does not exist. Run: sudo ./scripts/setup_vcan.sh"; exit 1; }
unset VCAN_BACKEND            # this script is about the real SocketCAN bus, never the UDP fallback
export VCAN_IF=$IF
make -s all || exit 1

# ---------------------------------------------------------------------------
echo "== Lab 1: frames on $IF"
if have cansend && have candump; then
  "$B/can_dump" "$IF" > "$OUT/lab1_dump.txt" 2>&1 & pids+=($!)
  sleep 0.5
  cansend "$IF" 123#DEADBEEF
  sleep 0.3; stop_bg
  result "our can_dump sees a frame sent by cansend" "$OUT/lab1_dump.txt" "123   [4]  DE AD BE EF"

  timeout 5 candump -n 2 "$IF" > "$OUT/lab1_candump.txt" 2>&1 & pids+=($!)
  sleep 0.5
  "$B/can_send" "$IF" 7E0#0322F190 > /dev/null
  "$B/can_send" "$IF" 18DAF110#02.10.03 > /dev/null
  wait "${pids[@]}" 2>/dev/null; pids=()
  result "candump sees a frame sent by our can_send" "$OUT/lab1_candump.txt" "7E0   [4]  03 22 F1 90"
  result "a 29-bit (extended) ID goes through too" "$OUT/lab1_candump.txt" "18DAF110   [3]  02 10 03"
else
  skipped "lab 1 cross-checks with can-utils" "install can-utils"
fi
"$B/can_dump" "$IF" 100:7FF > "$OUT/lab1_filter.txt" 2>&1 & pids+=($!)
sleep 0.5
"$B/can_send" "$IF" 100#11 > /dev/null; "$B/can_send" "$IF" 200#22 > /dev/null
sleep 0.3; stop_bg
result "the kernel filter 100:7FF lets 0x100 through" "$OUT/lab1_filter.txt" "100   [1]  11"
absent "the kernel filter 100:7FF blocks 0x200" "$OUT/lab1_filter.txt" "200   [1]"

# ---------------------------------------------------------------------------
echo "== Lab 2: bits on the wire (no bus needed)"
"$B/frame_bits" --selftest > "$OUT/lab2_selftest.txt" 2>&1
result "CRC-15 and bit stuffing match published examples" "$OUT/lab2_selftest.txt" "selftest passed"
"$B/arbitration" 65A 659 6FF > "$OUT/lab2_arbitration.txt" 2>&1
result "arbitration: the lowest ID wins" "$OUT/lab2_arbitration.txt" "Winner: B (ID 0x659)"

# ---------------------------------------------------------------------------
echo "== Lab 3: DBC signals"
"$B/test_signals" > "$OUT/lab3_signals.txt" 2>&1
result "our C decoder agrees with cantools" "$OUT/lab3_signals.txt" "0 failures"
if pyhas cantools; then
  "$B/speed_source" "$IF" --speed 87.65 > /dev/null 2>&1 & pids+=($!)
  sleep 0.5
  timeout 1 "$B/can_dump" "$IF" 100:7FF 2>/dev/null | python3 -m cantools decode --single-line lab3_dbc/lab.dbc > "$OUT/lab3_decode.txt" 2>&1
  stop_bg
  result "cantools decodes live frames from the bus" "$OUT/lab3_decode.txt" "VehicleSpeed: 87.65 km/h"
  python3 lab3_dbc/busload.py lab3_dbc/lab.dbc > "$OUT/lab3_busload.txt" 2>&1
  result "bus load estimate" "$OUT/lab3_busload.txt" "total"
else
  skipped "cantools checks" "run: source .venv/bin/activate"
fi

# ---------------------------------------------------------------------------
echo "== Lab 4: ISO-TP and UDS diagnostics"
VCAN_IF=$IF ./lab4_diag/test_diag.sh > "$OUT/lab4_test_diag.txt" 2>&1
result "17 UDS checks: our C tester against our C ECU" "$OUT/lab4_test_diag.txt" "17 passed, 0 failed"
result "the ECU really used SocketCAN, not the fallback" /tmp/uds_ecu.log "(socketcan)"

"$B/uds_ecu" "$IF" > "$OUT/lab4_ecu.txt" 2>&1 & pids+=($!)
"$B/speed_source" "$IF" --speed 87.65 > /dev/null 2>&1 & pids+=($!)
if have isotpdump; then isotpdump -s 7E0 -d 7E8 -u "$IF" > "$OUT/lab4_isotpdump.txt" 2>&1 & pids+=($!); fi
sleep 0.5
if have isotprecv && have isotpsend; then
  # The Linux kernel's own ISO-TP (a different implementation) talks to our ECU.
  timeout 5 isotprecv -s 7E0 -d 7E8 "$IF" > "$OUT/lab4_kernel_isotp.txt" 2>&1 & rp=$!
  sleep 0.5
  echo "22 F1 90" | isotpsend -s 7E0 -d 7E8 "$IF" 2>> "$OUT/lab4_kernel_isotp.txt"
  wait $rp 2>/dev/null
  if grep -qi "protocol not supported\|socket" "$OUT/lab4_kernel_isotp.txt"; then
    skipped "kernel ISO-TP reads the VIN" "kernel ISO-TP module missing"
  else
    result "the kernel's ISO-TP reads our 20-byte VIN answer" "$OUT/lab4_kernel_isotp.txt" \
           "62 F1 90 4D 41 54 31 56 45 43 55 32 30 32 36 4C 41 42 30 31"
  fi
else
  skipped "kernel ISO-TP reads the VIN" "install can-utils"
fi
if pyhas udsoncan && pyhas isotp && pyhas can; then
  timeout 40 python3 lab4_diag/tester_udsoncan.py "$IF" > "$OUT/lab4_udsoncan.txt" 2>&1
  result "udsoncan (Python) reads the VIN" "$OUT/lab4_udsoncan.txt" "MAT1VECU2026LAB01"
  result "udsoncan unlocks, writes and waits out the slow routine" "$OUT/lab4_udsoncan.txt" "self-test routine : passed"
else
  skipped "udsoncan tester" "run: source .venv/bin/activate"
fi
sleep 0.3; stop_bg
if have isotpdump; then
  result "isotpdump shows the requests and answers" "$OUT/lab4_isotpdump.txt" "F1 90"
fi

# ---------------------------------------------------------------------------
echo "== Lab 5: the mini AUTOSAR stack"
"$B/test_stack" > "$OUT/lab5_test_stack.txt" 2>&1
result "SIL test with fake CAN hardware" "$OUT/lab5_test_stack.txt" "13 passed, 0 failed"

"$B/cluster_ecu" "$IF" > "$OUT/lab5_cluster.txt" 2>&1 & pids+=($!)
"$B/speed_source" "$IF" --speed 125 > /dev/null 2>&1 & sp=$!; pids+=($sp)
sleep 1.5
timeout 1 "$B/can_dump" "$IF" 400:7FF > "$OUT/lab5_0x400.txt" 2>/dev/null
n=$(grep -c "  400   \[3\]" "$OUT/lab5_0x400.txt")
if [ "$n" -ge 9 ] && [ "$n" -le 11 ]; then echo "PASS  CLUSTER_STATUS (0x400) comes every 100 ms ($n frames in 1 s)"; pass=$((pass+1))
else echo "FAIL  CLUSTER_STATUS should come 10 times a second, saw $n"; fail=$((fail+1)); fi
kill "$sp" 2>/dev/null; wait "$sp" 2>/dev/null
sleep 0.5
timeout 0.5 "$B/can_dump" "$IF" 400:7FF > "$OUT/lab5_0x400_lost.txt" 2>/dev/null
stop_bg
if pyhas cantools; then
  python3 -m cantools decode --single-line lab5_autosar/config/cluster.dbc < "$OUT/lab5_0x400.txt" > "$OUT/lab5_decoded.txt" 2>&1
  python3 -m cantools decode --single-line lab5_autosar/config/cluster.dbc < "$OUT/lab5_0x400_lost.txt" > "$OUT/lab5_decoded_lost.txt" 2>&1
  result "the cluster shows 125 km/h" "$OUT/lab5_decoded.txt" "DisplaySpeed: 125"
  result "overspeed warning is on at 125 km/h" "$OUT/lab5_decoded.txt" "OverspeedWarning: 1"
  result "speed frames stop: the cluster shows the lost-signal flag" "$OUT/lab5_decoded_lost.txt" "SpeedSignalLost: 1"
else
  skipped "decode CLUSTER_STATUS" "run: source .venv/bin/activate"
fi

# ---------------------------------------------------------------------------
if [ -n "${VIRTUAL_ECU:-}" ]; then
  echo "== Tie-in: the cluster and the UDS ECU join the virtual-ecu car"
  V=$VIRTUAL_ECU/build
  if [ -x "$V/plant" ] && [ -x "$V/ecu" ] && [ -x "$V/restbus" ] && [ -x "$V/drive" ]; then
    rm -f /tmp/vecu_driver_state
    "$V/plant" "$IF" > "$OUT/vecu_plant.txt" 2>&1 & pids+=($!)
    "$V/ecu" "$IF" > "$OUT/vecu_ecu.txt" 2>&1 & pids+=($!)
    "$V/restbus" "$IF" > "$OUT/vecu_restbus.txt" 2>&1 & pids+=($!)
    "$B/cluster_ecu" "$IF" > "$OUT/vecu_cluster.txt" 2>&1 & pids+=($!)
    "$B/uds_ecu" "$IF" > "$OUT/vecu_uds_ecu.txt" 2>&1 & pids+=($!)
    sleep 1
    "$V/drive" cruise 80 > /dev/null 2>&1
    sleep "${TIE_IN_SECONDS:-20}"
    if have candump; then timeout 1 candump -L "$IF" > "$OUT/vecu_bus.log" 2>/dev/null; fi
    timeout 1 "$B/can_dump" "$IF" 400:7FF > "$OUT/vecu_0x400.txt" 2>/dev/null
    "$B/uds_tester" -i "$IF" 22 01 00 > "$OUT/vecu_uds_speed.txt" 2>&1
    "$B/uds_tester" -i "$IF" 19 02 0F > "$OUT/vecu_uds_dtcs.txt" 2>&1
    stop_bg
    result "the UDS ECU reads the plant's live speed" "$OUT/vecu_uds_speed.txt" "km/h"
    result "the real plant's frames pass the checksum and timing checks" "$OUT/vecu_uds_dtcs.txt" "no DTCs match"
    if pyhas cantools; then
      python3 -m cantools decode --single-line lab5_autosar/config/cluster.dbc < "$OUT/vecu_0x400.txt" > "$OUT/vecu_0x400_decoded.txt" 2>&1
      result "the cluster shows cruise ACTIVE, read from the vECU's CRUISE_STATUS" "$OUT/vecu_0x400_decoded.txt" "CruiseIcon: ACTIVE"
    fi
    echo "      cluster log (last lines):"; tail -4 "$OUT/vecu_cluster.txt" | sed 's/^/      /'
  else
    skipped "virtual-ecu tie-in" "build it first: cmake -S . -B build && cmake --build build"
  fi
fi

echo
echo "$pass passed, $fail failed, $skip skipped   (program output in $OUT)"
[ "$fail" -eq 0 ]
