// bus.hpp - "something that sends and receives CAN frames", as an interface.
//
// Java analogy: interface Bus { boolean send(CanFrame f); Optional<CanFrame> receive(Duration t); }
// C++ has no `interface` keyword: a class whose functions are all
// "pure virtual" (= 0) plays that role. Real code gets a CanBus (the vECU
// bus); tests get a FakeBus that just records frames. Same idea as passing
// a mock into a Java class.
#pragma once

#include <chrono>
#include <optional>

#include "vecu/can_frame.hpp"

namespace vecu {

class Bus {
public:
    virtual ~Bus() = default;  // a base class with virtual functions needs a virtual destructor

    [[nodiscard]] virtual bool send(const CanFrame& frame) = 0;
    // Waits up to `timeout` for one frame. Zero timeout = just check.
    [[nodiscard]] virtual std::optional<CanFrame> receive(std::chrono::milliseconds timeout) = 0;

protected:
    // Copying through a Bus& would copy only the Bus part of a CanBus
    // ("slicing"). Keeping these protected lets only derived classes use them.
    Bus() = default;
    Bus(const Bus&) = default;
    Bus& operator=(const Bus&) = default;
    Bus(Bus&&) = default;
    Bus& operator=(Bus&&) = default;
};

}  // namespace vecu
