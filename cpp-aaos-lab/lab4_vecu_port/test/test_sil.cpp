// test_sil.cpp - Software-in-the-Loop: the C++ controller drives the C++ car.
// Same four scenarios and limits as virtual-ecu/tests/test_sil_closed_loop.c.
#include <gtest/gtest.h>

#include <algorithm>

#include "vecu/cruise_controller.hpp"
#include "vecu/vehicle_model.hpp"

namespace vecu {
namespace {

constexpr double kDt = 0.01;

class Sil {
public:
    explicit Sil(double start_kph) {
        car_.set_speed_kph(start_kph);
        in_.ignition_on = true;
        in_.gear = Gear::D;
        in_.body_valid = true;
        in_.cruise_switch_on = true;
    }
    void set_speed(double kph) { in_.driver_set_speed_kph = kph; }
    void set_grade(double pct) { grade_ = pct; }

    // Runs the loop; remembers the highest and lowest speed and brake seen.
    void run(double seconds) {
        const int steps = static_cast<int>(seconds / kDt + 0.5);
        for (int i = 0; i < steps; ++i) {
            in_.speed_kph = car_.speed_kph();  // sensor
            in_.speed_valid = true;
            out_ = cc_.step(in_, kDt);  // controller
            VehicleInputs vin;
            vin.throttle_pct = out_.throttle_pct;
            vin.brake_pct = out_.brake_pct;
            vin.grade_pct = grade_;
            car_.step(vin, kDt);  // plant
            vmax_ = std::max(vmax_, car_.speed_kph());
            vmin_ = std::min(vmin_, car_.speed_kph());
            max_brake_ = std::max(max_brake_, out_.brake_pct);
        }
    }
    void reset_extremes() {
        vmax_ = -1e9;
        vmin_ = 1e9;
    }
    double speed() const { return car_.speed_kph(); }
    double vmax() const { return vmax_; }
    double vmin() const { return vmin_; }
    double max_brake() const { return max_brake_; }

private:
    VehicleModel car_;
    CruiseController cc_;
    CruiseInputs in_;
    CruiseOutputs out_;
    double grade_ = 0.0;
    double vmax_ = -1e9;
    double vmin_ = 1e9;
    double max_brake_ = 0.0;
};

TEST(Sil, AcceleratesToSetSpeedWithoutOvershoot) {
    Sil s{30.0};
    s.set_speed(80.0);
    s.run(40.0);
    EXPECT_NEAR(s.speed(), 80.0, 0.3);
    EXPECT_LT(s.vmax(), 81.5);
}

TEST(Sil, HoldsSpeedUpAHill) {
    Sil s{100.0};
    s.set_speed(100.0);
    s.run(10.0);
    s.set_grade(6.0);
    s.reset_extremes();
    s.run(30.0);
    EXPECT_GT(s.vmin(), 96.0);
    EXPECT_NEAR(s.speed(), 100.0, 0.5);
    s.set_grade(0.0);
    s.reset_extremes();
    s.run(30.0);
    EXPECT_LT(s.vmax(), 104.0);
}

TEST(Sil, SlowingDownUsesTheBrake) {
    Sil s{110.0};
    s.set_speed(110.0);
    s.run(5.0);
    s.set_speed(60.0);
    s.run(30.0);
    EXPECT_GT(s.max_brake(), 0.0);
    EXPECT_NEAR(s.speed(), 60.0, 0.5);
}

TEST(Sil, HoldsSpeedDownhill) {
    Sil s{90.0};
    s.set_speed(90.0);
    s.set_grade(-5.0);
    s.run(40.0);
    EXPECT_LT(s.vmax(), 92.0);
    EXPECT_NEAR(s.speed(), 90.0, 0.5);
}

}  // namespace
}  // namespace vecu
