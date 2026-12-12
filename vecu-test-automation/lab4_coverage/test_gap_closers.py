"""
Lab 4 - tests written AFTER looking at coverage and mutation results.

Mutation testing (lab4_coverage/mutation_run.py) showed two planted bugs that
every Lab 2 test missed:
  * no-reset       the controller keeps old memory when cruise re-engages
  * no-antiwindup  the integral keeps growing while the output is maxed out
Both were "allowed" because no requirement asked for the behaviour. So the
fix starts with the requirements (REQ-CC-018, REQ-CC-019 were added), then
these tests. Run the mutants again and both die.

Coverage also showed one line no test ever ran: the guard in pid_update()
that replaces a zero or negative time step. test_pid_survives_zero_dt runs it.
"""
import pytest

from vecutest.sil import ACTIVE, inputs

pytestmark = pytest.mark.level("unit")


@pytest.mark.req("REQ-CC-018")
def test_reengage_starts_with_a_clean_controller(cruise):
    # 1. The car is stuck at 40 km/h (say, a steep hill) while the driver asks
    #    for 50: for 15 s the integral part of the PID fills up.
    for _ in range(1500):
        out = cruise.step(inputs(speed=40.0, set_speed=50.0))
    assert out.state == ACTIVE
    # 2. Driver brakes, switches cruise off, and on again with set speed 40,
    #    which is exactly the current speed.
    cruise.step(inputs(speed=40.0, set_speed=40.0, brake_pedal=True))
    cruise.step(inputs(speed=40.0, set_speed=40.0, cruise_switch_on=False))
    out = cruise.step(inputs(speed=40.0, set_speed=40.0))
    assert out.state == ACTIVE
    # 3. Nothing to correct, so the first command must be gentle. Old memory
    #    left in the integral would push 20 % here.
    assert out.throttle_pct <= 10.0, f"throttle jumped to {out.throttle_pct:.1f} % on engage"


@pytest.mark.req("REQ-CC-019")
def test_no_integral_windup(lib):
    pid = lib.pid(10.0, 5.0, 0.0)
    for _ in range(1000):                       # 10 s of a huge error: output stuck at +100
        pid.update(1000.0, 0.0)
    out = 0.0
    for _ in range(100):                        # error reverses for 1 s
        out = pid.update(0.0, 5.0)
    assert out < 0.0, f"still pushing {out:.1f} % after 1 s: the integral wound up"


def test_pid_survives_zero_dt(lib):
    # Defensive code: a time step of 0 would divide by zero in the D term.
    pid = lib.pid(1.0, 1.0, 1.0)
    pid.update(10.0, 0.0, 0.01)
    out = pid.update(10.0, 0.0, 0.0)
    assert out == out and abs(out) <= 100.0      # not NaN, still limited
