// vhal_server.cpp - the mini VHAL as a small server for the Java "app" of lab 8.
//
// In a real car an app asks CarService, CarService asks the VHAL, and they
// talk over Binder (Android's way for processes to call each other). Here a
// TCP socket on 127.0.0.1 plays the part of Binder, with one text line per
// request, so you can even talk to it by hand:  nc 127.0.0.1 47110
//
//   LIST                      every property config, then END
//   GET 0x11600207            VALUE <prop> <area> <status> <timestamp_ns> <type> <values>
//   SET 0x21400110 80         OK SET ... or ERROR <prop> <code>
//   SUB 0x11600207 5          OK SUB ..., then EVENT lines (same fields as VALUE)
//   UNSUB 0x11600207          OK UNSUB ...
//
// Run:  vhal_server [ifname] [--port 47110] [--seconds N]
#include <arpa/inet.h>
#include <netinet/in.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

#include <chrono>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <memory>
#include <sstream>
#include <string>
#include <vector>

#include "minivhal/can_vehicle_hardware.hpp"
#include "minivhal/mini_vhal.hpp"
#include "vecu/can_bus.hpp"

namespace {
volatile std::sig_atomic_t g_running = 1;
}
extern "C" void vhal_on_signal(int /*sig*/) { g_running = 0; }

namespace {

using minivhal::StatusCode;
using minivhal::ValueType;
using minivhal::VehiclePropValue;

std::int64_t now_ns() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch())
        .count();
}

std::string hex(std::int32_t prop) {
    char buf[16];
    std::snprintf(buf, sizeof buf, "0x%08X", static_cast<unsigned>(prop));
    return buf;
}

std::string format_value(const VehiclePropValue& v) {
    std::ostringstream os;
    const ValueType t = minivhal::type_of(v.prop);
    os << hex(v.prop) << ' ' << v.area_id << ' ' << minivhal::to_string(v.status) << ' ' << v.timestamp_ns << ' '
       << minivhal::to_string(t);
    if (t == ValueType::String) {
        os << ' ' << v.value.string_value;
    }
    for (const std::int32_t i : v.value.int32_values) {
        os << ' ' << i;
    }
    for (const float f : v.value.float_values) {
        char buf[32];
        std::snprintf(buf, sizeof buf, " %.6g", static_cast<double>(f));
        os << buf;
    }
    return os.str();
}

// One connected app. RAII: the socket closes when the session object dies,
// and because the VHAL holds only a weak_ptr, its subscriptions vanish too.
class ClientSession final : public minivhal::VehicleCallback {
public:
    explicit ClientSession(int fd) : fd_(fd) {}
    ~ClientSession() override { ::close(fd_); }
    ClientSession(const ClientSession&) = delete;
    ClientSession& operator=(const ClientSession&) = delete;
    ClientSession(ClientSession&&) = delete;
    ClientSession& operator=(ClientSession&&) = delete;

    void onPropertyEvent(const std::vector<VehiclePropValue>& values) override {
        for (const VehiclePropValue& v : values) {
            send_line("EVENT " + format_value(v));
        }
    }
    void send_line(const std::string& text) {
        const std::string line = text + "\n";
        (void)::send(fd_, line.data(), line.size(), MSG_NOSIGNAL);
    }
    [[nodiscard]] int fd() const noexcept { return fd_; }
    std::string inbox;  // bytes received but not yet a full line

private:
    int fd_;
};

void handle(const std::shared_ptr<ClientSession>& client, const std::string& line, minivhal::MiniVhal& vhal) {
    std::istringstream in(line);
    std::string cmd;
    std::string prop_text;
    in >> cmd >> prop_text;
    const auto prop = static_cast<std::int32_t>(std::strtoul(prop_text.c_str(), nullptr, 16));
    if (cmd == "LIST") {
        for (const minivhal::PropConfig& c : vhal.getAllPropConfigs()) {
            char buf[160];
            std::snprintf(buf, sizeof buf, "CONFIG %s %s %s %s %.1f %.1f %s", hex(c.prop).c_str(), c.name,
                          minivhal::to_string(c.access), minivhal::to_string(c.change_mode),
                          static_cast<double>(c.min_sample_rate_hz), static_cast<double>(c.max_sample_rate_hz),
                          minivhal::to_string(minivhal::type_of(c.prop)));
            client->send_line(buf);
        }
        client->send_line("END");
    } else if (cmd == "GET") {
        VehiclePropValue v;
        const StatusCode rc = vhal.getValue(prop, 0, v);
        client->send_line(rc == StatusCode::Ok ? "VALUE " + format_value(v)
                                               : "ERROR " + hex(prop) + " " + minivhal::to_string(rc));
    } else if (cmd == "SET") {
        VehiclePropValue v;
        v.prop = prop;
        v.timestamp_ns = now_ns();
        if (minivhal::type_of(prop) == ValueType::Float) {
            float f = 0.0F;
            in >> f;
            v.value.float_values.push_back(f);
        } else {
            std::int32_t i = 0;
            in >> i;
            v.value.int32_values.push_back(i);
        }
        const StatusCode rc = vhal.setValue(v);
        client->send_line(rc == StatusCode::Ok ? "OK SET " + hex(prop)
                                               : "ERROR " + hex(prop) + " " + minivhal::to_string(rc));
    } else if (cmd == "SUB") {
        float rate = 0.0F;
        in >> rate;
        const StatusCode rc = vhal.subscribe(client, prop, rate, now_ns());
        client->send_line(rc == StatusCode::Ok ? "OK SUB " + hex(prop)
                                               : "ERROR " + hex(prop) + " " + minivhal::to_string(rc));
    } else if (cmd == "UNSUB") {
        vhal.unsubscribe(client.get(), prop);
        client->send_line("OK UNSUB " + hex(prop));
    } else {
        client->send_line("ERROR 0x00000000 INVALID_ARG");
    }
}

int open_listener(std::uint16_t port) {
    const int fd = ::socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) {
        return -1;
    }
    const int yes = 1;
    (void)::setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof yes);
    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_port = htons(port);
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);  // this machine only
    if (::bind(fd, reinterpret_cast<const sockaddr*>(&addr), sizeof addr) != 0 || ::listen(fd, 4) != 0) {
        ::close(fd);
        return -1;
    }
    return fd;
}

}  // namespace

int main(int argc, char** argv) {
    std::string ifname = "vcan0";
    std::uint16_t port = 47110U;
    double seconds = 0.0;  // 0 = until Ctrl+C
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        if (a == "--port" && i + 1 < argc) {
            port = static_cast<std::uint16_t>(std::atoi(argv[++i]));
        } else if (a == "--seconds" && i + 1 < argc) {
            seconds = std::atof(argv[++i]);
        } else {
            ifname = a;
        }
    }
    (void)std::signal(SIGINT, vhal_on_signal);
    (void)std::signal(SIGTERM, vhal_on_signal);

    auto bus = vecu::CanBus::open(ifname);
    if (!bus) {
        std::fprintf(stderr, "[vhal] cannot open bus %s\n", ifname.c_str());
        return 1;
    }
    minivhal::CanVehicleHardware hardware{*bus};
    minivhal::MiniVhal vhal{hardware};
    const int listener = open_listener(port);
    if (listener < 0) {
        std::perror("[vhal] listen");
        return 1;
    }
    std::printf("[vhal] mini VHAL on 127.0.0.1:%u, reading %s (%s), %zu properties\n", static_cast<unsigned>(port),
                ifname.c_str(), bus->backend_name().c_str(), vhal.getAllPropConfigs().size());
    std::fflush(stdout);

    std::vector<std::shared_ptr<ClientSession>> clients;
    const std::int64_t start = now_ns();
    while (g_running != 0 && (seconds <= 0.0 || static_cast<double>(now_ns() - start) < seconds * 1e9)) {
        vhal.tick(now_ns());
        std::vector<pollfd> fds;
        fds.push_back(pollfd{listener, POLLIN, 0});
        for (const auto& c : clients) {
            fds.push_back(pollfd{c->fd(), POLLIN, 0});
        }
        if (::poll(fds.data(), fds.size(), 2) <= 0) {
            continue;
        }
        // Only the clients that were in `fds` have poll results. (The first version
        // looped over all clients, so right after accept() it read fds[] one past
        // its end. The debug build seemed fine; the asan preset caught it.)
        const std::size_t polled = clients.size();
        if ((fds[0].revents & POLLIN) != 0) {
            const int fd = ::accept(listener, nullptr, nullptr);
            if (fd >= 0) {
                clients.push_back(std::make_shared<ClientSession>(fd));
                std::printf("[vhal] app connected (%zu connected)\n", clients.size());
                std::fflush(stdout);
            }
        }
        std::vector<std::shared_ptr<ClientSession>> alive;
        for (std::size_t i = 0U; i < clients.size(); ++i) {
            const auto& c = clients[i];
            bool open = true;
            if (i < polled && (fds[i + 1U].revents & (POLLIN | POLLHUP | POLLERR)) != 0) {
                char buf[512];
                const ssize_t n = ::recv(c->fd(), buf, sizeof buf, 0);
                if (n <= 0) {
                    open = false;
                } else {
                    c->inbox.append(buf, static_cast<std::size_t>(n));
                    std::size_t nl = 0U;
                    while ((nl = c->inbox.find('\n')) != std::string::npos) {
                        const std::string line = c->inbox.substr(0U, nl);
                        c->inbox.erase(0U, nl + 1U);
                        handle(c, line, vhal);
                    }
                }
            }
            if (open) {
                alive.push_back(c);
            } else {
                std::printf("[vhal] app disconnected\n");
                std::fflush(stdout);
            }
        }
        clients.swap(alive);  // sessions not copied into `alive` are destroyed here: sockets close
    }
    clients.clear();
    ::close(listener);
    std::printf("[vhal] stopped, %zu subscriptions left\n", vhal.subscription_count());
    return 0;
}
