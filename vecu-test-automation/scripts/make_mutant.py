#!/usr/bin/env python3
"""
make_mutant.py - plant ONE small bug in a copy of the cruise-control code.

Plain idea: to find out whether your tests would notice a bug, put a bug in on
purpose and run them. If a test fails, the bug (the "mutant") is "killed":
good. If every test still passes, the mutant "survived": your tests have a
blind spot there. This is called mutation testing.

The real virtual-ecu files are never touched: ecu/app is copied into
build/mutants/<name>/ and the change is made in the copy.

    python3 scripts/make_mutant.py <virtual-ecu dir> <build dir> <name>   -> prints the folder
    python3 scripts/make_mutant.py --list
"""
import shutil
import sys
from pathlib import Path

# name: (file, exact original text, replacement, what it means)
MUTANTS = {
    "ramp": ("cruise_control.h", "#define CRUISE_RAMP_KPH_PER_S      6.0",
             "#define CRUISE_RAMP_KPH_PER_S      7.0",
             "someone retuned the ramp in C but not in the model"),
    "no-latch": ("cruise_control.c", "cc->state = CRUISE_OFF; cc->cancel_latch = true;",
                 "cc->state = CRUISE_OFF; cc->cancel_latch = false;",
                 "brake cancel no longer blocks re-engaging"),
    "jump-ge": ("cruise_control.c", "fabs(in->speed_kph - cc->prev_speed_kph) > CRUISE_MAX_JUMP_KPH",
                "fabs(in->speed_kph - cc->prev_speed_kph) >= CRUISE_MAX_JUMP_KPH",
                "plausibility limit: > became >= (off by one at the boundary)"),
    "gear": ("cruise_control.c", "in->gear == GEAR_D", "in->gear != GEAR_P",
             "engages in any gear except P"),
    "no-reset": ("cruise_control.c", "pid_reset(&cc->pid, 0.0);",
                 "/* pid_reset removed */",
                 "controller memory is not cleared when cruise engages"),
    "no-antiwindup": ("pid.c", "if (!pushing_high && !pushing_low) pid->integral = candidate;",
                      "pid->integral = candidate;",
                      "integral keeps growing while the output is saturated"),
}


def make(vecu_dir, build_dir, name):
    fname, old, new, _ = MUTANTS[name]
    src = Path(vecu_dir) / "ecu" / "app"
    dst = Path(build_dir) / "mutants" / name / "app"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    target = dst / fname
    text = target.read_text()
    if text.count(old) != 1:
        raise SystemExit(f"mutant {name}: expected text found {text.count(old)} times in {fname}")
    target.write_text(text.replace(old, new))
    return dst


if __name__ == "__main__":
    if sys.argv[1:] == ["--list"]:
        for n, (f, _, _, why) in MUTANTS.items():
            print(f"{n:14s} {f:17s} {why}")
        sys.exit(0)
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    print(make(*sys.argv[1:]))
