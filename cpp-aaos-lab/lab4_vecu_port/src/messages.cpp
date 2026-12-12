// messages.cpp - encode and decode, byte for byte the same as can_messages.h.
#include "vecu/messages.hpp"

#include <cmath>
#include <cstddef>

namespace vecu {
namespace {

// Helpers in an unnamed namespace are private to this file (C: `static`).
constexpr void put_u16(CanFrame& f, std::size_t at, std::uint16_t v) noexcept {
    f.data[at] = static_cast<std::uint8_t>(v & 0xFFU);
    f.data[at + 1U] = static_cast<std::uint8_t>(v >> 8U);
}
constexpr std::uint16_t get_u16(const CanFrame& f, std::size_t at) noexcept {
    return static_cast<std::uint16_t>(f.data[at] | (f.data[at + 1U] << 8U));
}
constexpr void put_u32(CanFrame& f, std::size_t at, std::uint32_t v) noexcept {
    put_u16(f, at, static_cast<std::uint16_t>(v & 0xFFFFU));
    put_u16(f, at + 2U, static_cast<std::uint16_t>(v >> 16U));
}
constexpr std::uint32_t get_u32(const CanFrame& f, std::size_t at) noexcept {
    return static_cast<std::uint32_t>(get_u16(f, at)) | (static_cast<std::uint32_t>(get_u16(f, at + 2U)) << 16U);
}

// Round to the nearest whole number and clamp into [lo, hi] (C: clampl).
// The C version turns NaN into an undefined cast; here NaN becomes 0.
long round_clamp(double v, long lo, long hi) noexcept {
    if (std::isnan(v)) {
        return 0L;
    }
    if (v < static_cast<double>(lo)) {
        return lo;
    }
    if (v > static_cast<double>(hi)) {
        return hi;
    }
    return static_cast<long>(v >= 0.0 ? v + 0.5 : v - 0.5);
}

// Signed 16-bit value stored in two's complement (C: (uint16_t)(int16_t)x).
std::uint16_t as_u16_signed(long v) noexcept { return static_cast<std::uint16_t>(static_cast<std::int16_t>(v)); }
double from_u16_signed(std::uint16_t raw) noexcept { return static_cast<double>(static_cast<std::int16_t>(raw)); }

}  // namespace

std::uint8_t checksum(const CanFrame& f) noexcept {
    std::uint8_t c = 0xA5U;  // non-zero start: an all-zero frame is not valid
    for (std::size_t i = 0U; i < 7U; ++i) {
        c = static_cast<std::uint8_t>(c ^ f.data[i]);
    }
    return c;
}

// ---- 0x100 VEHICLE_SPEED -------------------------------------------------
CanFrame VehicleSpeed::encode() const noexcept {
    CanFrame f;
    f.id = msg_id::kVehicleSpeed;
    f.dlc = 8U;
    put_u16(f, 0U, static_cast<std::uint16_t>(round_clamp(speed_kph * 100.0, 0L, 65535L)));
    put_u16(f, 2U, as_u16_signed(round_clamp(accel_mps2 * 100.0, -32768L, 32767L)));
    put_u16(f, 4U, as_u16_signed(round_clamp(grade_pct * 10.0, -32768L, 32767L)));
    f.data[6] = static_cast<std::uint8_t>(counter & 0x0FU);
    f.data[7] = checksum(f);
    return f;
}
std::optional<VehicleSpeed> VehicleSpeed::decode(const CanFrame& f) noexcept {
    if (f.id != msg_id::kVehicleSpeed || f.dlc != 8U || checksum(f) != f.data[7]) {
        return std::nullopt;
    }
    VehicleSpeed m;
    m.speed_kph = get_u16(f, 0U) * 0.01;
    m.accel_mps2 = from_u16_signed(get_u16(f, 2U)) * 0.01;
    m.grade_pct = from_u16_signed(get_u16(f, 4U)) * 0.1;
    m.counter = static_cast<std::uint8_t>(f.data[6] & 0x0FU);
    return m;
}

// ---- 0x101 VEHICLE_ODO ---------------------------------------------------
CanFrame VehicleOdo::encode() const noexcept {
    CanFrame f;
    f.id = msg_id::kVehicleOdo;
    f.dlc = 4U;
    put_u32(f, 0U, static_cast<std::uint32_t>(round_clamp(distance_m * 10.0, 0L, 2147483647L)));
    return f;
}
std::optional<VehicleOdo> VehicleOdo::decode(const CanFrame& f) noexcept {
    if (f.id != msg_id::kVehicleOdo || f.dlc != 4U) {
        return std::nullopt;
    }
    VehicleOdo m;
    m.distance_m = get_u32(f, 0U) * 0.1;
    return m;
}

// ---- 0x200 ACTUATOR_CMD --------------------------------------------------
CanFrame ActuatorCmd::encode() const noexcept {
    CanFrame f;  // data{} is already all zero
    f.id = msg_id::kActuatorCmd;
    f.dlc = 8U;
    put_u16(f, 0U, static_cast<std::uint16_t>(round_clamp(throttle_pct * 10.0, 0L, 1000L)));
    put_u16(f, 2U, static_cast<std::uint16_t>(round_clamp(brake_pct * 10.0, 0L, 1000L)));
    f.data[6] = static_cast<std::uint8_t>(counter & 0x0FU);
    f.data[7] = checksum(f);
    return f;
}
std::optional<ActuatorCmd> ActuatorCmd::decode(const CanFrame& f) noexcept {
    if (f.id != msg_id::kActuatorCmd || f.dlc != 8U || checksum(f) != f.data[7]) {
        return std::nullopt;
    }
    ActuatorCmd m;
    m.throttle_pct = get_u16(f, 0U) * 0.1;
    m.brake_pct = get_u16(f, 2U) * 0.1;
    m.counter = static_cast<std::uint8_t>(f.data[6] & 0x0FU);
    return m;
}

// ---- 0x210 CRUISE_STATUS -------------------------------------------------
CanFrame CruiseStatus::encode() const noexcept {
    CanFrame f;
    f.id = msg_id::kCruiseStatus;
    f.dlc = 4U;
    f.data[0] = state;
    put_u16(f, 1U, static_cast<std::uint16_t>(round_clamp(set_speed_kph * 100.0, 0L, 65535L)));  // bytes 1-2
    f.data[3] = fault_flags;
    return f;
}
std::optional<CruiseStatus> CruiseStatus::decode(const CanFrame& f) noexcept {
    if (f.id != msg_id::kCruiseStatus || f.dlc != 4U) {
        return std::nullopt;
    }
    CruiseStatus m;
    m.state = f.data[0];
    m.set_speed_kph = get_u16(f, 1U) * 0.01;
    m.fault_flags = f.data[3];
    return m;
}

// ---- 0x300 DRIVER_CMD ----------------------------------------------------
CanFrame DriverCmd::encode() const noexcept {
    CanFrame f;
    f.id = msg_id::kDriverCmd;
    f.dlc = 3U;
    f.data[0] = static_cast<std::uint8_t>((cruise_on ? 1U : 0U) | (brake_pedal ? 2U : 0U));
    put_u16(f, 1U, static_cast<std::uint16_t>(round_clamp(set_speed_kph * 100.0, 0L, 65535L)));
    return f;
}
std::optional<DriverCmd> DriverCmd::decode(const CanFrame& f) noexcept {
    if (f.id != msg_id::kDriverCmd || f.dlc != 3U) {
        return std::nullopt;
    }
    DriverCmd m;
    m.cruise_on = (f.data[0] & 1U) != 0U;
    m.brake_pedal = ((f.data[0] >> 1U) & 1U) != 0U;
    m.set_speed_kph = get_u16(f, 1U) * 0.01;
    return m;
}

// ---- 0x320 BODY_STATUS ---------------------------------------------------
CanFrame BodyStatus::encode() const noexcept {
    CanFrame f;
    f.id = msg_id::kBodyStatus;
    f.dlc = 2U;
    f.data[0] = ignition_on ? 1U : 0U;
    f.data[1] = gear;
    return f;
}
std::optional<BodyStatus> BodyStatus::decode(const CanFrame& f) noexcept {
    if (f.id != msg_id::kBodyStatus || f.dlc != 2U) {
        return std::nullopt;
    }
    BodyStatus m;
    m.ignition_on = (f.data[0] & 1U) != 0U;
    m.gear = f.data[1];
    return m;
}

}  // namespace vecu
