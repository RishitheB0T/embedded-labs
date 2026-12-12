#!/usr/bin/env bash
# setup_vcan.sh - create the virtual CAN bus vcan0. Run it once after each boot.
#
#   sudo ./scripts/setup_vcan.sh            creates vcan0
#   sudo ./scripts/setup_vcan.sh vcan1      creates a second bus with another name
#
# Plain idea: vcan is a CAN bus made of software, inside the Linux kernel.
# Every program that opens vcan0 sees every frame that any other program sends
# on it, just like ECUs that share the same pair of CAN wires in a car.
# Java analogy: one shared in-memory topic that many threads publish to and read from.
set -eu
IF=${1:-vcan0}
if [ "$(id -u)" -ne 0 ]; then exec sudo "$0" "$@"; fi

if ip link show "$IF" >/dev/null 2>&1; then
  echo "$IF already exists"
else
  modprobe vcan 2>/dev/null || true          # "ip link add" can also load it by itself
  if ! ip link add dev "$IF" type vcan 2>/dev/null; then
    echo "Could not create $IF: this kernel has no vcan module." >&2
    if grep -qi microsoft /proc/version 2>/dev/null; then
      echo "This is WSL2, whose default kernel has no vcan. Use an Ubuntu VM (VirtualBox) instead," >&2
      echo "or run the labs on the fallback bus:  export VCAN_BACKEND=udp" >&2
    else
      echo "On Ubuntu, vcan is in the extra modules:  sudo apt install linux-modules-extra-\$(uname -r)" >&2
    fi
    exit 1
  fi
fi
ip link set up "$IF"

# The kernel's own ISO-TP (only the can-utils tools isotpsend/isotprecv/isotpdump need it).
modprobe can-isotp 2>/dev/null || [ -d /sys/module/can_isotp ] || \
  echo "note: the kernel ISO-TP module is missing; the labs' own C and Python ISO-TP still work"

ip -details link show "$IF" | head -3
