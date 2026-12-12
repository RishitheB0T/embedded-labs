// lab3_templates/units_misuse.cpp - this file must NOT compile.
//
// The test "lab3_units_misuse_fails" compiles it and passes only if the
// compiler refuses. That is the whole point of unit types: the bug below
// (passing km/h where m/s is expected) never reaches a car.
#include "units.hpp"

Mps vhal_speed(Mps v) { return v; }

int main() {
    const Kph from_can = 80.0_kph;
    const Mps oops = vhal_speed(from_can);  // error: no conversion from Kph to Mps
    return static_cast<int>(oops.value());
}
