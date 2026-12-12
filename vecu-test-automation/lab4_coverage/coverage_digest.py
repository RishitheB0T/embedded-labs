#!/usr/bin/env python3
"""
coverage_digest.py - boil the per-level gcovr JSON files down to a small table.

    python3 lab4_coverage/coverage_digest.py results/coverage

Prints line and branch coverage per file and per level, and writes
files.json (per-file numbers + per-line counts of cruise_control.c) for the
module page's coverage viewer.
"""
import json
import sys
from pathlib import Path

LEVELS = ("unit", "ctest", "system")


def load(path):
    return json.loads(Path(path).read_text())["files"]


def count(lines):
    hit = sum(1 for ln in lines if ln.get("count", 0) > 0)
    branches = [b for ln in lines for b in ln.get("branches", [])]
    bhit = sum(1 for b in branches if b.get("count", 0) > 0)
    return len(lines), hit, len(branches), bhit


def main(out):
    out = Path(out)
    per_level = {lvl: {f["file"]: f for f in load(out / f"{lvl}.gcovr.json")} for lvl in LEVELS}
    files = sorted(set().union(*[set(v) for v in per_level.values()]))
    table, merged_lines = {}, {}
    for name in files:
        table[name] = {}
        merged = {}
        for lvl in LEVELS:
            f = per_level[lvl].get(name)
            if not f:
                continue
            n, hit, nb, bhit = count(f["lines"])
            table[name][lvl] = {"lines": n, "lines_hit": hit, "branches": nb, "branches_hit": bhit}
            for ln in f["lines"]:
                m = merged.setdefault(ln["line_number"], {"count": 0, "levels": {}, "branches": {}})
                m["count"] += ln.get("count", 0)
                m["levels"][lvl] = ln.get("count", 0)
                for i, b in enumerate(ln.get("branches", [])):
                    m["branches"][i] = m["branches"].get(i, 0) + b.get("count", 0)
        merged_lines[name] = merged
        n = len(merged)
        hit = sum(1 for m in merged.values() if m["count"] > 0)
        nb = sum(len(m["branches"]) for m in merged.values())
        bhit = sum(1 for m in merged.values() for c in m["branches"].values() if c > 0)
        table[name]["all"] = {"lines": n, "lines_hit": hit, "branches": nb, "branches_hit": bhit}

    def pct(a, b):
        return f"{100.0 * a / b:5.1f}" if b else "  -  "

    print(f"{'file':34s} " + " ".join(f"{lvl:>15s}" for lvl in LEVELS + ('all',)))
    for name in files:
        cells = []
        for lvl in LEVELS + ("all",):
            c = table[name].get(lvl)
            cells.append(f"{pct(c['lines_hit'], c['lines'])}% {pct(c['branches_hit'], c['branches'])}%"
                         if c else f"{'':>15s}")
        print(f"{name:34s} " + " ".join(f"{c:>15s}" for c in cells))
    print("(each cell: line % then branch %)")

    cruise = "ecu/app/cruise_control.c"
    digest = {"files": table,
              "cruise_lines": {str(k): {"levels": v["levels"], "branches": list(v["branches"].values())}
                               for k, v in sorted(merged_lines.get(cruise, {}).items())}}
    (out / "files.json").write_text(json.dumps(digest, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "results/coverage")
