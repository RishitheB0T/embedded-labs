// cruise_controller.cpp - state machine + PID, same logic as cruise_control.c.
//
//   OFF ----(switch on, ignition on, gear D, no brake)----> ACTIVE
//   ACTIVE --(brake | switch off | gear not D)------------> OFF
//   any ----(sensor fault)--------------------------------> FAULT
//   FAULT --(driver switches cruise off, data OK again)---> OFF
#include "vecu/cruise_controller.hpp"

#include <algorithm>
#include <cmath>

namespace vecu {

CruiseController::CruiseController(const CruiseCalibration& cal) noexcept
    : cal_(cal), pid_(cal.gains, Limits{-100.0, 100.0}) {}

std::uint8_t CruiseController::detect_faults(const CruiseInputs& in) noexcept {
    std::uint8_t faults = 0U;
    if (!in.speed_valid) {
        faults = static_cast<std::uint8_t>(faults | in.speed_fault_flags);
    } else {
        // Plausibility: a car cannot change speed by 3 km/h in 10 ms.
        if (has_prev_speed_ && std::fabs(in.speed_kph - prev_speed_kph_) > cal_.max_jump_kph) {
            faults = static_cast<std::uint8_t>(faults | fault::kSpeedImplausible);
        }
        prev_speed_kph_ = in.speed_kph;
        has_prev_speed_ = true;
    }
    return faults;
}

CruiseOutputs CruiseController::step(const CruiseInputs& in, double dt_s) noexcept {
    const std::uint8_t faults = detect_faults(in);
    if (!in.cruise_switch_on) {
        cancel_latch_ = false;
    }

    const bool can_engage = in.cruise_switch_on && !cancel_latch_ && !in.brake_pedal && in.body_valid &&
                            in.ignition_on && in.gear == Gear::D && in.speed_valid;
    const double set_kph = std::clamp(in.driver_set_speed_kph, cal_.min_set_kph, cal_.max_set_kph);

    // -------- state transitions --------
    switch (state_) {
        case CruiseState::Off:
            if (faults != 0U) {
                state_ = CruiseState::Fault;
                latched_faults_ = faults;
            } else if (can_engage) {
                state_ = CruiseState::Active;
                target_kph_ = in.speed_kph;  // start the ramp from where we are
                pid_.reset(0.0);
            } else {
                // stay OFF
            }
            break;
        case CruiseState::Active:
            if (faults != 0U) {
                state_ = CruiseState::Fault;
                latched_faults_ = faults;
            } else if (in.brake_pedal) {
                state_ = CruiseState::Off;
                cancel_latch_ = true;
            } else if (!can_engage) {
                state_ = CruiseState::Off;
            } else {
                // stay ACTIVE
            }
            break;
        case CruiseState::Fault:
        default:  // the last clause is default (AUTOSAR M6-4-6)
            latched_faults_ = static_cast<std::uint8_t>(latched_faults_ | faults);
            if (!in.cruise_switch_on && faults == 0U && in.speed_valid) {
                state_ = CruiseState::Off;
                latched_faults_ = 0U;
            }
            break;
    }

    // -------- outputs --------
    CruiseOutputs out;
    if (state_ == CruiseState::Active) {
        // Move the target toward the set speed gently (rate limiter).
        const double step = cal_.ramp_kph_per_s * dt_s;
        const double prev_target = target_kph_;
        if (target_kph_ < set_kph) {
            target_kph_ = std::fmin(target_kph_ + step, set_kph);
        } else {
            target_kph_ = std::fmax(target_kph_ - step, set_kph);
        }
        // Feedforward: the effort the planned acceleration needs, added now
        // instead of waiting for an error to build up.
        const double planned_accel_mps2 = (target_kph_ - prev_target) / 3.6 / dt_s;
        const double ff = cal_.ff_pct_per_mps2 * planned_accel_mps2;

        double effort = pid_.update(target_kph_, in.speed_kph, dt_s) + ff;
        effort = std::clamp(effort, -100.0, 100.0);
        if (effort >= 0.0) {
            out.throttle_pct = effort;
        } else {
            out.brake_pct = -effort * cal_.brake_gain;
        }
    }

    out.state = state_;
    out.set_speed_kph = set_kph;
    out.target_kph = target_kph_;
    out.fault_flags = (state_ == CruiseState::Fault) ? latched_faults_ : std::uint8_t{0U};
    return out;
}

}  // namespace vecu
