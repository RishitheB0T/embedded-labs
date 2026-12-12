// mini_vhal.cpp - checks, subscriptions and event pacing.
#include "minivhal/mini_vhal.hpp"

#include <algorithm>
#include <cmath>
#include <utility>

namespace minivhal {

MiniVhal::MiniVhal(VehicleHardware& hardware) : hw_(hardware) {
    hw_.registerOnPropertyChangeEvent([this](const std::vector<VehiclePropValue>& v) { on_hardware_events(v); });
}

std::optional<PropConfig> MiniVhal::config_of(std::int32_t prop) const {
    for (const PropConfig& c : hw_.getAllPropertyConfigs()) {
        if (c.prop == prop) {
            return c;
        }
    }
    return std::nullopt;
}

StatusCode MiniVhal::getValue(std::int32_t prop, std::int32_t area, VehiclePropValue& out) const {
    const auto cfg = config_of(prop);
    if (!cfg) {
        return StatusCode::InvalidArg;
    }
    if (!can_read(cfg->access)) {
        return StatusCode::AccessDenied;
    }
    const auto v = hw_.getValue(prop, area);
    if (!v) {
        return StatusCode::NotAvailable;
    }
    out = *v;
    return StatusCode::Ok;
}

StatusCode MiniVhal::setValue(const VehiclePropValue& value) {
    const auto cfg = config_of(value.prop);
    if (!cfg) {
        return StatusCode::InvalidArg;
    }
    if (!can_write(cfg->access)) {
        return StatusCode::AccessDenied;  // e.g. an app trying to SET the vehicle speed
    }
    return hw_.setValue(value);
}

StatusCode MiniVhal::subscribe(const std::shared_ptr<VehicleCallback>& client, std::int32_t prop, float rate_hz,
                               std::int64_t now_ns) {
    const auto cfg = config_of(prop);
    if (!cfg || !client) {
        return StatusCode::InvalidArg;
    }
    if (!can_read(cfg->access)) {
        return StatusCode::AccessDenied;
    }
    if (cfg->change_mode == ChangeMode::Static) {
        return StatusCode::InvalidArg;  // a static value never changes: read it once instead
    }
    Subscription s;
    s.client = client;
    s.prop = prop;
    s.continuous = cfg->change_mode == ChangeMode::Continuous;
    if (s.continuous) {
        if (!(rate_hz > 0.0F)) {
            return StatusCode::InvalidArg;
        }
        s.rate_hz = std::clamp(rate_hz, cfg->min_sample_rate_hz, cfg->max_sample_rate_hz);
        if (!(s.rate_hz > 0.0F)) {
            return StatusCode::InvalidArg;  // a broken config: no sensible pace
        }
        s.period_ns = static_cast<std::int64_t>(std::llround(1.0e9 / static_cast<double>(s.rate_hz)));
        s.next_due_ns = now_ns + s.period_ns;
    }
    unsubscribe(client.get(), prop);  // subscribing again replaces the old rate
    subs_.push_back(s);
    // Send the current value straight away, so the app can show something now.
    VehiclePropValue current;
    if (getValue(prop, 0, current) == StatusCode::Ok) {
        client->onPropertyEvent({current});
    }
    return StatusCode::Ok;
}

void MiniVhal::unsubscribe(const VehicleCallback* client, std::int32_t prop) {
    subs_.erase(std::remove_if(subs_.begin(), subs_.end(),
                               [&](const Subscription& s) {
                                   const auto c = s.client.lock();
                                   return s.prop == prop && c.get() == client;
                               }),
                subs_.end());
}

void MiniVhal::drop_dead_clients() {
    subs_.erase(std::remove_if(subs_.begin(), subs_.end(), [](const Subscription& s) { return s.client.expired(); }),
                subs_.end());
}

void MiniVhal::on_hardware_events(const std::vector<VehiclePropValue>& values) {
    // ON_CHANGE: deliver at once. CONTINUOUS: tick() delivers at each client's rate.
    // Collect first, deliver after: a client may unsubscribe inside its callback.
    std::vector<std::pair<std::shared_ptr<VehicleCallback>, VehiclePropValue>> out;
    for (const VehiclePropValue& v : values) {
        for (const Subscription& s : subs_) {
            if (s.continuous || s.prop != v.prop) {
                continue;
            }
            if (auto client = s.client.lock()) {
                out.emplace_back(std::move(client), v);
            }
        }
    }
    for (const auto& [client, v] : out) {  // structured binding (C++17): like a Map.Entry's key and value
        client->onPropertyEvent({v});
    }
}

void MiniVhal::tick(std::int64_t now_ns) {
    hw_.poll(now_ns);  // ON_CHANGE events are delivered from inside this call
    drop_dead_clients();
    // Collect what is due, then deliver (a client may unsubscribe inside its callback).
    std::vector<std::pair<std::shared_ptr<VehicleCallback>, VehiclePropValue>> due;
    for (Subscription& s : subs_) {
        if (!s.continuous || now_ns < s.next_due_ns) {
            continue;
        }
        while (s.next_due_ns <= now_ns) {
            s.next_due_ns += s.period_ns;  // keep the pace even if a tick was late
        }
        VehiclePropValue v;
        if (getValue(s.prop, 0, v) != StatusCode::Ok) {
            continue;
        }
        if (auto client = s.client.lock()) {
            due.emplace_back(std::move(client), std::move(v));
        }
    }
    for (const auto& [client, v] : due) {
        client->onPropertyEvent({v});
    }
}

}  // namespace minivhal
