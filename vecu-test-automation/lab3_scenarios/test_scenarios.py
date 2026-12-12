"""
Lab 3 - scenario-driven SIL tests: every YAML file in scenarios/ is one test.

Plain idea: the test LOGIC lives in one engine (vecutest/scenario.py); the
test CASES are data files a reviewer can read like a story. Adding a test is
adding a file, no Python needed. This is how large teams run thousands of
scenarios in parallel, which only works when tests are data, not hand-made
code.

Each scenario gets a fresh bench (plant + ECU + rest-bus) and leaves a
CANoe-style .asc trace of the whole bus in results/traces/.

Run one:   pytest lab3_scenarios -k scn06 -s     (-s shows the step log)
"""
from pathlib import Path

import pytest

from vecutest import scenario
from vecutest.bench import SilBench

FILES = sorted((Path(__file__).parent / "scenarios").glob("*.yaml"))


def _param(path):
    scn = scenario.load(path)
    # Requirement IDs come from the YAML; conftest.py copies them into the JUnit XML.
    return pytest.param(scn, id=path.stem, marks=[pytest.mark.req(*scn["requirements"])])


@pytest.mark.level("sil")
@pytest.mark.parametrize("scn", [_param(p) for p in FILES])
def test_scenario(scn, request):
    setup = scn["setup"]
    name = request.node.name.replace("[", "_").replace("]", "")
    with SilBench(name, restbus=setup.get("restbus", True),
                  restbus_args=setup.get("restbus_args", [])) as bench:
        request.node.user_properties.append(("trace", str(bench.trace_path)))
        scenario.run(bench, scn, log=print)
