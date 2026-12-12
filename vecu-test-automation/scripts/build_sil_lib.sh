#!/usr/bin/env bash
# build_sil_lib.sh - compile the REAL cruise-control and car-model C files into
# a shared library that Python can load (Software-in-the-Loop, vECU level 1).
#
#   bash scripts/build_sil_lib.sh <virtual-ecu dir> <output dir> [extra gcc flags...]
#
# Environment knobs:
#   CC=gcc-14                       compiler (gcc-14 for MC/DC, Lab 4)
#   APP_DIR=build/mutants/M1        take cruise_control.c/.h and pid.c/.h from
#                                   here instead (a mutant, Labs 1 and 4)
# Each .c file is compiled to its own .o first, so coverage data (.gcda) lands
# next to it with a clean name.
set -euo pipefail
VECU_DIR=$(cd "${1:?virtual-ecu dir}" && pwd)
OUT=${2:?output dir}
shift 2
CC=${CC:-gcc}
APP_DIR=${APP_DIR:-$VECU_DIR/ecu/app}
APP_DIR=$(cd "$APP_DIR" && pwd)
LAB_DIR=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)

CFLAGS=(-std=c11 -fPIC -O0 -g -Wall -Wextra -Wno-unused-parameter
        -I"$APP_DIR" -I"$VECU_DIR/ecu/rte" -I"$VECU_DIR/common" -I"$VECU_DIR/plant" "$@")
objs=()
for src in "$APP_DIR/cruise_control.c" "$APP_DIR/pid.c" "$VECU_DIR/plant/vehicle_model.c" "$LAB_DIR/sil/sil_shim.c"; do
  obj="$OUT/$(basename "${src%.c}").o"
  "$CC" "${CFLAGS[@]}" -c "$src" -o "$obj"
  objs+=("$obj")
done
"$CC" -shared "$@" "${objs[@]}" -lm -o "$OUT/libcruise_sil.so"
echo "built $OUT/libcruise_sil.so ($CC${*:+ $*})"
