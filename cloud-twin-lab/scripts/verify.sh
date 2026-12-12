#!/usr/bin/env bash
# verify.sh - run every end-to-end check against the running stack.
#   docker compose up -d        (wait about a minute)
#   bash scripts/verify.sh
# It stops and restarts the broker and one car on purpose. Takes about 3 minutes.
set -u
cd "$(dirname "$0")/.."
fails=0
v() { docker compose run --rm -T verify "$@" || fails=$((fails + 1)); }

v live
v command
v fault car-01 noisy "speed sensor"
v fault car-01 brake_drag "drivetrain or brakes"

echo "... stopping the broker for 20 s (a car driving through a tunnel)"
since=$(date +%s)
docker compose stop mosquitto >/dev/null 2>&1
sleep 20
docker compose start mosquitto >/dev/null 2>&1
sleep 15
v gap "$since"

echo "... switching car-04 off"
docker compose stop car-04 >/dev/null 2>&1
v offline car-04 0
docker compose start car-04 >/dev/null 2>&1
v offline car-04 1

v replay
v models
echo
if [ "$fails" = 0 ]; then echo "ALL CHECKS PASSED"; else echo "$fails check group(s) FAILED"; fi
exit "$fails"
