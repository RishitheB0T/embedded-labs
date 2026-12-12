// c_reference.hpp - the ORIGINAL C code of virtual-ecu, made visible to C++.
//
// extern "C" tells the C++ compiler that these functions were compiled by a C
// compiler and have plain, undecorated names. The pragmas switch off warnings
// that our strict C++ settings would raise about the C style (casts like
// (uint16_t)x), only for these headers.
#pragma once

#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wold-style-cast"
#pragma GCC diagnostic ignored "-Wconversion"
#pragma GCC diagnostic ignored "-Wsign-conversion"
#pragma GCC diagnostic ignored "-Wuseless-cast"
extern "C" {
#include "can_messages.h"
#include "cruise_control.h"
#include "pid.h"
#include "vehicle_model.h"
}
#pragma GCC diagnostic pop
