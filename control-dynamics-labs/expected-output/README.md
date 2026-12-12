# expected-output: what a correct run produces

Saved from `make check` on 2026-12-11 (Ubuntu 24.04, Python 3.13, numpy 2.5.5,
scipy 1.18.1, matplotlib 3.11.2, FMPy 0.3.32, GNU Octave 8.4.0,
arm-none-eabi-gcc 13.2.1, QEMU 8.2.2). Result: 130 of 130 checks passed.

- `logs/`: the full printout of every lab (`lab1.log` ... `lab7.log`,
  `octave.log`) and the summary (`make-check.log`). Your numbers should match
  to the digits shown; tiny last-digit differences can come from other
  numpy/scipy versions.
- `plots/`: every PNG the labs draw.
- `artifacts/`: the two FMUs from Lab 7, the WLTC run log from Lab 5
  (`lab5_wltc_log.csv`), the linker map of the Lab 6 PIL firmware, and the
  Cortex-M3 disassembly of the generated float and fixed-point controllers.
