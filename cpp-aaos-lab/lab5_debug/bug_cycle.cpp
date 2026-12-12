// bug_cycle.cpp - two shared_ptrs holding each other: a leak with no `new`.
//
// Story: two ECU objects keep a shared_ptr to each other ("my peer").
// Each one's count can never reach zero, because the OTHER one owns it.
// When main ends, neither destructor runs.
//
// Java's garbage collector finds such cycles; shared_ptr only counts.
// Catch it with: LeakSanitizer or valgrind. The fix (-DFIXED): one side
// only watches the other, with weak_ptr.
#include <cstdio>
#include <memory>
#include <string>

struct Ecu {
    explicit Ecu(std::string n) : name(std::move(n)) {}
    ~Ecu() { std::printf("- %s destroyed\n", name.c_str()); }
    std::string name;
#ifdef FIXED
    std::weak_ptr<Ecu> peer;  // watches, does not own
#else
    std::shared_ptr<Ecu> peer;  // owns: creates a cycle
#endif
};

int main() {
    auto gateway = std::make_shared<Ecu>("gateway");
    auto cluster = std::make_shared<Ecu>("cluster");
    gateway->peer = cluster;
    cluster->peer = gateway;
    std::printf("gateway count %ld, cluster count %ld\n", gateway.use_count(), cluster.use_count());
    return 0;  // FIXED: both destructors print. Buggy: silence, and a leak.
}
