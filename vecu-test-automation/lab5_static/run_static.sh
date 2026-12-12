#!/usr/bin/env bash
# run_static.sh - Lab 5: find bugs WITHOUT running the code (static analysis).
#
# Plain idea: a static analyser reads the C source like a very strict
# reviewer: uninitialised variables, buffer overruns, null pointers, risky
# conversions. MISRA C is a rule book for safer C in cars (for example: no
# malloc, one exit per function, no implicit narrowing). cppcheck ships a
# free MISRA C:2012 checker (the "misra" add-on). It prints rule NUMBERS only:
# the rule texts belong to MISRA and are sold separately. MISRA findings are
# reported as "style", so --enable=style is needed to see them.
#
# Two gates, the way teams adopt MISRA on existing code:
#   1. cppcheck's own warnings: must be zero (any new one fails the build)
#   2. MISRA findings: must not grow beyond the recorded baseline
#      (lab5_static/misra_baseline.txt). Fix old ones over time ("ratchet").
set -euo pipefail
LAB=$(cd "$(dirname "$0")/.." && pwd)
VECU_DIR=$(cd "${VECU_DIR:-$LAB/../virtual-ecu}" && pwd)
OUT=${RESULTS_DIR:-$LAB/results}/static
PY=${PY:-$LAB/.venv/bin/python}
mkdir -p "$OUT"
SRC=("$VECU_DIR/ecu" "$VECU_DIR/common" "$VECU_DIR/plant")
INC=(-I "$VECU_DIR/common" -I "$VECU_DIR/ecu/app" -I "$VECU_DIR/ecu/rte" -I "$VECU_DIR/ecu/bsw" -I "$VECU_DIR/ecu/os" -I "$VECU_DIR/plant")

echo "== 1. cppcheck: bugs and risky code (warning, style, performance, portability)"
cppcheck --enable=warning,style,performance,portability --std=c11 --inline-suppr -q \
  --suppress=missingIncludeSystem --suppress=unusedFunction "${INC[@]}" \
  --xml --output-file="$OUT/cppcheck.xml" "${SRC[@]}"
"$PY" "$LAB/lab5_static/summarize.py" "$OUT/cppcheck.xml" --title "cppcheck findings" --max 0

echo "== 2. cppcheck MISRA C:2012 add-on"
cppcheck --addon=misra --enable=style --std=c11 -q --suppress=missingIncludeSystem --suppress=unusedFunction "${INC[@]}" \
  --xml --output-file="$OUT/misra.xml" "${SRC[@]}"
"$PY" "$LAB/lab5_static/summarize.py" "$OUT/misra.xml" --title "MISRA findings" \
  --max "$(cat "$LAB/lab5_static/misra_baseline.txt")"
