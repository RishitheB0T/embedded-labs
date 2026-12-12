#!/usr/bin/env bash
# check_all.sh - run every lab and the Octave script, and count the checks.
# Usage: bash scripts/check_all.sh     (or: make check)
#
# Each lab prints PASS/FAIL lines and ends with "[labN] X of Y checks passed".
# This script runs them one after another, keeps every log in out/check/,
# and prints one summary. Exit code 0 = nothing failed (skips are allowed).
# Compare your logs with expected-output/ if a number looks different.
set -uo pipefail
cd "$(dirname "$0")/.."

PY="${PY:-python3}"
OCTAVE="${OCTAVE:-octave}"
OUT="${LABS_OUT:-out}"
LOG="$OUT/check"
mkdir -p "$LOG"

passed=0      # checks passed, all labs together
total=0       # checks run, all labs together
failed=()     # labs with a failed check or a crash
skipped=()    # labs (or parts) that could not run because a tool is missing

have() { command -v "$1" >/dev/null 2>&1; }

echo "== tools =="
if ! have "$PY"; then
    echo "MISSING  $PY (Python 3.10 or newer). Install Python, then: make venv"
    exit 1
fi
echo "found    $("$PY" --version 2>&1) ($PY)"
for mod in numpy scipy matplotlib fmpy; do
    ver=$("$PY" -c "import $mod; print($mod.__version__)" 2>/dev/null)
    if [ -n "$ver" ]; then echo "found    $mod $ver"; else echo "missing  $mod   (pip install -r requirements.txt)"; fi
done
for t in gcc arm-none-eabi-gcc qemu-system-arm "$OCTAVE"; do
    if have "$t"; then echo "found    $t"; else echo "missing  $t   (optional: the parts that need it are skipped)"; fi
done

# run_lab <name> <script>
run_lab() {
    local name="$1" script="$2" log="$LOG/$1.log" status line x y
    printf '\n== %s: %s ==\n' "$name" "$script"
    local start=$SECONDS
    "$PY" "$script" > "$log" 2>&1
    status=$?
    grep -E "^\[$name\] (PASS|FAIL)" "$log" | grep FAIL
    grep -E "SKIP" "$log" | sed -E 's/^ *SKIP:? */SKIP     /' | sort -u
    if grep -q "SKIP" "$log"; then skipped+=("$name"); fi
    line=$(grep -E "^\[$name\] [0-9]+ of [0-9]+ checks passed" "$log" | tail -n 1)
    if [ -n "$line" ]; then
        x=$(echo "$line" | awk '{print $2}'); y=$(echo "$line" | awk '{print $4}')
        passed=$((passed + x)); total=$((total + y))
        echo "$line   ($((SECONDS - start)) s, log: $log)"
        if [ "$x" != "$y" ] || [ "$status" -ne 0 ]; then failed+=("$name"); fi
    elif [ "$status" -eq 2 ]; then
        echo "[$name] skipped   (log: $log)"
    else
        echo "[$name] CRASHED with exit code $status. Last lines of $log:"
        tail -n 15 "$log"
        failed+=("$name")
    fi
}

run_lab lab1 lab1_transfer_functions/lab1_tf.py
run_lab lab2 lab2_longitudinal/lab2_longitudinal.py
run_lab lab3 lab3_pid/lab3_pid.py
run_lab lab4 lab4_bicycle/lab4_bicycle.py
run_lab lab5 lab5_ev/lab5_ev.py
run_lab lab6 lab6_discrete_c/lab6_discretize.py
run_lab lab7 lab7_fmu/lab7_cosim.py

printf '\n== octave: octave/lab_commands.m ==\n'
if have "$OCTAVE" && "$OCTAVE" --no-gui -q --eval "pkg load control" >/dev/null 2>&1; then
    "$OCTAVE" --no-gui -q octave/lab_commands.m > "$LOG/octave.log" 2>&1
    status=$?
    grep -E "^\[octave\] FAIL" "$LOG/octave.log"
    line=$(grep -E "^\[octave\] [0-9]+ of [0-9]+ checks passed" "$LOG/octave.log" | tail -n 1)
    if [ -n "$line" ]; then
        x=$(echo "$line" | awk '{print $2}'); y=$(echo "$line" | awk '{print $4}')
        passed=$((passed + x)); total=$((total + y))
        echo "$line   (log: $LOG/octave.log)"
        if [ "$x" != "$y" ] || [ "$status" -ne 0 ]; then failed+=("octave"); fi
    else
        echo "[octave] CRASHED. Last lines of $LOG/octave.log:"; tail -n 15 "$LOG/octave.log"
        failed+=("octave")
    fi
else
    echo "SKIP     Octave or its control package is missing (sudo apt install octave octave-control)"
    skipped+=("octave")
fi

printf '\n== summary ==\n'
echo "$passed of $total checks passed"
if [ ${#skipped[@]} -gt 0 ]; then echo "skipped (a tool or folder is missing): ${skipped[*]}"; fi
if [ ${#failed[@]} -gt 0 ]; then
    echo "FAILED: ${failed[*]}   (logs in $LOG/)"
    exit 1
fi
echo "all good"
