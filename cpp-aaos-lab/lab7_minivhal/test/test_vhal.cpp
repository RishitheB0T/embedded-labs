// test_vhal.cpp - the mini VHAL, tested with a fake CAN bus.
//
// Each test pushes virtual-ecu CAN frames into FakeBus.inbox, ticks the VHAL
// with a made-up clock (so a "second" takes no real time), and checks what a
// subscribed app would see.
#include <gtest/gtest.h>

#include <memory>
#include <vector>

#include "fake_bus.hpp"
#include "minivhal/can_vehicle_hardware.hpp"
#include "minivhal/mini_vhal.hpp"
#include "vecu/messages.hpp"

namespace {

using minivhal::PropStatus;
using minivhal::StatusCode;
using minivhal::VehiclePropValue;
namespace prop = minivhal::prop;

constexpr std::int64_t kMs = 1'000'000;  // nanoseconds in a millisecond

// An "app" that writes down every event it receives.
class RecordingClient final : public minivhal::VehicleCallback {
public:
    void onPropertyEvent(const std::vector<VehiclePropValue>& values) override {
        events.insert(events.end(), values.begin(), values.end());
    }
    std::vector<VehiclePropValue> events;
};

vecu::CanFrame speed_frame(double kph) {
    vecu::VehicleSpeed s;
    s.speed_kph = kph;
    return s.encode();
}
vecu::CanFrame body_frame(bool ignition_on, std::uint8_t gear) {
    vecu::BodyStatus b;
    b.ignition_on = ignition_on;
    b.gear = gear;
    return b.encode();
}

class MiniVhalTest : public ::testing::Test {
protected:
    vecu::test::FakeBus bus;
    minivhal::CanVehicleHardware hardware{bus};
    minivhal::MiniVhal vhal{hardware};
    std::shared_ptr<RecordingClient> app = std::make_shared<RecordingClient>();

    VehiclePropValue get(std::int32_t p) {
        VehiclePropValue v;
        EXPECT_EQ(vhal.getValue(p, 0, v), StatusCode::Ok);
        return v;
    }
};

TEST(PropertyIds, TheIdSaysWhatKindOfValueItIs) {
    using namespace minivhal;
    EXPECT_EQ(prop::PERF_VEHICLE_SPEED, 0x11600207);
    EXPECT_EQ(prop::PERF_VEHICLE_SPEED, 291504647);  // the same number as Java's VehiclePropertyIds.PERF_VEHICLE_SPEED
    EXPECT_EQ(group_of(prop::PERF_VEHICLE_SPEED), PropGroup::System);
    EXPECT_EQ(area_of(prop::PERF_VEHICLE_SPEED), AreaType::Global);
    EXPECT_EQ(type_of(prop::PERF_VEHICLE_SPEED), ValueType::Float);
    EXPECT_EQ(unique_of(prop::PERF_VEHICLE_SPEED), 0x0207);
    EXPECT_EQ(type_of(prop::GEAR_SELECTION), ValueType::Int32);
    EXPECT_EQ(type_of(prop::INFO_MAKE), ValueType::String);
    EXPECT_EQ(group_of(prop::VENDOR_CRUISE_REQUEST), PropGroup::Vendor);
    EXPECT_EQ(prop::VENDOR_CRUISE_REQUEST, 0x21400110);
}

TEST_F(MiniVhalTest, ListsItsEightProperties) {
    const auto configs = vhal.getAllPropConfigs();
    ASSERT_EQ(configs.size(), 8U);
    EXPECT_STREQ(configs[1].name, "PERF_VEHICLE_SPEED");
    EXPECT_EQ(configs[1].change_mode, minivhal::ChangeMode::Continuous);
    EXPECT_EQ(configs[1].access, minivhal::Access::Read);
}

TEST_F(MiniVhalTest, SpeedIsUnavailableUntilTheFirstFrame) {
    vhal.tick(0);
    EXPECT_EQ(get(prop::PERF_VEHICLE_SPEED).status, PropStatus::Unavailable);
}

TEST_F(MiniVhalTest, CanKphBecomesAndroidMetresPerSecond) {
    bus.inbox.push_back(speed_frame(80.0));
    vhal.tick(10 * kMs);
    const VehiclePropValue v = get(prop::PERF_VEHICLE_SPEED);
    EXPECT_EQ(v.status, PropStatus::Available);
    ASSERT_EQ(v.value.float_values.size(), 1U);
    EXPECT_NEAR(v.value.float_values[0], 22.2222F, 1e-4F);  // 80 / 3.6
    EXPECT_EQ(v.timestamp_ns, 10 * kMs);
}

TEST_F(MiniVhalTest, GearAndIgnitionUseAndroidNumbers) {
    bus.inbox.push_back(body_frame(true, 3U));  // virtual-ecu gear 3 = D
    vhal.tick(0);
    EXPECT_EQ(get(prop::GEAR_SELECTION).value.int32_values.at(0), minivhal::gear::kDrive);  // 8
    EXPECT_EQ(get(prop::IGNITION_STATE).value.int32_values.at(0), minivhal::ignition::kOn);  // 4
    bus.inbox.push_back(body_frame(false, 0U));  // P, ignition off
    vhal.tick(100 * kMs);
    EXPECT_EQ(get(prop::GEAR_SELECTION).value.int32_values.at(0), minivhal::gear::kPark);  // 4
    EXPECT_EQ(get(prop::IGNITION_STATE).value.int32_values.at(0), minivhal::ignition::kOff);  // 2
}

TEST_F(MiniVhalTest, ContinuousSpeedArrivesAtTheRateTheAppAskedFor) {
    ASSERT_EQ(vhal.subscribe(app, prop::PERF_VEHICLE_SPEED, 5.0F, 0), StatusCode::Ok);
    ASSERT_EQ(app->events.size(), 1U);  // the current value, straight away
    // The bus sends speed every 10 ms (100 Hz) for one second...
    for (int i = 1; i <= 100; ++i) {
        bus.inbox.push_back(speed_frame(static_cast<double>(i)));
        vhal.tick(i * 10 * kMs);
    }
    // ...but a 5 Hz app gets one sample every 200 ms: 5 more events.
    ASSERT_EQ(app->events.size(), 6U);
    EXPECT_NEAR(app->events.back().value.float_values.at(0), 100.0F / 3.6F, 1e-4F);  // the latest value
}

TEST_F(MiniVhalTest, RequestedRateIsClampedToTheConfig) {
    ASSERT_EQ(vhal.subscribe(app, prop::PERF_VEHICLE_SPEED, 1000.0F, 0), StatusCode::Ok);  // max is 100 Hz
    for (int i = 1; i <= 1000; ++i) {  // 1 s of 1 ms ticks
        if (i % 10 == 0) {
            bus.inbox.push_back(speed_frame(50.0));
        }
        vhal.tick(i * kMs);
    }
    EXPECT_EQ(app->events.size(), 1U + 100U);
}

TEST_F(MiniVhalTest, OnChangeReportsOnlyRealChanges) {
    ASSERT_EQ(vhal.subscribe(app, prop::GEAR_SELECTION, 0.0F, 0), StatusCode::Ok);
    ASSERT_EQ(app->events.size(), 1U);  // current value (UNAVAILABLE: no frame yet)
    for (int i = 0; i < 10; ++i) {      // the body ECU repeats "D" every 100 ms
        bus.inbox.push_back(body_frame(true, 3U));
        vhal.tick(i * 100 * kMs);
    }
    ASSERT_EQ(app->events.size(), 2U);  // only UNAVAILABLE -> D counted
    bus.inbox.push_back(body_frame(true, 1U));  // R
    vhal.tick(2000 * kMs);
    ASSERT_EQ(app->events.size(), 3U);
    EXPECT_EQ(app->events.back().value.int32_values.at(0), minivhal::gear::kReverse);
}

TEST_F(MiniVhalTest, StaticPropertiesAreReadNotSubscribed) {
    EXPECT_EQ(vhal.subscribe(app, prop::INFO_MAKE, 0.0F, 0), StatusCode::InvalidArg);
    EXPECT_EQ(get(prop::INFO_MAKE).value.string_value, "virtual-ecu (learning car)");
}

TEST_F(MiniVhalTest, AppsCannotWriteReadOnlyOrUnknownProperties) {
    VehiclePropValue v;
    v.prop = prop::PERF_VEHICLE_SPEED;
    v.value.float_values.push_back(30.0F);
    EXPECT_EQ(vhal.setValue(v), StatusCode::AccessDenied);
    v.prop = 0x11600999;  // nobody has this property
    EXPECT_EQ(vhal.setValue(v), StatusCode::InvalidArg);
    VehiclePropValue out;
    EXPECT_EQ(vhal.getValue(0x11600999, 0, out), StatusCode::InvalidArg);
    EXPECT_TRUE(bus.sent.empty());
}

TEST_F(MiniVhalTest, CruiseRequestBecomesADriverCommandOnCan) {
    VehiclePropValue v;
    v.prop = prop::VENDOR_CRUISE_REQUEST;
    v.value.int32_values.push_back(80);
    ASSERT_EQ(vhal.setValue(v), StatusCode::Ok);
    ASSERT_EQ(bus.sent.size(), 1U);
    EXPECT_EQ(bus.sent[0].id, vecu::msg_id::kDriverCmd);
    const auto cmd = vecu::DriverCmd::decode(bus.sent[0]);
    ASSERT_TRUE(cmd.has_value());
    EXPECT_TRUE(cmd->cruise_on);
    EXPECT_DOUBLE_EQ(cmd->set_speed_kph, 80.0);
    EXPECT_EQ(get(prop::VENDOR_CRUISE_REQUEST).value.int32_values.at(0), 80);

    v.value.int32_values[0] = 300;  // beyond the car's 0..250 km/h
    EXPECT_EQ(vhal.setValue(v), StatusCode::InvalidArg);
    bus.send_ok = false;  // the bus refuses: ask the app to try again
    v.value.int32_values[0] = 70;
    EXPECT_EQ(vhal.setValue(v), StatusCode::TryAgain);
}

TEST_F(MiniVhalTest, VendorCruiseStatusIsReported) {
    vecu::CruiseStatus c;
    c.state = 1U;  // ACTIVE
    c.set_speed_kph = 72.0;
    bus.inbox.push_back(c.encode());
    vhal.tick(0);
    EXPECT_EQ(get(prop::VENDOR_CRUISE_STATE).value.int32_values.at(0), 1);
    EXPECT_NEAR(get(prop::VENDOR_CRUISE_SET_SPEED).value.float_values.at(0), 20.0F, 1e-4F);  // 72 km/h = 20 m/s
}

TEST_F(MiniVhalTest, SilenceMakesSpeedUnavailable) {
    ASSERT_EQ(vhal.subscribe(app, prop::PERF_VEHICLE_SPEED, 10.0F, 0), StatusCode::Ok);
    bus.inbox.push_back(speed_frame(60.0));
    vhal.tick(10 * kMs);
    EXPECT_EQ(get(prop::PERF_VEHICLE_SPEED).status, PropStatus::Available);
    vhal.tick(400 * kMs);  // 390 ms of silence: still fine
    EXPECT_EQ(get(prop::PERF_VEHICLE_SPEED).status, PropStatus::Available);
    vhal.tick(600 * kMs);  // 590 ms: more than 0.5 s
    EXPECT_EQ(get(prop::PERF_VEHICLE_SPEED).status, PropStatus::Unavailable);
    EXPECT_EQ(app->events.back().status, PropStatus::Unavailable);  // the app is told too
}

TEST_F(MiniVhalTest, AGoneAppLosesItsSubscriptions) {
    ASSERT_EQ(vhal.subscribe(app, prop::PERF_VEHICLE_SPEED, 10.0F, 0), StatusCode::Ok);
    ASSERT_EQ(vhal.subscribe(app, prop::GEAR_SELECTION, 0.0F, 0), StatusCode::Ok);
    EXPECT_EQ(vhal.subscription_count(), 2U);
    app.reset();  // the last shared_ptr to the app is gone, so the app object is destroyed
    vhal.tick(10 * kMs);
    EXPECT_EQ(vhal.subscription_count(), 0U);  // the VHAL only held weak_ptrs
}

TEST_F(MiniVhalTest, SubscribingAgainReplacesTheRate) {
    ASSERT_EQ(vhal.subscribe(app, prop::PERF_VEHICLE_SPEED, 1.0F, 0), StatusCode::Ok);
    ASSERT_EQ(vhal.subscribe(app, prop::PERF_VEHICLE_SPEED, 10.0F, 0), StatusCode::Ok);
    EXPECT_EQ(vhal.subscription_count(), 1U);
    vhal.unsubscribe(app.get(), prop::PERF_VEHICLE_SPEED);
    EXPECT_EQ(vhal.subscription_count(), 0U);
}

// An app that unsubscribes from inside its own callback must not break the VHAL.
// (If the VHAL looped over its subscription list while a callback erased from
// that same list, the loop would walk freed memory: ASan reports it.)
class QuitterClient final : public minivhal::VehicleCallback {
public:
    explicit QuitterClient(minivhal::MiniVhal& v) : vhal_(v) {}
    void onPropertyEvent(const std::vector<VehiclePropValue>& values) override {
        ++calls;
        if (values.at(0).status == PropStatus::Available) {
            vhal_.unsubscribe(this, values.at(0).prop);  // "got what I needed, stop"
        }
    }
    int calls = 0;

private:
    minivhal::MiniVhal& vhal_;
};

TEST_F(MiniVhalTest, UnsubscribingInsideACallbackIsSafe) {
    auto quitter = std::make_shared<QuitterClient>(vhal);
    auto late = std::make_shared<RecordingClient>();
    ASSERT_EQ(vhal.subscribe(app, prop::GEAR_SELECTION, 0.0F, 0), StatusCode::Ok);
    ASSERT_EQ(vhal.subscribe(quitter, prop::GEAR_SELECTION, 0.0F, 0), StatusCode::Ok);
    ASSERT_EQ(vhal.subscribe(late, prop::GEAR_SELECTION, 0.0F, 0), StatusCode::Ok);
    bus.inbox.push_back(body_frame(true, 3U));  // D: everyone hears it, the quitter leaves
    vhal.tick(0);
    EXPECT_EQ(quitter->calls, 2);
    EXPECT_EQ(app->events.size(), 2U);
    EXPECT_EQ(late->events.size(), 2U);  // not skipped because the list changed
    EXPECT_EQ(vhal.subscription_count(), 2U);
    bus.inbox.push_back(body_frame(true, 1U));  // R: the quitter is gone
    vhal.tick(100 * kMs);
    EXPECT_EQ(quitter->calls, 2);
    EXPECT_EQ(late->events.size(), 3U);
}

}  // namespace
