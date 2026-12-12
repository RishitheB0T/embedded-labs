#!/usr/bin/env python3
"""
trace_matrix.py - the traceability matrix: requirement -> tests -> verdicts.

Plain idea: an auditor (or your team lead) asks two questions:
  1. "Is every requirement tested, at every level it should be, and passing?"
  2. "Does every test belong to a requirement?"
This script answers both from files you already have: the requirements YAML
and the JUnit XML reports that pytest writes (each test carries its
requirement IDs, put there by conftest.py).

ASPICE (the process scorecard carmakers use) calls this bidirectional
traceability. Tools like Polarion, codebeamer or IBM DOORS do it at scale.

    python3 lab2_requirements/trace_matrix.py results/junit/*.xml
    python3 lab2_requirements/trace_matrix.py --gate results/junit/*.xml   # exit 1 on gaps (CI)

Writes results/trace/traceability.{html,md,json}.
"""
import argparse
import html
import json
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

LAB = Path(__file__).resolve().parent.parent
LEVEL_OF = {"unit": "unit", "mil-sil": "sil", "sil": "sil", "hil": "hil"}


def read_results(paths):
    """Every <testcase> of every JUnit file -> dict(name, level, reqs, verdict, file)."""
    tests = []
    for path in paths:
        root = ET.parse(path).getroot()
        for tc in root.iter("testcase"):
            props = {p.get("name"): p.get("value") for p in tc.iter("property")}
            if tc.find("failure") is not None or tc.find("error") is not None:
                verdict = "fail"
            elif tc.find("skipped") is not None:
                verdict = "skip"
            else:
                verdict = "pass"
            tests.append({"name": tc.get("name"), "suite": tc.get("classname", ""),
                          "level": LEVEL_OF.get(props.get("level", ""), props.get("level", "?")),
                          "reqs": props.get("requirements", "").split(), "verdict": verdict,
                          "report": Path(path).name})
    return tests


def build(requirements, tests):
    rows = []
    for req in requirements:
        mine = [t for t in tests if req["id"] in t["reqs"]]
        levels = {}
        for lvl in req["verify_at"]:
            at = [t for t in mine if t["level"] == lvl]
            levels[lvl] = ("fail" if any(t["verdict"] == "fail" for t in at) else
                           "pass" if any(t["verdict"] == "pass" for t in at) else "missing")
        if any(v == "fail" for v in levels.values()):
            status = "failing"
        elif all(v == "pass" for v in levels.values()):
            status = "covered"
        elif any(v == "pass" for v in levels.values()):
            status = "partly covered"
        else:
            status = "not tested"
        rows.append({"id": req["id"], "title": req["title"], "safety": req.get("safety", False),
                     "levels": levels, "status": status, "tests": mine})
    orphans = [t for t in tests if not t["reqs"]]
    return rows, orphans


def write_markdown(rows, orphans, out):
    lines = ["# Traceability matrix", "", "| Requirement | Title | Unit | SIL | HIL | Status | Tests |",
             "|---|---|---|---|---|---|---|"]
    for r in rows:
        cell = lambda lvl: r["levels"].get(lvl, "-")
        lines.append(f"| {r['id']} | {r['title']} | {cell('unit')} | {cell('sil')} | {cell('hil')} | "
                     f"{r['status']} | {len(r['tests'])} |")
    lines += ["", f"Tests without a requirement: {len(orphans)}"]
    lines += [f"- {t['suite']}::{t['name']}" for t in orphans]
    out.write_text("\n".join(lines) + "\n")


def write_html(rows, orphans, out):
    colour = {"pass": "#0a7a46", "fail": "#c4213a", "missing": "#b26b00", "-": "#8a939c"}
    def cell(r, lvl):
        v = r["levels"].get(lvl, "-")
        return f'<td style="color:{colour[v]};font-weight:600">{v}</td>'
    body = []
    for r in rows:
        tests = "<br>".join(html.escape(f"{t['name']} ({t['level']}, {t['verdict']})") for t in r["tests"])
        body.append(f"<tr><td><b>{r['id']}</b>{' (safety)' if r['safety'] else ''}</td><td>{html.escape(r['title'])}</td>"
                    f"{cell(r, 'unit')}{cell(r, 'sil')}{cell(r, 'hil')}<td>{r['status']}</td>"
                    f"<td style='font-size:13px'>{tests or '-'}</td></tr>")
    orphan_list = "".join(f"<li>{html.escape(t['suite'] + '::' + t['name'])}</li>" for t in orphans)
    out.write_text(f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Traceability matrix</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;margin:24px}}table{{border-collapse:collapse}}
td,th{{border-bottom:1px solid #ddd;padding:6px 10px;text-align:left;vertical-align:top}}</style></head><body>
<h1>Traceability matrix</h1><table><tr><th>Requirement</th><th>Title</th><th>Unit</th><th>SIL</th><th>HIL</th>
<th>Status</th><th>Tests</th></tr>{''.join(body)}</table>
<h2>Tests without a requirement ({len(orphans)})</h2><ul>{orphan_list}</ul></body></html>
""")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("reports", nargs="+", help="JUnit XML files")
    ap.add_argument("--requirements", default=str(LAB / "requirements" / "cruise_requirements.yaml"))
    ap.add_argument("--out", default=str(Path(os.environ.get("RESULTS_DIR", LAB / "results")) / "trace"))
    ap.add_argument("--gate", action="store_true", help="exit 1 unless every requirement is covered")
    args = ap.parse_args()

    requirements = yaml.safe_load(Path(args.requirements).read_text())
    tests = read_results(args.reports)
    rows, orphans = build(requirements, tests)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    write_markdown(rows, orphans, out / "traceability.md")
    write_html(rows, orphans, out / "traceability.html")
    (out / "traceability.json").write_text(json.dumps(
        {"requirements": [{k: v for k, v in r.items() if k != "tests"} | {"tests": [t["name"] for t in r["tests"]]}
                          for r in rows], "orphans": [t["name"] for t in orphans],
         "tests": len(tests)}, indent=1))

    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print(f"{len(requirements)} requirements, {len(tests)} test results from {len(args.reports)} report(s)")
    for r in rows:
        lv = "  ".join(f"{k}:{v}" for k, v in r["levels"].items())
        print(f"  {r['id']}  {r['status']:15s} {lv}")
    print("summary: " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items())) +
          f"; {len(orphans)} tests without a requirement")
    print(f"matrix written to {out}/traceability.html")
    if args.gate and any(r["status"] != "covered" for r in rows):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
