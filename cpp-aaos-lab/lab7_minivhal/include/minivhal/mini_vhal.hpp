// mini_vhal.hpp - the generic half of our VHAL (AOSP: DefaultVehicleHal).
//
// It does not know about CAN. It checks every request against the property
// config (does it exist? may this be read? written?), manages subscriptions,
// and delivers events at the right pace:
//   CONTINUOUS  (speed): the latest value, at the rate the client asked for
//               (the bus sends speed 100 times a second; an app may want 5)
//   ON_CHANGE   (gear):  only when the value really changes
//   STATIC      (make):  never changes, so it cannot be subscribed to
//
// Clients are kept as std::weak_ptr: the VHAL watches them but does not keep
// them alive. When a client goes away, its subscriptions die with it.
#pragma once

#include <memory>
#include <vector>

#include "minivhal/vehicle_hardware.hpp"

namespace minivhal {

class VehicleCallback {
public:
    virtual ~VehicleCallback() = default;
    virtual void onPropertyEvent(const std::vector<VehiclePropValue>& values) = 0;

protected:
    VehicleCallback() = default;
    VehicleCallback(const VehicleCallback&) = default;
    VehicleCallback& operator=(const VehicleCallback&) = default;
    VehicleCallback(VehicleCallback&&) = default;
    VehicleCallback& operator=(VehicleCallback&&) = default;
};

class MiniVhal {
public:
    explicit MiniVhal(VehicleHardware& hardware);

    [[nodiscard]] std::vector<PropConfig> getAllPropConfigs() const { return hw_.getAllPropertyConfigs(); }
    [[nodiscard]] StatusCode getValue(std::int32_t prop, std::int32_t area, VehiclePropValue& out) const;
    [[nodiscard]] StatusCode setValue(const VehiclePropValue& value);
    [[nodiscard]] StatusCode subscribe(const std::shared_ptr<VehicleCallback>& client, std::int32_t prop, float rate_hz,
                                       std::int64_t now_ns);
    void unsubscribe(const VehicleCallback* client, std::int32_t prop);

    // Pump the hardware and deliver CONTINUOUS samples that are due.
    void tick(std::int64_t now_ns);
    [[nodiscard]] std::size_t subscription_count() const noexcept { return subs_.size(); }

private:
    struct Subscription {
        std::weak_ptr<VehicleCallback> client;
        std::int32_t prop = 0;
        float rate_hz = 0.0F;
        std::int64_t period_ns = 0;
        std::int64_t next_due_ns = 0;
        bool continuous = false;
    };
    [[nodiscard]] std::optional<PropConfig> config_of(std::int32_t prop) const;
    void on_hardware_events(const std::vector<VehiclePropValue>& values);
    void drop_dead_clients();

    VehicleHardware& hw_;
    std::vector<Subscription> subs_;
};

}  // namespace minivhal
