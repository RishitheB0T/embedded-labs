"""
Lab 2 - requirement-based tests of the cruise-control software component.

Every test names the requirement it proves (@pytest.mark.req) and uses one of
the classic ways to choose test inputs (ISO 26262-6 Table 8 lists them):

  * requirement analysis   one test per "shall" sentence
  * equivalence classes    one value from each group that behaves the same
  * boundary values        values just below, on and just above every limit
  * decision table         every engage condition switched off one at a time
  * state transitions      every arrow of the OFF / ACTIVE / FAULT diagram
  * fault injection        feed broken inputs on purpose

The code under test is virtual-ecu's real cruise_control.c, called through
ctypes (see vecutest/sil.py). Fixtures `cruise` and `lib` come from conftest.py.

Java bridge: @pytest.mark.parametrize is JUnit 5's @ParameterizedTest with
@CsvSource; pytest.approx is assertEquals(expected, actual, delta).
"""
import pytest

from vecutest.sil import (ACTIVE, FAULT, FLAG_E2E, FLAG_IMPLAUS, FLAG_TIMEOUT, GEAR_D, GEAR_N,
                          GEAR_P, GEAR_R, OFF, closed_loop, inputs)

pytestmark = pytest.mark.level("unit")


def engaged(cruise, speed=50.0, set_speed=80.0):
    """Helper: a controller that is already ACTIVE (precondition of many tests)."""
    out = cruise.step(inputs(speed=speed, set_speed=set_speed))
    assert out.state == ACTIVE, "precondition: cruise should engage"
    return out


# ---------------------------------------------------------------- engage
@pytest.mark.req("REQ-CC-001")
def test_engages_when_every_condition_is_met(cruise):
    out = cruise.step(inputs(speed=50.0, set_speed=80.0))
    assert out.state == ACTIVE
    assert out.throttle_pct > 0.0          # below set speed: it must push


# Decision table: start from "all conditions true" and switch exactly ONE off.
# Together with the test above this is also the minimum MC/DC set for the
# engage decision (n conditions -> n + 1 tests), see Lab 4.
ONE_CONDITION_OFF = {
    "switch off": dict(cruise_switch_on=False),
    "brake pressed": dict(brake_pedal=True),
    "ignition off": dict(ignition_on=False),
    "gear N": dict(gear=GEAR_N),
    "body status missing": dict(body_valid=False),
    "speed invalid": dict(speed_valid=False),
}


@pytest.mark.req("REQ-CC-002")
@pytest.mark.parametrize("case", list(ONE_CONDITION_OFF), ids=list(ONE_CONDITION_OFF))
def test_never_engages_with_one_condition_missing(cruise, case):
    for _ in range(50):                    # half a second of trying
        out = cruise.step(inputs(**ONE_CONDITION_OFF[case]))
        assert out.state != ACTIVE
        assert out.throttle_pct == 0.0


# ---------------------------------------------------------------- set speed
# Equivalence classes: too low | allowed | too high. Boundaries: 30 and 150.
@pytest.mark.req("REQ-CC-003")
@pytest.mark.parametrize("requested, used", [
    (-5.0, 30.0), (0.0, 30.0),                       # class "too low"
    (29.99, 30.0), (30.0, 30.0), (30.01, 30.01),     # lower boundary
    (80.0, 80.0),                                    # class "allowed"
    (149.99, 149.99), (150.0, 150.0), (150.01, 150.0),  # upper boundary
    (400.0, 150.0),                                  # class "too high"
])
def test_set_speed_is_limited(cruise, requested, used):
    out = cruise.step(inputs(set_speed=requested))
    assert out.set_speed_kph == pytest.approx(used, abs=1e-9)


# ---------------------------------------------------------------- brake, latch
@pytest.mark.req("REQ-CC-005")
def test_brake_cancels_in_the_same_cycle(cruise):
    engaged(cruise)
    out = cruise.step(inputs(brake_pedal=True))
    assert out.state == OFF
    assert out.throttle_pct == 0.0


@pytest.mark.req("REQ-CC-006")
def test_no_reengage_until_switch_off_and_on(cruise):
    engaged(cruise)
    cruise.step(inputs(brake_pedal=True))                   # cancel
    for _ in range(100):                                    # 1 s: pedal released, switch still on
        assert cruise.step(inputs()).state == OFF
    cruise.step(inputs(cruise_switch_on=False))             # driver switches off ...
    assert cruise.step(inputs()).state == ACTIVE            # ... and on again


# ---------------------------------------------------------------- leaving drive
@pytest.mark.req("REQ-CC-007")
@pytest.mark.parametrize("change", [dict(gear=GEAR_N), dict(gear=GEAR_R), dict(gear=GEAR_P),
                                    dict(ignition_on=False)],
                         ids=["gear N", "gear R", "gear P", "ignition off"])
def test_leaving_drive_switches_off(cruise, change):
    engaged(cruise)
    out = cruise.step(inputs(**change))
    assert out.state == OFF and out.throttle_pct == 0.0


@pytest.mark.req("REQ-CC-008")
def test_missing_body_status_switches_off(cruise):
    engaged(cruise)
    assert cruise.step(inputs(body_valid=False)).state == OFF


# ---------------------------------------------------------------- faults
@pytest.mark.req("REQ-CC-009")
def test_speed_timeout_gives_fault_and_releases_actuators(cruise):
    engaged(cruise)
    out = cruise.step(inputs(speed_valid=False, speed_fault_flags=FLAG_TIMEOUT))
    assert out.state == FAULT
    assert out.fault_flags & FLAG_TIMEOUT
    assert out.throttle_pct == 0.0 and out.brake_pct == 0.0


@pytest.mark.req("REQ-CC-010")
def test_e2e_error_gives_fault_flag_0x02(cruise):
    # Counting 3 bad frames happens in the Com layer (com.c), which is not
    # part of this unit. Here we check the SWC's reaction to the flag; Lab 3
    # checks the counting on the bus. Which level can prove what is a design
    # decision every test plan has to make.
    engaged(cruise)
    out = cruise.step(inputs(speed_valid=False, speed_fault_flags=FLAG_E2E))
    assert out.state == FAULT and out.fault_flags == FLAG_E2E


# Boundary value analysis on "more than 3 km/h per cycle": 3.0 itself is allowed.
@pytest.mark.req("REQ-CC-011")
@pytest.mark.parametrize("next_speed, expect_fault", [
    (52.99, False), (53.00, False), (53.01, True),     # going up
    (47.01, False), (47.00, False), (46.99, True),     # going down
    (110.0, True),                                     # a sensor spike
])
def test_speed_jump_boundary(cruise, next_speed, expect_fault):
    engaged(cruise, speed=50.0)
    out = cruise.step(inputs(speed=next_speed))
    assert (out.state == FAULT) is expect_fault
    if expect_fault:
        assert out.fault_flags & FLAG_IMPLAUS


# State transitions out of FAULT: only "switch off AND healthy" leads to OFF.
@pytest.mark.req("REQ-CC-012")
def test_fault_is_left_only_with_switch_off_and_healthy_signal(cruise):
    engaged(cruise)
    cruise.step(inputs(speed_valid=False, speed_fault_flags=FLAG_TIMEOUT))
    assert cruise.step(inputs()).state == FAULT                         # healthy, switch still on
    out = cruise.step(inputs(cruise_switch_on=False, speed_valid=False,
                             speed_fault_flags=FLAG_TIMEOUT))
    assert out.state == FAULT                                           # switch off, still broken
    out = cruise.step(inputs(cruise_switch_on=False))                   # switch off and healthy
    assert out.state == OFF and out.fault_flags == 0


# ---------------------------------------------------------------- closed loop (SIL level 1)
def events(*timeline):
    """Turn (time, changes) pairs into a stimulus function for closed_loop()."""
    table = {round(t / 0.01): change for t, change in timeline}
    return lambda t: table.get(round(t / 0.01), {})


@pytest.mark.level("sil")
@pytest.mark.req("REQ-CC-004")
def test_reaches_and_holds_set_speed(lib):
    rows = closed_loop(lib, events((0, dict(switch=True, set=80.0))), seconds=45, start_kph=30)
    peak = max(r["speed"] for r in rows)
    settled = [r["speed"] for r in rows if r["t"] >= 25.0]
    assert peak <= 80.0 + 1.5, f"overshoot to {peak:.2f} km/h"
    assert all(abs(v - 80.0) <= 1.0 for v in settled), f"not settled: {min(settled):.2f}..{max(settled):.2f}"


@pytest.mark.level("sil")
@pytest.mark.req("REQ-CC-013")
def test_holds_speed_on_a_6_percent_hill(lib):
    rows = closed_loop(lib, events((0, dict(switch=True, set=90.0)), (20, dict(grade=6.0))),
                       seconds=45, start_kph=90)
    hill = [r for r in rows if r["t"] >= 20.0]
    lowest = min(r["speed"] for r in hill)
    assert lowest >= 90.0 - 5.0, f"dropped to {lowest:.2f} km/h"
    assert all(abs(r["speed"] - 90.0) <= 1.0 for r in hill if r["t"] >= 40.0)


@pytest.mark.level("sil")
@pytest.mark.req("REQ-CC-014")
def test_slows_down_with_the_brake(lib):
    rows = closed_loop(lib, events((0, dict(switch=True, set=110.0)), (10, dict(set=60.0))),
                       seconds=45, start_kph=110)
    after = [r for r in rows if r["t"] >= 10.0]
    assert max(r["brake"] for r in after) > 0.0, "brake never used"
    assert all(abs(r["speed"] - 60.0) <= 1.0 for r in after if r["t"] >= 40.0)
