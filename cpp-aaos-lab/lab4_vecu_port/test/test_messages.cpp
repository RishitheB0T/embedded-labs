// test_messages.cpp - encode/decode round trips and the E2E checks.
#include <gtest/gtest.h>

#include "vecu/messages.hpp"

namespace vecu {
namespace {

TEST(Messages, SpeedRoundTrip) {
    VehicleSpeed m;
    m.speed_kph = 80.0;
    m.accel_mps2 = -1.25;
    m.grade_pct = 6.0;
    m.counter = 7U;
    const CanFrame f = m.encode();
    EXPECT_EQ(f.id, 0x100U);
    EXPECT_EQ(f.dlc, 8U);
    EXPECT_EQ(f.data[0], 0x40U);  // 8000 = 0x1F40, little-endian: 40 1F
    EXPECT_EQ(f.data[1], 0x1FU);
    const auto back = VehicleSpeed::decode(f);
    ASSERT_TRUE(back.has_value());
    EXPECT_DOUBLE_EQ(back->speed_kph, 80.0);
    EXPECT_DOUBLE_EQ(back->accel_mps2, -1.25);
    EXPECT_DOUBLE_EQ(back->grade_pct, 6.0);
    EXPECT_EQ(back->counter, 7U);
}

TEST(Messages, SpeedRejectsBadChecksum) {
    VehicleSpeed m;
    m.speed_kph = 50.0;
    CanFrame f = m.encode();
    f.data[0] ^= 0x01U;  // one flipped bit on the wire
    EXPECT_FALSE(VehicleSpeed::decode(f).has_value());
}

TEST(Messages, SpeedRejectsWrongIdOrLength) {
    VehicleSpeed m;
    CanFrame f = m.encode();
    f.dlc = 7U;
    EXPECT_FALSE(VehicleSpeed::decode(f).has_value());
    f = m.encode();
    f.id = 0x101U;
    EXPECT_FALSE(VehicleSpeed::decode(f).has_value());
}

TEST(Messages, AllZeroFrameIsNotValid) {
    CanFrame f;
    f.id = msg_id::kVehicleSpeed;
    f.dlc = 8U;
    EXPECT_FALSE(VehicleSpeed::decode(f).has_value());  // checksum starts at 0xA5
}

TEST(Messages, ValuesAreClampedNotWrapped) {
    ActuatorCmd m;
    m.throttle_pct = 250.0;  // impossible: clamp to 100 %
    m.brake_pct = -5.0;      // impossible: clamp to 0 %
    const auto back = ActuatorCmd::decode(m.encode());
    ASSERT_TRUE(back.has_value());
    EXPECT_DOUBLE_EQ(back->throttle_pct, 100.0);
    EXPECT_DOUBLE_EQ(back->brake_pct, 0.0);
}

TEST(Messages, NanBecomesZeroInsteadOfUndefinedBehaviour) {
    VehicleSpeed m;
    m.speed_kph = std::numeric_limits<double>::quiet_NaN();
    const auto back = VehicleSpeed::decode(m.encode());
    ASSERT_TRUE(back.has_value());
    EXPECT_DOUBLE_EQ(back->speed_kph, 0.0);
}

TEST(Messages, DriverAndBodyAndStatus) {
    DriverCmd d;
    d.cruise_on = true;
    d.set_speed_kph = 80.0;
    const auto d2 = DriverCmd::decode(d.encode());
    ASSERT_TRUE(d2.has_value());
    EXPECT_TRUE(d2->cruise_on);
    EXPECT_FALSE(d2->brake_pedal);
    EXPECT_DOUBLE_EQ(d2->set_speed_kph, 80.0);

    BodyStatus b;
    b.ignition_on = true;
    b.gear = 3U;
    const auto b2 = BodyStatus::decode(b.encode());
    ASSERT_TRUE(b2.has_value());
    EXPECT_TRUE(b2->ignition_on);
    EXPECT_EQ(b2->gear, 3U);

    CruiseStatus s;
    s.state = 1U;
    s.set_speed_kph = 99.99;
    s.fault_flags = 0x04U;
    const auto s2 = CruiseStatus::decode(s.encode());
    ASSERT_TRUE(s2.has_value());
    EXPECT_EQ(s2->state, 1U);
    EXPECT_NEAR(s2->set_speed_kph, 99.99, 1e-9);
    EXPECT_EQ(s2->fault_flags, 0x04U);

    VehicleOdo o;
    o.distance_m = 12345.6;
    const auto o2 = VehicleOdo::decode(o.encode());
    ASSERT_TRUE(o2.has_value());
    EXPECT_NEAR(o2->distance_m, 12345.6, 1e-9);
}

}  // namespace
}  // namespace vecu
