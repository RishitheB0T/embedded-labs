#!/usr/bin/env python3
"""summarize.py - count cppcheck findings per rule and file, and apply a gate.

    python3 summarize.py results/static/misra.xml --title "MISRA findings" --max 120
Exit 1 if there are more findings than --max (the quality gate)."""
import argparse
import collections
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("xml")
ap.add_argument("--title", default="findings")
ap.add_argument("--max", type=int, default=0)
a = ap.parse_args()

errors = [e for e in ET.parse(a.xml).getroot().iter("error")
          if e.get("id") not in ("missingIncludeSystem", "checkersReport", "unmatchedSuppression")]
by_rule = collections.Counter(e.get("id") for e in errors)
by_file = collections.Counter(Path(loc.get("file")).name for e in errors for loc in e.iter("location"))
print(f"{a.title}: {len(errors)} (gate: at most {a.max})")
for rule, n in by_rule.most_common(12):
    print(f"  {n:4d}  {rule}")
if by_file:
    print("  by file: " + ", ".join(f"{f} {n}" for f, n in by_file.most_common(8)))
for e in errors[:3]:
    loc = e.find("location")
    where = f"{Path(loc.get('file')).name}:{loc.get('line')}" if loc is not None else "?"
    print(f"  e.g. {where}: [{e.get('id')}] {e.get('msg')}")
sys.exit(1 if len(errors) > a.max else 0)
