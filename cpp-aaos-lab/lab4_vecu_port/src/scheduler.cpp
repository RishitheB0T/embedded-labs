// scheduler.cpp - a cyclic executive on std::chrono.
#include "vecu/scheduler.hpp"

#include <cstdio>
#include <cstdlib>
#include <thread>
#include <utility>

namespace vecu {

bool Scheduler::add(const char* name, std::uint32_t period_ms, TaskFn fn) {
    if (count_ >= kMaxTasks || period_ms == 0U || (period_ms % kBaseTickMs) != 0U) {
        return false;
    }
    Task& t = tasks_[count_];
    t.name = name;
    t.period_ms = period_ms;
    t.fn = std::move(fn);
    ++count_;
    return true;
}

void Scheduler::run(const volatile std::sig_atomic_t& running) {
    using Clock = std::chrono::steady_clock;  // never jumps, unlike wall-clock time
    const auto period = std::chrono::duration_cast<Clock::duration>(
        std::chrono::duration<double, std::milli>(static_cast<double>(kBaseTickMs) / speedup_));
    auto next = Clock::now() + period;
    std::uint32_t now_ms = 0U;  // simulated ECU time since power-on

    while (running != 0) {
        const auto tick_start = Clock::now();
        for (std::size_t i = 0U; i < count_; ++i) {
            Task& t = tasks_[i];
            if ((now_ms % t.period_ms) != 0U) {
                continue;
            }
            const auto t0 = Clock::now();
            t.fn(now_ms);
            const auto took = std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - t0);
            if (took > t.wcet) {
                t.wcet = took;
            }
            ++t.runs;
        }
        if (Clock::now() - tick_start > period) {
            ++deadline_misses_;
        }
        now_ms += kBaseTickMs;
        std::this_thread::sleep_until(next);  // absolute time: small delays do not pile up
        next += period;
    }
}

std::string Scheduler::report() const {
    std::string out = "[os++] task report (deadline misses: " + std::to_string(deadline_misses_) + ")\n";
    for (std::size_t i = 0U; i < count_; ++i) {
        const Task& t = tasks_[i];
        std::array<char, 160> line{};
        std::snprintf(line.data(), line.size(), "[os++]   %-14s period %4u ms  runs %7u  WCET %7.1f us\n", t.name,
                      t.period_ms, t.runs, static_cast<double>(t.wcet.count()) / 1000.0);
        out += line.data();
    }
    return out;
}

double sim_speedup_from_env() noexcept {
    const char* s = std::getenv("SIM_SPEEDUP");
    if (s == nullptr) {
        return 1.0;
    }
    const double v = std::strtod(s, nullptr);
    return v > 0.0 ? v : 1.0;
}

}  // namespace vecu
