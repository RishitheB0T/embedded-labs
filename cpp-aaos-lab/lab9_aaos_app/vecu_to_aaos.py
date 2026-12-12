#!/usr/bin/env python3
"""vecu_to_aaos.py - drive the Android Automotive emulator with the virtual-ecu car.

Reads VEHICLE_SPEED (0x100) and BODY_STATUS (0x320) from the vECU bus and writes
them into the emulator's VHAL with adb, the same command you can type by hand:

  adb shell dumpsys android.hardware.automotive.vehicle.IVehicle/default --set PERF_VEHICLE_SPEED -f 22.22
  adb shell dumpsys android.hardware.automotive.vehicle.IVehicle/default --set GEAR_SELECTION -i 8

So the speedometer app of lab 9 shows the speed of the car your C++ ECU is driving.
Once the speed is above 0 and the gear is not P, Android also counts the car as
"driving" and blocks screens that are not distraction-optimized: watch for it.

Before: `adb root` once (works on "Google APIs" emulator images, not on "Google Play" ones).
The float flag: run `adb shell dumpsys android.hardware.automotive.vehicle.IVehicle/default --help`
and check how --set takes a float on your image (this script uses -f; change it with --float-flag).

usage: vecu_to_aaos.py [--vecu PATH] [--rate HZ] [--seconds N] [--dry-run] [--float-flag -f]
"""
import argparse
import os
import subprocess
import sys
import time

SERVICE = "android.hardware.automotive.vehicle.IVehicle/default"
GEAR_BITS = {"P": 4, "R": 2, "N": 1, "D": 8}  # virtual-ecu gear letter -> android.car.VehicleGear


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--vecu", default=os.environ.get("VECU_DIR", os.path.join(here, "..", "..", "virtual-ecu")))
    ap.add_argument("--ifname", default=os.environ.get("VCAN_IF", "vcan0"))
    ap.add_argument("--rate", type=float, default=2.0, help="pushes per second (adb is slow: keep it low)")
    ap.add_argument("--seconds", type=float, default=0, help="stop after this long (0 = until Ctrl+C)")
    ap.add_argument("--dry-run", action="store_true", help="print the adb commands instead of running them")
    ap.add_argument("--float-flag", default="-f")
    args = ap.parse_args()

    sys.path.insert(0, os.path.join(args.vecu, "pytools"))
    from vbus import Bus            # the vECU's own Python bus (SocketCAN or UDP)
    import messages                 # the vECU's own decoder (mirror of can_messages.h)

    def push(name, flag, value, note):
        cmd = ["adb", "shell", "dumpsys", SERVICE, "--set", name, flag, value]
        if args.dry_run:
            print("[dry-run] " + " ".join(cmd) + "   # " + note, flush=True)
        else:
            subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL)
            print("[bridge] " + name + " = " + value + "   # " + note, flush=True)

    bus = Bus(args.ifname)
    print("[bridge] reading %s (%s), pushing %.1f times a second%s" %
          (args.ifname, bus.backend, args.rate, " (dry run)" if args.dry_run else ""), flush=True)
    speed_kph, gear = None, None
    sent_speed, sent_gear = None, None
    period = 1.0 / args.rate
    next_push = time.time()
    end = time.time() + args.seconds if args.seconds > 0 else None
    try:
        while end is None or time.time() < end:
            frame = bus.recv(timeout=0.05)
            if frame:
                sig = messages.decode(*frame)
                if sig and frame[0] == messages.VEHICLE_SPEED:
                    speed_kph = sig["speed_kph"]
                elif sig and frame[0] == messages.BODY_STATUS:
                    gear = sig["gear"]
            if time.time() < next_push:
                continue
            next_push += period
            if gear is not None and gear != sent_gear and gear in GEAR_BITS:
                push("GEAR_SELECTION", "-i", str(GEAR_BITS[gear]), "gear " + gear)
                sent_gear = gear
            if speed_kph is not None and (sent_speed is None or abs(speed_kph - sent_speed) >= 0.1):
                push("PERF_VEHICLE_SPEED", args.float_flag, "%.2f" % (speed_kph / 3.6), "%.2f km/h" % speed_kph)
                sent_speed = speed_kph
    except KeyboardInterrupt:
        pass
    finally:
        bus.close()


if __name__ == "__main__":
    main()
