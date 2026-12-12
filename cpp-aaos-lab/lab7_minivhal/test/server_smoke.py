#!/usr/bin/env python3
"""server_smoke.py - start vhal_server on the UDP bus and check its text protocol.

No car is needed: with nothing on the bus, speed is UNAVAILABLE, which is
itself one of the things we check. We also listen on the bus ourselves to
see the DRIVER_CMD frame that a SET of VENDOR_CRUISE_REQUEST must cause.

usage: server_smoke.py <path to vhal_server> <tcp port>
"""
import os
import select
import socket
import struct
import subprocess
import sys
import time

UDP_GROUP, UDP_PORT, UDP_MAGIC = "239.255.0.1", 47000, 0x5643414E
failures = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        failures.append(what)


def bus_listener():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    s.bind(("", UDP_PORT))
    mreq = socket.inet_aton(UDP_GROUP) + socket.inet_aton("127.0.0.1")
    s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
    return s


def wait_for_frame(sock, can_id, timeout=2.0):
    end = time.time() + timeout
    while time.time() < end:
        r, _, _ = select.select([sock], [], [], 0.1)
        if not r:
            continue
        pkt = sock.recv(64)
        if len(pkt) != 24:
            continue
        magic, _sender, fid, dlc, data = struct.unpack("<IIIB3x8s", pkt)
        if magic == UDP_MAGIC and fid == can_id:
            return data[:dlc]
    return None


class Client:
    def __init__(self, port):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.buf = b""
        self.events = []

    def line(self, timeout=2.0):
        end = time.time() + timeout
        while b"\n" not in self.buf:
            left = end - time.time()
            if left <= 0:
                return None
            r, _, _ = select.select([self.sock], [], [], left)
            if r:
                chunk = self.sock.recv(4096)
                if not chunk:
                    return None
                self.buf += chunk
        text, self.buf = self.buf.split(b"\n", 1)
        return text.decode()

    def ask(self, cmd):
        """Send one request; return the reply lines (EVENT lines are kept aside)."""
        self.sock.sendall((cmd + "\n").encode())
        lines = []
        while True:
            text = self.line()
            if text is None:
                return lines
            if text.startswith("EVENT "):
                self.events.append(text)
                continue
            lines.append(text)
            if not text.startswith("CONFIG "):
                return lines

    def drain(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            text = self.line(timeout=max(0.01, end - time.time()))
            if text and text.startswith("EVENT "):
                self.events.append(text)


def main():
    exe, port = sys.argv[1], int(sys.argv[2])
    env = dict(os.environ, VCAN_BACKEND="udp")
    bus = bus_listener()
    srv = subprocess.Popen([exe, "--port", str(port), "--seconds", "20"], stdout=subprocess.PIPE, text=True, env=env)
    try:
        banner = srv.stdout.readline().strip()
        print(banner)
        check("mini VHAL on 127.0.0.1:%d" % port in banner and "8 properties" in banner, "server starts and lists 8 properties")
        c = Client(port)

        lst = c.ask("LIST")
        check(len(lst) == 9 and lst[-1] == "END", "LIST gives 8 CONFIG lines and END")
        check("CONFIG 0x11600207 PERF_VEHICLE_SPEED READ CONTINUOUS 1.0 100.0 FLOAT" in lst, "speed config line")
        check("CONFIG 0x21400110 VENDOR_CRUISE_REQUEST READ_WRITE ON_CHANGE 0.0 0.0 INT32" in lst, "vendor config line")

        check(c.ask("GET 0x11100101") == ["VALUE 0x11100101 0 AVAILABLE 0 STRING virtual-ecu (learning car)"], "GET INFO_MAKE")
        speed = c.ask("GET 0x11600207")
        check(len(speed) == 1 and speed[0].startswith("VALUE 0x11600207 0 UNAVAILABLE"), "GET speed with no car = UNAVAILABLE")
        check(c.ask("GET 0x11600999") == ["ERROR 0x11600999 INVALID_ARG"], "GET unknown property = INVALID_ARG")
        check(c.ask("SET 0x11600207 10") == ["ERROR 0x11600207 ACCESS_DENIED"], "SET read-only speed = ACCESS_DENIED")
        check(c.ask("SET 0x21400110 300") == ["ERROR 0x21400110 INVALID_ARG"], "SET cruise 300 km/h = INVALID_ARG")

        check(c.ask("SET 0x21400110 80") == ["OK SET 0x21400110"], "SET cruise request 80")
        data = wait_for_frame(bus, 0x300)
        check(data is not None and data[0] & 1 == 1 and struct.unpack("<H", data[1:3])[0] == 8000,
              "a DRIVER_CMD frame (0x300, cruise on, 80.00 km/h) appears on the bus")

        check(c.ask("SUB 0x11100101 0") == ["ERROR 0x11100101 INVALID_ARG"], "SUB to a STATIC property is refused")
        check(c.ask("SUB 0x11400400 0") == ["OK SUB 0x11400400"], "SUB gear (ON_CHANGE)")
        check(any(e.startswith("EVENT 0x11400400 0 UNAVAILABLE") for e in c.events), "gear's current value arrives at once")

        c.events.clear()
        check(c.ask("SUB 0x11600207 5") == ["OK SUB 0x11600207"], "SUB speed at 5 Hz")
        c.drain(1.1)
        n = sum(1 for e in c.events if e.startswith("EVENT 0x11600207"))
        check(5 <= n <= 7, "about 1 + 5 speed events in 1.1 s (got %d)" % n)
        check(c.ask("UNSUB 0x11600207") == ["OK UNSUB 0x11600207"], "UNSUB speed")
        c.drain(0.2)
        c.events.clear()
        c.drain(0.6)
        check(not any(e.startswith("EVENT 0x11600207") for e in c.events), "no speed events after UNSUB")
        check(c.ask("HELLO") == ["ERROR 0x00000000 INVALID_ARG"], "unknown command = error line")
        c.sock.close()
        time.sleep(0.2)
    finally:
        srv.terminate()
        out, _ = srv.communicate(timeout=5)
    print(out.strip())
    check("app connected" in out and "app disconnected" in out, "server saw the app come and go")
    check("stopped, 0 subscriptions left" in out, "closing the app removed its subscriptions (weak_ptr)")
    print("RESULT:", "PASS" if not failures else "FAIL (%d)" % len(failures))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
