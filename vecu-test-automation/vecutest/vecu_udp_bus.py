"""
vecu_udp_bus.py - a python-can "driver" for the virtual-ecu UDP bus.

Plain idea: python-can gives every CAN adapter the same Java-like interface
(send a Message, receive a Message). Each kind of hardware gets a small
driver class behind it: SocketCAN on Linux, Vector, PEAK, Kvaser...
This file is one more driver. It speaks the UDP stand-in bus that virtual-ecu
uses when a machine has no vcan0 (CI servers, WSL, containers), so the SAME
tests run on vcan0 and on UDP.

Java bridge: python-can is JDBC. can.Bus is the Connection, this class is
one JDBC driver, and the "can.interface" entry point in pyproject.toml is the
META-INF/services file that registers it. After `pip install -e .` you can
write can.Bus(interface="vecu_udp") and even use python-can's own tools:
    python -m can.viewer -i vecu_udp -c vecu
    python -m can.logger -i vecu_udp -c vecu -f trace.asc

Wire format (24 bytes, little-endian), identical to common/can_bus.c:
    magic u32 | sender u32 | CAN id u32 | dlc u8 | 3 pad bytes | data 8 bytes
"""
import random
import select
import socket
import struct
import time

import can

UDP_GROUP = "239.255.0.1"
UDP_PORT = 47000
UDP_MAGIC = 0x5643414E          # "VCAN"
WIRE = struct.Struct("<IIIB3x8s")

# Linux asks the kernel to stamp each packet with its arrival time, like
# SocketCAN does for CAN frames. Python has no names for these two numbers.
SO_TIMESTAMPNS = 35
SCM_TIMESTAMPNS = SO_TIMESTAMPNS
TIMESPEC = struct.Struct("@qq")


class VecuUdpBus(can.BusABC):
    """One connection to the virtual-ecu UDP multicast bus."""

    def __init__(self, channel="vecu", receive_own_messages=False, **kwargs):
        self.channel = channel
        self.channel_info = f"virtual-ecu UDP bus {UDP_GROUP}:{UDP_PORT}"
        self._node_id = random.getrandbits(32)
        self._own = receive_own_messages

        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        s.bind(("", UDP_PORT))
        mreq = socket.inet_aton(UDP_GROUP) + socket.inet_aton("127.0.0.1")
        s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton("127.0.0.1"))
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)
        try:
            s.setsockopt(socket.SOL_SOCKET, SO_TIMESTAMPNS, 1)
            self._kernel_stamps = True
        except OSError:
            self._kernel_stamps = False
        self._sock = s
        super().__init__(channel=channel, **kwargs)

    def send(self, msg, timeout=None):
        if msg.is_extended_id or msg.is_fd or msg.dlc > 8:
            raise can.CanOperationError("the virtual-ecu bus carries classic 11-bit frames only")
        data = bytes(msg.data).ljust(8, b"\0")
        pkt = WIRE.pack(UDP_MAGIC, self._node_id, msg.arbitration_id, msg.dlc, data)
        self._sock.sendto(pkt, (UDP_GROUP, UDP_PORT))

    def _recv_internal(self, timeout):
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            left = None if deadline is None else max(0.0, deadline - time.monotonic())
            ready, _, _ = select.select([self._sock], [], [], left)
            if not ready:
                return None, False
            pkt, ancdata, _flags, _addr = self._sock.recvmsg(64, 64)
            stamp = time.time()
            for level, kind, raw in ancdata:
                if level == socket.SOL_SOCKET and kind == SCM_TIMESTAMPNS and len(raw) >= TIMESPEC.size:
                    sec, nsec = TIMESPEC.unpack_from(raw)
                    stamp = sec + nsec / 1e9
            if len(pkt) != WIRE.size:
                continue
            magic, sender, can_id, dlc, data = WIRE.unpack(pkt)
            if magic != UDP_MAGIC or (sender == self._node_id and not self._own):
                continue
            dlc = min(dlc, 8)
            msg = can.Message(timestamp=stamp, arbitration_id=can_id, is_extended_id=False,
                              dlc=dlc, data=data[:dlc], channel=self.channel, is_rx=True)
            return msg, False

    def fileno(self):
        return self._sock.fileno()

    def shutdown(self):
        super().shutdown()
        self._sock.close()

    @staticmethod
    def _detect_available_configs():
        return [{"interface": "vecu_udp", "channel": "vecu"}]
