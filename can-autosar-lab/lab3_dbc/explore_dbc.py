#!/usr/bin/env python3
"""
explore_dbc.py - Lab 3: open a DBC file with cantools and look inside.

    python3 lab3_dbc/explore_dbc.py lab3_dbc/lab.dbc

Plain idea: a DBC file is the dictionary of a CAN network. cantools reads
it and then turns bytes into named values (decode) and back (encode).

Java analogy: like loading a JSON schema once, then calling
mapper.readValue(bytes) and mapper.writeValueAsBytes(object).
"""
import sys

import cantools


def describe(db):
    for msg in db.messages:
        cycle = f"every {msg.cycle_time} ms" if msg.cycle_time else "on change"
        print(f"0x{msg.frame_id:03X} {msg.name}: {msg.length} bytes, {cycle}, sent by {', '.join(msg.senders)}")
        for sig in msg.signals:
            order = "Intel" if sig.byte_order == "little_endian" else "Motorola"
            kind = "signed" if sig.is_signed else "unsigned"
            unit = f" {sig.unit}" if sig.unit else ""
            print(f"    {sig.name:16} start {sig.start:2}  {sig.length:2} bit{'s' if sig.length != 1 else ' '}  {order:8}  {kind:8}"
                  f"  x {sig.scale:<5g} + {sig.offset:<4g}{unit}")
        print()


def main(path):
    db = cantools.database.load_file(path)
    describe(db)

    # Decode: bytes -> named, scaled values.
    data = bytes.fromhex("1F 40 5A 64 FF 80 00 00")
    print("decode 0x488 [" + data.hex(" ").upper() + "]")
    for name, value in db.decode_message(0x488, data).items():
        print(f"    {name:16} = {value}")

    # Encode: named values -> bytes. Value tables let you use the text names.
    frame = db.encode_message("GEAR_STATUS", {"GearPosition": "D", "ShiftInProgress": 0, "TransOilTemp": 85})
    print("\nencode GEAR_STATUS {GearPosition: 'D', TransOilTemp: 85 degC} -> " + frame.hex(" ").upper())
    print("    (0x03 = D from the value table; 85 degC is raw 125 = 0x7D because of the -40 offset)")

    # The same speed, Intel order: 87.65 km/h -> raw 8765 = 0x223D -> low byte first.
    frame = db.encode_message("VEHICLE_SPEED", {"VehicleSpeed": 87.65, "VehicleAccel": 0, "RoadGrade": 0,
                                                "SpeedCounter": 0, "SpeedChecksum": 0})
    print("encode VEHICLE_SPEED {VehicleSpeed: 87.65} -> " + frame.hex(" ").upper()
          + "   (raw 8765 = 0x223D, low byte 3D first)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "lab3_dbc/lab.dbc")
