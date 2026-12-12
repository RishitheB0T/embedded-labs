#!/usr/bin/env python3
"""
busload.py - Lab 3: how busy will the CAN bus be? Worked out from a DBC file.

    python3 lab3_dbc/busload.py lab3_dbc/lab.dbc 500000

Plain idea: every message is sent every N ms and takes a known number of
bits. Add up bits per second for all messages and divide by the bit rate.
Teams usually keep bus load under about 50 to 70 percent, so a late, low-
priority frame still gets a turn.

Bits in one classic frame with an 11-bit ID and n data bytes:
    47 + 8n           fixed fields + data + 3-bit interframe space
    + stuff bits      0 at best, at worst floor((34 + 8n - 1) / 4)
So an 8-byte frame is 111 bits at best and 135 bits at worst.

Java analogy: like adding up requests-per-second times bytes-per-request to
see if a network link can carry the traffic.
"""
import sys

import cantools


def main(path, bitrate):
    db = cantools.database.load_file(path)
    total_best = total_worst = 0.0
    print(f"{'message':16} {'cycle':>7} {'bytes':>5} {'bits best..worst':>17} {'load best..worst':>17}")
    for msg in db.messages:
        if not msg.cycle_time:
            print(f"{msg.name:16} {'event':>7} {msg.length:5}   (not periodic, not counted)")
            continue
        n = msg.length
        best = 47 + 8 * n
        worst = best + (34 + 8 * n - 1) // 4
        per_sec = 1000.0 / msg.cycle_time
        lb, lw = best * per_sec / bitrate * 100, worst * per_sec / bitrate * 100
        total_best += lb
        total_worst += lw
        print(f"{msg.name:16} {msg.cycle_time:5} ms {n:5} {best:8}..{worst:<8} {lb:7.2f}%..{lw:.2f}%")
    print(f"\nTotal bus load at {bitrate // 1000} kbit/s: {total_best:.2f}% to {total_worst:.2f}%")


if __name__ == "__main__":
    dbc = sys.argv[1] if len(sys.argv) > 1 else "lab3_dbc/lab.dbc"
    rate = int(sys.argv[2]) if len(sys.argv) > 2 else 500000
    main(dbc, rate)
