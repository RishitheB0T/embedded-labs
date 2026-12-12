// lab3_templates/ring_buffer.hpp - a fixed-size queue for any type.
//
// Plain idea: a template is a recipe with blanks. RingBuffer<T, N> is a recipe
// for "a queue of N things of type T". When you write RingBuffer<CanFrame, 16>
// the compiler fills the blanks and writes a real class for that exact case.
//
// Java analogy: like ArrayDeque<T>, with two differences.
//   1. Java generics are erased: one class serves every T at run time.
//      C++ templates are stamped out: one class per T, made at compile time.
//   2. T can be a plain int or a struct, and N can be a number. Java can't do
//      ArrayDeque<int> or put a size in the type.
//
// Embedded rule it follows: no heap. The N slots live inside the object itself
// (std::array), so the size is known at compile time and nothing is allocated.
#pragma once

#include <array>
#include <cstddef>
#include <optional>

template <typename T, std::size_t N>
class RingBuffer {
    static_assert(N > 0U, "a ring buffer needs room for at least one item");

public:
    // [[nodiscard]]: the compiler warns if the caller ignores the result.
    // Ignoring "the queue was full, your frame was dropped" is a classic bug.
    [[nodiscard]] bool push(const T& item) {
        if (full()) {
            return false;
        }
        items_[head_] = item;
        head_ = (head_ + 1U) % N;
        ++count_;
        return true;
    }

    // std::optional<T>: either a T or "nothing". Like Java's Optional<T>,
    // but it holds the value itself, with no extra object on the heap.
    [[nodiscard]] std::optional<T> pop() {
        if (empty()) {
            return std::nullopt;
        }
        T item = items_[tail_];
        tail_ = (tail_ + 1U) % N;
        --count_;
        return item;
    }

    [[nodiscard]] bool empty() const noexcept { return count_ == 0U; }
    [[nodiscard]] bool full() const noexcept { return count_ == N; }
    [[nodiscard]] std::size_t size() const noexcept { return count_; }
    [[nodiscard]] static constexpr std::size_t capacity() noexcept { return N; }

private:
    std::array<T, N> items_{};
    std::size_t head_ = 0U;  // next slot to write
    std::size_t tail_ = 0U;  // next slot to read
    std::size_t count_ = 0U;
};
