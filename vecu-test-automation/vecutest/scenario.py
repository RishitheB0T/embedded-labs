"""
scenario.py - run a test scenario written as data (YAML) on a bench.

Plain idea: a scenario is a short story for the car, written as a list of
steps: "driver sets 80 km/h; within 1 s cruise is ACTIVE; wait 25 s; speed is
80 +/- 1". A test engineer (or a requirements person) can write and review
it without reading Python. One small engine (this file) plays every story.

Java bridge: like Cucumber/Gherkin feature files (Given/When/Then) played by
step definitions, or a JUnit @ParameterizedTest fed by a CSV file.

Step kinds (all times in simulated seconds):
    send:   {DRIVER_CMD: {CruiseSwitch: 1, DriverSetSpeed: 80}}   send one frame
    road:   {grade: 6.0, sensor_fault: SPIKES}                     ENV_CMD shortcut
    wait:   25                                                     let time pass
    expect: {signal: CRUISE_STATUS.CruiseState, equals: ACTIVE, within: 1.0}
    check:  {signal: VEHICLE_SPEED.VehicleSpeed, near: 80, tol: 1.0}
    hold:   {signal: VEHICLE_SPEED.VehicleSpeed, for: 20, min: 85}
    node:   {stop: restbus} | {start: restbus, args: [--gear, N]} | {freeze: plant} | {resume: plant}
    inject: {mode: bad_checksum | frozen_counter, for: 0.5}        broken VEHICLE_SPEED frames
    note:   any text for the log
A condition is one of: equals, near (+ tol), above, below, bits_set.
"""
import math
from pathlib import Path

import yaml


class ScenarioFailure(AssertionError):
    pass


def load(path):
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    for key in ("id", "title", "steps"):
        if key not in data:
            raise ValueError(f"{path}: scenario needs '{key}'")
    for i, step in enumerate(data["steps"], 1):
        (kind, arg), = step.items()
        if isinstance(arg, dict) and isinstance(arg.get("equals"), bool):
            # YAML 1.1 reads OFF, ON, YES, NO as true/false. Quote them: "OFF".
            raise ValueError(f"{path}: step {i} compares with {arg['equals']}; "
                             f"did you mean a state name? Write it in quotes, e.g. \"OFF\"")
    data.setdefault("requirements", [])
    data.setdefault("setup", {})
    data["file"] = Path(path).name
    return data


def _describe(cond):
    if "equals" in cond:
        return f"== {cond['equals']}"
    if "near" in cond:
        return f"== {cond['near']} +/- {cond.get('tol', 0.5)}"
    if "bits_set" in cond:
        return f"has bits 0x{int(cond['bits_set']):02X}"
    parts = []
    if "above" in cond:
        parts.append(f"> {cond['above']}")
    if "below" in cond:
        parts.append(f"< {cond['below']}")
    return " and ".join(parts)


def _holds(value, cond):
    """Does `value` satisfy the condition dict?"""
    if value is None:
        return False
    if "equals" in cond:
        want = cond["equals"]
        if isinstance(want, (int, float)) and isinstance(value, (int, float)):
            return math.isclose(value, want, abs_tol=1e-9)
        return str(value) == str(want)
    if "near" in cond:
        return abs(float(value) - float(cond["near"])) <= float(cond.get("tol", 0.5))
    if "bits_set" in cond:
        bits = int(cond["bits_set"])
        return (int(value) & bits) == bits
    ok = True
    if "above" in cond:
        ok &= float(value) > float(cond["above"])
    if "below" in cond:
        ok &= float(value) < float(cond["below"])
    return ok


def run(bench, scenario, log=print):
    """Play every step on the bench. Raises ScenarioFailure at the first
    failed expectation (later steps would make no sense after it)."""
    log(f"{scenario['id']}: {scenario['title']}  [{', '.join(scenario['requirements'])}]")
    for i, step in enumerate(scenario["steps"], 1):
        (kind, arg), = step.items()
        t = bench.now()
        prefix = f"  {i:2d}. t={t:7.2f}s {kind:6s}"
        if kind == "send":
            for name, signals in arg.items():
                bench.send(name, **(signals or {}))
                log(f"{prefix} {name} {signals}")
        elif kind == "road":
            bench.road(arg.get("grade", 0.0), arg.get("sensor_fault", "NONE"))
            log(f"{prefix} grade={arg.get('grade', 0.0)} % sensor_fault={arg.get('sensor_fault', 'NONE')}")
        elif kind == "wait":
            bench.wait(float(arg))
            log(f"{prefix} {arg} s")
        elif kind == "inject":
            n = bench.inject_speed_frames(arg["mode"], float(arg["for"]))
            log(f"{prefix} {n} VEHICLE_SPEED frames with {arg['mode']} over {arg['for']} s")
        elif kind == "note":
            log(f"{prefix} {arg}")
        elif kind == "node":
            for action in ("stop", "start", "freeze", "resume"):
                if action in arg:
                    name = arg[action]
                    if action == "start":
                        bench.start_node(name, *[str(a) for a in arg.get("args", [])])
                    else:
                        getattr(bench, {"stop": "stop_node", "freeze": "freeze", "resume": "resume"}[action])(name)
                    log(f"{prefix} {action} {name} {' '.join(map(str, arg.get('args', [])))}".rstrip())
        elif kind in ("expect", "check"):
            sig = arg["signal"]
            if kind == "expect":
                took = bench.wait_until(lambda: _holds(bench.value(sig), arg), within=float(arg["within"]))
                if took is None:
                    raise ScenarioFailure(f"step {i}: {sig} {_describe(arg)} not reached within "
                                          f"{arg['within']} s (last value {bench.value(sig)!r})")
                log(f"{prefix} {sig} {_describe(arg)}  ok after {took:.2f} s")
            else:
                value = bench.value(sig)
                if not _holds(value, arg):
                    raise ScenarioFailure(f"step {i}: {sig} = {value!r}, expected {_describe(arg)}")
                shown = f"{value:.2f}" if isinstance(value, float) else value
                log(f"{prefix} {sig} = {shown}  ok ({_describe(arg)})")
        elif kind == "hold":
            sig, span = arg["signal"], float(arg["for"])
            t_start = bench.now()
            bench.wait(span)
            values = [v for _, v in bench.samples(sig, t_start, t_start + span)]
            if not values:
                raise ScenarioFailure(f"step {i}: no {sig} frames during {span} s")
            lo, hi = min(values), max(values)
            if "min" in arg and lo < float(arg["min"]):
                raise ScenarioFailure(f"step {i}: {sig} fell to {lo:.2f} (min {arg['min']})")
            if "max" in arg and hi > float(arg["max"]):
                raise ScenarioFailure(f"step {i}: {sig} rose to {hi:.2f} (max {arg['max']})")
            log(f"{prefix} {sig} stayed in [{lo:.2f}, {hi:.2f}] for {span} s  ok")
        else:
            raise ValueError(f"step {i}: unknown step kind '{kind}'")
    log(f"  PASS {scenario['id']}")
