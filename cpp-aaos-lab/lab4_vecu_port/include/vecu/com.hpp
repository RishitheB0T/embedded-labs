// com.hpp - the ECU's post office (basic software), ported from ecu/bsw/com.c.
//
// Frames arrive at random times; Com files them into mailboxes, checks the
// alive counter and checksum (E2E), watches for silence (timeouts), and hands
// the application one tidy CruiseInputs struct per cycle.
//
// C version: file-level static variables, so there can be only ONE Com and
// tests must share it. C++ version: a class. Each test makes its own Com with
// its own fake bus, and nothing leaks from one test into the next.
#pragma once

#include <cstdint>

#include "vecu/bus.hpp"
#include "vecu/cruise_controller.hpp"
#include "vecu/messages.hpp"

namespace vecu {

struct ComStats {
    std::uint32_t rx_frames = 0U;
    std::uint32_t rx_e2e_errors = 0U;
    std::uint32_t tx_frames = 0U;
    std::uint32_t tx_errors = 0U;
};

class Com {
public:
    static constexpr std::uint32_t kSpeedTimeoutMs = 100U;
    static constexpr std::uint32_t kBodyTimeoutMs = 500U;
    static constexpr std::uint8_t kE2eMaxErrors = 3U;  // fault on the 3rd bad frame in a row

    // Com does not own the bus: it holds a reference, so the bus must live
    // longer than the Com (in main, create the bus first).
    explicit Com(Bus& bus) noexcept : bus_(bus) {}

    void main_function_rx(std::uint32_t now_ms);  // read every waiting frame, call each cycle
    [[nodiscard]] CruiseInputs read_inputs(std::uint32_t now_ms) const noexcept;
    void send_actuator(double throttle_pct, double brake_pct);
    void send_status(const CruiseOutputs& out);
    [[nodiscard]] const ComStats& stats() const noexcept { return stats_; }

private:
    void on_speed_frame(const CanFrame& f, std::uint32_t now_ms) noexcept;
    void send(const CanFrame& f);

    Bus& bus_;
    ComStats stats_;

    struct SpeedMailbox {
        VehicleSpeed msg;
        std::uint32_t last_rx_ms = 0U;
        bool ever_received = false;
        std::uint8_t last_counter = 0U;
        std::uint8_t e2e_error_run = 0U;  // bad frames in a row
    } speed_;
    DriverCmd driver_;
    struct BodyMailbox {
        BodyStatus msg;
        std::uint32_t last_rx_ms = 0U;
        bool ever_received = false;
    } body_;
    std::uint8_t tx_counter_ = 0U;
};

}  // namespace vecu
