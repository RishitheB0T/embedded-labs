// can_bus.cpp - the RAII wrapper's bodies.
#include "vecu/can_bus.hpp"

#include <algorithm>
#include <utility>

namespace vecu {

std::optional<CanBus> CanBus::open(const std::string& ifname) {
    CanBus bus;
    if (can_bus_open(&bus.bus_, ifname.c_str()) != 0) {
        return std::nullopt;
    }
    bus.is_open_ = true;
    return bus;  // moved out to the caller; the moved-from `bus` closes nothing
}

CanBus::~CanBus() {
    if (is_open_) {
        can_bus_close(&bus_);
    }
}

CanBus::CanBus(CanBus&& other) noexcept : Bus(std::move(other)), bus_(other.bus_), is_open_(std::exchange(other.is_open_, false)) {}

CanBus& CanBus::operator=(CanBus&& other) noexcept {
    if (this != &other) {
        if (is_open_) {
            can_bus_close(&bus_);
        }
        bus_ = other.bus_;
        is_open_ = std::exchange(other.is_open_, false);
    }
    return *this;
}

bool CanBus::send(const CanFrame& frame) {
    can_frame_t f{};
    f.id = frame.id;
    f.dlc = frame.dlc;
    std::copy(frame.data.begin(), frame.data.end(), f.data);
    return can_bus_send(&bus_, &f) == 0;
}

std::optional<CanFrame> CanBus::receive(std::chrono::milliseconds timeout) {
    can_frame_t f{};
    if (can_bus_recv(&bus_, &f, static_cast<int>(timeout.count())) != 1) {
        return std::nullopt;
    }
    CanFrame out;
    out.id = f.id;
    out.dlc = f.dlc;
    std::copy(std::begin(f.data), std::end(f.data), out.data.begin());
    return out;
}

std::string CanBus::backend_name() const { return can_bus_backend_name(&bus_); }

}  // namespace vecu
