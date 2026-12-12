// vehicle_model.cpp - same physics as virtual-ecu/plant/vehicle_model.c.
#include "vecu/vehicle_model.hpp"

#include <algorithm>
#include <cmath>

namespace vecu {
namespace {
constexpr double kGravity = 9.81;
}

void VehicleModel::step(const VehicleInputs& in, double dt_s) noexcept {
    const double throttle = std::clamp(in.throttle_pct, 0.0, 100.0) / 100.0;
    const double brake = std::clamp(in.brake_pct, 0.0, 100.0) / 100.0;

    // 1. Engine lag: the real force moves part of the way to the command.
    const double force_cmd = throttle * p_.max_drive_force_n;
    const double alpha = dt_s / (p_.engine_tau_s + dt_s);
    s_.drive_force_n += alpha * (force_cmd - s_.drive_force_n);

    // 2. Resisting forces.
    const double v = s_.speed_mps;
    const double theta = std::atan(in.grade_pct / 100.0);
    const double f_drag = 0.5 * p_.air_density * p_.drag_coeff_area * v * v;
    const double f_roll = (v > 0.01) ? p_.rolling_coeff * p_.mass_kg * kGravity * std::cos(theta) : 0.0;
    const double f_grade = p_.mass_kg * kGravity * std::sin(theta);
    const double f_brake = (v > 0.01) ? brake * p_.max_brake_force_n : 0.0;

    // 3. Newton: a = F / m.
    const double f_net = s_.drive_force_n - f_drag - f_roll - f_grade - f_brake;
    double a = f_net / p_.mass_kg;

    // 4. Euler step: new = old + rate * dt. The car cannot roll backwards here.
    double v_new = v + a * dt_s;
    if (v_new < 0.0) {
        v_new = 0.0;
        a = (v_new - v) / dt_s;
    }
    s_.distance_m += 0.5 * (v + v_new) * dt_s;
    s_.speed_mps = v_new;
    s_.accel_mps2 = a;
}

}  // namespace vecu
