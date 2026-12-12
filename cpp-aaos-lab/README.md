# C++ and Android Automotive: hands-on labs

**The one idea:** cars run a lot of C++ (ECU software, the Android
Automotive "Vehicle HAL"), and you already know Java. These labs walk you from
"C++ classes look like Java classes, but behave differently" to a C++ cruise
ECU that drives the virtual-ecu car, and then up through Android Automotive's
layers to a Java app that reads the car's speed.

Every lab here was built and run (Ubuntu 24.04, g++ 13, CMake 3.28, OpenJDK 21).
The one exception is lab 9's Android app, which needs the Android emulator; it
comes with a step-by-step walkthrough instead (see lab 9).

```
lab1  classes vs Java          copies, references, pointers, const
lab2  RAII + smart pointers    objects that clean up after themselves
lab3  templates (lightly)      a ring buffer and km/h vs m/s types the compiler checks
lab4  port virtual-ecu to C++    9.76 million values identical to the C version; drives the car
lab5  find bugs with tools     ASan, LSan, TSan, UBSan, valgrind, gdb, cppcheck
lab6  automotive coding rules  AUTOSAR C++14 / MISRA-style checks with clang-tidy
lab7  a mini Vehicle HAL       CAN frames become Android properties (real property IDs)
lab8  a Java Car API app       CarPropertyManager-shaped client of the lab 7 VHAL
lab9  a real AAOS app          Android Studio + Automotive emulator walkthrough
```

## Set up (once)

```bash
bash scripts/install_tools.sh          # Ubuntu / WSL2: compilers, gdb, valgrind, clang-tidy, Java...
```

This folder expects the virtual-ecu project next to it (`../virtual-ecu`), because
lab 4 ports its code and lab 7 reads its CAN bus. Elsewhere? Add
`-DVECU_DIR=/path/to/virtual-ecu` to the configure command and set `VECU_DIR`
for the scripts.

## Build and test

CMake is Maven for C++: you describe targets, it writes the compiler commands.

```bash
cmake --preset debug           # configure      (like: mvn validate)
cmake --build --preset debug   # compile        (like: mvn compile)
ctest --preset debug           # run 93 tests   (like: mvn test)
```

Other presets: `asan` (AddressSanitizer + UBSan), `tsan` (ThreadSanitizer),
`release` (-O2). `bash scripts/check_all.sh` builds and tests all of them and
runs both car demos, then prints a summary.

No `vcan0` (WSL2, containers, Mac)? Put `VCAN_BACKEND=udp` in front of the
scripts: the virtual-ecu bus then uses UDP multicast on your own machine instead.

## The two car demos

```bash
VCAN_BACKEND=udp bash scripts/run_vecu_cpp.sh     # lab 4: the C++ ECU holds the C car at 80 km/h
VCAN_BACKEND=udp bash scripts/run_aaos_demo.sh    # labs 7+8: Java app -> VHAL -> CAN -> ECU -> car
```

The second one is the whole Android Automotive data path in miniature: the
Java app asks for cruise control through a vendor property, the C++ VHAL
turns that into a CAN frame, the C++ ECU drives the C car model, and the app
watches `PERF_VEHICLE_SPEED` climb to 80.00 km/h at 5 updates a second.

## Lab by lab

| Lab | Run it | What to look at |
|---|---|---|
| 1 | `build/debug/lab1_classes/vehicle_demo`, then `java lab1_classes/Vehicle.java` | the same story gives different numbers: C++ copies objects, Java copies references |
| 2 | `build/debug/lab2_raii/lifetime` | `+`/`-` lines: when each object is born and dies, even during an exception |
| 3 | `ctest --preset debug -R lab3` | `units_misuse.cpp` must NOT compile: adding km/h to m/s is a compile error |
| 4 | `ctest --preset debug -R lab4` and `scripts/run_vecu_cpp.sh` | `test_b2b`: C and C++ give bit-identical results |
| 5 | `ctest --preset debug -R lab5 -V`, and the gdb tour (command at the top of `lab5_debug/gdb_tour.gdb`) | each planted bug and the tool that catches it; a guided gdb session in the C++ ECU |
| 6 | `python3 lab6_rules/check_rules.py build/debug` | the bad file breaks 12 rules, the good one none |
| 7 | `ctest --preset debug -R lab7 -V` | property IDs, units (km/h to m/s), rates, ON_CHANGE vs CONTINUOUS |
| 8 | `java -cp build/java lab.app.SpeedometerApp --cruise 80` (with the demo's programs running) | the same calls an Android app makes |
| 9 | `lab9_aaos_app/README.md` | your first real Android Automotive app |

`results/` holds the real output of every run. A few to
open first:

* `results/check_all/summary.txt`: all ten steps of `scripts/check_all.sh` passing
  in the debug, asan, tsan and release builds.
* `results/lab4_b2b_mutation.txt`: one line of the C++ ECU changed on purpose to
  `/ (3.6 * dt)`, the same maths on paper, and the back-to-back test failing at the
  17th digit.
* `results/lab7/asan_found_real_bug.txt`: a real bug in the lab 7 VHAL server that
  only the asan build caught (fixed since).
* `results/lab3_units_misuse_error.txt`: the compiler refusing km/h where m/s is
  expected.

## Sanitizers on newer Ubuntu kernels

If ASan or TSan stops at once with `FATAL: ThreadSanitizer: unexpected memory
mapping` (or similar), your kernel uses more address randomisation than the
sanitizer expects. Either run the program through `setarch $(uname -m) -R`, or
set `sudo sysctl vm.mmap_rnd_bits=28` (until reboot). Lab 5's TSan tests
already use `setarch`.

## How the pieces fit

```
lab9 MainActivity (Android)          lab8 SpeedometerApp (Java console)
        |  CarPropertyManager                 |  lab.car.* (same method names)
   CarService (Android)                       |  TCP 127.0.0.1:47110 (stands in for Binder)
        |                                     |
   VHAL (AOSP DefaultVehicleHal)  <-->  lab7 MiniVhal + CanVehicleHardware (C++)
        |                                     |  CAN frames (virtual-ecu bus)
   vehicle networks                     lab4 C++ cruise ECU  <->  virtual-ecu C car model
```
