#!/usr/bin/env bash
# build.sh - compile the Java Car API lookalike and the apps with plain javac.
#   lab8_carapi_java/build.sh [output folder]     default: build/java
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-$here/../build/java}
mkdir -p "$out"
javac --release 17 -Xlint:all -Werror -d "$out" $(find "$here/src" -name '*.java')
echo "built into $out"
