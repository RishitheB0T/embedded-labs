#!/usr/bin/env python3
"""
uart_to_vecu_bus.py - put the Lab 5 firmware's CAN frames on the virtual-ecu bus.

The firmware running in QEMU prints lines like "CAN 100#3E2352000A0000E0".
This script reads QEMU's output, shows it, and sends every CAN line onto
virtual-ecu's virtual CAN bus (vcan0 on Linux, or its UDP fallback).

    make run-lab5 | VCAN_BACKEND=udp python3 tools/uart_to_vecu_bus.py   # terminal 1
    VCAN_BACKEND=udp ../virtual-ecu/build/canmon                          # terminal 2

In car terms this script is a tiny "gateway": it passes frames from one
network to another. Set VECU_DIR if virtual-ecu is not next to this folder.
"""
import os
import sys

sys.dont_write_bytecode = True  # leave no __pycache__ inside the virtual-ecu folder

HERE = os.path.dirname(os.path.abspath(__file__))
VECU_DIR = os.environ.get("VECU_DIR", os.path.join(HERE, "..", "..", "virtual-ecu"))
sys.path.insert(0, os.path.abspath(VECU_DIR))

from pytools.vbus import Bus  # noqa: E402  (virtual-ecu's Python bus client)


def main():
    bus = Bus()
    print(f"[bridge] forwarding CAN lines to the virtual-ecu bus ({bus.backend})",
          file=sys.stderr, flush=True)
    for line in iter(sys.stdin.readline, ""):
        sys.stdout.write(line)
        sys.stdout.flush()
        text = line.strip()
        if text.startswith("CAN ") and "#" in text:
            ident, data = text[4:].split("#", 1)
            bus.send(int(ident, 16), bytes.fromhex(data))


if __name__ == "__main__":
    main()
