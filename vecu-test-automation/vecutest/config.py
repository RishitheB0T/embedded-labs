"""
config.py - where things are, read from environment variables.

Every setting has a sensible default, so `pytest` works on a laptop, and a CI
pipeline can override any of them without touching the code (the same idea as
Spring profiles or Maven properties in Java).

    VECU_DIR      the virtual-ecu source folder        (default: ../virtual-ecu)
    VECU_BUILD    its CMake build folder             (default: build/vecu)
    SIL_LIB       the SIL shared library (Lab 1, 2)  (default: build/sil/libcruise_sil.so)
    VCAN_BACKEND  "udp" forces the UDP stand-in bus  (default: vcan0 if it exists)
    VCAN_IF       SocketCAN interface name           (default: vcan0)
    SIM_SPEEDUP   how much faster than real time     (default: 5 for SIL, the HIL rig uses 1)
    RESULTS_DIR   where reports and traces go        (default: results)
"""
import os
import socket
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parent.parent


def _path(var, default):
    return Path(os.environ.get(var, default)).expanduser().resolve()


VECU_DIR = _path("VECU_DIR", LAB_ROOT.parent / "virtual-ecu")
VECU_BUILD = _path("VECU_BUILD", LAB_ROOT / "build" / "vecu")
SIL_LIB = _path("SIL_LIB", LAB_ROOT / "build" / "sil" / "libcruise_sil.so")
RESULTS_DIR = _path("RESULTS_DIR", LAB_ROOT / "results")
DBC_FILE = VECU_DIR / "vehicle.dbc"
REQUIREMENTS_FILE = LAB_ROOT / "requirements" / "cruise_requirements.yaml"
VCAN_IF = os.environ.get("VCAN_IF", "vcan0")


def speedup(default=5.0):
    """SIM_SPEEDUP as a float, clamped to the range the C programs accept."""
    try:
        k = float(os.environ.get("SIM_SPEEDUP", default))
    except ValueError:
        k = default
    return k if 0.1 <= k <= 100.0 else default


def socketcan_available(ifname=VCAN_IF):
    """True if this machine has SocketCAN and the interface (e.g. vcan0) exists."""
    if os.environ.get("VCAN_BACKEND") == "udp" or not hasattr(socket, "AF_CAN"):
        return False
    try:
        s = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
    except OSError:
        return False
    try:
        s.bind((ifname,))
        return True
    except OSError:
        return False
    finally:
        s.close()


def bus_kind():
    """Which bus the C programs and the tests will use: 'socketcan' or 'udp'."""
    return "socketcan" if socketcan_available() else "udp"
