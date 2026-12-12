"""
dbc.py - turn CAN bytes into named signals (and back) with the project's DBC.

Plain idea: a frame is 8 raw bytes. The DBC file is the dictionary that says
"bytes 0-1 of frame 0x100 are VehicleSpeed, times 0.01, in km/h". cantools
reads that dictionary, so tests can say  VehicleSpeed  instead of  data[0..1].

Java bridge: the DBC is a database schema, cantools is the ORM (like JPA/
Hibernate): it maps raw rows (bytes) to objects with named fields (signals).

The DBC cannot describe our E2E checksum (XOR of bytes 0..6, start 0xA5),
so that one small rule lives here, mirroring common/can_messages.h.
"""
import cantools
import can

from . import config

_DB = None


def database():
    """Load vehicle.dbc once and keep it (a cached singleton)."""
    global _DB
    if _DB is None:
        _DB = cantools.database.load_file(str(config.DBC_FILE))
    return _DB


def checksum(data):
    """E2E checksum used by VEHICLE_SPEED and ACTUATOR_CMD (byte 7)."""
    c = 0xA5
    for b in bytes(data)[:7]:
        c ^= b
    return c


E2E_MESSAGES = {"VEHICLE_SPEED": "SpeedChecksum", "ACTUATOR_CMD": "ActuatorChecksum"}


def encode(name, signals, counter=None):
    """Build a can.Message for message `name` from a dict of physical values.

    Signals you leave out are sent as 0. For E2E-protected messages the
    checksum is filled in for you (pass a counter 0..15)."""
    msg = database().get_message_by_name(name)
    values = {s.name: 0 for s in msg.signals}
    values.update(signals)
    if name in E2E_MESSAGES:
        cnt_sig = "SpeedCounter" if name == "VEHICLE_SPEED" else "ActuatorCounter"
        values[cnt_sig] = (counter or 0) & 0x0F
        values[E2E_MESSAGES[name]] = 0
        data = bytearray(msg.encode(values, strict=False))
        data[7] = checksum(data)
    else:
        data = msg.encode(values)
    return can.Message(arbitration_id=msg.frame_id, is_extended_id=False, data=bytes(data))


def decode(frame):
    """Return (message_name, {signal: value}) or (None, None) for unknown frames.

    Enum signals (CruiseState, Gear, SensorFault) come back as their names,
    e.g. "ACTIVE", so tests read like the specification."""
    db = database()
    try:
        msg = db.get_message_by_frame_id(frame.arbitration_id)
    except KeyError:
        return None, None
    if len(frame.data) != msg.length:
        return msg.name, None                      # wrong length: corrupt frame
    values = msg.decode(bytes(frame.data), decode_choices=True, scaling=True)
    clean = {k: (str(v) if not isinstance(v, (int, float)) else v) for k, v in values.items()}
    if msg.name in E2E_MESSAGES:
        clean["_e2e_ok"] = checksum(frame.data) == frame.data[7]
    return msg.name, clean
