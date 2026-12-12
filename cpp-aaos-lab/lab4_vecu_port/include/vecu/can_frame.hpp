// can_frame.hpp - one CAN frame, the C++ way.
//
// C version (virtual-ecu/common/can_bus.h):
//     typedef struct { uint32_t id; uint8_t dlc; uint8_t data[8]; } can_frame_t;
// C++ version: the same three fields, but std::array knows its own size,
// can be copied with =, and compared with ==. Default values ({}) mean a
// new frame is never full of garbage.
#pragma once

#include <array>
#include <cstdint>

namespace vecu {

struct CanFrame {
    std::uint32_t id = 0U;               // 11-bit identifier, e.g. 0x100
    std::uint8_t dlc = 0U;               // how many data bytes are used (0..8)
    std::array<std::uint8_t, 8> data{};  // the payload

    bool operator==(const CanFrame& other) const noexcept {
        return id == other.id && dlc == other.dlc && data == other.data;
    }
};

}  // namespace vecu
