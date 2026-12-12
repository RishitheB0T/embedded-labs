# Embedded labs

Hands-on labs in embedded C, CAN, diagnostics, control and test automation.
Each folder has its own README with setup steps and expected output.

| Folder | What it covers |
|---|---|
| `mcu-qemu-labs/` | Embedded C on an emulated Cortex-M MCU (QEMU): boot, UART, GPIO, interrupts, SPI, compiler output |
| `can-autosar-lab/` | CAN on Linux (SocketCAN), frame bits, DBC signals, UDS diagnostics over ISO-TP, a mini AUTOSAR stack |
| `control-dynamics-labs/` | Vehicle dynamics and control: PID, longitudinal/lateral models, EV powertrain, MIL/SIL, FMU co-simulation |
| `cpp-aaos-lab/` | Modern C++ for automotive and Android Automotive (VHAL, Car API) |
| `vecu-test-automation/` | SIL/HIL test automation: requirements-based tests, scenarios, coverage, static analysis, CI |
| `cloud-twin-lab/` | Cloud digital twin with MQTT, a database and AI fault detection (Docker Compose) |

The main virtual ECU project lives in its own repo: `virtual-ecu`.
