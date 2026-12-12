// com.cpp - same rules as virtual-ecu/ecu/bsw/com.c.
#include "vecu/com.hpp"

#include <chrono>

namespace vecu {

void Com::on_speed_frame(const CanFrame& f, std::uint32_t now_ms) noexcept {
    const auto m = VehicleSpeed::decode(f);
    if (!m) {  // checksum failed
        ++stats_.rx_e2e_errors;
        ++speed_.e2e_error_run;
        return;
    }
    // Alive counter: a counter that does not move means a stuck sender.
    if (speed_.ever_received && m->counter == speed_.last_counter) {
        ++stats_.rx_e2e_errors;
        ++speed_.e2e_error_run;
        return;
    }
    speed_.e2e_error_run = 0U;
    speed_.last_counter = m->counter;
    speed_.msg = *m;
    speed_.last_rx_ms = now_ms;
    speed_.ever_received = true;
}

void Com::main_function_rx(std::uint32_t now_ms) {
    while (const auto f = bus_.receive(std::chrono::milliseconds{0})) {
        ++stats_.rx_frames;
        switch (f->id) {
            case msg_id::kVehicleSpeed:
                on_speed_frame(*f, now_ms);
                break;
            case msg_id::kDriverCmd:
                if (const auto d = DriverCmd::decode(*f)) {
                    driver_ = *d;
                }
                break;
            case msg_id::kBodyStatus:
                if (const auto b = BodyStatus::decode(*f)) {
                    body_.msg = *b;
                    body_.last_rx_ms = now_ms;
                    body_.ever_received = true;
                }
                break;
            default:  // not for us: a real CAN controller filters these in hardware
                break;
        }
    }
}

CruiseInputs Com::read_inputs(std::uint32_t now_ms) const noexcept {
    CruiseInputs in;
    const bool timeout = !speed_.ever_received || (now_ms - speed_.last_rx_ms) > kSpeedTimeoutMs;
    const bool e2e_bad = speed_.e2e_error_run >= kE2eMaxErrors;
    in.speed_kph = speed_.msg.speed_kph;
    in.speed_valid = !timeout && !e2e_bad;
    in.speed_fault_flags = static_cast<std::uint8_t>(((timeout && speed_.ever_received) ? fault::kSpeedTimeout : 0U) |
                                                     (e2e_bad ? fault::kSpeedE2E : 0U));
    in.cruise_switch_on = driver_.cruise_on;
    in.brake_pedal = driver_.brake_pedal;
    in.driver_set_speed_kph = driver_.set_speed_kph;
    in.body_valid = body_.ever_received && (now_ms - body_.last_rx_ms) <= kBodyTimeoutMs;
    in.ignition_on = body_.msg.ignition_on;
    in.gear = static_cast<Gear>(body_.msg.gear);
    return in;
}

void Com::send(const CanFrame& f) {
    if (bus_.send(f)) {
        ++stats_.tx_frames;
    } else {
        ++stats_.tx_errors;
    }
}

void Com::send_actuator(double throttle_pct, double brake_pct) {
    ActuatorCmd m;
    m.throttle_pct = throttle_pct;
    m.brake_pct = brake_pct;
    m.counter = tx_counter_;
    tx_counter_ = static_cast<std::uint8_t>((tx_counter_ + 1U) & 0x0FU);
    send(m.encode());
}

void Com::send_status(const CruiseOutputs& out) {
    CruiseStatus m;
    m.state = static_cast<std::uint8_t>(out.state);
    m.set_speed_kph = out.set_speed_kph;
    m.fault_flags = out.fault_flags;
    send(m.encode());
}

}  // namespace vecu
