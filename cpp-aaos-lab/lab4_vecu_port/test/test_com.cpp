// test_com.cpp - the C++ Com with a FakeBus: no sockets, fully repeatable.
#include <gtest/gtest.h>

#include "fake_bus.hpp"
#include "vecu/com.hpp"

namespace vecu {
namespace {

CanFrame speed_frame(double kph, std::uint8_t counter) {
    VehicleSpeed m;
    m.speed_kph = kph;
    m.counter = counter;
    return m.encode();
}

TEST(Com, FreshSpeedIsValid) {
    test::FakeBus bus;
    Com com{bus};
    bus.inbox.push_back(speed_frame(72.5, 1U));
    com.main_function_rx(1000U);
    const CruiseInputs in = com.read_inputs(1005U);
    EXPECT_TRUE(in.speed_valid);
    EXPECT_DOUBLE_EQ(in.speed_kph, 72.5);
    EXPECT_EQ(com.stats().rx_frames, 1U);
}

TEST(Com, SilenceMeansTimeout) {
    test::FakeBus bus;
    Com com{bus};
    bus.inbox.push_back(speed_frame(72.5, 1U));
    com.main_function_rx(1000U);
    EXPECT_TRUE(com.read_inputs(1100U).speed_valid);   // exactly 100 ms: still fine
    const CruiseInputs late = com.read_inputs(1101U);  // 101 ms: too old
    EXPECT_FALSE(late.speed_valid);
    EXPECT_EQ(late.speed_fault_flags, fault::kSpeedTimeout);
}

TEST(Com, FrozenCounterIsAnE2eError) {
    test::FakeBus bus;
    Com com{bus};
    bus.inbox.push_back(speed_frame(50.0, 4U));
    for (int i = 0; i < 3; ++i) {
        bus.inbox.push_back(speed_frame(50.0, 4U));  // the sender is stuck
    }
    com.main_function_rx(10U);
    const CruiseInputs in = com.read_inputs(10U);
    EXPECT_FALSE(in.speed_valid);
    EXPECT_EQ(in.speed_fault_flags, fault::kSpeedE2E);
    EXPECT_EQ(com.stats().rx_e2e_errors, 3U);
}

TEST(Com, TwoBadFramesAreTolerated) {
    test::FakeBus bus;
    Com com{bus};
    bus.inbox.push_back(speed_frame(50.0, 1U));
    CanFrame broken = speed_frame(50.0, 2U);
    broken.data[7] ^= 0xFFU;
    bus.inbox.push_back(broken);
    bus.inbox.push_back(broken);
    com.main_function_rx(10U);
    EXPECT_TRUE(com.read_inputs(10U).speed_valid);
}

TEST(Com, BodyStatusAndDriverCommand) {
    test::FakeBus bus;
    Com com{bus};
    BodyStatus b;
    b.ignition_on = true;
    b.gear = 3U;
    DriverCmd d;
    d.cruise_on = true;
    d.set_speed_kph = 80.0;
    bus.inbox.push_back(b.encode());
    bus.inbox.push_back(d.encode());
    com.main_function_rx(0U);
    const CruiseInputs in = com.read_inputs(0U);
    EXPECT_TRUE(in.body_valid);
    EXPECT_TRUE(in.ignition_on);
    EXPECT_EQ(in.gear, Gear::D);
    EXPECT_TRUE(in.cruise_switch_on);
    EXPECT_DOUBLE_EQ(in.driver_set_speed_kph, 80.0);
    EXPECT_FALSE(com.read_inputs(501U).body_valid);  // body ECU silent for > 500 ms
}

TEST(Com, ActuatorCounterCountsUpAndWraps) {
    test::FakeBus bus;
    Com com{bus};
    for (int i = 0; i < 17; ++i) {
        com.send_actuator(10.0, 0.0);
    }
    ASSERT_EQ(bus.sent.size(), 17U);
    EXPECT_EQ(ActuatorCmd::decode(bus.sent[15])->counter, 15U);
    EXPECT_EQ(ActuatorCmd::decode(bus.sent[16])->counter, 0U);  // 4-bit counter wraps
    EXPECT_EQ(com.stats().tx_frames, 17U);
}

}  // namespace
}  // namespace vecu
