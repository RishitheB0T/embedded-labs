// types.hpp - the vocabulary of Android's Vehicle HAL (VHAL), in small C++.
//
// Plain idea: Android Automotive does not read CAN frames. It reads
// PROPERTIES: named values such as "vehicle speed" or "selected gear". The
// VHAL is the translator between the car's networks and those properties.
// Every property has a 32-bit ID, and the ID itself says what kind of value
// it is. The numbers below are the real ones from AOSP
// (hardware/interfaces/automotive/vehicle), so 0x11600207 here is exactly
// the PERF_VEHICLE_SPEED an Android app asks for.
//
//   ID = group | area type | value type | unique number
//   0x11600207 = 0x10000000 SYSTEM | 0x01000000 GLOBAL | 0x00600000 FLOAT | 0x0207
#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace minivhal {

enum class PropGroup : std::uint32_t { System = 0x10000000U, Vendor = 0x20000000U };
enum class AreaType : std::uint32_t {
    Global = 0x01000000U, Window = 0x03000000U, Mirror = 0x04000000U,
    Seat = 0x05000000U, Door = 0x06000000U, Wheel = 0x07000000U
};
enum class ValueType : std::uint32_t {
    String = 0x00100000U, Boolean = 0x00200000U, Int32 = 0x00400000U, Int32Vec = 0x00410000U,
    Int64 = 0x00500000U, Int64Vec = 0x00510000U, Float = 0x00600000U, FloatVec = 0x00610000U,
    Bytes = 0x00700000U, Mixed = 0x00E00000U
};

constexpr std::uint32_t kGroupMask = 0xF0000000U;
constexpr std::uint32_t kAreaMask = 0x0F000000U;
constexpr std::uint32_t kTypeMask = 0x00FF0000U;
constexpr std::uint32_t kUniqueMask = 0x0000FFFFU;

// Builds an ID at COMPILE time (constexpr), like AOSP's "0x0207 | SYSTEM | FLOAT | GLOBAL".
constexpr std::int32_t make_prop_id(PropGroup g, AreaType a, ValueType t, std::uint16_t unique) noexcept {
    return static_cast<std::int32_t>(static_cast<std::uint32_t>(g) | static_cast<std::uint32_t>(a) |
                                     static_cast<std::uint32_t>(t) | unique);
}
constexpr std::uint32_t bits(std::int32_t prop) noexcept { return static_cast<std::uint32_t>(prop); }
constexpr PropGroup group_of(std::int32_t prop) noexcept { return static_cast<PropGroup>(bits(prop) & kGroupMask); }
constexpr AreaType area_of(std::int32_t prop) noexcept { return static_cast<AreaType>(bits(prop) & kAreaMask); }
constexpr ValueType type_of(std::int32_t prop) noexcept { return static_cast<ValueType>(bits(prop) & kTypeMask); }
constexpr std::uint16_t unique_of(std::int32_t prop) noexcept { return static_cast<std::uint16_t>(bits(prop) & kUniqueMask); }

// ---- Standard properties used here (values from AOSP) ----------------------
namespace prop {
constexpr std::int32_t INFO_MAKE = make_prop_id(PropGroup::System, AreaType::Global, ValueType::String, 0x0101U);
constexpr std::int32_t PERF_ODOMETER = make_prop_id(PropGroup::System, AreaType::Global, ValueType::Float, 0x0204U);
constexpr std::int32_t PERF_VEHICLE_SPEED = make_prop_id(PropGroup::System, AreaType::Global, ValueType::Float, 0x0207U);
constexpr std::int32_t GEAR_SELECTION = make_prop_id(PropGroup::System, AreaType::Global, ValueType::Int32, 0x0400U);
constexpr std::int32_t IGNITION_STATE = make_prop_id(PropGroup::System, AreaType::Global, ValueType::Int32, 0x0409U);
// Vendor properties: a carmaker's own signals. Same ID scheme, VENDOR group.
constexpr std::int32_t VENDOR_CRUISE_STATE = make_prop_id(PropGroup::Vendor, AreaType::Global, ValueType::Int32, 0x0101U);
constexpr std::int32_t VENDOR_CRUISE_SET_SPEED = make_prop_id(PropGroup::Vendor, AreaType::Global, ValueType::Float, 0x0102U);
constexpr std::int32_t VENDOR_CRUISE_REQUEST = make_prop_id(PropGroup::Vendor, AreaType::Global, ValueType::Int32, 0x0110U);
}  // namespace prop

// The compiler checks our bit arithmetic against the published numbers.
static_assert(prop::PERF_VEHICLE_SPEED == 0x11600207, "PERF_VEHICLE_SPEED");
static_assert(prop::PERF_ODOMETER == 0x11600204, "PERF_ODOMETER");
static_assert(prop::GEAR_SELECTION == 0x11400400, "GEAR_SELECTION");
static_assert(prop::IGNITION_STATE == 0x11400409, "IGNITION_STATE");
static_assert(prop::INFO_MAKE == 0x11100101, "INFO_MAKE");

// android.car.VehicleGear values (bit flags: one bit per gear).
namespace gear {
constexpr std::int32_t kUnknown = 0x0000, kNeutral = 0x0001, kReverse = 0x0002, kPark = 0x0004, kDrive = 0x0008;
}
// VehicleIgnitionState values.
namespace ignition {
constexpr std::int32_t kUndefined = 0, kLock = 1, kOff = 2, kAcc = 3, kOn = 4, kStart = 5;
}

enum class ChangeMode : std::int32_t { Static = 0, OnChange = 1, Continuous = 2 };
enum class Access : std::int32_t { None = 0, Read = 1, Write = 2, ReadWrite = 3 };
enum class PropStatus : std::int32_t { Available = 0, Unavailable = 1, Error = 2 };
enum class StatusCode : std::int32_t { Ok = 0, TryAgain = 1, InvalidArg = 2, NotAvailable = 3, AccessDenied = 4, InternalError = 5 };

struct PropConfig {
    std::int32_t prop = 0;
    Access access = Access::None;
    ChangeMode change_mode = ChangeMode::Static;
    float min_sample_rate_hz = 0.0F;  // only for CONTINUOUS properties
    float max_sample_rate_hz = 0.0F;
    const char* name = "";
};

// Like AOSP's RawPropValues: one bag with a slot for each kind of value.
struct RawPropValues {
    std::vector<std::int32_t> int32_values;
    std::vector<float> float_values;
    std::vector<std::int64_t> int64_values;
    std::string string_value;
    bool operator==(const RawPropValues& o) const {
        return int32_values == o.int32_values && float_values == o.float_values && int64_values == o.int64_values &&
               string_value == o.string_value;
    }
};

struct VehiclePropValue {
    std::int64_t timestamp_ns = 0;  // when the value was measured
    std::int32_t area_id = 0;       // 0 for GLOBAL properties
    std::int32_t prop = 0;
    PropStatus status = PropStatus::Available;
    RawPropValues value;
};

[[nodiscard]] bool can_read(Access a) noexcept;
[[nodiscard]] bool can_write(Access a) noexcept;
[[nodiscard]] const char* to_string(Access a) noexcept;
[[nodiscard]] const char* to_string(ChangeMode m) noexcept;
[[nodiscard]] const char* to_string(PropStatus s) noexcept;
[[nodiscard]] const char* to_string(StatusCode c) noexcept;
[[nodiscard]] const char* to_string(ValueType t) noexcept;

}  // namespace minivhal
