// pid.cpp - same arithmetic as virtual-ecu/ecu/app/pid.c, in the same order.
#include "vecu/pid.hpp"

#include <algorithm>

namespace vecu {

Pid::Pid(PidGains gains, Limits output) noexcept : gains_(gains), out_(output) { reset(0.0); }

void Pid::reset(double initial_output) noexcept {
    integral_ = std::clamp(initial_output, out_.min, out_.max);
    prev_measurement_ = 0.0;
    d_filtered_ = 0.0;
    has_prev_ = false;
}

double Pid::update(double setpoint, double measurement, double dt_s) noexcept {
    const double dt = (dt_s <= 0.0) ? 1e-3 : dt_s;
    const double error = setpoint - measurement;

    const double p = gains_.kp * error;

    // D on the measurement (not the error): no spike when the target jumps.
    double d = 0.0;
    if (has_prev_) {
        const double raw = -(measurement - prev_measurement_) / dt;
        const double a = dt / (d_filter_tau_s_ + dt);  // low-pass filter
        d_filtered_ += a * (raw - d_filtered_);
        d = gains_.kd * d_filtered_;
    }
    prev_measurement_ = measurement;
    has_prev_ = true;

    // I with anti-windup: stop filling the bucket while the output is
    // already pinned at its limit in the same direction.
    const double candidate = integral_ + gains_.ki * error * dt;
    const double unsat = p + candidate + d;
    const bool pushing_high = unsat > out_.max && error > 0.0;
    const bool pushing_low = unsat < out_.min && error < 0.0;
    if (!pushing_high && !pushing_low) {
        integral_ = candidate;
    }
    integral_ = std::clamp(integral_, out_.min, out_.max);

    return std::clamp(p + integral_ + d, out_.min, out_.max);
}

}  // namespace vecu
