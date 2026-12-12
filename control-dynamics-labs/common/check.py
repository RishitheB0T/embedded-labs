"""
check.py - a tiny test helper, so every lab ends with PASS/FAIL lines.

Java bridge: this is a mini JUnit. near() is assertEquals(expected, actual,
delta), true() is assertTrue(). The difference: a failed check does not stop
the lab, it is counted, and finish() returns the exit code (0 = all passed)
that `make check` and CI pipelines look at.
"""
import os
import sys


class Checker:
    def __init__(self, lab):
        self.lab = lab
        self.passed = 0
        self.failed = 0

    def _report(self, ok, text):
        if ok:
            self.passed += 1
        else:
            self.failed += 1
        print(f"[{self.lab}] {'PASS' if ok else 'FAIL'}  {text}")

    def near(self, name, value, expected, tol, unit=""):
        ok = abs(value - expected) <= tol
        self._report(ok, f"{name}: {value:.4g}{unit} (expected {expected:.4g} +/- {tol:.2g}{unit})")
        return ok

    def less(self, name, value, limit, unit=""):
        ok = value < limit
        self._report(ok, f"{name}: {value:.4g}{unit} (limit < {limit:.4g}{unit})")
        return ok

    def more(self, name, value, limit, unit=""):
        ok = value > limit
        self._report(ok, f"{name}: {value:.4g}{unit} (limit > {limit:.4g}{unit})")
        return ok

    def true(self, name, cond, detail=""):
        self._report(bool(cond), f"{name}{': ' + detail if detail else ''}")
        return bool(cond)

    def finish(self):
        total = self.passed + self.failed
        print(f"[{self.lab}] {self.passed} of {total} checks passed")
        return 0 if self.failed == 0 else 1


def out_dir():
    """Where labs save plots and CSV files: ./out next to the labs (override with LABS_OUT)."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.environ.get("LABS_OUT", os.path.join(here, "out"))
    os.makedirs(path, exist_ok=True)
    return path


def heading(text):
    print()
    print(text)
    print("-" * len(text))
    sys.stdout.flush()
