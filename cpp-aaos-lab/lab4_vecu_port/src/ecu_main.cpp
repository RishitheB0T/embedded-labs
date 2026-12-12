// ecu_main.cpp - the cruise ECU, in C++. A drop-in replacement for virtual-ecu's
// C program build/ecu: same CAN messages, same timing, same behaviour.
//
// Run (with the C plant and restbus of virtual-ecu on the same bus):
//   build/debug/lab4_vecu_port/ecu_cpp vcan0
// Set VCAN_BACKEND=udp when there is no vcan0 (WSL, containers).
#include <csignal>
#include <cstdio>
#include <string>

#include "vecu/can_bus.hpp"
#include "vecu/com.hpp"
#include "vecu/cruise_controller.hpp"
#include "vecu/scheduler.hpp"

namespace {
volatile std::sig_atomic_t g_running = 1;
}

// A signal handler is called by the operating system, so it uses C linkage.
extern "C" void ecu_on_signal(int /*sig*/) { g_running = 0; }

namespace {

const char* state_name(vecu::CruiseState s) {
    switch (s) {
        case vecu::CruiseState::Off:
            return "OFF";
        case vecu::CruiseState::Active:
            return "ACTIVE";
        case vecu::CruiseState::Fault:
            return "FAULT";
        default:
            return "?";
    }
}

}  // namespace

int main(int argc, char** argv) {
    const std::string ifname = argc > 1 ? argv[1] : "vcan0";
    (void)std::signal(SIGINT, ecu_on_signal);
    (void)std::signal(SIGTERM, ecu_on_signal);

    auto bus = vecu::CanBus::open(ifname);  // 1. driver init (RAII: closed automatically)
    if (!bus) {
        std::fprintf(stderr, "[ecu++] cannot open bus %s\n", ifname.c_str());
        return 1;
    }
    vecu::Com com{*bus};                    // 2. basic software
    vecu::CruiseController cruise;          // 3. application (default calibration)
    vecu::CruiseOutputs out;
    vecu::CruiseState last_state = vecu::CruiseState::Fault;
    bool first = true;

    vecu::Scheduler sched{vecu::sim_speedup_from_env()};
    const bool ok10 = sched.add("Task_10ms", 10U, [&](std::uint32_t now_ms) {
        com.main_function_rx(now_ms);                    // read the bus
        const vecu::CruiseInputs in = com.read_inputs(now_ms);  // RTE: copy to ports
        out = cruise.step(in, 0.010);                    // run the application
        com.send_actuator(out.throttle_pct, out.brake_pct);
        if (first || out.state != last_state) {
            std::printf("[ecu++] t=%6.2fs cruise state -> %s (faults=0x%02X)\n", now_ms / 1000.0,
                        state_name(out.state), static_cast<unsigned>(out.fault_flags));
            std::fflush(stdout);
            last_state = out.state;
            first = false;
        }
    });
    const bool ok100 = sched.add("Task_100ms", 100U, [&](std::uint32_t now_ms) {
        com.send_status(out);
        if ((now_ms % 1000U) == 0U) {
            std::printf("[ecu++] t=%6.1fs target=%6.2f set=%6.2f thr=%5.1f%% brk=%5.1f%%\n", now_ms / 1000.0,
                        out.target_kph, out.set_speed_kph, out.throttle_pct, out.brake_pct);
            std::fflush(stdout);
        }
    });
    if (!ok10 || !ok100) {
        return 1;
    }

    std::printf("[ecu++] C++ cruise ECU running on %s (%s), speed-up x%.1f\n", ifname.c_str(),
                bus->backend_name().c_str(), vecu::sim_speedup_from_env());
    std::fflush(stdout);
    sched.run(g_running);  // returns after Ctrl+C

    const vecu::ComStats& st = com.stats();
    std::printf("[ecu++] stopped. rx=%u tx=%u e2e_errors=%u tx_errors=%u\n", st.rx_frames, st.tx_frames,
                st.rx_e2e_errors, st.tx_errors);
    std::fputs(sched.report().c_str(), stdout);
    return 0;  // bus, com, cruise are destroyed here, in reverse order: the socket closes last
}
