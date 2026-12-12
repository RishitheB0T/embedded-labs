#!/usr/bin/env python3
"""check_rules.py - run clang-tidy on the bad and the good file, and name the
automotive rule behind every finding.

    python3 lab6_rules/check_rules.py build/debug

Passes (exit 0) when the bad file breaks every rule listed below and the good
file breaks none. Needs clang-tidy and a build folder with
compile_commands.json (every preset writes one).
"""
import pathlib
import re
import shutil
import subprocess
import sys

# clang-tidy check -> (rule it approximates, plain explanation)
RULES = {
    "cppcoreguidelines-no-malloc": ("AUTOSAR A18-5-1", "no malloc, calloc, realloc or free"),
    "cppcoreguidelines-owning-memory": ("AUTOSAR A18-5-2, A20-8-2", "no naked new/delete: let a smart pointer or container own memory"),
    "cppcoreguidelines-pro-type-cstyle-cast": ("AUTOSAR A5-2-2", "no C-style casts like (double*)p"),
    "cppcoreguidelines-explicit-virtual-functions": ("AUTOSAR A10-3-1", "say override on every overriding function"),
    "bugprone-switch-missing-default-case": ("AUTOSAR M6-4-6", "every switch ends with a default branch"),
    "cppcoreguidelines-avoid-goto": ("AUTOSAR A6-6-1", "no goto"),
    "cppcoreguidelines-narrowing-conversions": ("AUTOSAR M5-0-6, A4-7-1", "no silent conversion that can lose data"),
    "google-runtime-int": ("AUTOSAR A3-9-1", "use fixed-width types such as std::int64_t, not long"),
    "cppcoreguidelines-special-member-functions": ("Rule of five / zero", "a class with a destructor must also define or delete its copy and move functions"),
    "google-explicit-constructor": ("C++ Core Guidelines C.46", "make one-argument constructors explicit"),
    "cppcoreguidelines-avoid-magic-numbers": ("Named constants", "give numbers like 4 and 8 a name"),
    "readability-braces-around-statements": ("MISRA-style bodies", "always put braces around if and loop bodies"),
}
NOT_CAUGHT = [
    ("AUTOSAR A7-2-3", "enum GearPos { PARK, ... } should be an enum class; clang-tidy 18 has no check for it"),
]

FINDING = re.compile(r"^(?P<file>[^:]+):(?P<line>\d+):(?P<col>\d+): warning: (?P<msg>.*) \[(?P<checks>[^\]]+)\]$")


def run_tidy(build: pathlib.Path, source: pathlib.Path):
    tidy = shutil.which("clang-tidy") or shutil.which("clang-tidy-18")
    if not tidy:
        sys.exit("clang-tidy not found: sudo apt install clang-tidy")
    cfg = source.parent / ".clang-tidy"
    proc = subprocess.run([tidy, f"--config-file={cfg}", "-p", str(build), str(source)],
                          capture_output=True, text=True)
    found = []
    for line in proc.stdout.splitlines():
        m = FINDING.match(line)
        if m and pathlib.Path(m["file"]).name.startswith("speed_filter"):
            for check in m["checks"].split(","):
                found.append((int(m["line"]), check.strip(), m["msg"]))
    return sorted(set(found))


def main() -> int:
    build = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "build/debug").resolve()
    here = pathlib.Path(__file__).resolve().parent
    bad = run_tidy(build, here / "speed_filter_bad.cpp")
    good = run_tidy(build, here / "speed_filter_good.cpp")

    print("speed_filter_bad.cpp")
    print(f"  {'line':>4}  {'rule':<26} check")
    for line, check, msg in bad:
        rule = RULES.get(check, ("(not mapped)", ""))[0]
        print(f"  {line:>4}  {rule:<26} {check}: {msg}")
    seen = {check for _, check, _ in bad}
    missing = [c for c in RULES if c not in seen]
    print(f"\n  {len(bad)} findings, {len(seen)} different rules broken")
    for rule, note in NOT_CAUGHT:
        print(f"  not caught by clang-tidy: {rule}: {note}")

    print("\nspeed_filter_good.cpp")
    for line, check, msg in good:
        print(f"  {line:>4}  {check}: {msg}")
    print(f"  {len(good)} findings")

    ok = not missing and not good
    if missing:
        print("\nExpected but not found in the bad file:", ", ".join(missing))
    print("\nRESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
