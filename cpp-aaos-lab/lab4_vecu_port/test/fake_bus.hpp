// fake_bus.hpp - a Bus for tests: frames we "receive" come from a queue,
// frames the code sends are recorded. Like a Mockito mock, written by hand.
#pragma once

#include <deque>
#include <vector>

#include "vecu/bus.hpp"

namespace vecu::test {

class FakeBus final : public Bus {
public:
    bool send(const CanFrame& frame) override {
        sent.push_back(frame);
        return send_ok;
    }
    std::optional<CanFrame> receive(std::chrono::milliseconds /*timeout*/) override {
        if (inbox.empty()) {
            return std::nullopt;
        }
        CanFrame f = inbox.front();
        inbox.pop_front();
        return f;
    }

    std::deque<CanFrame> inbox;   // frames waiting to be received
    std::vector<CanFrame> sent;   // frames the code under test sent
    bool send_ok = true;
};

}  // namespace vecu::test
