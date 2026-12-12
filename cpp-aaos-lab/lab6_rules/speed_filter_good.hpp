// lab6_rules/speed_filter_good.hpp - declarations for the rule-following version.
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>

namespace lab6 {

enum class GearPos : std::uint8_t { Park, Reverse, Neutral, Drive };  // scoped enum (A7-2-3)

// Android's VehicleGear values (android.car.VehicleGear), as named constants.
constexpr std::int32_t kAndroidGearUnknown = 0x0000;
constexpr std::int32_t kAndroidGearNeutral = 0x0001;
constexpr std::int32_t kAndroidGearReverse = 0x0002;
constexpr std::int32_t kAndroidGearPark = 0x0004;
constexpr std::int32_t kAndroidGearDrive = 0x0008;

class Filter {
public:
    virtual ~Filter() = default;
    virtual double apply(double v) noexcept = 0;

protected:  // stops copying through a Filter& (slicing)
    Filter() = default;
    Filter(const Filter&) = default;
    Filter& operator=(const Filter&) = default;
    Filter(Filter&&) = default;
    Filter& operator=(Filter&&) = default;
};

// Rule of zero: no destructor, no copy code. std::array copies itself correctly.
class MovingAverage final : public Filter {
public:
    static constexpr std::size_t kWindow = 8U;  // fixed size, known at compile time
    double apply(double v) noexcept override;

private:
    std::array<double, kWindow> buf_{};
    std::size_t pos_ = 0U;
    std::size_t count_ = 0U;  // fixed, stated width (A3-9-1)
};

[[nodiscard]] std::int32_t gear_to_android(GearPos g) noexcept;
[[nodiscard]] std::int32_t send_with_retry(std::int32_t tries, bool (*try_send)());
[[nodiscard]] std::optional<std::uint8_t> speed_to_byte(double kph) noexcept;

}  // namespace lab6
