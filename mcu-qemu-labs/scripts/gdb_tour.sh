#!/usr/bin/env bash
# gdb_tour.sh labN - start QEMU frozen, run gdb/labN.gdb against it, stop QEMU.
# Used by "make tour-labN" and by scripts/check_all.sh.
set -euo pipefail
cd "$(dirname "$0")/.."

lab="${1:?usage: gdb_tour.sh lab1|lab4|lab5}"
build="${BUILD:-build}"
gdb_bin="${GDB:-gdb-multiarch}"
port="${GDB_PORT:-1234}"
extra=()
if [ "$lab" = "lab5" ]; then
    extra=(-device "max1111,cs=2,input0=${SPEED:-0x5C},input1=${ACCEL:-0x8A},input2=${GRADE:-0x86}")
fi

# QEMU: frozen at reset (-S), gdb server on $port, UART output into a file.
qemu-system-arm -M lm3s6965evb -display none -monitor none \
    -serial "file:$build/$lab.uart.txt" "${extra[@]}" \
    -kernel "$build/$lab.elf" -S -gdb "tcp::$port" 2>/dev/null &
qemu_pid=$!
trap 'kill $qemu_pid 2>/dev/null || true' EXIT
sleep 0.5

"$gdb_bin" -q -batch -nx -ex "set confirm off" \
    -ex "target remote :$port" -x "gdb/$lab.gdb" "$build/$lab.elf" 2>&1 \
    | grep -v "^Remote debugging using\|^warning: No executable has been specified"
