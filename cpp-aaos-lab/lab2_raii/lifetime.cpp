// lab2_raii/lifetime.cpp - when objects are born and when they die.
//
// Plain idea: in C++ every object has an exact moment of death. For an object
// on the stack it is the closing brace } of its block. At that moment its
// DESTRUCTOR runs (the ~Name() function). Put "give the resource back" in the
// destructor and you can never forget it. That trick is called RAII:
// Resource Acquisition Is Initialization.
//
// Java analogy: try-with-resources, except it works for EVERY object and you
// never write the try.
//
// Lines starting with + mean "constructor ran", - means "destructor ran".
#include <fcntl.h>
#include <unistd.h>

#include <cstddef>
#include <filesystem>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>

namespace {

int g_depth = 0;  // indentation for the printout only

void log(const std::string& text) { std::cout << std::string(static_cast<std::size_t>(g_depth) * 2U, ' ') << text << '\n'; }

// A class that announces its own birth and death.
class Tracer {
public:
    explicit Tracer(std::string name) : name_(std::move(name)) { log("+ " + name_); }
    ~Tracer() { log("- " + name_); }
    Tracer(const Tracer&) = delete;             // no copies: one name, one object
    Tracer& operator=(const Tracer&) = delete;
    Tracer(Tracer&&) = delete;
    Tracer& operator=(Tracer&&) = delete;
    const std::string& name() const { return name_; }

private:
    std::string name_;
};

// RAII for an operating-system file handle ("file descriptor", a small int).
// The constructor opens, the destructor closes. Copying is forbidden (two
// owners would close it twice); MOVING hands the handle to a new owner.
class UniqueFd {
public:
    explicit UniqueFd(const char* path) : fd_(::open(path, O_RDONLY)) {}
    ~UniqueFd() {
        if (fd_ >= 0) {
            ::close(fd_);
        }
    }
    UniqueFd(const UniqueFd&) = delete;
    UniqueFd& operator=(const UniqueFd&) = delete;
    UniqueFd(UniqueFd&& other) noexcept : fd_(std::exchange(other.fd_, -1)) {}
    UniqueFd& operator=(UniqueFd&& other) noexcept {
        if (this != &other) {
            if (fd_ >= 0) {
                ::close(fd_);
            }
            fd_ = std::exchange(other.fd_, -1);
        }
        return *this;
    }
    bool valid() const { return fd_ >= 0; }

private:
    int fd_;
};

std::size_t open_fd_count() {
    std::size_t n = 0;
    for (const auto& entry : std::filesystem::directory_iterator("/proc/self/fd")) {
        (void)entry;
        ++n;
    }
    return n;
}

void scenario_scopes() {
    log("[1] scopes: objects die at their closing brace, newest first");
    ++g_depth;
    {
        Tracer engine{"engine"};
        {
            Tracer brake{"brake"};
        }  // brake dies here
        Tracer gear{"gear"};
    }  // gear dies, then engine (reverse order of birth)
    --g_depth;
}

void scenario_exception() {
    log("[2] exception: destructors still run on the way out");
    ++g_depth;
    try {
        Tracer lock{"bus_lock"};
        throw std::runtime_error("bus off");
    } catch (const std::exception& e) {
        log(std::string("caught: ") + e.what());
    }
    --g_depth;
}

void scenario_unique() {
    log("[3] unique_ptr: exactly one owner, ownership can move");
    ++g_depth;
    auto first = std::make_unique<Tracer>("ecu_config");  // on the heap, owned by `first`
    std::unique_ptr<Tracer> second = std::move(first);    // ownership moves; first is now empty
    log(std::string("first is ") + (first ? "full" : "empty") + ", second owns " + second->name());
    second.reset();  // the owner lets go: the object dies now
    log("after reset");
    --g_depth;
}

void scenario_shared() {
    log("[4] shared_ptr: many owners, the last one turns off the light");
    ++g_depth;
    auto map = std::make_shared<Tracer>("speed_map");
    log("count " + std::to_string(map.use_count()));
    {
        auto copy = map;  // a second owner
        log("count " + std::to_string(map.use_count()));
    }  // copy dies, count drops
    log("count " + std::to_string(map.use_count()));
    map.reset();  // last owner gone: object dies
    log("after reset");
    --g_depth;
}

void scenario_weak() {
    log("[5] weak_ptr: watch an object without keeping it alive");
    ++g_depth;
    std::weak_ptr<Tracer> watcher;
    {
        auto calib = std::make_shared<Tracer>("calibration");
        watcher = calib;
        log(std::string("expired: ") + (watcher.expired() ? "yes" : "no"));
    }
    log(std::string("expired: ") + (watcher.expired() ? "yes" : "no"));
    if (auto locked = watcher.lock()) {
        log("still alive");
    } else {
        log("lock() gave nothing: the object is gone");
    }
    --g_depth;
}

void scenario_file() {
    log("[6] RAII file handle: closed at the closing brace");
    ++g_depth;
    const std::size_t before = open_fd_count();
    {
        UniqueFd fd{"/dev/null"};
        UniqueFd moved = std::move(fd);  // the handle changes owner, nothing is closed
        log(std::string("open handles: +") + std::to_string(open_fd_count() - before) +
            (moved.valid() && !fd.valid() ? " (moved)" : ""));
    }
    log("open handles: +" + std::to_string(open_fd_count() - before));
    --g_depth;
}

}  // namespace

int main() {
    scenario_scopes();
    scenario_exception();
    scenario_unique();
    scenario_shared();
    scenario_weak();
    scenario_file();
    return 0;
}
