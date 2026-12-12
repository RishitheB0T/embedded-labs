"""
pid.py - the PID controller in Python, line for line the same as virtual-ecu/ecu/app/pid.c.

Plain idea: three ways to decide how hard to push.
  P (present): push in proportion to the error now.
  I (past):    add up the error over time; push harder the longer you have been off.
  D (future):  look at how fast the speed is changing and ease off early.

    output = Kp * error + (sum of Ki * error * dt) + Kd * (rate of change)

Java bridge: an object with three tuning fields and one method
double update(double target, double measured, double dt).
"""


def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


class PID:
    def __init__(self, kp, ki, kd=0.0, out_min=-100.0, out_max=100.0, d_filter_tau_s=0.1,
                 anti_windup="conditional"):
        """anti_windup: 'conditional' (virtual-ecu: stop adding while saturated),
        'clamp' (only cap the I bucket at the output limits) or 'none'."""
        self.kp, self.ki, self.kd = kp, ki, kd
        self.out_min, self.out_max = out_min, out_max
        self.d_filter_tau_s = d_filter_tau_s
        self.anti_windup = anti_windup
        self.reset(0.0)

    def reset(self, initial_output=0.0):
        """Start with the I bucket holding initial_output ('bumpless transfer': no jerk on engage)."""
        self.integral = clamp(initial_output, self.out_min, self.out_max)
        self.prev_measurement = 0.0
        self.d_filtered = 0.0
        self.has_prev = False

    def update(self, setpoint, measurement, dt):
        error = setpoint - measurement
        p = self.kp * error

        # D on the measurement, not the error, so a jump in the target does not kick.
        d = 0.0
        if self.has_prev:
            raw = -(measurement - self.prev_measurement) / dt
            a = dt / (self.d_filter_tau_s + dt)        # low-pass filter; tau = 0 means no filter
            self.d_filtered += a * (raw - self.d_filtered)
            d = self.kd * self.d_filtered
        self.prev_measurement = measurement
        self.has_prev = True

        candidate = self.integral + self.ki * error * dt
        if self.anti_windup == "none":
            self.integral = candidate
        elif self.anti_windup == "clamp":
            self.integral = clamp(candidate, self.out_min, self.out_max)
        else:
            unsat = p + candidate + d
            pushing_high = unsat > self.out_max and error > 0.0
            pushing_low = unsat < self.out_min and error < 0.0
            if not pushing_high and not pushing_low:
                self.integral = candidate
            self.integral = clamp(self.integral, self.out_min, self.out_max)

        return clamp(p + self.integral + d, self.out_min, self.out_max)
