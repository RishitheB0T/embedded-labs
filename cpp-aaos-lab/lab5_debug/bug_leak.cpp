// bug_leak.cpp - memory taken with `new` and never given back.
//
// Story: a diagnostic logger makes a new record for every fault, keeps it
// while it is "active", and forgets the delete when it is cleared. One record
// is 64 bytes; at one fault a second, an ECU that runs for weeks runs dry.
//
// Java: the garbage collector would free it. C++: nobody frees it unless the
// code says so. Catch it with:  valgrind (definitely lost) or LeakSanitizer
// (part of AddressSanitizer). The fix (-DFIXED): let a unique_ptr own it.
#include <cstdio>
#include <cstring>
#include <memory>

struct FaultRecord {
    char text[56];
    unsigned code;
    unsigned count;
};

#ifdef FIXED
std::unique_ptr<FaultRecord> make_record(unsigned code) {
    auto r = std::make_unique<FaultRecord>();  // owned: freed when the unique_ptr dies
#else
FaultRecord* make_record(unsigned code) {
    FaultRecord* r = new FaultRecord();  // raw new: someone must call delete
#endif
    std::snprintf(r->text, sizeof r->text, "speed signal timeout");
    r->code = code;
    r->count = 1U;
    return r;
}

int main() {
    unsigned total = 0U;
    for (unsigned i = 0U; i < 10U; ++i) {
        auto record = make_record(0x0121U + i);  // "active" fault
        total += record->count;
        // fault cleared here ... and in the buggy build, the record is lost
    }
    std::printf("logged %u faults\n", total);
    return 0;
}
