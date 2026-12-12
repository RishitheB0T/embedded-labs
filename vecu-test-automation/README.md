# vecu-test-automation: testing a virtual ECU like a validation team

**One idea:** a test you can run on every change, automatically, is worth ten
tests someone runs by hand once. This module builds that machine around your
`virtual-ecu` cruise-control ECU: requirements, tests at several levels,
coverage, static analysis and a CI pipeline, the same chain that virtual ECU
testing runs at scale in industry.

Your `virtual-ecu` folder is only read, never changed. Keep both folders side by side:

```
work/
  virtual-ecu/               the ECU, plant model and CAN bus (Week 6 project)
  vecu-test-automation/    this module
```

## Start (Ubuntu or your Ubuntu VM)

```bash
sudo apt install build-essential cmake cppcheck lcov python3-venv
cd vecu-test-automation
make venv build sil-lib     # once: Python tools, ECU programs, SIL library
make check                  # every lab, about 2 minutes
```

No `vcan0`? Nothing to do: the tests fall back to virtual-ecu's UDP bus
automatically. With `vcan0` up (`../virtual-ecu/scripts/setup_vcan.sh`) the same
tests use python-can's SocketCAN driver instead.

## The ladder in one picture (memory hook: "Model, Software, Processor, Hardware")

Each rung swaps one fake part for a real one. Higher rungs are more real, slower and dearer.

| Rung | What is real | Here |
|---|---|---|
| MIL, model in the loop | only the design | `vecutest/mil.py`, a Python model of the controller |
| SIL, software in the loop | the C code, on a PC | `vecutest/sil.py` calls the real `cruise_step()` through ctypes |
| vECU (level 1 to 2) | the ECU program, its scheduler, its CAN messages | `vecutest/bench.py` starts plant, ECU and rest-bus on the bus |
| PIL, processor in the loop | the real chip's instruction set | Lab 6 of the control module (QEMU Cortex-M3) |
| HIL, hardware in the loop | the real ECU box, wired to a real-time simulator | concept below |

## The labs

| Lab | You learn | Command | Result on 12 Dec 2026 |
|---|---|---|---|
| 1 Ladder | back-to-back test: model and code get the same inputs, outputs compared per signal | `make lab1` | model and code agree to 7e-15; a "retuned in C only" copy is caught in the first cycle; one requirement passes on MIL (0.01 s), SIL (0.04 s) and the vECU on the bus (8 s) |
| 2 Requirements | 19 "shall" sentences with IDs; tests chosen by equivalence classes, boundary values, a decision table, state transitions and fault injection; the traceability matrix | `make lab2`, `make trace` | 37 of 37 pass; the matrix shows 16 requirements covered, and the honest gaps: the HIL-level ones |
| 3 Scenarios | tests as YAML stories run by one engine; python-can + cantools with the DBC; CANoe-style `.asc` traces; bus contract (checksums, counters, cycle times) | `make lab3` | 10 scenarios + 3 contract tests, 13 of 13 pass in 41 s at 5x speed |
| 4 Coverage | line, branch, function coverage per test level with gcov/lcov/gcovr; a coverage gate; mutation testing | `make lab4` | all levels: 90.1 % lines, 72.5 % branches (gate 85/70 passes). Mutation score 50 % with Lab 2 alone, 100 % after two new tests |
| 5 Static analysis | cppcheck (gate: zero findings) and its MISRA C:2012 add-on (gate: no growth beyond the baseline) | `make lab5` | cppcheck 0 findings; MISRA 203, top rules explained in `lab5_static/misra_rules_plain.md` |
| 6 CI | the whole chain as a Jenkins pipeline and as GitLab CI | `Jenkinsfile`, `.gitlab-ci.yml` | written for this module, **not yet run on a Jenkins or GitLab server** (see below) |

Real outputs of the 12 December run are in `results/`.

### Lab 1 in plain words
A back-to-back test is like checking a new, fast `HashMap` against a simple
reference one: same calls, compare answers. ISO 26262 lists it for checking
code against its model. Why a tolerance, even for the same maths? Because
`a*b/c` and `a*(b/c)` can differ in the 15th digit.

### Lab 2 in plain words
pytest is JUnit with less typing: a fixture is `@BeforeEach` (pytest injects it
by name), `@pytest.mark.parametrize` is `@ParameterizedTest`. Every test carries
`@pytest.mark.req("REQ-CC-005")`; `conftest.py` copies that ID into the JUnit
XML, and `trace_matrix.py` turns the XML into the matrix an assessor asks for
(ASPICE calls it bidirectional traceability).

### Lab 3 in plain words
python-can is JDBC for CAN: one API, many drivers. `vecutest/vecu_udp_bus.py`
is one more driver (registered as `vecu_udp`), so `can.Bus(interface="vecu_udp")`
and even `python -m can.viewer -i vecu_udp -c vecu` work. cantools is the ORM:
the DBC is the schema, signals have names. Watch out: YAML reads `OFF` as
`false`, so write `"OFF"` in quotes (the engine now tells you).

### Lab 4 in plain words
Coverage says which lines ran, not whether a test would notice a bug there.
So `mutation_run.py` plants six small bugs, one at a time, and counts how many
the tests catch. Three survived Lab 2. The fix started with the requirements
(REQ-CC-018 bumpless engage, REQ-CC-019 no windup), then two tests in
`lab4_coverage/test_gap_closers.py`. For MC/DC (modified condition/decision
coverage, needed at ASIL D) gcc 14 can count it: build with
`CC=gcc-14 bash scripts/build_sil_lib.sh ../virtual-ecu build/sil-mcdc --coverage -fcondition-coverage`,
run Lab 2, then `gcov-14 --conditions`. The decision table in Lab 2 (all
true, then each condition false once) is exactly the n+1 MC/DC set.

### Lab 6: running the pipelines yourself
* Jenkins: needs the Pipeline, JUnit, Warnings Next Generation, Coverage and
  HTML Publisher plugins and an agent with the apt packages above. Create a
  Pipeline job "from SCM" pointing at this repository; set `VECU_REPO`.
* GitLab: push this folder as a project, set the CI/CD variable `VECU_REPO`;
  test results show in the merge request, coverage in the job.

## HIL, the concept (no rig needed to understand it)

On a HIL bench the **real ECU box** is wired to a **real-time simulator**
(dSPACE SCALEXIO, NI PXI, Vector VT System). The simulator runs the plant
model every millisecond, makes the electrical signals the ECU's pins expect
(sensor voltages, wheel-speed pulses), plays the rest-bus on CAN, switches the
power lines (KL30 battery, KL15 ignition) and has a **fault insertion unit**
that can open a wire or short it to ground. Test tools such as ECU-TEST,
AutomationDesk or CANoe drive it, often through the ASAM XIL standard API,
so one test script can run on several vendors' rigs.

What changes compared with SIL: time is real (no 5x speed-up), benches are
few and expensive, so HIL runs the nightly or release tests, while SIL runs on
every commit. Tests that need HIL: timing and jitter (REQ-CC-015), start-up
after power-on (REQ-CC-017), real wiring faults (REQ-CC-009). Our scenario
`scn06` imitates the cut wire by freezing the plant process; a HIL rig would
open the real line. That is why the traceability matrix still shows those
three requirements as missing at HIL level: that gap is real and expected.

## What is where

```
vecutest/        the toolkit: UDP python-can driver, DBC helpers, SIL bench, scenario engine, ctypes SIL, MIL model
requirements/    cruise_requirements.yaml (19 requirements)
lab1_xil/ ... lab5_static/   one folder per lab
scripts/         build_sil_lib.sh (SIL library), make_mutant.py (planted bugs)
Jenkinsfile, .gitlab-ci.yml  the pipelines
results/         real outputs: junit/, trace/, coverage/ (open coverage/html/index.html), static/, lab1/, lab4/
```
