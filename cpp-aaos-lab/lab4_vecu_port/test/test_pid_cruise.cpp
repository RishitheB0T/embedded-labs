// test_pid_cruise.cpp - unit tests for the PID and the cruise state machine.
// Ported from virtual-ecu/tests/test_pid.c and test_cruise.c.
#include <gtest/gtest.h>

#include "vecu/cruise_controller.hpp"
#include "vecu/pid.hpp"

namespace vecu {
namespace {

TEST(Pid, ProportionalOnlyFollowsError) {
    Pid pid{PidGains{2.0, 0.0, 0.0}, Limits{-100.0, 100.0}};
    EXPECT_DOUBLE_EQ(pid.update(10.0, 7.0, 0.01), 6.0);
}

TEST(Pid, IntegralRemovesSteadyError) {
    Pid pid{PidGains{0.0, 1.0, 0.0}, Limits{-100.0, 100.0}};
    double out = 0.0;
    for (int i = 0; i < 100; ++i) {
        out = pid.update(1.0, 0.0, 0.01);  // error 1 for 1 s
    }
    EXPECT_NEAR(out, 1.0, 1e-9);
}

TEST(Pid, OutputIsClamped) {
    Pid pid{PidGains{1000.0, 0.0, 0.0}, Limits{-100.0, 100.0}};
    EXPECT_DOUBLE_EQ(pid.update(100.0, 0.0, 0.01), 100.0);
    EXPECT_DOUBLE_EQ(pid.update(-100.0, 0.0, 0.01), -100.0);
}

TEST(Pid, AntiWindupStopsTheBucketFilling) {
    Pid pid{PidGains{10.0, 5.0, 0.0}, Limits{-100.0, 100.0}};
    for (int i = 0; i < 1000; ++i) {
        (void)pid.update(100.0, 0.0, 0.01);  // saturated for 10 s
    }
    EXPECT_LT(pid.integral(), 1.0);  // without anti-windup it would be 100
}

CruiseInputs healthy(double speed) {
    CruiseInputs in;
    in.speed_kph = speed;
    in.speed_valid = true;
    in.cruise_switch_on = true;
    in.driver_set_speed_kph = 80.0;
    in.ignition_on = true;
    in.gear = Gear::D;
    in.body_valid = true;
    return in;
}

TEST(Cruise, EngagesWhenConditionsMet) {
    CruiseController cc;
    const auto out = cc.step(healthy(50.0), 0.01);
    EXPECT_EQ(out.state, CruiseState::Active);
    EXPECT_GT(out.throttle_pct, 0.0);
}

TEST(Cruise, NeedsGearDrive) {
    CruiseController cc;
    CruiseInputs in = healthy(50.0);
    in.gear = Gear::N;
    const auto out = cc.step(in, 0.01);
    EXPECT_EQ(out.state, CruiseState::Off);
    EXPECT_DOUBLE_EQ(out.throttle_pct, 0.0);
}

TEST(Cruise, NeedsTheBodyEcu) {
    CruiseController cc;
    CruiseInputs in = healthy(50.0);
    in.body_valid = false;  // body ECU silent: we don't know the gear
    EXPECT_EQ(cc.step(in, 0.01).state, CruiseState::Off);
}

TEST(Cruise, BrakeCancelsAndLatches) {
    CruiseController cc;
    CruiseInputs in = healthy(50.0);
    (void)cc.step(in, 0.01);
    in.brake_pedal = true;
    EXPECT_EQ(cc.step(in, 0.01).state, CruiseState::Off);
    in.brake_pedal = false;  // pedal released, switch still on
    EXPECT_EQ(cc.step(in, 0.01).state, CruiseState::Off);  // must not re-engage by itself
    in.cruise_switch_on = false;
    (void)cc.step(in, 0.01);
    in.cruise_switch_on = true;
    EXPECT_EQ(cc.step(in, 0.01).state, CruiseState::Active);  // fresh press re-engages
}

TEST(Cruise, TimeoutGoesToFaultAndCutsThrottle) {
    CruiseController cc;
    CruiseInputs in = healthy(50.0);
    (void)cc.step(in, 0.01);
    in.speed_valid = false;
    in.speed_fault_flags = fault::kSpeedTimeout;
    const auto out = cc.step(in, 0.01);
    EXPECT_EQ(out.state, CruiseState::Fault);
    EXPECT_EQ(out.fault_flags & fault::kSpeedTimeout, fault::kSpeedTimeout);
    EXPECT_DOUBLE_EQ(out.throttle_pct, 0.0);
    EXPECT_DOUBLE_EQ(out.brake_pct, 0.0);
}

TEST(Cruise, SpikeIsImplausible) {
    CruiseController cc;
    CruiseInputs in = healthy(50.0);
    (void)cc.step(in, 0.01);
    in.speed_kph = 110.0;  // +60 km/h in 10 ms
    const auto out = cc.step(in, 0.01);
    EXPECT_EQ(out.state, CruiseState::Fault);
    EXPECT_EQ(out.fault_flags & fault::kSpeedImplausible, fault::kSpeedImplausible);
}

TEST(Cruise, FaultClearsOnlyAfterSwitchOff) {
    CruiseController cc;
    CruiseInputs in = healthy(50.0);
    (void)cc.step(in, 0.01);
    in.speed_valid = false;
    in.speed_fault_flags = fault::kSpeedTimeout;
    (void)cc.step(in, 0.01);
    in.speed_valid = true;
    in.speed_fault_flags = 0U;
    EXPECT_EQ(cc.step(in, 0.01).state, CruiseState::Fault);  // data back, switch still on
    in.cruise_switch_on = false;
    EXPECT_EQ(cc.step(in, 0.01).state, CruiseState::Off);
}

TEST(Cruise, SetSpeedIsClampedToCalibration) {
    CruiseController cc;
    CruiseInputs in = healthy(50.0);
    in.driver_set_speed_kph = 400.0;
    EXPECT_DOUBLE_EQ(cc.step(in, 0.01).set_speed_kph, 150.0);
}

}  // namespace
}  // namespace vecu
