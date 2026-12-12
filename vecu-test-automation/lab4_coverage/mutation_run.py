#!/usr/bin/env python3
"""
mutation_run.py - test your tests: plant each bug, run the suites, count kills.

Plain idea: coverage tells you which lines your tests RAN. It does not tell you
whether they would NOTICE a bug on those lines. So we plant small bugs
("mutants", listed in scripts/make_mutant.py) one at a time into a copy of
the code and run the tests against each copy:
    killed   = at least one test failed: the tests notice this bug (good)
    survived = every test still passed: a blind spot to look at
mutation score = killed / all mutants.

    python3 lab4_coverage/mutation_run.py --label before lab2_requirements
    python3 lab4_coverage/mutation_run.py --label after  lab2_requirements lab4_coverage \
        "lab1_xil/test_ladder.py::test_model_and_code_agree"

Tools that do this for C/C++ at scale: Mull, Dextool; for Java: PIT (pitest).
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

LAB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LAB / "scripts"))
from make_mutant import MUTANTS, make  # noqa: E402


def failed_tests(junit):
    root = ET.parse(junit).getroot()
    return [tc.get("name") for tc in root.iter("testcase")
            if tc.find("failure") is not None or tc.find("error") is not None]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("suites", nargs="+", help="pytest paths or node ids")
    ap.add_argument("--label", default="run")
    args = ap.parse_args()

    vecu = os.environ.get("VECU_DIR", str(LAB.parent / "virtual-ecu"))
    build = LAB / "build"
    out_dir = Path(os.environ.get("RESULTS_DIR", LAB / "results")) / "lab4"
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for name, (fname, _, _, why) in MUTANTS.items():
        app = make(vecu, build, name)
        lib_dir = build / "mutants" / name / "sil"
        comp = subprocess.run(["bash", str(LAB / "scripts" / "build_sil_lib.sh"), vecu, str(lib_dir)],
                              env={**os.environ, "APP_DIR": str(app)}, capture_output=True, text=True)
        warnings = comp.stderr.count("warning:")
        with tempfile.TemporaryDirectory() as tmp:
            junit = Path(tmp) / "junit.xml"
            subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-x",
                            f"--junitxml={junit}", *args.suites],
                           env={**os.environ, "SIL_LIB": str(lib_dir / "libcruise_sil.so")},
                           cwd=LAB, capture_output=True, text=True)
            failed = failed_tests(junit)
        results.append({"mutant": name, "file": fname, "meaning": why, "killed": bool(failed),
                        "killed_by": failed[:1], "compiler_warnings": warnings})
        verdict = f"KILLED by {failed[0]}" if failed else "SURVIVED"
        note = f"  (gcc warned {warnings}x)" if warnings else ""
        print(f"  {name:14s} {verdict}{note}")
    killed = sum(r["killed"] for r in results)
    score = 100.0 * killed / len(results)
    print(f"mutation score [{args.label}]: {killed}/{len(results)} killed = {score:.0f} %")
    (out_dir / f"mutants-{args.label}.json").write_text(json.dumps(
        {"label": args.label, "suites": args.suites, "score_pct": score, "mutants": results}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
