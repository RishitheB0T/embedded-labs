// test_good.cpp - the rule-following version still does its job.
#include <gtest/gtest.h>

#include "speed_filter_good.hpp"

namespace lab6 {
namespace {

bool always_fails() { return false; }
bool always_works() { return true; }

TEST(Rules, MovingAverageOfTheLastEight) {
    MovingAverage f;
    EXPECT_DOUBLE_EQ(f.apply(10.0), 10.0);
    EXPECT_DOUBLE_EQ(f.apply(20.0), 15.0);
    for (int i = 0; i < 8; ++i) {
        (void)f.apply(50.0);
    }
    EXPECT_DOUBLE_EQ(f.apply(50.0), 50.0);  // old values have left the window
}

TEST(Rules, GearsMapToAndroidValues) {
    EXPECT_EQ(gear_to_android(GearPos::Park), 4);
    EXPECT_EQ(gear_to_android(GearPos::Drive), 8);
    EXPECT_EQ(gear_to_android(GearPos::Reverse), 2);
    EXPECT_EQ(gear_to_android(GearPos::Neutral), 1);
}

TEST(Rules, RetryLoopWithoutGoto) {
    EXPECT_EQ(send_with_retry(3, always_fails), 0);
    EXPECT_EQ(send_with_retry(3, always_works), 3);
}

TEST(Rules, OutOfRangeSpeedIsReportedNotWrapped) {
    EXPECT_EQ(speed_to_byte(50.0).value(), 100U);
    EXPECT_FALSE(speed_to_byte(200.0).has_value());  // 400 does not fit in a byte
    EXPECT_FALSE(speed_to_byte(-1.0).has_value());
}

}  // namespace
}  // namespace lab6
