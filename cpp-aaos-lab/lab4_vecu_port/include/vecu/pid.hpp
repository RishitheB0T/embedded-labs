// pid.hpp - the PID controller, ported from virtual-ecu/ecu/app/pid.h.
//
// C version:  a struct pid_ctrl_t plus functions pid_init(&pid, ...),
//             pid_update(&pid, ...). Anyone can poke the fields.
// C++ version: a class. The tuning and the memory (integral, last value)
//             are private; the only way in is the constructor, reset() and
//             update(). Same maths, line for line, so the results are
//             bit-identical (the back-to-back test checks this).
#pragma once

namespace vecu {

struct PidGains {
    double kp = 0.0;  // proportional: push in proportion to the error now
    double ki = 0.0;  // integral: push harder if the error has lasted
    double kd = 0.0;  // derivative: ease off if we are closing in fast
};

struct Limits {
    double min = -100.0;
    double max = 100.0;
};

class Pid {
public:
    Pid(PidGains gains, Limits output) noexcept;

    // Restart so the output starts at initial_output ("bumpless transfer").
    void reset(double initial_output) noexcept;

    // One new output. dt_s = seconds since the last call.
    [[nodiscard]] double update(double setpoint, double measurement, double dt_s) noexcept;

    [[nodiscard]] double integral() const noexcept { return integral_; }

private:
    PidGains gains_;
    Limits out_;
    double d_filter_tau_s_ = 0.1;  // smooths the D term against sensor noise
    double integral_ = 0.0;        // the "I" bucket, already multiplied by ki
    double prev_measurement_ = 0.0;
    double d_filtered_ = 0.0;
    bool has_prev_ = false;
};

}  // namespace vecu
