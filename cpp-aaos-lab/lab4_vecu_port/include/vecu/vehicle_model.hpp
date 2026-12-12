// vehicle_model.hpp - the plant (the "fake car"), ported from vehicle_model.h.
//
// Forces on the car, then Newton: a = F / m, then step forward in time.
// Parameters, state and inputs stay plain structs (a C++ struct is a class
// whose members are public by default); the model itself is a class.
#pragma once

namespace vecu {

struct VehicleParams {
    double mass_kg = 1500.0;             // vehicle + driver
    double max_drive_force_n = 5000.0;   // force at 100 % throttle
    double max_brake_force_n = 12000.0;  // force at 100 % brake
    double drag_coeff_area = 0.30 * 2.2;  // Cd * frontal area (m^2)
    double air_density = 1.2;            // kg/m^3
    double rolling_coeff = 0.012;        // tyre rolling resistance
    double engine_tau_s = 0.30;          // engine lag
};

struct VehicleState {
    double speed_mps = 0.0;
    double distance_m = 0.0;
    double accel_mps2 = 0.0;
    double drive_force_n = 0.0;
};

struct VehicleInputs {
    double throttle_pct = 0.0;  // 0..100
    double brake_pct = 0.0;     // 0..100
    double grade_pct = 0.0;     // +5 = 5 m up per 100 m
};

class VehicleModel {
public:
    explicit VehicleModel(const VehicleParams& params = VehicleParams{}) noexcept : p_(params) {}

    void step(const VehicleInputs& in, double dt_s) noexcept;  // FMI's "doStep"

    [[nodiscard]] double speed_kph() const noexcept { return s_.speed_mps * 3.6; }
    [[nodiscard]] const VehicleState& state() const noexcept { return s_; }
    void set_speed_kph(double kph) noexcept { s_.speed_mps = kph / 3.6; }

private:
    VehicleParams p_;
    VehicleState s_;
};

}  // namespace vecu
