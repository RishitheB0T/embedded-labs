// bug_race.cpp - two threads update one counter without a lock.
//
// Story: one thread receives CAN frames and counts them; a second thread
// (diagnostics) also bumps the same counter. `count++` is really three steps
// (read, add, write); two threads interleave them and lose updates.
// That is a "data race", and in C++ it is undefined behaviour.
//
// Java analogy: the same bug as a non-synchronized int field; the fix is
// the same idea as `synchronized` or AtomicInteger.
// Catch it with: ThreadSanitizer (data race). The fix (-DFIXED): a mutex
// held by std::lock_guard, which is RAII again: unlocked at the closing brace.
#include <cstdio>
#include <mutex>
#include <thread>

namespace {
long g_rx_frames = 0;
std::mutex g_mutex;

void receive_task() {
    for (int i = 0; i < 200000; ++i) {
#ifdef FIXED
        const std::lock_guard<std::mutex> lock(g_mutex);  // locked here ...
#endif
        ++g_rx_frames;
    }  // ... and unlocked here, even on an early return or exception
}
}  // namespace

int main() {
    std::thread can_thread(receive_task);
    std::thread diag_thread(receive_task);
    can_thread.join();
    diag_thread.join();
    std::printf("frames counted: %ld (expected 400000)\n", g_rx_frames);
    return 0;
}
