// cruise_controller.hpp - the cruise SWC, ported from cruise_control.h/.c.
//
// What changed from C, and why it matters in a car:
//   - #define CRUISE_OFF 0 ...      -> enum class CruiseState. A plain number
//     can be mixed up with anything; an enum class can't (AUTOSAR A7-2-3).
//   - #define calibration values    -> a CruiseCalibration struct with
//     defaults. Tests and variants can pass different values, no recompiling.
//   - cruise_step(&cc, &in, &out, dt) -> Outputs step(const Inputs&, dt):
//     inputs by const reference (read-only, no copy), outputs returned by
//     value (the compiler builds them straight in the caller's variable).
#pragma once

#include <cstdint>

#include "vecu/pid.hpp"

namespace vecu {

enum class CruiseState : std::uint8_t { Off = 0U, Active = 1U, Fault = 2U };
enum class Gear : std::uint8_t { P = 0U, R = 1U, N = 2U, D = 3U };

namespace fault {
constexpr std::uint8_t kSpeedTimeout = 0x01U;      // speed message stopped arriving
constexpr std::uint8_t kSpeedE2E = 0x02U;          // bad checksum or frozen counter
constexpr std::uint8_t kSpeedImplausible = 0x04U;  // jump faster than physics allows
}  // namespace fault

struct CruiseInputs {
    double speed_kph = 0.0;
    bool speed_valid = false;
    std::uint8_t speed_fault_flags = 0U;
    bool cruise_switch_on = false;
    bool brake_pedal = false;
    double driver_set_speed_kph = 0.0;
    bool ignition_on = false;
    Gear gear = Gear::P;
    bool body_valid = false;
};

struct CruiseOutputs {
    double throttle_pct = 0.0;
    double brake_pct = 0.0;
    CruiseState state = CruiseState::Off;
    double set_speed_kph = 0.0;
    double target_kph = 0.0;
    std::uint8_t fault_flags = 0U;
};

struct CruiseCalibration {
    double min_set_kph = 30.0;
    double max_set_kph = 150.0;
    double ramp_kph_per_s = 6.0;    // how fast the target moves toward the set speed
    double brake_gain = 0.4;        // PID -100..0 maps to brake 0..40 %
    double max_jump_kph = 3.0;      // more than 3 km/h in one 10 ms step is impossible
    double ff_pct_per_mps2 = 30.0;  // feedforward effort per m/s^2 of planned acceleration
    PidGains gains{8.0, 1.6, 0.6};  // tuned with the SIL test
};

class CruiseController {
public:
    explicit CruiseController(const CruiseCalibration& cal = CruiseCalibration{}) noexcept;

    // Called every dt_s seconds (10 ms on our ECU). Pure logic: no I/O inside.
    [[nodiscard]] CruiseOutputs step(const CruiseInputs& in, double dt_s) noexcept;

    [[nodiscard]] CruiseState state() const noexcept { return state_; }

private:
    [[nodiscard]] std::uint8_t detect_faults(const CruiseInputs& in) noexcept;

    CruiseCalibration cal_;
    Pid pid_;
    CruiseState state_ = CruiseState::Off;
    bool cancel_latch_ = false;  // set by the brake; cleared when the switch goes off
    double target_kph_ = 0.0;    // the ramped setpoint
    double prev_speed_kph_ = 0.0;
    bool has_prev_speed_ = false;
    std::uint8_t latched_faults_ = 0U;
};

}  // namespace vecu
