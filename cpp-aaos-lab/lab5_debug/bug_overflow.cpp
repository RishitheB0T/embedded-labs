// bug_overflow.cpp - a number that grows past what its type can hold.
//
// Story: the odometer is kept in millimetres in a 32-bit signed int. The
// largest such int is 2,147,483,647 mm: about 2,147 km. A long drive passes
// that. In Java the value would silently wrap to a negative number; in C++
// signed overflow is UNDEFINED BEHAVIOUR: the compiler may assume it never
// happens and produce code that does anything.
//
// Catch it with: UndefinedBehaviorSanitizer (signed integer overflow).
// The fix (-DFIXED): a 64-bit type, as the AUTOSAR rule A3-9-1 suggests:
// always say how many bits you need (std::int64_t), never plain int.
#include <cstdint>
#include <cstdio>

#ifdef FIXED
using Millimetres = std::int64_t;
#else
using Millimetres = std::int32_t;
#endif

int main() {
    Millimetres odo_mm = 2'000'000'000;  // 2,000 km already on the clock
    const Millimetres trip_mm = 250'000'000;  // a 250 km drive
    odo_mm += trip_mm;
    std::printf("odometer: %.1f km\n", static_cast<double>(odo_mm) / 1.0e6);
    return 0;
}
