"""
Lab 3 - the bus contract: is every frame the ECU sends well-formed and on time?

Plain idea: other ECUs only see the ECU through its frames. So we check the
frames themselves against the DBC and the requirements: right IDs and
lengths, cycle times, a valid checksum and an alive counter that counts.
Network and integration testers do this on every new software release.

Times are simulated: at SIM_SPEEDUP=5 the bus runs 5 times faster, and a PC
is not a real-time machine, so only the AVERAGE period is checked here. The
jitter (how much single periods wander) is checked in real time in Lab 7.
"""
import statistics

import pytest

pytestmark = pytest.mark.level("sil")


def periods_ms(history):
    times = [t for t, _ in history]
    return [(b - a) * 1000.0 for a, b in zip(times, times[1:])]


@pytest.fixture
def cruising(bench):
    bench.driver(True, 80.0)
    bench.wait(5.0)
    return bench


@pytest.mark.req("REQ-CC-016")
def test_actuator_frames_are_protected(cruising):
    frames = cruising.history("ACTUATOR_CMD")
    assert len(frames) > 300
    assert all(v["_e2e_ok"] for _, v in frames), "a frame with a wrong checksum"
    counters = [v["ActuatorCounter"] for _, v in frames]
    jumps = [(a, b) for a, b in zip(counters, counters[1:]) if b != (a + 1) % 16]
    assert not jumps, f"alive counter did not count by 1: first bad pair {jumps[0]}"


@pytest.mark.req("REQ-CC-015")
def test_cycle_times_match_the_dbc_comments(cruising):
    expected = {"VEHICLE_SPEED": 10.0, "ACTUATOR_CMD": 10.0, "CRUISE_STATUS": 100.0,
                "BODY_STATUS": 100.0, "VEHICLE_ODO": 100.0}
    for name, period in expected.items():
        p = periods_ms(cruising.history(name))
        mean = statistics.fmean(p)
        print(f"  {name:14s} mean {mean:7.2f} ms over {len(p)} periods (expected {period:g} ms)")
        assert abs(mean - period) <= 0.05 * period, f"{name}: mean period {mean:.2f} ms"


def test_every_frame_is_in_the_dbc(cruising):
    assert cruising.cache.unknown == 0, f"{cruising.cache.unknown} frames not in vehicle.dbc or wrong length"
