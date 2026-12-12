// lab3_templates/units.hpp - numbers that know their unit.
//
// Plain idea: a speed in km/h and a speed in m/s are both "double", so the
// compiler happily lets you pass one where the other was meant. Car software
// mixes units all the time: CAN sends km/h, Android's Vehicle HAL wants m/s.
// Wrap each unit in its own tiny type and the mix-up becomes a compile error.
//
// This uses a template with a "tag": Quantity<KphTag> and Quantity<MpsTag> are
// two different types made from one recipe. At run time each is just a double:
// no extra memory, no extra time. The checking happens only while compiling.
#pragma once

template <typename Tag>
class Quantity {
public:
    constexpr explicit Quantity(double value) noexcept : value_(value) {}
    [[nodiscard]] constexpr double value() const noexcept { return value_; }

    constexpr Quantity operator+(Quantity other) const noexcept { return Quantity{value_ + other.value_}; }
    constexpr Quantity operator-(Quantity other) const noexcept { return Quantity{value_ - other.value_}; }
    constexpr bool operator<(Quantity other) const noexcept { return value_ < other.value_; }
    constexpr bool operator==(Quantity other) const noexcept { return value_ == other.value_; }

private:
    double value_;
};

struct KphTag {};
struct MpsTag {};
using Kph = Quantity<KphTag>;  // kilometres per hour
using Mps = Quantity<MpsTag>;  // metres per second

// The ONLY doors between the two units:
constexpr Mps to_mps(Kph v) noexcept { return Mps{v.value() / 3.6}; }
constexpr Kph to_kph(Mps v) noexcept { return Kph{v.value() * 3.6}; }

// User-defined literals: write 80.0_kph instead of Kph{80.0}.
constexpr Kph operator""_kph(long double v) noexcept { return Kph{static_cast<double>(v)}; }
constexpr Mps operator""_mps(long double v) noexcept { return Mps{static_cast<double>(v)}; }

// constexpr functions run at COMPILE time when they can. These checks cost
// nothing at run time; if one were false, the program would not even build.
static_assert(to_mps(36.0_kph).value() == 10.0, "36 km/h is 10 m/s");
static_assert(sizeof(Kph) == sizeof(double), "a Kph is just a double in memory");
