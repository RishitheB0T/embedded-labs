#!/usr/bin/env bash
# start_car.sh - power on one car of the fleet, inside its container.
#
#   fleet_plant  the car's physics and sensors (virtual-ecu plant + extras)
#   ecu          virtual-ecu's cruise-control ECU, unchanged
#   driver.py    the test bench: driver, road, faults (it also starts restbus)
#   gateway.py   CAN -> MQTT, the car's link to the cloud
#
# All four talk over the container's private CAN bus (virtual-ecu's UDP
# fallback on this container's own loopback, so no two cars ever share a bus).
# If any part stops, the whole car stops and Docker restarts it.
set -u
cd "$(dirname "$0")"
mkdir -p /tmp/car
pids=()
stop() { kill "${pids[@]}" 2>/dev/null; wait 2>/dev/null; exit 0; }
trap stop TERM INT

build/fleet_plant vcan0 & pids+=($!)
build/ecu vcan0 > /tmp/car/ecu.log 2>&1 & pids+=($!)   # chatty: read it with  docker compose exec car-01 tail /tmp/car/ecu.log
python3 -u driver.py & pids+=($!)
python3 -u gateway.py & pids+=($!)

wait -n
echo "[car ${CAR_ID:-?}] one of its programs stopped: stopping the car so Docker restarts it"
stop
