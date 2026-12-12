// lab3_templates/test_templates.cpp - GoogleTest tests (GoogleTest is the JUnit of C++).
//
//   TEST(Suite, Name) { ... }   ~  @Test void name() { ... }
//   EXPECT_EQ(a, b)             ~  assertEquals(b, a), but keeps going on failure
//   ASSERT_TRUE(x)              ~  assertTrue(x), stops this test on failure
#include <gtest/gtest.h>

#include <array>
#include <cstdint>
#include <string>

#include "ring_buffer.hpp"
#include "units.hpp"

namespace {

struct CanFrame {
    std::uint32_t id = 0U;
    std::uint8_t dlc = 0U;
    std::array<std::uint8_t, 8> data{};
};

TEST(RingBuffer, StartsEmpty) {
    RingBuffer<int, 4> rb;
    EXPECT_TRUE(rb.empty());
    EXPECT_FALSE(rb.full());
    EXPECT_EQ(rb.size(), 0U);
    EXPECT_FALSE(rb.pop().has_value());
}

TEST(RingBuffer, FirstInFirstOut) {
    RingBuffer<int, 4> rb;
    ASSERT_TRUE(rb.push(1));
    ASSERT_TRUE(rb.push(2));
    ASSERT_TRUE(rb.push(3));
    EXPECT_EQ(rb.pop().value(), 1);
    EXPECT_EQ(rb.pop().value(), 2);
    EXPECT_EQ(rb.size(), 1U);
}

TEST(RingBuffer, RefusesWhenFull) {
    RingBuffer<int, 2> rb;
    ASSERT_TRUE(rb.push(10));
    ASSERT_TRUE(rb.push(11));
    EXPECT_TRUE(rb.full());
    EXPECT_FALSE(rb.push(12));  // dropped, and we are told so
    EXPECT_EQ(rb.pop().value(), 10);
}

TEST(RingBuffer, WrapsAroundManyTimes) {
    RingBuffer<int, 3> rb;
    for (int i = 0; i < 100; ++i) {
        ASSERT_TRUE(rb.push(i));
        ASSERT_EQ(rb.pop().value(), i);
    }
    EXPECT_TRUE(rb.empty());
}

TEST(RingBuffer, HoldsCanFrames) {
    RingBuffer<CanFrame, 16> rx;
    CanFrame f;
    f.id = 0x100U;
    f.dlc = 8U;
    f.data[0] = 0x40U;
    f.data[1] = 0x1FU;
    ASSERT_TRUE(rx.push(f));
    const auto got = rx.pop();
    ASSERT_TRUE(got.has_value());
    EXPECT_EQ(got->id, 0x100U);
    EXPECT_EQ(got->data[1], 0x1FU);
    static_assert(RingBuffer<CanFrame, 16>::capacity() == 16U);
}

TEST(RingBuffer, HoldsStrings) {
    RingBuffer<std::string, 2> log;
    ASSERT_TRUE(log.push("cruise on"));
    EXPECT_EQ(log.pop().value(), "cruise on");
}

TEST(Units, ConvertOnlyThroughTheDoors) {
    const Kph can_speed = 80.0_kph;
    const Mps vhal_speed = to_mps(can_speed);
    EXPECT_NEAR(vhal_speed.value(), 22.2222, 1e-4);
    EXPECT_NEAR(to_kph(vhal_speed).value(), 80.0, 1e-12);
}

TEST(Units, ArithmeticKeepsTheUnit) {
    const Kph a = 50.0_kph;
    const Kph b = 30.0_kph;
    EXPECT_EQ((a + b).value(), 80.0);
    EXPECT_TRUE(b < a);
}

}  // namespace
