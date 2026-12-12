#!/usr/bin/env bash
# check_all.sh - build every lab, run each one in QEMU, and check its output.
# Usage: bash scripts/check_all.sh     (or: make check)
# Logs of every run are kept in build/check/ so you can compare with yours.
set -uo pipefail
cd "$(dirname "$0")/.."

BUILD="${BUILD:-build}"
VECU_DIR="${VECU_DIR:-../virtual-ecu}"
LOG="$BUILD/check"
mkdir -p "$LOG"
pass=0
fail=0

ok()   { echo "PASS  $1"; pass=$((pass + 1)); }
bad()  { echo "FAIL  $1   (see $2)"; fail=$((fail + 1)); }
# expect <log file> <description> <text that must appear>...
expect() {
    local file="$1" what="$2"; shift 2
    for needle in "$@"; do
        if ! grep -qF -- "$needle" "$file"; then
            bad "$what: missing \"$needle\"" "$file"
            return
        fi
    done
    ok "$what"
}
# run_qemu <seconds> <elf> [extra QEMU args...]   (stdin = what you "type")
run_qemu() {
    local secs="$1" elf="$2"; shift 2
    timeout "$secs" qemu-system-arm -M lm3s6965evb -display none -monitor none \
        -serial stdio "$@" -kernel "$elf" 2>&1
}

echo "== tools =="
for t in arm-none-eabi-gcc qemu-system-arm "${GDB:-gdb-multiarch}" make gcc; do
    if command -v "$t" >/dev/null; then ok "found $t"; else bad "missing tool $t" "your PATH"; fi
done

echo "== build =="
if make -s VECU_DIR="$VECU_DIR" all > "$LOG/build.log" 2>&1; then
    ok "all 6 labs compile and link without errors"
else
    bad "build" "$LOG/build.log"; cat "$LOG/build.log"; exit 1
fi
if grep -qi "warning" "$LOG/build.log"; then bad "compiler warnings" "$LOG/build.log"; else ok "no compiler warnings"; fi

echo "== Lab 1: boot from nothing (checked with gdb) =="
bash scripts/gdb_tour.sh lab1 > "$LOG/lab1-gdb.log" 2>&1
expect "$LOG/lab1-gdb.log" "lab1 vector table: stack top 0x20010000, odd reset address" \
    "0x0 <vector_table>:	0x20010000	0x0000016d"
expect "$LOG/lab1-gdb.log" "lab1 .data is 0 before startup code, 0xc0ffee after it" "\$2 = 0x0" "\$4 = 0xc0ffee"
expect "$LOG/lab1-gdb.log" "lab1 fib[] computed, watchpoint fired" \
    "{0, 1, 1, 2, 3, 5, 8, 13, 21, 34}" "Hardware watchpoint" "\$10 = 0xc0de"

echo "== Lab 2: UART =="
(sleep 0.5; printf 'hello world\r'; sleep 0.7) | run_qemu 2 "$BUILD/lab2.elf" > "$LOG/lab2.log"
expect "$LOG/lab2.log" "lab2 prints text, hex, negative and fixed-point numbers" \
    "Hello from bare metal!" "boot_magic = 0x00C0FFEE" "-42 in decimal = -42" "= 123.45"
expect "$LOG/lab2.log" "lab2 echoes typed text in uppercase" "HELLO WORLD"

echo "== Lab 3: GPIO =="
run_qemu 4 "$BUILD/lab3.elf" -trace pl061_set_output < /dev/null > "$LOG/lab3.log"
expect "$LOG/lab3.log" "lab3 LED toggles 6 times" "blink 1: port F data = 0x01  LED ON" \
    "blink 6: port F data = 0x00  LED off" "done"
n=$(grep -c "setting output 0 to" "$LOG/lab3.log")
if [ "$n" -eq 6 ]; then ok "lab3 QEMU saw pin PF0 change 6 times"; else bad "lab3 pin changes: $n, expected 6" "$LOG/lab3.log"; fi

echo "== Lab 4: interrupts =="
(sleep 1.2; printf 'f'; sleep 0.45; printf 's'; sleep 1.3) | run_qemu 3.5 "$BUILD/lab4.elf" > "$LOG/lab4.log"
expect "$LOG/lab4.log" "lab4 SysTick clock + 10 ms task + LED task" \
    "[t=500 ms] LED ON   (10 ms task has run 50 times)" "[t=1000 ms] LED off  (10 ms task has run 100 times)"
expect "$LOG/lab4.log" "lab4 UART receive interrupt changes the blink rate" \
    "key 'f' -> blink period 100 ms" "key 's' -> blink period 1000 ms"
bash scripts/gdb_tour.sh lab4 > "$LOG/lab4-gdb.log" 2>&1
expect "$LOG/lab4-gdb.log" "lab4 gdb catches SysTick: EXC_RETURN in LR, exception 15" \
    "<signal handler called>" "\$1 = 0xfffffff9" "\$2 = 15" "\$4 = 100"

echo "== Lab 5: SPI sensor =="
run_qemu 0.75 "$BUILD/lab5.elf" -device max1111,cs=2,input0=0x5C,input1=0x8A,input2=0x86 \
    < /dev/null > "$LOG/lab5.log"
expect "$LOG/lab5.log" "lab5 reads the ADC over SPI and converts to units" \
    "ADC 0x5C 0x8A 0x86 -> speed 90.22 km/h, accel 0.82 m/s2, grade 1.0 %"
expect "$LOG/lab5.log" "lab5 packs VEHICLE_SPEED with virtual-ecu's encoder (counter + checksum)" \
    "CAN 100#3E2352000A0000E0" "CAN 100#3E2352000A0001E1"
if grep -q "ssd0323" "$LOG/lab5.log"; then bad "lab5 OLED complained" "$LOG/lab5.log"; else ok "lab5 no OLED noise (PC7 trick works)"; fi
run_qemu 0.45 "$BUILD/lab5.elf" -device max1111,cs=2,input0=0xB0,input1=0x40,input2=0x60 \
    < /dev/null > "$LOG/lab5-other.log"
expect "$LOG/lab5-other.log" "lab5 follows new sensor values (input0=0xB0...)" \
    "ADC 0xB0 0x40 0x60 -> speed 172.57 km/h, accel -4.98 m/s2, grade -4.9 %"
bash scripts/gdb_tour.sh lab5 > "$LOG/lab5-gdb.log" 2>&1
expect "$LOG/lab5-gdb.log" "lab5 gdb sees the SPI bytes and the packed frame" \
    "\$2 = 0x8f" "\$5 = 0x5c" "data = {0x3e, 0x23, 0x52, 0x0, 0xa, 0x0, 0x0, 0xe0}"

echo "== Lab 6: compiler output =="
run_qemu 0.5 "$BUILD/lab6.elf" < /dev/null > "$LOG/lab6.log"
expect "$LOG/lab6.log" "lab6 without volatile only 'C' arrives, with volatile 'ABC'" \
    "without volatile: C" "with volatile:    ABC"
arm-none-eabi-objdump -d "$BUILD/lab6.elf" > "$LOG/lab6-disasm.txt"
count_str() { awk "/<$1>:/,/^\$/" "$LOG/lab6-disasm.txt" | grep -c "	str"; }
if [ "$(count_str send_abc_no_volatile)" -eq 1 ] && [ "$(count_str send_abc_volatile)" -eq 3 ]; then
    ok "lab6 disassembly: 1 store without volatile, 3 stores with it"
else
    bad "lab6 store count" "$LOG/lab6-disasm.txt"
fi
if awk '/<delay_no_volatile>:/,/^$/' "$LOG/lab6-disasm.txt" | grep -q "bx	lr" &&
   [ "$(awk '/<delay_no_volatile>:/,/^$/' "$LOG/lab6-disasm.txt" | grep -c '^ ')" -le 2 ]; then
    ok "lab6 delay loop without volatile was deleted (just 'bx lr')"
else
    bad "lab6 delay loop" "$LOG/lab6-disasm.txt"
fi
expect "$BUILD/lab1.map" "map: .data lives in RAM but loads from flash" "load address 0x000001d8"
expect "$BUILD/lab5.map" "map: double maths pulled soft-float code from libgcc" \
    "libgcc.a(_arm_addsubdf3.o)" "main.o (__aeabi_dsub)"

echo "== Host test: same sensor driver on the PC, fake chip =="
if make -s host-test > "$LOG/host-test.log" 2>&1; then
    expect "$LOG/host-test.log" "host unit tests" "ALL CHECKS PASSED"
else
    bad "host unit tests" "$LOG/host-test.log"
fi

echo "== Bridge: firmware frames on the virtual-ecu bus (optional) =="
if command -v cmake >/dev/null && command -v python3 >/dev/null && [ -f "$VECU_DIR/tools/canmon.c" ]; then
    VECU_BUILD="${VECU_BUILD:-$BUILD/vecu}"
    if cmake -S "$VECU_DIR" -B "$VECU_BUILD" > "$LOG/vecu-build.log" 2>&1 &&
       cmake --build "$VECU_BUILD" --target canmon >> "$LOG/vecu-build.log" 2>&1; then
        VCAN_BACKEND=udp timeout 4 "$VECU_BUILD/canmon" > "$LOG/bridge-canmon.log" 2>&1 &
        sleep 0.7
        run_qemu 1.5 "$BUILD/lab5.elf" -device max1111,cs=2,input0=0x5C,input1=0x8A,input2=0x86 \
            < /dev/null | VCAN_BACKEND=udp VECU_DIR="$VECU_DIR" python3 tools/uart_to_vecu_bus.py \
            > "$LOG/bridge-qemu.log" 2>&1
        wait
        expect "$LOG/bridge-canmon.log" "virtual-ecu's canmon decodes the firmware's frames" \
            "VEHICLE_SPEED  speed=90.22 km/h accel=0.82 m/s2 grade=1.0% ctr=0"
    else
        bad "could not build virtual-ecu canmon" "$LOG/vecu-build.log"
    fi
else
    echo "SKIP  bridge test (needs cmake, python3 and virtual-ecu at $VECU_DIR)"
fi

echo
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
