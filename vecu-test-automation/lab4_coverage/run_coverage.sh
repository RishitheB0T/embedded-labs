#!/usr/bin/env bash
# run_coverage.sh - Lab 4: which lines and branches of the ECU code do our tests run?
#
# Plain idea: gcc can add a tiny counter to every line and every branch of
# the program (compile with --coverage). Run the tests, and each program writes
# its counters to .gcda files when it exits. lcov and gcovr read those files
# and draw a report: green lines ran, red lines never ran.
#
# We measure three test levels separately, then together:
#   unit    Lab 2 + Lab 4 Python tests calling the C code through ctypes
#   ctest   virtual-ecu's own C unit and SIL tests
#   system  Lab 3 scenarios: the real ecu and plant programs on the bus
#
# Outputs (in $RESULTS_DIR/coverage):
#   html/index.html        lcov's report of all levels together
#   <level>.info           lcov data per level
#   cobertura.xml          for Jenkins (Coverage plugin) and GitLab (coverage_report)
#   summary.json, files.json  numbers for the module page
# Gate: exits non-zero if line coverage < LINE_MIN or branch coverage < BRANCH_MIN.
set -euo pipefail
LAB=$(cd "$(dirname "$0")/.." && pwd)
VECU_DIR=$(cd "${VECU_DIR:-$LAB/../virtual-ecu}" && pwd)
BUILD=${BUILD:-$LAB/build}
RESULTS_DIR=${RESULTS_DIR:-$LAB/results}
OUT=$RESULTS_DIR/coverage
PY=${PY:-$LAB/.venv/bin/python}
LINE_MIN=${LINE_MIN:-85}
BRANCH_MIN=${BRANCH_MIN:-70}
mkdir -p "$OUT"
export VECU_DIR RESULTS_DIR

echo "== 1. build virtual-ecu and the SIL library with coverage counters"
cmake -S "$VECU_DIR" -B "$BUILD/vecu-cov" -DCOVERAGE=ON -DCMAKE_BUILD_TYPE=Debug > "$OUT/cmake.log"
cmake --build "$BUILD/vecu-cov" -j >> "$OUT/cmake.log"
bash "$LAB/scripts/build_sil_lib.sh" "$VECU_DIR" "$BUILD/sil-cov" --coverage

DIRS=(--directory "$BUILD/vecu-cov" --directory "$BUILD/sil-cov")
# Only the ECU and plant code counts; tests, tools and FMU wrappers are left out.
FILTER=(--include "$VECU_DIR/ecu/*" --include "$VECU_DIR/plant/*" --include "$VECU_DIR/common/*")
LCOV=(lcov --quiet --rc branch_coverage=1 --ignore-errors unused,empty,inconsistent)
GCOVR=("$PY" -m gcovr --root "$VECU_DIR" --filter "$VECU_DIR/ecu/" --filter "$VECU_DIR/plant/"
       --filter "$VECU_DIR/common/" --exclude-unreachable-branches)

# Baseline: every instrumented line with a count of 0, so files no test touches still show up.
"${LCOV[@]}" --capture --initial "${DIRS[@]}" "${FILTER[@]}" --output-file "$OUT/baseline.info"

capture() {  # capture <level>: save this level's counters, then reset them
  "${LCOV[@]}" --capture "${DIRS[@]}" "${FILTER[@]}" --output-file "$OUT/$1.raw.info"
  "${LCOV[@]}" --add-tracefile "$OUT/baseline.info" --add-tracefile "$OUT/$1.raw.info" --output-file "$OUT/$1.info"
  "${GCOVR[@]}" "$BUILD/vecu-cov" "$BUILD/sil-cov" --json "$OUT/$1.gcovr.json" > /dev/null
  "${LCOV[@]}" --zerocounters "${DIRS[@]}"
  rm -f "$OUT/$1.raw.info"
}

"${LCOV[@]}" --zerocounters "${DIRS[@]}"
echo "== 2. level unit: Python tests on the C code through ctypes"
SIL_LIB="$BUILD/sil-cov/libcruise_sil.so" "$PY" -m pytest -q -p no:cacheprovider "$LAB/lab2_requirements" "$LAB/lab4_coverage" | tail -1
capture unit

echo "== 3. level ctest: virtual-ecu's own C unit and SIL tests"
(cd "$BUILD/vecu-cov" && ctest --output-on-failure | tail -1)
capture ctest

echo "== 4. level system: Lab 3 scenarios, real programs on the bus"
VECU_BUILD="$BUILD/vecu-cov" "$PY" -m pytest -q -p no:cacheprovider "$LAB/lab3_scenarios" | tail -1
capture system

echo "== 5. all levels together"
"${LCOV[@]}" -a "$OUT/unit.info" -a "$OUT/ctest.info" -a "$OUT/system.info" --output-file "$OUT/all.info"
genhtml --quiet --branch-coverage --rc branch_coverage=1 --ignore-errors unused,inconsistent \
  --title "virtual-ecu coverage (unit + ctest + system)" --output-directory "$OUT/html" "$OUT/all.info"
for level in unit ctest system all; do
  printf '%-7s ' "$level"
  lcov --summary "$OUT/$level.info" --rc branch_coverage=1 2>&1 | grep -E "lines|functions|branches" \
    | sed 's/\.\.*:/:/' | tr -s ' ' | tr '\n' ' ' || true
  echo
done

set +e
"${GCOVR[@]}" --add-tracefile "$OUT/unit.gcovr.json" --add-tracefile "$OUT/ctest.gcovr.json" \
  --add-tracefile "$OUT/system.gcovr.json" \
  --cobertura "$OUT/cobertura.xml" --json-summary "$OUT/summary.json" --json-summary-pretty \
  --txt "$OUT/summary.txt" --print-summary --fail-under-line "$LINE_MIN" --fail-under-branch "$BRANCH_MIN"
gate=$?
set -e
cat "$OUT/summary.txt"
"$PY" "$LAB/lab4_coverage/coverage_digest.py" "$OUT"
if [ $gate -ne 0 ]; then
  echo "COVERAGE GATE FAILED: need >= $LINE_MIN % lines and >= $BRANCH_MIN % branches (gcovr exit $gate)"
  exit 1
fi
echo "coverage gate passed (lines >= $LINE_MIN %, branches >= $BRANCH_MIN %)"
