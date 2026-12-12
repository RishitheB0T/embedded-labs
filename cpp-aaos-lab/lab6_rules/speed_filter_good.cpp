// lab6_rules/speed_filter_good.cpp - the same jobs as speed_filter_bad.cpp,
// written the way automotive C++ rules ask. The comments name the rule
// that each change satisfies (AUTOSAR C++14 numbering).
#include "speed_filter_good.hpp"

namespace lab6 {

double MovingAverage::apply(double v) noexcept {  // `override` in the header (A10-3-1)
    buf_[pos_] = v;                               // std::array: no malloc, no new (A18-5-1, A18-5-2)
    pos_ = (pos_ + 1U) % kWindow;
    if (count_ < kWindow) {
        ++count_;
    }
    double sum = 0.0;
    for (std::size_t i = 0U; i < count_; ++i) {
        sum += buf_[i];
    }
    return sum / static_cast<double>(count_);  // the conversion is written out (no C-style cast, A5-2-2)
}

std::int32_t gear_to_android(GearPos g) noexcept {
    switch (g) {
        case GearPos::Park:
            return kAndroidGearPark;  // named constants, not magic numbers
        case GearPos::Drive:
            return kAndroidGearDrive;
        case GearPos::Reverse:
            return kAndroidGearReverse;
        case GearPos::Neutral:
            return kAndroidGearNeutral;
        default:  // the last clause is default (M6-4-6)
            return kAndroidGearUnknown;
    }
}

std::int32_t send_with_retry(std::int32_t tries, bool (*try_send)()) {
    while (tries > 0) {  // a loop instead of goto (A6-6-1)
        if (try_send()) {
            break;
        }
        --tries;
    }
    return tries;
}

std::optional<std::uint8_t> speed_to_byte(double kph) noexcept {
    constexpr double kMaxByte = 255.0;
    const double raw = kph * 2.0;
    if (!(raw >= 0.0) || raw > kMaxByte) {  // out of range: say so instead of wrapping (M5-0-6, A4-7-1)
        return std::nullopt;
    }
    return static_cast<std::uint8_t>(raw);
}

}  // namespace lab6
