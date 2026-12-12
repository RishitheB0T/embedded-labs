# CAN bus + AUTOSAR labs

Five small, runnable labs.
Each lab is a few hundred lines of C or Python that you can read in one sitting.

The one idea behind all of them: **ECUs (the small computers in a car) talk by
shouting short numbered messages onto one shared pair of wires, the CAN bus.**
Everything else (DBC files, diagnostics, AUTOSAR) is about naming, packing,
checking and organising those messages.

| Lab | You build | You learn |
|-----|-----------|-----------|
| 1 `lab1_socketcan/` | `can_send`, `can_dump` on raw Linux sockets | what a frame is, IDs, filters |
| 2 `lab2_bits/` | an arbitration race and a frame bit-builder | why the lowest ID wins, CRC, bit stuffing |
| 3 `lab3_dbc/` | a DBC signal decoder in C, checked against cantools | DBC files, Intel vs Motorola, factor and offset |
| 4 `lab4_diag/` | ISO-TP from scratch, a UDS ECU and a UDS tester | how a garage tester talks to an ECU |
| 5 `lab5_autosar/` | a mini AUTOSAR Classic stack plus a code generator | SWC, RTE, Com, PduR, CanIf, Can, ARXML |

All five were run on a real Linux kernel with `vcan0`: `scripts/test_vcan.sh`
passed 24 of 24 checks, including the tie-in with the virtual-ecu car.

## 1. Set up (once)

You need Linux with the `vcan` kernel module: an Ubuntu VM is best. WSL2's
default kernel has no `vcan`; there every lab still runs on the fallback bus
(`export VCAN_BACKEND=udp`), except the can-utils and Python checks.

```bash
./scripts/install_tools.sh        # gcc, make, can-utils, and a .venv with cantools, python-can, can-isotp, udsoncan
sudo ./scripts/setup_vcan.sh      # creates vcan0 (repeat after every reboot)
source .venv/bin/activate         # in every new terminal, for the Python parts
make                              # builds every lab into build/
make test                         # checks that need no bus: CRC, DBC decoder, AUTOSAR stack
./scripts/test_vcan.sh            # runs every lab on vcan0 and checks the results
```

Java analogy: `make` is your `mvn package`, `make test` is `mvn test`, and
`scripts/test_vcan.sh` is an integration test suite that starts real processes.

## 2. The labs, one by one

### Lab 1: send and receive frames

```bash
./build/can_dump vcan0                 # terminal 1: print every frame
./build/can_send vcan0 123#DEADBEEF    # terminal 2: send ID 0x123 with 4 data bytes
```
Terminal 1 prints `  vcan0  123   [4]  DE AD BE EF`, the same format as `candump`.
Try a filter: `./build/can_dump vcan0 100:7FF` shows only ID 0x100.
A long ID (more than 3 hex digits) is sent as a 29-bit extended ID: `18DAF110#02.10.03`.

### Lab 2: bits on the wire (no bus needed)

```bash
./build/arbitration 65A 659 6FF        # three ECUs start at once: who wins?
./build/frame_bits 100 10 27 00 00 00 00 00 00
./build/frame_bits --selftest          # CRC and stuffing checked against published examples
```
The second command prints every field of the frame, the CRC (0x7A1E), the
13 stuff bits, and the total: 124 bits, which is 248 µs at 500 kbit/s.

### Lab 3: DBC files and signals

```bash
python3 lab3_dbc/explore_dbc.py                     # what is inside lab.dbc, decode and encode examples
./build/test_signals                                # our C decoder vs cantools: 3400 checks
./build/speed_source vcan0 --speed 87.65 &          # something that sends 0x100 every 10 ms
./build/can_dump vcan0 100:7FF | python3 -m cantools decode --single-line lab3_dbc/lab.dbc
python3 lab3_dbc/busload.py                         # how busy is the bus? (3.5 to 4.2 % here)
```
Read `signals.c` next to `lab.dbc`: Intel signals walk up through the bytes,
Motorola signals walk the "sawtooth".

### Lab 4: diagnostics (ISO-TP + UDS)

```bash
./build/uds_ecu vcan0 &                  # the ECU: answers on 0x7E8, listens on 0x7E0
./build/speed_source vcan0 --speed 87.65 &
./build/uds_tester -i vcan0 22 F1 90     # read the VIN (3 frames)
./build/uds_tester -i vcan0 -f 22 F1 90  # same, and show every CAN frame
./build/uds_tester -i vcan0 unlock       # 10 03, then 27 01 seed, 27 02 key
./build/uds_tester -i vcan0 19 02 0F     # read stored fault codes (DTCs)
./lab4_diag/test_diag.sh                 # 17 automatic checks
python3 lab4_diag/tester_udsoncan.py vcan0   # the same tester with the libraries test teams use
isotpdump -s 7E0 -d 7E8 -u vcan0         # watch any conversation, decoded (can-utils)
```
Stop `speed_source` and wait one second: the ECU stores DTC U0121-87 (lost
communication). Start it with `--bad-checksum` to get U0415-81 (invalid data).

### Lab 5: a mini AUTOSAR Classic stack

```bash
python3 lab5_autosar/tools/generate.py --dbc lab5_autosar/config/cluster.dbc \
        --arxml lab5_autosar/config/SpeedMonitor.arxml --out lab5_autosar/gen   # same as: make gen
./build/test_stack                       # SIL test: the whole stack on fake CAN hardware, 13 checks
./build/speed_source vcan0 &             # or the virtual-ecu car, see below
./build/cluster_ecu vcan0                # the cluster ECU: prints speed, warning and cruise state every second
```
The folders are the AUTOSAR layers, top to bottom:

| Folder | AUTOSAR name | What it does here |
|--------|--------------|-------------------|
| `swc/` | Software Component (SWC) | SpeedMonitor: overspeed warning with hysteresis, display speed |
| `gen/` | RTE + generated BSW config | `Rte_Read_...` / `Rte_Write_...`, signal and PDU tables |
| `bsw/` | Com, PduR, CanIf | signal ↔ PDU bytes, routing, PDU ↔ CAN ID |
| `mcal/` | Can driver (MCAL) | puts frames on the "hardware" (vcan0, or a fake in tests) |
| `os/`, `EcuM.c` | Os, EcuM | the 10 ms timetable, start-up order |

The SWC never sees a CAN ID: only `CanIf_Cfg.c` (generated) knows them.
Memory hook for the journey of a signal: **"Some Real Cars Pass Info Down"** =
SWC → RTE → Com → PduR → CanIf → Driver.

Change the ARXML or the DBC and run `make gen`: the generator checks that
ports, signals and types match and stops with a clear message if not.

How lab 4 maps to AUTOSAR names: `isotp.c` is **CanTp**, the service handlers
in `uds_ecu.c` are **Dcm** (Diagnostic Communication Manager), and the DTC
table with its status bits is **Dem** (Diagnostic Event Manager).

## 3. Tie-in with the virtual-ecu car

With the virtual-ecu project built (`cmake -S . -B build && cmake --build build`):

```bash
VIRTUAL_ECU=~/virtual-ecu ./scripts/test_vcan.sh
```
or by hand, each in its own terminal:

```bash
~/virtual-ecu/build/plant vcan0
~/virtual-ecu/build/ecu vcan0
~/virtual-ecu/build/restbus vcan0
./build/cluster_ecu vcan0
./build/uds_ecu vcan0
VCAN_IF=vcan0 ~/virtual-ecu/build/drive cruise 80
```
What happened on the test run: the cluster showed `cruise ACTIVE`, the speed
climbed about 6 km/h per second and settled at 80 km/h, and the UDS ECU read
79.99 km/h from the real plant's frames with no fault codes (checksum and timing OK).

Record and replay: `candump -L vcan0 > drive.log`, then later, with only the
cluster running, `canplayer -I drive.log` plays the same drive back to it.
That is the idea behind a rest-bus simulation.

## 4. Real outputs to compare with

`results/` holds what the programs printed on the test machine: the whole
`test_vcan.sh` run, a full UDS session decoded by `isotpdump`, the cluster's
log during the virtual-ecu drive, and that drive's bus recording
(`vecu_drive_cruise80.log`, replay it with `canplayer -I` or decode it with
`python3 -m cantools decode --single-line ~/virtual-ecu/vehicle.dbc < results/vecu_drive_cruise80.log`).

## 5. Files you will not need to touch

- `common/can_bus.c/.h`: copied from virtual-ecu. Opens vcan0, or a UDP fallback bus.
- `tools/speed_source.c`: sends 0x100 like the virtual-ecu plant, so each lab works alone.
- `lab3_dbc/vectors.h`, `lab5_autosar/gen/`: generated by `make gen` (kept in the folder so `make` works without Python).

## Sources

ISO 11898-1 (CAN), ISO 15765-2 (ISO-TP), ISO 14229-1 (UDS), the AUTOSAR
Classic Platform layered architecture and SWS documents (autosar.org), the
Linux kernel SocketCAN and ISO-TP documentation, and the cantools,
python-can, can-isotp and udsoncan documentation.
