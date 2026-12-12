// can_bus.hpp - RAII wrapper around the C bus of virtual-ecu (common/can_bus.c).
//
// The C library needs you to remember: can_bus_open() ... can_bus_close().
// Forget the close on one error path and the socket leaks. This class calls
// close in its destructor, so it happens on EVERY path, including errors.
//
// It also shows how C++ uses C code: the C header goes inside extern "C" {}.
// Why? C++ "decorates" function names so overloads can share a name
// (can_bus_open becomes something like _Z11can_bus_openP9can_bus_tPKc).
// extern "C" says: these are plain C names, look for them as they are.
#pragma once

#include <memory>
#include <optional>
#include <string>

#include "vecu/bus.hpp"

extern "C" {
#include "can_bus.h"
}

namespace vecu {

class CanBus final : public Bus {
public:
    // No exceptions in ECU code: a factory that returns "a bus or nothing".
    [[nodiscard]] static std::optional<CanBus> open(const std::string& ifname);

    ~CanBus() override;
    CanBus(const CanBus&) = delete;             // two owners would close the socket twice
    CanBus& operator=(const CanBus&) = delete;
    CanBus(CanBus&& other) noexcept;            // moving hands the socket to a new owner
    CanBus& operator=(CanBus&& other) noexcept;

    [[nodiscard]] bool send(const CanFrame& frame) override;
    [[nodiscard]] std::optional<CanFrame> receive(std::chrono::milliseconds timeout) override;
    [[nodiscard]] std::string backend_name() const;

private:
    CanBus() = default;
    can_bus_t bus_{};
    bool is_open_ = false;
};

}  // namespace vecu
