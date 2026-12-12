// messages.hpp - the virtual-ecu CAN dictionary, ported from can_messages.h.
//
// What changed from the C version:
//   C:   bool decode_vehicle_speed(const can_frame_t *f, msg_vehicle_speed_t *out);
//   C++: static std::optional<VehicleSpeed> decode(const CanFrame& f);
// The C function returns a flag AND writes through a pointer; forgetting to
// check the flag means reading garbage. std::optional puts both in one value:
// you cannot reach the speed without first asking "is there one?".
//
// Byte layouts, scales and checksums are exactly those of vehicle.dbc, so
// this C++ code talks to the C plant, C restbus and Python tools unchanged.
#pragma once

#include <cstdint>
#include <optional>

#include "vecu/can_frame.hpp"

namespace vecu {

namespace msg_id {
constexpr std::uint32_t kVehicleSpeed = 0x100U;  // plant -> all, every 10 ms
constexpr std::uint32_t kVehicleOdo = 0x101U;    // plant -> all, every 100 ms
constexpr std::uint32_t kActuatorCmd = 0x200U;   // ECU -> plant, every 10 ms
constexpr std::uint32_t kCruiseStatus = 0x210U;  // ECU -> all, every 100 ms
constexpr std::uint32_t kDriverCmd = 0x300U;     // driver -> ECU, on change
constexpr std::uint32_t kBodyStatus = 0x320U;    // body ECU (restbus) -> all, every 100 ms
}  // namespace msg_id

// XOR checksum of bytes 0..6 starting from 0xA5 (same as msg_checksum in C).
[[nodiscard]] std::uint8_t checksum(const CanFrame& f) noexcept;

struct VehicleSpeed {
    double speed_kph = 0.0;   // scale 0.01, 0..655.35
    double accel_mps2 = 0.0;  // scale 0.01, signed
    double grade_pct = 0.0;   // scale 0.1, signed
    std::uint8_t counter = 0U;
    [[nodiscard]] CanFrame encode() const noexcept;
    [[nodiscard]] static std::optional<VehicleSpeed> decode(const CanFrame& f) noexcept;
};

struct VehicleOdo {
    double distance_m = 0.0;  // scale 0.1
    [[nodiscard]] CanFrame encode() const noexcept;
    [[nodiscard]] static std::optional<VehicleOdo> decode(const CanFrame& f) noexcept;
};

struct ActuatorCmd {
    double throttle_pct = 0.0;  // scale 0.1, 0..100
    double brake_pct = 0.0;     // scale 0.1, 0..100
    std::uint8_t counter = 0U;
    [[nodiscard]] CanFrame encode() const noexcept;
    [[nodiscard]] static std::optional<ActuatorCmd> decode(const CanFrame& f) noexcept;
};

struct CruiseStatus {
    std::uint8_t state = 0U;  // 0 OFF, 1 ACTIVE, 2 FAULT
    double set_speed_kph = 0.0;
    std::uint8_t fault_flags = 0U;
    [[nodiscard]] CanFrame encode() const noexcept;
    [[nodiscard]] static std::optional<CruiseStatus> decode(const CanFrame& f) noexcept;
};

struct DriverCmd {
    bool cruise_on = false;
    bool brake_pedal = false;
    double set_speed_kph = 0.0;
    [[nodiscard]] CanFrame encode() const noexcept;
    [[nodiscard]] static std::optional<DriverCmd> decode(const CanFrame& f) noexcept;
};

struct BodyStatus {
    bool ignition_on = false;
    std::uint8_t gear = 0U;  // 0 P, 1 R, 2 N, 3 D (virtual-ecu numbering)
    [[nodiscard]] CanFrame encode() const noexcept;
    [[nodiscard]] static std::optional<BodyStatus> decode(const CanFrame& f) noexcept;
};

}  // namespace vecu
