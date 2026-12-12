#!/usr/bin/env python3
"""
tester_udsoncan.py - Lab 4, optional: the same tester, written with the Python
libraries that test teams really use:
    python-can  -> the CAN bus          (like our can_bus.c)
    can-isotp   -> ISO-TP               (like our isotp.c)
    udsoncan    -> UDS requests/answers (like our uds_tester.c)

Needs Linux SocketCAN (vcan0); the UDP fallback is only understood by our C code.

    pip install python-can can-isotp udsoncan
    ./build/uds_ecu vcan0 &  ./build/speed_source vcan0 --speed 87.65 &
    python3 lab4_diag/tester_udsoncan.py vcan0

Java analogy: the C tester is like writing your own HTTP client on raw
sockets; this file is like using OkHttp. Same requests, much less code.
"""
import sys

import can
import isotp
import udsoncan
from udsoncan.client import Client
from udsoncan.connections import PythonIsoTpConnection
from udsoncan.exceptions import NegativeResponseException


def toy_key(level, seed, params):
    """Same toy algorithm as uds_ecu.c. Real algorithms are secret and cryptographic."""
    s = int.from_bytes(seed, "big")
    return (((s ^ 0x5A3C) + 0x1234) & 0xFFFF).to_bytes(2, "big")


class SpeedCodec(udsoncan.DidCodec):
    """DID 0x0100: 2 bytes, big-endian, 0.01 km/h per step, 0xFFFF = unknown.
    Java analogy: a small Jackson deserializer for one field."""
    def decode(self, payload):
        raw = int.from_bytes(payload, "big")
        return None if raw == 0xFFFF else raw / 100

    def __len__(self):
        return 2


def main(ifname):
    sys.stdout.reconfigure(line_buffering=True)   # keep our lines in order with udsoncan's log lines
    config = dict(udsoncan.configs.default_client_config)
    config["data_identifiers"] = {           # how to turn each DID's bytes into a value
        0xF190: udsoncan.AsciiCodec(17),     # VIN, 17 ASCII characters
        0xF186: "B",                         # active session, 1 unsigned byte
        0x0100: SpeedCodec(),                # live speed (our own codec, above)
        0x0200: "B",                         # overspeed limit, km/h (a pack string, like Python's struct)
    }
    config["security_algo"] = toy_key
    config["p2_star_timeout"] = 5             # seconds to wait after a 0x78 "pending"

    bus = can.Bus(interface="socketcan", channel=ifname)
    address = isotp.Address(isotp.AddressingMode.Normal_11bits, txid=0x7E0, rxid=0x7E8)
    stack = isotp.CanStack(bus, address=address, params={"tx_padding": 0xCC})
    try:
        with Client(PythonIsoTpConnection(stack), config=config, request_timeout=6) as client:
            print("VIN               :", client.read_data_by_identifier_first(0xF190))
            speed = client.read_data_by_identifier_first(0x0100)
            print("vehicle speed     :", "unknown" if speed is None else f"{speed:.2f} km/h")

            try:
                client.write_data_by_identifier(0x0200, 100)
            except NegativeResponseException as e:
                print("write in default  : refused,", e.response.code_name)

            client.change_session(udsoncan.services.DiagnosticSessionControl.Session.extendedDiagnosticSession)
            client.unlock_security_access(1)            # 27 01 -> seed, 27 02 -> key
            client.write_data_by_identifier(0x0200, 100)
            limit = client.read_data_by_identifier_first(0x0200)[0]   # pack-string codecs return a tuple
            print("overspeed limit   :", limit, "km/h (written)")

            result = client.start_routine(0xFF00)     # udsoncan handles the 0x78 "pending" for us
            print("self-test routine :", "passed" if result.service_data.routine_status_record == b"\x00" else "failed")

            response = client.get_dtc_by_status_mask(0x0F)
            for dtc in response.service_data.dtcs:
                print(f"stored DTC        : 0x{dtc.id:06X} status 0x{dtc.status.get_byte_as_int():02X}")
            if not response.service_data.dtcs:
                print("stored DTCs       : none")

            client.change_session(udsoncan.services.DiagnosticSessionControl.Session.defaultSession)
    finally:
        bus.shutdown()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "vcan0")
