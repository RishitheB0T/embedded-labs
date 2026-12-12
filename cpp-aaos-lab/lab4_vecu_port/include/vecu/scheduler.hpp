// scheduler.hpp - the 10 ms / 100 ms timetable, ported from ecu/os/scheduler.c.
//
// C version: an array of function pointers and a home-made clock.
// C++ version: std::chrono for time (units are part of the type, so you
// cannot mix up ms and ns) and std::function for tasks, so a task can be a
// lambda that captures the objects it works on.
//
// Embedded rule (AUTOSAR A18-5-7): allocate memory only while starting up.
// All tasks are added before run(); after that nothing is allocated.
#pragma once

#include <array>
#include <chrono>
#include <csignal>
#include <cstdint>
#include <functional>
#include <string>

namespace vecu {

class Scheduler {
public:
    using TaskFn = std::function<void(std::uint32_t now_ms)>;
    static constexpr std::uint32_t kBaseTickMs = 10U;
    static constexpr std::size_t kMaxTasks = 8U;

    explicit Scheduler(double speedup) noexcept : speedup_(speedup > 0.0 ? speedup : 1.0) {}

    // Returns false if the table is full or the period is not a multiple of 10 ms.
    [[nodiscard]] bool add(const char* name, std::uint32_t period_ms, TaskFn fn);

    // Runs until `running` becomes 0 (set by Ctrl+C).
    void run(const volatile std::sig_atomic_t& running);

    [[nodiscard]] std::string report() const;
    [[nodiscard]] std::uint32_t deadline_misses() const noexcept { return deadline_misses_; }

private:
    struct Task {
        const char* name = "";
        std::uint32_t period_ms = 0U;
        TaskFn fn;
        std::chrono::nanoseconds wcet{0};  // worst-case execution time seen
        std::uint32_t runs = 0U;
    };
    std::array<Task, kMaxTasks> tasks_{};
    std::size_t count_ = 0U;
    double speedup_;
    std::uint32_t deadline_misses_ = 0U;
};

// Reads SIM_SPEEDUP like the C programs do (1 = real time).
[[nodiscard]] double sim_speedup_from_env() noexcept;

}  // namespace vecu
