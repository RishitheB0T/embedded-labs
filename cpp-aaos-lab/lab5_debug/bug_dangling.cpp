// bug_dangling.cpp - a reference that outlives what it points to.
//
// Story: the ECU keeps the newest CAN frames in a std::vector and remembers a
// reference to the first one. More frames arrive, the vector grows, moves its
// items to a bigger block of memory and frees the old block. The reference
// still points into the freed block: a "dangling reference".
//
// Java can't do this: a Java reference keeps its object alive.
// Catch it with:  AddressSanitizer (heap-use-after-free) or valgrind (Invalid read).
// The fix (build with -DFIXED): copy the value, or reserve() the space up front.
#include <cstdint>
#include <cstdio>
#include <vector>

struct Frame {
    std::uint32_t id;
    std::uint8_t data[8];
};

int main() {
    std::vector<Frame> rx;
    rx.push_back(Frame{0x100U, {0x40U, 0x1FU, 0U, 0U, 0U, 0U, 0U, 0U}});

#ifdef FIXED
    const Frame first = rx[0];  // a copy: safe whatever happens to the vector
#else
    const Frame& first = rx[0];  // a reference INTO the vector's memory
#endif

    for (std::uint32_t i = 1U; i <= 16U; ++i) {
        rx.push_back(Frame{0x100U + i, {}});  // the vector grows and moves its items
    }

    std::printf("first frame id 0x%X, byte0 0x%02X\n", static_cast<unsigned>(first.id),
                static_cast<unsigned>(first.data[0]));
    return 0;
}
