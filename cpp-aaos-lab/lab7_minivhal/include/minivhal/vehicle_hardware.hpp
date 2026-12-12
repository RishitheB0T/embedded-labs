// vehicle_hardware.hpp - the part of a VHAL that touches the real car.
//
// In AOSP the VHAL is split in two layers:
//   DefaultVehicleHal   generic: checks, subscriptions, talking to Android
//   IVehicleHardware    car-specific: reads and writes the vehicle's buses
// A carmaker or supplier writes its own IVehicleHardware for its car; AOSP
// ships FakeVehicleHardware (values kept in memory) for emulators and tests.
// This interface is a small, synchronous model of that split. Our
// CanVehicleHardware plays the carmaker's part for the virtual-ecu car.
#pragma once

#include <functional>
#include <optional>
#include <vector>

#include "minivhal/types.hpp"

namespace minivhal {

class VehicleHardware {
public:
    using PropertyChangeCallback = std::function<void(const std::vector<VehiclePropValue>&)>;

    virtual ~VehicleHardware() = default;
    [[nodiscard]] virtual std::vector<PropConfig> getAllPropertyConfigs() const = 0;
    [[nodiscard]] virtual std::optional<VehiclePropValue> getValue(std::int32_t prop, std::int32_t area) const = 0;
    [[nodiscard]] virtual StatusCode setValue(const VehiclePropValue& value) = 0;
    virtual void registerOnPropertyChangeEvent(PropertyChangeCallback callback) = 0;
    // Our addition: read whatever arrived on the bus (AOSP uses its own threads).
    virtual void poll(std::int64_t now_ns) = 0;

protected:
    VehicleHardware() = default;
    VehicleHardware(const VehicleHardware&) = default;
    VehicleHardware& operator=(const VehicleHardware&) = default;
    VehicleHardware(VehicleHardware&&) = default;
    VehicleHardware& operator=(VehicleHardware&&) = default;
};

}  // namespace minivhal
