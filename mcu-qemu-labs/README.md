# mcu-qemu-labs: microcontroller and embedded C, hands-on, no hardware needed

Six small labs that run real ARM Cortex-M3 firmware on an emulated board
(QEMU's `lm3s6965evb`, a TI Stellaris LM3S6965). You write the startup code,
the linker script and the drivers yourself, on bare registers, then watch the
chip with gdb and read what the compiler produced.

Each lab folder has a short README; this file is the quick reference.

| Lab | Folder | You learn |
|---|---|---|
| 1 | `lab1-boot/` + `common/startup.c` + `common/linker.ld` | vector table, reset, `.text/.rodata/.data/.bss`, gdb basics |
| 2 | `lab2-uart/` + `common/uart.c` | memory-mapped registers, `volatile`, polling, printing without printf |
| 3 | `lab3-gpio/` | pins, clock gating, bit masks (set, clear, flip, test) |
| 4 | `lab4-interrupts/` | SysTick, NVIC, interrupt handlers, cyclic 10 ms tasks |
| 5 | `lab5-spi-sensor/` | SPI driver, an emulated MAX1111 ADC chip, unit scaling, packing the virtual-ecu `VEHICLE_SPEED` CAN frame |
| 6 | `lab6-compiler-output/` | map file, disassembly, `-O0` vs `-O2`, the missing-`volatile` bug |
| + | `host-test/` | the Lab 5 driver unit-tested on your PC against a fake chip (SIL) |

## Set up once (an Ubuntu VM; WSL2 Ubuntu works too)

```bash
sudo apt install gcc-arm-none-eabi gdb-multiarch qemu-system-arm make gcc
```

## Use

```bash
make                 # build all labs into build/
make run-lab2        # run a lab (quit QEMU: Ctrl-A, then X)
make tour-lab1       # guided gdb session (labs 1, 4, 5)
make debug-lab1      # QEMU frozen, waiting for gdb ... then in a 2nd terminal:
make gdb-lab1        # attach gdb and type commands yourself
make trace-lab3      # see every GPIO pin change
make run-lab5 SPEED=0xB0   # change the simulated speed sensor voltage
make host-test       # unit tests on the PC
make check           # build + run + verify everything (29 checks)
```

Lab 5 reuses `virtual-ecu/common/can_messages.h`, so keep the `virtual-ecu`
folder next to this one (or pass `VECU_DIR=/path/to/virtual-ecu`).
To see the firmware's frames on the vECU's virtual CAN bus:

```bash
make run-lab5 | VCAN_BACKEND=udp python3 tools/uart_to_vecu_bus.py   # terminal 1
VCAN_BACKEND=udp ../virtual-ecu/build/canmon                          # terminal 2
```

Build `canmon` once first: `cd ../virtual-ecu && cmake -S . -B build && cmake --build build --target canmon`.
Don't run virtual-ecu's plant model at the same time: it sends VEHICLE_SPEED (0x100) too.

QEMU prints `Timer with period zero, disabling` once at start-up. That comes
from QEMU's own model of the board, not from your code: ignore it.

Verified on 2026-12-11 with arm-none-eabi-gcc 13.2.1, QEMU 8.2.2 and
gdb 15.1 on Ubuntu 24.04: `make check` gives 29 passed, 0 failed.
The ELF files, maps, listings and logs from that run are in
`expected-output/`, so you can compare yours with them, or read Lab 6's
map and listing before installing anything. `make check` writes your own
logs to `build/check/`.
