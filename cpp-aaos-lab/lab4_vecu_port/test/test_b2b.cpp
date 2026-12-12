// test_b2b.cpp - back-to-back test: old C code and new C++ code, same inputs,
// results compared bit for bit.
//
// Plain idea: when you rewrite working code, the safest proof that nothing
// changed is to run BOTH versions side by side on thousands of inputs and
// demand identical answers. Automotive teams call this back-to-back (B2B)
// testing; they use it between a Simulink model and its generated code too.
//
// Inputs come from a random generator with a fixed seed: different numbers
// every step, but the same numbers on every run, so a failure is repeatable.
#include <gtest/gtest.h>

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <random>

#include "c_reference.hpp"
#include "vecu/cruise_controller.hpp"
#include "vecu/messages.hpp"
#include "vecu/pid.hpp"
#include "vecu/vehicle_model.hpp"

namespace vecu {
namespace {

std::uint64_t g_compared = 0U;  // every single value compared, for the summary line

class Rng {
public:
    explicit Rng(std::uint32_t seed) : gen_(seed) {}
    double uniform(double lo, double hi) { return std::uniform_real_distribution<double>(lo, hi)(gen_); }
    int pick(int lo, int hi) { return std::uniform_int_distribution<int>(lo, hi)(gen_); }
    bool chance(double p) { return uniform(0.0, 1.0) < p; }
    std::uint8_t byte() { return static_cast<std::uint8_t>(pick(0, 255)); }

private:
    std::mt19937 gen_;
};

// Compares two doubles exactly; counts the comparison; reports the first miss.
bool same(double a, double b, const char* what, int seq, int step, int& misses) {
    ++g_compared;
    if (a == b || (std::isnan(a) && std::isnan(b))) {
        return true;
    }
    if (misses++ == 0) {
        std::printf("  first difference: %s seq %d step %d: C=%.17g C++=%.17g\n", what, seq, step, a, b);
    }
    return false;
}

TEST(BackToBack, PidMatchesC) {
    Rng rng{1U};
    int misses = 0;
    for (int seq = 0; seq < 200; ++seq) {
        const double kp = rng.uniform(0.0, 20.0);
        const double ki = rng.uniform(0.0, 5.0);
        const double kd = rng.uniform(0.0, 2.0);
        const double lim = rng.uniform(10.0, 200.0);
        pid_ctrl_t c{};
        pid_init(&c, kp, ki, kd, -lim, lim);
        Pid cpp{PidGains{kp, ki, kd}, Limits{-lim, lim}};
        for (int step = 0; step < 2000; ++step) {
            if (rng.chance(0.002)) {
                const double init = rng.uniform(-300.0, 300.0);
                pid_reset(&c, init);
                cpp.reset(init);
            }
            const double sp = rng.uniform(-50.0, 200.0);
            const double meas = rng.uniform(-50.0, 200.0);
            const double dt = rng.chance(0.01) ? rng.uniform(-0.01, 0.0) : rng.uniform(0.001, 0.05);
            same(pid_update(&c, sp, meas, dt), cpp.update(sp, meas, dt), "pid output", seq, step, misses);
        }
    }
    EXPECT_EQ(misses, 0);
}

cruise_inputs_t random_inputs(Rng& rng, double speed) {
    cruise_inputs_t in{};
    in.speed_kph = speed;
    in.speed_valid = !rng.chance(0.01);
    in.speed_fault_flags = in.speed_valid ? 0U : static_cast<std::uint8_t>(rng.pick(1, 3));
    in.cruise_switch_on = !rng.chance(0.01);
    in.brake_pedal = rng.chance(0.003);
    in.driver_set_speed_kph = rng.chance(0.02) ? rng.uniform(0.0, 250.0) : 80.0;
    in.ignition_on = !rng.chance(0.002);
    in.gear = rng.chance(0.005) ? static_cast<std::uint8_t>(rng.pick(0, 4)) : static_cast<std::uint8_t>(GEAR_D);
    in.body_valid = !rng.chance(0.002);
    return in;
}

CruiseInputs to_cpp(const cruise_inputs_t& c) {
    CruiseInputs in;
    in.speed_kph = c.speed_kph;
    in.speed_valid = c.speed_valid;
    in.speed_fault_flags = c.speed_fault_flags;
    in.cruise_switch_on = c.cruise_switch_on;
    in.brake_pedal = c.brake_pedal;
    in.driver_set_speed_kph = c.driver_set_speed_kph;
    in.ignition_on = c.ignition_on;
    in.gear = static_cast<Gear>(c.gear);
    in.body_valid = c.body_valid;
    return in;
}

TEST(BackToBack, CruiseControllerMatchesC) {
    Rng rng{2U};
    int misses = 0;
    for (int seq = 0; seq < 300; ++seq) {
        cruise_ctrl_t c{};
        cruise_init(&c);
        CruiseController cpp;
        double speed = rng.uniform(0.0, 140.0);
        for (int step = 0; step < 3000; ++step) {
            speed += rng.chance(0.002) ? rng.uniform(-40.0, 40.0) : rng.uniform(-0.3, 0.3);  // rare jumps
            speed = std::max(0.0, speed);
            const double dt = rng.chance(0.05) ? rng.uniform(0.001, 0.05) : 0.01;
            const cruise_inputs_t cin = random_inputs(rng, speed);
            cruise_outputs_t cout_{};
            cruise_step(&c, &cin, &cout_, dt);
            const CruiseOutputs out = cpp.step(to_cpp(cin), dt);
            same(cout_.throttle_pct, out.throttle_pct, "throttle", seq, step, misses);
            same(cout_.brake_pct, out.brake_pct, "brake", seq, step, misses);
            same(cout_.set_speed_kph, out.set_speed_kph, "set speed", seq, step, misses);
            same(cout_.target_kph, out.target_kph, "target", seq, step, misses);
            same(cout_.state, static_cast<double>(out.state), "state", seq, step, misses);
            same(cout_.fault_flags, out.fault_flags, "fault flags", seq, step, misses);
        }
    }
    EXPECT_EQ(misses, 0);
}

TEST(BackToBack, VehicleModelMatchesC) {
    Rng rng{3U};
    int misses = 0;
    for (int seq = 0; seq < 200; ++seq) {
        const vehicle_params_t p = vehicle_default_params();
        vehicle_model_t c{};
        vehicle_init(&c, &p);
        VehicleModel cpp;
        const double start = rng.uniform(0.0, 150.0);
        c.s.speed_mps = start / 3.6;
        cpp.set_speed_kph(start);
        for (int step = 0; step < 3000; ++step) {
            vehicle_inputs_t in{};
            in.throttle_pct = rng.uniform(-20.0, 120.0);  // includes out-of-range values
            in.brake_pct = rng.chance(0.2) ? rng.uniform(-10.0, 110.0) : 0.0;
            in.grade_pct = rng.uniform(-15.0, 15.0);
            const double dt = rng.uniform(0.001, 0.05);
            vehicle_step(&c, &in, dt);
            VehicleInputs vin;
            vin.throttle_pct = in.throttle_pct;
            vin.brake_pct = in.brake_pct;
            vin.grade_pct = in.grade_pct;
            cpp.step(vin, dt);
            same(c.s.speed_mps, cpp.state().speed_mps, "speed", seq, step, misses);
            same(c.s.distance_m, cpp.state().distance_m, "distance", seq, step, misses);
            same(c.s.accel_mps2, cpp.state().accel_mps2, "accel", seq, step, misses);
            same(c.s.drive_force_n, cpp.state().drive_force_n, "drive force", seq, step, misses);
        }
    }
    EXPECT_EQ(misses, 0);
}

bool same_frame(const can_frame_t& c, const CanFrame& f, int i, int& misses) {
    bool ok = c.id == f.id && c.dlc == f.dlc;
    for (std::size_t b = 0U; b < 8U; ++b) {
        ok = ok && c.data[b] == f.data[b];
    }
    g_compared += 10U;
    if (!ok && misses++ == 0) {
        std::printf("  first frame difference at message %d (id 0x%X)\n", i, static_cast<unsigned>(f.id));
    }
    return ok;
}

TEST(BackToBack, EncodersMatchC) {
    Rng rng{4U};
    int misses = 0;
    for (int i = 0; i < 20000; ++i) {
        msg_vehicle_speed_t cs{rng.uniform(-10.0, 700.0), rng.uniform(-400.0, 400.0), rng.uniform(-4000.0, 4000.0),
                               rng.byte()};
        VehicleSpeed s{cs.speed_kph, cs.accel_mps2, cs.grade_pct, cs.counter};
        can_frame_t f{};
        encode_vehicle_speed(&cs, &f);
        same_frame(f, s.encode(), i, misses);

        msg_actuator_cmd_t ca{rng.uniform(-50.0, 150.0), rng.uniform(-50.0, 150.0), rng.byte()};
        ActuatorCmd a{ca.throttle_pct, ca.brake_pct, ca.counter};
        encode_actuator_cmd(&ca, &f);
        same_frame(f, a.encode(), i, misses);

        msg_vehicle_odo_t co{rng.uniform(-100.0, 3.0e8)};
        VehicleOdo o{co.distance_m};
        f = can_frame_t{};
        encode_vehicle_odo(&co, &f);
        same_frame(f, o.encode(), i, misses);

        msg_cruise_status_t cc{rng.byte(), rng.uniform(-10.0, 800.0), rng.byte()};
        CruiseStatus st{cc.state, cc.set_speed_kph, cc.fault_flags};
        f = can_frame_t{};
        encode_cruise_status(&cc, &f);
        same_frame(f, st.encode(), i, misses);

        msg_driver_cmd_t cd{rng.chance(0.5), rng.chance(0.5), rng.uniform(-10.0, 800.0)};
        DriverCmd d{cd.cruise_on, cd.brake_pedal, cd.set_speed_kph};
        f = can_frame_t{};
        encode_driver_cmd(&cd, &f);
        same_frame(f, d.encode(), i, misses);

        msg_body_status_t cb{rng.chance(0.5), rng.byte()};
        BodyStatus b{cb.ignition_on, cb.gear};
        f = can_frame_t{};
        encode_body_status(&cb, &f);
        same_frame(f, b.encode(), i, misses);
    }
    EXPECT_EQ(misses, 0);
}

TEST(BackToBack, DecodersMatchC) {
    Rng rng{5U};
    const std::uint32_t ids[] = {0x100U, 0x101U, 0x200U, 0x210U, 0x300U, 0x320U, 0x123U};
    int misses = 0;
    for (int i = 0; i < 50000; ++i) {
        can_frame_t c{};
        c.id = ids[rng.pick(0, 6)];
        c.dlc = static_cast<std::uint8_t>(rng.chance(0.8) ? (c.id == 0x100U || c.id == 0x200U ? 8 : rng.pick(2, 4))
                                                          : rng.pick(0, 8));
        for (auto& byte : c.data) {
            byte = rng.byte();
        }
        if (rng.chance(0.7)) {
            c.data[7] = msg_checksum(c.data);  // make most checksums valid
        }
        CanFrame f;
        f.id = c.id;
        f.dlc = c.dlc;
        std::copy(std::begin(c.data), std::end(c.data), f.data.begin());

        msg_vehicle_speed_t vs{};
        const auto s = VehicleSpeed::decode(f);
        same(decode_vehicle_speed(&c, &vs), s.has_value(), "speed valid", 0, i, misses);
        if (s) {
            same(vs.speed_kph, s->speed_kph, "speed", 0, i, misses);
            same(vs.accel_mps2, s->accel_mps2, "accel", 0, i, misses);
            same(vs.grade_pct, s->grade_pct, "grade", 0, i, misses);
            same(vs.counter, s->counter, "counter", 0, i, misses);
        }
        msg_actuator_cmd_t ac{};
        const auto a = ActuatorCmd::decode(f);
        same(decode_actuator_cmd(&c, &ac), a.has_value(), "actuator valid", 0, i, misses);
        if (a) {
            same(ac.throttle_pct, a->throttle_pct, "throttle", 0, i, misses);
            same(ac.brake_pct, a->brake_pct, "brake", 0, i, misses);
        }
        msg_vehicle_odo_t od{};
        const auto o = VehicleOdo::decode(f);
        same(decode_vehicle_odo(&c, &od), o.has_value(), "odo valid", 0, i, misses);
        if (o) {
            same(od.distance_m, o->distance_m, "distance", 0, i, misses);
        }
        msg_cruise_status_t cs{};
        const auto st = CruiseStatus::decode(f);
        same(decode_cruise_status(&c, &cs), st.has_value(), "status valid", 0, i, misses);
        if (st) {
            same(cs.set_speed_kph, st->set_speed_kph, "set speed", 0, i, misses);
            same(cs.state, st->state, "state", 0, i, misses);
            same(cs.fault_flags, st->fault_flags, "flags", 0, i, misses);
        }
        msg_driver_cmd_t dc{};
        const auto d = DriverCmd::decode(f);
        same(decode_driver_cmd(&c, &dc), d.has_value(), "driver valid", 0, i, misses);
        if (d) {
            same(dc.cruise_on, d->cruise_on, "cruise on", 0, i, misses);
            same(dc.brake_pedal, d->brake_pedal, "brake pedal", 0, i, misses);
            same(dc.set_speed_kph, d->set_speed_kph, "driver set", 0, i, misses);
        }
        msg_body_status_t bs{};
        const auto b = BodyStatus::decode(f);
        same(decode_body_status(&c, &bs), b.has_value(), "body valid", 0, i, misses);
        if (b) {
            same(bs.ignition_on, b->ignition_on, "ignition", 0, i, misses);
            same(bs.gear, b->gear, "gear", 0, i, misses);
        }
    }
    EXPECT_EQ(misses, 0);
}

// The whole loop: C controller + C car versus C++ controller + C++ car.
TEST(BackToBack, ClosedLoopMatchesC) {
    struct Scenario {
        double start_kph, set_kph, grade_pct, seconds;
    };
    const Scenario scenarios[] = {{30.0, 80.0, 0.0, 40.0}, {100.0, 100.0, 6.0, 40.0}, {110.0, 60.0, 0.0, 35.0},
                                  {90.0, 90.0, -5.0, 40.0}};
    int misses = 0;
    int seq = 0;
    for (const Scenario& sc : scenarios) {
        const vehicle_params_t p = vehicle_default_params();
        vehicle_model_t c_car{};
        vehicle_init(&c_car, &p);
        c_car.s.speed_mps = sc.start_kph / 3.6;
        cruise_ctrl_t c_cc{};
        cruise_init(&c_cc);
        VehicleModel car;
        car.set_speed_kph(sc.start_kph);
        CruiseController cc;
        const int steps = static_cast<int>(sc.seconds / 0.01 + 0.5);
        for (int step = 0; step < steps; ++step) {
            cruise_inputs_t cin{};
            cin.speed_kph = vehicle_speed_kph(&c_car);
            cin.speed_valid = true;
            cin.cruise_switch_on = true;
            cin.driver_set_speed_kph = sc.set_kph;
            cin.ignition_on = true;
            cin.gear = GEAR_D;
            cin.body_valid = true;
            cruise_outputs_t cout_{};
            cruise_step(&c_cc, &cin, &cout_, 0.01);
            vehicle_inputs_t vin{cout_.throttle_pct, cout_.brake_pct, sc.grade_pct};
            vehicle_step(&c_car, &vin, 0.01);

            CruiseInputs in;
            in.speed_kph = car.speed_kph();
            in.speed_valid = true;
            in.cruise_switch_on = true;
            in.driver_set_speed_kph = sc.set_kph;
            in.ignition_on = true;
            in.gear = Gear::D;
            in.body_valid = true;
            const CruiseOutputs out = cc.step(in, 0.01);
            car.step(VehicleInputs{out.throttle_pct, out.brake_pct, sc.grade_pct}, 0.01);
            same(vehicle_speed_kph(&c_car), car.speed_kph(), "closed-loop speed", seq, step, misses);
        }
        ++seq;
    }
    EXPECT_EQ(misses, 0);
    std::printf("[ b2b ] %llu values compared between C and C++, %s\n", static_cast<unsigned long long>(g_compared),
                misses == 0 ? "all identical" : "DIFFERENCES FOUND");
}

}  // namespace
}  // namespace vecu
